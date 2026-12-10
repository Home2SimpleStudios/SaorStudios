"""render_frame measured against the spec: geometry, layering, effects, text, source timing."""

import time

import pytest

from saor import ffmpeg
from saor.core import timing
from saor.core.errors import CommandError
from saor.media.probe import probe as probe_media
from saor.render.fonts import FontRegistry
from saor.render.frame import render_frame
from saor.render.text import layout
from test_render_support import (add_asset, add_clip, add_track, assert_box, assert_colour, bbox_of, bright_bbox,
                                 colour_names, expected_box, ff, frame_index_of, image_asset, media,  # noqa: F401
                                 needs_ffmpeg, new_project, png_image, rotated_bounds, shape_clip)

pytestmark = needs_ffmpeg
FONTS = FontRegistry()


def render(project, t, width=None):
    return png_image(render_frame(project, t, width, FONTS))


def test_empty_project_is_the_background_colour():
    img = render(new_project(background="#336699"), 0.0)
    assert img.size == (320, 180)
    assert img.getcolors() == [(320 * 180, (0x33, 0x66, 0x99))]


def test_width_scales_the_frame_and_keeps_an_even_height():
    project = new_project(640, 360)
    shape_clip(project, add_track(project), 200, 100, x=320, y=180)
    img = render(project, 0.0, 250)
    assert img.size == (250, 140)
    assert_box(bbox_of(img, (255, 255, 255)), expected_box({"width": 200, "height": 100},
                                                           {"x": 320, "y": 180, "scale": 1}, 250 / 640, 140 / 360))


@pytest.mark.parametrize("x, y, scale, width", [
    (160, 90, 1.0, 320), (100, 60, 0.5, 320), (200, 120, 0.37, 640), (30, 170, 1.3, 320), (160, 90, 2.5, 480),
])
def test_image_clip_geometry(media, x, y, scale, width):
    project = new_project()
    asset = image_asset(project, media, "red")
    clip = add_clip(project, add_track(project), "image", asset, x=x, y=y, scale=scale)
    natural = timing.natural_size(clip, project, asset)
    assert natural == {"width": 320, "height": 160}
    img = render(project, 1.0, width)
    k = width / 320
    want = expected_box(natural, timing.resolve_visual(clip, 1.0, project), k, img.height / 180)
    want = (max(0, want[0]), max(0, want[1]), min(img.width, want[2]), min(img.height, want[3]))
    assert_box(bbox_of(img, (255, 0, 0)), want)


@pytest.mark.parametrize("crop", [
    {"left": 0.25, "top": 0, "right": 0, "bottom": 0},
    {"left": 0.1, "top": 0.2, "right": 0.3, "bottom": 0.15},
])
@pytest.mark.parametrize("kind", ["image", "shape"])
def test_crop_masks_without_moving(media, crop, kind):
    project = new_project()
    track = add_track(project)
    if kind == "image":
        asset = image_asset(project, media, "red")
        clip = add_clip(project, track, "image", asset, x=150, y=100, scale=0.6, crop=crop)
        natural, colour = timing.natural_size(clip, project, asset), (255, 0, 0)
    else:
        clip = shape_clip(project, track, 180, 120, fill="#ff0000", x=150, y=100, scale=0.8, crop=crop)
        natural, colour = {"width": 180, "height": 120}, (255, 0, 0)
    state = timing.resolve_visual(clip, 0.5, project)
    drawn = timing.drawn_rect(natural, state)
    cr = timing.crop_rect(natural, crop)
    s = state["scale"]
    want = (drawn["left"] + cr["left"] * s, drawn["top"] + cr["top"] * s,
            drawn["left"] + (cr["left"] + cr["width"]) * s, drawn["top"] + (cr["top"] + cr["height"]) * s)
    assert_box(bbox_of(render(project, 0.5), colour), want)


