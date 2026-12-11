"""Build the FFmpeg command that renders a project time range (ARCHITECTURE 5).

How a project becomes one filter graph
--------------------------------------
* A background-colour stream runs at the output frame rate; every visible clip is
  composited over it in track order with `overlay` (5.2).
* Each visual clip becomes one premultiplied RGBA layer stream on the output frame
  grid (frame n at range start + n/fps). Read one clip's chain top to bottom:
      timing (seek, speed, hold last frame) -> crop -> pre-scale -> flip -> colour
      effects -> opacity -> premultiply -> blur -> warp (x, y, scale, rotation) -> overlay
* Geometry is ONE `perspective` warp (sense=destination) whose four destination
  corners are the clip's rotated, scaled box. When the clip moves, the corners are
  FFmpeg expressions of the frame number built from the same keyframe/easing
  polynomials as timing.resolve_visual (expr.py); when it does not, plain numbers.
  A clip that never moves and is not rotated skips the warp: it was pre-scaled to its
  drawn size, so it is overlaid at its (rounded) position (upright_position).
* Opacity and blur radius cannot be expressions in FFmpeg, so when animated they are
  sampled with timing.resolve_visual at every output frame and sent with `sendcmd`.
* Audio: one chain per audible clip (seek, tempo, gain and fades, delay), summed by
  amix normalize=0 at 48 kHz stereo (5.11). build_audio_graph makes the same sound
  without the picture, for measuring it (levels.py).
Media paths only appear as `-i` inputs; the graph text goes to a file, so neither
Windows quoting nor the command-line length limit ever touch it.
"""

import functools
import math
import os
from fractions import Fraction
from pathlib import Path

from .. import ffmpeg
from ..core import timing
from ..core.errors import CommandError
from ..core.model import find_asset
from . import expr
from .expr import num
from .fonts import FontRegistry
from .shapes import rasterize_shape, rgba
from .text import layout as text_layout
from .text import rasterize_text

PREROLL = 1.0       # s of source decoded before a clip's first frame (covers long VFR frame gaps)
MAX_LAYER = 4096    # px per side of a clip's pre-scaled layer
MAX_SIGMA = 512.0   # blur sigma cap, layer px
SAMPLE_RATE = 48000
OVERLAY = "overlay=eof_action=pass:format=rgb:alpha=premultiplied"
GEOMETRY = ("x", "y", "scale", "rotation")
ALPHA_DECODERS = {"vp8": "libvpx", "vp9": "libvpx-vp9"}


def build_graph(project, start, end, width, fps, include_audio, tmpdir, fonts=None, out_filter="null"):
    """FFmpeg argv (without output options) rendering [start, end) at `width` px and `fps`.

    The result maps two streams: [vout] (after `out_filter`, e.g. a pixel format) and,
    with include_audio, [aout] (48 kHz stereo). Raster images and the graph file are
    written into `tmpdir`, which must live until FFmpeg has finished.
    """
    fonts = fonts or FontRegistry()
    out = output_spec(project, start, end, width, fps)
    if out["frames"] < 1:
        raise CommandError("invalid_state", f"The range {start:g}s-{end:g}s is shorter than one frame.")
    g = {"args": [], "chains": [], "inputs": 0}
    layers, sounds = [], []
    for track in project["tracks"]:
        for clip in track["clips"]:
            tag = len(layers) + len(sounds)
            na, nb = active_frames(clip, out)
            visual = clip["type"] in ("video", "image", "text", "shape") and not track["hidden"] and nb > na
            span = audio_span(clip, out) if include_audio and not track["muted"] else None
            if clip["type"] in ("text", "shape"):
                if visual:
                    layers.append(graphic_layer(g, project, clip, out, na, nb, tmpdir, fonts, tag))
                continue
            if not visual and span is None:
                continue
            asset, path = media_file(project, clip)
            if clip["type"] == "image":
                layers.append(image_layer(g, project, clip, asset, path, out, na, nb, tag))
                continue
            visual = visual and asset.get("hasVideo", True)
            span = span if asset.get("hasAudio") else None
            if not visual and span is None:
                continue
            idx, seek, length = media_input(g, clip, asset, path, out, na, span)
            if visual:
                layers.append(video_layer(g, idx, seek, length, project, clip, asset, out, na, nb, tag))
            if span:
                sounds.append(audio_chain(g, idx, seek, clip, asset, out, span, tag))

    composite(g, project, out, [layer for layer in layers if layer], out_filter)
    if include_audio:
        mix(g, sounds, out)
    graph_file = Path(tmpdir) / "graph.txt"
    graph_file.write_text(";\n".join(g["chains"]), encoding="utf-8")
    argv = ffmpeg.argv("ffmpeg", ["-y", "-loglevel", "error", *g["args"], *filter_script_args(graph_file),
                                  "-map", "[vout]"])
    return argv + (["-map", "[aout]"] if include_audio else [])


