"""Sound levels of the mixed timeline (get_audio_levels): peak and RMS per time window, in dBFS.

The mix is graph.build_audio_graph: the same clip chains (volume, fades, speed,
muted clips and tracks) and the same amix as export_video, read from the same
media files. FFmpeg's `astats` measures each block of samples and prints two
numbers per block; the samples themselves never reach Python.

Windows of up to 1 s are one block each. Longer windows are whole seconds,
measured as 1 s blocks and combined here: the peak is the largest block peak,
the RMS is the root of the sample-weighted mean square.
"""

import math
import re
import tempfile

from .. import ffmpeg
from ..core import timing
from ..core.errors import CommandError
from ..core.model import find_asset, find_clip, find_track
from .graph import SAMPLE_RATE, build_audio_graph

MAX_ROWS = 200
DEFAULT_WINDOW = 0.5      # s
MIN_RANGE = 0.01          # s, the shortest window
BLOCK = 1.0               # s; longer windows are whole seconds made of 1 s blocks
FLOOR_DB = -100.0         # digital silence (-inf) is reported as this
LEVELS_TIMEOUT = 600      # s; a one-hour timeline takes about 10 s
COLUMNS = ["time", "peak", "rms"]
ASTATS = "astats=metadata=1:reset=1:measure_perchannel=none:measure_overall=Peak_level+RMS_level"
_ROW = re.compile(r"Overall\.Peak_level=(\S+)\s+\S*?Overall\.RMS_level=(\S+)")


def audio_levels(project, start=0.0, end=None, window=None, track_ids=None, clip_ids=None):
    """The get_audio_levels result for `project` (a snapshot: this runs in a worker thread)."""
    duration = timing.project_duration(project)
    if duration <= 0:
        raise CommandError("invalid_state", "The timeline is empty; add clips before measuring its sound.")
    if start >= duration - timing.EPS:
        raise CommandError("invalid_state", f"Nothing to measure: start {start:g}s is at or after the end of the "
                                            f"timeline ({duration:g}s long).")
    warnings = []
    end = duration if end is None else end
    if end > duration + timing.EPS:
        warnings.append(f"end {end:g}s is past the end of the timeline ({duration:g}s long); "
                        f"measured to {duration:g}s")
        end = duration
    if end - start < MIN_RANGE - timing.EPS:
        raise CommandError("invalid_params", f"end must be at least {MIN_RANGE:g}s after start "
                                             f"(got start {start:g}, end {end:g}).")
    keep = _selection(project, track_ids, clip_ids)
    size, widened = choose_window(end - start, window)
    if widened:
        warnings.append(f"window {window:g}s would give {math.ceil((end - start) / window - 1e-9)} rows; "
                        f"widened to {size:g}s (at most {MAX_ROWS} rows)")
    rows, sounding = measure(project, start, end, size, keep)
    warnings += _silent_selection(project, track_ids, clip_ids, sounding, start, end)
    loud = [row for row in rows if row[1] > 0]
    if loud:
        worst = max(loud, key=lambda row: row[1])
        warnings.append(f"peak above 0 dBFS in {len(loud)} window(s), loudest {worst[1]:+.1f} dBFS at {worst[0]:g}s: "
                        "the export clips there; lower a volume")
    result = {"start": start, "end": end, "window": size, "columns": COLUMNS, "levels": rows}
    if warnings:
        result["warnings"] = warnings
    return result


def choose_window(length, wanted):
    """(window, widened): the requested window (default 0.5 s) on the measuring grid
    (whole samples up to 1 s, whole seconds above), or, when that gives more than
    MAX_ROWS rows, the smallest 1-2-5 step (... 0.5, 1, 2, 5, 10, 20 ... s) that fits.
    `widened` is True only when the caller asked for a window that had to grow."""
    size = DEFAULT_WINDOW if wanted is None else wanted
    size = float(max(1, round(size))) if size > BLOCK else max(1, round(size * SAMPLE_RATE)) / SAMPLE_RATE
    if length / size <= MAX_ROWS + 1e-9:
        return size, False
    need = length / MAX_ROWS
    exponent = math.floor(math.log10(need))
    size = min(m * 10.0 ** e for e in (exponent, exponent + 1) for m in (1, 2, 5) if m * 10.0 ** e >= need - 1e-9)
    size = float(round(size)) if size > BLOCK else round(size * SAMPLE_RATE) / SAMPLE_RATE
    return size, wanted is not None


