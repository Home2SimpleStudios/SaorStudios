"""MCP over streamable HTTP, driven by the SDK's own client against the in-process app."""

import base64
import contextlib
import json
import re
from pathlib import Path

import httpx2
import mcp_types as types
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.server.transport_security import TransportSecurityMiddleware
from mcp.shared.exceptions import MCPError
from starlette.requests import Request

from saor.app import build_services
from saor.config import load_config
from saor.core.registry import REGISTRY, image_result
from saor.core.schema import num, obj, validate
from saor.mcp import transport_security
from saor.mcp.server import GUIDE_PATH, INSTRUCTIONS
from saor.server.app import create_app

BASE_URL = "http://127.0.0.1:8760"
INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-11-25", "capabilities": {},
                   "clientInfo": {"name": "test", "version": "0"}}}
HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


@contextlib.asynccontextmanager
async def running(app, base_url=BASE_URL):
    """Run the app's lifespan (starts the MCP session manager) and yield an in-process HTTP client."""
    async with app.router.lifespan_context(app):
        async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url=base_url) as http:
            yield http


@contextlib.asynccontextmanager
async def mcp_client(http, path="/mcp", mode="auto"):
    url = str(http.base_url).rstrip("/") + path
    async with Client(streamable_http_client(url, http_client=http), mode=mode, cache=None) as client:
        yield client


@pytest.fixture
def app(services):
    return create_app(services.config, services)


@contextlib.asynccontextmanager
async def connected(app, mode="auto"):
    """App lifespan + SDK client. (A context manager, not an async fixture: anyio task groups
    must be entered and exited in the same task.)"""
    async with running(app) as http, mcp_client(http, mode=mode) as client:
        yield client


# ------------------------------------------------------------------ tools


async def test_tool_list_matches_registry_catalogue(app, services):
    async with connected(app) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
        catalogue = services.registry.catalogue()
        assert set(tools) == {c["name"] for c in catalogue}
        for spec in catalogue:
            tool = tools[spec["name"]]
            assert tool.input_schema == spec["params"]
            assert tool.title == spec["summary"]
            assert tool.description.startswith(spec["summary"])
            if spec["description"]:
                assert tool.description == spec["summary"] + "\n\n" + spec["description"]
            assert tool.annotations.read_only_hint is spec["readOnly"]
            assert tool.annotations.destructive_hint is spec["destructive"]
            assert tool.annotations.idempotent_hint is False
            assert tool.annotations.open_world_hint is False


async def test_instructions_and_identity(app):
    async with connected(app) as client:
        assert client.instructions == INSTRUCTIONS
        assert client.server_info.name == "saor"


@pytest.mark.parametrize("mode", ["legacy", "auto"])
async def test_mutating_tool_changes_project_and_logs_mcp_activity(app, store, mode):
    revision = store.revision
    async with connected(app, mode=mode) as client:
        result = await client.call_tool("add_track", {"name": "From MCP", "id": "agent_track"})
    assert not result.is_error
    assert json.loads(result.content[0].text) == {"trackId": "agent_track", "index": 0}
    assert result.structured_content == {"trackId": "agent_track", "index": 0}
    assert [t["name"] for t in store.project["tracks"]] == ["From MCP"]
    assert store.revision == revision + 1
    entry = store.activity[-1]
    assert (entry["name"], entry["source"], entry["ok"]) == ("add_track", "mcp", True)
    assert any(m["type"] == "project" for m in store.published)


async def test_batch_with_caller_chosen_ids(app, store):
    async with connected(app) as client:
        result = await client.call_tool("batch", {"commands": [
            {"name": "add_track", "params": {"id": "t1"}},
            {"name": "add_clip", "params": {"type": "text", "trackId": "t1", "id": "c1", "start": 0}},
        ]})
        assert not result.is_error, result.content[0].text
        assert store.project["tracks"][0]["clips"][0]["id"] == "c1"


async def test_invalid_params_is_an_error_result(app, store):
    async with connected(app) as client:
        result = await client.call_tool("add_track", {"index": "top"})
        assert result.is_error
        text = result.content[0].text
        assert text.startswith("invalid_params: add_track:")
        assert "index" in text
        assert result.structured_content["error"]["code"] == "invalid_params"
        assert store.activity[-1]["ok"] is False and store.activity[-1]["source"] == "mcp"


async def test_unknown_id_is_not_found_error(app):
    async with connected(app) as client:
        result = await client.call_tool("remove_clips", {"clipIds": ["clip_nope"]})
        assert result.is_error
        assert result.content[0].text.startswith("not_found: ")
        assert "clip_nope" in result.content[0].text


