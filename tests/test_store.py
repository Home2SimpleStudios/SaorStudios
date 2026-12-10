import asyncio
import json

import pytest

from saor.core.errors import CommandError
from saor.core.jobs import Jobs
from saor.core.model import validate_project
from saor.core.registry import REGISTRY
from saor.core.store import Store
from saor.core.workspace import Workspace
from conftest import put_asset


async def add_text(store, **params):
    return await store.execute("add_clip", {"type": "text", **params})


def saved(store):
    path = store.workspace.project_dir(store.project["id"]) / "project.json"
    return json.loads(path.read_text(encoding="utf-8"))


# ------------------------------------------------------------- execute basics

async def test_mutation_bumps_revision_saves_and_broadcasts(store):
    result = await store.execute("add_track", {"name": "Titles"})
    assert store.revision == 1
    assert store.project["tracks"][0]["id"] == result["trackId"]
    assert saved(store) == store.project
    types = [m["type"] for m in store.published]
    assert types == ["project", "activity"]
    assert store.published[0]["revision"] == 1 and store.published[0]["canUndo"] is True
    assert store.published[1]["entry"]["ok"] and store.published[1]["entry"]["source"] == "api"


async def test_read_only_command_changes_nothing(store):
    result = await store.execute("get_project", source="mcp")
    assert result["project"] is store.project
    assert store.revision == 0 and not store.can_undo
    assert store.activity[-1]["source"] == "mcp"


async def test_failed_command_is_logged_and_changes_nothing(store):
    before = store.project
    with pytest.raises(CommandError) as info:
        await store.execute("update_clip", {"clipId": "nope", "patch": {}})
    assert info.value.code == "not_found"
    assert store.project is before and store.revision == 0
    assert store.activity[-1]["ok"] is False and "nope" in store.activity[-1]["error"]


async def test_handler_bug_becomes_internal_error(store, monkeypatch):
    spec = store.registry.get("add_track")
    monkeypatch.setitem(spec, "handler", lambda ctx, p: 1 / 0)
    with pytest.raises(CommandError) as info:
        await store.execute("add_track", {})
    assert info.value.code == "internal" and "ZeroDivisionError" in info.value.message
    assert store.revision == 0


# ------------------------------------------------------------------ undo/redo

async def test_undo_redo_round_trip(store):
    original = store.project
    await store.execute("add_track", {})
    with_track = store.project
    await store.execute("undo")
    assert store.project["tracks"] == original["tracks"]
    assert store.can_redo and not store.can_undo
    await store.execute("redo")
    assert store.project["tracks"] == with_track["tracks"]
    with pytest.raises(CommandError) as info:
        await store.execute("redo")
    assert info.value.code == "invalid_state"


async def test_new_edit_clears_redo(store):
    await store.execute("add_track", {})
    await store.execute("undo")
    await store.execute("add_track", {})
    assert not store.can_redo


async def test_history_is_bounded(store):
    store.history.limit = 3
    for _ in range(5):
        await store.execute("add_track", {})
    assert len(store.history.undo_stack) == 3


async def test_coalesced_commands_make_one_undo_step(store):
    clock = {"t": 100.0}
    store._now = lambda: clock["t"]
    clip_id = (await add_text(store))["clipId"]
    for opacity in (0.9, 0.8, 0.7):
        clock["t"] += 0.2
        await store.execute("update_clip", {"clipId": clip_id, "patch": {"opacity": opacity}}, coalesce="op")
    assert store.revision == 4
    await store.execute("undo")
    assert _clip(store, clip_id)["opacity"] == 1.0  # all three slider moves undone at once


async def test_coalescing_stops_after_the_window(store):
    clock = {"t": 100.0}
    store._now = lambda: clock["t"]
    clip_id = (await add_text(store))["clipId"]
    await store.execute("update_clip", {"clipId": clip_id, "patch": {"opacity": 0.9}}, coalesce="op")
    clock["t"] += 5
    await store.execute("update_clip", {"clipId": clip_id, "patch": {"opacity": 0.5}}, coalesce="op")
    await store.execute("undo")
    assert _clip(store, clip_id)["opacity"] == 0.9


