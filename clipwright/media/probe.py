"""ffprobe -> asset fields (ARCHITECTURE.md 4.3).

`probe(path)` is blocking; callers on the event loop use `asyncio.to_thread(probe, path)`.
"""

import json
import re
from pathlib import Path

from ..core.errors import CommandError
from .. import ffmpeg

# Demuxers that hold exactly one picture (ffprobe reports no frame count for them).
IMAGE_FORMATS = ("image2", "png_pipe", "jpeg_pipe", "webp_pipe", "bmp_pipe", "tiff_pipe", "gif_pipe",
                 "heif", "avif", "psd_pipe", "qoi_pipe", "pgm_pipe", "ppm_pipe", "dpx_pipe", "exr_pipe")


ALPHA_FORMATS = re.compile(r"yuva|gbrap|rgba|bgra|argb|abgr|ya\d|pal8")   # pix_fmt names with an alpha channel


def probe(path):
    """Return {kind, path, duration, width, height, fps, hasVideo, hasAudio, hasAlpha, channels, size, codecs}."""
    path = Path(path)
    if not path.exists():
        raise CommandError("invalid_params", f"File not found: '{path}'. Give an absolute path to an existing "
                                             "media file (video, audio or image) or an http(s) URL.")
    if not path.is_file():
        raise CommandError("invalid_params", f"'{path}' is a folder, not a media file.")
    try:
        out = ffmpeg.run("ffprobe", ["-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                         timeout=60)
    except ffmpeg.FFmpegError as err:
        raise CommandError("invalid_params", f"'{path.name}' is not readable media ({err.message}). Supported: "
                                             "common video, audio and image files (mp4, mov, webm, mkv, mp3, "
                                             "wav, m4a, png, jpg, gif, webp...).") from None
    return describe(json.loads(out or b"{}"), path)


def describe(info, path):
    """Pure part of probe: ffprobe JSON -> asset fields."""
    fmt = info.get("format", {})
    streams = info.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)  # skip mp3 cover art
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if video is None and audio is None:
        raise CommandError("invalid_params", f"'{path.name}' has no video or audio stream.")

    kind = "audio"
    if video is not None:
        kind = "video" if _frame_count(video, fmt) > 1 else "image"
    duration = None
    if kind != "image":
        duration = _number(fmt.get("duration")) or _number((video or audio).get("duration"))
    width = height = None
    if video is not None:
        width, height = display_size(video)
    return {
        "kind": kind,
        "path": path.resolve().as_posix(),
        "duration": round(duration, 6) if duration else None,
        "width": width, "height": height,
        "fps": _fps(video) if kind == "video" else None,
        "hasVideo": video is not None,
        "hasAudio": audio is not None,
        "hasAlpha": video is not None and has_alpha(video),
        "channels": int(audio["channels"]) if audio and audio.get("channels") else None,
        "size": path.stat().st_size,
        "codecs": {"video": video and video.get("codec_name"), "audio": audio and audio.get("codec_name")},
    }


def has_alpha(stream):
    """True if the pictures carry transparency. WebM keeps its alpha plane beside the
    colour planes and only says so in a tag; every other format shows it in the pixel format."""
    tags = {key.lower(): value for key, value in stream.get("tags", {}).items()}
    return tags.get("alpha_mode") == "1" or bool(ALPHA_FORMATS.match(stream.get("pix_fmt") or ""))


def display_size(stream):
    """Width/height as shown: sample aspect ratio applied, swapped for 90/270 degree rotation."""
    width, height = int(stream.get("width") or 0), int(stream.get("height") or 0)
    sar = _ratio(stream.get("sample_aspect_ratio"))
    if sar and abs(sar - 1) > 1e-3:
        width = max(1, round(width * sar))
    if round(abs(rotation_of(stream))) % 180 == 90:
        width, height = height, width
    return (width or None), (height or None)


def rotation_of(stream):
    for item in stream.get("side_data_list", []):
        if "rotation" in item:
            return _number(item["rotation"]) or 0.0
    return _number(stream.get("tags", {}).get("rotate")) or 0.0


def _frame_count(video, fmt):
    """Frames in the stream; a guess where ffprobe does not say (live WebM has no count or duration)."""
    frames = _number(video.get("nb_frames"))
    if frames:
        return frames
    if fmt.get("format_name") in IMAGE_FORMATS:
        return 1
    duration = _number(video.get("duration")) or _number(fmt.get("duration"))
    fps = _fps(video)
    if duration and fps:
        return max(1, round(duration * fps))
    return 2  # a container we cannot count: treat as moving video


def _fps(stream):
    fps = _ratio(stream.get("avg_frame_rate")) or _ratio(stream.get("r_frame_rate"))
    return round(fps, 3) if fps and fps < 1000 else None


def _ratio(text):
    try:
        num, den = str(text).split(":" if ":" in str(text) else "/")
        return float(num) / float(den) if float(den) else None
    except (ValueError, TypeError):
        return None


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and number not in (float("inf"), float("-inf")) else None
