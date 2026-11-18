"""Command line: `clipwright serve` and `clipwright mcp`."""

import argparse
import threading
import webbrowser

from .config import DEFAULT_PORT, load_config


def main(argv=None):
    parser = argparse.ArgumentParser(prog="clipwright", description="Browser-based video editor with an MCP server.")
    sub = parser.add_subparsers(dest="command", required=True)

    serve = sub.add_parser("serve", help="Run the editor server (GUI at http://127.0.0.1:%d/)." % DEFAULT_PORT)
    serve.add_argument("--host", default=None, help="Bind address (default 127.0.0.1).")
    serve.add_argument("--port", type=int, default=None, help=f"Port (default {DEFAULT_PORT}).")
    serve.add_argument("--workspace", default=None, help="Workspace folder (default $CLIPWRIGHT_HOME or ~/Clipwright).")
    serve.add_argument("--no-open", action="store_true", help="Do not open a browser tab.")

    mcp = sub.add_parser("mcp", help="Stdio MCP proxy to a running `clipwright serve`.")
    mcp.add_argument("--url", default=f"http://127.0.0.1:{DEFAULT_PORT}/mcp", help="MCP endpoint of the server.")
    mcp.add_argument("--no-autostart", action="store_true",
                     help="Do not start `clipwright serve` in the background when the server is not running.")

    args = parser.parse_args(argv)
    if args.command == "serve":
        return serve_main(args)
    return mcp_main(args)


def serve_main(args):
    import uvicorn

    from .server.app import create_app

    config = load_config(args.host, args.port, args.workspace, open_browser=not args.no_open)
    app = create_app(config)
    print(f"Clipwright: {config.base_url}/  (workspace: {config.workspace})", flush=True)
    if config.open_browser:
        threading.Timer(1.0, webbrowser.open, [config.base_url + "/"]).start()
    uvicorn.run(app, host=config.host, port=config.port, log_level="warning")


def mcp_main(args):
    from .mcp.stdio import main as stdio_main
    return stdio_main(args.url, autostart=not args.no_autostart)