# ---------------------------------------------------------------------- batch

async def test_batch_is_one_step_and_can_reference_chosen_ids(store):
    result = await store.execute("batch", {"commands": [
        {"name": "add_track", "params": {"id": "titles"}},
        {"name": "add_clip", "params": {"type": "text", "trackId": "titles", "id": "hello", "start": 1}},
        {"name": "update_clip", "params": {"clipId": "hello", "patch": {"text": {"content": "Hello"}}}},
    ]})
    assert len(result["results"]) == 3
    assert _clip(store, "hello")["text"]["content"] == "Hello"
    assert store.revision == 1 and len(store.history.undo_stack) == 1
    await store.execute("undo")
    assert store.project["tracks"] == []


async def test_batch_is_all_or_nothing(store):
    before = store.project
    with pytest.raises(CommandError) as info:
        await store.execute("batch", {"commands": [
            {"name": "add_track", "params": {}},
            {"name": "update_clip", "params": {"clipId": "missing", "patch": {}}},
        ]})
    assert "batch command 1 (update_clip)" in info.value.message
    assert info.value.details["index"] == 1
    assert store.project is before and store.revision == 0


async def test_batch_rejects_non_batchable_commands(store):
    with pytest.raises(CommandError) as info:
        await store.execute("batch", {"commands": [{"name": "undo"}]})
    assert "cannot be used inside batch" in info.value.message


# ----------------------------------------------------------------- persistence

async def test_reopen_last_project_after_restart(store, services):
    await add_text(store)
    await store.execute("new_project", {"name": "Second", "width": 1280, "height": 720})
    await add_text(store)
    reopened = Store(store.registry, Workspace(services.config.workspace))
    reopened.open_initial()
    assert reopened.project == store.project
    assert reopened.project["name"] == "Second"
    validate_project(reopened.project)


async def test_new_project_clears_history_and_resets_ui(store):
    await add_text(store)
    store.set_ui({"playhead": 3.0}, source="gui", broadcast=False)
    result = await store.execute("new_project", {})
    assert store.project["id"] == result["projectId"]
    assert not store.can_undo and store.ui["playhead"] == 0.0
    assert {p["id"] for p in store.workspace.list()} >= {result["projectId"]}


async def test_odd_frame_size_rejected(store):
    with pytest.raises(CommandError) as info:
        await store.execute("new_project", {"width": 1279})
    assert "even" in info.value.message


# ---------------------------------------------------------------- clip editing

async def test_add_clip_places_on_free_track_and_conflicts_are_explained(store):
    a = await add_text(store, start=0, duration=4)
    b = await add_text(store, start=2, duration=2)        # overlaps a -> new track on top
    assert a["trackId"] != b["trackId"]
    assert store.project["tracks"][-1]["id"] == b["trackId"]
    with pytest.raises(CommandError) as info:
        await add_text(store, trackId=a["trackId"], start=3, duration=2)
    err = info.value
    assert err.code == "conflict" and a["clipId"] in err.message
    assert err.details["freeRanges"] == [[4.0, None]]


async def test_add_clip_defaults_append_to_end(store):
    await add_text(store, start=0, duration=4)
    c = await add_text(store)
    assert c["start"] == 4.0 and c["duration"] == 5.0


async def test_asset_clip_timing(store):
    put_asset(store, duration=10.0)
    clip = await store.execute("add_clip", {"assetId": "asset_1", "trimStart": 2.5})
    assert clip["type"] == "video" and clip["duration"] == 7.5
    audio = await store.execute("add_clip", {"assetId": "asset_1", "type": "audio", "start": 0})
    assert audio["type"] == "audio"
    with pytest.raises(CommandError) as info:
        await store.execute("add_clip", {"assetId": "asset_1", "trimStart": 8, "duration": 5})
    assert "exceeds the asset length" in info.value.message
    with pytest.raises(CommandError) as info:
        await store.execute("add_clip", {"assetId": "asset_1", "type": "image"})
    assert "can make video or audio clips" in info.value.message


