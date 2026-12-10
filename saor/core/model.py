"""The project document: factories, field schemas, validation and lookups.

The project is plain JSON-able dicts (see ARCHITECTURE.md "Data model"). This
module is the single place that knows field names, defaults and ranges. The
editable clip fields are declared once as JSON Schema in FIELD_SCHEMAS; the
`update_clip` command, the GUI inspector (via /api/commands) and validation all
use those schemas.
"""

import copy
import secrets
from datetime import datetime, timezone

from .errors import CommandError, not_found
from .schema import (array, boolean, color, hex_color, integer, nullable, num, obj, pixels, seconds, string,
                     validate)
# Normative time maths lives in timing.py; these names are re-exported from here.
from .timing import ANIMATABLE, EPS, clip_end, keyframe_value, project_duration  # noqa: F401

PROJECT_VERSION = 1
MIN_DURATION = 0.01        # shortest clip, seconds
SPEED_RANGE = (0.1, 10.0)

CLIP_TYPES = ("video", "audio", "image", "text", "shape")
SOURCE_TYPES = ("video", "audio")              # have assetId + trimStart + speed
ASSET_TYPES = ("video", "audio", "image")      # have assetId
VISUAL_TYPES = ("video", "image", "text", "shape")
AUDIO_TYPES = ("video", "audio")
EASINGS = ("linear", "easeIn", "easeOut", "easeInOut", "hold")
TRANSITION_TYPES = ("fade", "slide-left", "slide-right", "slide-up", "slide-down", "zoom")
DEFAULT_DURATION = 5.0     # image / text / shape clips, seconds


def new_id(prefix):
    """Short random id like 'clip_3f9a2b1c'. Readable for agents, unique enough per project."""
    return f"{prefix}_{secrets.token_hex(4)}"


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


# ------------------------------------------------------------------ schemas

PROJECT_SETTINGS = {
    "name": string("Project name.", min_length=1, max_length=200),
    "width": integer("Frame width, px (even).", 16, 7680),
    "height": integer("Frame height, px (even).", 16, 4320),
    "fps": num("Frames per second.", 1, 120),
    "backgroundColor": color("Shown where no clip covers the frame."),
}

# Nested fields carry a description only when key + range do not say it all;
# the colour format and units are stated once in the patch schema description.
TRANSITION = obj({
    "type": string(None, enum=list(TRANSITION_TYPES)),
    "duration": num("Seconds; at most the clip duration.", exclusive_minimum=0, maximum=60),
}, description="Over the clip's first (in) / last (out) `duration` s; null = none.")

TEXT_FIELDS = {
    "content": string("'\\n' starts a new line.", max_length=10000),
    "fontFamily": string("See list_fonts; unknown families fall back to Inter.", min_length=1),
    "fontSize": num(None, 1, 2000),
    "fontWeight": integer("Nearest available weight is used.", 100, 900),
    "italic": boolean(None),
    "color": hex_color(),
    "align": string(None, enum=["left", "center", "right"]),
    "lineHeight": num("Multiple of fontSize.", 0.5, 5),
    "boxWidth": nullable(num("Wrap width (excluding padding); null = no wrapping.", 1, 100000)),
    "background": nullable(obj({
        "color": hex_color(), "padding": num(None, 0, 1000), "radius": num(None, 0, 1000),
    }, description="Box behind the text; null = none.")),
    "stroke": nullable(obj({
        "color": hex_color(), "width": num("Outside the glyph edge.", 0, 100),
    }, description="Glyph outline; null = none.")),
    "shadow": nullable(obj({
        "color": hex_color(), "offsetX": num(None, -1000, 1000), "offsetY": num(None, -1000, 1000),
        "blur": num("Gaussian sigma = blur/2.", 0, 200),
    }, description="Drop shadow; null = none.")),
}

