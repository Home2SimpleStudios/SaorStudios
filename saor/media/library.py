"""MediaLibrary: the media service attached as `services.media` (ARCHITECTURE.md 9.4).

Staging for import_media (download / copy / probe) and import_html (draw / probe),
derived files (thumbnails, filmstrips, waveforms) cached in `projects/<id>/cache/`,
and proxy jobs. Every ffmpeg call runs in a worker thread so the event loop never
blocks. Concurrent requests for the same cache file share one computation.

Proxies are shared by every project in the workspace: `<workspace>/proxies/<pathKey>-<versionKey><ext>`,
one per source file as it is now (path, size, modification time), see ARCHITECTURE.md 8.2.
"""

import asyncio
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

from .. import ffmpeg
from ..core.errors import CommandError
from ..core.model import find_asset, new_id, now_iso
from . import files, frames, html, transcode
from .probe import probe

# The names proxy files get, and their partial form while ffmpeg writes them (transcode.partial_path).
PROXY_NAME = re.compile(r"^([0-9a-f]{16})-([0-9a-f]{12})(\.part)?(%s)$"
                        % "|".join(re.escape(ext) for ext in set(transcode.PROXY_EXT.values())))
# The start-up pass leaves alone anything written this recently: another server on the same
# workspace may be writing it (ffmpeg writes its output every few seconds) or have just finished it.
QUIET_SECONDS = 3600


def path_key(path):
    """The part of a proxy's name that stands for the source path (one file however it is spelled)."""
    return _digest(os.path.normcase(os.path.normpath(path)), 16)


def version_key(stat):
    """The part of a proxy's name that stands for the file as it is: its size and modification time."""
    return _digest(f"{stat.st_size}:{stat.st_mtime_ns}", 12)


def _digest(text, length):
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()[:length]