async def test_unknown_tool_suggests_close_match(app):
    async with connected(app) as client:
        result = await client.call_tool("add_trak", {})
        assert result.is_error
        assert result.content[0].text.startswith("unknown_command: ")
        assert "add_track" in result.content[0].text


async def test_error_details_are_included(app):
    async with connected(app) as client:
        await client.call_tool("add_track", {"id": "t1"})
        await client.call_tool("add_clip", {"type": "text", "trackId": "t1", "start": 0, "duration": 5})
        result = await client.call_tool("add_clip", {"type": "text", "trackId": "t1", "start": 2, "duration": 1})
        assert result.is_error
        assert result.content[0].text.startswith("conflict: ")
        assert "\nDetails: {" in result.content[0].text


@pytest.fixture
def image_command():
    """A throwaway command returning an image_result, so the mapping is tested without FFmpeg."""
    name = "test_mcp_image"

    @REGISTRY.command(name, category="render", summary="Test image.",
                      params=obj({"time": num("Time.", 0)}, required=["time"]))
    def handler(ctx, p):
        return image_result(b"\x89PNG fake bytes", time=p["time"], width=2, height=2)

    yield name
    REGISTRY.commands.pop(name, None)


async def test_image_result_becomes_image_content(image_command, app):
    async with connected(app) as client:
        result = await client.call_tool(image_command, {"time": 1.5})
    assert not result.is_error
    text, image = result.content
    assert isinstance(text, types.TextContent) and isinstance(image, types.ImageContent)
    assert json.loads(text.text) == {"time": 1.5, "width": 2, "height": 2}
    assert result.structured_content == {"time": 1.5, "width": 2, "height": 2}
    assert image.mime_type == "image/png"
    assert base64.b64decode(image.data) == b"\x89PNG fake bytes"


async def test_get_guide_is_the_guide_as_written(app, store):
    """Many clients give the model tools but not resources, so the guide is a tool too:
    one text block holding the Markdown itself (not JSON), and no structured content."""
    async with connected(app) as client:
        result = await client.call_tool("get_guide", {})
        resource = (await client.read_resource("saor://guide")).contents[0].text
    assert not result.is_error
    [block] = result.content
    assert isinstance(block, types.TextContent)
    assert block.text == resource and block.text.startswith("# Saor Studios agent guide")
    assert result.structured_content is None
    assert "`get_guide`" in INSTRUCTIONS
    assert (store.activity[-1]["name"], store.activity[-1]["summary"]) == ("get_guide", "Read the agent guide")


def test_guide_examples_match_the_command_schemas(services):
    """Agents copy the guide's JSON calls, so each must name a real command with valid params.
    Top-level calls are {"name", "arguments"}; calls inside batch are {"name", "params"}."""
    guide, decoder, calls = GUIDE_PATH.read_text(encoding="utf-8"), json.JSONDecoder(), []
    for block in re.findall(r"```json\n(.*?)```", guide, re.S):
        i = 0
        while block[i:].strip():                  # a block may hold several calls, one after another
            value, i = decoder.raw_decode(block, len(block) - len(block[i:].lstrip()))
            if "arguments" in value:              # skip example results such as {"placements": ...}
                calls.append((value["name"], value["arguments"]))
                calls += [(c["name"], c["params"]) for c in value["arguments"].get("commands", [])]
    assert len(calls) > 20
    for name, params in calls:
        spec = REGISTRY.get(name)
        assert spec, f"guide calls unknown command {name}"
        assert validate(spec["params"], params) == [], (name, params)
        if "props" in params:
            assert validate(REGISTRY.get("update_clip")["params"]["properties"]["patch"], params["props"]) == []


async def test_get_guide_over_the_command_api(store):
    assert await store.execute("get_guide") == {"markdown": GUIDE_PATH.read_text(encoding="utf-8")}
    spec = REGISTRY.get("get_guide")
    assert spec["readOnly"] and not spec["mutates"] and spec["category"] == "help"


# ------------------------------------------------------------------ resources


async def test_resources(app, store):
    async with connected(app) as client:
        listed = {r.uri: r for r in (await client.list_resources()).resources}
        assert set(listed) == {"saor://project", "saor://timeline", "saor://guide"}

        project = json.loads((await client.read_resource("saor://project")).contents[0].text)
        assert project["project"]["id"] == store.project["id"]
        assert project["revision"] == store.revision

        guide = (await client.read_resource("saor://guide")).contents[0]
        assert guide.mime_type == "text/markdown"
        assert guide.text.startswith("# Saor Studios agent guide")


