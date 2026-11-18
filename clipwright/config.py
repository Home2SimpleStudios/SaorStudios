"""Runtime configuration (CLI flags > environment > defaults)."""

import os
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8760
LOOPBACK_NAMES = ("127.0.0.1", "localhost", "::1")


@dataclass
class Config:
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    workspace: Path = field(default_factory=lambda: Path.home() / "Clipwright")
    open_browser: bool = True
    # Host-header / Origin names accepted by the server; "*" accepts any Host (LAN mode).
    # The Origin check always applies: same-origin or an allowed name (server/security.py).
    allowed_hosts: list = field(default_factory=lambda: list(LOOPBACK_NAMES))

    @property
    def base_url(self):
        host = "127.0.0.1" if self.host in ("0.0.0.0", "::") else self.host
        return f"http://{host}:{self.port}"


def load_config(host=None, port=None, workspace=None, open_browser=True):
    """Build a Config.

    Workspace: --workspace, else $CLIPWRIGHT_HOME, else ~/Clipwright.
    Allowed hosts: loopback names plus the bind host; $CLIPWRIGHT_ALLOWED_HOSTS
    (comma-separated) adds more, and "*" accepts any Host header. Binding to
    0.0.0.0/:: implies "*" because the user asked for LAN access. Browsers must
    still be same-origin (or an allowed name), so other websites cannot drive it.
    """
    host = host or DEFAULT_HOST
    root = workspace or os.environ.get("CLIPWRIGHT_HOME") or (Path.home() / "Clipwright")
    allowed = list(LOOPBACK_NAMES)
    if host not in allowed:
        allowed.append(host)
    extra = [h.strip() for h in os.environ.get("CLIPWRIGHT_ALLOWED_HOSTS", "").split(",") if h.strip()]
    allowed += extra
    if host in ("0.0.0.0", "::") or "*" in extra:
        allowed = ["*"]
    # Absolute, so asset paths, export paths and FFmpeg arguments never depend on the working directory.
    return Config(host=host, port=int(port or DEFAULT_PORT), workspace=Path(root).expanduser().resolve(),
                  open_browser=open_browser, allowed_hosts=allowed)
