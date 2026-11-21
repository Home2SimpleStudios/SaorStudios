"""The one place that finds and runs FFmpeg and ffprobe.

Everything here blocks; code on the event loop calls it through `asyncio.to_thread`.
Failures raise `FFmpegError` (plain data: message + stderr tail) and callers turn
it into the CommandError that fits them (bad input media vs. a rendering bug).
Only a missing binary is reported here directly, as `unsupported`, because the
fix is the same everywhere. Nothing runs at import time, so the app starts
(and tests build services) without FFmpeg installed.
"""

import functools
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .core.errors import CommandError

PIPE, DEVNULL = subprocess.PIPE, subprocess.DEVNULL
# Keep Windows from flashing a console window for every run.
NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
DEFAULT_TIMEOUT = 600  # seconds; no call may hang a worker thread forever


class FFmpegError(Exception):
    """ffmpeg/ffprobe exited with an error or timed out. `stderr` holds the last lines of its output."""

    def __init__(self, message, stderr=""):
        super().__init__(message)
        self.message = message
        self.stderr = stderr


def binary(name):
    """Absolute path of `ffmpeg` or `ffprobe`, or an `unsupported` error saying how to install it."""
    path = shutil.which(name)
    if path is None:
        raise CommandError("unsupported", f"{name} was not found on PATH. Install FFmpeg 6 or newer "
                                          "(https://ffmpeg.org/download.html), make sure `ffmpeg -version` and "
                                          "`ffprobe -version` work in a terminal, then restart Saor Studios.")
    return path


def argv(name, args):
    """Full command line; ffmpeg gets -hide_banner and -nostdin (it must never wait for keyboard input)."""
    head = [binary(name), "-hide_banner"] + (["-nostdin"] if name == "ffmpeg" else [])
    return head + [str(a) for a in args]


def run(name, args, timeout=DEFAULT_TIMEOUT):
    """Run `name` with `args` to completion; return stdout bytes or raise FFmpegError."""
    return run_argv(argv(name, args), timeout)


def run_argv(command, timeout=DEFAULT_TIMEOUT):
    """Like run() for a complete command line built with argv() (e.g. a render graph)."""
    name = "ffprobe" if "ffprobe" in str(command[0]).lower() else "ffmpeg"
    proc = subprocess.Popen(command, stdout=PIPE, stderr=PIPE, creationflags=NO_WINDOW)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        kill(proc)
        _, err = proc.communicate()
        raise FFmpegError(f"{name} timed out after {timeout:g} s", stderr_tail(err)) from None
    if proc.returncode != 0:
        tail = stderr_tail(err)
        raise FFmpegError(f"{name} failed: {tail or f'exit code {proc.returncode}'}", tail)
    return out


def popen(name, args, **kwargs):
    """Start a long-running process (progress parsing, streamed output); the caller owns and reaps it."""
    return subprocess.Popen(argv(name, args), creationflags=NO_WINDOW, **kwargs)


def kill(proc):
    """Stop a running process and everything it started. Blocks for a moment; the caller still reaps `proc`.

    On Windows the `ffmpeg` on PATH is often a small launcher (Chocolatey and Scoop install
    one) that starts the real FFmpeg as a child. Killing only the launcher would leave the
    real FFmpeg encoding and its output file locked, so the whole process tree is stopped.
    """
    if sys.platform == "win32" and proc.poll() is None:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, creationflags=NO_WINDOW)
    proc.kill()


def remove_output(path, attempts=40):
    """Delete an output file (usually a partial one). Returns True when it is gone.

    On Windows a file can stay locked for a moment after the ffmpeg writing it was
    killed (or while a virus scanner looks at it), so retry for about two seconds.
    """
    for _ in range(attempts):
        try:
            Path(path).unlink(missing_ok=True)
            return True
        except PermissionError:
            time.sleep(0.05)
        except OSError:
            return False
    return False


@functools.cache
def version():
    """(major, minor) of the ffmpeg on PATH; (99, 0) for git builds without a release number."""
    out = run("ffmpeg", ["-version"], timeout=30).decode("utf-8", "replace")
    match = re.search(r"ffmpeg version n?(\d+)\.(\d+)", out)
    return (int(match.group(1)), int(match.group(2))) if match else (99, 0)


@functools.cache
def encoders():
    """Names of the encoders this FFmpeg build has (runs `ffmpeg -encoders` once)."""
    try:
        out = run("ffmpeg", ["-encoders"], timeout=30).decode("utf-8", "replace")
    except FFmpegError as err:
        raise CommandError("unsupported", f"Could not ask FFmpeg for its encoders: {err.message}") from None
    return frozenset(m.group(1) for m in re.finditer(r"^\s*[VAS][\w.]{5}\s+(\S+)", out, re.M))


def require_encoders(names, what):
    """Raise `unsupported` unless this FFmpeg build has every encoder in `names` (`what` needs them)."""
    missing = [n for n in names if n not in encoders()]
    if missing:
        raise CommandError("unsupported", f"This FFmpeg build has no {', '.join(missing)} encoder, which "
                                          f"{what} needs. Install a full FFmpeg build or choose another format.")


def stderr_tail(data, lines=6):
    """Last `lines` lines of stderr as one string (bytes or str accepted)."""
    if not data:
        return ""
    text = data.decode("utf-8", "replace") if isinstance(data, bytes) else data
    return "\n".join(text.strip().splitlines()[-lines:])
