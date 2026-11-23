"""MCP server: exposes every registered command as an MCP tool at /mcp.

Plugs into the app through the extension protocol in `saor/app.py`.

Transport choices (see docs/MCP.md):
- Stateless streamable HTTP: all state lives in the Store, not in MCP sessions,
  so a client keeps working across server restarts (no stale session ids) and
  the stdio proxy needs no session bookkeeping.
- JSON responses (no SSE): every call is one POST -> one JSON response. The
  server never pushes anything, so GET (the optional server->client SSE
  stream) answers 405, which the spec allows and clients expect.
"""

from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from .server import build_server


def setup(services):
    """Register get_guide. Nothing to attach; the MCP server is built in `mount`."""
    from . import commands  # noqa: F401  (registers get_guide)


def mount(app, services):
    """Serve MCP at /mcp and /mcp/ (no redirect) and return the session manager's lifespan."""
    manager = StreamableHTTPSessionManager(
        app=build_server(services), stateless=True, json_response=True,
        security_settings=transport_security(services.config.allowed_hosts),
    )
    endpoint = PostOnly(manager)
    # Plain routes rather than Mount("/mcp"): a Mount answers POST /mcp with a
    # 307 to /mcp/, and many MCP clients do not follow redirects on POST.
    app.router.routes.append(Route("/mcp", endpoint=endpoint, name="mcp"))
    app.router.routes.append(Route("/mcp/", endpoint=endpoint, name="mcp_slash"))
    return manager.run()


class PostOnly:
    """ASGI endpoint: POST/DELETE go to the SDK; GET gets 405 (a stateless GET stream would idle forever)."""

    def __init__(self, manager):
        self.manager = manager

    async def __call__(self, scope, receive, send):
        if scope["method"] == "GET":
            response = PlainTextResponse("Saor Studios' MCP endpoint takes POST only.", 405, headers={"Allow": "POST"})
            return await response(scope, receive, send)
        await self.manager.handle_request(scope, receive, send)


def transport_security(allowed_hosts):
    """The SDK's DNS-rebinding check, accepting the same names as LocalOnlyMiddleware on any port.

    LAN mode ("*"): any Host is fine, but an Origin must still be same-origin
    with the Host or an allowed name. The SDK only matches fixed lists, so it
    cannot express "same-origin"; its check is turned off and the app's
    LocalOnlyMiddleware, which wraps /mcp like every other route, enforces it.
    """
    if "*" in allowed_hosts:
        return TransportSecuritySettings(enable_dns_rebinding_protection=False)
    hosts, origins = [], []
    for name in allowed_hosts:
        host = f"[{name}]" if ":" in name else name     # IPv6 literals are bracketed in Host/Origin
        hosts += [host, host + ":*"]
        origins += [f"{scheme}://{host}{port}" for scheme in ("http", "https") for port in ("", ":*")]
    return TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=hosts,
                                     allowed_origins=origins)
