import pytest

from saor.core.model import validate_project
from saor.render.text import layout
from conftest import clip_of, expect_error, put_asset, track_of, undo_restores


async def text(store, **params):
    return await store.execute("add_text", {"content": "Hi", **params})


async def lock(store, track_id, locked=True):
    await store.execute("update_track", {"trackId": track_id, "patch": {"locked": locked}})


async def video(store, **params):
    if not store.project["assets"]:
        put_asset(store, duration=10.0)
    return await store.execute("add_clip", {"assetId": "asset_1", **params})


# ------------------------------------------------------------------ add_text / add_shape

async def test_add_text_with_style_position_and_id(store):
    r = await store.execute("add_text", {"content": "Hello\nworld", "x": 100, "y": 900, "id": "title",
                                         "start": 1, "duration": 3,
                                         "style": {"fontSize": 48, "background": {"color": "#ff0000"}}})
    assert {k: v for k, v in r.items() if k != "box"} == {
        "clipId": "title", "trackId": r["trackId"], "type": "text", "start": 1, "duration": 3}
    clip = clip_of(store, "title")
    assert clip["text"]["content"] == "Hello\nworld" and clip["text"]["fontSize"] == 48
    assert clip["text"]["background"] == {"color": "#ff0000", "padding": 24, "radius": 12}
    assert (clip["x"], clip["y"]) == (100, 900) and clip["text"]["fontFamily"] == "Inter"


async def test_add_text_defaults_and_errors(store):
    r = await text(store)
    clip = clip_of(store, r["clipId"])
    assert (clip["x"], clip["y"], clip["duration"]) == (960, 540, 5.0)
    await expect_error(store, "invalid_params", "add_text", {"content": "x", "style": {"content": "y"}}, "unknown field")
    await expect_error(store, "invalid_params", "add_text", {}, "missing required field 'content'")
    await expect_error(store, "conflict", "add_text", {"content": "x", "trackId": r["trackId"], "start": 1})
    await expect_error(store, "conflict", "add_text", {"content": "x", "id": r["clipId"]}, "already used")
    await lock(store, r["trackId"])
    await expect_error(store, "locked", "add_text", {"content": "x", "trackId": r["trackId"]})
    await expect_error(store, "not_found", "add_text", {"content": "x", "trackId": "nope"})


@pytest.mark.parametrize("name, params, fragment", [
    ("add_clip", {"type": "text", "props": {"opacity": 2}}, "params.props.opacity: 2 is above the maximum 1"),
    ("add_clip", {"type": "text", "props": {"text": {"colour": "#fff"}}}, "unknown field 'colour'"),
    ("add_clip", {"type": "text", "props": {"crop": "none"}}, "params.props.crop: expected object"),
    ("add_clip", {"type": "text", "props": {"volume": 1}}, "do not apply to text clip"),
    ("add_clip", {"type": "text", "props": {"start": 3}}, "props cannot set start"),
    ("add_text", {"content": "x", "style": {"fontSize": 0}}, "params.style.fontSize: 0 is below the minimum 1"),
    ("add_text", {"content": "x", "style": {"shadow": {"blur": "big"}}}, "params.style.shadow.blur: expected number"),
])
async def test_compact_props_and_style_are_still_fully_validated(store, name, params, fragment):
    await expect_error(store, "invalid_params", name, params, fragment)


@pytest.mark.parametrize("name, params, fragment", [
    ("remove_clips", {"clipIds": ["c"] * 501}, "at most 500"),
    ("trim_clip", {"clipId": "c", "end": 1_000_001}, "above the maximum 1000000"),
])
async def test_schema_limits(store, name, params, fragment):
    await expect_error(store, "invalid_params", name, params, fragment)


async def test_add_text_skips_locked_tracks_when_placing(store):
    r = await text(store, start=0)
    await lock(store, r["trackId"])
    second = await text(store, start=10)
    assert second["trackId"] != r["trackId"]


