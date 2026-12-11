"""Shared helpers for the render tests: synthetic media, project builders and pixel measurement.

Media is generated once per session with FFmpeg's lavfi sources (or Pillow for exact-colour
PNGs). Tests that need FFmpeg are skipped when it is not installed. Test names containing
"slow" can be deselected with `-k "not slow"`.
"""

import copy
import io
import json
import math
import shutil
import subprocess

import pytest
from PIL import Image, ImageChops

from saor.core import model, timing

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")
needs_ffmpeg = pytest.mark.skipif(not (FFMPEG and FFPROBE), reason="FFmpeg/ffprobe not on PATH")

# Counter videos show their frame number n as two grey levels: the left half is 16 + 30 x (n // 8) and the
# right half 16 + 30 x (n % 8). The steps are wide so that colour rounding, which differs between FFmpeg
# versions and CPU types, can never change which frame a test reads.
COUNTER_STEP = 30
COUNTER = "format=gray,geq=lum='16+30*if(lt(X,W/2),floor(N/8),mod(N,8))',format=yuv420p"
# The "bands" media, left to right, and the colours a pixel is matched against (colour_names).
BAND_ORDER = ("red", "green", "blue", "white")
BANDS = {"red": (255, 0, 0), "green": (0, 255, 0), "blue": (0, 0, 255), "white": (255, 255, 255), "black": (0, 0, 0)}


def ff(*args):
    subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *map(str, args)], check=True)


