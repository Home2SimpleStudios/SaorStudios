"""Media HTTP routes: upload, /media with Range, thumbnail, filmstrip, waveform (ARCHITECTURE.md 8.2)."""

import asyncio
import io
import math
import statistics
from pathlib import Path

import httpx
import pytest
from PIL import Image, ImageStat

from clipwright.app import build_services
from clipwright.config import load_config
from clipwright.media import frames
from clipwright.media.probe import probe
from clipwright.server.app import create_app
from conftest import BASE_URL
from media_fixtures.samples import have_ffmpeg, samples

pytestmark = pytest.mark.skipif(not have_ffmpeg(), reason="ffmpeg/ffprobe not on PATH")


@pytest.fixture(scope="session")
def media(tmp_path_factory):
    return samples(tmp_path_factory.getbasetemp() / "media-samples")


@pytest.fixture
async def http(config, services):
    transport = httpx.ASGITransport(app=create_app(config, services))
    async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
        yield client
    while services.media.proxy_tasks:
        await asyncio.gather(*list(services.media.proxy_tasks))


async def upload(http, *paths):
    files = [("files", (p.name, p.read_bytes(), "application/octet-stream")) for p in paths]
    return await http.post("/api/upload", files=files)


async def imported(services, *paths):
    result = await services.store.execute("import_media", {"sources": [str(p) for p in paths]})
    return result["assets"]


async def test_upload_round_trip(http, services, media):
    response = await upload(http, media["v.mp4"], media["one.png"])
    body = response.json()
    assert response.status_code == 200 and body["ok"] and body["revision"] == 1
    video, image = body["result"]["assets"]
    media_dir = services.workspace.media_dir(services.store.project["id"]).resolve()
    assert Path(video["path"]).parent == media_dir and video["name"] == "v.mp4" and image["kind"] == "image"
    assert Path(video["path"]).read_bytes() == media["v.mp4"].read_bytes()
    assert services.store.activity[-1]["source"] == "gui"

    again = (await upload(http, media["v.mp4"])).json()
    assert Path(again["result"]["assets"][0]["path"]).name == "v-1.mp4"


async def test_upload_errors(http, services, media):
    bad = await upload(http, media["not-media.mp4"])
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_params"
    empty = await http.post("/api/upload", data={"note": "no files"}, files={"other": ("", b"")})
    assert empty.status_code == 422 and "no files" in empty.json()["error"]["message"]
    not_multipart = await http.post("/api/upload", content=b"x")
    assert not_multipart.status_code == 422
    assert list(services.workspace.media_dir(services.store.project["id"]).iterdir()) == []


async def test_uploaded_recording_is_remuxed(http, media):
    body = (await upload(http, media["live.webm"])).json()
    [asset] = body["result"]["assets"]
    assert asset["name"] == "live.webm" and asset["duration"] == pytest.approx(2.0, abs=0.1)
    assert probe(asset["path"])["duration"] and Path(asset["path"]).name == "live.webm"
    assert len(list(Path(asset["path"]).parent.iterdir())) == 1      # replaced in place, no leftovers


async def test_media_range_requests(http, services, media):
    [asset] = await imported(services, media["v.mp4"])
    size = media["v.mp4"].stat().st_size
    full = await http.get(f"/media/{asset['id']}")
    assert full.status_code == 200 and full.headers["content-type"] == "video/mp4"
    assert full.headers["accept-ranges"] == "bytes" and len(full.content) == size
    part = await http.get(f"/media/{asset['id']}", headers={"Range": "bytes=100-199"})
    assert part.status_code == 206 and part.content == media["v.mp4"].read_bytes()[100:200]
    assert part.headers["content-range"] == f"bytes 100-199/{size}"
    tail = await http.get(f"/media/{asset['id']}", headers={"Range": "bytes=-10"})
    assert tail.status_code == 206 and len(tail.content) == 10

    missing = await http.get("/media/asset_nope")
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "not_found"
    sneaky = await http.get("/media/..%2F..%2Fsettings.json")
    assert sneaky.status_code == 404


async def test_media_serves_proxy_when_ready(http, services, media):
    [asset] = await imported(services, media["one.tiff"])
    first = await http.get(f"/media/{asset['id']}")
    assert first.headers["content-type"] == "image/tiff"          # pending: the original
    await asyncio.gather(*list(services.media.proxy_tasks))
    ready = await http.get(f"/media/{asset['id']}")
    assert ready.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(ready.content)).size == (160, 90)