@pytest.mark.parametrize("rotation", [30, 90, -45, 200])
def test_rotation_is_clockwise_about_the_centre(rotation):
    project = new_project()
    track = add_track(project)
    clip = shape_clip(project, track, 120, 40, x=150, y=95, rotation=rotation)
    # a red marker in the clip's right half shows the direction of rotation
    shape_clip(project, add_track(project), 10, 10, fill="#ff0000", x=150 + 50, y=95, start=0)
    img = render(project, 0.0)
    state = timing.resolve_visual(clip, 0.0, project)
    assert_box(bright_bbox(img, 100), rotated_bounds({"width": 120, "height": 40}, state), tol=2)
    if rotation == 90:  # clockwise in y-down coordinates: the right end swings to the bottom
        assert_colour(img.getpixel((150, 95 + 50)), (255, 255, 255))


# ------------------------------------------------------------------ flipX (mirror in place)

# The bands media (red | green | blue | white) at scale 0.5 in the 320x180 frame: 160x80 at the centre,
# so the bands are 40 px wide from x = 80. A flip mirrors the visible part about its own centre line.
FLIP_CASES = [
    # crop, rotation, sample points, colours unflipped, colours flipped
    ({}, 0, [(100, 90), (140, 90), (180, 90), (220, 90)],
     ["red", "green", "blue", "white"], ["white", "blue", "green", "red"]),
    ({"left": 0.25}, 0, [(100, 90), (140, 90), (180, 90), (220, 90)],        # red hidden: an uneven crop
     ["black", "green", "blue", "white"], ["black", "white", "blue", "green"]),
    ({"left": 0.25}, 90, [(160, 30), (160, 70), (160, 110), (160, 150)],      # clockwise: the left edge on top
     ["black", "green", "blue", "white"], ["black", "white", "blue", "green"]),
]


def flip_project(media, kind, flip, crop, rotation):
    project = new_project()
    if kind == "image":
        asset = image_asset(project, media, "bands")
    else:
        asset = add_asset(project, media["bands_video"], "video", 200, 100, duration=1.0, fps=10)
    add_clip(project, add_track(project), kind, asset, scale=0.5, rotation=rotation, flipX=flip, crop=crop)
    return project


@pytest.mark.parametrize("crop, rotation, points, plain, mirrored", FLIP_CASES)
@pytest.mark.parametrize("kind", ["image", "video"])
def test_flip_x_mirrors_the_visible_part_in_place(media, kind, crop, rotation, points, plain, mirrored):
    shown = {flip: render(flip_project(media, kind, flip, crop, rotation), 0.5) for flip in (False, True)}
    assert colour_names(shown[False], points) == plain
    assert colour_names(shown[True], points) == mirrored
    assert_box(bright_bbox(shown[True], 10), bright_bbox(shown[False], 10))     # the visible rect stays put


def test_flip_x_mirrors_text_ink_and_shadow_about_the_box_centre():
    """Text ink outside its box (here a shadow 30 px to the right) goes to the other side."""
    shown = {}
    for flip in (False, True):
        project = new_project()
        add_clip(project, add_track(project), "text", x=150, y=90, flipX=flip, text={
            "content": "L", "fontSize": 60, "shadow": {"color": "#ff0000", "offsetX": 30, "offsetY": 0, "blur": 0}})
        shown[flip] = render(project, 0.0)
    for colour in ((255, 255, 255), (255, 0, 0)):
        left, top, right, bottom = bbox_of(shown[False], colour)
        assert_box(bbox_of(shown[True], colour), (300 - right, top, 300 - left, bottom))   # about x = 150
    assert bbox_of(shown[True], (255, 0, 0))[0] < bbox_of(shown[True], (255, 255, 255))[0]   # shadow on the left