class MediaLibrary:
    def __init__(self, services):
        self.services = services
        self.http_transport = None   # tests inject an httpx transport for URL downloads
        self._inflight = {}          # cache path -> asyncio.Task building it
        self._proxy_jobs = {}        # proxy path -> job id (one job per proxy per server run)
        self._making = {}            # path key -> job id while that source's proxy is being made
        self.proxy_tasks = set()     # running proxy tasks (kept referenced; tests can await them)
        self._procs = {}             # job id -> (ffmpeg process, partial output path) while transcoding
        self._closing = False

    # ------------------------------------------------------------ import

    async def stage(self, sources, copy, project_id):
        """The import_media `prepare` step. Returns asset dicts (with fresh ids) in source order.

        URLs are downloaded into media/, local files are copied there when `copy`,
        everything is probed, and recordings without a duration are repaired. On any
        error the files created so far are removed and the error names the source.
        """
        media_dir = self.services.workspace.media_dir(project_id)
        created = []
        try:
            return [await self._stage_one(source, copy, media_dir, created) for source in sources]
        except BaseException:
            for path in created:
                Path(path).unlink(missing_ok=True)
            raise

    async def _stage_one(self, source, copy, media_dir, created):
        if files.is_url(source):
            path = await files.download(source, media_dir, transport=self.http_transport)
            created.append(path)
        else:
            path = Path(source)
            if not path.is_absolute():
                raise CommandError("invalid_params", f"'{source}' is not an absolute path or an http(s) URL. "
                                                     "Give a full path such as C:/Users/me/Videos/clip.mp4.")
            if not path.is_file():
                await asyncio.to_thread(probe, path)  # raises the helpful not-found / folder error
            if copy and not files.is_inside(path, media_dir):
                path = await asyncio.to_thread(files.copy_into, path, media_dir)
                created.append(path)
        info = await asyncio.to_thread(probe, path)
        if info["kind"] != "image" and not info["duration"]:
            owned = files.is_inside(path, media_dir)
            path, info = await asyncio.to_thread(transcode.repair_duration, path, info["hasVideo"], media_dir, owned)
            created.append(path)
        return _asset(info, Path(path).name)

    async def stage_html(self, job, project_id):
        """The import_html `prepare` step: draw the page (html.render), then probe what it wrote.

        Returns [(asset, box)] in drawing order; `box` = (left, top, width, height) is where
        the picture sat on the page, in CSS px.
        """
        drawn = await html.render(job, self.services.workspace.media_dir(project_id), self.services.fonts)
        try:
            return [(_asset(await asyncio.to_thread(probe, item["path"]), item["name"]), item["box"])
                    for item in drawn]
        except BaseException:
            for item in drawn:
                Path(item["path"]).unlink(missing_ok=True)
            raise

    # ------------------------------------------------------------ serving

    def cache_dir(self, project_id):
        folder = self.services.workspace.cache_dir(project_id)
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def proxy_path(self, asset):
        """Where the proxy of `asset`'s file as it is now lives (shared by every project in the
        workspace), or None if the browser can play the original or the file is missing."""
        kind = transcode.proxy_kind(asset)
        if not kind:
            return None
        try:
            stat = os.stat(asset["path"])
        except OSError:
            return None
        name = f"{path_key(asset['path'])}-{version_key(stat)}{transcode.PROXY_EXT[kind]}"
        return self.services.workspace.proxies_dir / name

    def playable_path(self, project, asset_id):
        """The proxy if it is ready, else the original file. A proxy of an older version of the file is never used."""
        asset = find_asset(project, asset_id)
        proxy = self.proxy_path(asset)
        return proxy if proxy is not None and proxy.is_file() else Path(asset["path"])

    async def thumbnail(self, project, asset_id, time, height):
        asset = _visual_asset(project, asset_id, "a thumbnail")
        frame = frames.frame_number(asset, time)
        # A hair before the frame's timestamp, so float rounding cannot land on the next frame.
        t = max(0.0, frame / (asset.get("fps") or 30) - 1e-4) if asset["kind"] == "video" else 0.0
        path = self.cache_dir(project["id"]) / f"thumb-{asset_id}-h{height}-f{frame}.jpg"
        width = frames.tile_width(asset, height)
        return await self._cached(path, lambda tmp: frames.save_jpeg(frames.grab_frame(asset, t, width, height), tmp))

    async def filmstrip(self, project, asset_id, height, count):
        asset = _visual_asset(project, asset_id, "a filmstrip")
        if asset["kind"] != "video":
            raise CommandError("not_found", f"Asset '{asset_id}' is an image; filmstrips exist for video only. "
                                            "Use /thumbnail.")
        path = self.cache_dir(project["id"]) / f"filmstrip-{asset_id}-h{height}-n{count}.jpg"
        await self._cached(path, lambda tmp: frames.save_jpeg(frames.filmstrip(asset, height, count)[0], tmp))
        return path, frames.tile_width(asset, height)

    async def waveform(self, project, asset_id, peaks_per_second):
        asset = find_asset(project, asset_id)
        if not asset.get("hasAudio"):
            raise CommandError("not_found", f"Asset '{asset_id}' has no audio, so it has no waveform.")
        path = self.cache_dir(project["id"]) / f"waveform-{asset_id}-p{peaks_per_second}.json"

        def build(tmp):
            peaks = frames.peaks(asset, peaks_per_second)
            Path(tmp).write_text(json.dumps({"peaksPerSecond": peaks_per_second, "duration": asset["duration"],
                                             "peaks": peaks}, separators=(",", ":")), encoding="utf-8")
        await self._cached(path, build)
        return json.loads(await asyncio.to_thread(path.read_text, encoding="utf-8"))

    async def _cached(self, path, build):
        """Return `path`, running `build(tmp_path)` in a thread once, however many callers ask at once."""
        if path.is_file():
            return path
        key = str(path)
        task = self._inflight.get(key)
        if task is None:
            task = asyncio.ensure_future(self._build(path, build))
            self._inflight[key] = task
            task.add_done_callback(lambda _: self._inflight.pop(key, None))
        await asyncio.shield(task)
        return path

    @staticmethod
    async def _build(path, build):
        tmp = path.with_name(path.name + ".part")
        try:
            await asyncio.to_thread(build, tmp)
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)

    # ------------------------------------------------------------ proxies

    def ensure_proxy(self, asset, project_id=None):
        """Start a `proxy` job if the browser cannot play `asset` and its file has no proxy yet.

        Returns the job (new or already known) or None when no job is needed. Must be
        called on the event loop. Proxies are shared across projects, so an asset whose
        file is being made by another asset's job joins that job (its id is added to the
        job's `assetIds`), and at most one job runs per source file. A failed job is not
        retried until the server restarts (or the file changes), so a broken file does
        not start a new ffmpeg on every /media request.
        """
        project_id = project_id or self.services.store.project["id"]
        out = self.proxy_path(asset)
        if out is None or out.is_file():
            return None
        jobs = self.services.jobs
        key = path_key(asset["path"])
        known = self._proxy_jobs.get(str(out))
        if known and jobs.get(known)["status"] == "done":   # its file was deleted since: make it again
            known = None
        known = known or self._making.get(key)
        if known:
            return self._join(known, asset["id"])
        if _adopt(self.services.workspace.cache_dir(project_id), asset, out):
            return None
        out.parent.mkdir(parents=True, exist_ok=True)
        job = jobs.create("proxy", assetId=asset["id"], assetIds=[asset["id"]], projectId=project_id, error=None,
                          message=f"Making a browser-playable copy of {asset['name']}")
        self._proxy_jobs[str(out)] = self._making[key] = job["id"]
        task = asyncio.get_running_loop().create_task(self._run_proxy(job["id"], dict(asset), out, key))
        self.proxy_tasks.add(task)
        task.add_done_callback(self.proxy_tasks.discard)
        return job

    def _join(self, job_id, asset_id):
        """Another asset waits for this proxy job too: list it so the preview can follow the job."""
        job = self.services.jobs.get(job_id)
        if asset_id in job["assetIds"]:
            return job
        return self.services.jobs.update(job_id, assetIds=[*job["assetIds"], asset_id])

    async def _run_proxy(self, job_id, asset, out, key):
        jobs = self.services.jobs
        jobs.update(job_id, status="running")

        def progress(p):  # worker thread
            jobs.update_threadsafe(job_id, progress=round(p, 3))

        def started(proc):  # worker thread: remember the process so shutdown() can kill it
            self._procs[job_id] = (proc, transcode.partial_path(out))
            if self._closing:
                ffmpeg.kill(proc)
        try:
            await asyncio.to_thread(transcode.make_proxy, asset, transcode.proxy_kind(asset), out, progress, started)
        except Exception as err:
            if self._closing:
                jobs.update(job_id, status="cancelled", message="Stopped because the server is shutting down")
            else:
                message = err.message if isinstance(err, CommandError) else f"{type(err).__name__}: {err}"
                jobs.update(job_id, status="failed", error=message, message=f"Proxy failed: {message}")
            return
        finally:
            self._procs.pop(job_id, None)
            self._making.pop(key, None)   # before `done`: a reload it triggers may need the next version
        await asyncio.to_thread(_remove_other_versions, out)
        jobs.update(job_id, status="done", progress=1.0, message=f"{asset['name']} is ready to play")

    async def shutdown(self):
        """Server shutdown: kill running proxy transcodes and delete their partial files."""
        self._closing = True
        await asyncio.to_thread(_stop, list(self._procs.values()))

    def tidy_proxies(self):
        """The start-up pass over `<workspace>/proxies/` (ARCHITECTURE.md 8.2). Blocking; run it before serving.

        Adopts proxies an older version made per project (moved, never deleted), then deletes
        proxies no project uses, proxies of an older version of a file and leftover partial
        files. Only names PROXY_NAME matches are deleted, and nothing written in the last
        QUIET_SECONDS: another server on the same workspace may be writing or serving it.
        If a project cannot be read, nothing is deleted. Returns (adopted, removed) counts.
        """
        workspace = self.services.workspace
        current, unreadable, adopted = {}, [], 0   # path key -> version key of the file now (None: unreadable)
        for doc in sorted(workspace.projects_dir.glob("*/project.json")):
            try:
                for asset in json.loads(doc.read_text(encoding="utf-8"))["assets"]:
                    key = path_key(asset["path"])
                    if key not in current:
                        try:
                            current[key] = version_key(os.stat(asset["path"]))
                        except OSError:
                            current[key] = None
                    out = self.proxy_path(asset)
                    if out is not None and not out.exists():
                        adopted += _adopt(doc.parent / "cache", asset, out)
            except (OSError, ValueError, LookupError, TypeError, AttributeError):
                unreadable.append(doc.parent.name)
        if unreadable:
            print(f"Kept every preview copy: could not read project(s) {', '.join(unreadable)}.", file=sys.stderr)
            return adopted, 0
        return adopted, _sweep(workspace.proxies_dir, current, time.time() - QUIET_SECONDS)


