"""import_media / list_assets / rename_asset / remove_asset, URL downloads, recording repair, proxy jobs."""

import asyncio
import copy
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

import saor.media
from saor import ffmpeg
from saor.core.errors import CommandError
from saor.media import files, transcode
from saor.media.probe import probe
from media_fixtures.samples import have_ffmpeg, samples

pytestmark = pytest.mark.skipif(not have_ffmpeg(), reason="ffmpeg/ffprobe not on PATH")


@pytest.fixture(scope="session")
def media(tmp_path_factory):
    return samples(tmp_path_factory.getbasetemp() / "media-samples")


async def drain(services):
    """Wait for background proxy jobs so no ffmpeg outlives the test's event loop."""
    while services.media.proxy_tasks:
        await asyncio.gather(*list(services.media.proxy_tasks))


async def import_(store, *paths, **params):
    result = await store.execute("import_media", {"sources": [str(p) for p in paths], **params})
    return result["assets"]


async def test_import_by_path(store, media):
    [asset] = await import_(store, media["v.mp4"])
    assert asset["id"].startswith("asset_") and asset["name"] == "v.mp4" and asset["kind"] == "video"
    assert asset["path"] == media["v.mp4"].resolve().as_posix()      # used in place
    assert asset["createdAt"].endswith("Z")
    assert store.project["assets"] == [asset] and store.revision == 1
    assert store.services.jobs.list(kind="proxy") == []               # h264/aac mp4 needs no proxy


async def test_import_copy_and_names(store, services, media):
    assets = await import_(store, media["v.mp4"], media["a.wav"], copy=True, names=["Screen", "Voice"])
    media_dir = services.workspace.media_dir(store.project["id"])
    assert [a["name"] for a in assets] == ["Screen", "Voice"]
    assert [Path(a["path"]).parent for a in assets] == [media_dir.resolve()] * 2
    again = await import_(store, media["v.mp4"], copy=True)
    assert Path(again[0]["path"]).name == "v-1.mp4"                   # never overwrites
    with pytest.raises(CommandError) as err:
        await import_(store, media["v.mp4"], names=["a", "b"])
    assert err.value.code == "invalid_params" and "one name per source" in err.value.message


async def test_import_errors_leave_nothing_behind(store, services, media, tmp_path):
    media_dir = services.workspace.media_dir(store.project["id"])
    for sources, needle in [([str(tmp_path / "missing.mp4")], "File not found"),
                            (["relative/clip.mp4"], "not an absolute path"),
                            ([str(media["not-media.mp4"])], "not readable media"),
                            ([str(media["v.mp4"]), str(media["not-media.mp4"])], "not-media.mp4")]:
        with pytest.raises(CommandError) as err:
            await store.execute("import_media", {"sources": sources, "copy": True})
        assert err.value.code == "invalid_params" and needle in err.value.message
    assert store.project["assets"] == [] and store.revision == 0
    assert not media_dir.exists() or list(media_dir.iterdir()) == []  # the partial copy was removed


async def test_import_url(store, services, media, monkeypatch):
    body = media["v.mp4"].read_bytes()

    def handler(request):
        if request.url.path == "/missing.mp4":
            return httpx.Response(404)
        return httpx.Response(200, content=body, headers={"content-type": "video/mp4",
                                                         "content-disposition": 'attachment; filename="demo.mp4"'})

    services.media.http_transport = httpx.MockTransport(handler)
    [asset] = await import_(store, "https://example.test/download?id=7")
    assert asset["name"] == "demo.mp4" and asset["kind"] == "video"
    assert Path(asset["path"]).parent == services.workspace.media_dir(store.project["id"]).resolve()
    assert Path(asset["path"]).read_bytes() == body

    with pytest.raises(CommandError) as err:
        await import_(store, "https://example.test/missing.mp4")
    assert err.value.code == "invalid_params" and "HTTP 404" in err.value.message

    monkeypatch.setattr(files, "MAX_DOWNLOAD_BYTES", 1000)
    with pytest.raises(CommandError) as err:
        await import_(store, "https://example.test/big.mp4")
    assert "limit" in err.value.message
    assert len(list(services.workspace.media_dir(store.project["id"]).iterdir())) == 1  # failed ones removed


async def test_live_webm_is_repaired_without_touching_the_original(store, services, media):
    original = media["live.webm"].read_bytes()
    [asset] = await import_(store, media["live.webm"])
    assert asset["duration"] == pytest.approx(2.0, abs=0.1)
    assert Path(asset["path"]).parent == services.workspace.media_dir(store.project["id"]).resolve()
    assert media["live.webm"].read_bytes() == original


async def test_list_rename_remove_and_undo(store, media):
    [asset] = await import_(store, media["v.mp4"])
    clip = await store.execute("add_clip", {"assetId": asset["id"]})
    listed = (await store.execute("list_assets"))["assets"]
    assert listed[0]["usedBy"] == 1 and listed[0]["id"] == asset["id"]

    assert await store.execute("rename_asset", {"assetId": asset["id"], "name": "Intro"}) == \
        {"assetId": asset["id"], "name": "Intro"}
    assert store.project["assets"][0]["name"] == "Intro"

    with pytest.raises(CommandError) as err:
        await store.execute("remove_asset", {"assetId": asset["id"]})
    assert err.value.code == "conflict" and err.value.details == {"clipIds": [clip["clipId"]]}
    removed = await store.execute("remove_asset", {"assetId": asset["id"], "removeClips": True})
    assert removed == {"assetId": asset["id"], "removedClipIds": [clip["clipId"]]}
    assert store.project["assets"] == [] and store.project["tracks"][0]["clips"] == []
    assert Path(asset["path"]).exists()                               # files are never deleted

    with pytest.raises(CommandError) as err:
        await store.execute("rename_asset", {"assetId": "asset_nope", "name": "x"})
    assert err.value.code == "not_found"

    await store.execute("undo")
    assert store.project["assets"][0]["id"] == asset["id"]
    await store.execute("undo")   # rename
    await store.execute("undo")   # add_clip
    await store.execute("undo")   # import
    assert store.project["assets"] == []