async def test_trim_start_past_the_asset_end_is_one_clear_problem(store):
    put_asset(store, duration=20.0)
    with pytest.raises(CommandError) as info:
        await store.execute("add_clip", {"assetId": "asset_1", "start": 50, "trimStart": 25})
    assert info.value.message == "trimStart 25s is at or past the end of the asset (20s long)"
    with pytest.raises(CommandError) as info:     # inside the asset but too long: the message keeps the max
        await store.execute("add_clip", {"assetId": "asset_1", "trimStart": 5, "duration": 18})
    assert "exceeds the asset length 20.000s (max duration here is 15.000s)" in info.value.message


async def test_update_clip_deep_merges_and_validates(store):
    clip_id = (await add_text(store, props={"text": {"content": "Hi"}}))["clipId"]
    await store.execute("update_clip", {"clipId": clip_id, "patch": {
        "text": {"color": "#ff0000", "background": {"padding": 10}}, "transitionIn": {"type": "slide-left"}}})
    clip = _clip(store, clip_id)
    assert clip["text"]["content"] == "Hi" and clip["text"]["color"] == "#ff0000"
    assert clip["text"]["background"] == {"color": "#000000b3", "padding": 10, "radius": 12}
    assert clip["transitionIn"] == {"type": "slide-left", "duration": 0.5}
    await store.execute("update_clip", {"clipId": clip_id, "patch": {"text": {"background": None}}})
    assert _clip(store, clip_id)["text"]["background"] is None

    with pytest.raises(CommandError) as info:
        await store.execute("update_clip", {"clipId": clip_id, "patch": {"volume": 1}})
    assert "do not apply to text clip" in info.value.message
    with pytest.raises(CommandError) as info:
        await store.execute("update_clip", {"clipId": clip_id, "patch": {"crop": {"left": 0.6, "right": 0.5}}})
    assert "crop" in info.value.message
    with pytest.raises(CommandError):
        await store.execute("update_clip", {"clipId": clip_id, "patch": {"transitionOut": {"duration": 60}}})


async def test_update_clip_warns_when_keyframes_shadow_the_value(store):
    clip_id = (await add_text(store))["clipId"]
    project = json.loads(json.dumps(store.project))
    project["tracks"][0]["clips"][0]["keyframes"] = {"x": [{"time": 0, "value": 5, "easing": "linear"}]}
    store.project = project
    result = await store.execute("update_clip", {"clipId": clip_id, "patch": {"x": 10}})
    assert "x has keyframes" in result["warnings"][0]


async def test_locked_track_rejects_edits(store):
    clip = await add_text(store)
    project = json.loads(json.dumps(store.project))
    project["tracks"][0]["locked"] = True
    store.project = project
    with pytest.raises(CommandError) as info:
        await store.execute("update_clip", {"clipId": clip["clipId"], "patch": {"x": 1}})
    assert info.value.code == "locked"


async def test_remove_clips_with_ripple(store):
    track = (await store.execute("add_track", {}))["trackId"]
    ids = [(await add_text(store, trackId=track, duration=d))["clipId"] for d in (2, 3, 4)]
    await store.execute("remove_clips", {"clipIds": [ids[0], ids[1]], "ripple": True})
    clips = store.project["tracks"][0]["clips"]
    assert [(c["id"], c["start"]) for c in clips] == [(ids[2], 0.0)]


async def test_update_project_resize_keeps_layout(store):
    clip_id = (await add_text(store, props={"x": 480, "y": 270, "text": {"fontSize": 100}}))["clipId"]
    await store.execute("update_project", {"width": 1280, "height": 720, "name": "Small"})
    clip = _clip(store, clip_id)
    assert (clip["x"], clip["y"]) == (320, 180)
    assert clip["text"]["fontSize"] == pytest.approx(100 * 2 / 3)
    assert store.project["name"] == "Small"


