import pytest

from saor.core.timing import resolve_visual
from conftest import clip_of, expect_error, put_asset, undo_restores


def kf(time, value, easing="linear"):
    return {"time": time, "value": value, "easing": easing}


async def shape(store, **params):
    return (await store.execute("add_shape", {"kind": "rect", "id": "s", **params}))["clipId"]


async def lock_all(store):
    for track in store.project["tracks"]:
        await store.execute("update_track", {"trackId": track["id"], "patch": {"locked": True}})


# ------------------------------------------------------------------ keyframes

async def test_set_keyframe_sorts_and_replaces(store):
    await shape(store)
    await store.execute("set_keyframe", {"clipId": "s", "property": "x", "time": 2, "value": 100})
    r = await store.execute("set_keyframe", {"clipId": "s", "property": "x", "time": 0, "value": 0, "easing": "easeOut"})
    assert r == {"clipId": "s", "property": "x", "keyframes": [kf(0, 0, "easeOut"), kf(2, 100)]}
    await store.execute("set_keyframe", {"clipId": "s", "property": "x", "time": 2.0000001, "value": 50})
    assert clip_of(store, "s")["keyframes"]["x"] == [kf(0, 0, "easeOut"), kf(2.0000001, 50)]
    await store.execute("set_keyframe", {"clipId": "s", "property": "opacity", "time": 9, "value": 0})  # past the end
    assert clip_of(store, "s")["keyframes"]["opacity"] == [kf(9, 0)]


async def test_set_keyframe_warns_about_a_time_past_the_clip_end(store):
    await shape(store, start=6, duration=5)                          # timeline 6-11 s
    r = await store.execute("set_keyframe", {"clipId": "s", "property": "x", "time": 11, "value": 1})
    assert r["keyframes"] == [kf(11, 1)]                             # still accepted
    (warning,) = r["warnings"]
    assert "time 11s" in warning and "5s long" in warning and "clip's start" in warning and "6s" in warning
    for t in (0, 5, 5.0000001):                                      # inside the clip (EPS tolerance): no warning
        r = await store.execute("set_keyframe", {"clipId": "s", "property": "y", "time": t, "value": 1})
        assert "warnings" not in r


async def test_batch_results_are_snapshots(store):
    await shape(store)
    r = await store.execute("batch", {"commands": [
        {"name": "set_keyframe", "params": {"clipId": "s", "property": "x", "time": 0, "value": 0}},
        {"name": "set_keyframe", "params": {"clipId": "s", "property": "x", "time": 1, "value": 10}},
    ]})
    assert r["results"][0]["keyframes"] == [kf(0, 0)]
    assert r["results"][1]["keyframes"] == [kf(0, 0), kf(1, 10)]


async def test_set_keyframe_errors(store):
    await shape(store)
    await expect_error(store, "invalid_params", "set_keyframe",
                       {"clipId": "s", "property": "opacity", "time": 0, "value": 2}, "above the maximum 1")
    await expect_error(store, "invalid_params", "set_keyframe",
                       {"clipId": "s", "property": "volume", "time": 0, "value": 1}, "not one of")
    await expect_error(store, "invalid_params", "set_keyframe",
                       {"clipId": "s", "property": "x", "time": 0, "value": 1, "easing": "bounce"}, "not one of")
    await expect_error(store, "not_found", "set_keyframe", {"clipId": "q", "property": "x", "time": 0, "value": 1})
    put_asset(store, kind="audio", hasVideo=False)
    await store.execute("add_clip", {"assetId": "asset_1", "id": "snd"})
    await expect_error(store, "invalid_params", "set_keyframe",
                       {"clipId": "snd", "property": "x", "time": 0, "value": 1}, "only video, image, text and shape")
    await lock_all(store)
    await expect_error(store, "locked", "set_keyframe", {"clipId": "s", "property": "x", "time": 0, "value": 1})