def measure(project, start, end, size, keep=None):
    """([[time, peak, rms], ...], ids of the clips that sounded) for [start, end) in windows of `size` s."""
    per = int(size) if size > BLOCK else 1                  # blocks per window
    block = round(size / per * SAMPLE_RATE)
    probe = f"asetnsamples=n={block}:p=0,{ASTATS},ametadata=mode=print:file=-"
    with tempfile.TemporaryDirectory(prefix="saor-levels-") as tmp:
        argv, sounding = build_audio_graph(project, start, end, tmp, keep, out_filter=probe)
        try:
            text = ffmpeg.run_argv(argv + ["-f", "null", "-"], timeout=LEVELS_TIMEOUT)
        except ffmpeg.FFmpegError as err:
            raise CommandError("internal", f"Measuring the sound of {start:g}-{end:g}s failed: {err.message}") from None
    total = timing.frame_count(end - start, SAMPLE_RATE)
    blocks = [(_number(p), _number(r)) for p, r in _ROW.findall(text.decode("ascii", "replace"))]
    blocks = blocks[:math.ceil(total / block)]              # never weigh a block past the range end
    sizes = [min(block, total - i * block) for i in range(len(blocks))]
    rows = []
    for first in range(0, len(blocks), per):
        group, weights = blocks[first:first + per], sizes[first:first + per]
        mean_square = sum(10 ** (r / 10) * n for (_, r), n in zip(group, weights) if r > -math.inf) / sum(weights)
        rms = 10 * math.log10(mean_square) if mean_square > 0 else -math.inf
        rows.append([round(start + first * block / SAMPLE_RATE, 3), _db(max(p for p, _ in group)), _db(rms)])
    return rows, sounding


def _number(text):
    value = float(text)          # astats prints -inf for digital silence
    return -math.inf if math.isnan(value) else value


def _db(value):
    return round(max(FLOOR_DB, value), 1) + 0.0     # + 0.0: no "-0.0"


def _selection(project, track_ids, clip_ids):
    """keep(track, clip) for build_audio_graph, or None for everything. Unknown ids -> not_found."""
    if not track_ids and not clip_ids:
        return None
    tracks = {find_track(project, t)["id"] for t in track_ids or ()}
    clips = {find_clip(project, c)[1]["id"] for c in clip_ids or ()}
    return lambda track, clip: track["id"] in tracks or clip["id"] in clips


def _silent_selection(project, track_ids, clip_ids, sounding, start, end):
    """Warnings for requested tracks and clips that added no sound to the measured range."""
    warnings = []
    for track_id in track_ids or ():
        track = find_track(project, track_id)
        if not any(clip["id"] in sounding for clip in track["clips"]):
            why = "it is muted" if track["muted"] else f"none of its clips sounds in {start:g}-{end:g}s"
            warnings.append(f"track '{track_id}' is silent here: {why}")
    for clip_id in clip_ids or ():
        if clip_id not in sounding:
            warnings.append(f"clip '{clip_id}' is silent here: {_why_silent(project, clip_id, start, end)}")
    return warnings


def _why_silent(project, clip_id, start, end):
    track, clip = find_clip(project, clip_id)
    if clip["type"] not in ("video", "audio"):
        return f"it is a {clip['type']} clip"
    if clip["muted"]:
        return "it is muted"
    if track["muted"]:
        return f"its track '{track['id']}' is muted"
    if not find_asset(project, clip["assetId"]).get("hasAudio"):
        return "its media has no audio"
    return f"it does not play in {start:g}-{end:g}s"
