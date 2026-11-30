from conftest import expect_error, put_asset


async def test_open_project_switches_and_resets(store):
    first = store.project["id"]
    await store.execute("add_text", {"content": "first"})
    second = (await store.execute("new_project", {"name": "Second"}))["projectId"]
    await store.execute("add_track", {})
    store.set_ui({"playhead": 2.0, "selection": ["x"]}, source="gui", broadcast=False)
    r = await store.execute("open_project", {"projectId": first})
    assert r == {"projectId": first, "name": "Untitled"}
    assert store.project["tracks"][0]["clips"][0]["text"]["content"] == "first"
    assert not store.can_undo and store.ui == {"playhead": 0.0, "selection": [], "playing": False}
    assert store.workspace.last_project_id() == first
    assert store.published[-2]["type"] == "project"
    await expect_error(store, "not_found", "open_project", {"projectId": "proj_nope"}, second)


async def test_list_projects_most_recent_first(store):
    first = store.project["id"]
    second = (await store.execute("new_project", {"name": "B", "width": 1280, "height": 720, "fps": 25}))["projectId"]
    r = await store.execute("list_projects")
    assert r["currentId"] == second
    assert [p["id"] for p in r["projects"]][:1] == [second] and first in [p["id"] for p in r["projects"]]
    assert r["projects"][0] == {"id": second, "name": "B", "width": 1280, "height": 720, "fps": 25,
                                "createdAt": store.project["createdAt"], "updatedAt": store.project["updatedAt"]}


async def test_delete_project(store):
    doomed = store.project["id"]
    await store.execute("new_project", {})
    folder = store.workspace.project_dir(doomed)
    assert folder.is_dir()
    revision = store.revision
    assert await store.execute("delete_project", {"projectId": doomed}) == {"deleted": doomed}
    assert not folder.exists() and store.revision == revision      # not a project mutation
    assert store.activity[-1]["summary"] == f"Deleted project {doomed}"
    await expect_error(store, "not_found", "delete_project", {"projectId": doomed}, "No project")
    await expect_error(store, "invalid_state", "delete_project", {"projectId": store.project["id"]}, "open another")
    await expect_error(store, "invalid_params", "batch",
                       {"commands": [{"name": "delete_project", "params": {"projectId": "x"}}]}, "cannot be used inside batch")


async def test_rename_open_project_broadcasts(store):
    store.published.clear()
    pid = store.project["id"]
    assert await store.execute("rename_project", {"projectId": pid, "name": "Demo"}) == {"projectId": pid, "name": "Demo"}
    assert store.project["name"] == "Demo" and store.published[0]["type"] == "project"
    assert store.published[0]["project"]["name"] == "Demo"
    assert next(p for p in store.workspace.list() if p["id"] == pid)["name"] == "Demo"   # saved
    assert not store.can_undo


async def test_rename_other_project(store):
    other = store.project["id"]
    await store.execute("new_project", {"name": "Current"})
    await store.execute("rename_project", {"projectId": other, "name": "Archive"})
    assert store.project["name"] == "Current"
    assert store.workspace.load(other)["name"] == "Archive"
    await expect_error(store, "not_found", "rename_project", {"projectId": "proj_nope", "name": "x"}, other)
    await expect_error(store, "invalid_params", "rename_project", {"projectId": other, "name": ""})
    await expect_error(store, "invalid_params", "rename_project", {"projectId": "../x", "name": "y"}, "not a valid")
    await expect_error(store, "invalid_params", "batch",
                       {"commands": [{"name": "rename_project", "params": {"projectId": other, "name": "z"}}]},
                       "cannot be used inside batch")


async def test_update_project_needs_a_field(store):
    await expect_error(store, "invalid_params", "update_project", {}, "at least one")
    await expect_error(store, "invalid_params", "update_project", {"height": 721}, "even")


