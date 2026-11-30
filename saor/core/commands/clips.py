"""Clip commands: create, edit, move, trim, split, duplicate, speed, inspect.

Tool-list size matters (every MCP agent loads it), so the full clip-field
schema is published once, in update_clip.patch; add_clip.props and
add_text.style are open objects validated here against the same schemas.
"""

import copy

from ..errors import CommandError
from ..model import (ANIMATABLE, ASSET_TYPES, CLIP_TYPES, EPS, MIN_DURATION, SHAPE_DEFAULT,
                     SHAPE_FIELDS, SOURCE_TYPES, TEXT_FIELDS, TIMING_FIELDS, VISUAL_TYPES,
                     any_patch_schema, check_free, claim_id, clip_end, clip_type_for_asset,
                     deep_merge, ensure_unlocked, find_asset, find_clip, find_track,
                     fit_to_duration, insert_clip, is_free, new_clip, new_track, project_duration,
                     scale_keyframe_times, shift_keyframes, sort_clips, validate_clip,
                     validate_patch)
from ..registry import command
from ..schema import ID_PATTERN, array, boolean, ref, num, obj, string, validate
from ..timing import contain_size, crop_rect, drawn_rect, keyframe_value

ALLOWED_TYPES_FOR_ASSET = {"video": ("video", "audio"), "audio": ("audio",), "image": ("image",)}
LINE_DEFAULTS = {"fill": None, "stroke": "#ffffff", "strokeWidth": 8, "height": 40}
PROPS_SCHEMA = any_patch_schema()                         # runtime check of add_clip.props
STYLE_SCHEMA = obj({k: v for k, v in TEXT_FIELDS.items() if k != "content"})   # add_text.style

START = num("Timeline start, s; default per placement rules.", 0, 1_000_000)
DURATION = num("Timeline length, s.", MIN_DURATION, 1_000_000)
TRACK = ref("Target track; omitted = automatic placement.")
X = num("Centre x, project px; default frame centre.", -100000, 100000)
Y = num("Centre y, project px; default frame centre.", -100000, 100000)
NEW_ID = string("Optional id for the new clip.", pattern=ID_PATTERN)
PLACEMENT = """
Placement: trackId given -> that track, start defaults to its end; else start
= timeline end, on the topmost free unlocked track or a new top track.
Overlap -> conflict (lists free ranges)."""


def _invalid(message, details=None):
    return CommandError("invalid_params", message, details)


def _check(schema, value, path):
    problems = validate(schema, value, path)
    if problems:
        raise _invalid("; ".join(problems), {"problems": problems})


def _free_track(project, start, duration, prefer=()):
    """First unlocked free track among `prefer`, else the topmost unlocked free one, else None."""
    for track in list(prefer) + list(reversed(project["tracks"])):
        if not track["locked"] and is_free(track, start, duration):
            return track
    return None


def _new_track(project, index=None):
    track = new_track(f"Track {len(project['tracks']) + 1}")
    project["tracks"].insert(len(project["tracks"]) if index is None else index, track)
    return track


def _added(clip, track):
    return {"clipId": clip["id"], "trackId": track["id"], "type": clip["type"],
            "start": clip["start"], "duration": clip["duration"]}


def known_natural_size(ctx, clip):
    """Size at scale 1, or None when it is not known here (audio, media without size, no text hook)."""
    if clip["type"] == "shape":
        return {"width": clip["shape"]["width"], "height": clip["shape"]["height"]}
    if clip["type"] == "text":
        text_size = getattr(ctx.services, "text_size", None)
        return text_size(clip["text"]) if text_size else None
    if clip["type"] in ("video", "image"):
        asset = find_asset(ctx.project, clip["assetId"])
        if asset.get("width") and asset.get("height"):
            return contain_size(asset["width"], asset["height"], ctx.project["width"], ctx.project["height"])
    return None


