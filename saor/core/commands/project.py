"""Project-level commands: create/open/list/delete projects, settings, read views."""

import asyncio
import shutil
from collections import Counter

from ..errors import CommandError, not_found
from ..model import (AUDIO_TYPES, PROJECT_SETTINGS, SOURCE_TYPES, VISUAL_TYPES, clip_end, iter_clips, new_clip,
                     new_project, now_iso, project_duration, rescale_project)
from ..registry import command
from ..schema import obj, ref


def _check_even(p):
    for key in ("width", "height"):
        if p.get(key) is not None and p[key] % 2:
            raise CommandError("invalid_params", f"{key} must be an even number of pixels "
                                                 f"(video encoders require it); got {p[key]}.")


@command(
    "new_project", category="project",
    summary="Create an empty project and make it current.",
    description="""
The current project stays saved (open_project reopens it). History, playhead
and selection reset; every GUI switches to the new project.""",
    params=obj({
        "name": dict(PROJECT_SETTINGS["name"], default="Untitled"),
        "width": dict(PROJECT_SETTINGS["width"], default=1920),
        "height": dict(PROJECT_SETTINGS["height"], default=1080),
        "fps": dict(PROJECT_SETTINGS["fps"], default=30),
    }),
    mutates=True, undoable=False,
    activity=lambda p, r: f"New project \"{p['name']}\" ({p['width']}x{p['height']}, {p['fps']:g} fps)",
)
def new_project_cmd(ctx, p):
    _check_even(p)
    ctx.project = new_project(p["name"], int(p["width"]), int(p["height"]), p["fps"])
    ctx.store.history.clear()
    return {"projectId": ctx.project["id"]}


@command(
    "update_project", category="project",
    summary="Change project name, frame size, fps or background colour.",
    description="""
Give at least one field. A size change keeps the layout: x/y (and keyframes)
scale per axis, pixel sizes (fonts, shapes, blur...) by the smaller factor.""",
    params=obj(dict(PROJECT_SETTINGS)),
    mutates=True,
    activity=lambda p, r: "Project settings: " + ", ".join(f"{k}={v}" for k, v in p.items()),
)
def update_project(ctx, p):
    if not p:
        raise CommandError("invalid_params", "Give at least one of: " + ", ".join(PROJECT_SETTINGS))
    _check_even(p)
    project = ctx.project
    width, height = int(p.get("width", project["width"])), int(p.get("height", project["height"]))
    if (width, height) != (project["width"], project["height"]):
        rescale_project(project, width, height)
    for key in ("name", "fps", "backgroundColor"):
        if key in p:
            project[key] = p[key]
    return {k: project[k] for k in PROJECT_SETTINGS}


@command(
    "get_project", category="project",
    summary="Return the full project document.",
    description="""
Every field of everything; `revision` counts commits. Prefer get_timeline for an overview.""",
    params=obj({}),
    activity=lambda p, r: "Read project",
)
def get_project(ctx, p):
    return {"revision": ctx.store.revision, "project": ctx.project}


@command(
    "open_project", category="project",
    summary="Switch to another saved project.",
    description="""
The current project stays saved. History, playhead and selection reset; every
GUI switches.""",
    params=obj({"projectId": ref("Id from list_projects.")}, required=["projectId"]),
    mutates=True, undoable=False,
    activity=lambda p, r: f"Opened project \"{r.get('name')}\" ({p['projectId']})",
)
def open_project(ctx, p):
    ctx.project = ctx.store.workspace.load(p["projectId"])
    ctx.store.history.clear()
    return {"projectId": ctx.project["id"], "name": ctx.project["name"]}


@command(
    "list_projects", category="project",
    summary="List saved projects, most recently edited first.",
    description="""
Result {currentId, projects: [{id, name, width, height, fps, createdAt, updatedAt}]}.""",
    params=obj({}),
    activity=lambda p, r: f"Listed {len(r.get('projects', []))} project(s)",
)
def list_projects(ctx, p):
    return {"currentId": ctx.project["id"], "projects": ctx.store.workspace.list()}


