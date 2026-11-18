"""Fonts, text and shape rasterisers, and the FFmpeg expression generator (no FFmpeg needed)."""

import math
from fractions import Fraction

import pytest
from PIL import ImageFont

from clipwright.core import model, timing
from clipwright.render import expr, graph
from clipwright.render.fonts import FONT_DIR, FontRegistry
from clipwright.render.shapes import rasterize_shape
from clipwright.render.text import layout, rasterize_text

FONTS = FontRegistry()


def text_style(**changes):
    style = dict(model.TEXT_DEFAULT)
    style.update(changes)
    return style


def alpha_box(img, threshold=128):
    return img.getchannel("A").point(lambda v: 255 if v >= threshold else 0).getbbox()


def colour_box(img, colour, tol=60):
    px = img.load()
    hits = [(x, y) for y in range(img.height) for x in range(img.width)
            if px[x, y][3] > 128 and all(abs(px[x, y][i] - colour[i]) <= tol for i in range(3))]
    if not hits:
        return None
    xs, ys = [p[0] for p in hits], [p[1] for p in hits]
    return min(xs), min(ys), max(xs) + 1, max(ys) + 1


# ------------------------------------------------------------------ fonts

def test_font_list_shape_and_bundled_families():
    fonts = FONTS.list()
    families = {f["family"]: f for f in fonts}
    assert {"Inter", "Crimson Text", "IBM Plex Mono", "Bebas Neue"} <= set(families)
    inter = {(s["weight"], s["italic"]) for s in families["Inter"]["styles"]}
    assert {(400, False), (400, True), (700, False), (700, True)} <= inter
    style = families["Inter"]["styles"][0]
    assert set(style) == {"weight", "italic", "file", "url"} and style["url"] == f"/fonts/{style['file']}"


def test_every_bundled_font_loads_in_pillow_and_has_a_licence():
    files = sorted(p for p in FONT_DIR.iterdir() if p.suffix == ".ttf")
    assert len(files) >= 10
    for path in files:
        font = ImageFont.truetype(str(path), 1000, layout_engine=ImageFont.Layout.BASIC)
        assert font.getlength("Ag") > 0 and font.getmetrics()[0] > 0
        family = path.stem.split("-")[0]
        assert any(FONT_DIR.glob(f"{family}-*.txt")), f"no licence beside {path.name}"
    assert (FONT_DIR / "README.md").is_file()
    assert sum(p.stat().st_size for p in FONT_DIR.iterdir()) < 6 * 1024 * 1024


@pytest.mark.parametrize("family, weight, italic, expected", [
    ("Inter", 400, False, "Inter-Regular.ttf"),
    ("inter", 700, True, "Inter-BoldItalic.ttf"),            # case-insensitive, italic kept
    ("INTER", 650, False, "Inter-Bold.ttf"),                  # tie 600/700 -> heavier
    ("Inter", 800, True, "Inter-BoldItalic.ttf"),             # nearest among italics
    ("Inter", 100, False, "Inter-Regular.ttf"),
    ("Comic Sans", 400, False, "Inter-Regular.ttf"),          # unknown family -> Inter
    ("Bebas Neue", 900, True, "BebasNeue-Regular.ttf"),       # no italic style -> upright
    ("crimson text", 500, True, "CrimsonText-Italic.ttf"),    # 400 is nearer than 700
])
def test_font_resolution_rule(family, weight, italic, expected):
    assert FONTS.resolve(family, weight, italic).name == expected


# ------------------------------------------------------------------ text

def test_text_box_equals_layout_text_at_several_scales():
    style = text_style(content="Hello\nClipwright", fontSize=80, background={"color": "#ff0000", "padding": 20, "radius": 0})
    lay = layout(style, FONTS)
    ref = ImageFont.truetype(str(lay["font"]), 1000, layout_engine=ImageFont.Layout.BASIC)
    k = 80 / 1000
    asc, desc = ref.getmetrics()
    expected = timing.layout_text(style, lambda s: ref.getlength(s) * k, asc * k, desc * k)
    assert (lay["width"], lay["height"]) == (expected["width"], expected["height"])
    for scale in (0.5, 1.0, 1.7):
        img, w, h, (ox, oy) = rasterize_text(style, scale, FONTS)
        assert (w, h) == (lay["width"], lay["height"])
        box = colour_box(img, (255, 0, 0))
        assert box is not None
        for got, want in zip(box, (ox, oy, ox + w * scale, oy + h * scale)):
            assert abs(got - want) <= 1, (scale, box, (ox, oy, w, h))


