"""Render service: frame rendering, export jobs and fonts (FFmpeg + Pillow).

Plugs into the app through the extension protocol in `saor/app.py`.
Nothing here needs FFmpeg until a frame or an export is actually rendered.
"""

import contextlib


def setup(services):
    """Attach `services.fonts`, `services.exporter` and `services.text_size`; register the render commands."""
    from . import commands  # noqa: F401  (registers the commands on first import)
    from .export import Exporter
    from .fonts import FontRegistry
    from .text import layout

    services.fonts = FontRegistry()
    services.exporter = Exporter(services)

    def text_size(text):
        lay = layout(text, services.fonts)
        return {"width": lay["width"], "height": lay["height"]}

    services.text_size = text_size


def mount(app, services):
    """GET /api/frame, /api/exports/{jobId}/download, /api/fonts and /fonts/<file>.

    The returned context cancels running exports (killing FFmpeg, deleting partial files)
    when the server shuts down.
    """
    from .routes import router

    app.include_router(router)
    return _stop_on_exit(services)


@contextlib.asynccontextmanager
async def _stop_on_exit(services):
    try:
        yield
    finally:
        await services.exporter.shutdown()