SHAPE_FIELDS = {
    "kind": string("Shape kind.", enum=["rect", "ellipse", "line", "arrow"]),
    "width": num("Box width.", 1, 100000),
    "height": num("Box height.", 1, 100000),
    "fill": nullable(hex_color("rect/ellipse fill; null = none.")),
    "stroke": nullable(hex_color("Outline, or line/arrow colour; null = none.")),
    "strokeWidth": num("Outline/line thickness.", 0, 1000),
    "radius": num("rect corner radius.", 0, 100000),
}

FIELD_SCHEMAS = {
    "name": string("Display name.", max_length=200),
    # visual
    "x": pixels("Centre x (0 = left edge)."),
    "y": pixels("Centre y (0 = top edge)."),
    "scale": num("1 = natural size: media fitted to the frame, not its pixel size.", 0, 100),
    "rotation": num("Degrees clockwise.", -36000, 36000),
    "flipX": boolean("Mirror left-right in place."),
    "opacity": num(None, 0, 1),
    "crop": obj({k: num(None, 0, 1) for k in ("left", "top", "right", "bottom")},
                description="Fraction of the source hidden at each edge (a mask; nothing moves). "
                            "left+right and top+bottom < 1."),
    "effects": obj({
        "brightness": num(None, 0, 3), "contrast": num(None, 0, 3),
        "saturation": num("0 = greyscale.", 0, 3), "blur": num("Gaussian sigma.", 0, 100),
    }, description="CSS filter semantics; 1 = unchanged (blur 0)."),
    "transitionIn": nullable(TRANSITION),
    "transitionOut": nullable(TRANSITION),
    # audio
    "volume": num("Linear gain; 1 = original.", 0, 2),
    "muted": boolean(None),
    "audioFadeIn": num("Linear fade; at most the clip duration.", 0, 3600),
    "audioFadeOut": num("Linear fade; at most the clip duration.", 0, 3600),
    # type-specific groups
    "text": obj(TEXT_FIELDS, description="Text clips only."),
    "shape": obj(SHAPE_FIELDS, description="Shape clips only."),
}

# Timing fields. Not part of FIELD_SCHEMAS/EDITABLE_BY_TYPE (those are the
# "appearance" fields); update_clip accepts them too and re-checks overlaps and
# the asset invariant. trimStart/speed only apply to SOURCE_TYPES.
TIMING_FIELDS = {
    "start": seconds("Timeline start."),
    "duration": seconds("Timeline length.", MIN_DURATION),
    "trimStart": seconds("Source seconds skipped (video/audio)."),
    "speed": num("Playback rate, pitch preserved (video/audio).", SPEED_RANGE[0], SPEED_RANGE[1]),
}

_VISUAL = ["x", "y", "scale", "rotation", "flipX", "opacity", "crop", "effects", "transitionIn", "transitionOut"]
_AUDIO = ["volume", "muted", "audioFadeIn", "audioFadeOut"]
EDITABLE_BY_TYPE = {
    "video": ["name"] + _VISUAL + _AUDIO,
    "audio": ["name"] + _AUDIO,
    "image": ["name"] + _VISUAL,
    "text": ["name"] + _VISUAL + ["text"],
    "shape": ["name"] + _VISUAL + ["shape"],
}

# Value used as the merge base when a patch sets a field that is currently null.
NULL_BASES = {
    ("transitionIn",): {"type": "fade", "duration": 0.5},
    ("transitionOut",): {"type": "fade", "duration": 0.5},
    ("text", "background"): {"color": "#000000b3", "padding": 24, "radius": 12},
    ("text", "stroke"): {"color": "#000000", "width": 4},
    ("text", "shadow"): {"color": "#00000080", "offsetX": 4, "offsetY": 4, "blur": 8},
}