async def test_remove_asset_on_locked_track(store, media):
    [asset] = await import_(store, media["v.mp4"])
    clip = await store.execute("add_clip", {"assetId": asset["id"]})
    project = copy.deepcopy(store.project)   # lock the track by editing a copy of the committed project
    project["tracks"][0]["locked"] = True
    store.project = project
    with pytest.raises(CommandError) as err:
        await store.execute("remove_asset", {"assetId": asset["id"], "removeClips": True})
    assert err.value.code == "locked" and clip["clipId"]


async def test_import_in_batch_is_one_undo_step(store, media):
    result = await store.execute("batch", {"commands": [
        {"name": "import_media", "params": {"sources": [str(media["v.mp4"])]}},
        {"name": "list_assets", "params": {}}]})
    assert len(result["results"][0]["assets"]) == 1
    await store.execute("undo")
    assert store.project["assets"] == []


async def test_proxy_jobs(store, services, media):
    assets = await import_(store, media["anim.gif"], media["one.tiff"], media["a.aiff"], media["mpeg4.avi"])
    jobs = services.jobs.list(kind="proxy")
    assert sorted(j["assetId"] for j in jobs) == sorted(a["id"] for a in assets)
    project = store.project
    for asset in assets:   # pending: the original is served
        assert services.media.playable_path(project, asset["id"]) == Path(asset["path"])
    await drain(services)
    jobs = services.jobs.list(kind="proxy")
    assert all(j["status"] == "done" and j["progress"] == 1.0 and j["finishedAt"] for j in jobs), jobs
    assert all(j["assetIds"] == [j["assetId"]] for j in jobs)
    proxies = [services.media.playable_path(project, a["id"]) for a in assets]
    assert {p.parent for p in proxies} == {services.workspace.proxies_dir}      # shared by the workspace
    assert [p.suffix for p in proxies] == [".mp4", ".png", ".m4a", ".mp4"]
    video_proxy = probe(services.media.playable_path(project, assets[3]["id"]))
    assert video_proxy["codecs"]["video"] == "h264" and video_proxy["duration"] == pytest.approx(2.0, abs=0.1)
    # Known proxies are not started twice.
    assert services.media.ensure_proxy(assets[0]) is None
    assert len(services.jobs.list(kind="proxy")) == 4


async def test_failed_proxy_job_reports_error(store, services, media, tmp_path):
    [asset] = await import_(store, media["one.tiff"])
    await drain(services)
    (tmp_path / "broken.tiff").write_bytes(b"not a picture")
    broken = dict(asset, id="asset_broken", path=str(tmp_path / "broken.tiff"))
    job = services.media.ensure_proxy(broken)
    await drain(services)
    job = services.jobs.get(job["id"])
    assert job["status"] == "failed" and job["error"] and job["assetId"] == "asset_broken"
    assert services.media.ensure_proxy(broken)["id"] == job["id"]   # not retried in a loop
    # A missing file starts no job at all; /media reports the file as missing.
    assert services.media.ensure_proxy(dict(asset, id="asset_gone", path=str(tmp_path / "gone.tiff"))) is None


async def test_shutdown_kills_running_proxy_and_removes_partial_file(store, services, media, monkeypatch):
    procs, real = [], ffmpeg.popen

    def realtime(name, args, **kwargs):   # -re: read the input at its own speed, so the 2 s proxy is slow
        procs.append(real(name, ["-re", *args], **kwargs))
        return procs[-1]

    monkeypatch.setattr(ffmpeg, "popen", realtime)
    [asset] = await import_(store, media["mpeg4.avi"])
    out = services.media.proxy_path(asset)
    while not transcode.partial_path(out).exists():
        await asyncio.sleep(0.02)
    async with saor.media.mount(FastAPI(), services):   # what the server enters and exits
        pass
    assert procs[0].poll() is not None
    assert not out.exists() and not transcode.partial_path(out).exists()
    await drain(services)
    [job] = services.jobs.list(kind="proxy")
    assert job["status"] == "cancelled" and "shutting down" in job["message"]


def test_probe_records_channels(media):
    assert probe(media["v.mp4"])["channels"] == 1
    assert probe(media["silent.mp4"])["channels"] is None


async def test_download_deadline(store, services, monkeypatch):
    async def trickle():
        for _ in range(100):
            await asyncio.sleep(0.05)
            yield b"x"

    services.media.http_transport = httpx.MockTransport(lambda request: httpx.Response(200, content=trickle()))
    monkeypatch.setattr(files, "DOWNLOAD_DEADLINE", 0.3)
    with pytest.raises(CommandError) as err:
        await import_(store, "https://example.test/slow.mp4")
    assert err.value.code == "invalid_params" and "did not finish within 0.3 s" in err.value.message
    assert list(services.workspace.media_dir(store.project["id"]).iterdir()) == []