def _with_box(ctx, clip, result):
    """Add `box`: the visible drawn rect at the clip's first frame (crop applied; no rotation/transitions)."""
    natural = known_natural_size(ctx, clip)
    if natural:
        state = {k: keyframe_value(clip["keyframes"].get(k), 0.0, clip[k]) for k in ("x", "y", "scale")}
        rect, part = drawn_rect(natural, state), crop_rect(natural, clip["crop"])
        s = state["scale"]
        result["box"] = {"left": round(rect["left"] + part["left"] * s, 2),
                         "top": round(rect["top"] + part["top"] * s, 2),
                         "width": round(part["width"] * s, 2), "height": round(part["height"] * s, 2)}
    return result


def _added_activity(p, r):
    return f"Added {r.get('type')} clip {r.get('clipId')} at {r.get('start', 0):g}s"


# ------------------------------------------------------------------ create

@command(
    "add_clip", category="clips",
    summary="Add a clip from an asset (or a text/shape clip) to the timeline.",
    description="""
Give assetId (type inferred; 'audio' = sound of a video) or type text/shape
(add_text/add_shape are simpler). Default duration: rest of the asset, else
5 s.""" + PLACEMENT,
    params=obj({
        "type": string("Clip type; optional with assetId.", enum=list(CLIP_TYPES)),
        "assetId": ref("Asset to use (list_assets)."),
        "trackId": TRACK,
        "start": START,
        "duration": DURATION,
        "trimStart": num("Source seconds skipped (video/audio).", 0, 1_000_000),
        "id": NEW_ID,
        "props": obj({}, additional=True, description=(
            "Initial non-timing fields; same schema as update_clip.patch, e.g. "
            "{\"text\": {\"content\": \"Hi\"}, \"y\": 900}. Timing goes in start/duration/trimStart "
            "(speed: set_clip_speed).")),
    }),
    mutates=True,
    activity=_added_activity,
)
def add_clip(ctx, p):
    project = ctx.project
    asset = find_asset(project, p["assetId"]) if "assetId" in p else None
    clip_type = p.get("type") or (clip_type_for_asset(asset) if asset else None)
    if clip_type is None:
        raise _invalid("Give assetId (for video/audio/image) or type 'text'/'shape'.")
    if clip_type in ASSET_TYPES and asset is None:
        raise _invalid(f"A {clip_type} clip needs assetId; see list_assets.")
    if asset is not None and clip_type not in ALLOWED_TYPES_FOR_ASSET[asset["kind"]]:
        raise _invalid(f"Asset '{asset['id']}' is {asset['kind']}; it can make "
                       f"{' or '.join(ALLOWED_TYPES_FOR_ASSET[asset['kind']])} clips, not {clip_type}.")
    if clip_type in SOURCE_TYPES and asset.get("duration") is None:
        raise CommandError("invalid_state", f"Asset '{asset['id']}' has no known duration; re-import it.")
    if "trimStart" in p and clip_type not in SOURCE_TYPES:
        raise _invalid("trimStart only applies to video and audio clips.")

    clip = new_clip(project, clip_type, asset, claim_id(project, p.get("id"), "clip"))
    if clip_type in SOURCE_TYPES:
        clip["trimStart"] = p.get("trimStart", 0.0)
        clip["duration"] = max(asset["duration"] - clip["trimStart"], 0.0)
    if "duration" in p:
        clip["duration"] = p["duration"]
    if p.get("props"):
        timing = [k for k in p["props"] if k in TIMING_FIELDS]
        if timing:
            raise _invalid(f"props cannot set {', '.join(timing)}; use add_clip's start/duration/trimStart "
                           "params (and set_clip_speed for speed).")
        _check(PROPS_SCHEMA, p["props"], "params.props")
        validate_patch(clip, p["props"])
        deep_merge(clip, p["props"])

    if "trackId" in p:
        track = find_track(project, p["trackId"])
        ensure_unlocked(track)
        clip["start"] = p.get("start", max((clip_end(c) for c in track["clips"]), default=0.0))
        check_free(track, clip["start"], clip["duration"])
    else:
        clip["start"] = p.get("start", project_duration(project))
        track = _free_track(project, clip["start"], clip["duration"]) or _new_track(project)
    validate_clip(project, clip)
    insert_clip(track, clip)
    return _with_box(ctx, clip, _added(clip, track))


