"""Text layout metrics and rasterisation (ARCHITECTURE 5.9).

Metrics come from the font at a 1000 px reference size, scaled linearly, and the
box from timing.layout_text, so the natural size equals the browser's. Glyphs are
placed one by one at those reference advances (not at the hinted advances of the
render size), which keeps long lines from drifting at small sizes.
"""

import functools
import math

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from ..core import timing
from .shapes import box, mask, paint

REF_SIZE = 1000


@functools.lru_cache(maxsize=64)
def _font(path, size):
    return ImageFont.truetype(str(path), size, layout_engine=ImageFont.Layout.BASIC)


@functools.lru_cache(maxsize=8192)
def _advance(path, char):
    return _font(path, REF_SIZE).getlength(char)


def layout(text, fonts):
    """timing.layout_text for a clip's `text` dict, plus the resolved font file under "font".

    Natural size of the clip = (result["width"], result["height"]).
    """
    path = fonts.resolve(text["fontFamily"], text["fontWeight"], text["italic"])
    ref = _font(path, REF_SIZE)
    k = text["fontSize"] / REF_SIZE
    ascent, descent = ref.getmetrics()
    result = timing.layout_text(text, lambda s: ref.getlength(s) * k, ascent * k, descent * k)
    result["font"] = path
    return result


def _glyph_mask(size, lay, text, k, origin, stroke_px=0.0):
    """'L' mask of every glyph (optionally fattened by a stroke) at raster scale k."""
    out = Image.new("L", size, 0)
    font_px = text["fontSize"] * k
    if font_px < 0.5:
        return out
    font = _font(lay["font"], font_px)
    draw = ImageDraw.Draw(out)
    per_px = text["fontSize"] / REF_SIZE
    for line in lay["lines"]:
        x, y = line["x"], line["baseline"]
        for char in line["text"]:
            if not char.isspace():
                draw.text((origin + x * k, origin + y * k), char, fill=255, font=font, anchor="ls",
                          stroke_width=stroke_px, stroke_fill=255)
            x += _advance(lay["font"], char) * per_px
    return out


def rasterize_text(text, scale, fonts):
    """Draw a text clip's box at `scale` image px per project px.

    Returns (image RGBA, natural_w, natural_h, (ox, oy)) where (ox, oy) is the image
    position of the box's top-left corner. The image has room for ink outside the box
    (stroke, shadow, italic overhang); that ink is not clipped (5.9).
    """
    lay = layout(text, fonts)
    k = scale
    nat_w, nat_h = lay["width"], lay["height"]
    bg, stroke, shadow = text.get("background"), text.get("stroke"), text.get("shadow")
    stroke_w = stroke["width"] if stroke else 0.0
    reach = text["fontSize"] * 0.6 + stroke_w      # glyph overhang beyond the box + stroke
    if shadow:
        reach += max(abs(shadow["offsetX"]), abs(shadow["offsetY"])) + 1.5 * shadow["blur"]
    m = math.ceil(reach * k) + 2
    size = (math.ceil(nat_w * k) + 2 * m, math.ceil(nat_h * k) + 2 * m)
    img = Image.new("RGBA", size, (0, 0, 0, 0))

    if bg:  # (1) rounded box behind the text, radius clamped to half the smaller side
        radius = min(bg["radius"], nat_w / 2, nat_h / 2) * k
        paint(img, bg["color"], mask(size, lambda d, f: box(d, f, m, m, m + nat_w * k, m + nat_h * k, radius)))
    fill_mask = _glyph_mask(size, lay, text, k, m)
    ink_mask = _glyph_mask(size, lay, text, k, m, stroke_w * k) if stroke and stroke_w > 0 else fill_mask
    if shadow:  # (2) glyphs + stroke in the shadow colour, offset, Gaussian sigma = blur/2
        moved = Image.new("L", size, 0)
        moved.paste(ink_mask, (round(shadow["offsetX"] * k), round(shadow["offsetY"] * k)))
        if shadow["blur"] > 0:
            moved = moved.filter(ImageFilter.GaussianBlur(shadow["blur"] / 2 * k))
        paint(img, shadow["color"], moved)
    if stroke and stroke_w > 0:  # (3) outline outside the glyph edge
        paint(img, stroke["color"], ink_mask)
    paint(img, text["color"], fill_mask)  # (4) glyph fill

    # Trim empty margin, but always keep the whole box so its position stays exact.
    ink = img.getchannel("A").getbbox() or (m, m, m + 1, m + 1)
    left, top = min(ink[0], m), min(ink[1], m)
    right = max(ink[2], m + math.ceil(nat_w * k))
    bottom = max(ink[3], m + math.ceil(nat_h * k))
    return img.crop((left, top, right, bottom)), nat_w, nat_h, (m - left, m - top)