TEXT_DEFAULT = {
    "content": "Text", "fontFamily": "Inter", "fontSize": 96, "fontWeight": 700, "italic": False,
    "color": "#ffffff", "align": "center", "lineHeight": 1.2, "boxWidth": None,
    "background": None, "stroke": None, "shadow": None,
}
SHAPE_DEFAULT = {
    "kind": "rect", "width": 400, "height": 225, "fill": "#ffffff", "stroke": None,
    "strokeWidth": 0, "radius": 0,
}
KEYFRAME = obj({
    "time": seconds("Seconds from the clip start."),
    "value": num("Property value at that time (same range as the property)."),
    "easing": string("Easing of the segment that starts at this keyframe.", enum=list(EASINGS)),
}, required=["time", "value", "easing"])


def patch_schema(clip_type):
    """JSON Schema of an update_clip patch for one clip type."""
    return obj({k: FIELD_SCHEMAS[k] for k in EDITABLE_BY_TYPE[clip_type]},
               description=f"Fields of a {clip_type} clip to change (deep-merged).")


def any_patch_schema():
    """Union of all editable fields; per-type applicability is checked in validate_patch."""
    return obj(dict(FIELD_SCHEMAS), description=(
        "Clip fields, deep-merged: objects merge key by key, null clears a nullable object, other values "
        "replace. Units: seconds, project px; colours '#rrggbb' or '#rrggbbaa'. Fields that do not apply "
        "to the clip type are rejected."))


# ---------------------------------------------------------------- factories

def new_project(name="Untitled", width=1920, height=1080, fps=30, project_id=None):
    stamp = now_iso()
    return {
        "version": PROJECT_VERSION, "id": project_id or new_id("proj"), "name": name,
        "width": width, "height": height, "fps": fps, "backgroundColor": "#000000",
        "assets": [], "tracks": [], "markers": [], "createdAt": stamp, "updatedAt": stamp,
    }


def new_track(name, track_id=None):
    return {"id": track_id or new_id("track"), "name": name,
            "muted": False, "hidden": False, "locked": False, "clips": []}


def new_clip(project, clip_type, asset=None, clip_id=None):
    """A complete clip of `clip_type` with every default filled. Timing is set by the caller."""
    clip = {"id": clip_id or new_id("clip"), "type": clip_type,
            "name": asset["name"] if asset else clip_type.capitalize(),
            "start": 0.0, "duration": DEFAULT_DURATION}
    if clip_type in ASSET_TYPES:
        clip["assetId"] = asset["id"]
    if clip_type in SOURCE_TYPES:
        clip.update(trimStart=0.0, speed=1.0, duration=float(asset["duration"]))
    if clip_type in VISUAL_TYPES:
        clip.update(
            x=project["width"] / 2, y=project["height"] / 2, scale=1.0, rotation=0.0, flipX=False,
            opacity=1.0, crop={"left": 0, "top": 0, "right": 0, "bottom": 0},
            effects={"brightness": 1, "contrast": 1, "saturation": 1, "blur": 0},
            transitionIn=None, transitionOut=None, keyframes={},
        )
    if clip_type in AUDIO_TYPES:
        clip.update(volume=1.0, muted=False, audioFadeIn=0.0, audioFadeOut=0.0)
    if clip_type == "text":
        clip["text"] = copy.deepcopy(TEXT_DEFAULT)
    if clip_type == "shape":
        clip["shape"] = copy.deepcopy(SHAPE_DEFAULT)
    return clip


def clip_type_for_asset(asset):
    return {"video": "video", "audio": "audio", "image": "image"}[asset["kind"]]


# ------------------------------------------------------------------ lookups

def find_track(project, track_id):
    for track in project["tracks"]:
        if track["id"] == track_id:
            return track
    raise not_found("track", track_id, (t["id"] for t in project["tracks"]))


def iter_clips(project):
    for track in project["tracks"]:
        for clip in track["clips"]:
            yield track, clip


def find_clip(project, clip_id):
    """Return (track, clip)."""
    for track, clip in iter_clips(project):
        if clip["id"] == clip_id:
            return track, clip
    raise not_found("clip", clip_id, (c["id"] for _, c in iter_clips(project)))