@command(
    "add_text", category="clips",
    summary="Add a text (title/caption/label) clip.",
    description="""
5 s at (x, y). style = update_clip.patch.text fields (font, color,
background, stroke, shadow...). Placement as add_clip.""",
    params=obj({
        "content": string("Text; '\\n' starts a new line.", max_length=10000),
        "start": START,
        "duration": DURATION,
        "trackId": TRACK,
        "x": X,
        "y": Y,
        "id": NEW_ID,
        "style": obj({}, additional=True, description="Text fields, same schema as update_clip.patch.text "
                                                      "minus content."),
    }, required=["content"]),
    mutates=True,
    activity=lambda p, r: f"Added text \"{p['content'][:40]}\" ({r.get('clipId')}) at {r.get('start', 0):g}s",
)
def add_text(ctx, p):
    _check(STYLE_SCHEMA, p.get("style", {}), "params.style")
    props = {"text": {**p.get("style", {}), "content": p["content"]}}
    props.update({k: p[k] for k in ("x", "y") if k in p})
    return add_clip(ctx, {"type": "text", "props": props,
                          **{k: p[k] for k in ("start", "duration", "trackId", "id") if k in p}})


@command(
    "add_shape", category="clips",
    summary="Add a shape clip: rectangle, ellipse, line or arrow.",
    description="""
A width x height px box at (x, y), 5 s. rect/ellipse: white 400x225 fill.
line/arrow: left to right, stroke '#ffffff', strokeWidth 8, height 40.
Colours '#rrggbb[aa]'. Placement as add_clip.""",
    params=obj({
        "kind": SHAPE_FIELDS["kind"],
        "start": START,
        "duration": DURATION,
        "trackId": TRACK,
        "x": X,
        "y": Y,
        **{k: SHAPE_FIELDS[k] for k in ("width", "height", "fill", "stroke", "strokeWidth", "radius")},
        "id": NEW_ID,
    }, required=["kind"]),
    mutates=True,
    activity=lambda p, r: f"Added {p['kind']} shape {r.get('clipId')} at {r.get('start', 0):g}s",
)
def add_shape(ctx, p):
    shape = dict(SHAPE_DEFAULT, kind=p["kind"])
    if p["kind"] in ("line", "arrow"):
        shape.update(LINE_DEFAULTS)
    shape.update({k: p[k] for k in SHAPE_FIELDS if k in p})
    props = {"shape": shape, **{k: p[k] for k in ("x", "y") if k in p}}
    return add_clip(ctx, {"type": "shape", "props": props,
                          **{k: p[k] for k in ("start", "duration", "trackId", "id") if k in p}})


# -------------------------------------------------------------------- edit

def _update_patch_schema():
    schema = any_patch_schema()
    schema["properties"] = {**TIMING_FIELDS, **schema["properties"]}
    return schema


