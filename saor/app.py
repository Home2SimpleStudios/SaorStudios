"""Composition root: builds every service and wires them together.

The feature packages plug in through a small protocol. Each package in
EXTENSIONS provides, in its `__init__.py`:

    def setup(services) -> None
        Attach its service objects to `services` (e.g. services.media = ...)
        and import its commands module so the commands register.

    def mount(app, services) -> None | async context manager   (optional)
        Add its FastAPI routes / sub-apps. May return an async context manager
        that the server enters on startup and exits on shutdown.

They are imported directly, so a broken install fails loudly at startup.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable

from . import mcp, media, render
from .config import Config
from .core.jobs import Jobs
from .core.registry import REGISTRY, Registry
from .core.store import Store
from .core.workspace import Workspace
from .server.ws import Hub

if TYPE_CHECKING:
    from .media.library import MediaLibrary
    from .render.export import Exporter
    from .render.fonts import FontRegistry

EXTENSIONS = (media, render, mcp)     # setup order


@dataclass
class Services:
    config: Config
    registry: Registry
    workspace: Workspace
    hub: Hub
    jobs: Jobs
    store: Store
    # Set by the extensions' setup() right after construction:
    media: MediaLibrary = None
    exporter: Exporter = None
    fonts: FontRegistry = None
    text_size: Callable = None       # clip["text"] -> natural {width, height}; core uses it for `box`
    extensions: list = field(default_factory=list)


def build_services(config):
    from .core import commands  # noqa: F401  (registers the core commands)

    workspace = Workspace(config.workspace)
    hub = Hub()
    jobs = Jobs(publish=hub.publish)
    store = Store(REGISTRY, workspace, publish=hub.publish)
    services = Services(config=config, registry=REGISTRY, workspace=workspace, hub=hub, jobs=jobs, store=store)
    store.services = services
    store.open_initial()
    services.extensions = list(EXTENSIONS)
    for ext in services.extensions:
        ext.setup(services)
    return services
