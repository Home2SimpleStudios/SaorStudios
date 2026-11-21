"""Asset commands: import_media, import_html, list_assets, rename_asset, remove_asset
(ARCHITECTURE.md 7 "Assets")."""

from ..core import timing
from ..core.errors import CommandError
from ..core.model import all_ids, ensure_unlocked, find_asset, iter_clips, new_id
from ..core.registry import command
from ..core.schema import array, boolean, ident, integer, num, obj, string
from . import html

NAME = string("Display name of the asset.", min_length=1, max_length=200)


async def _stage(services, p):
    """prepare step (outside the store lock): download, copy, probe."""
    names = p.get("names")
    if names is not None and len(names) != len(p["sources"]):
        raise CommandError("invalid_params", f"names has {len(names)} item(s) but sources has "
                                             f"{len(p['sources'])}; give one name per source or omit names.")
    project_id = services.store.project["id"]
    assets = await services.media.stage(p["sources"], p["copy"], project_id)
    for asset, name in zip(assets, names or []):
        asset["name"] = name
    return {"projectId": project_id, "assets": assets}


@command(
    "import_media", category="assets",
    summary="Import video, audio or image files (local paths or http/https URLs) into the project.",
    description="""
`sources` are absolute local file paths (e.g. C:/Users/me/Videos/screen.mp4 or
/home/me/clip.mov) or http(s) URLs. URLs are downloaded into the project's media
folder (max 4 GB each). With copy=true local files are copied there too, so the
project keeps working if the originals move; otherwise the original file is used
in place. Accepted: anything FFmpeg reads (mp4, mov, webm, mkv, avi, mp3, wav,
m4a, flac, png, jpg, gif, webp, tiff...). An animated GIF imports as a video.

Returns {assets: [...]} in source order, each with id, kind (video|audio|image),
duration, width, height, fps, hasAudio... All sources succeed or nothing is
imported. Next: add_clip {assetId} puts an asset on the timeline. Formats the
browser cannot play (e.g. HEVC, ProRes, TIFF) get a background `proxy` job for
the editor preview; agents need not wait for it. Undo removes the assets (files
stay on disk).""",
    params=obj({
        "sources": array(string("Absolute file path or http(s) URL.", min_length=1),
                         "Files or URLs to import, in order.", min_items=1, max_items=50),
        "copy": boolean("Copy local files into the project's media folder instead of using them in place.",
                        default=False),
        "names": array(NAME, "Optional display names, one per source (default: the file name)."),
    }, required=["sources"]),
    mutates=True,
    prepare=_stage,
    activity=lambda p, r: f"Imported {', '.join(a['name'] for a in r['assets'])}"[:120],
)
def import_media(ctx, p):
    return {"assets": _add_staged(ctx, "import_media")}


def _add_staged(ctx, name):
    """Add the assets a prepare step staged to the project (ids made unique) and return them."""
    staged = ctx.prepared
    if staged["projectId"] != ctx.project["id"]:
        raise CommandError("invalid_state", "The open project changed while the media was being prepared; "
                                            f"run {name} again.")
    taken = all_ids(ctx.project)
    assets = []
    for asset in staged["assets"]:
        asset = dict(asset)
        while asset["id"] in taken:
            asset["id"] = new_id("asset")
        taken.add(asset["id"])
        assets.append(asset)
    ctx.project["assets"].extend(assets)
    for asset in assets:
        ctx.services.media.ensure_proxy(asset, ctx.project["id"])
    return assets


async def _stage_html(services, p):
    """prepare step (outside the store lock): draw the page in a browser and probe the results."""
    if ("html" in p) == ("source" in p):
        raise CommandError("invalid_params", "Give either html (the markup) or source (an .html file path or "
                                             "an http(s) URL), not both.")
    project = services.store.project
    job = {**p, "width": p.get("width", project["width"]), "height": p.get("height", project["height"]),
           "fps": p.get("fps", project["fps"])}
    job["name"] = p.get("name") or html.default_name(job)
    if "duration" in p:
        if "layers" in p:
            raise CommandError("invalid_params", "layers are stills: give either layers or duration.")
        odd = [key for key in ("width", "height") if job[key] * job["pixelRatio"] % 2]
        if odd:
            raise CommandError("invalid_params", f"A video needs an even {' and '.join(odd)} in pixels; "
                                                 f"{job['width']}x{job['height']} at pixelRatio "
                                                 f"{job['pixelRatio']} is not.")
        frames = html.frame_count(job)
        if frames > html.MAX_FRAMES:
            fits = html.MAX_FRAMES / job["fps"]
            raise CommandError("invalid_params", f"{p['duration']:g} s at {job['fps']:g} fps is {frames} frames; "
                                                 f"one call draws at most {html.MAX_FRAMES} ({fits:g} s). Draw "
                                                 f"it in pieces: the same page with start = 0, {fits:g}, "
                                                 f"{2 * fits:g}... and place the clips back to back.")
    staged = await services.media.stage_html(job, project["id"])
    return {"projectId": project["id"], "assets": [asset for asset, _ in staged],
            "boxes": [box for _, box in staged]}