async def test_add_shape_defaults_per_kind(store):
    rect = await store.execute("add_shape", {"kind": "rect", "radius": 20, "fill": "#00ff00"})
    assert clip_of(store, rect["clipId"])["shape"] == {
        "kind": "rect", "width": 400, "height": 225, "fill": "#00ff00", "stroke": None, "strokeWidth": 0, "radius": 20}
    arrow = await store.execute("add_shape", {"kind": "arrow", "width": 300, "x": 10, "y": 20, "id": "arr"})
    shape = clip_of(store, "arr")["shape"]
    assert shape == {"kind": "arrow", "width": 300, "height": 40, "fill": None, "stroke": "#ffffff",
                     "strokeWidth": 8, "radius": 0}
    assert arrow["type"] == "shape" and clip_of(store, "arr")["name"] == "Shape"
    await expect_error(store, "invalid_params", "add_shape", {"kind": "star"}, "not one of")
    await expect_error(store, "invalid_params", "add_shape", {"kind": "rect", "width": 0}, "below the minimum")


# ------------------------------------------------------------------ box (drawn rect)

def image(store):
    put_asset(store, kind="image", name="logo.png", width=400, height=200, duration=None, fps=None,
              hasVideo=False, hasAudio=False)


async def test_box_of_image_follows_scale_and_crop(store):
    image(store)
    r = await store.execute("add_clip", {"assetId": "asset_1", "id": "logo"})
    assert r["box"] == {"left": 0, "top": 60, "width": 1920, "height": 960}      # fitted to the frame
    r = await store.execute("update_clip", {"clipId": "logo", "patch": {"scale": 0.25, "x": 300}})
    assert r == {"clipId": "logo", "box": {"left": 60, "top": 420, "width": 480, "height": 240}}
    await store.execute("update_clip", {"clipId": "logo", "patch": {
        "scale": 1, "x": 960, "crop": {"left": 0.25, "right": 0.25, "top": 0.1}}})
    r = await store.execute("get_clip", {"clipId": "logo"})
    assert r["box"] == {"left": 480, "top": 156, "width": 960, "height": 864}


async def test_box_of_shape_uses_first_keyframe(store):
    r = await store.execute("add_shape", {"kind": "rect", "width": 300, "height": 100, "x": 200, "y": 150,
                                          "id": "s"})
    assert r["box"] == {"left": 50, "top": 100, "width": 300, "height": 100}
    await store.execute("set_keyframe", {"clipId": "s", "property": "x", "time": 1, "value": 500})
    assert (await store.execute("get_clip", {"clipId": "s"}))["box"]["left"] == 350


async def test_box_of_text_is_its_layout_centred_on_x_y(store):
    r = await store.execute("add_text", {"content": "Title\nline two", "x": 400, "y": 300, "id": "t"})
    lay = layout(clip_of(store, "t")["text"], store.services.fonts)
    assert r["box"] == {"left": round(400 - lay["width"] / 2, 2), "top": round(300 - lay["height"] / 2, 2),
                        "width": round(lay["width"], 2), "height": round(lay["height"], 2)}
    assert lay["width"] > 0 and lay["height"] > 0


async def test_no_box_without_a_known_size(store):
    await video(store, type="audio", id="snd")
    assert "box" not in await store.execute("get_clip", {"clipId": "snd"})
    store.services.text_size = None                     # no render extension
    assert "box" not in await text(store)
    store.services = None                               # a store without services at all
    r = await text(store, id="bare")
    assert "box" not in r and "box" not in await store.execute("get_clip", {"clipId": "bare"})


# ------------------------------------------------------------------ flipX (mirror)

async def timeline_clip(store, clip_id):
    return next(c for tr in (await store.execute("get_timeline"))["tracks"] for c in tr["clips"] if c["id"] == clip_id)