def find_asset(project, asset_id):
    for asset in project["assets"]:
        if asset["id"] == asset_id:
            return asset
    raise not_found("asset", asset_id, (a["id"] for a in project["assets"]))


def all_ids(project):
    ids = {project["id"]}
    ids.update(a["id"] for a in project["assets"])
    ids.update(m["id"] for m in project["markers"])
    for track in project["tracks"]:
        ids.add(track["id"])
        ids.update(c["id"] for c in track["clips"])
    return ids


def claim_id(project, wanted, prefix):
    """Use a caller-chosen id (so batches can reference it) or generate one."""
    if wanted is None:
        return new_id(prefix)
    if wanted in all_ids(project):
        raise CommandError("conflict", f"The id '{wanted}' is already used in this project; choose another.")
    return wanted


def ensure_unlocked(track):
    if track["locked"]:
        raise CommandError("locked", f"Track '{track['id']}' ({track['name']}) is locked; "
                                     "unlock it with update_track {locked: false} first.")


# ------------------------------------------------------------ track timing

def free_gaps(track, ignore_id=None):
    """Free [start, end) ranges on a track; the last gap ends at None (= infinity)."""
    gaps, cursor = [], 0.0
    for clip in track["clips"]:
        if clip["id"] == ignore_id:
            continue
        if clip["start"] > cursor + EPS:
            gaps.append([round(cursor, 6), round(clip["start"], 6)])
        cursor = max(cursor, clip_end(clip))
    gaps.append([round(cursor, 6), None])
    return gaps


def is_free(track, start, duration, ignore_id=None):
    end = start + duration
    return all(c["id"] == ignore_id or end <= c["start"] + EPS or start >= clip_end(c) - EPS
               for c in track["clips"])


def check_free(track, start, duration, ignore_id=None):
    """Raise a conflict naming the blocking clip and listing the free gaps."""
    end = start + duration
    for other in track["clips"]:
        if other["id"] == ignore_id:
            continue
        if end > other["start"] + EPS and start < clip_end(other) - EPS:
            gaps = ", ".join(f"{a:g}-{'end' if b is None else f'{b:g}'}" for a, b in free_gaps(track, ignore_id))
            raise CommandError(
                "conflict",
                f"{start:g}s-{end:g}s on track '{track['id']}' overlaps clip '{other['id']}' "
                f"(\"{other['name']}\", {other['start']:g}s-{clip_end(other):g}s). "
                f"Free ranges on this track: {gaps}. Use another start, another track, or add_track.",
                {"blockingClipId": other["id"], "freeRanges": free_gaps(track, ignore_id)})


def insert_clip(track, clip):
    track["clips"].append(clip)
    sort_clips(track)


def sort_clips(track):
    """Restore the 'clips sorted by start' invariant after a start changed."""
    track["clips"].sort(key=lambda c: c["start"])


# ------------------------------------------------------------ timing edits

def fit_to_duration(clip, keep=()):
    """Shorten transitions and audio fades that are longer than the (new) clip duration.

    Keys in `keep` are left alone so values the caller set explicitly are
    validated (and rejected) instead of silently changed.
    """
    for key in ("transitionIn", "transitionOut"):
        if key not in keep and clip.get(key) and clip[key]["duration"] > clip["duration"]:
            clip[key]["duration"] = clip["duration"]
    for key in ("audioFadeIn", "audioFadeOut"):
        if key not in keep and key in clip and clip[key] > clip["duration"]:
            clip[key] = clip["duration"]


