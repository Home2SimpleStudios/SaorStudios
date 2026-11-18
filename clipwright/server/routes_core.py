"""Core HTTP routes: health, state, command catalogue and command execution."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from .. import __version__
from ..core.errors import CommandError

router = APIRouter()
SOURCES = ("gui", "mcp", "api")


def services_of(request):
    return request.app.state.services


@router.get("/api/health")
def health(request: Request):
    store = services_of(request).store
    return {"ok": True, "version": __version__, "projectId": store.project["id"], "revision": store.revision}


@router.get("/api/state")
def state(request: Request):
    return services_of(request).store.state()


@router.get("/api/commands")
def commands(request: Request):
    return {"commands": services_of(request).registry.catalogue()}


@router.post("/api/command")
async def run_command(request: Request):
    store = services_of(request).store
    try:
        body = await request.json()
    except ValueError:
        body = None
    try:
        if not isinstance(body, dict) or not isinstance(body.get("name"), str):
            raise CommandError("invalid_params", 'Body must be JSON: {"name": str, "params": {...}, '
                                                 '"coalesce"?: str, "source"?: "gui"|"api"|"mcp"}')
        source = body.get("source", "api")
        if source not in SOURCES:
            raise CommandError("invalid_params", f"source must be one of {', '.join(SOURCES)}")
        coalesce = body.get("coalesce")
        if coalesce is not None and not isinstance(coalesce, str):
            raise CommandError("invalid_params", "coalesce must be a string")
        result = await store.execute(body["name"], body.get("params") or {}, source=source, coalesce=coalesce)
    except CommandError as err:
        return JSONResponse({"ok": False, "error": err.to_dict()}, status_code=err.http_status)
    return {"ok": True, "result": result, "revision": store.revision}