async def test_flip_x_mirrors_in_place_and_undoes(store):
    image(store)
    crop = {"left": 0.3, "top": 0.1, "right": 0.05, "bottom": 0}       # uneven on purpose
    r = await store.execute("add_clip", {"assetId": "asset_1", "id": "logo", "props": {"scale": 0.5, "crop": crop}})
    box = r["box"]
    assert clip_of(store, "logo")["flipX"] is False and "flipX" not in await timeline_clip(store, "logo")
    assert await store.execute("update_clip", {"clipId": "logo", "patch": {"flipX": True}}) == {
        "clipId": "logo", "box": box}                                   # the visible rect does not move
    assert (await store.execute("get_clip", {"clipId": "logo"}))["clip"]["flipX"] is True
    assert (await timeline_clip(store, "logo"))["flipX"] is True
    await store.execute("update_clip", {"clipId": "logo", "patch": {"flipX": False}})
    assert "flipX" not in await timeline_clip(store, "logo")
    await store.execute("undo")
    assert clip_of(store, "logo")["flipX"] is True
    await store.execute("redo")
    assert clip_of(store, "logo")["flipX"] is False
    await undo_restores(store, "update_clip", {"clipId": "logo", "patch": {"flipX": True, "rotation": 30}})


async def test_flip_x_through_add_clip_props_and_on_every_visual_type(store):
    image(store)
    await store.execute("add_clip", {"assetId": "asset_1", "id": "img", "props": {"flipX": True}})
    await store.execute("add_text", {"content": "Hi", "id": "t"})
    await store.execute("add_shape", {"kind": "arrow", "id": "arrow"})
    for clip_id in ("t", "arrow"):
        await store.execute("update_clip", {"clipId": clip_id, "patch": {"flipX": True}})
    assert [clip_of(store, c)["flipX"] for c in ("img", "t", "arrow")] == [True, True, True]


async def test_flip_x_errors(store):
    await video(store, type="audio", id="snd")
    await expect_error(store, "invalid_params", "update_clip", {"clipId": "snd", "patch": {"flipX": True}},
                       "do not apply to audio clip")
    t = await text(store)
    await expect_error(store, "invalid_params", "update_clip", {"clipId": t["clipId"], "patch": {"flipX": "yes"}},
                       "flipX")
    await expect_error(store, "invalid_params", "set_keyframe",
                       {"clipId": t["clipId"], "property": "flipX", "time": 0, "value": 1}, "property")


async def test_split_and_duplicate_keep_the_flip(store):
    await text(store, id="t")
    await store.execute("update_clip", {"clipId": "t", "patch": {"flipX": True}})
    await store.execute("split_clip", {"clipId": "t", "time": 2, "rightId": "t2"})
    copies = (await store.execute("duplicate_clips", {"clipIds": ["t2"]}))["clipIds"]
    assert [clip_of(store, c)["flipX"] for c in ("t", "t2", copies["t2"])] == [True, True, True]


# ------------------------------------------------------------------ update_clip timing

async def test_update_clip_timing_fields(store):
    a = await text(store, start=0, duration=2)
    b = await text(store, trackId=a["trackId"], start=4, duration=2)
    await store.execute("update_clip", {"clipId": a["clipId"], "patch": {"start": 7}})
    assert [c["id"] for c in track_of(store, a["trackId"])["clips"]] == [b["clipId"], a["clipId"]]
    await expect_error(store, "conflict", "update_clip", {"clipId": b["clipId"], "patch": {"duration": 4}})
    await store.execute("update_clip", {"clipId": b["clipId"], "patch": {"duration": 3}})
    assert clip_of(store, b["clipId"])["duration"] == 3
    await expect_error(store, "invalid_params", "update_clip",
                       {"clipId": a["clipId"], "patch": {"speed": 2}}, "only apply to video and audio")


async def test_update_clip_duration_clamps_transitions_and_fades(store):
    v = await video(store, props={"transitionIn": {"type": "fade", "duration": 3}, "audioFadeOut": 4})
    await store.execute("update_clip", {"clipId": v["clipId"], "patch": {"duration": 2}})
    clip = clip_of(store, v["clipId"])
    assert clip["transitionIn"]["duration"] == 2 and clip["audioFadeOut"] == 2
    # A value set explicitly in the same patch is validated, not clamped.
    await expect_error(store, "invalid_params", "update_clip", {"clipId": v["clipId"], "patch": {
        "duration": 1, "transitionOut": {"type": "fade", "duration": 1.5}}}, "exceeds clip duration")