def shift_keyframes(clip, delta):
    """Add `delta` seconds to every keyframe time (they are clip-relative).

    Used when a clip's start edge moves but its animation must stay put on the
    timeline (trim, split). Keyframes pushed before 0 are dropped and replaced
    by one at 0 holding the value the curve had there; that keyframe is linear
    (or hold, if it falls in a hold segment), so a partial eased segment is
    approximated linearly.
    """
    for prop, frames in list(clip.get("keyframes", {}).items()):
        if not frames:
            continue
        cut = -delta                       # old local time that becomes the new 0
        kept = [dict(kf, time=max(0.0, kf["time"] + delta)) for kf in frames if kf["time"] + delta >= -EPS]
        if len(kept) < len(frames) and (not kept or kept[0]["time"] > EPS):  # pin the value at 0
            before = [kf for kf in frames if kf["time"] <= cut + EPS]
            easing = "hold" if before and before[-1]["easing"] == "hold" else "linear"
            kept.insert(0, {"time": 0.0, "value": keyframe_value(frames, cut, None), "easing": easing})
        clip["keyframes"][prop] = kept


def scale_keyframe_times(clip, factor):
    """Stretch keyframe times, e.g. when a speed change stretches the clip's content."""
    for frames in clip.get("keyframes", {}).values():
        for kf in frames:
            kf["time"] *= factor


# --------------------------------------------------------------- patching

def deep_merge(target, patch, path=()):
    """Merge `patch` into `target` in place. Dicts merge; null and scalars/lists replace.

    Setting a nullable object that is currently null starts from NULL_BASES so a
    partial patch like {"background": {"color": "#f00"}} yields a complete object.
    """
    for key, value in patch.items():
        here = path + (key,)
        if isinstance(value, dict):
            current = target.get(key)
            if not isinstance(current, dict):
                current = copy.deepcopy(NULL_BASES.get(here, {}))
                target[key] = current
            deep_merge(current, value, here)
        else:
            target[key] = copy.deepcopy(value)
    return target


def validate_patch(clip, patch):
    """Reject fields that do not apply to the clip's type, with the list that does."""
    allowed = EDITABLE_BY_TYPE[clip["type"]]
    wrong = [k for k in patch if k not in allowed]
    if wrong:
        raise CommandError("invalid_params",
                           f"Field(s) {', '.join(wrong)} do not apply to {clip['type']} clip '{clip['id']}'. "
                           f"Editable fields for {clip['type']} clips: {', '.join(allowed)}.")


def validate_clip(project, clip):
    """Full check of one clip (types, ranges and cross-field rules). Raises invalid_params."""
    problems = validate(patch_schema(clip["type"]),
                        {k: clip[k] for k in EDITABLE_BY_TYPE[clip["type"]]}, f"clip {clip['id']}")
    asset = find_asset(project, clip["assetId"]) if clip["type"] in SOURCE_TYPES else {}
    # trimStart at or past the asset's end is the one problem to report: the zero duration follows from it.
    past_end = asset.get("duration") is not None and clip["trimStart"] >= asset["duration"] - 1e-3
    if clip["start"] < 0:
        problems.append(f"start {clip['start']} must be >= 0")
    if clip["duration"] < MIN_DURATION - EPS and not past_end:
        problems.append(f"duration {clip['duration']} must be >= {MIN_DURATION}")
    if clip["type"] in SOURCE_TYPES:
        lo, hi = SPEED_RANGE
        if not lo <= clip["speed"] <= hi:
            problems.append(f"speed {clip['speed']} must be within {lo}..{hi}")
        if clip["trimStart"] < 0:
            problems.append(f"trimStart {clip['trimStart']} must be >= 0")
        used = clip["trimStart"] + clip["duration"] * clip["speed"]
        if past_end:
            problems.append(f"trimStart {clip['trimStart']:g}s is at or past the end of the asset "
                            f"({asset['duration']:g}s long)")
        elif asset.get("duration") is not None and used > asset["duration"] + 1e-3:
            max_dur = (asset["duration"] - clip["trimStart"]) / clip["speed"]
            problems.append(f"trimStart + duration*speed = {used:.3f}s exceeds the asset length "
                            f"{asset['duration']:.3f}s (max duration here is {max_dur:.3f}s)")
    if clip["type"] in VISUAL_TYPES and not problems:
        crop = clip["crop"]
        if crop["left"] + crop["right"] >= 1 or crop["top"] + crop["bottom"] >= 1:
            problems.append("crop left+right and top+bottom must each be < 1")
        for key in ("transitionIn", "transitionOut"):
            if clip[key] and clip[key]["duration"] > clip["duration"] + EPS:
                problems.append(f"{key}.duration {clip[key]['duration']} exceeds clip duration {clip['duration']:g}")
        for prop, frames in clip["keyframes"].items():
            if prop not in ANIMATABLE:
                problems.append(f"keyframes.{prop}: only {', '.join(ANIMATABLE)} can be animated")
            problems += validate(array(KEYFRAME, "keyframes"), frames, f"keyframes.{prop}")
    if clip["type"] in AUDIO_TYPES and not problems:
        for key in ("audioFadeIn", "audioFadeOut"):
            if clip[key] > clip["duration"] + EPS:
                problems.append(f"{key} {clip[key]} exceeds clip duration {clip['duration']:g}")
    if problems:
        raise CommandError("invalid_params", "; ".join(problems), {"problems": problems})