def build_audio_graph(project, start, end, tmpdir, keep=None, out_filter="anull"):
    """(FFmpeg argv without output options, ids of the clips that sound) for the sound of
    [start, end) alone: the clip chains and mix of build_graph, without the picture.

    `keep(track, clip)` limits which clips are mixed (default: all); muted tracks and
    clips and media without audio are left out exactly as in build_graph. The mix goes
    through `out_filter` and is mapped as [aout]. Used by levels.py (get_audio_levels).
    """
    out = output_spec(project, start, end, None, SAMPLE_RATE)   # one "frame" per sample
    g = {"args": [], "chains": [], "inputs": 0}
    sounds, sounding = [], []
    for track in project["tracks"]:
        for clip in track["clips"]:
            span = audio_span(clip, out) if not track["muted"] and (keep is None or keep(track, clip)) else None
            if span is None:
                continue
            asset, path = media_file(project, clip)
            if not asset.get("hasAudio"):
                continue
            # media_input seeks from the earlier of picture frame `na` and the sound's start; with
            # no picture, na = the end of the range, so the sound's start decides.
            idx, seek, _ = media_input(g, clip, asset, path, out, out["frames"], span)
            sounds.append(audio_chain(g, idx, seek, clip, asset, out, span, len(sounds)))
            sounding.append(clip["id"])
    mix(g, sounds, out, "[mix]")
    add_chain(g, "[mix]", [out_filter], "[aout]")
    graph_file = Path(tmpdir) / "graph.txt"
    graph_file.write_text(";\n".join(g["chains"]), encoding="utf-8")
    argv = ffmpeg.argv("ffmpeg", ["-y", "-loglevel", "error", *g["args"], *filter_script_args(graph_file),
                                  "-map", "[aout]"])
    return argv, sounding


# ------------------------------------------------------------------ helpers

def output_spec(project, start, end, width, fps):
    """Output geometry and frame grid. sx/sy = output px per project px (5.7 outputScale)."""
    ow = int(width or project["width"])
    oh = max(2, round(ow * project["height"] / project["width"] / 2) * 2)
    rate = Fraction(fps).limit_denominator(1001)
    return {"r0": float(start), "fps": rate, "frames": timing.frame_count(end - start, float(rate)),
            "w": ow, "h": oh, "sx": ow / project["width"], "sy": oh / project["height"]}


def frame_time(out, n):
    return out["r0"] + float(n / out["fps"])


def active_frames(clip, out):
    """(first, end) output frame indices at which the clip is active (timing.is_active)."""
    total, end = out["frames"], timing.clip_end(clip)
    na = min(total, max(0, math.floor((clip["start"] - out["r0"]) * out["fps"]) - 1))
    while na < total and not timing.is_active(clip, frame_time(out, na)) and frame_time(out, na) < end:
        na += 1
    if na >= total or not timing.is_active(clip, frame_time(out, na)):
        return 0, 0
    nb = max(na, min(total, math.floor((end - out["r0"]) * out["fps"]) - 1))
    while nb < total and timing.is_active(clip, frame_time(out, nb)):
        nb += 1
    return na, nb


def audio_span(clip, out):
    """(a, b) timeline seconds of an audible clip inside the range, or None (5.11)."""
    if clip["type"] not in ("video", "audio") or clip["muted"]:
        return None
    a = max(clip["start"], out["r0"])
    b = min(timing.clip_end(clip), frame_time(out, out["frames"]))
    return (a, b) if b - a > timing.EPS else None


