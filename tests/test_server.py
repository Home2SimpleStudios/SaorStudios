import asyncio
import json
import time

import httpx
import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from clipwright.app import build_services
from clipwright.config import load_config
from clipwright.server.app import create_app
from clipwright.server.ws import Hub
from conftest import BASE_URL


@pytest.fixture
def app(config, services):
    return create_app(config, services)


@pytest.fixture
async def http(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
        yield client


async def test_health_state_and_catalogue(http, services):
    health = (await http.get("/api/health")).json()
    assert health["ok"] and health["projectId"] == services.store.project["id"]
    state = (await http.get("/api/state")).json()
    assert set(state) == {"revision", "project", "ui", "canUndo", "canRedo", "jobs", "activity"}
    catalogue = (await http.get("/api/commands")).json()["commands"]
    assert any(c["name"] == "add_clip" and "assetId" in c["params"]["properties"] for c in catalogue)


async def test_command_ok_and_errors(http):
    ok = await http.post("/api/command", json={"name": "add_clip", "params": {"type": "shape"}, "source": "gui"})
    assert ok.status_code == 200 and ok.json()["ok"] and ok.json()["revision"] == 1
    bad = await http.post("/api/command", json={"name": "add_clip", "params": {"type": "blob"}})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_params"
    missing = await http.post("/api/command", json={"name": "update_clip", "params": {"clipId": "x", "patch": {}}})
    assert missing.status_code == 404 and "No clip with id 'x'" in missing.json()["error"]["message"]
    unknown = await http.post("/api/command", json={"name": "explode"})
    assert unknown.status_code == 404 and unknown.json()["error"]["code"] == "unknown_command"
    garbage = await http.post("/api/command", content=b"not json")
    assert garbage.status_code == 422
    empty_undo = await http.post("/api/command", json={"name": "redo"})
    assert empty_undo.status_code == 409


async def test_rebinding_and_cross_origin_requests_are_refused(http):
    assert (await http.get("/api/state", headers={"host": "evil.example"})).status_code == 403
    cross = await http.post("/api/command", json={"name": "undo"}, headers={"origin": "http://evil.example"})
    assert cross.status_code == 403
    same = await http.post("/api/command", json={"name": "get_ui_state"}, headers={"origin": BASE_URL})
    assert same.status_code == 200
    assert (await http.get("/api/state", headers={"origin": "http://evil.example"})).status_code == 200


async def test_index_serves_the_front_end(http):
    response = await http.get("/")
    assert response.status_code == 200 and "<html" in response.text.lower()
    assert response.headers["cache-control"] == "no-cache"


@pytest.fixture
async def lan_http(tmp_path):
    config = load_config(host="0.0.0.0", workspace=tmp_path / "lan", open_browser=False)
    app = create_app(config, build_services(config))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://192.168.1.5:8760") as client:
        yield client


async def test_lan_mode_accepts_any_host_but_still_checks_origin(lan_http):
    assert (await lan_http.get("/api/state")).status_code == 200                       # LAN Host is fine
    cmd = {"name": "get_ui_state"}
    assert (await lan_http.post("/api/command", json=cmd)).status_code == 200            # no Origin (CLI/MCP)
    same = await lan_http.post("/api/command", json=cmd, headers={"origin": "http://192.168.1.5:8760"})
    assert same.status_code == 200                                                      # same-origin browser
    for origin in ("http://evil.example", "http://192.168.1.5:9999", "null"):
        foreign = await lan_http.post("/api/command", json=cmd, headers={"origin": origin})
        assert foreign.status_code == 403 and foreign.json()["error"]["code"] == "forbidden", origin


def test_lan_mode_websocket_origin(tmp_path):
    config = load_config(host="0.0.0.0", workspace=tmp_path / "lan", open_browser=False)
    app = create_app(config, build_services(config))
    with TestClient(app, base_url="http://192.168.1.5:8760") as client:
        with client.websocket_connect("ws://192.168.1.5:8760/ws",
                                      headers={"origin": "http://192.168.1.5:8760"}) as ws:
            assert ws.receive_json()["type"] == "hello"
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("ws://192.168.1.5:8760/ws", headers={"origin": "http://evil.example"}) as ws:
                ws.receive_json()


async def test_websocket_hello_cannot_lose_messages_published_meanwhile(services):
    """A message published while the hello is being sent must still reach that client."""
    hub, sent, done = Hub(), [], asyncio.Event()

    class FakeSocket:
        async def accept(self):
            pass

        async def send_text(self, text):
            if not sent:
                hub.publish({"type": "activity", "entry": {"id": 1}})   # arrives mid-hello
            sent.append(json.loads(text))
            if len(sent) == 2:
                done.set()

        async def receive_json(self):
            await asyncio.Event().wait()

    task = asyncio.create_task(hub.serve(FakeSocket(), services.store))
    await asyncio.wait_for(done.wait(), 2)
    task.cancel()
    assert [m["type"] for m in sent] == ["hello", "activity"]


def test_websocket_round_trip(app, services):
    with TestClient(app, base_url=BASE_URL) as client:
        with client.websocket_connect("ws://127.0.0.1:8760/ws") as ws:
            hello = ws.receive_json()
            assert hello["type"] == "hello" and hello["project"]["id"] == services.store.project["id"]

            response = client.post("/api/command", json={"name": "add_track", "params": {"name": "A"}, "source": "gui"})
            assert response.json()["ok"]
            project_msg = ws.receive_json()
            assert project_msg["type"] == "project" and project_msg["revision"] == 1
            assert project_msg["project"]["tracks"][0]["name"] == "A"
            activity = ws.receive_json()
            assert activity["type"] == "activity" and activity["entry"]["source"] == "gui"

            # The browser's own report is mirrored but not echoed back.
            ws.send_json({"type": "ui_state", "ui": {"playhead": 1.25, "playing": False, "selection": []}})
            for _ in range(200):
                if client.get("/api/state").json()["ui"]["playhead"] == 1.25:
                    break
                time.sleep(0.01)
            assert client.get("/api/state").json()["ui"]["playhead"] == 1.25

            # An agent's UI command is broadcast (after the add_clip's project + activity messages).
            client.post("/api/command", json={"name": "add_clip", "params": {"type": "text"}})
            client.post("/api/command", json={"name": "set_playhead", "params": {"time": 2}, "source": "mcp"})
            kinds = [ws.receive_json() for _ in range(4)]
            assert [m["type"] for m in kinds] == ["project", "activity", "ui", "activity"]
            assert kinds[2]["ui"]["playhead"] == 2 and kinds[2]["source"] == "mcp"


def test_websocket_from_foreign_origin_is_closed(app):
    with TestClient(app, base_url=BASE_URL) as client:
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("ws://127.0.0.1:8760/ws", headers={"origin": "http://evil.example"}) as ws:
                ws.receive_json()