@command(
    "update_clip", category="clips",
    summary="Change a clip's fields: position, look, text, shape, audio, timing.",
    description="""
Timing fields are raw (start/duration resize in place; trimStart/speed keep
the duration, within the asset); overlap -> conflict; transitions/fades that
no longer fit are shortened. trim_clip/set_clip_speed have editor semantics.
Setting a keyframed property returns `warnings` (use set_keyframe).""",
    params=obj({
        "clipId": ref(),
        "patch": _update_patch_schema(),
    }, required=["clipId", "patch"]),
    mutates=True,
    activity=lambda p, r: f"Updated {p['clipId']}: {', '.join(p['patch'])}",
)
def update_clip(ctx, p):
    track, clip = find_clip(ctx.project, p["clipId"])
    ensure_unlocked(track)
    patch = dict(p["patch"])
    timing = {k: patch.pop(k) for k in TIMING_FIELDS if k in patch}
    validate_patch(clip, patch)
    if clip["type"] not in SOURCE_TYPES and {"trimStart", "speed"} & set(timing):
        raise _invalid(f"trimStart and speed only apply to video and audio clips; '{clip['id']}' is "
                       f"a {clip['type']} clip.")
    deep_merge(clip, patch)
    if timing:
        clip.update(timing)
        check_free(track, clip["start"], clip["duration"], ignore_id=clip["id"])
        fit_to_duration(clip, keep=patch)
        sort_clips(track)
    validate_clip(ctx.project, clip)
    result = {"clipId": clip["id"]}
    shadowed = [k for k in patch if k in ANIMATABLE and clip.get("keyframes", {}).get(k)]
    if shadowed:
        result["warnings"] = [f"{k} has keyframes, so its base value is ignored; use set_keyframe "
                              f"or clear_keyframes" for k in shadowed]
    return _with_box(ctx, clip, result)


@command(
    "remove_clips", category="clips",
    summary="Delete clips, optionally closing the gaps (ripple).",
    description="""
ripple moves later clips on the same track left. All or nothing.""",
    params=obj({
        "clipIds": array(ref(), "Clips to remove.", min_items=1, max_items=500),
        "ripple": boolean("Close the gaps on each track.", default=False),
    }, required=["clipIds"]),
    mutates=True,
    activity=lambda p, r: f"Removed {len(p['clipIds'])} clip(s)" + (" (ripple)" if p["ripple"] else ""),
)
def remove_clips(ctx, p):
    targets = [find_clip(ctx.project, cid) for cid in dict.fromkeys(p["clipIds"])]
    for track, _ in targets:
        ensure_unlocked(track)
    # Latest first, so each ripple shift only touches clips that are still in place.
    for track, clip in sorted(targets, key=lambda tc: -tc[1]["start"]):
        track["clips"].remove(clip)
        if p["ripple"]:
            end = clip_end(clip)
            for other in track["clips"]:
                if other["start"] >= end - EPS:
                    other["start"] = max(0.0, other["start"] - clip["duration"])
    return {"removed": [c["id"] for _, c in targets]}


# -------------------------------------------------------------------- move

def _move(project, moves):
    """Move clips atomically; overlaps are checked against the final arrangement only."""
    plan, seen = [], set()
    for i, move in enumerate(moves):
        if move["clipId"] in seen:
            raise _invalid(f"moves[{i}]: clip '{move['clipId']}' is listed twice.")
        seen.add(move["clipId"])
        if "start" not in move and "trackId" not in move:
            raise _invalid(f"moves[{i}]: give start and/or trackId for clip '{move['clipId']}'.")
        source, clip = find_clip(project, move["clipId"])
        target = find_track(project, move["trackId"]) if "trackId" in move else source
        ensure_unlocked(source)
        ensure_unlocked(target)
        plan.append((source, target, clip, move.get("start", clip["start"])))
    for source, _, clip, _ in plan:
        source["clips"].remove(clip)
    for _, target, clip, start in plan:
        check_free(target, start, clip["duration"])
        clip["start"] = start
        insert_clip(target, clip)
    return [{"clipId": clip["id"], "trackId": target["id"], "start": clip["start"]}
            for _, target, clip, _ in plan]


@command(
    "move_clip", category="clips",
    summary="Move a clip to another time and/or track.",
    description="""
Give start and/or trackId. Overlap -> conflict (lists free ranges). Several
clips: move_clips.""",
    params=obj({
        "clipId": ref(),
        "start": num("New timeline start, s.", 0, 1_000_000),
        "trackId": ref("Destination track."),
    }, required=["clipId"]),
    mutates=True,
    activity=lambda p, r: f"Moved {p['clipId']} to {r.get('start', 0):g}s on {r.get('trackId')}",
)
def move_clip(ctx, p):
    return _move(ctx.project, [p])[0]