def filter_script_args(path):
    """Read the filter graph from a file: `-/filter_complex` on FFmpeg 7+, the older flag before.

    Keeping the graph in a file avoids the ~32k Windows command-line limit and all
    shell quoting of the graph text.
    """
    flag = "-/filter_complex" if ffmpeg.version() >= (7, 0) else "-filter_complex_script"
    return [flag, str(path)]


def audio_channels(asset):
    """Channel count of the asset's audio: the probed `channels` field, or (projects imported
    before that field existed) a cached ffprobe of the file. 2 if unknown."""
    if asset.get("channels"):
        return asset["channels"]
    try:
        mtime = os.path.getmtime(asset["path"])
    except OSError:
        mtime = 0
    return _probe_channels(asset["path"], mtime)


@functools.lru_cache(maxsize=256)
def _probe_channels(path, mtime):
    try:
        out = ffmpeg.run("ffprobe", ["-v", "error", "-select_streams", "a:0", "-show_entries", "stream=channels",
                                     "-of", "csv=p=0", path], timeout=60)
    except (ffmpeg.FFmpegError, CommandError):
        return 2
    digits = out.decode("ascii", "replace").strip().split(",")[0]
    return int(digits) if digits.isdigit() else 2


def media_file(project, clip):
    asset = find_asset(project, clip["assetId"])
    path = Path(asset["path"])
    if not path.is_file():
        raise CommandError("invalid_state", f"The media file of asset '{asset['id']}' ({asset['name']}) is missing: "
                                            f"{asset['path']}. Put the file back, or remove the clips that use it.")
    return asset, path


def add_input(g, *args):
    g["args"] += [str(a) for a in args]
    g["inputs"] += 1
    return g["inputs"] - 1


def add_chain(g, src, filters, dst):
    g["chains"].append(f"{src}{','.join(filters)}{dst}")
    return dst


def sample_states(project, clip, out, na, nb):
    """timing.resolve_visual at every output frame the clip is visible."""
    return [timing.resolve_visual(clip, frame_time(out, n), project) for n in range(na, nb)]


def layer_scale(natural, crop, states, out):
    """Layer px per natural px: the largest drawn size in the range (sharp at its biggest), capped."""
    biggest = max(s["scale"] for s in states)
    if biggest <= 0 or max(s["opacity"] for s in states) <= 0:
        return None  # never visible
    cr = timing.crop_rect(natural, crop)
    return min(max(out["sx"], out["sy"]) * biggest, MAX_LAYER / max(cr["width"], cr["height"]))


def is_cropped(crop):
    return any(crop[k] > 0 for k in ("left", "top", "right", "bottom"))


# ------------------------------------------------------------- visual layers

def media_input(g, clip, asset, path, out, na, span):
    """Seek a video/audio file once for both streams. Returns (input index, seek, length read)."""
    t_first = min(frame_time(out, na), span[0]) if span else frame_time(out, na)
    t_last = min(frame_time(out, out["frames"]), timing.clip_end(clip))
    seek = max(0.0, timing.source_time(clip, t_first) - PREROLL)
    length = timing.source_time(clip, t_last) - seek + 0.5
    # FFmpeg's own VP8/VP9 decoders drop a WebM's transparency; the libvpx ones keep it.
    decoder = ALPHA_DECODERS.get((asset.get("codecs") or {}).get("video")) if asset.get("hasAlpha") else None
    return add_input(g, *(["-c:v", decoder] if decoder else []), "-ss", f"{seek:.6f}", "-t", f"{length:.6f}",
                     "-i", path), seek, length


def video_timing(clip, out, seek, length, na, nb):
    """Source frames -> exactly the output frames na..nb-1 (5.1).

    tpad first repeats the last decoded frame (holding it past the end of the source,
    even when the source ends before the first output frame). setpts then puts each
    frame at its timeline time (µs, relative to the range start) minus 1 µs, and fps
    with round=up shows at frame time T the last source frame with pts <= T + eps;
    before the first source frame, the first one is repeated.
    """
    speed = clip["speed"]
    offset_us = round((clip["start"] - out["r0"] + (seek - clip["trimStart"]) / speed) * 1e6) - 1
    fps = out["fps"]
    return [f"tpad=stop_mode=clone:stop_duration={length:.6f}", "settb=AVTB",
            f"setpts=PTS/{num(speed)}+({offset_us})",
            f"fps=fps={fps.numerator}/{fps.denominator}:start_time={float(na / fps):.9f}:round=up",
            f"trim=end_frame={nb - na}"]