async def test_timeline_resource(app, store):
    async with connected(app) as client:
        timeline = json.loads((await client.read_resource("saor://timeline")).contents[0].text)
    assert timeline["project"]["id"] == store.project["id"]
    assert "tracks" in timeline


def test_example_configs_are_valid_json():
    examples = sorted((Path(__file__).parent.parent / "examples" / "mcp").glob("*.json"))
    assert examples
    for path in examples:
        config = json.loads(path.read_text(encoding="utf-8"))
        assert "saor" in config["mcpServers"], path.name


async def test_unknown_resource_is_protocol_error(app):
    async with connected(app) as client:
        with pytest.raises(MCPError) as info:
            await client.read_resource("saor://nope")
        assert "saor://guide" in info.value.message


# ------------------------------------------------------------------ transport


@pytest.mark.parametrize("path", ["/mcp", "/mcp/"])
async def test_both_paths_answer_without_redirect(app, path):
    async with running(app) as http:
        response = await http.post(path, json=INIT, headers=HEADERS)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/json")
        assert response.json()["result"]["serverInfo"]["name"] == "saor"
        async with mcp_client(http, path=path) as client:
            assert (await client.call_tool("get_ui_state", {})).is_error is False


async def test_foreign_host_is_refused(app):
    async with running(app) as http:
        response = await http.post("/mcp", json=INIT, headers={**HEADERS, "Host": "evil.example"})
        assert response.status_code == 403
        response = await http.post("/mcp", json=INIT, headers={**HEADERS, "Origin": "http://evil.example"})
        assert response.status_code == 403


async def test_extra_allowed_host_passes_both_checks(monkeypatch, tmp_path):
    """SAOR_ALLOWED_HOSTS must reach the SDK's DNS-rebinding check too, on any port."""
    monkeypatch.setenv("SAOR_ALLOWED_HOSTS", "studio.local")
    config = load_config(workspace=tmp_path / "ws", port=8774, open_browser=False)
    app = create_app(config, build_services(config))
    async with running(app, base_url="http://studio.local:9999") as http, mcp_client(http) as client:
        assert not (await client.call_tool("get_ui_state", {})).is_error


def _sdk_check(settings, host, origin=None):
    headers = [(b"host", host.encode()), (b"content-type", b"application/json")]
    if origin:
        headers.append((b"origin", origin.encode()))
    request = Request({"type": "http", "method": "POST", "headers": headers})
    return TransportSecurityMiddleware(settings).validate_request(request, is_post=True)


@pytest.mark.parametrize("host, origin, ok", [
    ("127.0.0.1:8774", None, True),
    ("localhost:1234", "http://localhost:1234", True),
    ("[::1]:8760", "http://[::1]:8760", True),
    ("localhost", None, True),
    ("evil.example:8760", None, False),
    ("127.0.0.1:8760", "http://evil.example", False),
])
async def test_sdk_rebinding_settings_follow_allowed_hosts(host, origin, ok):
    settings = transport_security(["127.0.0.1", "localhost", "::1"])
    assert settings.enable_dns_rebinding_protection
    assert (await _sdk_check(settings, host, origin) is None) is ok


def test_wildcard_disables_sdk_rebinding_check():
    assert transport_security(["*"]).enable_dns_rebinding_protection is False


async def test_get_is_405_not_an_idle_stream(app):
    async with running(app) as http:
        response = await http.get("/mcp", headers={"Accept": "text/event-stream"})
        assert response.status_code == 405
        assert response.headers["allow"] == "POST"


async def test_lan_mode_accepts_any_host_but_not_foreign_origins(monkeypatch, tmp_path):
    monkeypatch.setenv("SAOR_ALLOWED_HOSTS", "*")
    config = load_config(workspace=tmp_path / "ws", open_browser=False)
    app = create_app(config, build_services(config))
    async with running(app, base_url="http://192.168.1.20:8760") as http:
        assert (await http.post("/mcp", json=INIT, headers=HEADERS)).status_code == 200
        same_origin = {**HEADERS, "Origin": "http://192.168.1.20:8760"}
        assert (await http.post("/mcp", json=INIT, headers=same_origin)).status_code == 200
        foreign = {**HEADERS, "Origin": "http://evil.example"}
        assert (await http.post("/mcp", json=INIT, headers=foreign)).status_code == 403