async def test_update_clip_keeps_the_asset_invariant(store):
    v = await video(store, duration=5)
    await store.execute("update_clip", {"clipId": v["clipId"], "patch": {"trimStart": 5}})
    await expect_error(store, "invalid_params", "update_clip",
                       {"clipId": v["clipId"], "patch": {"trimStart": 6}}, "exceeds the asset length")
    await expect_error(store, "invalid_params", "update_clip",
                       {"clipId": v["clipId"], "patch": {"speed": 1.5}}, "exceeds the asset length")


# ------------------------------------------------------------------ move_clip / move_clips

async def test_move_clip_in_time_and_across_tracks(store):
    a = await text(store, start=0, duration=2)
    other = (await store.execute("add_track", {"id": "t2"}))["trackId"]
    r = await store.execute("move_clip", {"clipId": a["clipId"], "start": 5})
    assert r == {"clipId": a["clipId"], "trackId": a["trackId"], "start": 5}
    r = await store.execute("move_clip", {"clipId": a["clipId"], "trackId": other})
    assert r == {"clipId": a["clipId"], "trackId": "t2", "start": 5}
    assert track_of(store, a["trackId"])["clips"] == [] and clip_of(store, a["clipId"])["start"] == 5


async def test_move_clip_errors(store):
    a = await text(store, start=0, duration=2)
    b = await text(store, trackId=a["trackId"], start=4, duration=2)
    err = await expect_error(store, "conflict", "move_clip", {"clipId": a["clipId"], "start": 3})
    assert err.details == {"blockingClipId": b["clipId"], "freeRanges": [[0.0, 4.0], [6.0, None]]}
    await expect_error(store, "invalid_params", "move_clip", {"clipId": a["clipId"]}, "give start and/or trackId")
    await expect_error(store, "not_found", "move_clip", {"clipId": "ghost", "start": 1})
    await expect_error(store, "not_found", "move_clip", {"clipId": a["clipId"], "trackId": "ghost"})
    other = (await store.execute("add_track", {}))["trackId"]
    await lock(store, other)
    await expect_error(store, "locked", "move_clip", {"clipId": a["clipId"], "trackId": other})
    await lock(store, other, False)
    await lock(store, a["trackId"])
    await expect_error(store, "locked", "move_clip", {"clipId": a["clipId"], "trackId": other})


async def test_move_clips_swaps_and_group_shifts(store):
    a = await text(store, start=0, duration=2)
    b = await text(store, trackId=a["trackId"], start=2, duration=2)
    r = await store.execute("move_clips", {"moves": [{"clipId": a["clipId"], "start": 2},
                                                     {"clipId": b["clipId"], "start": 0}]})
    assert r["moved"] == [{"clipId": a["clipId"], "trackId": a["trackId"], "start": 2},
                          {"clipId": b["clipId"], "trackId": a["trackId"], "start": 0}]
    assert [c["id"] for c in track_of(store, a["trackId"])["clips"]] == [b["clipId"], a["clipId"]]
    # shift both right by 1: b would overlap a's old position, but not the final one
    await store.execute("move_clips", {"moves": [{"clipId": b["clipId"], "start": 1},
                                                 {"clipId": a["clipId"], "start": 3}]})
    validate_project(store.project)


async def test_move_clips_errors(store):
    a = await text(store, start=0, duration=2)
    b = await text(store, trackId=a["trackId"], start=2, duration=2)
    await expect_error(store, "conflict", "move_clips", {"moves": [{"clipId": a["clipId"], "start": 1},
                                                                   {"clipId": b["clipId"], "start": 2.5}]})
    await expect_error(store, "invalid_params", "move_clips", {"moves": [{"clipId": a["clipId"], "start": 1},
                                                                         {"clipId": a["clipId"], "start": 2}]},
                       "listed twice")
    await expect_error(store, "invalid_params", "move_clips", {"moves": []}, "at least 1")
    await lock(store, a["trackId"])
    await expect_error(store, "locked", "move_clips", {"moves": [{"clipId": a["clipId"], "start": 9}]})


# ------------------------------------------------------------------ trim_clip

