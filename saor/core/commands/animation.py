"""Animation commands: keyframes, Camtasia-style zooms, transitions.

Keyframe times are clip-local seconds (0 = the clip's start), so moving a clip
moves its animation with it. See ARCHITECTURE.md 4.6 and 5.3-5.5.
"""

from ..errors import CommandError
from ..model import (ANIMATABLE, EASINGS, EPS, FIELD_SCHEMAS, TRANSITION_TYPES, VISUAL_TYPES, clip_end,
                     ensure_unlocked, find_clip, validate_clip)
from ..registry import command
from ..schema import boolean, ref, nullable, num, obj, string, validate
from ..timing import keyframe_value
from .clips import known_natural_size

PROPERTY = string("x/y (centre px), scale (1 = natural), rotation (deg cw) or opacity.", enum=list(ANIMATABLE))
LOCAL_TIME = num("Clip-local seconds (0 = clip start).", 0, 1_000_000)
EASING = string("Easing of the segment starting here; hold = jump at the next keyframe.",
                enum=list(EASINGS), default="linear")


def _visual_clip(ctx, clip_id):
    track, clip = find_clip(ctx.project, clip_id)
    if clip["type"] not in VISUAL_TYPES:
        raise CommandError("invalid_params", f"Clip '{clip['id']}' is an {clip['type']} clip; only video, "
                                             "image, text and shape clips can be animated.")
    ensure_unlocked(track)
    return clip


def _put_keyframe(frames, time, value, easing):
    """Insert (or replace within EPS) one keyframe, keeping the list sorted by time."""
    frames[:] = [kf for kf in frames if abs(kf["time"] - time) > EPS]
    frames.append({"time": time, "value": value, "easing": easing})
    frames.sort(key=lambda kf: kf["time"])


@command(
    "set_keyframe", category="animation",
    summary="Add or replace a keyframe (x, y, scale, rotation, opacity).",
    description="""
Replaces a keyframe at the same time. A keyframed property ignores its base
value; values hold before the first and after the last keyframe. value uses
the property's range (opacity 0..1, scale 0..100). Zoom-and-pan: add_zoom.""",
    params=obj({
        "clipId": ref("Visual clip."),
        "property": PROPERTY,
        "time": LOCAL_TIME,
        "value": num("Property value."),
        "easing": EASING,
    }, required=["clipId", "property", "time", "value"]),
    mutates=True,
    activity=lambda p, r: f"Keyframe {p['clipId']}.{p['property']} = {p['value']:g} at {p['time']:g}s",
)
def set_keyframe(ctx, p):
    clip = _visual_clip(ctx, p["clipId"])
    prop = p["property"]
    problems = validate(FIELD_SCHEMAS[prop], p["value"], "value")
    if problems:
        raise CommandError("invalid_params", f"{prop}: " + "; ".join(problems), {"problems": problems})
    frames = clip["keyframes"].setdefault(prop, [])
    _put_keyframe(frames, p["time"], p["value"], p["easing"])
    result = {"clipId": clip["id"], "property": prop, "keyframes": frames}
    if p["time"] > clip["duration"] + EPS:
        start = clip["start"]
        result["warnings"] = [f"time {p['time']:g}s is past the end of the clip ({clip['duration']:g}s long), so "
                              f"playback never reaches it. Keyframe times count from the clip's start, which is "
                              f"at {start:g}s on the timeline: for timeline time T send T - {start:g}"]
    return result


@command(
    "remove_keyframe", category="animation",
    summary="Delete one keyframe of a clip property.",
    description="""
Not found -> error listing the existing times. With no keyframes left the
base value applies again.""",
    params=obj({
        "clipId": ref("Visual clip."),
        "property": PROPERTY,
        "time": LOCAL_TIME,
    }, required=["clipId", "property", "time"]),
    mutates=True,
    activity=lambda p, r: f"Removed keyframe {p['clipId']}.{p['property']} at {p['time']:g}s",
)
def remove_keyframe(ctx, p):
    clip = _visual_clip(ctx, p["clipId"])
    prop = p["property"]
    frames = clip["keyframes"].get(prop, [])
    kept = [kf for kf in frames if abs(kf["time"] - p["time"]) > EPS]
    if len(kept) == len(frames):
        times = ", ".join(f"{kf['time']:g}" for kf in frames) or "none"
        raise CommandError("not_found", f"Clip '{clip['id']}' has no {prop} keyframe at {p['time']:g}s. "
                                        f"Existing {prop} keyframe times: {times}.",
                           {"kind": "keyframe", "times": [kf["time"] for kf in frames]})
    if kept:
        clip["keyframes"][prop] = kept
    else:
        del clip["keyframes"][prop]
    return {"clipId": clip["id"], "property": prop, "keyframes": kept}


@command(
    "clear_keyframes", category="animation",
    summary="Remove the keyframes of one or all properties of a clip.",
    description="""
Base values apply again; `cleared` lists the properties that had keyframes.""",
    params=obj({
        "clipId": ref("Visual clip."),
        "property": dict(PROPERTY, description="Property to clear; omitted = all."),
    }, required=["clipId"]),
    mutates=True,
    activity=lambda p, r: f"Cleared keyframes of {p['clipId']}: {', '.join(r.get('cleared', [])) or 'none'}",
)
def clear_keyframes(ctx, p):
    clip = _visual_clip(ctx, p["clipId"])
    props = [p["property"]] if "property" in p else list(clip["keyframes"])
    cleared = [k for k in props if clip["keyframes"].pop(k, None)]
    return {"clipId": clip["id"], "cleared": cleared}