@command(
    "move_clips", category="clips",
    summary="Move several clips at once (drags, swaps), all or nothing.",
    description="""
Overlaps are checked only against the final arrangement, so swaps work.""",
    params=obj({
        "moves": array(obj({"clipId": ref(None), "start": num(None, 0, 1_000_000), "trackId": ref(None)},
                           required=["clipId"]),
                       "Each {clipId, start?, trackId?} as in move_clip.", min_items=1, max_items=500),
    }, required=["moves"]),
    mutates=True,
    activity=lambda p, r: f"Moved {len(p['moves'])} clip(s)",
)
def move_clips(ctx, p):
    return {"moved": _move(ctx.project, p["moves"])}


@command(
    "trim_clip", category="clips",
    summary="Move a clip's start and/or end edge (content stays in place).",
    description="""
New timeline edges; trimStart and keyframes adjust so content stays put.
Video/audio limits come back as details.minStart / details.maxEnd.
Transitions/fades shrink to fit; overlap -> conflict.""",
    params=obj({
        "clipId": ref(),
        "start": num("New start (left edge), s.", 0, 1_000_000),
        "end": num("New end (right edge), s.", 0, 1_000_000),
    }, required=["clipId"]),
    mutates=True,
    activity=lambda p, r: f"Trimmed {p['clipId']} to {r.get('start', 0):g}s +{r.get('duration', 0):g}s",
)
def trim_clip(ctx, p):
    if "start" not in p and "end" not in p:
        raise _invalid("Give the new start and/or end (timeline seconds).")
    project = ctx.project
    track, clip = find_clip(project, p["clipId"])
    ensure_unlocked(track)
    start, end = p.get("start", clip["start"]), p.get("end", clip_end(clip))
    if end - start < MIN_DURATION - EPS:
        raise _invalid(f"start {start:g}s / end {end:g}s leave less than the minimum duration {MIN_DURATION}s.")
    delta = start - clip["start"]
    if clip["type"] in SOURCE_TYPES:
        asset = find_asset(project, clip["assetId"])
        speed = clip["speed"]
        trim = clip["trimStart"] + delta * speed
        if trim < -1e-6:
            min_start = clip["start"] - clip["trimStart"] / speed
            raise _invalid(f"start {start:g}s is before the beginning of the source; the earliest "
                           f"start for clip '{clip['id']}' is {min_start:g}s.", {"minStart": round(min_start, 6)})
        trim = max(trim, 0.0)
        if asset.get("duration") is not None:
            max_end = start + (asset["duration"] - trim) / speed
            if end > max_end + 1e-3:
                raise _invalid(f"end {end:g}s runs past the end of the source; the max end for clip "
                               f"'{clip['id']}' with this start is {max_end:g}s.", {"maxEnd": round(max_end, 6)})
        clip["trimStart"] = trim
    check_free(track, start, end - start, ignore_id=clip["id"])
    clip["start"], clip["duration"] = start, end - start
    if delta and clip["type"] in VISUAL_TYPES:
        shift_keyframes(clip, -delta)
    fit_to_duration(clip)
    sort_clips(track)
    validate_clip(project, clip)
    return {"clipId": clip["id"], "start": clip["start"], "duration": clip["duration"],
            "trimStart": clip.get("trimStart", 0.0)}