# ------------------------------------------------------------------- ui state

async def test_ui_commands_broadcast_and_are_not_undoable(store):
    await add_text(store, duration=4)
    store.published.clear()
    result = await store.execute("set_playhead", {"time": 99}, source="mcp")
    assert result["ui"]["playhead"] == 4.0
    ui_msg = next(m for m in store.published if m["type"] == "ui")
    assert ui_msg["changed"] == ["playhead"] and ui_msg["source"] == "mcp"
    assert len(store.history.undo_stack) == 1  # only the add_clip
    with pytest.raises(CommandError):
        await store.execute("select_clips", {"clipIds": ["ghost"]})


async def test_browser_reports_are_mirrored_silently(store):
    store.published.clear()
    store.set_ui({"playhead": 2.0, "playing": True}, source="gui", broadcast=False)
    assert store.published == []
    assert (await store.execute("get_ui_state"))["ui"]["playhead"] == 2.0


async def test_prepare_runs_outside_the_lock_and_feeds_the_handler(tmp_path):
    from saor.core.registry import Registry
    from saor.core.schema import obj, string

    reg = Registry()
    seen = {}

    async def prepare(services, p):
        seen["locked_during_prepare"] = store._lock.locked()
        return {"probed": p["name"].upper()}

    @reg.command("rename", category="project", summary="Rename.", mutates=True, prepare=prepare,
                 params=obj({"name": string("New name.")}, required=["name"]))
    def rename(ctx, p):
        ctx.project["name"] = ctx.prepared["probed"]
        return {}

    store = Store(reg, Workspace(tmp_path))
    store.open_initial()
    await store.execute("rename", {"name": "demo"})
    assert store.project["name"] == "DEMO" and seen["locked_during_prepare"] is False


def _clip(store, clip_id):
    for track in store.project["tracks"]:
        for clip in track["clips"]:
            if clip["id"] == clip_id:
                return clip
    raise KeyError(clip_id)


# ------------------------------------------------------------ robustness

@pytest.mark.parametrize("content", ["{not json", json.dumps({"version": 99, "id": "proj_x"})])
def test_unreadable_last_project_does_not_stop_startup(tmp_path, capsys, content):
    workspace = Workspace(tmp_path)
    bad = workspace.project_dir("proj_bad") / "project.json"
    bad.parent.mkdir(parents=True)
    bad.write_text(content, encoding="utf-8")
    workspace.set_last_project_id("proj_bad")
    store = Store(REGISTRY, workspace)
    store.open_initial()
    assert store.project["id"] != "proj_bad" and store.project["tracks"] == []
    assert bad.read_text(encoding="utf-8") == content                  # left untouched
    assert workspace.last_project_id() == store.project["id"]
    assert "proj_bad" in capsys.readouterr().err


@pytest.mark.parametrize("stored, loaded", [(None, False), (True, True), (False, False)])
async def test_projects_load_with_and_without_flip_x(store, stored, loaded):
    """flipX is newer than some saved projects: a file without it loads as unflipped."""
    await add_text(store, id="t")
    data = saved(store)
    clip = data["tracks"][0]["clips"][0]
    del clip["flipX"]
    if stored is not None:
        clip["flipX"] = stored
    store.workspace.save(data)
    project = store.workspace.load(data["id"])
    assert project["tracks"][0]["clips"][0]["flipX"] is loaded


async def test_a_bad_flip_x_in_a_saved_project_is_rejected(store):
    await add_text(store, id="t")
    data = saved(store)
    data["tracks"][0]["clips"][0]["flipX"] = "yes"
    store.workspace.save(data)
    with pytest.raises(CommandError) as info:
        store.workspace.load(data["id"])
    assert info.value.code == "invalid_params" and "flipX" in info.value.message