async def test_trim_start_of_video_moves_trim_and_keyframes(store):
    v = await video(store, start=2, trimStart=1, duration=4)
    await store.execute("update_clip", {"clipId": v["clipId"], "patch": {"transitionOut": {"duration": 1}}})
    await store.execute("set_keyframe", {"clipId": v["clipId"], "property": "x", "time": 0, "value": 0})
    await store.execute("set_keyframe", {"clipId": v["clipId"], "property": "x", "time": 2, "value": 100})
    await store.execute("set_clip_speed", {"clipId": v["clipId"], "speed": 2, "keepDuration": True})
    r = await store.execute("trim_clip", {"clipId": v["clipId"], "start": 3})
    assert r == {"clipId": v["clipId"], "start": 3, "duration": 3, "trimStart": 3.0}
    frames = clip_of(store, v["clipId"])["keyframes"]["x"]
    # local 1 (timeline 3) was halfway: pinned at 0 with value 50; the old t=2 keyframe now at 1.
    assert frames == [{"time": 0.0, "value": 50.0, "easing": "linear"}, {"time": 1, "value": 100, "easing": "linear"}]


async def test_trim_errors_give_the_limits(store):
    v = await video(store, start=2, trimStart=1, duration=4)       # source 1..5 of 10
    err = await expect_error(store, "invalid_params", "trim_clip", {"clipId": v["clipId"], "start": 0.5})
    assert err.details == {"minStart": 1.0}
    err = await expect_error(store, "invalid_params", "trim_clip", {"clipId": v["clipId"], "end": 12})
    assert err.details == {"maxEnd": 11.0}
    await store.execute("trim_clip", {"clipId": v["clipId"], "start": 1, "end": 11})
    assert clip_of(store, v["clipId"])["trimStart"] == 0
    await expect_error(store, "invalid_params", "trim_clip", {"clipId": v["clipId"]}, "start and/or end")
    await expect_error(store, "invalid_params", "trim_clip", {"clipId": v["clipId"], "end": 1.001}, "minimum duration")
    await expect_error(store, "not_found", "trim_clip", {"clipId": "x", "end": 3})


async def test_trim_text_any_length_conflict_and_lock(store):
    a = await text(store, start=2, duration=2)
    b = await text(store, trackId=a["trackId"], start=6, duration=2)
    await store.execute("update_clip", {"clipId": a["clipId"], "patch": {"transitionIn": {"duration": 1.5}}})
    r = await store.execute("trim_clip", {"clipId": a["clipId"], "start": 0, "end": 1})
    assert r == {"clipId": a["clipId"], "start": 0, "duration": 1, "trimStart": 0.0}
    assert clip_of(store, a["clipId"])["transitionIn"]["duration"] == 1
    await expect_error(store, "conflict", "trim_clip", {"clipId": a["clipId"], "end": 7})
    await lock(store, b["trackId"])
    await expect_error(store, "locked", "trim_clip", {"clipId": a["clipId"], "end": 2})


# ------------------------------------------------------------------ split_clip

async def test_split_video_clip(store):
    v = await video(store, start=1, trimStart=2, duration=6, props={
        "transitionIn": {"type": "fade", "duration": 1}, "transitionOut": {"type": "zoom", "duration": 1},
        "audioFadeIn": 0.5, "audioFadeOut": 0.5})
    await store.execute("set_clip_speed", {"clipId": v["clipId"], "speed": 0.5, "keepDuration": True})
    await store.execute("set_keyframe", {"clipId": v["clipId"], "property": "opacity", "time": 4, "value": 0.2})
    r = await store.execute("split_clip", {"clipId": v["clipId"], "time": 3, "rightId": "tail"})
    assert r == {"leftId": v["clipId"], "rightId": "tail"}
    left, right = clip_of(store, v["clipId"]), clip_of(store, "tail")
    assert (left["start"], left["duration"], left["trimStart"]) == (1, 2, 2)
    assert (right["start"], right["duration"], right["trimStart"]) == (3, 4, 3.0)
    assert left["transitionIn"] and left["transitionOut"] is None and left["audioFadeOut"] == 0
    assert right["transitionIn"] is None and right["transitionOut"]["type"] == "zoom" and right["audioFadeIn"] == 0
    assert right["keyframes"]["opacity"] == [{"time": 2, "value": 0.2, "easing": "linear"}]
    assert left["keyframes"]["opacity"] == [{"time": 4, "value": 0.2, "easing": "linear"}]
    assert [c["id"] for c in track_of(store, v["trackId"])["clips"]] == [v["clipId"], "tail"]