def test_glyphs_sit_on_the_layout_baselines_and_reference_advances():
    style = text_style(content="IIIIIIIIII\nHH", fontSize=50, align="left", fontWeight=400)
    lay = layout(style, FONTS)
    img, _, _, (ox, oy) = rasterize_text(style, 1.0, FONTS)
    alpha = img.getchannel("A")
    # Columns covered by the first line's ink; each 'I' is one bar.
    first = lay["lines"][0]
    row = round(oy + first["baseline"] - 10)
    cols = [x for x in range(img.width) if alpha.getpixel((x, row)) > 128]
    starts = [c for c in cols if c - 1 not in cols]
    assert len(starts) == 10
    advance = ImageFont.truetype(str(lay["font"]), 1000, layout_engine=ImageFont.Layout.BASIC).getlength("I") * 50 / 1000
    assert abs((starts[-1] - starts[0]) - 9 * advance) <= 1.0
    # 'H' has a flat bottom on the baseline of line 2.
    second = lay["lines"][1]
    bottom = max(y for y in range(img.height) if alpha.getpixel((round(ox + second["x"] + 5), y)) > 128)
    assert abs((bottom + 1) - (oy + second["baseline"])) <= 1


@pytest.mark.parametrize("align", ["left", "center", "right"])
def test_alignment_and_wrapping(align):
    style = text_style(content="aaa bbb ccc ddd", fontSize=40, boxWidth=170, align=align)
    lay = layout(style, FONTS)
    assert len(lay["lines"]) >= 2 and lay["width"] == 170
    for line in lay["lines"]:
        slack = 170 - line["width"]
        assert line["x"] == pytest.approx({"left": 0, "center": slack / 2, "right": slack}[align])


def test_stroke_grows_ink_outside_the_glyphs_and_shadow_is_offset():
    plain = text_style(content="O", fontSize=100, color="#ffffff")
    stroked = text_style(content="O", fontSize=100, color="#ffffff", stroke={"color": "#000000", "width": 6})
    a = alpha_box(rasterize_text(plain, 1.0, FONTS)[0])
    img, _, _, offset = rasterize_text(stroked, 1.0, FONTS)
    b = alpha_box(img)
    assert abs((b[2] - b[0]) - (a[2] - a[0]) - 12) <= 2 and abs((b[3] - b[1]) - (a[3] - a[1]) - 12) <= 2
    shadowed = text_style(content="O", fontSize=100, color="#ffffff",
                          shadow={"color": "#ff0000", "offsetX": 10, "offsetY": 6, "blur": 0})
    img, _, _, (ox, oy) = rasterize_text(shadowed, 1.0, FONTS)
    fill = colour_box(img, (255, 255, 255), tol=10)
    shadow = colour_box(img, (255, 0, 0), tol=10)
    assert abs(shadow[2] - fill[2] - 10) <= 1 and abs(shadow[3] - fill[3] - 6) <= 1


# ------------------------------------------------------------------ shapes

def shape(**changes):
    s = dict(model.SHAPE_DEFAULT)
    s.update(changes)
    return s


def test_rect_fill_and_inside_stroke():
    img = rasterize_shape(shape(width=100, height=60, fill="#0000ff", stroke="#ff0000", strokeWidth=10), 2.0)
    assert img.size == (200, 120)
    px = img.load()
    assert px[100, 60] == (0, 0, 255, 255)           # centre: fill
    assert px[100, 4][:3] == (255, 0, 0)             # inside the stroke band (y 0..20 at scale 2)
    assert px[100, 16][:3] == (255, 0, 0)
    assert px[100, 24][:3] == (0, 0, 255)            # just inside the band: fill
    assert px[0, 0][3] == 255 and px[199, 119][3] == 255   # sharp corners, stroke reaches the box edge


def test_rect_radius_and_fill_inset_without_stroke():
    img = rasterize_shape(shape(width=100, height=100, fill="#ffffff", radius=30), 1.0)
    px = img.load()
    assert px[1, 1][3] == 0 and px[50, 1][3] == 255 and px[50, 50][3] == 255
    inset = rasterize_shape(shape(width=100, height=100, fill="#ffffff", strokeWidth=20), 1.0)
    assert inset.load()[5, 50][3] == 0 and inset.load()[15, 50][3] == 255   # fill inset by sw/2


def test_ellipse():
    img = rasterize_shape(shape(kind="ellipse", width=100, height=50, fill="#00ff00"), 1.0)
    px = img.load()
    assert px[50, 25][3] == 255 and px[1, 25][3] > 128 and px[50, 1][3] > 128
    assert px[2, 2][3] == 0 and px[97, 47][3] == 0


