"""Tiny generated media for the media tests (no binary files in the repo).

`samples(folder)` creates every file once per test session and returns {name: Path}.
"""

import shutil
import subprocess
from pathlib import Path

LAVFI_VIDEO = "testsrc=size=160x90:rate=25:duration=2"
LAVFI_AUDIO = "sine=frequency=440:duration=2"

RECIPES = {
    "v.mp4": ["-f", "lavfi", "-i", LAVFI_VIDEO, "-f", "lavfi", "-i", LAVFI_AUDIO, "-c:v", "libx264",
              "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"],
    "silent.mp4": ["-f", "lavfi", "-i", LAVFI_VIDEO, "-c:v", "libx264", "-pix_fmt", "yuv420p"],
    "a.wav": ["-f", "lavfi", "-i", LAVFI_AUDIO],
    "a.aiff": ["-f", "lavfi", "-i", "sine=duration=1", "-c:a", "pcm_s16be"],
    "one.png": ["-f", "lavfi", "-i", "testsrc=size=160x90", "-frames:v", "1"],
    "one.tiff": ["-f", "lavfi", "-i", "testsrc=size=160x90", "-frames:v", "1"],
    "onef.mp4": ["-f", "lavfi", "-i", "testsrc=size=160x90", "-frames:v", "1", "-c:v", "libx264"],
    "anim.gif": ["-f", "lavfi", "-i", "testsrc=size=160x90:rate=10:duration=1"],
    "mpeg4.avi": ["-f", "lavfi", "-i", LAVFI_VIDEO, "-c:v", "mpeg4"],
    # Brightness = frame number (mod 200), keyframes every 10 s: checks filmstrip frame alignment.
    "gop.mp4": ["-f", "lavfi", "-i", "color=black:s=64x36:r=30:d=20,format=yuv444p,geq=lum='16+mod(N,200)':cb=128:cr=128",
                "-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv444p", "-g", "300"],
    # MediaRecorder-like WebM: written as a live stream, so no duration and no cues.
    "live.webm": ["-f", "lavfi", "-i", LAVFI_VIDEO, "-f", "lavfi", "-i", LAVFI_AUDIO, "-c:v", "libvpx",
                  "-b:v", "200k", "-c:a", "libopus", "-shortest", "-f", "webm", "-live", "1"],
}

_made = {}


def have_ffmpeg():
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def samples(folder):
    folder = Path(folder)
    if not _made:
        folder.mkdir(parents=True, exist_ok=True)
        for name, args in RECIPES.items():
            out = folder / name
            subprocess.run(["ffmpeg", "-v", "error", "-y", *args, str(out)], check=True)
        # Same video tagged as a phone recording held upright.
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-display_rotation", "90", "-i", str(folder / "v.mp4"),
                        "-c", "copy", str(folder / "rot.mp4")], check=True)
        (folder / "not-media.mp4").write_bytes(b"this is not a video")
        _made.update({p.name: p for p in folder.iterdir()})
    return dict(_made)
