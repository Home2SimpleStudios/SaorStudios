"""Export jobs: FFmpeg runs in a worker thread and reports progress as a `job` (kind "export").

The project is snapshotted when the export starts, so later edits do not affect it.
The worker thread reports through Jobs.update_threadsafe; the job registry ignores
updates that arrive after a job finished, so a late progress line cannot revive a
cancelled export. Nothing here blocks the event loop: `start` runs its FFmpeg
capability check in a thread and `cancel` only kills the process (the worker
thread reaps it and deletes the partial file).
"""

import asyncio
import collections
import copy
import functools
import re
import shutil
import subprocess
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

from .. import ffmpeg
from ..core import timing
from ..core.errors import CommandError
from . import graph

CRF = {"mp4": {"high": 18, "medium": 23, "low": 28}, "webm": {"high": 28, "medium": 33, "low": 40}}
BT709 = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
TO_YUV = "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"
FORMATS = {
    "mp4": {"video": "libx264", "audio": "aac", "out_filter": TO_YUV,
            "args": lambda q: ["-c:v", "libx264", "-preset", "medium", "-crf", str(CRF["mp4"][q]),
                               "-pix_fmt", "yuv420p", *BT709, "-movflags", "+faststart"],
            "audio_args": ["-c:a", "aac", "-b:a", "192k"]},
    "webm": {"video": "libvpx-vp9", "audio": "libopus", "out_filter": TO_YUV,
             "args": lambda q: ["-c:v", "libvpx-vp9", "-crf", str(CRF["webm"][q]), "-b:v", "0", "-pix_fmt", "yuv420p",
                                "-deadline", "good", "-cpu-used", "3", "-row-mt", "1", *BT709],
             "audio_args": ["-c:a", "libopus", "-b:a", "160k"]},
    "gif": {"video": "gif", "audio": None,
            "out_filter": "split[pal0][pal1];[pal0]palettegen=stats_mode=diff[pal];[pal1][pal]paletteuse=dither=sierra2_4a",
            "args": lambda q: ["-loop", "0"], "audio_args": []},
}
PROGRESS_EVERY = 0.25  # s between progress broadcasts