@pytest.mark.parametrize("crop", [{}, {"left": 0.2}])
def test_flip_x_turns_an_arrow_round_in_place(crop):
    shown = {}
    for flip in (False, True):
        project = new_project()
        add_clip(project, add_track(project), "shape", x=160, y=90, flipX=flip, crop=crop, shape={
            "kind": "arrow", "width": 200, "height": 60, "fill": None, "stroke": "#ffffff", "strokeWidth": 8})
        shown[flip] = render(project, 0.0)
    c = 160 + crop.get("left", 0) * 200 / 2                     # centre line of the visible rect
    left, top, right, bottom = bright_bbox(shown[False], 128)
    assert_box(bright_bbox(shown[True], 128), (2 * c - right, top, 2 * c - left, bottom))

    def head_x(img):                                            # mean x of the columns taller than the 8 px shaft
        grey = img.convert("L")
        cols = [x for x in range(left, right) if sum(grey.getpixel((x, y)) > 128 for y in range(top, bottom)) > 12]
        return sum(cols) / len(cols)
    assert head_x(shown[False]) > c > head_x(shown[True])       # the head points right, and left once flipped


def test_layering_hidden_tracks_and_background():
    project = new_project(background="#0000ff")
    bottom, top = add_track(project), add_track(project)
    shape_clip(project, bottom, 100, 100, fill="#ff0000", x=120, y=90)
    shape_clip(project, top, 100, 100, fill="#00ff00", x=180, y=90)
    img = render(project, 0.0)
    assert_colour(img.getpixel((90, 90)), (255, 0, 0))       # bottom only
    assert_colour(img.getpixel((150, 90)), (0, 255, 0))      # overlap: top track wins
    assert img.getpixel((10, 10)) == (0, 0, 255)             # background
    top["hidden"] = True
    img = render(project, 0.0)
    assert_colour(img.getpixel((150, 90)), (255, 0, 0))
    assert img.getpixel((210, 90)) == (0, 0, 255)


def test_inactive_clips_are_not_drawn():
    project = new_project()
    shape_clip(project, add_track(project), 100, 100, start=1.0, duration=1.0)
    assert render(project, 0.99).getcolors() == [(320 * 180, (0, 0, 0))]
    assert_colour(render(project, 1.0).getpixel((160, 90)), (255, 255, 255))
    assert render(project, 2.0).getcolors() == [(320 * 180, (0, 0, 0))]   # half-open interval


@pytest.mark.parametrize("opacity", [0.25, 0.5, 0.8])
def test_opacity_composites_source_over(opacity):
    project = new_project(background="#ff0000")
    shape_clip(project, add_track(project), 100, 100, fill="#ffffff", opacity=opacity)
    r, g, b = render(project, 0.0).getpixel((160, 90))
    assert r >= 253 and abs(g - 255 * opacity) <= 2 and abs(b - 255 * opacity) <= 2


def css_effects(rgb, b=1, c=1, s=1):
    """5.8 steps 1-3 in plain Python (the CSS filter maths)."""
    ch = [v / 255 for v in rgb]
    ch = [min(1, max(0, v * b)) for v in ch]
    ch = [min(1, max(0, (v - 0.5) * c + 0.5)) for v in ch]
    r, g, bl = ch
    out = [(0.2126 + 0.7874 * s) * r + (0.7152 - 0.7152 * s) * g + (0.0722 - 0.0722 * s) * bl,
           (0.2126 - 0.2126 * s) * r + (0.7152 + 0.2848 * s) * g + (0.0722 - 0.0722 * s) * bl,
           (0.2126 - 0.2126 * s) * r + (0.7152 - 0.7152 * s) * g + (0.0722 + 0.9278 * s) * bl]
    return tuple(round(min(1, max(0, v)) * 255) for v in out)


