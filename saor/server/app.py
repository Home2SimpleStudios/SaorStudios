"""FastAPI app factory.

Route order matters because the static front-end is mounted at "/" last:
core routes -> extension mounts (media, render, mcp) -> /ws -> "/" static.
"""

import asyncio
import contextlib
from pathlib import Path

from fastapi import FastAPI, WebSocket
from fastapi.responses import FileResponse
from starlette.staticfiles import StaticFiles

from .. import __version__
from ..app import build_services
from ..config import load_config
from . import routes_core
from .security import LocalOnlyMiddleware

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


class NoCacheStaticFiles(StaticFiles):
    """No build step means file names never change; make browsers revalidate (ETag) every time."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


def create_app(config=None, services=None):
    config = config or load_config()
    services = services or build_services(config)
    startup_hooks = []

    @contextlib.asynccontextmanager
    async def lifespan(app):
        services.jobs.loop = asyncio.get_running_loop()
        async with contextlib.AsyncExitStack() as stack:
            for hook in startup_hooks:
                await stack.enter_async_context(hook)
            yield

    app = FastAPI(title="Saor Studios", version=__version__, lifespan=lifespan,
                  docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
    app.state.services = services
    app.add_middleware(LocalOnlyMiddleware, allowed_hosts=config.allowed_hosts)
    app.include_router(routes_core.router)

    for ext in services.extensions:
        mount = getattr(ext, "mount", None)
        hook = mount(app, services) if mount else None
        if hook is not None:
            startup_hooks.append(hook)

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket):
        await services.hub.serve(websocket, services.store)

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    app.mount("/", NoCacheStaticFiles(directory=WEB_DIR), name="web")
    return app