def still_timing(out, na, nb):
    """One picture repeated on output frames na..nb-1."""
    fps = out["fps"]
    return ["loop=loop=-1:size=1", f"settb=expr={fps.denominator}/{fps.numerator}", f"setpts=N+{na}",
            f"trim=end_frame={nb - na}"]


def media_geometry(natural, crop, k):
    """Layer size and its mapping to natural-box coordinates for a cropped, pre-scaled source."""
    cr = timing.crop_rect(natural, crop)
    lw, lh = max(1, round(cr["width"] * k)), max(1, round(cr["height"] * k))
    return {"size": (lw, lh), "origin": (cr["left"], cr["top"]), "k": (lw / cr["width"], lh / cr["height"])}


def crop_and_scale(crop, layer):
    """Crop by fractions of the decoded frame (so the asset's probed size need not match exactly)."""
    filters = []
    if is_cropped(crop):
        fw, fh = 1 - crop["left"] - crop["right"], 1 - crop["top"] - crop["bottom"]
        filters.append(f"crop=w='iw*{num(fw)}':h='ih*{num(fh)}':x='iw*{num(crop['left'])}':"
                       f"y='ih*{num(crop['top'])}':exact=1")
    return filters + [f"scale={layer['size'][0]}:{layer['size'][1]}:flags=lanczos", "format=rgba"]


def mirror(clip, natural, layer):
    """flipX (5.7 step 3b): `hflip`, with the layer origin moved so the picture mirrors about
    the vertical centre line of the crop rect. The visible rect (`box`) does not move; for
    text, ink outside the box (shadow, stroke) goes to the other side."""
    if not clip.get("flipX"):
        return []
    cr = timing.crop_rect(natural, clip["crop"])
    (ox, oy), lw, kx = layer["origin"], layer["size"][0], layer["k"][0]
    layer["origin"] = (2 * cr["left"] + cr["width"] - ox - lw / kx, oy)
    return ["hflip"]


def color_effects(effects):
    """5.8 steps 1-3 on straight RGBA. Saturation runs in float so nothing clamps mid-way;
    above 2 it is split into two passes of sqrt(s) (saturate(a)*saturate(b) = saturate(ab))
    because colorchannelmixer coefficients are limited to +-2."""
    filters = []
    b, c, s = effects["brightness"], effects["contrast"], effects["saturation"]
    if b != 1 or c != 1:
        v = f"clip((clip(val*{num(b)},0,255)-127.5)*{num(c)}+127.5,0,255)"
        filters.append(f"lutrgb=r='{v}':g='{v}':b='{v}'")
    if s != 1:
        passes = 1 if s <= 2 else 2
        q = s ** (1 / passes)
        m = {"rr": 0.2126 + 0.7874 * q, "rg": 0.7152 - 0.7152 * q, "rb": 0.0722 - 0.0722 * q,
             "gr": 0.2126 - 0.2126 * q, "gg": 0.7152 + 0.2848 * q, "gb": 0.0722 - 0.0722 * q,
             "br": 0.2126 - 0.2126 * q, "bg": 0.7152 - 0.7152 * q, "bb": 0.0722 + 0.9278 * q}
        mixer = "colorchannelmixer=" + ":".join(f"{key}={num(val)}" for key, val in m.items())
        filters += ["format=gbrapf32", *[mixer] * passes, "format=rgba"]
    return filters


def video_layer(g, idx, seek, length, project, clip, asset, out, na, nb, tag):
    states = sample_states(project, clip, out, na, nb)
    natural = timing.natural_size(clip, project, asset)
    k = layer_scale(natural, clip["crop"], states, out)
    if k is None:
        return None
    layer = media_geometry(natural, clip["crop"], k)
    filters = video_timing(clip, out, seek, length, na, nb) + crop_and_scale(clip["crop"], layer)
    filters += mirror(clip, natural, layer) + color_effects(clip["effects"])
    return finish_layer(g, f"[{idx}:v]", filters, project, clip, natural, layer, states, out, na, tag)