@command(
    "split_clip", category="clips",
    summary="Cut a clip in two at a timeline time (razor).",
    description="""
time must be >= 0.01 s inside the clip. Left keeps the id, transitionIn and
audioFadeIn; right keeps transitionOut and audioFadeOut. Animation is
unchanged.""",
    params=obj({
        "clipId": ref(),
        "time": num("Timeline time of the cut, s.", 0, 1_000_000),
        "rightId": string("Optional id for the right part.", pattern=ID_PATTERN),
    }, required=["clipId", "time"]),
    mutates=True,
    activity=lambda p, r: f"Split {p['clipId']} at {p['time']:g}s",
)
def split_clip(ctx, p):
    project = ctx.project
    track, left = find_clip(project, p["clipId"])
    ensure_unlocked(track)
    start, end, time = left["start"], clip_end(left), p["time"]
    if not start + MIN_DURATION - EPS <= time <= end - MIN_DURATION + EPS:
        raise _invalid(f"time {time:g}s is not inside clip '{left['id']}' ({start:g}s-{end:g}s); "
                       f"split between {start + MIN_DURATION:g}s and {end - MIN_DURATION:g}s.")
    offset = time - start
    right = copy.deepcopy(left)
    right.update(id=claim_id(project, p.get("rightId"), "clip"), start=time, duration=end - time)
    left["duration"] = offset
    if left["type"] in SOURCE_TYPES:
        right["trimStart"] += offset * left["speed"]
    if left["type"] in VISUAL_TYPES:
        left["transitionOut"], right["transitionIn"] = None, None
        shift_keyframes(right, -offset)
    if "audioFadeIn" in left:
        left["audioFadeOut"], right["audioFadeIn"] = 0.0, 0.0
    for part in (left, right):
        fit_to_duration(part)
    insert_clip(track, right)
    validate_clip(project, left)
    validate_clip(project, right)
    return {"leftId": left["id"], "rightId": right["id"]}


@command(
    "duplicate_clips", category="clips",
    summary="Copy clips with all their settings to a free place.",
    description="""
Each copy starts at its original's end (or start + offset), on the same track
if free, else another free or new track. Result {clipIds: {original: copy}}.""",
    params=obj({
        "clipIds": array(ref(), "Clips to duplicate.", min_items=1, max_items=500),
        "offset": num("Copy start - original start, s (result must be >= 0).", -1_000_000, 1_000_000),
    }, required=["clipIds"]),
    mutates=True,
    activity=lambda p, r: f"Duplicated {len(p['clipIds'])} clip(s)",
)
def duplicate_clips(ctx, p):
    project = ctx.project
    originals = [find_clip(project, cid) for cid in dict.fromkeys(p["clipIds"])]
    mapping = {}
    for track, clip in sorted(originals, key=lambda tc: tc[1]["start"]):
        start = clip["start"] + p["offset"] if "offset" in p else clip_end(clip)
        if start < -EPS:
            raise _invalid(f"offset {p['offset']:g}s would put the copy of '{clip['id']}' at {start:g}s; "
                           "clips cannot start before 0.")
        dup = copy.deepcopy(clip)
        dup.update(id=claim_id(project, None, "clip"), start=max(start, 0.0))
        dest = _free_track(project, dup["start"], dup["duration"], prefer=[track]) or _new_track(project)
        insert_clip(dest, dup)
        mapping[clip["id"]] = dup["id"]
    return {"clipIds": mapping}


def _stretch(clip, factor):
    """Scale everything clip-relative (keyframes, transitions, fades) with the content."""
    scale_keyframe_times(clip, factor)
    for key in ("transitionIn", "transitionOut"):
        if clip.get(key):
            clip[key]["duration"] = min(clip[key]["duration"] * factor, 60.0)
    for key in ("audioFadeIn", "audioFadeOut"):
        if key in clip:
            clip[key] = min(clip[key] * factor, 3600.0)


