import copy

import pytest

from clipwright.app import build_services
from clipwright.config import load_config

BASE_URL = "http://127.0.0.1:8760"


@pytest.fixture
def config(tmp_path):
    return load_config(workspace=tmp_path / "ws", open_browser=False)


@pytest.fixture
def services(config):
    return build_services(config)


@pytest.fixture
def store(services):
    services.store.published = published = []
    original = services.store.publish

    def capture(message):  # record broadcasts for assertions, still deliver them
        published.append(message)
        original(message)

    services.store.publish = capture
    return services.store


def put_asset(store, **fields):
    """Add an asset without probing a real file: replace the committed project with a copy that has it."""
    asset = {"id": "asset_1", "kind": "video", "name": "clip.mp4", "path": "C:/media/clip.mp4",
             "duration": 10.0, "width": 1280, "height": 720, "fps": 30, "hasVideo": True,
             "hasAudio": True, "size": 1000, "createdAt": "2026-01-01T00:00:00Z"}
    asset.update(fields)
    project = copy.deepcopy(store.project)
    project["assets"].append(asset)
    store.project = project
    return asset


def clip_of(store, clip_id):
    """The committed clip dict with this id."""
    for track in store.project["tracks"]:
        for clip in track["clips"]:
            if clip["id"] == clip_id:
                return clip
    raise KeyError(clip_id)


def track_of(store, track_id):
    return next(t for t in store.project["tracks"] if t["id"] == track_id)


def unstamped(project):
    """Project minus updatedAt (the store re-stamps it on every commit, undo included)."""
    return {k: v for k, v in copy.deepcopy(project).items() if k != "updatedAt"}


async def expect_error(store, code, name, params, fragment=None):
    """Run a command that must fail with `code` (and leave the project untouched)."""
    from clipwright.core.errors import CommandError
    before, revision = store.project, store.revision
    with pytest.raises(CommandError) as info:
        await store.execute(name, params)
    assert info.value.code == code, info.value.message
    if fragment:
        assert fragment in info.value.message
    assert store.project is before and store.revision == revision
    return info.value


async def undo_restores(store, name, params):
    """Run a command, undo it, and check the project is exactly as before."""
    before = unstamped(store.project)
    result = await store.execute(name, params)
    assert unstamped(store.project) != before
    await store.execute("undo")
    assert unstamped(store.project) == before
    await store.execute("redo")
    return result