def image_layer(g, project, clip, asset, path, out, na, nb, tag):
    states = sample_states(project, clip, out, na, nb)
    natural = timing.natural_size(clip, project, asset)
    k = layer_scale(natural, clip["crop"], states, out)
    if k is None:
        return None
    layer = media_geometry(natural, clip["crop"], k)
    idx = add_input(g, "-i", path)
    # Everything static happens once, before the picture is looped.
    filters = ["trim=end_frame=1", *crop_and_scale(clip["crop"], layer), *mirror(clip, natural, layer),
               *color_effects(clip["effects"]), *still_timing(out, na, nb)]
    return finish_layer(g, f"[{idx}:v]", filters, project, clip, natural, layer, states, out, na, tag)


def graphic_layer(g, project, clip, out, na, nb, tmpdir, fonts, tag):
    """Text and shape clips: rasterised once by Pillow at the layer resolution."""
    states = sample_states(project, clip, out, na, nb)
    if clip["type"] == "text":
        lay = text_layout(clip["text"], fonts)
        natural = {"width": lay["width"], "height": lay["height"]}
    else:
        natural = timing.natural_size(clip, project)
    k = layer_scale(natural, clip["crop"], states, out)
    if k is None:
        return None
    if clip["type"] == "text":
        img, _, _, (ox, oy) = rasterize_text(clip["text"], k, fonts)
    else:
        img, ox, oy = rasterize_shape(clip["shape"], k), 0, 0
    if is_cropped(clip["crop"]):  # the crop masks everything outside the crop rect, ink included
        cr = timing.crop_rect(natural, clip["crop"])
        rect = (round(ox + cr["left"] * k), round(oy + cr["top"] * k),
                round(ox + (cr["left"] + cr["width"]) * k), round(oy + (cr["top"] + cr["height"]) * k))
        rect = (rect[0], rect[1], max(rect[2], rect[0] + 1), max(rect[3], rect[1] + 1))
        img, ox, oy = img.crop(rect), ox - rect[0], oy - rect[1]
    png = Path(tmpdir) / f"layer{tag}.png"
    img.save(png, compress_level=1)
    idx = add_input(g, "-i", png)
    layer = {"size": img.size, "origin": (-ox / k, -oy / k), "k": (k, k)}
    filters = ["format=rgba", *mirror(clip, natural, layer), *color_effects(clip["effects"]),
               *still_timing(out, na, nb)]
    return finish_layer(g, f"[{idx}:v]", filters, project, clip, natural, layer, states, out, na, tag)


def finish_layer(g, src, filters, project, clip, natural, layer, states, out, na, tag):
    """Opacity, premultiply, blur and the warp onto the output frame (5.7 steps 5-7)."""
    tail, commands = [], {}
    opacity = [s["opacity"] for s in states]
    if any(o != 1 for o in opacity):
        tail.append(f"colorchannelmixer@op{tag}=aa={opacity[0]:.6f}")
        add_commands(commands, na, opacity, f"colorchannelmixer@op{tag} aa")
    tail.append("premultiply=inplace=1")
    (lw, lh), (ox, oy), (kx, ky) = layer["size"], layer["origin"], layer["k"]
    blur = clip["effects"]["blur"]
    if blur > 0:
        # sigma = blur output px (5.8); one output px is k/(outputScale*scale) layer px.
        sigma = [min(MAX_SIGMA, blur * (kx + ky) / 2 / max(s["scale"], 1e-6)) for s in states]
        margin = math.ceil(3 * max(sigma))
        tail += [f"pad={lw + 2 * margin}:{lh + 2 * margin}:{margin}:{margin}:color=black@0",
                 f"gblur@bl{tag}=sigma={sigma[0]:.4f}:steps=3"]
        add_commands(commands, na, sigma, f"gblur@bl{tag} sigma")
        lw, lh, ox, oy = lw + 2 * margin, lh + 2 * margin, ox - margin / kx, oy - margin / ky
    position = upright_position(natural, (ox, oy), (kx, ky), (lw, lh), states, out)
    if position is None:
        # The warp's input is the layer on a transparent canvas at (1, 1); perspective clamps
        # samples to the input edge, so the canvas edge must be transparent all round.
        wi, hi = max(out["w"], lw + 2), max(out["h"], lh + 2)
        tail.append(f"pad={wi}:{hi}:1:1:color=black@0")
        tail.append(warp(project, clip, natural, (ox - 1 / kx, oy - 1 / ky), (kx, ky), (wi, hi), states, out, na))
        if wi > out["w"] or hi > out["h"]:
            tail.append(f"crop={out['w']}:{out['h']}:0:0")
        position = (0, 0)
    if commands:
        fps = out["fps"]
        script = ";".join(f"{float((n - 0.5) / fps):.6f} {', '.join(cmds)}" for n, cmds in sorted(commands.items()))
        filters = filters + [f"sendcmd=c='{script}'"]
    return add_chain(g, src, filters + tail, f"[v{tag}]"), position