@command(
    "set_clip_speed", category="clips",
    summary="Change a video/audio clip's speed (pitch preserved).",
    description="""
Default keeps the source range: duration *= old/new, and keyframes,
transitions and fades stretch with it. keepDuration keeps the length instead
(past the asset end -> error with details.maxSpeed).""",
    params=obj({
        "clipId": ref("Video or audio clip."),
        "speed": TIMING_FIELDS["speed"],
        "keepDuration": boolean("Keep the timeline duration instead of the source range.", default=False),
    }, required=["clipId", "speed"]),
    mutates=True,
    activity=lambda p, r: f"Speed of {p['clipId']} -> {p['speed']:g}x",
)
def set_clip_speed(ctx, p):
    project = ctx.project
    track, clip = find_clip(project, p["clipId"])
    ensure_unlocked(track)
    if clip["type"] not in SOURCE_TYPES:
        raise _invalid(f"Clip '{clip['id']}' is a {clip['type']} clip; only video and audio clips have a speed.")
    new = p["speed"]
    if p["keepDuration"]:
        asset = find_asset(project, clip["assetId"])
        if asset.get("duration") is not None and clip["trimStart"] + clip["duration"] * new > asset["duration"] + 1e-3:
            max_speed = (asset["duration"] - clip["trimStart"]) / clip["duration"]
            raise _invalid(f"At {new:g}x clip '{clip['id']}' would run past the end of its source; with "
                           f"keepDuration the max speed is {max_speed:.3f}x (or trim the clip first).",
                           {"maxSpeed": round(max_speed, 6)})
    else:
        factor = clip["speed"] / new
        duration = clip["duration"] * factor
        check_free(track, clip["start"], duration, ignore_id=clip["id"])
        clip["duration"] = duration
        _stretch(clip, factor)
    clip["speed"] = new
    validate_clip(project, clip)
    return {"clipId": clip["id"], "speed": clip["speed"], "duration": clip["duration"]}


@command(
    "detach_audio", category="clips",
    summary="Split a video clip's sound into its own audio clip; mute the video.",
    description="""
Same timing, volume and fades; on trackId, else the nearest free track
below, else a new bottom track. No audio stream -> invalid_state.""",
    params=obj({
        "clipId": ref("Video clip."),
        "trackId": ref("Track for the audio clip; omitted = automatic."),
        "id": NEW_ID,
    }, required=["clipId"]),
    mutates=True,
    activity=lambda p, r: f"Detached audio of {p['clipId']} -> {r.get('audioClipId')}",
)
def detach_audio(ctx, p):
    project = ctx.project
    track, video = find_clip(project, p["clipId"])
    if video["type"] != "video":
        raise _invalid(f"Clip '{video['id']}' is a {video['type']} clip; detach_audio needs a video clip.")
    asset = find_asset(project, video["assetId"])
    if not asset.get("hasAudio"):
        raise CommandError("invalid_state", f"Asset '{asset['id']}' ({asset['name']}) has no audio stream.")
    ensure_unlocked(track)
    audio = new_clip(project, "audio", asset, claim_id(project, p.get("id"), "clip"))
    for key in ("name", "start", "duration", "trimStart", "speed", "volume", "audioFadeIn", "audioFadeOut"):
        audio[key] = video[key]
    if "trackId" in p:
        dest = find_track(project, p["trackId"])
        ensure_unlocked(dest)
        check_free(dest, audio["start"], audio["duration"])
    else:
        below = reversed(project["tracks"][:project["tracks"].index(track)])   # nearest first
        dest = next((t for t in below if not t["locked"] and is_free(t, audio["start"], audio["duration"])),
                    None) or _new_track(project, index=0)
    insert_clip(dest, audio)
    video["muted"] = True
    return {"clipId": video["id"], "audioClipId": audio["id"], "trackId": dest["id"]}


# -------------------------------------------------------------------- read

@command(
    "get_clip", category="clips",
    summary="Return one clip with all fields, its track and asset.",
    description=("Result {clip, trackId, trackIndex (0 = bottom), end, box (drawn rect, px), "
                 "asset (media clips only)}."),
    params=obj({"clipId": ref()}, required=["clipId"]),
    activity=lambda p, r: f"Read clip {p['clipId']}",
)
def get_clip(ctx, p):
    track, clip = find_clip(ctx.project, p["clipId"])
    result = {"clip": clip, "trackId": track["id"], "trackIndex": ctx.project["tracks"].index(track),
              "end": clip_end(clip)}
    _with_box(ctx, clip, result)
    if "assetId" in clip:
        result["asset"] = find_asset(ctx.project, clip["assetId"])
    return result