@command(
    "import_html", category="assets",
    summary="Draw HTML (markup, a file or a URL) in a browser and import it as an image, as layers or as a video.",
    description="""
Give `html` (markup; refer to other files by absolute file:/// or http(s) URL) or
`source`. The page is width x height CSS px (default: the project size) and is
transparent wherever it paints nothing. Local pages can use the list_fonts
families by name. If the page sets window.ready to a promise, it is awaited.

- Still (default): one PNG of the page.
- Layers (`layers` = a CSS selector, e.g. "[data-layer]"): one PNG per matching
  element, cut to what it draws (shadows and glows included) and named after its
  data-layer attribute or id. A layer inside another is left out of the outer
  one. Move and fade them with keyframes and transitions.
- Video (`duration`): the page stepped frame by frame from `start`. CSS
  animations, transitions and SVG animations follow page time; for script-driven
  motion define window.renderAt(seconds), called before each frame (it may return
  a promise). Timers and requestAnimationFrame loops are not stepped. MP4 on a
  white page, or WebM with transparency (transparent=true). About 8 frames/s at
  1080p, at most 900 frames per call: draw longer animations in pieces with
  `start` and place the clips back to back.

Returns {assets, placements: [{assetId, name, props: {x, y, scale}}]}. Pass
props to add_clip to show a picture where it sat on the page, at its designed
size (page px = project px). Needs Chrome, Edge or Chromium on this machine
(`unsupported` says how to provide one). Undo removes the assets (files stay).""",
    params=obj({
        "html": string("Markup to draw: a whole document or a fragment.", min_length=1, max_length=2_000_000),
        "source": string("Instead of html: absolute path of an .html file, or an http(s) URL.", min_length=1),
        "name": string("Name of the asset and its file (default: from the source). Layers add their own.",
                       min_length=1, max_length=100),
        "width": integer("Page width in CSS px (default: project width).", 16, 7680),
        "height": integer("Page height in CSS px (default: project height).", 16, 4320),
        "pixelRatio": integer("Image pixels per CSS px. 2 keeps a picture sharp when it is scaled up.", 1, 4,
                              default=1),
        "layers": string("CSS selector: each matching element becomes its own image.", min_length=1,
                         max_length=1000),
        "duration": num("Seconds of video to draw. Omit for a still.", 0.01, 300),
        "start": num("Page time of the still, or of the video's first frame, in seconds.", 0, 86400, default=0),
        "fps": num("Video frame rate (default: project fps).", 1, 120),
        "transparent": boolean("Video only: keep the page's transparency (WebM) instead of a white page (MP4).",
                               default=False),
    }),
    mutates=True,
    prepare=_stage_html,
    activity=lambda p, r: f"Drew HTML: {', '.join(a['name'] for a in r['assets'])}"[:120],
)
def import_html(ctx, p):
    assets = _add_staged(ctx, "import_html")
    return {"assets": assets, "placements": [{"assetId": asset["id"], "name": asset["name"],
                                              "props": _placement(asset, box, ctx.project)}
                                             for asset, box in zip(assets, ctx.prepared["boxes"])]}


def _placement(asset, box, project):
    """Clip props that show a picture where it sat on the page (page px = project px), at its designed size."""
    left, top, width, height = box
    natural = timing.contain_size(asset["width"], asset["height"], project["width"], project["height"])
    return {"x": round(left + width / 2, 3), "y": round(top + height / 2, 3),
            "scale": round(width / natural["width"], 5)}


def _usage(project, asset_id):
    return [clip["id"] for _, clip in iter_clips(project) if clip.get("assetId") == asset_id]


@command(
    "list_assets", category="assets",
    summary="List the project's imported media with their properties and how many clips use each.",
    description="""
Returns {assets: [...]} in import order. Each asset has id, kind (video|audio|image),
name, path, duration (seconds, null for images), width/height (display size,
null for audio), fps, hasVideo, hasAudio, size (bytes), codecs and usedBy (number
of clips that reference it). Use an id with add_clip, rename_asset or remove_asset.""",
    params=obj({}),
)
def list_assets(ctx, p):
    return {"assets": [{**a, "usedBy": len(_usage(ctx.project, a["id"]))} for a in ctx.project["assets"]]}


@command(
    "rename_asset", category="assets",
    summary="Change an asset's display name (the file on disk is not renamed).",
    description="Clips keep their own names; only the library entry changes. Undoable.",
    params=obj({"assetId": ident("Asset to rename (see list_assets)."), "name": NAME},
               required=["assetId", "name"]),
    mutates=True,
    activity=lambda p, r: f"Renamed {p['assetId']} to {p['name']}",
)
def rename_asset(ctx, p):
    find_asset(ctx.project, p["assetId"])["name"] = p["name"]
    return {"assetId": p["assetId"], "name": p["name"]}


@command(
    "remove_asset", category="assets",
    summary="Remove an asset from the project library (optionally with the clips that use it).",
    description="""
If clips still use the asset the command fails with a `conflict` error listing
their ids; pass removeClips=true to delete those clips too (or remove them first
with remove_clips). The media file on disk is never deleted, so undo restores
everything. Returns {assetId, removedClipIds}.""",
    params=obj({
        "assetId": ident("Asset to remove (see list_assets)."),
        "removeClips": boolean("Also delete every clip that uses this asset.", default=False),
    }, required=["assetId"]),
    mutates=True,
    activity=lambda p, r: f"Removed asset {p['assetId']}" + (f" and {len(r['removedClipIds'])} clip(s)"
                                                           if r.get("removedClipIds") else ""),
)
def remove_asset(ctx, p):
    project = ctx.project
    asset = find_asset(project, p["assetId"])
    users = [(track, clip) for track, clip in iter_clips(project) if clip.get("assetId") == asset["id"]]
    if users and not p["removeClips"]:
        ids = [clip["id"] for _, clip in users]
        raise CommandError("conflict", f"Asset '{asset['id']}' is used by clip(s) {', '.join(ids)}. Pass "
                                       "removeClips=true to delete them too, or remove_clips first.",
                           {"clipIds": ids})
    for track, clip in users:
        ensure_unlocked(track)
    for track, clip in users:
        track["clips"].remove(clip)
    project["assets"].remove(asset)
    return {"assetId": asset["id"], "removedClipIds": [clip["id"] for _, clip in users]}