def _cover_clamp(pos, size_before, size_after, centre_before, frame):
    """Keep an axis edge-free: only if it was covered before the zoom."""
    covered = centre_before - size_before / 2 <= EPS and centre_before + size_before / 2 >= frame - EPS
    if not covered:
        return pos
    return min(max(pos, frame - size_after / 2), size_after / 2)


@command(
    "add_zoom", category="animation",
    summary="Zoom-and-pan into a point of a clip (Camtasia-style).",
    description="""
Scales the clip by `scale` so the frame point (focusX, focusY) moves to the
centre, holds, then (zoomOut) returns by start+duration. Writes x/y/scale
keyframes, replacing those inside the range. A clip that filled the frame
stays edge-free. The range must lie inside the clip; the ramp shrinks to fit.
Check with render_frame.""",
    params=obj({
        "clipId": ref("Visual clip, e.g. a screen recording."),
        "start": num("Timeline start, s.", 0, 1_000_000),
        "duration": num("Total length incl. ramps, s.", exclusive_minimum=0, maximum=1_000_000),
        "scale": num("Zoom factor vs the current size.", 1.05, 20),
        "focusX": num("Point to zoom into, project px.", -100000, 100000),
        "focusY": num("Point to zoom into, project px.", -100000, 100000),
        "rampDuration": num("Zoom in/out time, s.", exclusive_minimum=0, maximum=60, default=0.6),
        "easing": string("Ramp easing.", enum=list(EASINGS), default="easeInOut"),
        "zoomOut": boolean("Zoom back out at the end.", default=True),
    }, required=["clipId", "start", "duration", "scale", "focusX", "focusY"]),
    mutates=True,
    activity=lambda p, r: f"Zoom {p['scale']:g}x on {p['clipId']} at {p['start']:g}s for {p['duration']:g}s",
)
def add_zoom(ctx, p):
    project = ctx.project
    clip = _visual_clip(ctx, p["clipId"])
    a = p["start"] - clip["start"]
    b = a + p["duration"]
    if a < -EPS or b > clip["duration"] + EPS:
        raise CommandError("invalid_params", (
            f"The zoom {p['start']:g}s-{p['start'] + p['duration']:g}s is not inside clip '{clip['id']}' "
            f"({clip['start']:g}s-{clip_end(clip):g}s); start and start+duration are timeline seconds."))
    a, b = max(a, 0.0), min(b, clip["duration"])
    ramp = min(p["rampDuration"], (b - a) / 2 if p["zoomOut"] else b - a)
    kfs = clip["keyframes"]

    def value(prop, t):
        return keyframe_value(kfs.get(prop), t, clip[prop])

    before = {prop: value(prop, a) for prop in ("x", "y", "scale")}
    after = {prop: value(prop, b) for prop in ("x", "y", "scale")}
    target = {"scale": before["scale"] * p["scale"],
              "x": project["width"] / 2 + (before["x"] - p["focusX"]) * p["scale"],
              "y": project["height"] / 2 + (before["y"] - p["focusY"]) * p["scale"]}
    if target["scale"] > FIELD_SCHEMAS["scale"]["maximum"]:
        raise CommandError("invalid_params", f"The clip's scale at the zoom start is {before['scale']:g}, so "
                                             f"zooming {p['scale']:g}x would exceed the maximum scale 100.")
    natural = known_natural_size(ctx, clip)
    if natural:
        for axis, size, frame in (("x", natural["width"], project["width"]),
                                  ("y", natural["height"], project["height"])):
            target[axis] = _cover_clamp(target[axis], size * before["scale"], size * target["scale"],
                                        before[axis], frame)
    for prop in ("x", "y", "scale"):
        frames = [kf for kf in kfs.get(prop, []) if not a - EPS <= kf["time"] <= b + EPS]
        _put_keyframe(frames, a, before[prop], p["easing"])
        _put_keyframe(frames, a + ramp, target[prop], "linear")
        if p["zoomOut"]:
            _put_keyframe(frames, b - ramp, target[prop], p["easing"])
            _put_keyframe(frames, b, after[prop], "linear")
        kfs[prop] = frames
    validate_clip(project, clip)
    return {"clipId": clip["id"], "keyframes": {k: kfs[k] for k in ("scale", "x", "y")}}


@command(
    "set_transition", category="animation",
    summary="Set or remove a visual clip's in/out transition.",
    description="""
fade = opacity; zoom = from half size + fade; slide-* = moves a full
frame width/height that way (slide-right: in from left, out to
right). Duration is capped at the clip's. Cross-dissolve: fade-out over a
fade-in on an overlapping clip on another track.""",
    params=obj({
        "clipId": ref("Visual clip."),
        "which": string("Clip edge(s).", enum=["in", "out", "both"]),
        "type": nullable(string("null removes.", enum=list(TRANSITION_TYPES) + [None])),
        "duration": num("Seconds.", exclusive_minimum=0, maximum=60, default=0.5),
    }, required=["clipId", "which", "type"]),
    mutates=True,
    activity=lambda p, r: (f"Removed {p['which']} transition of {p['clipId']}" if p["type"] is None else
                           f"{p['type']} {p['which']} transition on {p['clipId']} ({p['duration']:g}s)"),
)
def set_transition(ctx, p):
    clip = _visual_clip(ctx, p["clipId"])
    keys = {"in": ["transitionIn"], "out": ["transitionOut"], "both": ["transitionIn", "transitionOut"]}
    for key in keys[p["which"]]:
        clip[key] = None if p["type"] is None else {"type": p["type"],
                                                    "duration": min(p["duration"], clip["duration"])}
    return {"clipId": clip["id"], "transitionIn": clip["transitionIn"], "transitionOut": clip["transitionOut"]}