async def test_failed_save_changes_nothing(store, monkeypatch):
    await store.execute("add_track", {})
    await store.execute("add_track", {})
    await store.execute("undo")
    before, revision = store.project, store.revision
    stacks = (list(store.history.undo_stack), list(store.history.redo_stack))
    store.published.clear()

    def broken_save(project):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(store.workspace, "save", broken_save)
    for name in ("add_track", "undo", "redo", "new_project"):
        with pytest.raises(CommandError) as info:
            await store.execute(name, {})
        assert info.value.code == "internal" and "nothing was changed" in info.value.message
        assert store.project is before and store.revision == revision
        assert (store.history.undo_stack, store.history.redo_stack) == (list(stacks[0]), list(stacks[1]))
    assert not [m for m in store.published if m["type"] == "project"]


async def test_batch_prepares_run_before_the_lock(store, monkeypatch):
    seen = []

    async def prepare(services, p):
        seen.append(store.lock.locked())
        return {"staged": p.get("name")}

    monkeypatch.setitem(store.registry.get("add_track"), "prepare", prepare)
    await store.execute("batch", {"commands": [{"name": "add_track", "params": {"name": "A"}},
                                               {"name": "add_track", "params": {"name": "B"}}]})
    assert seen == [False, False] and [t["name"] for t in store.project["tracks"]] == ["A", "B"]


async def test_batch_prepare_failure_names_the_command_and_changes_nothing(store, monkeypatch):
    async def prepare(services, p):
        if p.get("name") == "bad":
            raise CommandError("invalid_params", "cannot stage")

    monkeypatch.setitem(store.registry.get("add_track"), "prepare", prepare)
    before = store.project
    with pytest.raises(CommandError) as info:
        await store.execute("batch", {"commands": [{"name": "add_track", "params": {"name": "ok"}},
                                                   {"name": "add_track", "params": {"name": "bad"}}]})
    assert "batch command 1 (add_track) failed: cannot stage" in info.value.message
    assert info.value.details["index"] == 1 and store.project is before
    with pytest.raises(CommandError) as info:
        await store.execute("batch", {"commands": [{"name": "add_track", "params": {"index": "x"}}]})
    assert info.value.message.startswith("batch command 0 (add_track) failed: add_track: params.index")


# ------------------------------------------------------------ delete_project

async def test_delete_project_is_atomic_when_the_folder_is_busy(store, monkeypatch):
    doomed = store.project["id"]
    await store.execute("new_project", {})

    def busy(src, dst):
        raise PermissionError(32, "The process cannot access the file because it is being used")

    monkeypatch.setattr("saor.core.workspace.os.replace", busy)
    with pytest.raises(CommandError) as info:
        await store.execute("delete_project", {"projectId": doomed})
    assert info.value.code == "invalid_state" and "in use" in info.value.message
    assert store.workspace.load(doomed)["id"] == doomed                 # fully intact
    monkeypatch.undo()
    await store.execute("delete_project", {"projectId": doomed})
    assert not store.workspace.exists(doomed)
    assert list((store.workspace.root / "trash").iterdir()) == []


# ------------------------------------------------------------------- jobs

def test_finished_jobs_ignore_late_updates():
    published = []
    jobs = Jobs(published.append)
    job = jobs.create("export")
    jobs.update(job["id"], status="cancelled")
    jobs.update(job["id"], status="running", progress=0.5)            # late worker report
    assert jobs.get(job["id"])["status"] == "cancelled" and jobs.get(job["id"])["finishedAt"]
    assert len(published) == 2


def test_update_threadsafe_without_a_loop_applies_directly():
    jobs = Jobs()
    job = jobs.create("proxy")
    jobs.update_threadsafe(job["id"], progress=0.3)
    assert jobs.get(job["id"])["progress"] == 0.3


async def test_update_threadsafe_from_a_worker_thread_hops_onto_the_loop():
    jobs = Jobs()
    job = jobs.create("proxy")                                         # captures the running loop
    assert jobs.loop is asyncio.get_running_loop()
    await asyncio.to_thread(jobs.update_threadsafe, job["id"], status="done", progress=1.0)
    await asyncio.sleep(0)
    assert jobs.get(job["id"])["status"] == "done"