async def test_split_errors(store):
    a = await text(store, start=0, duration=2)
    await expect_error(store, "invalid_params", "split_clip", {"clipId": a["clipId"], "time": 2}, "not inside")
    await expect_error(store, "invalid_params", "split_clip", {"clipId": a["clipId"], "time": 0}, "not inside")
    await expect_error(store, "conflict", "split_clip", {"clipId": a["clipId"], "time": 1, "rightId": a["clipId"]})
    await expect_error(store, "not_found", "split_clip", {"clipId": "x", "time": 1})
    await lock(store, a["trackId"])
    await expect_error(store, "locked", "split_clip", {"clipId": a["clipId"], "time": 1})


# ------------------------------------------------------------------ duplicate_clips

async def test_duplicate_places_after_original_or_elsewhere(store):
    a = await text(store, start=0, duration=2)
    b = await text(store, trackId=a["trackId"], start=2, duration=2)
    r = await store.execute("duplicate_clips", {"clipIds": [a["clipId"], b["clipId"]]})
    copy_a, copy_b = r["clipIds"][a["clipId"]], r["clipIds"][b["clipId"]]
    assert clip_of(store, copy_b)["start"] == 4                    # same track, after b
    assert copy_b in [c["id"] for c in track_of(store, a["trackId"])["clips"]]
    assert clip_of(store, copy_a)["start"] == 2                    # b is there -> new track on top
    assert store.project["tracks"][-1]["clips"][0]["id"] == copy_a
    dup = {k: v for k, v in clip_of(store, copy_a).items() if k not in ("id", "start")}
    assert dup == {k: v for k, v in clip_of(store, a["clipId"]).items() if k not in ("id", "start")}
    validate_project(store.project)


async def test_duplicate_with_offset_and_errors(store):
    a = await text(store, start=3, duration=1)
    r = await store.execute("duplicate_clips", {"clipIds": [a["clipId"]], "offset": -3})
    assert clip_of(store, r["clipIds"][a["clipId"]])["start"] == 0
    await expect_error(store, "invalid_params", "duplicate_clips", {"clipIds": [a["clipId"]], "offset": -4}, "before 0")
    await expect_error(store, "not_found", "duplicate_clips", {"clipIds": ["nope"]})
    await lock(store, a["trackId"])                                # copies avoid locked tracks
    r = await store.execute("duplicate_clips", {"clipIds": [a["clipId"]]})
    assert r["clipIds"][a["clipId"]] not in [c["id"] for c in track_of(store, a["trackId"])["clips"]]


# ------------------------------------------------------------------ set_clip_speed

async def test_speed_keeps_source_range_by_default(store):
    v = await video(store, duration=8, props={"transitionOut": {"type": "fade", "duration": 3}})
    await store.execute("set_keyframe", {"clipId": v["clipId"], "property": "scale", "time": 4, "value": 2})
    r = await store.execute("set_clip_speed", {"clipId": v["clipId"], "speed": 4})
    assert r == {"clipId": v["clipId"], "speed": 4, "duration": 2}
    clip = clip_of(store, v["clipId"])
    assert clip["keyframes"]["scale"][0]["time"] == 1 and clip["transitionOut"]["duration"] == 0.75
    r = await store.execute("set_clip_speed", {"clipId": v["clipId"], "speed": 1, "keepDuration": True})
    assert r["duration"] == 2


