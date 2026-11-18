"""Media HTTP routes (ARCHITECTURE.md 8.2): upload, the playable file, thumbnails, filmstrips, waveforms.

Only files that belong to an asset of the current project are ever served; the
asset id is looked up in the project, never turned into a path.
"""

import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse
from python_multipart.exceptions import FormParserError
from python_multipart.multipart import MultipartParser, parse_options_header

from ..core.errors import CommandError
from ..core.model import find_asset
from .files import claim_path, media_type

router = APIRouter()
DERIVED_CACHE = "private, max-age=86400"   # thumbnails etc. never change for a given asset id + params
UPLOAD_BATCH = 1 << 20                      # hand the parser ~1 MB at a time to a worker thread


def _error(err):
    return JSONResponse({"ok": False, "error": err.to_dict()}, status_code=err.http_status)


def _param(request, name, default, lo, hi, cast=float):
    raw = request.query_params.get(name)
    try:
        value = default if raw is None else cast(raw)
    except ValueError:
        value = None
    if value is None or not lo <= value <= hi:
        raise CommandError("invalid_params", f"{name}: '{raw}' is not a {cast.__name__} in {lo}..{hi}.")
    return value


# ------------------------------------------------------------------ upload

class _UploadWriter:
    """python-multipart callbacks that write each file part straight into the media folder."""

    def __init__(self, folder):
        self.folder = folder
        self.paths = []
        self.file = None
        self.headers = {}
        self._field = self._value = b""

    def callbacks(self):
        return {"on_part_begin": self.headers.clear, "on_header_field": self.on_header_field,
                "on_header_value": self.on_header_value, "on_header_end": self.on_header_end,
                "on_headers_finished": self.on_headers_finished, "on_part_data": self.on_part_data,
                "on_part_end": self.on_part_end}

    def on_header_field(self, data, start, end):
        self._field += data[start:end]

    def on_header_value(self, data, start, end):
        self._value += data[start:end]

    def on_header_end(self):
        self.headers[self._field.lower()] = self._value
        self._field = self._value = b""

    def on_headers_finished(self):
        _, options = parse_options_header(self.headers.get(b"content-disposition", b""))
        filename = options.get(b"filename")
        if filename:  # plain form fields are ignored
            path = claim_path(self.folder, filename.decode("utf-8", "replace"))
            self.paths.append(path)
            self.file = open(path, "wb")

    def on_part_data(self, data, start, end):
        if self.file:
            self.file.write(data[start:end])

    def on_part_end(self):
        if self.file:
            self.file.close()
            self.file = None

    def discard(self):
        self.on_part_end()
        for path in self.paths:
            path.unlink(missing_ok=True)


async def _receive_files(request, folder):
    """Stream a multipart body to disk without buffering whole files in memory or temp files."""
    _, options = parse_options_header(request.headers.get("content-type", ""))
    if b"boundary" not in options:
        raise CommandError("invalid_params", "Upload must be multipart/form-data with one or more 'files' fields.")
    writer = _UploadWriter(folder)
    parser = MultipartParser(options[b"boundary"], writer.callbacks())
    pending = bytearray()
    try:
        async for chunk in request.stream():
            pending += chunk
            if len(pending) >= UPLOAD_BATCH:
                await asyncio.to_thread(parser.write, bytes(pending))
                pending.clear()
        await asyncio.to_thread(parser.write, bytes(pending))
        parser.finalize()
        writer.on_part_end()
    except BaseException as err:
        await asyncio.to_thread(writer.discard)
        if isinstance(err, FormParserError):
            raise CommandError("invalid_params", f"Malformed multipart upload: {err}") from None
        raise
    return writer.paths


@router.post("/api/upload")
async def upload(request: Request):
    services = request.app.state.services
    paths = []
    try:
        folder = services.workspace.media_dir(services.store.project["id"])
        paths = await _receive_files(request, folder)
        if not paths:
            raise CommandError("invalid_params", "The upload contained no files; send them in the 'files' field.")
        result = await services.store.execute("import_media", {"sources": [p.as_posix() for p in paths]},
                                              source="gui")
    except CommandError as err:
        for path in paths:
            path.unlink(missing_ok=True)
        return _error(err)
    return {"ok": True, "result": result, "revision": services.store.revision}


# ------------------------------------------------------------------ media and derived files

@router.api_route("/media/{asset_id}", methods=["GET", "HEAD"])
async def media(asset_id: str, request: Request):
    services = request.app.state.services
    project = services.store.project
    try:
        asset = find_asset(project, asset_id)
        services.media.ensure_proxy(asset, project["id"])  # also covers projects reopened after a restart
        path = services.media.playable_path(project, asset_id)
        if not path.is_file():
            raise CommandError("not_found", f"The file of asset '{asset_id}' is missing: {path}. "
                                            "Re-import it with import_media.")
    except CommandError as err:
        return _error(err)
    return FileResponse(path, media_type=media_type(path), headers={"Cache-Control": "no-cache"})


@router.get("/media/{asset_id}/thumbnail")
async def thumbnail(asset_id: str, request: Request):
    services = request.app.state.services
    try:
        time = _param(request, "time", 0.0, 0, 1e7)
        height = _param(request, "height", 120, 8, 2160, int)
        path = await services.media.thumbnail(services.store.project, asset_id, time, height)
    except CommandError as err:
        return _error(err)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": DERIVED_CACHE})


@router.get("/media/{asset_id}/filmstrip")
async def filmstrip(asset_id: str, request: Request):
    services = request.app.state.services
    try:
        height = _param(request, "height", 48, 8, 1080, int)
        count = _param(request, "count", 20, 1, 200, int)
        path, tile_width = await services.media.filmstrip(services.store.project, asset_id, height, count)
    except CommandError as err:
        return _error(err)
    return FileResponse(path, media_type="image/jpeg",
                        headers={"Cache-Control": DERIVED_CACHE, "X-Tile-Width": str(tile_width),
                                 "Access-Control-Expose-Headers": "X-Tile-Width"})


@router.get("/media/{asset_id}/waveform")
async def waveform(asset_id: str, request: Request):
    services = request.app.state.services
    try:
        pps = _param(request, "peaksPerSecond", 100, 1, 1000, int)
        data = await services.media.waveform(services.store.project, asset_id, pps)
    except CommandError as err:
        return _error(err)
    return JSONResponse(data, headers={"Cache-Control": DERIVED_CACHE})