class Exporter:
    def __init__(self, services):
        self.services = services
        self.jobs = services.jobs
        self._procs = {}            # job id -> Popen
        self._cancelled = set()
        self._lock = threading.Lock()
        self.threads = {}           # job id -> worker thread (tests join them)

    # ------------------------------------------------------------ public

    async def start(self, project, options):
        """Validate, snapshot the project, create the job and start the worker. Returns the job dict."""
        project = copy.deepcopy(project)
        fmt = options.get("format", "mp4")
        spec = FORMATS[fmt]
        include_audio = bool(options.get("includeAudio", True)) and spec["audio"] is not None
        await asyncio.to_thread(require_encoders, [spec["video"]] + ([spec["audio"]] if include_audio else []),
                                f"{fmt} export")
        duration = timing.project_duration(project)
        start = float(options.get("start") or 0.0)
        end = float(options["end"]) if options.get("end") is not None else duration
        fps = float(options.get("fps") or (15 if fmt == "gif" else project["fps"]))
        if fmt == "gif" and fps > 30:
            raise CommandError("invalid_params", f"GIF exports allow at most 30 fps (got {fps:g}).")
        if duration <= 0:
            raise CommandError("invalid_state", "The timeline is empty; add clips before exporting.")
        if timing.frame_count(end - start, fps) < 1:
            raise CommandError("invalid_state", f"Nothing to export: the range {start:g}s-{end:g}s is empty "
                                                f"(the timeline is {duration:g}s long).")
        width = int(options.get("width") or project["width"])
        width -= width % 2
        out = graph.output_spec(project, start, end, width, fps)
        self._check_media(project, out)
        path = self._output_path(project, options.get("outputPath"), fmt)
        try:
            job = self.jobs.create("export", format=fmt, outputPath=str(path), downloadUrl=None, error=None,
                                   width=out["w"], height=out["h"], fps=fps, start=start, end=end)
            job = self.jobs.update(job["id"], downloadUrl=f"/api/exports/{job['id']}/download")
            settings = {"fmt": fmt, "start": start, "end": end, "width": width, "fps": fps,
                        "include_audio": include_audio, "quality": options.get("quality", "high"),
                        "frames": out["frames"]}
            worker = threading.Thread(target=self._run, args=(job["id"], project, settings, path),
                                      name=f"export-{job['id']}", daemon=True)
            self.threads[job["id"]] = worker
            worker.start()
        except BaseException:
            _remove(path)   # the name was reserved above; do not leave an empty file behind
            raise
        return dict(job)

    def status(self, job_id):
        return dict(self._export_job(job_id))

    def cancel(self, job_id, message="cancelled"):
        """Mark a queued/running export cancelled and kill its FFmpeg without waiting.

        The worker thread notices, reaps the process and deletes the partial file.
        """
        job = self._export_job(job_id)
        if job["status"] not in ("queued", "running"):
            raise CommandError("invalid_state", f"Export {job_id} already finished with status '{job['status']}'; "
                                                "there is nothing to cancel.")
        with self._lock:
            self._cancelled.add(job_id)
            proc = self._procs.get(job_id)
        if proc is not None:  # on a thread: stopping a process tree takes a moment and this runs on the event loop
            threading.Thread(target=ffmpeg.kill, args=(proc,), daemon=True).start()
        return dict(self.jobs.update(job_id, status="cancelled", message=message))

    async def shutdown(self):
        """Server shutdown: cancel every unfinished export and wait until its partial file is gone."""
        live = [j["id"] for j in self.jobs.list("export") if j["status"] in ("queued", "running")]
        for job_id in live:
            self.cancel(job_id, message="stopped because the server shut down")
        threads = [self.threads[job_id] for job_id in live if job_id in self.threads]
        await asyncio.to_thread(lambda: [t.join(timeout=15) for t in threads])

    def list(self):
        return self.jobs.list("export")

    # ------------------------------------------------------------ worker

    def _run(self, job_id, project, s, path):
        tmp = tempfile.mkdtemp(prefix="clipwright-export-")
        stderr = collections.deque(maxlen=40)
        try:
            spec = FORMATS[s["fmt"]]
            argv = graph.build_graph(project, s["start"], s["end"], s["width"], s["fps"], s["include_audio"], tmp,
                                     fonts=self.services.fonts, out_filter=spec["out_filter"])
            argv += spec["args"](s["quality"]) + (spec["audio_args"] if s["include_audio"] else [])
            argv += ["-progress", "pipe:1", "-nostats", "-f", {"mp4": "mp4", "webm": "webm", "gif": "gif"}[s["fmt"]],
                     str(path)]
            with self._lock:
                if job_id in self._cancelled:
                    return
                proc = subprocess.Popen(argv, stdout=ffmpeg.PIPE, stderr=ffmpeg.PIPE, creationflags=ffmpeg.NO_WINDOW)
                self._procs[job_id] = proc
            update = self.jobs.update_threadsafe   # ignored once the job is cancelled
            update(job_id, status="running", message=f"frame 0/{s['frames']}")
            drain = threading.Thread(target=lambda: stderr.extend(proc.stderr), daemon=True)
            drain.start()
            last = 0.0
            for raw in proc.stdout:
                match = re.match(rb"frame=(\d+)", raw)
                if match and time.monotonic() - last >= PROGRESS_EVERY:
                    last = time.monotonic()
                    done = int(match.group(1))
                    update(job_id, progress=round(min(0.99, done / s["frames"]), 4),
                           message=f"frame {done}/{s['frames']}")
            code = proc.wait()
            drain.join(timeout=5)
            if code != 0:
                _remove(path)
                tail = ffmpeg.stderr_tail(b"".join(stderr), 12) or f"exit code {code}"
                update(job_id, status="failed", message="FFmpeg failed", error=tail)
            else:
                update(job_id, status="done", progress=1.0, message=f"frame {s['frames']}/{s['frames']}")
        except Exception as err:  # CommandError (missing media...) or a bug: the job fails, the server lives
            _remove(path)
            message = err.message if isinstance(err, CommandError) else f"{type(err).__name__}: {err}"
            self.jobs.update_threadsafe(job_id, status="failed", message="export failed", error=message)
        finally:
            with self._lock:
                self._procs.pop(job_id, None)
            if job_id in self._cancelled:
                _remove(path)
            shutil.rmtree(tmp, ignore_errors=True)

    # ------------------------------------------------------------ helpers

    def _export_job(self, job_id):
        job = self.jobs.get(job_id)
        if job["kind"] != "export":
            raise CommandError("not_found", f"Job '{job_id}' is a {job['kind']} job, not an export; "
                                            "list_exports lists export jobs.")
        return job

    def _check_media(self, project, out):
        """Fail fast (as a command error, not a failed job) when a media file in the range is missing."""
        for track in project["tracks"]:
            for clip in track["clips"]:
                if "assetId" in clip and (graph.active_frames(clip, out)[1] > 0 or graph.audio_span(clip, out)):
                    graph.media_file(project, clip)

    def _output_path(self, project, requested, fmt):
        """The requested absolute path (extension added if missing) or the default exports folder;
        never an existing file: a numeric suffix is added. The name is reserved by creating it."""
        if requested:
            path = Path(requested)
            if not path.is_absolute():
                raise CommandError("invalid_params", f"outputPath must be an absolute path (got '{requested}').")
            if path.suffix.lower() != f".{fmt}":
                path = path.with_name(f"{path.name}.{fmt}")
        else:
            name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", project["name"]).strip(" .") or "export"
            path = self.services.workspace.exports_dir / f"{name}-{datetime.now():%Y%m%d-%H%M%S}.{fmt}"
        path.parent.mkdir(parents=True, exist_ok=True)
        stem, n = path.stem, 1
        while True:
            try:
                path.open("xb").close()
                return path
            except FileExistsError:
                path = path.with_name(f"{stem}-{n}{path.suffix}")
                n += 1


@functools.cache
def encoders():
    """Names of the encoders this FFmpeg build has (runs `ffmpeg -encoders` once)."""
    try:
        out = ffmpeg.run("ffmpeg", ["-encoders"], timeout=30).decode("utf-8", "replace")
    except ffmpeg.FFmpegError as err:
        raise CommandError("unsupported", f"Could not ask FFmpeg for its encoders: {err.message}") from None
    return frozenset(m.group(1) for m in re.finditer(r"^\s*[VAS][\w.]{5}\s+(\S+)", out, re.M))


def require_encoders(names, what):
    missing = [n for n in names if n not in encoders()]
    if missing:
        raise CommandError("unsupported", f"This FFmpeg build has no {', '.join(missing)} encoder, which "
                                          f"{what} needs. Install a full FFmpeg build or choose another format.")


def _remove(path):
    ffmpeg.remove_output(path)