@command(
    "delete_project", category="project",
    summary="Permanently delete a saved project that is not open.",
    description="""
Deletes its folder incl. uploaded/copied media (originals elsewhere on disk
are kept). Cannot be undone. The open project -> invalid_state.""",
    params=obj({"projectId": ref("Id from list_projects.")}, required=["projectId"]),
    read_only=False, destructive=True,
    activity=lambda p, r: f"Deleted project {p['projectId']}",
)
async def delete_project(ctx, p):
    store, project_id = ctx.store, p["projectId"]
    async with store.lock:     # no open_project/new_project can switch to it meanwhile
        if project_id == store.project["id"]:
            raise CommandError("invalid_state", f"Project '{project_id}' is open; open another project "
                                                "(open_project or new_project) first, then delete it.")
        if not store.workspace.exists(project_id):
            raise not_found("project", project_id, (q["id"] for q in store.workspace.list()))
        trashed = store.workspace.trash(project_id)       # atomic rename; fails cleanly when busy
    await asyncio.to_thread(shutil.rmtree, trashed, ignore_errors=True)
    return {"deleted": project_id}


@command(
    "rename_project", category="project",
    summary="Rename any saved project, open or not.",
    description="""
Not undoable (it can target projects that are not open); for the open project
update_project {name} is the undoable way. Unknown id -> not_found.""",
    params=obj({
        "projectId": ref("Id from list_projects."),
        "name": PROJECT_SETTINGS["name"],
    }, required=["projectId", "name"]),
    mutates=True, undoable=False,
    activity=lambda p, r: f"Renamed project {p['projectId']} to \"{p['name']}\"",
)
def rename_project(ctx, p):
    if p["projectId"] == ctx.project["id"]:
        ctx.project["name"] = p["name"]      # committed, saved and broadcast by the store
    else:
        workspace = ctx.store.workspace
        if not workspace.exists(p["projectId"]):
            raise not_found("project", p["projectId"], (q["id"] for q in workspace.list()))
        other = workspace.load(p["projectId"])
        other.update(name=p["name"], updatedAt=now_iso())
        workspace.save(other)
    return {"projectId": p["projectId"], "name": p["name"]}


LOOK = ("x", "y", "scale", "rotation", "flipX", "opacity", "crop", "effects")
SOUND = ("volume", "muted", "audioFadeIn", "audioFadeOut")
STUB_ASSET = {"id": "", "name": "", "duration": 0.0}     # new_clip needs one for media types


def _clip_summary(clip, project):
    out = {"id": clip["id"], "type": clip["type"], "name": clip["name"], "start": clip["start"],
           "end": clip_end(clip), "duration": clip["duration"]}
    if "assetId" in clip:
        out["assetId"] = clip["assetId"]
    if clip["type"] in SOURCE_TYPES:
        out.update(trimStart=clip["trimStart"], speed=clip["speed"])
    out["label"] = (clip["text"]["content"][:60] if clip["type"] == "text"
                    else clip["shape"]["kind"] if clip["type"] == "shape" else clip["name"])
    if clip["type"] in VISUAL_TYPES:
        out["animated"] = sorted(k for k, frames in clip["keyframes"].items() if frames)
        out["transitionIn"] = clip["transitionIn"]["type"] if clip["transitionIn"] else None
        out["transitionOut"] = clip["transitionOut"]["type"] if clip["transitionOut"] else None
    default = new_clip(project, clip["type"], STUB_ASSET)
    keys = (LOOK if clip["type"] in VISUAL_TYPES else ()) + (SOUND if clip["type"] in AUDIO_TYPES else ())
    for key in keys:
        if clip[key] != default[key]:
            out[key] = ({k: v for k, v in clip[key].items() if v != default[key][k]} if key == "effects"
                        else clip[key])
    return out


@command(
    "get_timeline", category="project",
    summary="Compact overview: settings, assets, tracks and clips, markers, playhead.",
    description="""
Best first call. Tracks bottom (index 0) to top. Clips carry start/end/
duration (s), label (text, shape kind or name), animated (keyframed props),
transition types, non-default look/sound fields; assets carry usedBy; ui =
GUI playhead/selection. Every field of one clip: get_clip.""",
    params=obj({}),
    activity=lambda p, r: "Read timeline",
)
def get_timeline(ctx, p):
    project = ctx.project
    used = Counter(c.get("assetId") for _, c in iter_clips(project))
    return {
        "project": {**{k: project[k] for k in ("id", "name", "width", "height", "fps")},
                    "duration": project_duration(project), "backgroundColor": project["backgroundColor"]},
        "assets": [{**{k: a.get(k) for k in ("id", "kind", "name", "duration", "width", "height")},
                    "usedBy": used[a["id"]]} for a in project["assets"]],
        "tracks": [{**{k: t[k] for k in ("id", "name", "muted", "hidden", "locked")}, "index": i,
                    "clips": [_clip_summary(c, project) for c in t["clips"]]}
                   for i, t in enumerate(project["tracks"])],
        "markers": [{k: m[k] for k in ("id", "time", "label")} for m in project["markers"]],
        "ui": dict(ctx.store.ui),
    }
