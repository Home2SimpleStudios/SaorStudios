"""Proxies shared by the projects of a workspace (ARCHITECTURE.md 8.2): reuse, one job per file,
changed files, the start-up pass, and proxies an older version kept per project."""

import asyncio
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest
from PIL import Image

from saor.app import build_services
from saor.media import transcode
from saor.media.library import path_key
from media_fixtures.samples import have_ffmpeg, samples

pytestmark = pytest.mark.skipif(not have_ffmpeg(), reason="ffmpeg/ffprobe not on PATH")
HOUR = 3600


@pytest.fixture(scope="session")
def media(tmp_path_factory):
    return samples(tmp_path_factory.getbasetemp() / "media-samples")


@pytest.fixture
def source(tmp_path, media):
    """A TIFF of the test's own (browsers cannot show TIFF, so it gets a PNG proxy) that a test may change."""
    path = tmp_path / "sources" / "frame.tiff"
    path.parent.mkdir()
    shutil.copyfile(media["one.tiff"], path)
    return path


async def drain(services):
    while services.media.proxy_tasks:
        await asyncio.gather(*list(services.media.proxy_tasks))


async def import_(store, path):
    [asset] = (await store.execute("import_media", {"sources": [str(path)]}))["assets"]
    return asset


def proxy_jobs(services):
    return services.jobs.list(kind="proxy")


def age(path, seconds):
    """Make `path` look as if it was last written `seconds` ago."""
    then = time.time() - seconds
    os.utime(path, (then, then))


def change(path):
    """Write a different picture over `path`, dated a little later so the change shows on any file system."""
    later = path.stat().st_mtime + 10
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=red:size=160x90", "-frames:v", "1",
                    str(path)], check=True)
    os.utime(path, (later, later))


def test_path_key_is_one_name_per_file():
    assert path_key("C:/media/a/../rec.mkv") == path_key("C:/media/rec.mkv")
    assert path_key("C:/media/rec.mkv") != path_key("C:/media/rec2.mkv")
    if os.name == "nt":
        assert path_key("C:/Media/REC.mkv") == path_key("c:\\media\\rec.mkv")


async def test_a_second_project_reuses_the_proxy(store, services, source):
    first = await import_(store, source)
    await drain(services)
    [job] = proxy_jobs(services)
    proxy = services.media.playable_path(store.project, first["id"])
    assert proxy.parent == services.workspace.proxies_dir and proxy.suffix == ".png"

    await store.execute("new_project", {"name": "Second"})
    second = await import_(store, source)
    assert proxy_jobs(services) == [job]                                   # no new job
    assert services.media.ensure_proxy(second) is None
    assert services.media.playable_path(store.project, second["id"]) == proxy   # plays at once


async def test_assets_asking_at_the_same_moment_share_one_job(store, services, source, monkeypatch):
    gate, real = threading.Event(), transcode.make_proxy

    def held(*args):   # keep the first job running until the test lets it go
        gate.wait(30)
        return real(*args)

    monkeypatch.setattr(transcode, "make_proxy", held)
    first = await import_(store, source)
    first_project = store.project["id"]
    await store.execute("new_project", {"name": "Second"})
    second = await import_(store, source)
    [job] = proxy_jobs(services)
    assert job["assetIds"] == [first["id"], second["id"]]
    assert job["assetId"] == first["id"] and job["projectId"] == first_project

    # The file changes while its proxy is being made: still one job per file at a time.
    change(source)
    assert services.media.ensure_proxy(second)["id"] == job["id"]
    gate.set()
    await drain(services)
    assert services.jobs.get(job["id"])["status"] == "done"
    assert services.media.playable_path(store.project, second["id"]) == Path(second["path"])  # it was for the old file
    newer = services.media.ensure_proxy(second)
    assert newer["id"] != job["id"] and newer["assetIds"] == [second["id"]]
    await drain(services)
    proxy = services.media.playable_path(store.project, second["id"])
    assert proxy.parent == services.workspace.proxies_dir
    assert [p.name for p in services.workspace.proxies_dir.iterdir()] == [proxy.name]   # the old one is gone


async def test_a_changed_file_gets_a_new_proxy_and_the_old_one_is_never_served(store, services, source):
    asset = await import_(store, source)
    await drain(services)
    old = services.media.playable_path(store.project, asset["id"])

    change(source)
    assert services.media.playable_path(store.project, asset["id"]) == Path(asset["path"])   # not the stale proxy
    job = services.media.ensure_proxy(asset)
    assert job is not None
    await drain(services)
    new = services.media.playable_path(store.project, asset["id"])
    assert new.parent == old.parent and new != old and not old.exists()
    assert Image.open(new).convert("RGB").getpixel((80, 45))[0] > 200          # the red picture
    assert services.media.ensure_proxy(asset) is None


async def test_deleting_a_project_keeps_a_proxy_another_project_uses(store, services, source):
    first = await import_(store, source)
    first_project = store.project["id"]
    await drain(services)
    proxy = services.media.playable_path(store.project, first["id"])
    await store.execute("new_project", {"name": "Second"})
    await import_(store, source)
    second_project = store.project["id"]
    await store.execute("new_project", {"name": "Third"})

    await store.execute("delete_project", {"projectId": second_project})
    assert proxy.is_file()                         # deleting never removes a proxy
    age(proxy, 2 * HOUR)
    assert services.media.tidy_proxies() == (0, 0)
    assert proxy.is_file()                         # the first project still uses it

    await store.execute("delete_project", {"projectId": first_project})
    assert services.media.tidy_proxies() == (0, 1)
    assert not proxy.exists()                      # no project uses it any more


