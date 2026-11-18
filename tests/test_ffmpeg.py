"""The FFmpeg wrapper's process handling, tested with plain Python processes (no FFmpeg needed)."""

import subprocess
import sys
import time

import pytest

from clipwright import ffmpeg

# A stand-in for the launcher Chocolatey and Scoop put on PATH: it starts the real
# program as a child and waits. The child shares stdout, so the pipe stays open while it lives.
CHILD = "import time; print('ready', flush=True); time.sleep(30)"
LAUNCHER = f"import subprocess, sys; subprocess.run([sys.executable, '-c', {CHILD!r}], stdout=sys.stdout)"


@pytest.mark.skipif(sys.platform != "win32", reason="launchers that start FFmpeg as a child are a Windows thing")
def test_kill_stops_the_process_behind_a_launcher():
    proc = subprocess.Popen([sys.executable, "-c", LAUNCHER], stdout=subprocess.PIPE)
    assert proc.stdout.readline().strip() == b"ready"      # the child is running
    ffmpeg.kill(proc)
    proc.communicate(timeout=10)                           # returns only once the child let go of the pipe
    assert proc.returncode is not None


def test_kill_is_harmless_after_the_process_ended():
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait(timeout=30)
    ffmpeg.kill(proc)
    assert proc.returncode == 0


def test_a_timeout_stops_the_process_and_reports_it():
    command = [sys.executable, "-c", "import sys, time; sys.stderr.write('working\\n'); sys.stderr.flush(); time.sleep(30)"]
    started = time.monotonic()
    with pytest.raises(ffmpeg.FFmpegError) as err:
        ffmpeg.run_argv(command, timeout=1.5)
    assert time.monotonic() - started < 15
    assert "timed out after 1.5 s" in err.value.message and err.value.stderr == "working"
