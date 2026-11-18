"""Local-only request hygiene (DNS-rebinding and cross-site protection).

Two rules, applied to HTTP and WebSocket alike (the middleware wraps every
route, /mcp included):
1. Host: the Host header's hostname must be an allowed name (loopback by
   default). A DNS-rebinding page reaches us with Host: evil.example, so it is
   refused. "*" in the allowed list (LAN mode) relaxes ONLY this rule.
2. Origin (always on): if an Origin header is present on a WebSocket handshake
   or a non-GET/HEAD/OPTIONS request, it must be same-origin (its host[:port]
   equals the Host header) or its hostname must be an allowed name. Browsers
   always send Origin there, so another website cannot drive the editor, even
   in LAN mode; CLI/MCP clients send no Origin and pass.
"""

from urllib.parse import urlsplit

from starlette.responses import JSONResponse
from starlette.websockets import WebSocket

SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


def hostname_of_host_header(value):
    if value.startswith("["):                       # [::1]:8760
        return value[1:].split("]", 1)[0]
    return value.rsplit(":", 1)[0] if value.count(":") == 1 else value


class LocalOnlyMiddleware:
    def __init__(self, app, allowed_hosts):
        self.app = app
        self.any_host = "*" in allowed_hosts
        self.allowed = {h.lower() for h in allowed_hosts if h != "*"}

    def problem(self, scope, headers):
        """Why this request is refused, or None."""
        host_header = headers.get("host", "").lower()
        host = hostname_of_host_header(host_header)
        if not self.any_host and host not in self.allowed:
            return f"Host '{host}' is not allowed"
        origin = headers.get("origin")
        if origin and (scope["type"] == "websocket" or scope.get("method") not in SAFE_METHODS):
            parts = urlsplit(origin)
            same_origin = parts.netloc.lower() == host_header
            if not same_origin and (parts.hostname or "").lower() not in self.allowed:
                return f"Origin '{origin}' is not allowed"
        return None

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
        problem = self.problem(scope, headers)
        if problem is None:
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            await WebSocket(scope, receive, send).close(code=1008)
            return
        body = {"ok": False, "error": {"code": "forbidden", "message": problem +
                "; Clipwright only accepts local or same-origin requests (CLIPWRIGHT_ALLOWED_HOSTS extends this)."}}
        await JSONResponse(body, status_code=403)(scope, receive, send)
