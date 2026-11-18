"""Media service: probing, thumbnails, filmstrips, waveforms, proxies, uploads.

Plugs into the app through the extension protocol in `clipwright/app.py`.
Nothing here needs FFmpeg at import or setup time; it is looked up on first use.
"""

import contextlib


def setup(services):
    """Attach `services.media` and register the media commands."""
    from . import commands  # noqa: F401  (registers import_media, list_assets, rename_asset, remove_asset)
    from .library import MediaLibrary

    services.media = MediaLibrary(services)


def mount(app, services):
    """Add the media routes; the returned context stops proxy transcodes when the server shuts down."""
    from . import routes

    app.include_router(routes.router)
    return _stop_on_exit(services)


@contextlib.asynccontextmanager
async def _stop_on_exit(services):
    try:
        yield
    finally:
        await services.media.shutdown()