def probe(path):
    out = subprocess.run([FFPROBE, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def video_frame_count(path):
    """Frames in the first video stream, counted by decoding (container metadata can be wrong)."""
    out = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0", "-count_frames", "-show_entries",
                          "stream=nb_read_frames", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return int(out.strip().rstrip(","))


@pytest.fixture(scope="session")
def media(tmp_path_factory):
    """Paths of small synthetic media files (generated once)."""
    if not (FFMPEG and FFPROBE):
        pytest.skip("FFmpeg/ffprobe not on PATH")
    d = tmp_path_factory.mktemp("render_media")
    files = {}
    for name, size, colour in (("red", (200, 100), (255, 0, 0)), ("green", (100, 100), (0, 255, 0)),
                               ("tone_colour", (64, 64), (100, 50, 200)), ("grey", (64, 64), (128, 128, 128))):
        files[name] = d / f"{name}.png"
        Image.new("RGB", size, colour).save(files[name])
    # Four vertical bands, red | green | blue | white (200x100): shows a left-right mirror (flipX).
    files["bands"] = d / "bands.png"
    bands = Image.new("RGB", (200, 100))
    for i, name in enumerate(BAND_ORDER):
        bands.paste(BANDS[name], (50 * i, 0, 50 * i + 50, 100))
    bands.save(files["bands"])
    files["bands_video"] = d / "bands.mp4"
    boxes = ",".join(f"drawbox=x={50 * i}:y=0:w=50:h=100:c={c}:t=fill"
                     for i, c in ((1, "lime"), (2, "blue"), (3, "white")))
    ff("-f", "lavfi", "-i", f"color=c=red:s=200x100:r=10:d=1,format=yuv444p,{boxes}", "-c:v", "libx264", "-qp", "0",
       "-pix_fmt", "yuv444p", files["bands_video"])
    # A white square on transparent: for blur edge measurements.
    files["white"] = d / "white.png"
    Image.new("RGBA", (100, 100), (255, 255, 255, 255)).save(files["white"])
    # Counter video, 10 fps, 4 s: 40 numbered frames (lossless), plus a 1 kHz mono tone.
    files["count"] = d / "count.mp4"
    ff("-f", "lavfi", "-i", f"color=black:s=64x36:r=10:d=4,{COUNTER}", "-f", "lavfi", "-i",
       "sine=f=1000:sample_rate=48000:d=4", "-c:v", "libx264", "-qp", "0", "-c:a", "aac", "-b:a", "192k",
       files["count"])
    assert video_frame_count(files["count"]) == 40
    # Variable frame rate: frames 0-9 at 0.0-0.9 s, then a gap, frames 10-19 at 1.6-2.5 s.
    files["vfr"] = d / "vfr.mkv"
    ff("-f", "lavfi", "-i", f"color=black:s=64x36:r=10:d=2,{COUNTER},setpts='(N*0.1+if(gte(N,10),0.6,0))/TB'",
       "-fps_mode", "passthrough", "-c:v", "libx264", "-qp", "0", files["vfr"])
    assert video_frame_count(files["vfr"]) == 20
    # Audio: 1 kHz tones (amplitude 0.5), mono and stereo, 4 s.
    files["mono"] = d / "mono.wav"
    ff("-f", "lavfi", "-i", "sine=f=1000:sample_rate=44100:d=4,volume=4", "-ac", "1", files["mono"])
    files["stereo"] = d / "stereo.wav"
    ff("-f", "lavfi", "-i", "sine=f=1000:sample_rate=48000:d=4,volume=4,pan=stereo|c0=c0|c1=c0", files["stereo"])
    # Big testsrc2 video for timing/cancel tests (1080p 30 fps, 12 s).
    files["hd"] = d / "hd.mp4"
    ff("-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=12", "-c:v", "libx264", "-preset", "ultrafast",
       "-pix_fmt", "yuv420p", files["hd"])
    return files


# ------------------------------------------------------------------ projects

def new_project(width=320, height=180, fps=10, background="#000000"):
    project = model.new_project("Render test", width, height, fps)
    project["backgroundColor"] = background
    return project


def add_track(project, **flags):
    track = model.new_track(f"Track {len(project['tracks']) + 1}")
    track.update(flags)
    project["tracks"].append(track)
    return track


def add_asset(project, path, kind="video", width=None, height=None, duration=None, fps=None,
              has_video=True, has_audio=False):
    asset = {"id": f"asset_{len(project['assets'])}", "kind": kind, "name": path.name, "path": str(path),
             "duration": duration, "width": width, "height": height, "fps": fps, "hasVideo": has_video,
             "hasAudio": has_audio, "size": 1, "codecs": {}, "createdAt": "2026-01-01T00:00:00Z"}
    project["assets"].append(asset)
    return asset


def image_asset(project, media, name):
    img = Image.open(media[name])
    return add_asset(project, media[name], "image", img.width, img.height)


def add_clip(project, track, clip_type, asset=None, **fields):
    """A complete clip with defaults; nested dicts in `fields` are deep-merged."""
    clip = model.new_clip(project, clip_type, asset)
    model.deep_merge(clip, copy.deepcopy(fields))
    model.insert_clip(track, clip)
    return clip


def shape_clip(project, track, width=100, height=50, fill="#ffffff", **fields):
    return add_clip(project, track, "shape", shape={"width": width, "height": height, "fill": fill}, **fields)


# ------------------------------------------------------------------ pixels

def png_image(data):
    img = Image.open(io.BytesIO(data))
    img.load()
    return img.convert("RGB")


def bbox_of(img, colour, tol=100):
    """Bounding box (left, top, right, bottom; exclusive) of pixels within `tol` of `colour` per channel."""
    diff = ImageChops.difference(img.convert("RGB"), Image.new("RGB", img.size, colour))
    r, g, b = diff.split()
    worst = ImageChops.lighter(ImageChops.lighter(r, g), b)
    return worst.point(lambda v: 255 if v <= tol else 0).getbbox()


def bright_bbox(img, threshold=128):
    return img.convert("L").point(lambda v: 255 if v >= threshold else 0).getbbox()


def expected_box(natural, state, sx=1.0, sy=1.0):
    r = timing.drawn_rect(natural, state)
    return (r["left"] * sx, r["top"] * sy, (r["left"] + r["width"]) * sx, (r["top"] + r["height"]) * sy)


def rotated_bounds(natural, state, sx=1.0, sy=1.0):
    """Axis-aligned bounds of the drawn rect rotated about its centre."""
    r = timing.drawn_rect(natural, state)
    a = math.radians(state["rotation"])
    cx, cy = state["x"], state["y"]
    pts = []
    for px, py in ((r["left"], r["top"]), (r["left"] + r["width"], r["top"]),
                   (r["left"], r["top"] + r["height"]), (r["left"] + r["width"], r["top"] + r["height"])):
        dx, dy = px - cx, py - cy
        pts.append((cx + dx * math.cos(a) - dy * math.sin(a), cy + dx * math.sin(a) + dy * math.cos(a)))
    return (min(p[0] for p in pts) * sx, min(p[1] for p in pts) * sy,
            max(p[0] for p in pts) * sx, max(p[1] for p in pts) * sy)


def assert_box(actual, expected, tol=1.0):
    assert actual is not None, f"nothing drawn; expected {expected}"
    assert all(abs(a - e) <= tol for a, e in zip(actual, expected)), f"box {actual} != expected {expected} (±{tol})"


def assert_colour(actual, expected, tol=2):
    """Colours of drawn layers match within `tol` levels: FFmpeg versions round the overlay blend differently."""
    assert all(abs(a - e) <= tol for a, e in zip(actual, expected)), f"colour {actual} != expected {expected} (±{tol})"


def colour_names(img, points):
    """The nearest BANDS colour at each point: robust to lossy encoding and blend rounding."""
    def nearest(rgb):
        return min(BANDS, key=lambda name: sum((a - b) ** 2 for a, b in zip(rgb, BANDS[name])))
    return [nearest(img.convert("RGB").getpixel(p)) for p in points]


def frame_index_of(img):
    """Frame number shown by a counter video that fills the picture (see COUNTER)."""
    grey = img.convert("L")
    high, low = (round((grey.getpixel((img.width * quarter // 4, img.height // 2)) - 16) / COUNTER_STEP)
                 for quarter in (1, 3))
    return high * 8 + low


def video_frames(path, size):
    """Decode every frame of a video file as RGB images."""
    raw = subprocess.run([FFMPEG, "-v", "error", "-i", str(path), "-fps_mode", "passthrough", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "pipe:1"],
                         capture_output=True, check=True).stdout
    n = size[0] * size[1] * 3
    return [Image.frombytes("RGB", size, raw[i:i + n]) for i in range(0, len(raw), n)]


def audio_samples(path, channels=2):
    """Decoded audio as per-channel lists of floats at 48 kHz."""
    import array
    raw = subprocess.run([FFMPEG, "-v", "error", "-i", str(path), "-f", "f32le", "-ac", str(channels),
                          "-ar", "48000", "pipe:1"], capture_output=True, check=True).stdout
    data = array.array("f")
    data.frombytes(raw)
    return [data[c::channels] for c in range(channels)]


def rms(samples, start, end, rate=48000):
    chunk = samples[int(start * rate):int(end * rate)]
    return math.sqrt(sum(v * v for v in chunk) / max(1, len(chunk)))
