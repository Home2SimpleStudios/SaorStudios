"""`saor mcp` (stdio proxy) end to end: real processes, the SDK's stdio client."""

import json
import os
import socket
import subprocess
import sys
import time

import httpx
import pytest
from mcp import Client
from mcp.client.stdio import StdioServerParameters, stdio_client

from saor.mcp.stdio import health

STARTUP = 90.0          # generous: a cold `saor serve` start is slow when the machine is busy


def free_port():
    """A port nobody listens on, chosen by the OS.

    Not a fixed port: several test sessions (other agents, CI shards) run at the
    same time, and two sessions sharing a fixed port end up talking to - and
    then killing - each other's server.
    """
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def listening(port):
    """Something accepts connections on the port (same rule as the proxy: slow != down)."""
    return health(f"http://127.0.0.1:{port}") != "down"


def wait_until(predicate, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.2)
    return False


def kill_listeners(port):
    """Kill whatever listens on `port` (with its process tree). Finds detached servers too."""
    if sys.platform != "win32":
        found = subprocess.run(["lsof", "-t", f"-iTCP:{port}", "-sTCP:LISTEN"], capture_output=True, text=True)
        pids = found.stdout.split()
    else:
        found = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True)
        pids = {line.split()[-1] for line in found.stdout.splitlines()
                if "LISTENING" in line and line.split()[1].endswith(f":{port}")}
    for pid in pids:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/F", "/T", "/PID", pid], capture_output=True)
        else:
            os.kill(int(pid), 9)


def stop_server(port):
    kill_listeners(port)
    assert wait_until(lambda: not listening(port), 15), f"a server is still listening on {port}"


@pytest.fixture
def live_server(tmp_path):
    """A real `saor serve` on a free port with a throwaway workspace."""
    port = free_port()
    with open(tmp_path / "serve.log", "w+") as out:
        process = subprocess.Popen([sys.executable, "-m", "saor", "serve", "--no-open", "--port", str(port),
                                    "--workspace", str(tmp_path / "ws")], stdout=out, stderr=out)
        try:
            up = wait_until(lambda: process.poll() is not None or health(f"http://127.0.0.1:{port}") == "ok", STARTUP)
            assert up and process.poll() is None, "server did not start: " + (tmp_path / "serve.log").read_text()
            yield f"http://127.0.0.1:{port}/mcp"
        finally:
            process.kill()
            stop_server(port)


def proxy_params(url, *extra, env=None):
    return StdioServerParameters(command=sys.executable, args=["-m", "saor", "mcp", "--url", url, *extra],
                                 env=env)


async def test_stdio_proxy_lists_and_calls_tools(live_server, tmp_path):
    with open(tmp_path / "stderr.txt", "w+") as errlog:
        transport = stdio_client(proxy_params(live_server, "--no-autostart"), errlog=errlog)
        async with Client(transport, mode="legacy", cache=None) as client:
            assert client.server_info.name == "saor"
            assert "get_timeline" in client.instructions
            names = {t.name for t in (await client.list_tools()).tools}
            assert {"add_track", "batch", "undo"} <= names

            result = await client.call_tool("add_track", {"name": "via stdio", "id": "stdio_track"})
            assert not result.is_error
            assert json.loads(result.content[0].text)["trackId"] == "stdio_track"

            failed = await client.call_tool("remove_clips", {"clipIds": ["nope"]})
            assert failed.is_error and failed.content[0].text.startswith("not_found: ")

            guide = await client.read_resource("saor://guide")
            assert guide.contents[0].text.startswith("# Saor Studios agent guide")
            as_tool = await client.call_tool("get_guide", {})
            assert as_tool.content[0].text == guide.contents[0].text

    state = httpx.get(live_server.replace("/mcp", "/api/state")).json()
    assert [t["name"] for t in state["project"]["tracks"]] == ["via stdio"]
    assert state["activity"][-1]["source"] == "mcp"


def test_no_autostart_explains_and_exits(tmp_path):
    port = free_port()
    done = subprocess.run([sys.executable, "-m", "saor", "mcp", "--no-autostart",
                           "--url", f"http://127.0.0.1:{port}/mcp"],
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)
    assert done.returncode == 1
    assert done.stdout == ""                    # stdout is reserved for the protocol
    assert "saor serve" in done.stderr and str(port) in done.stderr
    assert not listening(port)


async def test_autostart_starts_the_server(tmp_path):
    port = free_port()
    env = {"SAOR_HOME": str(tmp_path / "home")}  # the started server must not touch ~/SaorStudios
    url = f"http://127.0.0.1:{port}/mcp"
    with open(tmp_path / "stderr.txt", "w+") as errlog:
        try:
            transport = stdio_client(proxy_params(url, env=env), errlog=errlog)
            async with Client(transport, mode="legacy", read_timeout_seconds=STARTUP) as client:
                result = await client.call_tool("get_ui_state", {})
                assert not result.is_error, result.content[0].text
                assert health(f"http://127.0.0.1:{port}") == "ok"
        finally:
            errlog.seek(0)
            log = errlog.read()
            print("proxy stderr:", log, sep="\n")  # shown by pytest when the test fails
            # The server may outlive the proxy (it is detached); nothing we started may survive the test.
            stop_server(port)
    assert "Started Saor Studios server" in log
    assert (tmp_path / "home" / "projects").is_dir()