def _asset(info, name):
    """An asset (with a fresh id) from probe() fields."""
    return {"id": new_id("asset"), "kind": info.pop("kind"), "name": name, **info, "createdAt": now_iso()}


def _adopt(cache, asset, out):
    """Move the proxy an older version made in a project's `cache` folder to `out`, the shared
    name for the file as it is now, if it was made from that file: the file still has the size
    it had at import and has not been modified since the proxy was written. True when moved."""
    legacy = Path(cache) / f"proxy-{asset['id']}{out.suffix}"
    try:
        made, source = legacy.stat(), os.stat(asset["path"])
        if source.st_size != asset.get("size", source.st_size) or made.st_mtime_ns < source.st_mtime_ns:
            return False
        if out.exists():
            return False
        out.parent.mkdir(parents=True, exist_ok=True)
        os.replace(legacy, out)   # same disk: a rename, instant however big the file
    except OSError:
        return False
    return True


def _remove_other_versions(out):
    """A new proxy is made: delete the finished proxies of older versions of the same file (best effort)."""
    key = PROXY_NAME.match(out.name).group(1)
    for path in out.parent.glob(f"{key}-*"):
        name = PROXY_NAME.match(path.name)
        if path != out and name and not name.group(3):
            try:
                path.unlink()
            except OSError:
                pass   # e.g. still being sent to a browser (Windows): the next start-up pass removes it


