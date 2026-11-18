"""One composited frame as PNG: the export pipeline (graph.py) run for a single frame."""

import tempfile

from .. import ffmpeg
from ..core.errors import CommandError
from .fonts import FontRegistry
from .graph import build_graph

FRAME_TIMEOUT = 120  # s; a single frame normally takes about half a second


def render_frame(project, time, width=None, fonts=None):
    """PNG bytes of the frame at timeline `time` (seconds), `width` px wide (default project width).

    The range is one frame long, so every animated value is a constant at `time`.
    Raises CommandError for missing media files, when FFmpeg is unavailable, or when it fails.
    """
    width = int(width or project["width"])
    with tempfile.TemporaryDirectory(prefix="clipwright-frame-") as tmp:
        argv = build_graph(project, time, time + 1 / project["fps"], width, project["fps"], False, tmp,
                           fonts=fonts or FontRegistry(), out_filter="format=rgb24")
        try:
            return ffmpeg.run_argv(argv + ["-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "pipe:1"],
                                   timeout=FRAME_TIMEOUT)
        except ffmpeg.FFmpegError as err:
            raise CommandError("internal", f"Rendering the frame at {time:g}s failed: {err.message}") from None
