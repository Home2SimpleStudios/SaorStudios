from conftest import expect_error, undo_restores


async def test_add_marker_defaults_and_sorting(store):
    first = (await store.execute("add_marker", {"time": 5}))["markerId"]
    assert first.startswith("marker_")
    assert await store.execute("add_marker", {"time": 1, "label": "Intro", "color": "#00ff00", "id": "m1"}) == {
        "markerId": "m1"}
    assert store.project["markers"] == [
        {"id": "m1", "time": 1, "label": "Intro", "color": "#00ff00"},
        {"id": first, "time": 5, "label": "", "color": "#f5a524"}]
    await expect_error(store, "conflict", "add_marker", {"time": 2, "id": "m1"}, "already used")
    await expect_error(store, "invalid_params", "add_marker", {"time": -1}, "below the minimum")
    await expect_error(store, "invalid_params", "add_marker", {"time": 1, "color": "red"}, "does not match")


async def test_update_marker(store):
    await store.execute("add_marker", {"time": 1, "id": "a"})
    await store.execute("add_marker", {"time": 2, "id": "b"})
    assert await store.execute("update_marker", {"markerId": "a", "patch": {"time": 3, "label": "end"}}) == {
        "markerId": "a"}
    assert [(m["id"], m["label"]) for m in store.project["markers"]] == [("b", ""), ("a", "end")]
    await expect_error(store, "invalid_params", "update_marker", {"markerId": "a", "patch": {}}, "patch is empty")
    await expect_error(store, "not_found", "update_marker", {"markerId": "zz", "patch": {"time": 1}}, "b, a")


async def test_remove_marker(store):
    await store.execute("add_marker", {"time": 1, "id": "a"})
    assert await undo_restores(store, "remove_marker", {"markerId": "a"}) == {"markerId": "a"}
    assert store.project["markers"] == []
    await expect_error(store, "not_found", "remove_marker", {"markerId": "a"}, "no markers yet")


async def test_markers_in_batch(store):
    await store.execute("batch", {"commands": [
        {"name": "add_marker", "params": {"time": 4, "id": "chapter"}},
        {"name": "update_marker", "params": {"markerId": "chapter", "patch": {"label": "Chapter 2"}}},
    ]})
    assert store.project["markers"][0]["label"] == "Chapter 2" and len(store.history.undo_stack) == 1
