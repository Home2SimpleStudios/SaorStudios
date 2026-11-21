"""Re-encoding: browser-playable proxies and repairing recordings without a duration.

All functions block (they run ffmpeg); call them through `asyncio.to_thread`.
"""

import os
import tempfile
from pathlib import Path

from ..core.errors import CommandError
from .. import ffmpeg
from .files import claim_path
from .probe import probe

# What Chromium plays natively (ARCHITECTURE.md 8.2). Vorbis is added: Chromium plays VP8/VP9+Vorbis WebM.
VIDEO_CONTAINERS = {".mp4", ".m4v", ".mov", ".webm"}
VIDEO_CODECS = {"h264", "vp8", "vp9", "av1"}
VIDEO_AUDIO_CODECS = {None, "aac", "opus", "mp3", "vorbis"}
AUDIO_CONTAINERS = {".mp3", ".m4a", ".aac", ".mp4", ".ogg", ".oga", ".opus", ".wav", ".flac", ".webm", ".weba"}
AUDIO_CODECS = {"aac", "mp3", "opus", "vorbis", "flac", "pcm_s16le", "pcm_s24le", "pcm_f32le", "pcm_u8"}
IMAGE_CONTAINERS = {".png", ".apng", ".jpg", ".jpeg", ".jfif", ".webp", ".gif", ".avif"}
IMAGE_CODECS = {"png", "apng", "mjpeg", "webp", "gif", "av1"}

PROXY_EXT = {"video": ".mp4", "audio": ".m4a", "image": ".png"}


def proxy_kind(asset):
    """'video' / 'audio' / 'image' if the asset needs a browser-playable proxy of that kind, else None."""
    suffix = Path(asset["path"]).suffix.lower()
    codecs = asset.get("codecs") or {}
    vcodec, acodec = codecs.get("video"), codecs.get("audio")
    kind = asset["kind"]
    if kind == "video":
        ok = suffix in VIDEO_CONTAINERS and vcodec in VIDEO_CODECS and acodec in VIDEO_AUDIO_CODECS
    elif kind == "audio":
        ok = suffix in AUDIO_CONTAINERS and acodec in AUDIO_CODECS
    else:
        ok = suffix in IMAGE_CONTAINERS and vcodec in IMAGE_CODECS
    return None if ok else kind


def proxy_size(width, height, long_side=1920, short_side=1080):
    """Fit inside 1920x1080 (or 1080x1920 for portrait) without upscaling; both sides even."""
    width, height = width or 2, height or 2
    box_w, box_h = (long_side, short_side) if width >= height else (short_side, long_side)
    s = min(1.0, box_w / width, box_h / height)
    return max(2, round(width * s / 2) * 2), max(2, round(height * s / 2) * 2)


def make_proxy(asset, kind, out, on_progress=None, on_start=None):
    """Write the proxy for `asset` to `out` atomically (temp file + rename).

    `on_start(proc)` receives the ffmpeg process so the caller can kill it on shutdown.
    """
    out = Path(out)
    tmp = partial_path(out)
    src = asset["path"]
    if kind == "video":
        w, h = proxy_size(asset["width"], asset["height"])
        args = ["-i", src, "-map", "0:v:0", "-map", "0:a:0?", "-vf", f"scale={w}:{h},setsar=1,format=yuv420p",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-b:a", "160k",
                "-movflags", "+faststart", "-f", "mp4"]
    elif kind == "audio":
        args = ["-i", src, "-map", "0:a:0", "-vn", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                "-f", "mp4"]
    else:
        args = ["-i", src, "-frames:v", "1", "-update", "1", "-c:v", "png", "-f", "image2"]
    try:
        run_with_progress(["-y", *args, str(tmp)], asset.get("duration"), on_progress, on_start)
        os.replace(tmp, out)
    finally:
        ffmpeg.remove_output(tmp)
    return out


def partial_path(out):
    """The temp file a proxy is written to before it is renamed into place."""
    out = Path(out)
    return out.with_name(out.stem + ".part" + out.suffix)


def run_with_progress(args, duration, on_progress=None, on_start=None):
    """Run ffmpeg, calling on_progress(0..1) as `-progress` reports output time."""
    with tempfile.TemporaryFile() as err:
        proc = ffmpeg.popen("ffmpeg", ["-v", "error", "-progress", "pipe:1", "-nostats", *args],
                            stdout=ffmpeg.PIPE, stderr=err)
        if on_start:
            on_start(proc)
        for line in proc.stdout:
            if on_progress and duration and line.startswith(b"out_time_us="):
                try:
                    seconds = int(line.split(b"=", 1)[1]) / 1e6
                except ValueError:
                    continue
                on_progress(max(0.0, min(0.99, seconds / duration)))
        proc.wait()
        if proc.returncode != 0:
            err.seek(0)
            raise CommandError("invalid_params", f"ffmpeg failed: {ffmpeg.stderr_tail(err.read(), 3)}")


def repair_duration(path, has_video, media_dir, owned):
    """Make a recording without a duration (MediaRecorder WebM) seekable; return (new_path, probe).

    First a stream-copy remux (adds duration and cues); if that still has no duration,
    re-encode to H.264/AAC MP4 (or AAC .m4a for audio). Files we own are replaced;
    the user's own files are never touched (the fixed copy goes to `media_dir`).
    """
    path = Path(path)
    suffix = path.suffix.lower() if path.suffix.lower() in (".webm", ".mkv", ".mka") else ".mkv"
    copy = ["-map", "0", "-c", "copy"]
    # The webm muxer refuses H.264 (Chrome can record it); plain matroska takes anything.
    attempts = [(suffix, copy + ["-f", "webm"])] if suffix == ".webm" else []
    attempts.append((suffix, copy + ["-f", "matroska"]))
    if has_video:
        attempts.append((".mp4", ["-map", "0:v:0", "-map", "0:a:0?", "-c:v", "libx264", "-preset", "veryfast",
                                  "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-f", "mp4"]))
    else:
        attempts.append((".m4a", ["-map", "0:a:0", "-c:a", "aac", "-b:a", "192k", "-f", "mp4"]))
    for ext, args in attempts:
        out = claim_path(media_dir, path.stem + ext)
        try:
            ffmpeg.run("ffmpeg", ["-v", "error", "-y", "-i", str(path), *args, str(out)], timeout=3600)
            fixed = probe(out)
        except (CommandError, ffmpeg.FFmpegError):
            out.unlink(missing_ok=True)
            continue
        if fixed["duration"]:
            if owned:
                if out.suffix == path.suffix:
                    os.replace(out, path)
                    out = path
                else:
                    path.unlink(missing_ok=True)
                fixed = probe(out)
            return out, fixed
        out.unlink(missing_ok=True)
    raise CommandError("invalid_params", f"'{path.name}' has no readable duration and could not be repaired; "
                                         "re-export it from the recording app and import again.")
