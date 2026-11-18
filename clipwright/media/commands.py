"""Asset commands: import_media, list_assets, rename_asset, remove_asset (ARCHITECTURE.md 7 "Assets")."""

from ..core.errors import CommandError
from ..core.model import all_ids, ensure_unlocked, find_asset, iter_clips, new_id
from ..core.registry import command
from ..core.schema import array, boolean, ident, obj, string

NAME = string("Display name of the asset.", min_length=1, max_length=200)


async def _stage(services, p):
    """prepare step (outside the store lock): download, copy, probe."""
    names = p.get("names")
    if names is not None and len(names) != len(p["sources"]):
        raise CommandError("invalid_params", f"names has {len(names)} item(s) but sources has "
                                             f"{len(p['sources'])}; give one name per source or omit names.")
    project_id = services.store.project["id"]
    assets = await services.media.stage(p["sources"], p["copy"], project_id)
    for asset, name in zip(assets, names or []):
        asset["name"] = name
    return {"projectId": project_id, "assets": assets}


@command(
    "import_media", category="assets",
    summary="Import video, audio or image files (local paths or http/https URLs) into the project.",
    description="""
`sources` are absolute local file paths (e.g. C:/Users/me/Videos/screen.mp4 or
/home/me/clip.mov) or http(s) URLs. URLs are downloaded into the project's media
folder (max 4 GB each). With copy=true local files are copied there too, so the
project keeps working if the originals move; otherwise the original file is used
in place. Accepted: anything FFmpeg reads (mp4, mov, webm, mkv, avi, mp3, wav,
m4a, flac, png, jpg, gif, webp, tiff...). An animated GIF imports as a video.

Returns {assets: [...]} in source order, each with id, kind (video|audio|image),
duration, width, height, fps, hasAudio... All sources succeed or nothing is
imported. Next: add_clip {assetId} puts an asset on the timeline. Formats the
browser cannot play (e.g. HEVC, ProRes, TIFF) get a background `proxy` job for
the editor preview; agents need not wait for it. Undo removes the assets (files
stay on disk).""",
    params=obj({
        "sources": array(string("Absolute file path or http(s) URL.", min_length=1),
                         "Files or URLs to import, in order.", min_items=1, max_items=50),
        "copy": boolean("Copy local files into the project's media folder instead of using them in place.",
                        default=False),
        "names": array(NAME, "Optional display names, one per source (default: the file name)."),
    }, required=["sources"]),
    mutates=True,
    prepare=_stage,
    activity=lambda p, r: f"Imported {', '.join(a['name'] for a in r['assets'])}"[:120],
)
def import_media(ctx, p):
    staged = ctx.prepared
    if staged["projectId"] != ctx.project["id"]:
        raise CommandError("invalid_state", "The open project changed while the media was being prepared; "
                                            "run import_media again.")
    taken = all_ids(ctx.project)
    assets = []
    for asset in staged["assets"]:
        asset = dict(asset)
        while asset["id"] in taken:
            asset["id"] = new_id("asset")
        taken.add(asset["id"])
        assets.append(asset)
    ctx.project["assets"].extend(assets)
    for asset in assets:
        ctx.services.media.ensure_proxy(asset, ctx.project["id"])
    return {"assets": assets}


def _usage(project, asset_id):
    return [clip["id"] for _, clip in iter_clips(project) if clip.get("assetId") == asset_id]


@command(
    "list_assets", category="assets",
    summary="List the project's imported media with their properties and how many clips use each.",
    description="""
Returns {assets: [...]} in import order. Each asset has id, kind (video|audio|image),
name, path, duration (seconds, null for images), width/height (display size,
null for audio), fps, hasVideo, hasAudio, size (bytes), codecs and usedBy (number
of clips that reference it). Use an id with add_clip, rename_asset or remove_asset.""",
    params=obj({}),
)
def list_assets(ctx, p):
    return {"assets": [{**a, "usedBy": len(_usage(ctx.project, a["id"]))} for a in ctx.project["assets"]]}


@command(
    "rename_asset", category="assets",
    summary="Change an asset's display name (the file on disk is not renamed).",
    description="Clips keep their own names; only the library entry changes. Undoable.",
    params=obj({"assetId": ident("Asset to rename (see list_assets)."), "name": NAME},
               required=["assetId", "name"]),
    mutates=True,
    activity=lambda p, r: f"Renamed {p['assetId']} to {p['name']}",
)
def rename_asset(ctx, p):
    find_asset(ctx.project, p["assetId"])["name"] = p["name"]
    return {"assetId": p["assetId"], "name": p["name"]}


@command(
    "remove_asset", category="assets",
    summary="Remove an asset from the project library (optionally with the clips that use it).",
    description="""
If clips still use the asset the command fails with a `conflict` error listing
their ids; pass removeClips=true to delete those clips too (or remove them first
with remove_clips). The media file on disk is never deleted, so undo restores
everything. Returns {assetId, removedClipIds}.""",
    params=obj({
        "assetId": ident("Asset to remove (see list_assets)."),
        "removeClips": boolean("Also delete every clip that uses this asset.", default=False),
    }, required=["assetId"]),
    mutates=True,
    activity=lambda p, r: f"Removed asset {p['assetId']}" + (f" and {len(r['removedClipIds'])} clip(s)"
                                                           if r.get("removedClipIds") else ""),
)
def remove_asset(ctx, p):
    project = ctx.project
    asset = find_asset(project, p["assetId"])
    users = [(track, clip) for track, clip in iter_clips(project) if clip.get("assetId") == asset["id"]]
    if users and not p["removeClips"]:
        ids = [clip["id"] for _, clip in users]
        raise CommandError("conflict", f"Asset '{asset['id']}' is used by clip(s) {', '.join(ids)}. Pass "
                                       "removeClips=true to delete them too, or remove_clips first.",
                           {"clipIds": ids})
    for track, clip in users:
        ensure_unlocked(track)
    for track, clip in users:
        track["clips"].remove(clip)
    project["assets"].remove(asset)
    return {"assetId": asset["id"], "removedClipIds": [clip["id"] for _, clip in users]}
