"""Reference maths for timing, animation, geometry and text layout.

This module is normative: the browser preview (web/js/core/timing.js) and the
server renderer must produce the same numbers. Both implementations are checked
against tests/fixtures/timing_cases.json. Change the three together.

Pure functions over plain dicts; no imports from the rest of Saor Studios.
Times are seconds; `local` means seconds since the clip's start (timeline time).
"""

import math

EPS = 1e-6
ANIMATABLE = ("x", "y", "scale", "rotation", "opacity")
SLIDE_DIRECTIONS = {"slide-left": (-1, 0), "slide-right": (1, 0), "slide-up": (0, -1), "slide-down": (0, 1)}


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


# ------------------------------------------------------------------- easing

def ease(name, u):
    """Map segment progress u in [0,1] to eased progress. Polynomials keep FFmpeg expressions simple."""
    u = clamp(u, 0.0, 1.0)
    if name == "linear":
        return u
    if name == "easeIn":
        return u * u
    if name == "easeOut":
        return 1 - (1 - u) * (1 - u)
    if name == "easeInOut":
        return u * u * (3 - 2 * u)
    if name == "hold":
        return 0.0
    raise ValueError(f"unknown easing {name}")


def keyframe_value(frames, local, base):
    """Value of one property at clip-local time. `frames` sorted by time; empty/None -> base."""
    if not frames:
        return base
    if local <= frames[0]["time"]:
        return frames[0]["value"]
    if local >= frames[-1]["time"]:
        return frames[-1]["value"]
    for a, b in zip(frames, frames[1:]):
        if a["time"] <= local < b["time"]:
            u = (local - a["time"]) / (b["time"] - a["time"])
            return a["value"] + (b["value"] - a["value"]) * ease(a["easing"], u)
    return frames[-1]["value"]  # unreachable for sorted input


# -------------------------------------------------------------- clip timing

def clip_end(clip):
    return clip["start"] + clip["duration"]


def is_active(clip, t):
    """Clips occupy the half-open interval [start, start+duration)."""
    return clip["start"] <= t + EPS and t + EPS < clip_end(clip)


def source_time(clip, t):
    """Position in the asset (seconds) shown/heard at timeline time t."""
    return clip.get("trimStart", 0.0) + (t - clip["start"]) * clip.get("speed", 1.0)


def project_duration(project):
    return max((clip_end(c) for tr in project["tracks"] for c in tr["clips"]), default=0.0)


def frame_index(t, fps):
    """Frame shown at time t (frames are sampled at n/fps)."""
    return math.floor(t * fps + EPS)


def frame_time(n, fps):
    return n / fps


def frame_count(duration, fps):
    return max(0, math.ceil(duration * fps - EPS))


def visible_clips(project, t):
    """Visual clips drawn at t, bottom layer first (hidden tracks skipped)."""
    return [c for tr in project["tracks"] if not tr["hidden"] for c in tr["clips"]
            if c["type"] in ("video", "image", "text", "shape") and is_active(c, t)]


def audible_clips(project, t):
    """Clips contributing sound at t (muted tracks and clips skipped)."""
    return [c for tr in project["tracks"] if not tr["muted"] for c in tr["clips"]
            if c["type"] in ("video", "audio") and not c["muted"] and is_active(c, t)]


def audio_gain(clip, t):
    """Linear gain of a clip at timeline time t: volume x fade-in x fade-out (0 when muted)."""
    if clip["muted"]:
        return 0.0
    local = t - clip["start"]
    gain = clip["volume"]
    if clip["audioFadeIn"] > 0:
        gain *= clamp(local / clip["audioFadeIn"], 0.0, 1.0)
    if clip["audioFadeOut"] > 0:
        gain *= clamp((clip["duration"] - local) / clip["audioFadeOut"], 0.0, 1.0)
    return gain


# ------------------------------------------------------------ visual state

def transition_progress(clip, local, which):
    """Eased visibility in [0,1] for transitionIn/transitionOut; 1 when there is none."""
    tr = clip.get(which)
    if not tr:
        return 1.0
    remaining = local if which == "transitionIn" else clip["duration"] - local
    return ease("easeInOut", clamp(remaining / tr["duration"], 0.0, 1.0))