async def test_remove_keyframe(store):
    await shape(store)
    for t in (0, 1):
        await store.execute("set_keyframe", {"clipId": "s", "property": "y", "time": t, "value": t * 10})
    r = await store.execute("remove_keyframe", {"clipId": "s", "property": "y", "time": 1})
    assert r == {"clipId": "s", "property": "y", "keyframes": [kf(0, 0)]}
    err = await expect_error(store, "not_found", "remove_keyframe", {"clipId": "s", "property": "y", "time": 0.5},
                             "Existing y keyframe times: 0")
    assert err.details["times"] == [0]
    await store.execute("remove_keyframe", {"clipId": "s", "property": "y", "time": 0})
    assert clip_of(store, "s")["keyframes"] == {}
    await expect_error(store, "not_found", "remove_keyframe", {"clipId": "s", "property": "y", "time": 0}, "none")
    await lock_all(store)
    await expect_error(store, "locked", "remove_keyframe", {"clipId": "s", "property": "y", "time": 0})


async def test_clear_keyframes(store):
    await shape(store)
    for prop in ("x", "scale", "rotation"):
        await store.execute("set_keyframe", {"clipId": "s", "property": prop, "time": 0, "value": 1})
    assert await store.execute("clear_keyframes", {"clipId": "s", "property": "x"}) == {"clipId": "s", "cleared": ["x"]}
    assert await store.execute("clear_keyframes", {"clipId": "s", "property": "x"}) == {"clipId": "s", "cleared": []}
    r = await undo_restores(store, "clear_keyframes", {"clipId": "s"})
    assert sorted(r["cleared"]) == ["rotation", "scale"] and clip_of(store, "s")["keyframes"] == {}
    await expect_error(store, "not_found", "clear_keyframes", {"clipId": "q"})
    await lock_all(store)
    await expect_error(store, "locked", "clear_keyframes", {"clipId": "s"})


# ------------------------------------------------------------------ add_zoom

async def test_add_zoom_on_full_frame_video_clamps_to_edges(store):
    put_asset(store, duration=20.0)                                # 1280x720 fills the 1920x1080 frame
    await store.execute("add_clip", {"assetId": "asset_1", "start": 2, "id": "rec"})
    r = await store.execute("add_zoom", {"clipId": "rec", "start": 3, "duration": 4, "scale": 2,
                                         "focusX": 1800, "focusY": 1000})
    assert r["keyframes"]["scale"] == [kf(1, 1.0, "easeInOut"), kf(1.6, 2.0), kf(4.4, 2.0, "easeInOut"), kf(5, 1.0)]
    assert [k["value"] for k in r["keyframes"]["x"]] == [960, 0, 0, 960]       # wants -720, clamped to 0
    assert [k["value"] for k in r["keyframes"]["y"]] == [540, 0, 0, 540]       # wants -380, clamped to 0
    clip = clip_of(store, "rec")
    mid = resolve_visual(clip, 5, store.project)
    assert mid["scale"] == 2 and mid["x"] - 1920 * 2 / 2 == pytest.approx(-1920)  # right edge sits at the frame edge
    assert resolve_visual(clip, 7.5, store.project)["scale"] == 1


async def test_add_zoom_unclamped_shape_hold_and_replacing(store):
    await shape(store, duration=10)
    await store.execute("set_keyframe", {"clipId": "s", "property": "x", "time": 3, "value": 500})
    await store.execute("set_keyframe", {"clipId": "s", "property": "x", "time": 9, "value": 700})
    r = await store.execute("add_zoom", {"clipId": "s", "start": 2, "duration": 2, "scale": 2, "focusX": 1000,
                                         "focusY": 540, "rampDuration": 0.5, "easing": "linear", "zoomOut": False})
    x0 = 500  # x at local 2 holds the first keyframe value
    assert r["keyframes"]["x"] == [kf(2, x0), kf(2.5, 960 + (x0 - 1000) * 2), kf(9, 700)]  # t=3 replaced, t=9 kept
    assert r["keyframes"]["scale"] == [kf(2, 1.0), kf(2.5, 2.0)]