def upright_position(natural, origin, k, size, states, out):
    """Fast path: (x, y) to overlay the layer as it is, or None when it needs the warp.

    A clip whose geometry never changes and that is not rotated was pre-scaled to its
    drawn size already, so warping it would only translate it. Rounding to whole pixels
    moves it by at most half an output pixel; skipping a full-frame warp per frame makes
    the common case (static full-frame or picture-in-picture video) several times faster.
    """
    s = states[0]
    if any(st[p] != s[p] for st in states for p in GEOMETRY) or s["rotation"] % 360 != 0:
        return None
    drawn = (size[0] * out["sx"] * s["scale"] / k[0], size[1] * out["sy"] * s["scale"] / k[1])
    if abs(drawn[0] - size[0]) > 0.5 or abs(drawn[1] - size[1]) > 0.5:
        return None
    return (round(out["sx"] * (s["x"] + s["scale"] * (origin[0] - natural["width"] / 2))),
            round(out["sy"] * (s["y"] + s["scale"] * (origin[1] - natural["height"] / 2))))


def add_commands(commands, na, values, target):
    """sendcmd entries for every frame whose value differs from the previous frame's."""
    for i in range(1, len(values)):
        if values[i] != values[i - 1]:
            commands.setdefault(na + i, []).append(f"{target} {values[i]:.6f}")


def warp(project, clip, natural, origin, k, size, states, out, na):
    """`perspective` sending the warp input's corners to where the clip's box puts them.

    Input pixel u (corner coordinates) is natural-box point origin + u/k; the output
    point is outputScale * (centre + scale * R(rotation) * (point - natural/2)).
    perspective works in pixel-centre coordinates, hence the +-0.5.
    """
    nw, nh = natural["width"], natural["height"]
    sx, sy = out["sx"], out["sy"]
    offsets = [(origin[0] + (qx + 0.5) / k[0] - nw / 2, origin[1] + (qy + 0.5) / k[1] - nh / 2)
               for qx, qy in ((0, 0), (size[0], 0), (0, size[1]), (size[0], size[1]))]
    if all(s[p] == states[0][p] for s in states for p in GEOMETRY):
        s = states[0]
        a, scale = math.radians(s["rotation"]), s["scale"]
        corners = [(num(sx * (s["x"] + scale * (math.cos(a) * dx - math.sin(a) * dy)) - 0.5),
                    num(sy * (s["y"] + scale * (math.sin(a) * dx + math.cos(a) * dy)) - 0.5))
                   for dx, dy in offsets]
        mode = "init"
    else:
        # Clip-local time of output frame n, computed with the same double operations as
        # frame_time() and resolve_visual (so hold/keyframe boundaries land on the same frame).
        # perspective's `in` counts input frames from 1; this stream starts at output frame na.
        fps = out["fps"]
        local = f"((in-1+{na})*{fps.denominator}/{fps.numerator}+{num(out['r0'])})-{num(clip['start'])}"
        e = expr.geometry(clip, project, "ld(0)")
        head = (f"st(0,{local});st(1,{e['x']});st(2,{e['y']});st(3,max({e['scale']},0.000001));"
                f"st(4,({e['rotation']})*PI/180)")
        corners = [(f"{head};{num(sx)}*(ld(1)+ld(3)*(cos(ld(4))*{num(dx)}-sin(ld(4))*{num(dy)}))-0.5",
                    f"{head};{num(sy)}*(ld(2)+ld(3)*(sin(ld(4))*{num(dx)}+cos(ld(4))*{num(dy)}))-0.5")
                   for dx, dy in offsets]
        mode = "frame"
    points = ":".join(f"x{i}='{x}':y{i}='{y}'" for i, (x, y) in enumerate(corners))
    return f"perspective={points}:sense=destination:eval={mode}"


