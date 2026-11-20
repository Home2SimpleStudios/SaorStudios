"""HTML -> pictures: the work behind import_html.

`render(job, media_dir, fonts)` opens the job's page in a headless browser
(browser.py) and writes one of three things into `media_dir`:

    a still    one PNG of the whole page
    layers     one PNG per element matching a CSS selector, cut down to what it draws
    a video    the page stepped frame by frame, encoded by FFmpeg

Time is stepped, never played. The browser's animation clock is stopped before
the page loads, and html_page.js moves the page to each frame's time, so frame n
of a video always shows page time start + n/fps, however long a frame takes to
draw. That is also why a long animation can be rendered in pieces.
"""

import asyncio
import io
import json
import tempfile
from fractions import Fraction
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image

from .. import ffmpeg
from ..core import timing
from ..core.errors import CommandError
from . import browser
from .files import claim_path, is_url

MAX_FRAMES = 900      # per call; longer animations are rendered in pieces (job["start"])
MAX_LAYERS = 50
LOAD_TIMEOUT = 30     # s for the page's load event
DEADLINE = 900        # s for a whole job
PAGE_SCRIPT = Path(__file__).with_name("html_page.js").read_text(encoding="utf-8")
BT709 = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
TO_BT709 = "scale=out_color_matrix=bt709:out_range=tv"
# transparent? -> (file suffix, encoder, FFmpeg output arguments)
VIDEO = {
    False: (".mp4", "libx264", ["-vf", f"{TO_BT709},format=yuv420p", "-c:v", "libx264", "-preset", "medium",
                                "-crf", "16", *BT709, "-movflags", "+faststart"]),
    True: (".webm", "libvpx-vp9", ["-vf", f"{TO_BT709},format=yuva420p", "-c:v", "libvpx-vp9", "-b:v", "0",
                                   "-crf", "20", "-deadline", "good", "-cpu-used", "4", "-row-mt", "1",
                                   "-auto-alt-ref", "0", *BT709]),
}


def default_name(job):
    """A name for the result when the caller gave none: the file's or the site's."""
    if job.get("html") is not None:
        return "html"
    parts = urlsplit(job["source"]) if is_url(job["source"]) else None
    return Path(parts.path if parts else job["source"]).stem or (parts.hostname if parts else None) or "html"


def frame_count(job):
    return timing.frame_count(job["duration"], float(_rate(job)))


def _rate(job):
    return Fraction(job["fps"]).limit_denominator(1001)


async def render(job, media_dir, fonts):
    """Draw the job. Returns [{"path", "name", "box"}], `box` = (left, top, width, height) on the
    page in CSS px. Files written before a failure are removed."""
    video, written = job.get("duration") is not None, []
    if video:
        await asyncio.to_thread(ffmpeg.require_encoders, [VIDEO[job["transparent"]][1]],
                                "transparent video" if job["transparent"] else "video")
    try:
        with tempfile.TemporaryDirectory(prefix="clipwright-html-") as scratch:
            url = _page_url(job, scratch)
            opened = browser.open_page(job["width"], job["height"], job["pixelRatio"],
                                       transparent=not video or job["transparent"])
            async with opened as page:
                return await asyncio.wait_for(_draw(page, url, job, media_dir, fonts, written), DEADLINE)
    except BaseException as err:
        for path in written:
            ffmpeg.remove_output(path)
        if isinstance(err, asyncio.TimeoutError):
            raise CommandError("invalid_params", f"Drawing the page did not finish within {DEADLINE} s. Render a "
                                                 "shorter piece (start, duration) or a simpler page.") from None
        raise


def _page_url(job, scratch):
    """The URL to open. Inline markup goes to a file first, so it may refer to local files."""
    if job.get("html") is not None:
        markup = job["html"]
        if not markup.lstrip().lower().startswith("<!doctype"):
            markup = "<!doctype html>" + markup          # a fragment must not land in quirks mode
        page = Path(scratch) / "page.html"
        page.write_text(markup, encoding="utf-8-sig")    # the byte-order mark settles the encoding
        return page.as_uri()
    source = job["source"]
    if is_url(source):
        return source
    path = Path(source)
    if not path.is_absolute():
        raise CommandError("invalid_params", f"source: '{source}' is not an absolute path or an http(s) URL.")
    if not path.is_file():
        raise CommandError("invalid_params", f"source: file not found: '{source}'.")
    return path.resolve().as_uri()


async def _draw(page, url, job, media_dir, fonts, written):
    await _load(page, url, job, fonts)
    if job.get("duration") is not None:
        return [await _video(page, job, media_dir, written)]
    await page.evaluate(f"__clipwright.seek({job['start']!r})")
    if job.get("layers"):
        return await _layers(page, job, media_dir, written)
    path = await _save(await page.screenshot(), media_dir, f"{job['name']}.png", written)
    return [{"path": path, "name": job["name"], "box": (0, 0, job["width"], job["height"])}]