def _sweep(folder, current, cutoff):
    """Delete what no project can use: leftover partial files, proxies of paths no project has,
    and older versions. When a source cannot be read, its newest proxy is kept. Files modified
    after `cutoff` are left alone. Returns how many were deleted."""
    found = []   # (mtime, path, path key, version key, partial)
    try:
        for path in folder.iterdir():
            name = PROXY_NAME.match(path.name)
            if name and path.is_file():
                found.append((path.stat().st_mtime, path, name.group(1), name.group(2), bool(name.group(3))))
    except OSError:
        return 0
    keep = {key: version for key, version in current.items() if version}   # path key -> version to keep
    for mtime, path, key, version, partial in sorted(found):
        if not partial and key in current and current[key] is None:
            keep[key] = version   # oldest first, so the newest proxy of an unreadable source wins
    removed = 0
    for mtime, path, key, version, partial in found:
        if mtime > cutoff or (not partial and keep.get(key) == version):
            continue
        try:
            path.unlink()
            removed += 1
        except OSError:
            pass
    return removed


def _stop(running):
    for proc, _ in running:
        ffmpeg.kill(proc)
    for proc, partial in running:
        try:
            proc.wait(timeout=10)
        except Exception:
            pass
        ffmpeg.remove_output(partial)


def _visual_asset(project, asset_id, what):
    asset = find_asset(project, asset_id)
    if not asset.get("hasVideo") or not asset.get("width"):
        raise CommandError("not_found", f"Asset '{asset_id}' is audio only, so it has no {what}. Use /waveform.")
    return asset