def _apply_transition(state, kind, e, entering, width, height):
    if kind == "fade":
        state["opacity"] *= e
    elif kind == "zoom":
        state["scale"] *= 0.5 + 0.5 * e
        state["opacity"] *= e
    else:
        dx, dy = SLIDE_DIRECTIONS[kind]
        sign = -1 if entering else 1  # enter from behind the motion, leave ahead of it
        state["x"] += sign * dx * (1 - e) * width
        state["y"] += sign * dy * (1 - e) * height


def resolve_visual(clip, t, project):
    """THE function: {x, y, scale, rotation, opacity} of a visual clip at timeline time t.

    1. base value per property, replaced by the keyframe curve when the property has keyframes;
    2. transitionIn then transitionOut modify opacity/x/y/scale;
    3. opacity is clamped to [0,1] and scale to >= 0.
    """
    local = t - clip["start"]
    kfs = clip.get("keyframes") or {}
    state = {p: float(keyframe_value(kfs.get(p), local, clip[p])) for p in ANIMATABLE}
    for which, entering in (("transitionIn", True), ("transitionOut", False)):
        tr = clip.get(which)
        if tr:
            e = transition_progress(clip, local, which)
            _apply_transition(state, tr["type"], e, entering, project["width"], project["height"])
    state["opacity"] = clamp(state["opacity"], 0.0, 1.0)
    state["scale"] = max(0.0, state["scale"])
    return state


# ------------------------------------------------------------------ geometry

def contain_size(src_w, src_h, frame_w, frame_h):
    """Largest size with the source aspect that fits inside the frame."""
    s = min(frame_w / src_w, frame_h / src_h)
    return {"width": src_w * s, "height": src_h * s}


def natural_size(clip, project, asset=None):
    """Size at scale 1 for video/image (needs asset) and shape clips. Text: use layout_text."""
    if clip["type"] in ("video", "image"):
        return contain_size(asset["width"], asset["height"], project["width"], project["height"])
    if clip["type"] == "shape":
        return {"width": clip["shape"]["width"], "height": clip["shape"]["height"]}
    raise ValueError(f"natural_size is not defined for {clip['type']} clips")


def drawn_rect(natural, state):
    """Axis-aligned rectangle before rotation: natural size x scale, centred at (x, y)."""
    w, h = natural["width"] * state["scale"], natural["height"] * state["scale"]
    return {"left": state["x"] - w / 2, "top": state["y"] - h / 2, "width": w, "height": h}


def crop_rect(natural, crop):
    """Visible part of the natural box (local px, origin top-left of the box). Crop only masks."""
    w, h = natural["width"], natural["height"]
    return {"left": crop["left"] * w, "top": crop["top"] * h,
            "width": (1 - crop["left"] - crop["right"]) * w,
            "height": (1 - crop["top"] - crop["bottom"]) * h}


# ---------------------------------------------------------------- text layout

def wrap_lines(content, box_width, measure):
    """Split on '\\n'; with a box width, greedily pack space-separated words.

    A word wider than the box gets its own line and is not broken.
    `measure(s)` returns the advance width of s in project px.
    """
    lines = []
    for paragraph in content.split("\n"):
        if box_width is None:
            lines.append(paragraph)
            continue
        words = paragraph.split(" ")
        line = words[0]
        for word in words[1:]:
            candidate = line + " " + word
            if measure(candidate) <= box_width + EPS:
                line = candidate
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


def layout_text(text, measure, ascent, descent):
    """Box size and line placement of a text clip (local px, origin top-left of the box).

    `text` is clip["text"]; `ascent`/`descent` are the font's positive ascender and
    descender at text["fontSize"] (Canvas fontBoundingBoxAscent/Descent, Pillow getmetrics()).
    The natural size of a text clip is {width, height} of the result.
    """
    pad = text["background"]["padding"] if text.get("background") else 0.0
    advance = text["fontSize"] * text["lineHeight"]
    lines = wrap_lines(text["content"], text["boxWidth"], measure)
    widths = [measure(line) for line in lines]
    content_w = text["boxWidth"] if text["boxWidth"] is not None else max(widths)
    offset = {"left": 0.0, "center": 0.5, "right": 1.0}[text["align"]]
    placed = []
    for i, (line, w) in enumerate(zip(lines, widths)):
        placed.append({
            "text": line, "width": w,
            "x": pad + (content_w - w) * offset,
            "baseline": pad + i * advance + (advance - (ascent + descent)) / 2 + ascent,
        })
    return {"width": content_w + 2 * pad, "height": len(lines) * advance + 2 * pad, "lines": placed}
