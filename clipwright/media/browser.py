"""A headless Chromium-family browser, driven over the DevTools protocol.

import_html (media/html.py) draws HTML with the browser that is already on the
machine: Chrome, Edge, Chromium or Brave. Nothing is downloaded or bundled.
`open_page()` starts one with a throwaway profile, yields a single page and
always stops the browser and removes the profile again.

The process that is started is not always the browser. Edge on Windows hands
over to a second process and exits at once. So nothing here relies on the
started process: the DevTools address is read from the file every Chromium
writes into its profile folder, the browser is asked over DevTools to close
itself, and where force is needed it is applied to the process id the browser
reported for itself.
"""

import asyncio
import base64
import contextlib
import ctypes
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from websockets.asyncio.client import connect

from .. import ffmpeg
from ..core.errors import CommandError

ENV = "CLIPWRIGHT_BROWSER"   # path or command name of the browser to use instead of looking for one
START_TIMEOUT = 30           # s for the browser to start and write its DevTools address
CALL_TIMEOUT = 60            # s for one DevTools call (a slow page script, a large screenshot)
CLOSE_TIMEOUT = 5            # s for the browser to go away after it was asked to close
ADDRESS_FILE = "DevToolsActivePort"   # written by the browser into its profile: the port, then the path
LOG_FILE = "clipwright-stderr.log"    # what the browser printed, kept in the profile for error messages
FLAGS = [
    "--headless=new", "--remote-debugging-port=0",                # port 0: the browser picks a free one
    "--no-first-run", "--no-default-browser-check", "--disable-extensions",
    "--disable-background-networking", "--disable-component-update", "--disable-sync",
    "--hide-scrollbars", "--mute-audio",
    "--force-color-profile=srgb",                                 # same colours on every display
]


def candidates():
    """Where a Chromium-family browser is usually installed, most common first."""
    if sys.platform == "win32":
        roots = [os.environ.get(name) for name in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        tails = ["Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe",
                 "Chromium/Application/chrome.exe", "BraveSoftware/Brave-Browser/Application/brave.exe"]
        return [Path(root) / tail for tail in tails for root in roots if root]
    if sys.platform == "darwin":
        apps = ["Google Chrome", "Microsoft Edge", "Chromium", "Brave Browser"]
        return [Path(folder) / f"{app}.app/Contents/MacOS/{app}" for app in apps
                for folder in ("/Applications", Path.home() / "Applications")]
    names = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge",
             "microsoft-edge-stable", "brave-browser"]
    return [Path(found) for found in map(shutil.which, names) if found]


def find_browser():
    """Path of the browser to run, or an `unsupported` error saying how to provide one."""
    wanted = os.environ.get(ENV)
    if wanted:
        found = shutil.which(wanted)
        if found is None:
            raise CommandError("unsupported", f"${ENV} is set to '{wanted}', which is not a program that can be "
                                              "run. Point it at the executable of Chrome, Edge or Chromium.")
        return found
    for path in candidates():
        if path.is_file():
            return str(path)
    raise CommandError("unsupported", "import_html draws HTML with Chrome, Edge or Chromium, and none was found. "
                                      f"Install one of them, or set the {ENV} environment variable to the "
                                      "browser's executable, then restart Clipwright.")