def composite(g, project, out, layers, out_filter):
    """Background colour (alpha composited over black), then every layer bottom-up (5.2)."""
    r, gr, b, a = rgba(project["backgroundColor"])
    colour = "0x%02x%02x%02x" % tuple(round(v * a / 255) for v in (r, gr, b))
    fps = out["fps"]
    current = add_chain(g, "", [f"color=c={colour}:s={out['w']}x{out['h']}:r={fps.numerator}/{fps.denominator}",
                                "format=rgba", f"trim=end_frame={out['frames']}"], "[bg0]")
    for i, (label, (x, y)) in enumerate(layers):
        current = add_chain(g, current + label, [f"{OVERLAY}:x={x}:y={y}"], f"[bg{i + 1}]")
    add_chain(g, current, [out_filter], "[vout]")


# ------------------------------------------------------------------- audio

def tempo_chain(speed):
    """atempo factors whose product is `speed` (each must be >= 0.5)."""
    steps = []
    while speed < 0.5:
        steps.append(0.5)
        speed /= 0.5
    return steps + ([speed] if abs(speed - 1) > 1e-9 else [])


def gain_filter(clip, offset):
    """volume x fade-in x fade-out (timing.audio_gain) of the clip-local time offset + t.

    Evaluated per 256-sample block at its centre (<= 2.7 ms from the exact ramp).
    """
    volume, fade_in, fade_out = clip["volume"], clip["audioFadeIn"], clip["audioFadeOut"]
    if fade_in <= 0 and fade_out <= 0:
        return [] if volume == 1 else [f"volume={num(volume)}"]
    local = f"(t+{num(offset + 128 / SAMPLE_RATE)})"
    gain = num(volume)
    if fade_in > 0:
        gain += f"*clip({local}/{num(fade_in)},0,1)"
    if fade_out > 0:
        gain += f"*clip(({num(clip['duration'])}-{local})/{num(fade_out)},0,1)"
    return ["asetnsamples=n=256", f"volume='{gain}':eval=frame"]


def audio_chain(g, idx, seek, clip, asset, out, span, tag):
    """One clip's sound placed on the output timeline: 48 kHz stereo, tempo, gain, delay."""
    a, b = span
    filters = []
    if audio_channels(asset) == 1:
        filters.append("pan='stereo|c0=c0|c1=c0'")  # 5.11: duplicate mono (FFmpeg would use -3 dB)
    filters += [f"aformat=sample_fmts=fltp:sample_rates={SAMPLE_RATE}:channel_layouts=stereo",
                f"atrim=start={timing.source_time(clip, a) - seek:.6f}", "asetpts=PTS-STARTPTS",
                *[f"atempo={num(t)}" for t in tempo_chain(clip["speed"])],
                f"atrim=end={b - a:.6f}", f"apad=whole_dur={b - a:.6f}",
                *gain_filter(clip, a - clip["start"])]
    delay = round((a - out["r0"]) * SAMPLE_RATE)
    if delay > 0:
        filters.append(f"adelay=delays={delay}S:all=1")
    # Position = sample count from here on (adelay may emit its leading silence without pts).
    filters.append("asetpts=N/SR/TB")
    return add_chain(g, f"[{idx}:a]", filters, f"[a{tag}]")


def mix(g, sounds, out, label="[aout]"):
    total = f"{float(out['frames'] / out['fps']):.6f}"
    if not sounds:
        add_chain(g, "", [f"anullsrc=r={SAMPLE_RATE}:cl=stereo", f"atrim=end={total}"], label)
        return
    add_chain(g, "".join(sounds), [f"amix=inputs={len(sounds)}:normalize=0:duration=longest:dropout_transition=0",
                                   f"apad=whole_dur={total}", f"atrim=end={total}"], label)
