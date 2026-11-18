from conftest import expect_error, track_of, undo_restores


async def three_tracks(store):
    await store.execute("batch", {"commands": [
        {"name": "add_track", "params": {"id": "a"}},
        {"name": "add_track", "params": {"id": "b"}},
        {"name": "add_track", "params": {"id": "c"}},
    ]})


def order(store):
    return [t["id"] for t in store.project["tracks"]]


async def test_add_track_index_and_errors(store):
    await three_tracks(store)
    assert await store.execute("add_track", {"index": 0, "id": "z", "name": "Bottom"}) == {"trackId": "z", "index": 0}
    assert order(store) == ["z", "a", "b", "c"]
    await expect_error(store, "invalid_params", "add_track", {"index": 9}, "out of range 0..4")
    await expect_error(store, "invalid_params", "add_track", {"index": -1}, "below the minimum 0")
    await expect_error(store, "conflict", "add_track", {"id": "a"}, "already used")


async def test_update_track_flags_and_lock_round_trip(store):
    await three_tracks(store)
    r = await store.execute("update_track", {"trackId": "b", "patch": {"name": "Music", "muted": True,
                                                                         "hidden": True, "locked": True}})
    assert r == {"trackId": "b"}
    track = track_of(store, "b")
    assert (track["name"], track["muted"], track["hidden"], track["locked"]) == ("Music", True, True, True)
    await expect_error(store, "locked", "add_text", {"content": "x", "trackId": "b"}, "update_track")
    await store.execute("update_track", {"trackId": "b", "patch": {"locked": False}})  # works while locked
    await store.execute("add_text", {"content": "x", "trackId": "b"})


async def test_update_track_errors(store):
    await three_tracks(store)
    await expect_error(store, "invalid_params", "update_track", {"trackId": "a", "patch": {}}, "patch is empty")
    await expect_error(store, "invalid_params", "update_track", {"trackId": "a", "patch": {"name": ""}})
    await expect_error(store, "invalid_params", "update_track", {"trackId": "a", "patch": {"solo": True}}, "unknown field")
    await expect_error(store, "not_found", "update_track", {"trackId": "q", "patch": {"muted": True}}, "a, b, c")


async def test_move_track(store):
    await three_tracks(store)
    assert await store.execute("move_track", {"trackId": "a", "index": 2}) == {"trackId": "a", "index": 2}
    assert order(store) == ["b", "c", "a"]
    await store.execute("move_track", {"trackId": "a", "index": 0})
    assert order(store) == ["a", "b", "c"]
    await store.execute("update_track", {"trackId": "c", "patch": {"locked": True}})
    await store.execute("move_track", {"trackId": "c", "index": 0})     # locked tracks can be reordered
    assert order(store) == ["c", "a", "b"]
    await expect_error(store, "invalid_params", "move_track", {"trackId": "a", "index": 3}, "out of range 0..2")
    await expect_error(store, "invalid_params", "move_track", {"trackId": "a", "index": -1})
    await expect_error(store, "not_found", "move_track", {"trackId": "q", "index": 0})


async def test_remove_track(store):
    await three_tracks(store)
    clip = (await store.execute("add_text", {"content": "x", "trackId": "b"}))["clipId"]
    assert await store.execute("remove_track", {"trackId": "a"}) == {"trackId": "a", "removedClipIds": []}
    err = await expect_error(store, "conflict", "remove_track", {"trackId": "b"}, "removeClips=true")
    assert err.details == {"clipIds": [clip]}
    r = await undo_restores(store, "remove_track", {"trackId": "b", "removeClips": True})
    assert r == {"trackId": "b", "removedClipIds": [clip]} and order(store) == ["c"]
    await store.execute("update_track", {"trackId": "c", "patch": {"locked": True}})
    await expect_error(store, "locked", "remove_track", {"trackId": "c"})
    await expect_error(store, "not_found", "remove_track", {"trackId": "b"})