@pytest.mark.parametrize("effects", [
    {"brightness": 1.4}, {"brightness": 0.5}, {"contrast": 1.6}, {"contrast": 0.4}, {"saturation": 0},
    {"saturation": 0.4}, {"saturation": 2.5}, {"brightness": 1.2, "contrast": 1.3, "saturation": 1.7},
])
def test_colour_effects_follow_the_css_formulas(media, effects):
    project = new_project()
    asset = image_asset(project, media, "tone_colour")
    add_clip(project, add_track(project), "image", asset, effects=effects)
    got = render(project, 0.0).getpixel((160, 90))
    want = css_effects((100, 50, 200), effects.get("brightness", 1), effects.get("contrast", 1),
                       effects.get("saturation", 1))
    assert all(abs(a - b) <= 2 for a, b in zip(got, want)), (got, want)


@pytest.mark.parametrize("scale, width", [(1.0, 320), (2.0, 320), (1.0, 640)])
def test_blur_sigma_is_in_output_scaled_project_px_and_ignores_clip_scale(scale, width):
    """Gaussian edge: 50% at the edge, ~84%/16% one sigma inside/outside (sigma = blur x outputScale)."""
    project = new_project()
    blur = 4.0
    shape_clip(project, add_track(project), 60, 60, x=160, y=90, scale=scale, effects={"blur": blur})
    img = render(project, 0.0, width).convert("L")
    k = width / 320
    edge = (160 - 30 * scale) * k                    # left edge of the drawn rect, output px
    sigma = blur * k
    row = round(90 * k)

    def at(x):  # linear interpolation between pixel centres
        x -= 0.5
        x0 = int(x)
        return (img.getpixel((x0, row)) * (1 - (x - x0)) + img.getpixel((x0 + 1, row)) * (x - x0)) / 255

    assert abs(at(edge) - 0.5) < 0.06
    assert abs(at(edge + sigma) - 0.841) < 0.06
    assert abs(at(edge - sigma) - 0.159) < 0.06


@pytest.mark.parametrize("width", [320, 640])
def test_text_box_matches_layout_text(width):
    project = new_project()
    style = {"content": "Render\ncheck", "fontSize": 30, "background": {"color": "#00ff00", "padding": 8, "radius": 0},
             "color": "#ffffff"}
    clip = add_clip(project, add_track(project), "text", text=style, x=150, y=80, scale=1.5)
    lay = layout(clip["text"], FONTS)
    img = render(project, 0.0, width)
    k = width / 320
    want = expected_box({"width": lay["width"], "height": lay["height"]},
                        timing.resolve_visual(clip, 0.0, project), k, k)
    assert_box(bbox_of(img, (0, 255, 0), tol=60), want, tol=1)


# --------------------------------------------------------------- source timing

def counter_project(media, **clip_fields):
    project = new_project(64 * 4, 36 * 4, 30)
    asset = add_asset(project, media["count"], "video", 64, 36, 4.0, 10, has_audio=True)
    clip = add_clip(project, add_track(project), "video", asset, **clip_fields)
    return project, clip


def expected_frame(clip, t, fps=10):
    return min(39, timing.frame_index(timing.source_time(clip, t), fps))


@pytest.mark.parametrize("fields, times", [
    ({"start": 0.0}, [0.0, 0.05, 0.1, 0.25, 1.0, 3.95]),
    ({"start": 0.5, "trimStart": 1.0, "speed": 2.0, "duration": 1.4}, [0.5, 0.52, 0.6, 1.17, 1.85]),
    ({"start": 1.0, "trimStart": 0.35, "speed": 0.5, "duration": 4.0}, [1.0, 1.2, 1.25, 2.5, 4.9]),
    ({"start": 50.0, "trimStart": 2.0, "duration": 2.0}, [50.0, 50.73, 51.9]),
])
def test_video_shows_the_last_source_frame_at_or_before_source_time(media, fields, times):
    project, clip = counter_project(media, **fields)
    for t in times:
        assert frame_index_of(render(project, t)) == expected_frame(clip, t), t


