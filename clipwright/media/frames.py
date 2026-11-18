"""Still frames (thumbnails, filmstrip tiles) and audio peaks, computed with ffmpeg.

Blocking functions; callers use `asyncio.to_thread`.
"""

import math
import sys
from array import array
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

from .. import ffmpeg
from ..core.errors import CommandError

TILE_WORKERS = 6           # ffmpeg processes grabbing filmstrip tiles in parallel
WAVEFORM_RATE = 8000       # decode rate for peaks: 4 kHz bandwidth is plenty for a timeline waveform


def tile_width(asset, height):
    """Width matching the asset's display aspect at `height` (ARCHITECTURE.md 8.2)."""
    return max(1, round(height * asset["width"] / asset["height"]))


def clamp_time(asset, time):
    """Keep seeks inside the stream: the last frame starts about one frame before the end."""
    if asset["kind"] != "video" or not asset.get("duration"):
        return 0.0
    last = asset["duration"] - 1.0 / (asset.get("fps") or 30)
    return max(0.0, min(float(time), last))


def frame_number(asset, time):
    """Index of the frame shown at `time` (clamped), so thumbnail cache keys are bounded per asset."""
    return math.floor(clamp_time(asset, time) * (asset.get("fps") or 30) + 1e-6)


def _run(name, args, asset, timeout):
    """ffmpeg/ffprobe on an asset; a failure means the media is unreadable (invalid_params)."""
    try:
        return ffmpeg.run(name, args, timeout=timeout)
    except ffmpeg.FFmpegError as err:
        raise CommandError("invalid_params", f"Could not read '{asset['name']}': {err.message}") from None


def grab_frame(asset, time, width, height):
    """RGB PIL image of the frame at `time`, scaled to exactly width x height (rotation applied)."""
    seek = ["-ss", f"{time:.6f}"] if asset["kind"] == "video" and time > 0 else []
    attempts = [seek, ["-sseof", "-1"]] if seek else [seek]  # nothing at `time`: try the last second
    for attempt in attempts:
        data = _run("ffmpeg", ["-v", "error", *attempt, "-i", asset["path"], "-frames:v", "1", "-an",
                               "-vf", f"scale={width}:{height}:flags=bilinear,format=rgb24",
                               "-f", "rawvideo", "-"], asset, timeout=120)
        if len(data) >= width * height * 3:
            return Image.frombytes("RGB", (width, height), data[:width * height * 3])
    raise CommandError("invalid_params", f"Could not read a frame of '{asset['name']}' at {time:.2f}s.")


def save_jpeg(image, path):
    image.save(path, format="JPEG", quality=82)


def filmstrip(asset, height, count):
    """Horizontal sprite of `count` tiles; tile i shows (i + 0.5) * duration / count. Returns (image, tile_w).

    One seek per tile costs about half a keyframe interval of decoding each; one pass over
    the file costs the whole duration. Pick the cheaper (recordings with rare keyframes,
    or many tiles, take the single pass).
    """
    width = tile_width(asset, height)
    if count * keyframe_gap(asset) <= asset["duration"]:
        times = [clamp_time(asset, (i + 0.5) * asset["duration"] / count) for i in range(count)]
        with ThreadPoolExecutor(TILE_WORKERS) as pool:
            tiles = list(pool.map(lambda t: grab_frame(asset, t, width, height), times))
    else:
        tiles = tiles_in_one_pass(asset, count, width, height)
    sprite = Image.new("RGB", (width * count, height))
    for i, tile in enumerate(tiles):
        sprite.paste(tile, (i * width, 0))
    return sprite, width


def keyframe_gap(asset, window=20.0):
    """Longest keyframe interval seen in the first `window` seconds (reads packet flags, decodes nothing)."""
    out = _run("ffprobe", ["-v", "error", "-select_streams", "v:0", "-read_intervals", f"%+{window:g}",
                           "-show_entries", "packet=pts_time,flags", "-of", "csv=p=0", asset["path"]],
               asset, timeout=60).decode("ascii", "replace")
    keys = []
    for line in out.splitlines():
        pts, _, flags = line.partition(",")
        if "K" in flags and pts not in ("", "N/A"):
            keys.append(float(pts))
    span = min(window, asset["duration"])
    if not keys:
        return span
    keys.sort()
    return max([b - a for a, b in zip(keys, keys[1:])] + [span - keys[-1]])


def tiles_in_one_pass(asset, count, width, height):
    """Decode the file once, keeping the frames at (i + 0.5) * duration / count."""
    # fps rounds to the nearest tick, so output frame k is the last frame before (k + 0.5) * step.
    vf = f"fps=fps={count / asset['duration']:.9f},scale={width}:{height}:flags=bilinear,format=rgb24"
    data = _run("ffmpeg", ["-v", "error", "-i", asset["path"], "-an", "-vf", vf, "-frames:v", str(count),
                           "-f", "rawvideo", "-"], asset, timeout=3600)
    size = width * height * 3
    tiles = [Image.frombytes("RGB", (width, height), data[i:i + size]) for i in range(0, len(data) - size + 1, size)]
    if not tiles:
        raise CommandError("invalid_params", f"Could not read frames of '{asset['name']}'.")
    return tiles + tiles[-1:] * (count - len(tiles))


def peaks(asset, per_second):
    """Max |sample| of the mono mix per bucket, 0..1 with 3 decimals, ceil(duration * per_second) values.

    ffmpeg decodes to low-rate mono s16; the bucket size divides the decode rate exactly,
    and each bucket's max/min run in C over an `array` slice, so a 1-hour file takes seconds.
    """
    bucket = max(1, math.ceil(WAVEFORM_RATE / per_second))
    proc = ffmpeg.popen("ffmpeg", ["-v", "error", "-i", asset["path"], "-map", "0:a:0", "-vn", "-ac", "1",
                                   "-ar", str(bucket * per_second), "-f", "s16le", "-c:a", "pcm_s16le", "-"],
                        stdout=ffmpeg.PIPE, stderr=ffmpeg.DEVNULL)
    out, pending = [], b""
    step = bucket * 2
    with proc:
        while True:
            chunk = proc.stdout.read(1 << 20)
            if chunk:
                pending += chunk
            usable = len(pending) if not chunk else len(pending) - len(pending) % step
            usable -= usable % 2
            samples = array("h", pending[:usable])
            pending = pending[usable:]
            if sys.byteorder == "big":
                samples.byteswap()
            for i in range(0, len(samples), bucket):
                part = samples[i:i + bucket]
                out.append(max(max(part), -min(part)))
            if not chunk:
                break
    if proc.returncode != 0 and not out:
        raise CommandError("invalid_params", f"Could not decode the audio of '{asset['name']}'.")
    count = math.ceil(asset["duration"] * per_second - 1e-9) if asset.get("duration") else len(out)
    out = (out + [0] * count)[:count]
    return [round(min(1.0, v / 32768), 3) for v in out]
