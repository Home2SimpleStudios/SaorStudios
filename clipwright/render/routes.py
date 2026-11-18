"""HTTP routes of the render package (ARCHITECTURE 8.3)."""

import asyncio
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from ..core.errors import CommandError
from .fonts import FONT_SUFFIXES
from .frame import render_frame

router = APIRouter()


def _error(err):
    return JSONResponse({"ok": False, "error": err.to_dict()}, status_code=err.http_status)


def _number(request, name, default, lo, hi, cast=float):
    raw = request.query_params.get(name)
    try:
        value = cast(raw) if raw is not None else default
    except ValueError:
        value = None
    if value is None or not lo <= value <= hi:
        raise CommandError("invalid_params", f"Query parameter '{name}' must be a number in {lo}..{hi} (got {raw!r}).")
    return value


@router.get("/api/frame")
async def frame(request: Request):
    """PNG of the current project at ?time=<s>&width=<px> (rev= is ignored; it busts caches)."""
    services = request.app.state.services
    try:
        time = _number(request, "time", 0.0, 0, 1e6)
        width = _number(request, "width", 960, 16, 3840, int)
        png = await asyncio.to_thread(render_frame, services.store.project, time, width, services.fonts)
    except CommandError as err:
        return _error(err)
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/api/exports/{job_id}/download")
def download(job_id: str, request: Request):
    try:
        job = request.app.state.services.exporter.status(job_id)
        if job["status"] != "done":
            raise CommandError("invalid_state", f"Export {job_id} is {job['status']}, not done; "
                                                "poll get_export_status until status is 'done'.")
        path = Path(job["outputPath"])
        if not path.is_file():
            raise CommandError("not_found", f"The exported file {path} no longer exists.")
    except CommandError as err:
        return _error(err)
    return FileResponse(path, filename=path.name)  # Content-Disposition: attachment


@router.get("/api/fonts")
def fonts(request: Request):
    return {"fonts": request.app.state.services.fonts.list()}


@router.get("/fonts/{file_name}")
def font_file(file_name: str, request: Request):
    path = request.app.state.services.fonts.path_of(file_name)
    if path is None:
        return _error(CommandError("not_found", f"No font file '{file_name}'; GET /api/fonts lists them."))
    return FileResponse(path, media_type=FONT_SUFFIXES[path.suffix.lower()],
                        headers={"Cache-Control": "public, max-age=86400"})