async def test_speed_round_trip_keeps_fades_and_transitions(store):
    # Regression (timeline report): fades must survive speed changes, not be dropped or lost to clamping.
    v = await video(store, duration=10, props={"audioFadeIn": 2, "audioFadeOut": 1,
                                               "transitionIn": {"type": "fade", "duration": 1.5}})
    await store.execute("set_clip_speed", {"clipId": v["clipId"], "speed": 10})
    clip = clip_of(store, v["clipId"])
    assert clip["duration"] == pytest.approx(1)
    assert (clip["audioFadeIn"], clip["audioFadeOut"]) == pytest.approx((0.2, 0.1))
    assert clip["transitionIn"]["duration"] == pytest.approx(0.15)
    await store.execute("set_clip_speed", {"clipId": v["clipId"], "speed": 1})
    clip = clip_of(store, v["clipId"])
    assert (clip["duration"], clip["audioFadeIn"], clip["audioFadeOut"]) == pytest.approx((10, 2, 1))
    assert clip["transitionIn"]["duration"] == pytest.approx(1.5)
    await store.execute("set_clip_speed", {"clipId": v["clipId"], "speed": 0.5, "keepDuration": True})
    clip = clip_of(store, v["clipId"])
    assert (clip["audioFadeIn"], clip["audioFadeOut"], clip["transitionIn"]["duration"]) == pytest.approx((2, 1, 1.5))


async def test_timing_edits_only_shorten_fades_that_no_longer_fit(store):
    v = await video(store, duration=10, props={"audioFadeIn": 2, "audioFadeOut": 1,
                                               "transitionIn": {"type": "fade", "duration": 1.5}})
    await store.execute("update_clip", {"clipId": v["clipId"], "patch": {"speed": 0.5, "duration": 4}})
    await store.execute("trim_clip", {"clipId": v["clipId"], "end": 3})
    clip = clip_of(store, v["clipId"])
    assert (clip["audioFadeIn"], clip["audioFadeOut"], clip["transitionIn"]["duration"]) == (2, 1, 1.5)
    await store.execute("update_clip", {"clipId": v["clipId"], "patch": {"duration": 1.2}})
    clip = clip_of(store, v["clipId"])
    assert (clip["audioFadeIn"], clip["audioFadeOut"], clip["transitionIn"]["duration"]) == (1.2, 1, 1.2)


async def test_speed_errors(store):
    v = await video(store, start=0, duration=8)
    t = await text(store, trackId=v["trackId"], start=9)
    await expect_error(store, "invalid_params", "set_clip_speed",
                       {"clipId": v["clipId"], "speed": 2, "keepDuration": True}, "max speed is 1.250x")
    await expect_error(store, "conflict", "set_clip_speed", {"clipId": v["clipId"], "speed": 0.5})
    await expect_error(store, "invalid_params", "set_clip_speed", {"clipId": t["clipId"], "speed": 2}, "only video and audio")
    await expect_error(store, "invalid_params", "set_clip_speed", {"clipId": v["clipId"], "speed": 11})
    await lock(store, v["trackId"])
    await expect_error(store, "locked", "set_clip_speed", {"clipId": v["clipId"], "speed": 2})


# ------------------------------------------------------------------ detach_audio

async def test_detach_audio_to_new_bottom_track(store):
    v = await video(store, start=1, trimStart=2, duration=5, props={"volume": 1.5, "audioFadeIn": 1})
    r = await store.execute("detach_audio", {"clipId": v["clipId"], "id": "voice"})
    assert r["clipId"] == v["clipId"] and r["audioClipId"] == "voice"
    assert store.project["tracks"][0]["id"] == r["trackId"] != v["trackId"]
    audio, vid = clip_of(store, "voice"), clip_of(store, v["clipId"])
    assert audio["type"] == "audio" and vid["muted"] is True and audio["muted"] is False
    for key in ("start", "duration", "trimStart", "speed", "volume", "audioFadeIn", "audioFadeOut", "assetId"):
        assert audio[key] == vid[key]


async def test_detach_audio_uses_nearest_free_track_below_or_given_track(store):
    put_asset(store)
    await store.execute("batch", {"commands": [
        {"name": "add_track", "params": {"id": "low"}},
        {"name": "add_track", "params": {"id": "mid"}},
        {"name": "add_track", "params": {"id": "top"}},
        {"name": "add_track", "params": {"id": "above"}},
        {"name": "add_clip", "params": {"assetId": "asset_1", "trackId": "top", "start": 0, "id": "v1"}},
        {"name": "add_text", "params": {"content": "busy", "trackId": "mid", "start": 0}},
    ]})
    assert (await store.execute("detach_audio", {"clipId": "v1"}))["trackId"] == "low"
    await store.execute("undo")
    assert (await store.execute("detach_audio", {"clipId": "v1", "trackId": "above"}))["trackId"] == "above"