async def _load(page, url, job, fonts):
    """Open the page with its animation clock stopped and wait until it can be drawn."""
    what = "the html" if job.get("html") is not None else job["source"]
    if url.startswith("file:"):
        await page.send("Page.addScriptToEvaluateOnNewDocument", source=_font_script(fonts))
    await page.send("Animation.enable")
    await page.send("Animation.setPlaybackRate", playbackRate=0)   # nothing moves until seek() moves it
    loaded = page.event("Page.loadEventFired")
    failure = (await page.send("Page.navigate", url=url)).get("errorText")
    if failure:
        raise CommandError("invalid_params", f"Could not open {what}: {failure}.")
    try:
        await asyncio.wait_for(loaded, LOAD_TIMEOUT)
    except asyncio.TimeoutError:
        raise CommandError("invalid_params", f"{what} was still loading after {LOAD_TIMEOUT} s (a resource that "
                                             "never arrives?).") from None
    await page.evaluate(PAGE_SCRIPT)
    await page.evaluate("__clipwright.ready()")


def _font_script(fonts):
    """JavaScript that offers Clipwright's bundled fonts to a local page under their family names."""
    faces = [[family["family"], (fonts.directory / style["file"]).as_uri(), str(style["weight"]),
              "italic" if style["italic"] else "normal"]
             for family in fonts.list() for style in family["styles"]]
    return (f"for (const [family, url, weight, style] of {json.dumps(faces)}) "
            'document.fonts.add(new FontFace(family, `url("${url}")`, { weight, style }));')


async def _layers(page, job, media_dir, written):
    selector = job["layers"]
    names = await page.evaluate(f"__clipwright.findLayers({json.dumps(selector)})")
    if names is None:
        raise CommandError("invalid_params", f"layers: '{selector}' is not a valid CSS selector.")
    if not 0 < len(names) <= MAX_LAYERS:
        raise CommandError("invalid_params", f"layers: '{selector}' matches {len(names)} element(s) on the page; "
                                             f"it must match 1 to {MAX_LAYERS}.")
    drawn = []
    for index, name in enumerate(names):
        await page.evaluate(f"__clipwright.solo({index})")
        picture, box = await asyncio.to_thread(_trim, await page.screenshot(), job["pixelRatio"])
        if picture is None:
            raise CommandError("invalid_params", f"Layer '{name}' draws nothing at {job['start']:g} s: it is "
                                                 "hidden, fully transparent or outside the page. Show it, pick "
                                                 "another start, or leave it out of the selector.")
        path = await _save(picture, media_dir, f"{job['name']}-{name}.png", written)
        drawn.append({"path": path, "name": name, "box": box})
    return drawn


def _trim(png, pixel_ratio):
    """Cut a screenshot down to its pixels that are not fully transparent.
    Returns (PNG bytes, box on the page in CSS px), or (None, None) for an empty picture."""
    image = Image.open(io.BytesIO(png)).convert("RGBA")
    bounds = image.getchannel("A").getbbox()
    if bounds is None:
        return None, None
    left, top, right, bottom = bounds
    out = io.BytesIO()
    image.crop(bounds).save(out, format="PNG")
    return out.getvalue(), tuple(v / pixel_ratio for v in (left, top, right - left, bottom - top))


async def _save(data, media_dir, file_name, written):
    path = await asyncio.to_thread(claim_path, media_dir, file_name)
    written.append(path)
    await asyncio.to_thread(path.write_bytes, data)
    return path


async def _video(page, job, media_dir, written):
    """Step the page through the frames and pipe the screenshots into FFmpeg."""
    suffix, _, output = VIDEO[job["transparent"]]
    rate = _rate(job)
    path = await asyncio.to_thread(claim_path, media_dir, job["name"] + suffix)
    written.append(path)
    with tempfile.TemporaryFile() as log:
        encoder = ffmpeg.popen("ffmpeg", ["-v", "error", "-y", "-f", "image2pipe", "-framerate",
                                          f"{rate.numerator}/{rate.denominator}", "-c:v", "png", "-i", "-",
                                          *output, "-g", round(rate), path],
                               stdin=ffmpeg.PIPE, stdout=ffmpeg.DEVNULL, stderr=log)
        try:
            for n in range(frame_count(job)):
                await page.evaluate(f"__clipwright.seek({job['start'] + float(n / rate)!r})")
                await asyncio.to_thread(encoder.stdin.write, await page.screenshot())
            await asyncio.to_thread(encoder.stdin.close)
            await asyncio.to_thread(encoder.wait)
        except OSError:
            pass                       # FFmpeg closed its input: it failed, and says why below
        finally:
            if encoder.poll() is None:
                ffmpeg.kill(encoder)
                encoder.wait()
        if encoder.returncode != 0:
            log.seek(0)
            raise CommandError("internal", "FFmpeg could not encode the page's frames: "
                                           + (ffmpeg.stderr_tail(log.read(), 3) or f"exit code {encoder.returncode}"))
    return {"path": path, "name": job["name"], "box": (0, 0, job["width"], job["height"])}