def fill_defaults(project):
    """Add clip fields that are newer than the saved file, with their defaults (flipX).

    Builds from before a field existed still load files that carry it: validate_clip
    only reads the fields it knows.
    """
    for _, clip in iter_clips(project):
        if clip.get("type") in VISUAL_TYPES:
            clip.setdefault("flipX", False)
    return project


def validate_project(project):
    """Sanity check used on load and in tests: version, every clip, no overlaps."""
    if project.get("version") != PROJECT_VERSION:
        raise CommandError("unsupported", f"Project version {project.get('version')} is not supported "
                                          f"(this build reads version {PROJECT_VERSION}).")
    for track in project["tracks"]:
        for i, clip in enumerate(track["clips"]):
            validate_clip(project, clip)
            if i and track["clips"][i - 1]["start"] + track["clips"][i - 1]["duration"] > clip["start"] + EPS:
                raise CommandError("conflict", f"Clips overlap on track '{track['id']}' at clip '{clip['id']}'.")


# ---------------------------------------------------------------- resizing

_SIZE_PATHS = [("effects", "blur"), ("text", "fontSize"), ("text", "boxWidth"),
               ("text", "background", "padding"), ("text", "background", "radius"),
               ("text", "stroke", "width"), ("text", "shadow", "offsetX"), ("text", "shadow", "offsetY"),
               ("text", "shadow", "blur"), ("shape", "width"), ("shape", "height"),
               ("shape", "strokeWidth"), ("shape", "radius")]


def rescale_project(project, new_width, new_height):
    """Keep the layout when the frame size changes.

    Positions (x/y and their keyframes) scale per axis so clips keep their
    relative place; pixel sizes (font size, shape size, blur...) scale by the
    smaller axis factor so nothing is distorted. Media clips need nothing: their
    natural size is always "fit inside the frame".
    """
    sx, sy = new_width / project["width"], new_height / project["height"]
    k = min(sx, sy)
    for _, clip in iter_clips(project):
        if clip["type"] not in VISUAL_TYPES:
            continue
        clip["x"] *= sx
        clip["y"] *= sy
        for prop, factor in (("x", sx), ("y", sy)):
            for kf in clip["keyframes"].get(prop, []):
                kf["value"] *= factor
        for path in _SIZE_PATHS:
            parent = clip
            for key in path[:-1]:
                parent = parent.get(key) if isinstance(parent, dict) else None
            if isinstance(parent, dict) and isinstance(parent.get(path[-1]), (int, float)):
                parent[path[-1]] = parent[path[-1]] * k
    project["width"], project["height"] = new_width, new_height