def test_last_frame_is_held_past_the_end_of_the_source(media):
    project, clip = counter_project(media, duration=4.6)
    project["assets"][0]["duration"] = 5.0          # metadata longer than the stream
    assert frame_index_of(render(project, 4.5)) == 39


def test_variable_frame_rate_source(media):
    project = new_project(64 * 4, 36 * 4, 30)
    asset = add_asset(project, media["vfr"], "video", 64, 36, 2.6, 10)
    add_clip(project, add_track(project), "video", asset, duration=2.6)
    for t, frame in ((0.0, 0), (0.35, 3), (1.2, 9), (1.59, 9), (1.6, 10), (1.95, 13), (2.55, 19)):
        assert frame_index_of(render(project, t)) == frame, t


def test_transparent_webm_keeps_its_transparency(tmp_path):
    """Left half opaque red, right half see-through: the background must show through the right half."""
    if "libvpx-vp9" not in ffmpeg.encoders():
        pytest.skip("this FFmpeg build cannot write VP9")
    path = tmp_path / "see-through.webm"
    ff("-f", "lavfi", "-i", "color=black:s=160x90:r=10:d=1,format=rgba,geq=r=255:g=0:b=0:a='255*lt(X,80)'",
       "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-auto-alt-ref", "0", path)
    info = probe_media(path)
    assert info["hasAlpha"] and info["codecs"]["video"] == "vp9"
    project = new_project(background="#0000ff")
    asset = {"id": "asset_0", "name": path.name, "createdAt": "2026-01-01T00:00:00Z", **info}
    project["assets"].append(asset)
    add_clip(project, add_track(project), "video", asset)
    img = render(project, 0.5)
    assert_colour(img.getpixel((80, 90)), (255, 0, 0), tol=12)       # VP9 is lossy
    assert_colour(img.getpixel((240, 90)), (0, 0, 255), tol=2)
    asset["hasAlpha"] = False     # without the flag FFmpeg's own decoder is used, which drops the alpha plane
    assert_colour(render(project, 0.5).getpixel((240, 90)), (255, 0, 0), tol=12)


def test_missing_media_is_a_clear_error(tmp_path):
    project = new_project()
    asset = add_asset(project, tmp_path / "gone.mp4", "video", 64, 36, 4.0, 10)
    add_clip(project, add_track(project), "video", asset)
    with pytest.raises(CommandError) as err:
        render_frame(project, 1.0, 160, FONTS)
    assert err.value.code == "invalid_state" and asset["id"] in err.value.message and "gone.mp4" in err.value.message


def test_slow_render_frame_timing_1080p(media):
    """A typical few-clip 1080p project rendered at width 960 (the agent's default)."""
    project = new_project(1920, 1080, 30)
    asset = add_asset(project, media["hd"], "video", 1920, 1080, 12.0, 30, has_audio=False)
    add_clip(project, add_track(project), "video", asset, trimStart=2.0, duration=10.0)
    add_clip(project, add_track(project), "video", asset, scale=0.3, x=1500, y=250, rotation=5,
             keyframes={"x": [{"time": 0, "value": 1500, "easing": "easeInOut"}, {"time": 4, "value": 400, "easing": "linear"}]})
    add_clip(project, add_track(project), "text", text={"content": "Saor Studios demo", "fontSize": 120,
                                                        "background": {"color": "#000000b3", "padding": 24, "radius": 12}},
             y=900, transitionIn={"type": "fade", "duration": 1})
    shape_clip(project, add_track(project), 400, 120, fill=None, stroke="#f5a524", x=960, y=540)
    render_frame(project, 5.0, 960, FONTS)   # warm-up (font cache, FFmpeg capability probe)
    started = time.perf_counter()
    for t in (1.0, 4.2, 7.5):
        img = render(project, t, 960)
    elapsed = (time.perf_counter() - started) / 3
    print(f"\nrender_frame 1080p project @960: {elapsed:.3f} s/frame")
    assert img.size == (960, 540)
    assert elapsed < 1.5