def test_line_and_arrow_geometry():
    line = rasterize_shape(shape(kind="line", width=200, height=40, fill=None, stroke="#ffffff", strokeWidth=8), 1.0)
    assert alpha_box(line) == (0, 16, 200, 24)
    arrow = rasterize_shape(shape(kind="arrow", width=200, height=40, fill=None, stroke="#ffffff", strokeWidth=8), 1.0)
    a = arrow.getchannel("A")
    head = 32                                     # L = min(w, 4*sw)
    assert a.getpixel((199, 20)) > 50             # tip at (w, h/2)
    assert a.getpixel((200 - head + 1, 20 - 11)) > 128 and a.getpixel((200 - head + 1, 20 + 11)) > 128
    assert a.getpixel((100, 14)) == 0 and a.getpixel((100, 20)) == 255   # shaft is sw thick
    assert alpha_box(arrow)[0] == 0 and abs(alpha_box(arrow)[1] - 8) <= 1   # head is 3*sw = 24 tall
    nothing = rasterize_shape(shape(kind="arrow", width=200, height=40, stroke="#ffffff", strokeWidth=0), 1.0)
    assert nothing.getchannel("A").getbbox() is None


# ------------------------------------------------------------------ expressions

def ff_eval(text, **env):
    """Evaluate the subset of FFmpeg's expression language that expr.py emits."""
    scope = {"_if": lambda c, a, b: a if c else b, "lt": lambda a, b: a < b, "lte": lambda a, b: a <= b,
             "clip": lambda v, lo, hi: min(max(v, lo), hi), "max": max, "PI": math.pi, **env}
    return eval(text.replace("if(", "_if("), scope)  # noqa: S307 (test-only, our own strings)


def animated_clip(project, **fields):
    clip = model.new_clip(project, "shape")
    clip.update(start=2.0, duration=6.0, x=100, y=50, rotation=10)
    clip.update(fields)
    return clip


EASED = [{"time": 0.5, "value": 10, "easing": "easeIn"}, {"time": 1.5, "value": 200, "easing": "easeOut"},
         {"time": 2.5, "value": -40, "easing": "easeInOut"}, {"time": 3.0, "value": 30, "easing": "hold"},
         {"time": 4.0, "value": 90, "easing": "linear"}, {"time": 5.0, "value": 0, "easing": "linear"}]


@pytest.mark.parametrize("transition", [None, *model.TRANSITION_TYPES])
def test_geometry_expressions_match_resolve_visual(transition):
    project = model.new_project("e", 1280, 720, 30)
    tr = {"type": transition, "duration": 1.5} if transition else None
    clip = animated_clip(project, transitionIn=tr, transitionOut=tr and {"type": transition, "duration": 2.0},
                         keyframes={"x": EASED, "scale": [{"time": 1, "value": 0.5, "easing": "easeInOut"},
                                                          {"time": 3, "value": 2.5, "easing": "linear"}],
                                    "rotation": [{"time": 0, "value": -30, "easing": "linear"},
                                                 {"time": 6, "value": 400, "easing": "linear"}]})
    exprs = expr.geometry(clip, project, "L")
    for i in range(0, 241):
        t = clip["start"] + i * 0.025
        want = timing.resolve_visual(clip, t, project)
        for prop in ("x", "y", "scale", "rotation"):
            got = ff_eval(exprs[prop], L=t - clip["start"])
            assert got == pytest.approx(want[prop], abs=1e-9), (prop, t)


def test_number_literals_are_plain_round_tripping_decimals():
    assert expr.num(1e-7) == "0.0000001" and expr.num(-3) == "(-3.0)" and expr.num(2.5) == "2.5"


def test_tempo_chain_covers_the_speed_range():
    for speed in (0.1, 0.25, 0.5, 0.7, 1, 2, 10):
        steps = graph.tempo_chain(speed)
        assert all(0.5 <= s <= 100 for s in steps)
        assert math.prod(steps) == pytest.approx(speed)


def test_active_frames_match_is_active():
    project = model.new_project("e", 320, 180, 30)
    for start, duration, r0 in ((0, 1, 0), (0.0333, 0.5, 0), (1.01, 0.02, 0.5), (2, 1, 2.5), (0.95, 3, 1.0)):
        clip = model.new_clip(project, "shape")
        clip.update(start=start, duration=duration)
        out = graph.output_spec(project, r0, r0 + 2, 320, 30)
        na, nb = graph.active_frames(clip, out)
        brute = [n for n in range(out["frames"]) if timing.is_active(clip, graph.frame_time(out, n))]
        assert list(range(na, nb)) == brute


def test_output_spec_even_height_and_fractional_fps():
    project = model.new_project("e", 1920, 1080, 30)
    out = graph.output_spec(project, 0, 10, 1001, 29.97)
    assert out["h"] % 2 == 0 and out["fps"] == Fraction(2997, 100) and out["frames"] == 300
