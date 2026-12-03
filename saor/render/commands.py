"""Render, export and font commands (ARCHITECTURE 7 "Render" and "Fonts").

Descriptions are written for an AI agent: they become the MCP tool documentation.
"""

import asyncio
import copy

from ..core.registry import command, image_result
from ..core.schema import array, boolean, ident, integer, num, obj, ref, seconds, string
from .frame import render_frame as render_png
from .graph import output_spec
from .levels import audio_levels


@command(
    "render_frame", category="render",
    summary="Render the composited frame at a timeline time and return it as a PNG image.",
    description="""
This is how you SEE the edit: the image is produced by the same FFmpeg pipeline as
export_video, so it shows exactly what the exported video will contain at that time
(every track, transition, keyframe, effect and text clip). Use it after edits to check
layout, framing and text. `width` sets the image width in pixels (default 960, enough
to judge composition and read titles); the height follows the project aspect ratio,
rounded to an even number. Times past the end of the timeline show the background
colour. Typically takes about half a second. Fails with invalid_state if a media file
used at that time is missing on disk.""",
    params=obj({
        "time": seconds("Timeline time in seconds."),
        "width": integer("Image width in pixels (16..3840); height keeps the project aspect.", 16, 3840, default=960),
    }, required=["time"]),
)
async def render_frame(ctx, p):
    project = ctx.project
    png = await asyncio.to_thread(render_png, project, p["time"], p["width"], ctx.services.fonts)
    height = output_spec(project, 0, 1, p["width"], project["fps"])["h"]
    return image_result(png, time=p["time"], width=p["width"], height=height)


@command(
    "get_audio_levels", category="render",
    summary="Measure the mixed sound over a time range: peak and RMS level in dBFS per time window.",
    description="""
This is how you HEAR the edit: the same FFmpeg mix as export_video (volume, audio fades,
speed, muted clips and tracks applied). `levels` has one [time, peak, rms] row per
window; time = timeline seconds at the window's start; levels in dBFS (0 = full scale,
-100 = silence). A volume ratio r moves a level by 20*log10(r) dB: 0.5 = -6 dB, 0.15
against 0.6 = -12 dB. A fade is a ramp down to -100. trackIds/clipIds measure only
those (e.g. the music without the speech). At most 200 rows: a longer range widens
`window` (the result gives the one used). `warnings` flags peaks above 0 (clipping).""",
    params=obj({
        "start": seconds("Range start, timeline seconds.", default=0),
        "end": seconds("Range end, timeline seconds (default: end of the timeline)."),
        "window": num("Seconds per row (default 0.5).", 0.01),
        "trackIds": array(ref(None), None),
        "clipIds": array(ref(None), None),
    }),
    activity=lambda p, r: f"Measured the sound of {r['start']:g}-{r['end']:g}s ({len(r['levels'])} rows)",
)
async def get_audio_levels(ctx, p):
    project = copy.deepcopy(ctx.project)   # a snapshot: an edit during the measurement must not change it part-way
    return await asyncio.to_thread(audio_levels, project, p["start"], p.get("end"), p.get("window"),
                                   p.get("trackIds"), p.get("clipIds"))


@command(
    "export_video", category="render",
    summary="Start exporting the timeline (or a time range) to an MP4, WebM or GIF file; returns a job id.",
    description="""
Runs in the background: poll get_export_status with the returned jobId until its status
is "done" (the file is at outputPath) or "failed" (job.error has FFmpeg's message). The
project is snapshotted when the export starts, so you may keep editing. mp4 = H.264 +
AAC (best compatibility), webm = VP9 + Opus, gif has no audio. Height follows the
aspect ratio. A start at or past the end of the timeline -> invalid_state; an end past
it is cut to it, with a warning. outputPath is optional: without it the file goes to
the workspace's exports folder; an existing file is never overwritten. Empty timeline
or a missing media file -> invalid_state; an encoder this FFmpeg lacks -> unsupported.""",
    params=obj({
        "format": string("Container/codec family.", enum=["mp4", "webm", "gif"], default="mp4"),
        "width": integer("Output width in pixels (default: project width).", 16, 7680),
        "fps": num("Frames per second (default: project fps; GIF default 15, max 30).", 1, 120),
        "quality": string("Encoder quality preset (higher = bigger file).", enum=["high", "medium", "low"],
                          default="high"),
        "start": seconds("Range start, timeline seconds.", default=0),
        "end": seconds("Range end, timeline seconds (default: end of the timeline)."),
        "outputPath": string("Absolute path of the output file; the format's extension is added if missing.",
                             min_length=1),
        "includeAudio": boolean("Include the mixed audio track (ignored for GIF).", default=True),
    }),
    read_only=False,
    activity=lambda p, r: f"Export {r.get('jobId')} ({p.get('format', 'mp4')}) -> {r.get('outputPath')}",
)
async def export_video(ctx, p):
    job, warnings = await ctx.services.exporter.start(ctx.project, p)
    result = {"jobId": job["id"], "outputPath": job["outputPath"], "job": job}
    if warnings:
        result["warnings"] = warnings
    return result


@command(
    "get_export_status", category="render",
    summary="Get an export job's status, progress (0..1), output path and error.",
    description="status is queued, running, done, failed or cancelled. Poll every second or two while running.",
    params=obj({"jobId": ident("Export job id returned by export_video.")}, required=["jobId"]),
)
def get_export_status(ctx, p):
    return {"job": ctx.services.exporter.status(p["jobId"])}


@command(
    "cancel_export", category="render",
    summary="Cancel a queued or running export and delete its partial file.",
    description="Fails with invalid_state if the export already finished.",
    params=obj({"jobId": ident("Export job id returned by export_video.")}, required=["jobId"]),
    read_only=False,
)
def cancel_export(ctx, p):
    return {"job": ctx.services.exporter.cancel(p["jobId"])}


@command(
    "list_exports", category="render",
    summary="List the export jobs of this server session, newest first.",
    params=obj({}),
)
def list_exports(ctx, p):
    return {"jobs": ctx.services.exporter.list()}


@command(
    "list_fonts", category="fonts",
    summary="List the font families available for text clips, with their weights and italic styles.",
    description="""
Use one of these family names as text.fontFamily (case-insensitive). Unknown families
fall back to Inter. Any fontWeight 100..900 is accepted: the nearest available weight of
the family is used (ties go to the heavier one), and italic uses a true italic file when
the family has one.""",
    params=obj({}),
)
def list_fonts(ctx, p):
    return {"fonts": [{"family": f["family"], "styles": [{"weight": s["weight"], "italic": s["italic"]}
                                                          for s in f["styles"]]}
                      for f in ctx.services.fonts.list()]}