async def test_the_start_up_pass_spares_fresh_files_other_names_and_unreadable_workspaces(services):
    folder = services.workspace.proxies_dir
    folder.mkdir(parents=True)
    fresh_partial = folder / f"{'a' * 16}-{'b' * 12}.part.mp4"     # maybe another server is writing it
    old_partial = folder / f"{'c' * 16}-{'d' * 12}.part.mp4"       # left by a crash
    fresh_unused = folder / f"{'1' * 16}-{'2' * 12}.m4a"           # maybe another server just made it
    old_unused = folder / f"{'e' * 16}-{'f' * 12}.mp4"
    others = [folder / "notes.txt", folder / "proxy-asset_1.mp4", folder / f"{'e' * 16}-{'f' * 12}.mov"]
    for path in [fresh_partial, old_partial, fresh_unused, old_unused, *others]:
        path.write_bytes(b"x")
    for path in [old_partial, old_unused, *others]:
        age(path, 2 * HOUR)

    broken = services.workspace.projects_dir / "proj_broken"
    broken.mkdir()
    (broken / "project.json").write_text("{", encoding="utf-8")
    assert services.media.tidy_proxies() == (0, 0)                  # a project it cannot read might use them
    assert all(p.exists() for p in [fresh_partial, old_partial, fresh_unused, old_unused, *others])

    shutil.rmtree(broken)
    assert services.media.tidy_proxies() == (0, 2)
    assert not old_partial.exists() and not old_unused.exists()
    assert fresh_partial.exists() and fresh_unused.exists() and all(p.exists() for p in others)


async def test_the_start_up_pass_keeps_the_version_that_matches_the_file(store, services, source):
    asset = await import_(store, source)
    await drain(services)
    current = services.media.playable_path(store.project, asset["id"])
    key = current.name.split("-")[0]
    newer_stale, older_stale = current.with_name(f"{key}-{'0' * 12}.png"), current.with_name(f"{key}-{'9' * 12}.png")
    for path in (newer_stale, older_stale):
        path.write_bytes(b"x")
    age(older_stale, 3 * HOUR)
    age(current, 2 * HOUR)
    age(newer_stale, 1.5 * HOUR)
    assert services.media.tidy_proxies() == (0, 2)                  # never a valid copy for a newer stale one
    assert current.is_file() and not newer_stale.exists() and not older_stale.exists()

    # A file that cannot be read (say on an unplugged drive): its newest proxy is kept.
    newest = current.with_name(f"{key}-{'1' * 12}.png")
    newest.write_bytes(b"x")
    age(newest, 1.5 * HOUR)
    source.rename(source.with_name("away.tiff"))
    assert services.media.tidy_proxies() == (0, 1)
    assert newest.exists() and not current.exists()


async def test_proxies_an_older_version_kept_per_project_are_adopted(config, store, services, source):
    asset = await import_(store, source)
    project_id = store.project["id"]
    await drain(services)
    shared = services.media.playable_path(store.project, asset["id"])
    legacy = services.workspace.cache_dir(project_id) / f"proxy-{asset['id']}.png"
    os.replace(shared, legacy)                     # where an older version kept it

    restarted = build_services(config)             # a new server on the same workspace
    assert restarted.media.tidy_proxies() == (1, 0)
    assert shared.is_file() and not legacy.exists()   # moved, not copied or remade
    assert restarted.media.playable_path(restarted.workspace.load(project_id), asset["id"]) == shared
    assert restarted.media.ensure_proxy(asset, project_id) is None and restarted.jobs.list() == []


async def test_a_file_that_comes_back_mid_session_adopts_its_old_proxy(config, store, services, source):
    asset = await import_(store, source)
    project_id = store.project["id"]
    await drain(services)
    shared = services.media.playable_path(store.project, asset["id"])
    legacy = services.workspace.cache_dir(project_id) / f"proxy-{asset['id']}.png"
    os.replace(shared, legacy)
    away = source.rename(source.with_name("away.tiff"))

    restarted = build_services(config)
    assert restarted.media.tidy_proxies() == (0, 0)  # the file is missing at start-up: nothing to adopt yet
    assert legacy.is_file()
    away.rename(source)                               # the drive is back
    assert restarted.media.ensure_proxy(asset, project_id) is None and restarted.jobs.list() == []
    assert shared.is_file() and not legacy.exists()


async def test_a_stale_per_project_proxy_is_left_in_place_and_not_served(config, store, services, source):
    asset = await import_(store, source)
    project_id = store.project["id"]
    await drain(services)
    legacy = services.workspace.cache_dir(project_id) / f"proxy-{asset['id']}.png"
    os.replace(services.media.playable_path(store.project, asset["id"]), legacy)
    later = legacy.stat().st_mtime + 10
    os.utime(source, (later, later))               # the file changed after that proxy was made

    restarted = build_services(config)
    assert restarted.media.tidy_proxies() == (0, 0)
    assert legacy.is_file()                         # nothing the user has is deleted
    project = restarted.workspace.load(project_id)
    assert restarted.media.playable_path(project, asset["id"]) == Path(asset["path"])
    job = restarted.media.ensure_proxy(asset, project_id)
    assert job is not None
    await drain(restarted)
    assert restarted.media.playable_path(project, asset["id"]).parent == restarted.workspace.proxies_dir
