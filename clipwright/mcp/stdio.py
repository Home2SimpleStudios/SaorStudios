"""`clipwright mcp`: a stdio MCP server that forwards everything to the running HTTP endpoint.

For MCP clients that only launch stdio servers (e.g. Claude Desktop). It holds
no state: tools, resources, instructions and results (images included) all
come from `clipwright serve`'s `/mcp` endpoint, so the registry stays the single
source of truth. If that server is not running it is started in the
background (unless --no-autostart), because a stdio client has no other way to
get the editor up.

Only MCP protocol goes to stdout; every message for humans goes to stderr.
"""

import logging
import os
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

import anyio
import httpx
import mcp_types as types
from mcp import Client
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from mcp.shared.exceptions import MCPError
from mcp_types.version import LATEST_MODERN_VERSION

from ..config import LOOPBACK_NAMES

log = logging.getLogger("clipwright.mcp.stdio")
# The wait ends as soon as the server answers (about 4 s on an idle machine); the cap only
# matters on a busy machine, where a cold start (imports, first project load) can take far longer.
STARTUP_TIMEOUT = 60.0


def main(url, autostart=True):
    """Entry point of `clipwright mcp`. Returns the process exit code."""
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING, format="clipwright mcp: %(message)s")
    base = base_url(url)
    status = health(base)
    if status == "foreign":
        log.error("%s answers, but it is not a Clipwright server. Is another program using that port? "
                  "Start Clipwright on another port (clipwright serve --port N) and pass --url.", base)
        return 1
    if status == "down":
        if not autostart:
            log.error("No Clipwright server at %s. Start it first:\n  %s", base, " ".join(serve_command(url)))
            return 1
        if not start_server(url):
            return 1
    try:
        anyio.run(proxy, url, autostart)
    except KeyboardInterrupt:
        pass
    return 0


def base_url(url):
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def health(base):
    """'ok' (Clipwright answers), 'foreign' (something else answers), 'busy' (connected, no answer
    in time) or 'down' (nothing listens).

    Only a failed connection means 'down': a busy server that is slow to answer
    must not be mistaken for a missing one (we would start a second server that
    cannot bind the port).
    """
    try:
        response = httpx.get(base + "/api/health", timeout=httpx.Timeout(15.0, connect=1.0))
    except (httpx.ConnectError, httpx.ConnectTimeout):
        return "down"
    except httpx.HTTPError:
        return "busy"
    try:
        return "ok" if response.status_code == 200 and response.json().get("ok") else "foreign"
    except ValueError:
        return "foreign"


def serve_command(url):
    parts = urlsplit(url)
    return [sys.executable, "-m", "clipwright", "serve", "--no-open",
            "--host", parts.hostname or "127.0.0.1", "--port", str(parts.port or 80)]


def start_server(url):
    """Start `clipwright serve` detached from this process and wait until it is healthy."""
    host = urlsplit(url).hostname or ""
    if host not in LOOPBACK_NAMES:
        log.error("No Clipwright server at %s, and only local servers are started automatically.", base_url(url))
        return False
    command = serve_command(url)
    logfile = os.path.join(tempfile.gettempdir(), f"clipwright-serve-{command[-1]}.log")
    with open(logfile, "ab") as out:      # never inherit our stdout: it carries the MCP protocol
        process = spawn_detached(command, out)
    log.warning("Started Clipwright server (pid %d): %s  (log: %s)", process.pid, " ".join(command), logfile)
    deadline = time.monotonic() + STARTUP_TIMEOUT
    while time.monotonic() < deadline:
        if health(base_url(url)) == "ok":
            return True
        if process.poll() is not None:     # e.g. port taken by a server another proxy started just now
            if health(base_url(url)) == "ok":
                return True
            break
        time.sleep(0.25)
    stop(process)                          # never leave a half-started server behind
    log.error("The Clipwright server did not come up at %s within %ds; see %s",
              base_url(url), STARTUP_TIMEOUT, logfile)
    return False


def stop(process):
    """Kill a server we started, with its children (the venv launcher on Windows has one)."""
    if process.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
    else:
        process.kill()


def spawn_detached(command, out):
    """Start `command` so it outlives this proxy (no console, own process group / session).

    On Windows the MCP client may have put us in a kill-on-close Job Object;
    breaking away keeps the server alive when the client closes the proxy. Jobs
    that forbid breakaway make CreateProcess fail, and then the server simply
    shares our lifetime (the next `clipwright mcp` starts it again).
    """
    common = {"stdin": subprocess.DEVNULL, "stdout": out, "stderr": out, "close_fds": True}
    if sys.platform != "win32":
        return subprocess.Popen(command, start_new_session=True, **common)
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    try:
        return subprocess.Popen(command, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **common)
    except OSError:
        return subprocess.Popen(command, creationflags=flags, **common)


async def proxy(url, autostart):
    """Serve over stdio the tools/resources of the HTTP endpoint at `url`."""
    async with Client(url, cache=None) as upstream:     # once, for the identity and instructions
        info, instructions = upstream.server_info, upstream.instructions
    server = build_proxy(url, autostart, info, instructions)
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


def build_proxy(url, autostart, info, instructions):
    """A low-level Server whose handlers forward each request to the HTTP endpoint unchanged."""

    async def forward(op):
        """Run `op(client)` on a fresh upstream connection.

        A connection per request (one local POST, the endpoint is stateless) is
        what lets the proxy survive the user restarting `clipwright serve`: the
        SDK client tears itself down on any transport error. If the server has
        gone away it is started again (unless --no-autostart) and the request
        retried once.
        """
        for attempt in (1, 2):
            failure = None
            try:
                async with Client(url, cache=None, mode=LATEST_MODERN_VERSION) as upstream:
                    try:
                        return await op(upstream)
                    except MCPError as err:     # a JSON-RPC error from the server: pass it on
                        failure = err
            except Exception as err:            # transport failures arrive as (groups of) httpx2 errors
                if attempt == 1 and autostart and await anyio.to_thread.run_sync(health, base_url(url)) == "down":
                    if await anyio.to_thread.run_sync(start_server, url):
                        continue
                raise MCPError(types.INTERNAL_ERROR, f"The Clipwright server at {url} is not reachable "
                               f"({describe(err)}). Start it with `clipwright serve`, then retry.") from err
            raise failure

    async def list_tools(ctx, params):
        return await forward(lambda c: c.list_tools(cursor=params.cursor))

    async def call_tool(ctx, params):
        try:
            return await forward(lambda c: c.call_tool(params.name, params.arguments))
        except MCPError as err:                 # tool failures belong in the result, where the model sees them
            return types.CallToolResult(content=[types.TextContent(text=err.message)], is_error=True)

    async def list_resources(ctx, params):
        return await forward(lambda c: c.list_resources(cursor=params.cursor))

    async def read_resource(ctx, params):
        return await forward(lambda c: c.read_resource(str(params.uri)))

    return Server(
        info.name if info else "clipwright", version=info.version if info else "",
        title=info.title if info else None, description=info.description if info else None,
        instructions=instructions,
        on_list_tools=list_tools, on_call_tool=call_tool,
        on_list_resources=list_resources, on_read_resource=read_resource,
    )


def describe(err):
    """The first leaf of an exception group, as 'Type: message'."""
    while getattr(err, "exceptions", None):
        err = err.exceptions[0]
    return f"{type(err).__name__}: {err}".rstrip(": ")
