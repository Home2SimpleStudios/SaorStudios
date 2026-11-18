"""FFmpeg expressions for animated geometry, mirroring timing.resolve_visual (5.3-5.5).

Each function returns an FFmpeg expression string of the clip-local time `L`
(itself an expression). The formulas are the ones in core/timing.py, written in
FFmpeg's expression language: if/lt/lte/clip/max and plain arithmetic. Opacity is
not handled here (FFmpeg cannot take an expression for it; see graph.py).
"""

from ..core import timing


def num(value):
    """A number literal that FFmpeg parses back to the same double (negatives parenthesised,
    no exponent notation, which FFmpeg's SI-suffix parser could misread)."""
    text = repr(float(value))
    if "e" in text:
        text = f"{float(value):.20f}".rstrip("0").rstrip(".") or "0"
    return f"({text})" if text.startswith("-") else text


def ease(name, u):
    """timing.ease as an expression of `u`, which must already be clamped to [0, 1]."""
    return {
        "linear": f"{u}",
        "easeIn": f"{u}*{u}",
        "easeOut": f"(1-(1-{u})*(1-{u}))",
        "easeInOut": f"{u}*{u}*(3-2*{u})",
        "hold": "0",
    }[name]


def keyframes(frames, base, L):
    """timing.keyframe_value: piecewise easing polynomials as nested if()s."""
    if not frames:
        return num(base)
    expr = num(frames[-1]["value"])
    for a, b in reversed(list(zip(frames, frames[1:]))):
        u = f"clip(({L}-{num(a['time'])})/{num(b['time'] - a['time'])},0,1)"
        segment = f"({num(a['value'])}+{num(b['value'] - a['value'])}*{ease(a['easing'], u)})"
        expr = f"if(lt({L},{num(b['time'])}),{segment},{expr})"
    return f"if(lte({L},{num(frames[0]['time'])}),{num(frames[0]['value'])},{expr})"


def transition_e(clip, which, L):
    """timing.transition_progress: eased visibility of transitionIn/transitionOut."""
    d = clip[which]["duration"]
    remaining = L if which == "transitionIn" else f"({num(clip['duration'])}-{L})"
    return ease("easeInOut", f"clip({remaining}/{num(d)},0,1)")


def geometry(clip, project, L):
    """{x, y, scale, rotation} expressions: keyframes, then transitions in, out (resolve_visual)."""
    kfs = clip.get("keyframes") or {}
    out = {p: keyframes(kfs.get(p), clip[p], L) for p in ("x", "y", "scale", "rotation")}
    for which, entering in (("transitionIn", True), ("transitionOut", False)):
        tr = clip.get(which)
        if not tr or tr["type"] == "fade":
            continue
        e = transition_e(clip, which, L)
        if tr["type"] == "zoom":
            out["scale"] = f"({out['scale']})*(0.5+0.5*{e})"
            continue
        dx, dy = timing.SLIDE_DIRECTIONS[tr["type"]]
        sign = -1 if entering else 1
        if dx:
            out["x"] = f"({out['x']})+{num(sign * dx * project['width'])}*(1-{e})"
        if dy:
            out["y"] = f"({out['y']})+{num(sign * dy * project['height'])}*(1-{e})"
    out["scale"] = f"max(0,{out['scale']})"
    return out
