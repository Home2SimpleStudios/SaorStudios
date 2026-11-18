"""Track commands. Tracks are layers: index 0 is the bottom, the last one is drawn on top."""

from ..errors import CommandError
from ..model import claim_id, ensure_unlocked, find_track, new_track
from ..registry import command
from ..schema import ID_PATTERN, boolean, integer, obj, ref, string


@command(
    "add_track", category="tracks",
    summary="Add an empty track (default: on top).",
    description="Index 0 = bottom layer; the last track is drawn on top. Any clip type fits any track.",
    params=obj({
        "name": string("Default 'Track N'.", max_length=200),
        "index": integer("Stack position, 0 = bottom; default top.", minimum=0),
        "id": string("Optional id for the new track (for batch).", pattern=ID_PATTERN),
    }),
    mutates=True,
    activity=lambda p, r: f"Added track {r.get('trackId')}",
)
def add_track(ctx, p):
    tracks = ctx.project["tracks"]
    index = p.get("index", len(tracks))
    if not 0 <= index <= len(tracks):
        raise CommandError("invalid_params", f"index {index} is out of range 0..{len(tracks)}")
    track = new_track(p.get("name") or f"Track {len(tracks) + 1}", claim_id(ctx.project, p.get("id"), "track"))
    tracks.insert(index, track)
    return {"trackId": track["id"], "index": index}


@command(
    "update_track", category="tracks",
    summary="Rename a track or set muted / hidden / locked.",
    description="""
hidden: visual clips not drawn; muted: silent; locked: commands changing its
clips fail with `locked` (agents too). Works on locked tracks, so it is how to
unlock one.""",
    params=obj({
        "trackId": ref(),
        "patch": obj({
            "name": string(None, min_length=1, max_length=200),
            "muted": boolean(None), "hidden": boolean(None), "locked": boolean(None),
        }, description="Fields to change (at least one)."),
    }, required=["trackId", "patch"]),
    mutates=True,
    activity=lambda p, r: f"Track {p['trackId']}: " + ", ".join(f"{k}={v}" for k, v in p["patch"].items()),
)
def update_track(ctx, p):
    track = find_track(ctx.project, p["trackId"])
    if not p["patch"]:
        raise CommandError("invalid_params", "patch is empty; give name, muted, hidden and/or locked.")
    track.update(p["patch"])
    return {"trackId": track["id"]}


@command(
    "move_track", category="tracks",
    summary="Move a track up or down the layer stack.",
    description="index 0 = bottom, len-1 = top; others keep their order. Allowed on locked tracks.",
    params=obj({
        "trackId": ref(),
        "index": integer("New stack position.", minimum=0),
    }, required=["trackId", "index"]),
    mutates=True,
    activity=lambda p, r: f"Moved track {p['trackId']} to index {p['index']}",
)
def move_track(ctx, p):
    tracks = ctx.project["tracks"]
    track = find_track(ctx.project, p["trackId"])
    if p["index"] > len(tracks) - 1:
        raise CommandError("invalid_params", f"index {p['index']} is out of range 0..{len(tracks) - 1}")
    tracks.remove(track)
    tracks.insert(p["index"], track)
    return {"trackId": track["id"], "index": p["index"]}


@command(
    "remove_track", category="tracks",
    summary="Delete a track (removeClips=true also deletes its clips).",
    description="A track with clips needs removeClips=true, else conflict listing them. Locked -> locked.",
    params=obj({
        "trackId": ref(),
        "removeClips": boolean("Also delete its clips.", default=False),
    }, required=["trackId"]),
    mutates=True,
    activity=lambda p, r: f"Removed track {p['trackId']}"
                          + (f" and {len(r.get('removedClipIds', []))} clip(s)" if r.get("removedClipIds") else ""),
)
def remove_track(ctx, p):
    track = find_track(ctx.project, p["trackId"])
    ensure_unlocked(track)
    clip_ids = [c["id"] for c in track["clips"]]
    if clip_ids and not p["removeClips"]:
        raise CommandError("conflict", f"Track '{track['id']}' still has {len(clip_ids)} clip(s): "
                                       f"{', '.join(clip_ids[:20])}. Pass removeClips=true to delete them too, "
                                       "or move them to another track first.", {"clipIds": clip_ids})
    ctx.project["tracks"].remove(track)
    return {"trackId": track["id"], "removedClipIds": clip_ids}