async def test_add_zoom_short_duration_shrinks_ramp(store):
    await shape(store)
    r = await store.execute("add_zoom", {"clipId": "s", "start": 1, "duration": 0.5, "scale": 1.5,
                                         "focusX": 960, "focusY": 540})
    assert [k["time"] for k in r["keyframes"]["scale"]] == [1, 1.25, 1.5]


async def test_add_zoom_errors(store):
    await shape(store, start=1, duration=4)
    await expect_error(store, "invalid_params", "add_zoom", {"clipId": "s", "start": 0.5, "duration": 1, "scale": 2,
                                                             "focusX": 0, "focusY": 0}, "not inside clip")
    await expect_error(store, "invalid_params", "add_zoom", {"clipId": "s", "start": 4, "duration": 2, "scale": 2,
                                                             "focusX": 0, "focusY": 0}, "not inside clip")
    await expect_error(store, "invalid_params", "add_zoom", {"clipId": "s", "start": 1, "duration": 2, "scale": 1,
                                                             "focusX": 0, "focusY": 0}, "below the minimum")
    await store.execute("update_clip", {"clipId": "s", "patch": {"scale": 10}})
    await expect_error(store, "invalid_params", "add_zoom", {"clipId": "s", "start": 1, "duration": 2, "scale": 20,
                                                             "focusX": 0, "focusY": 0}, "maximum scale 100")
    await lock_all(store)
    await expect_error(store, "locked", "add_zoom", {"clipId": "s", "start": 1, "duration": 2, "scale": 2,
                                                     "focusX": 0, "focusY": 0})


# ------------------------------------------------------------------ transitions

async def test_set_transition(store):
    await shape(store, duration=0.4)
    r = await store.execute("set_transition", {"clipId": "s", "which": "both", "type": "slide-left"})
    assert r == {"clipId": "s", "transitionIn": {"type": "slide-left", "duration": 0.4},
                 "transitionOut": {"type": "slide-left", "duration": 0.4}}         # 0.5 shortened to fit
    r = await store.execute("set_transition", {"clipId": "s", "which": "in", "type": None})
    assert r["transitionIn"] is None and r["transitionOut"]["type"] == "slide-left"
    r = await store.execute("set_transition", {"clipId": "s", "which": "out", "type": "zoom", "duration": 0.1})
    assert r["transitionOut"] == {"type": "zoom", "duration": 0.1}


async def test_set_transition_errors(store):
    await shape(store)
    await expect_error(store, "invalid_params", "set_transition", {"clipId": "s", "which": "in", "type": "wipe"})
    await expect_error(store, "invalid_params", "set_transition", {"clipId": "s", "which": "in"}, "'type'")
    await expect_error(store, "invalid_params", "set_transition",
                       {"clipId": "s", "which": "in", "type": "fade", "duration": 0})
    await expect_error(store, "not_found", "set_transition", {"clipId": "q", "which": "in", "type": "fade"})
    await lock_all(store)
    await expect_error(store, "locked", "set_transition", {"clipId": "s", "which": "in", "type": "fade"})


async def test_animation_batch_with_chosen_ids_is_one_undo_step(store):
    before_tracks = store.project["tracks"]
    await store.execute("batch", {"commands": [
        {"name": "add_text", "params": {"content": "Hi", "id": "t", "duration": 3}},
        {"name": "set_keyframe", "params": {"clipId": "t", "property": "opacity", "time": 0, "value": 0}},
        {"name": "set_keyframe", "params": {"clipId": "t", "property": "opacity", "time": 1, "value": 1}},
        {"name": "add_zoom", "params": {"clipId": "t", "start": 1, "duration": 2, "scale": 1.5,
                                        "focusX": 960, "focusY": 540}},
        {"name": "set_transition", "params": {"clipId": "t", "which": "out", "type": "fade"}},
    ]})
    assert sorted(clip_of(store, "t")["keyframes"]) == ["opacity", "scale", "x", "y"]
    await store.execute("undo")
    assert store.project["tracks"] == before_tracks
