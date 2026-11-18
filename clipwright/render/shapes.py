"""Shape rasteriser (ARCHITECTURE 5.10) and small Pillow drawing helpers shared with text.py.

Pillow's polygon/ellipse/rounded-rectangle drawing is not antialiased, so masks
are drawn at an integer multiple of the target size and box-filtered down.
"""

import math

from PIL import Image, ImageDraw

SUPERSAMPLE = 4
MAX_SUPERSAMPLED = 8192   # pixels per side of the oversized mask


def rgba(color):
    """'#rrggbb' or '#rrggbbaa' -> (r, g, b, a) ints."""
    h = color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16) if len(h) == 8 else 255)


def mask(size, draw):
    """Antialiased 'L' mask of `size`. `draw(d, f)` draws in white with coordinates multiplied by f."""
    f = max(1, min(SUPERSAMPLE, MAX_SUPERSAMPLED // max(size)))
    big = Image.new("L", (size[0] * f, size[1] * f), 0)
    draw(ImageDraw.Draw(big), f)
    return big.reduce(f) if f > 1 else big


def paint(img, color, alpha_mask):
    """Composite `color` through `alpha_mask` (an 'L' image of img.size) onto img, source-over."""
    r, g, b, a = rgba(color)
    if a < 255:
        alpha_mask = alpha_mask.point(lambda v: (v * a + 127) // 255)
    layer = Image.new("RGBA", img.size, (r, g, b, 0))
    layer.putalpha(alpha_mask)
    img.alpha_composite(layer)


def box(d, f, x0, y0, x1, y1, radius=0.0, fill=255, ellipse=False):
    """Fill the continuous rectangle [x0,x1) x [y0,y1) (target px) on a supersampled mask."""
    a, b, c, e = round(x0 * f), round(y0 * f), round(x1 * f) - 1, round(y1 * f) - 1
    if c < a or e < b:
        return
    if ellipse:
        d.ellipse([a, b, c, e], fill=fill)
    elif radius > 0:
        d.rounded_rectangle([a, b, c, e], radius=min(radius * f, (c - a + 1) / 2, (e - b + 1) / 2), fill=fill)
    else:
        d.rectangle([a, b, c, e], fill=fill)


def rasterize_shape(shape, scale):
    """RGBA image of the shape's natural box at `scale` image px per project px.

    Size is ceil(width*scale) x ceil(height*scale); pixel (0,0) is the box's top-left.
    Ink outside the box (an arrow head taller than the box) is cut off.
    """
    k = scale
    w, h, sw = shape["width"], shape["height"], shape["strokeWidth"]
    size = (max(1, math.ceil(w * k)), max(1, math.ceil(h * k)))
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    kind, stroke = shape["kind"], shape["stroke"]
    has_stroke = stroke is not None and sw > 0

    if kind in ("rect", "ellipse"):
        ellipse = kind == "ellipse"
        # 5.10: one path inset by sw/2; corner radius min(radius, w/2, h/2), and Canvas
        # roundRect further limits it to half the inset path.
        r = 0.0 if ellipse else min(shape["radius"], w / 2, h / 2, max(0.0, (w - sw) / 2), max(0.0, (h - sw) / 2))
        if shape["fill"] is not None:
            paint(img, shape["fill"], mask(size, lambda d, f: box(
                d, f, sw / 2 * k, sw / 2 * k, (w - sw / 2) * k, (h - sw / 2) * k, r * k, ellipse=ellipse)))
        if has_stroke:
            # The stroke is the band of width sw centred on the path: outer edge on the box,
            # inner edge inset by sw (outer corner radius r + sw/2, inner r - sw/2).
            def ring(d, f):
                box(d, f, 0, 0, w * k, h * k, (r + sw / 2) * k if r > 0 else 0, ellipse=ellipse)
                box(d, f, sw * k, sw * k, (w - sw) * k, (h - sw) * k, max(0.0, r - sw / 2) * k,
                    fill=0, ellipse=ellipse)
            paint(img, stroke, mask(size, ring))
        return img

    if not has_stroke:
        return img
    if kind == "line":
        paint(img, stroke, mask(size, lambda d, f: box(d, f, 0, (h - sw) / 2 * k, w * k, (h + sw) / 2 * k)))
        return img
    # arrow: shaft then a filled triangular head of length L = min(w, 4sw) and width 3sw.
    head = min(w, 4 * sw)

    def arrow(d, f):
        box(d, f, 0, (h - sw) / 2 * k, (w - head) * k, (h + sw) / 2 * k)
        pts = [(w - head, h / 2 - 1.5 * sw), (w, h / 2), (w - head, h / 2 + 1.5 * sw)]
        d.polygon([(x * k * f, y * k * f) for x, y in pts], fill=255)
    paint(img, stroke, mask(size, arrow))
    return img