class Page:
    """One browser tab: `send` makes a DevTools call, `evaluate` runs JavaScript in the page."""

    def __init__(self, socket):
        self.socket, self.session = socket, None
        self._replies, self._events, self._last_id = {}, {}, 0

    async def send(self, method, **params):
        self._last_id += 1
        reply = self._replies[self._last_id] = asyncio.get_running_loop().create_future()
        message = {"id": self._last_id, "method": method, "params": params}
        if self.session:
            message["sessionId"] = self.session
        await self.socket.send(json.dumps(message))
        try:
            return await asyncio.wait_for(reply, CALL_TIMEOUT)
        except asyncio.TimeoutError:
            raise CommandError("internal", f"The browser did not answer {method} within {CALL_TIMEOUT} s.") from None

    def event(self, name):
        """A future for the next `name` event. Ask for it before doing what causes the event."""
        if name not in self._events:
            self._events[name] = asyncio.get_running_loop().create_future()
        return self._events[name]

    async def evaluate(self, expression):
        """The value of a JavaScript expression (promises are awaited). A script error is the caller's to fix."""
        reply = await self.send("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True)
        problem = reply.get("exceptionDetails")
        if problem:
            text = problem.get("exception", {}).get("description") or problem.get("text") or "unknown error"
            raise CommandError("invalid_params", f"The page's script failed: {text.splitlines()[0]}")
        return reply["result"].get("value")

    async def screenshot(self):
        """PNG bytes of the viewport, at the page's pixel ratio."""
        reply = await self.send("Page.captureScreenshot", format="png", optimizeForSpeed=True)
        return base64.b64decode(reply["data"])

    async def listen(self):
        """Deliver replies and events until the connection closes (runs as a task for the page's lifetime)."""
        try:
            async for raw in self.socket:
                message = json.loads(raw)
                if "id" in message:
                    reply = self._replies.pop(message["id"], None)
                    if reply is None or reply.done():
                        continue
                    if "error" in message:
                        reply.set_exception(CommandError("internal", "The browser reported: "
                                                         + str(message["error"].get("message"))))
                    else:
                        reply.set_result(message.get("result", {}))
                elif message.get("method") in self._events:
                    waiting = self._events.pop(message["method"])
                    if not waiting.done():   # a waiter that timed out has cancelled it
                        waiting.set_result(message.get("params", {}))
        finally:
            for waiting in [*self._replies.values(), *self._events.values()]:
                if not waiting.done():
                    waiting.set_exception(CommandError("internal", "The browser closed unexpectedly."))


@contextlib.asynccontextmanager
async def open_page(width, height, pixel_ratio=1, transparent=True):
    """Start a browser and yield one blank Page of `width` x `height` CSS px.

    With `transparent`, whatever the page does not paint stays transparent in screenshots
    (otherwise it is white, as in any browser).
    """
    binary = find_browser()
    profile = tempfile.mkdtemp(prefix="clipwright-browser-")
    process, pid, closed = None, None, False   # pid: the browser's own process id, once it has told us
    try:
        process = _launch(binary, profile, width, height)
        address = await asyncio.to_thread(_address, process, profile)
        async with connect(address, max_size=None) as socket:   # screenshots are far over the 1 MiB default
            page = Page(socket)
            reader = asyncio.ensure_future(page.listen())
            try:
                processes = (await page.send("SystemInfo.getProcessInfo"))["processInfo"]
                pid = next(info["id"] for info in processes if info["type"] == "browser")
                target = await page.send("Target.createTarget", url="about:blank")
                attached = await page.send("Target.attachToTarget", targetId=target["targetId"], flatten=True)
                page.session = attached["sessionId"]
                await page.send("Page.enable")
                await page.send("Emulation.setDeviceMetricsOverride", width=width, height=height,
                                deviceScaleFactor=pixel_ratio, mobile=False)
                if transparent:
                    await page.send("Emulation.setDefaultBackgroundColorOverride",
                                    color={"r": 0, "g": 0, "b": 0, "a": 0})
                yield page
            finally:
                closed = await _close(page, reader)
    finally:
        await asyncio.to_thread(_stop, process, pid, closed, profile)


async def _close(page, reader):
    """Ask the browser to close itself. True once its connection has dropped, which means it has gone."""
    page.session = None                       # Browser.close is a call to the browser, not to the page
    with contextlib.suppress(Exception):
        await page.send("Browser.close")
    with contextlib.suppress(Exception):      # a timeout, or the error the connection ended with
        await asyncio.wait_for(reader, CLOSE_TIMEOUT)
    gone = reader.done() and not reader.cancelled()
    reader.cancel()
    return gone


def _launch(binary, profile, width, height):
    """Start the browser, headless, on the given profile folder; what it prints goes to LOG_FILE there."""
    with open(Path(profile) / LOG_FILE, "wb") as log:
        return subprocess.Popen([binary, *FLAGS, f"--user-data-dir={profile}", f"--window-size={width},{height}",
                                 "about:blank"], stdin=ffmpeg.DEVNULL, stdout=ffmpeg.DEVNULL, stderr=log,
                                creationflags=ffmpeg.NO_WINDOW)


def _address(process, profile):
    """Wait for the browser to write its DevTools address into the profile folder; return it. Blocking."""
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline:
        with contextlib.suppress(OSError, ValueError):    # not there yet, or still being written
            port, path = (Path(profile) / ADDRESS_FILE).read_text(encoding="utf-8").split()
            return f"ws://127.0.0.1:{port}{path}"
        if process.poll() not in (None, 0):   # it failed; a clean exit may be a hand-over, so keep waiting then
            break
        time.sleep(0.05)
    said = ""
    with contextlib.suppress(OSError):
        said = ffmpeg.stderr_tail((Path(profile) / LOG_FILE).read_bytes(), 3)
    name = Path(process.args[0]).name
    raise CommandError("unsupported", f"{name} did not start in headless mode{': ' + said if said else ''}. "
                                      f"Check that it runs, or set {ENV} to another Chrome, Edge or Chromium.")


def _stop(process, pid, closed, profile):
    """Make sure the browser has gone, by force unless it `closed` itself, then delete its profile. Blocking.

    `pid` is the process id the browser reported for itself, or None if it never reported anything.
    """
    if process is not None:
        browser = pid or process.pid
        if not (closed and _wait_gone(process, browser, CLOSE_TIMEOUT)):   # let it finish writing its profile
            ffmpeg.kill(process)
            if browser != process.pid:
                _kill(browser)
            if pid is None:
                _stop_by_profile(profile)
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(timeout=10)
    for _ in range(40):   # Windows keeps profile files locked for a moment after the browser has gone
        if not os.path.exists(profile):
            return
        shutil.rmtree(profile, ignore_errors=True)
        time.sleep(0.05)


def _wait_gone(process, pid, timeout):
    """Wait for process `pid` to exit: the process we started, or the one it handed over to. True if it has."""
    if pid == process.pid:
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(timeout=timeout)
        return process.poll() is not None
    if sys.platform == "win32":
        kernel = ctypes.windll.kernel32
        kernel.OpenProcess.restype = ctypes.c_void_p          # a handle is pointer-sized
        handle = kernel.OpenProcess(0x00100000, False, pid)   # SYNCHRONIZE: enough to wait on it
        if not handle:
            return True                                       # no such process any more
        try:
            return kernel.WaitForSingleObject(ctypes.c_void_p(handle), int(timeout * 1000)) == 0
        finally:
            kernel.CloseHandle(ctypes.c_void_p(handle))
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)                                   # signal 0 only asks whether it exists
        except ProcessLookupError:
            return True
        except OSError:
            pass
        time.sleep(0.05)
    return False


def _kill(pid):
    """Kill a process that is not our child, with everything it started."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True,
                       creationflags=ffmpeg.NO_WINDOW)
    else:
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGKILL)


def _stop_by_profile(profile):
    """Stop every process that names our profile folder on its command line (Windows only).

    Needed when the started process handed over to another one (see the module docstring) that
    never reported its address, so its process id is unknown. Elsewhere the started process is
    the browser, and _stop has already killed it.
    """
    if sys.platform != "win32":
        return
    script = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*" + Path(profile).name
              + "*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                       timeout=30, creationflags=ffmpeg.NO_WINDOW)
