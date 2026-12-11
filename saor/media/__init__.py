"""Media service: probing, thumbnails, filmstrips, waveforms, proxies, uploads.

Plugs into the app through the extension protocol in `saor/app.py`.
Nothing here needs FFmpeg at import or setup time; it is looked up on first use.
"""

import asyncio
import contextlib
import sys


def setup(services):
    """Attach `services.media` and register the media commands."""
    from . import commands  # noqa: F401  (registers import_media, list_assets, rename_asset, remove_asset)
    from .library import MediaLibrary

    services.media = MediaLibrary(services)


def mount(app, services):
    """Add the media routes; the returned context tidies the shared proxies before the server
    takes requests and stops proxy transcodes when it shuts down."""
    from . import routes

    app.include_router(routes.router)
    return _lifespan(services)


@contextlib.asynccontextmanager
async def _lifespan(services):
    try:
        await asyncio.to_thread(services.media.tidy_proxies)
    except Exception as err:   # a cache tidy-up must never stop the server from starting
        print(f"Could not tidy the preview copies: {type(err).__name__}: {err}", file=sys.stderr)
    try:
        yield
    finally:
        await services.media.shutdown()