async def test_get_timeline_summary(store):
    put_asset(store, duration=30.0)
    await store.execute("batch", {"commands": [
        {"name": "add_track", "params": {"id": "base"}},
        {"name": "add_clip", "params": {"assetId": "asset_1", "trackId": "base", "duration": 10, "id": "rec",
                                        "props": {"transitionIn": {"type": "fade"}}}},
        {"name": "add_zoom", "params": {"clipId": "rec", "start": 2, "duration": 3, "scale": 2,
                                        "focusX": 960, "focusY": 540}},
        {"name": "add_text", "params": {"content": "A" * 80, "start": 1, "id": "title"}},
        {"name": "add_shape", "params": {"kind": "arrow", "start": 1, "id": "arrow"}},
        {"name": "add_clip", "params": {"assetId": "asset_1", "type": "audio", "start": 0, "id": "snd"}},
        {"name": "add_marker", "params": {"time": 5, "label": "cut here", "id": "m1"}},
    ]})
    store.set_ui({"playhead": 3.2}, source="gui", broadcast=False)
    t = await store.execute("get_timeline")
    assert t["project"] == {"id": store.project["id"], "name": "Untitled", "width": 1920, "height": 1080,
                            "fps": 30, "duration": 30.0, "backgroundColor": "#000000"}
    assert t["assets"] == [{"id": "asset_1", "kind": "video", "name": "clip.mp4", "duration": 30.0,
                            "width": 1280, "height": 720, "usedBy": 2}]
    base = t["tracks"][0]
    assert base["id"] == "base" and base["index"] == 0 and base["locked"] is False
    assert base["clips"] == [{"id": "rec", "type": "video", "name": "clip.mp4", "start": 0.0, "end": 10.0,
                              "duration": 10, "assetId": "asset_1", "trimStart": 0.0, "speed": 1.0,
                              "label": "clip.mp4", "animated": ["scale", "x", "y"],
                              "transitionIn": "fade", "transitionOut": None}]
    clips = {c["id"]: c for tr in t["tracks"] for c in tr["clips"]}
    assert clips["title"]["label"] == "A" * 60 and clips["arrow"]["label"] == "arrow"
    assert "transitionIn" not in clips["snd"] and clips["snd"]["speed"] == 1.0
    assert t["markers"] == [{"id": "m1", "time": 5, "label": "cut here"}]
    assert t["ui"]["playhead"] == 3.2


async def test_get_timeline_lists_only_changed_look_and_sound(store):
    put_asset(store)
    await store.execute("batch", {"commands": [
        {"name": "add_clip", "params": {"assetId": "asset_1", "id": "plain"}},
        {"name": "add_clip", "params": {"assetId": "asset_1", "start": 10, "id": "edited", "props": {
            "scale": 0.5, "y": 200, "effects": {"saturation": 0}, "crop": {"left": 0.1},
            "volume": 0.5, "muted": True, "audioFadeOut": 1}}},
        {"name": "add_text", "params": {"content": "Hi", "id": "title", "style": {"fontSize": 40}}},
    ]})
    clips = {c["id"]: c for tr in (await store.execute("get_timeline"))["tracks"] for c in tr["clips"]}
    assert clips["plain"] == {"id": "plain", "type": "video", "name": "clip.mp4", "start": 0.0, "end": 10.0,
                              "duration": 10.0, "assetId": "asset_1", "trimStart": 0.0, "speed": 1.0,
                              "label": "clip.mp4", "animated": [], "transitionIn": None, "transitionOut": None}
    edited = clips["edited"]
    assert {k: edited[k] for k in edited if k not in clips["plain"]} == {
        "y": 200, "scale": 0.5, "crop": {"left": 0.1, "top": 0, "right": 0, "bottom": 0},
        "effects": {"saturation": 0}, "volume": 0.5, "muted": True, "audioFadeOut": 1}
    assert "fontSize" not in clips["title"] and "x" not in clips["title"] and "box" not in clips["title"]
