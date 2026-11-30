"""Render, export and font commands (ARCHITECTURE 7 "Render" and "Fonts").

Descriptions are written for an AI agent: they become the MCP tool documentation.
"""

import asyncio

from ..core.registry import command, image_result
from ..core.schema import boolean, ident, integer, num, obj, string
from .frame import render_frame as render_png
from .graph import output_spec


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
        "time": num("Timeline time in seconds.", 0, 1e6),
        "width": integer("Image width in pixels (16..3840); height keeps the project aspect.", 16, 3840, default=960),
    }, required=["time"]),
)
async def render_frame(ctx, p):
    project = ctx.project
    png = await asyncio.to_thread(render_png, project, p["time"], p["width"], ctx.services.fonts)
    height = output_spec(project, 0, 1, p["width"], project["fps"])["h"]
    return image_result(png, time=p["time"], width=p["width"], height=height)


@command(
    "export_video", category="render",
    summary="Start exporting the timeline (or a time range) to an MP4, WebM or GIF file; returns a job id.",
    description="""
Runs in the background: poll get_export_status with the returned jobId until its status
is "done" (then the file is at outputPath, also downloadable from job.downloadUrl), or
"failed" (job.error has FFmpeg's message). The project is snapshotted when the export
starts, so you may keep editing. Formats: mp4 = H.264 + AAC (best compatibility), webm =
VP9 + Opus, gif = animated GIF without audio (default 15 fps, at most 30). Default width
is the project width (rounded down to even); height follows the aspect ratio. Default
range is the whole timeline (start=0, end=duration). Without outputPath the file goes to
the workspace's exports folder as <project name>-<date-time>.<ext>; an existing file is
never overwritten (a numeric suffix is added). Errors: empty timeline or empty range ->
invalid_state; a missing media file -> invalid_state naming the asset; an encoder this
FFmpeg lacks -> unsupported.""",
    params=obj({
        "format": string("Container/codec family.", enum=["mp4", "webm", "gif"], default="mp4"),
        "width": integer("Output width in pixels (default: project width).", 16, 7680),
        "fps": num("Frames per second (default: project fps; GIF default 15, max 30).", 1, 120),
        "quality": string("Encoder quality preset (higher = bigger file).", enum=["high", "medium", "low"],
                          default="high"),
        "start": num("Range start, timeline seconds.", 0, 1e6, default=0),
        "end": num("Range end, timeline seconds (default: end of the timeline).", 0, 1e6),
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