async def test_detach_audio_errors(store):
    put_asset(store, hasAudio=False)
    v = await video(store)
    await expect_error(store, "invalid_state", "detach_audio", {"clipId": v["clipId"]}, "no audio")
    t = await text(store)
    await expect_error(store, "invalid_params", "detach_audio", {"clipId": t["clipId"]}, "needs a video clip")
    await expect_error(store, "not_found", "detach_audio", {"clipId": "nope"})


async def test_detach_audio_lock_and_conflict(store):
    v = await video(store, start=0)
    busy = await text(store, start=0, duration=1)                  # lands on a new top track
    await expect_error(store, "conflict", "detach_audio", {"clipId": v["clipId"], "trackId": busy["trackId"]})
    await lock(store, busy["trackId"])
    await expect_error(store, "locked", "detach_audio", {"clipId": v["clipId"], "trackId": busy["trackId"]})
    await lock(store, v["trackId"])
    await expect_error(store, "locked", "detach_audio", {"clipId": v["clipId"]})


# ------------------------------------------------------------------ get_clip

async def test_get_clip(store):
    v = await video(store, start=1)
    r = await store.execute("get_clip", {"clipId": v["clipId"]})
    assert r["clip"] == clip_of(store, v["clipId"]) and r["trackIndex"] == 0
    assert r["end"] == 11 and r["asset"]["id"] == "asset_1" and r["trackId"] == v["trackId"]
    t = await text(store)
    assert "asset" not in await store.execute("get_clip", {"clipId": t["clipId"]})
    await expect_error(store, "not_found", "get_clip", {"clipId": "nope"}, "Existing clip ids")


# ------------------------------------------------------------------ undo / batch

@pytest.mark.parametrize("name, params", [
    ("trim_clip", {"clipId": "v", "start": 2, "end": 5}),
    ("split_clip", {"clipId": "v", "time": 3}),
    ("move_clips", {"moves": [{"clipId": "v", "start": 4}, {"clipId": "t", "start": 0}]}),
    ("detach_audio", {"clipId": "v"}),
    ("duplicate_clips", {"clipIds": ["v", "t"]}),
    ("set_clip_speed", {"clipId": "v", "speed": 2}),
    ("update_clip", {"clipId": "t", "patch": {"start": 20, "text": {"stroke": {"width": 2}}}}),
    ("add_shape", {"kind": "ellipse"}),
])
async def test_undo_restores_exact_project(store, name, params):
    put_asset(store)
    await store.execute("batch", {"commands": [
        {"name": "add_clip", "params": {"assetId": "asset_1", "start": 1, "duration": 6, "id": "v"}},
        {"name": "add_text", "params": {"content": "T", "start": 12, "duration": 2, "id": "t"}},
        {"name": "set_keyframe", "params": {"clipId": "v", "property": "x", "time": 1, "value": 10}},
    ]})
    await undo_restores(store, name, params)


async def test_batch_chains_caller_chosen_ids(store):
    put_asset(store)
    r = await store.execute("batch", {"commands": [
        {"name": "add_track", "params": {"id": "main"}},
        {"name": "add_clip", "params": {"assetId": "asset_1", "trackId": "main", "id": "rec"}},
        {"name": "split_clip", "params": {"clipId": "rec", "time": 4, "rightId": "rec2"}},
        {"name": "move_clip", "params": {"clipId": "rec2", "start": 5}},
        {"name": "detach_audio", "params": {"clipId": "rec2", "id": "rec2_audio"}},
        {"name": "add_text", "params": {"content": "Part 2", "start": 5, "id": "caption"}},
        {"name": "set_transition", "params": {"clipId": "caption", "which": "both", "type": "fade"}},
        {"name": "get_clip", "params": {"clipId": "rec2_audio"}},
    ]})
    assert r["results"][-1]["clip"]["start"] == 5 and r["results"][-1]["clip"]["trimStart"] == 4
    assert len(store.history.undo_stack) == 1
    validate_project(store.project)