async def test_thumbnail(http, services, media):
    video, image, audio, rotated = await imported(services, media["v.mp4"], media["one.png"], media["a.wav"],
                                                  media["rot.mp4"])
    shot = await http.get(f"/media/{video['id']}/thumbnail", params={"time": 1.0, "height": 60})
    assert shot.status_code == 200 and shot.headers["content-type"] == "image/jpeg"
    assert "max-age" in shot.headers["cache-control"]
    assert Image.open(io.BytesIO(shot.content)).size == (107, 60)
    late = await http.get(f"/media/{video['id']}/thumbnail", params={"time": 999})   # clamped to the end
    assert Image.open(io.BytesIO(late.content)).size == (213, 120)
    still = await http.get(f"/media/{image['id']}/thumbnail", params={"height": 45})
    assert Image.open(io.BytesIO(still.content)).size == (80, 45)
    upright = await http.get(f"/media/{rotated['id']}/thumbnail", params={"height": 160})
    assert Image.open(io.BytesIO(upright.content)).size == (90, 160)
    none = await http.get(f"/media/{audio['id']}/thumbnail")
    assert none.status_code == 404 and none.json()["error"]["code"] == "not_found"
    bad = await http.get(f"/media/{video['id']}/thumbnail", params={"height": "tall"})
    assert bad.status_code == 422


async def test_thumbnail_is_cached_and_deduplicated(http, services, media, monkeypatch):
    [video] = await imported(services, media["v.mp4"])
    calls = []
    real = frames.grab_frame

    def counting(*args):
        calls.append(args)
        return real(*args)

    monkeypatch.setattr(frames, "grab_frame", counting)
    url = f"/media/{video['id']}/thumbnail?time=0.5&height=40"
    responses = await asyncio.gather(*[http.get(url) for _ in range(8)])
    assert {r.status_code for r in responses} == {200} and len(calls) == 1
    assert len({r.content for r in responses}) == 1
    await http.get(url)
    await http.get(url.replace("0.5", "0.51"))      # same frame (25 fps) -> same cache file
    assert len(calls) == 1
    cache = services.workspace.cache_dir(services.store.project["id"])
    assert [p.name for p in cache.iterdir()] == [f"thumb-{video['id']}-h40-f12.jpg"]


async def test_filmstrip(http, services, media):
    video, image = await imported(services, media["v.mp4"], media["one.png"])
    strip = await http.get(f"/media/{video['id']}/filmstrip", params={"height": 36, "count": 7})
    assert strip.status_code == 200 and strip.headers["x-tile-width"] == "64"
    assert Image.open(io.BytesIO(strip.content)).size == (64 * 7, 36)
    default = await http.get(f"/media/{video['id']}/filmstrip")
    assert Image.open(io.BytesIO(default.content)).size == (85 * 20, 48)
    assert (await http.get(f"/media/{image['id']}/filmstrip")).status_code == 404
    assert (await http.get(f"/media/{video['id']}/filmstrip", params={"count": 201})).status_code == 422


async def test_waveform(http, services, media):
    video, wav, silent = await imported(services, media["v.mp4"], media["a.wav"], media["silent.mp4"])
    data = (await http.get(f"/media/{video['id']}/waveform")).json()
    assert data["peaksPerSecond"] == 100 and data["duration"] == video["duration"]
    assert len(data["peaks"]) == math.ceil(video["duration"] * 100)
    assert 0.1 < statistics.median(data["peaks"]) < 0.15            # lavfi sine amplitude is 1/8
    assert all(0 <= p <= 1 and round(p, 3) == p for p in data["peaks"])
    coarse = (await http.get(f"/media/{wav['id']}/waveform", params={"peaksPerSecond": 3})).json()
    assert len(coarse["peaks"]) == 6 and min(coarse["peaks"]) > 0.1
    cache = services.workspace.cache_dir(services.store.project["id"])
    assert (cache / f"waveform-{wav['id']}-p3.json").is_file()
    assert (await http.get(f"/media/{silent['id']}/waveform")).status_code == 404
    assert (await http.get(f"/media/{wav['id']}/waveform", params={"peaksPerSecond": 0})).status_code == 422


def test_filmstrip_strategies_pick_the_same_frames(media):
    asset = {**probe(media["gop.mp4"]), "name": "gop.mp4"}
    assert frames.keyframe_gap(asset) == pytest.approx(10, abs=0.1)
    count = 6                      # 6 tiles x 10 s keyframe gap > 20 s duration -> one decoding pass
    sprite, width = frames.filmstrip(asset, 36, count)
    for i in range(count):
        tile = sprite.crop((i * width, 0, (i + 1) * width, 36))
        seek = frames.grab_frame(asset, (i + 0.5) * asset["duration"] / count, width, 36)
        brightness = [ImageStat.Stat(img.convert("L")).mean[0] for img in (tile, seek)]
        assert abs(brightness[0] - brightness[1]) <= 2.5, (i, brightness)   # within one frame


async def test_upload_with_relative_workspace(tmp_path, monkeypatch, media):
    monkeypatch.chdir(tmp_path)
    config = load_config(workspace="relative-ws", open_browser=False)
    services = build_services(config)
    transport = httpx.ASGITransport(app=create_app(config, services))
    async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
        body = (await upload(client, media["v.mp4"])).json()
    assert body["ok"], body
    assert Path(body["result"]["assets"][0]["path"]).is_absolute()
