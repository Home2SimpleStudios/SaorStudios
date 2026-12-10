"""Export queue: one export runs at a time and the others wait in line, in the order asked.

FFmpeg is replaced by a small stand-in process, started exactly where FFmpeg would be
(graph.build_graph is swapped), so the exporter's real worker runs: Popen, progress
parsing, exit code, kill and clean-up. The stand-in prints one progress line, then
waits until the test writes `<output>.go` holding the exit code it should end with,
so each test decides when every export ends. No FFmpeg is needed.
"""

import asyncio
import os
import sys
import threading
import time
from pathlib import Path

import pytest
from fastapi import FastAPI

import saor.render
from saor import ffmpeg
from saor.core.errors import CommandError
from saor.render import graph
from test_render_support import add_track, new_project, shape_clip

STAND_IN = r"""
import os, sys, time
out = sys.argv[-1]
print("frame=1", flush=True)
deadline = time.monotonic() + 30
while not os.path.exists(out + ".go") and time.monotonic() < deadline:
    time.sleep(0.02)
code = int(open(out + ".go").read()) if os.path.exists(out + ".go") else 3
if code == 0:
    open(out, "wb").write(b"video")
os.close(1)        # the progress pipe ends a moment before the process does, as with FFmpeg finishing a file
time.sleep(0.3)
sys.exit(code)
"""
# The interpreter itself: on Windows a virtualenv's python.exe is a launcher that keeps the
# pipes open until its child exits, which would hide the gap above.
PYTHON = getattr(sys, "_base_executable", None) or sys.executable


class Started(list):
    """Names of the projects whose export started, in order; `busy` holds, for each start,
    how many export processes were still alive at that moment."""

    def __init__(self):
        super().__init__()
        self.busy = []


@pytest.fixture
def stand_in(store, monkeypatch):
    """FFmpeg replaced by STAND_IN; returns a Started list."""
    started = Started()

    def build_graph(project, *args, **kwargs):   # runs on the export's worker thread, just before Popen
        started.append(project["name"])
        started.busy.append(sum(p.poll() is None for p in list(store.services.exporter._procs.values())))
        return [PYTHON, "-I", "-c", STAND_IN]

    monkeypatch.setattr(ffmpeg, "require_encoders", lambda *a, **k: None)
    monkeypatch.setattr(graph, "build_graph", build_graph)
    return started


@pytest.fixture
def published(services):
    """Every job broadcast, in order."""
    seen, deliver = [], services.jobs.publish
    services.jobs.publish = lambda message: (seen.append(dict(message["job"])), deliver(message))
    return seen


def project_named(name):
    project = new_project()
    project["name"] = name
    shape_clip(project, add_track(project), duration=1.0)
    return project


async def start(store, name):
    store.project = project_named(name)
    return (await store.execute("export_video", {}))["job"]


def release(job, code=0):
    """Let the stand-in of `job` end with exit `code` (written atomically, so it never reads a half file)."""
    go = Path(job["outputPath"] + ".go")
    tmp = go.with_name(go.name + ".tmp")
    tmp.write_text(str(code))
    os.replace(tmp, go)


async def wait_for(store, job, status, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        current = store.services.jobs.get(job["id"])
        if current["status"] == status:
            return dict(current)
        await asyncio.sleep(0.02)
    raise AssertionError(f"{job['id']} never became {status}: {store.services.jobs.get(job['id'])}")


def message_of(store, job):
    return store.services.jobs.get(job["id"])["message"]


def most_running_at_once(published):
    status, most = {}, 0
    for job in published:
        status[job["id"]] = job["status"]
        most = max(most, sum(s == "running" for s in status.values()))
    return most


def running_order(published):
    order = []
    for job in published:
        if job["status"] == "running" and job["id"] not in order:
            order.append(job["id"])
    return order


# ------------------------------------------------------------------ order

async def test_exports_run_one_at_a_time_in_the_order_asked(store, stand_in, published):
    a, b, c = [await start(store, name) for name in "ABC"]
    assert a["message"] == "starting"
    assert (b["status"], b["message"]) == ("queued", "waiting for 1 earlier export to finish")
    assert (c["status"], c["message"]) == ("queued", "waiting for 2 earlier exports to finish")
    await wait_for(store, a, "running")
    exporter = store.services.exporter
    assert set(exporter.threads) == {a["id"]} and stand_in == ["A"]   # B and C have no worker yet

    release(a)
    await wait_for(store, a, "done")
    await wait_for(store, b, "running")
    assert message_of(store, c) == "waiting for 1 earlier export to finish"
    release(b)
    await wait_for(store, c, "running")
    release(c)
    await wait_for(store, c, "done")

    assert stand_in == ["A", "B", "C"]
    assert stand_in.busy == [0, 0, 0]                 # each began only after the one before had exited
    assert most_running_at_once(published) == 1
    assert running_order(published) == [a["id"], b["id"], c["id"]]
    assert [store.services.jobs.get(j["id"])["status"] for j in (a, b, c)] == ["done"] * 3
    assert all(Path(j["outputPath"]).read_bytes() == b"video" for j in (a, b, c))


async def test_a_queued_export_renders_the_project_as_it_was_when_asked(store, stand_in):
    a = await start(store, "A")
    b = await start(store, "B as asked")
    await store.execute("update_project", {"name": "B edited while waiting"})
    release(a)
    await wait_for(store, b, "running")
    assert stand_in == ["A", "B as asked"]
    assert store.project["name"] == "B edited while waiting"
    release(b)
    await wait_for(store, b, "done")


# ------------------------------------------------------------------ cancel and failure

async def test_cancelling_a_queued_export_never_starts_it(store, stand_in):
    a, b, c = [await start(store, name) for name in "ABC"]
    assert Path(b["outputPath"]).is_file()            # its name is reserved while it waits
    job = (await store.execute("cancel_export", {"jobId": b["id"]}))["job"]
    assert job["status"] == "cancelled" and job["finishedAt"]
    assert not Path(b["outputPath"]).exists()
    assert message_of(store, c) == "waiting for 1 earlier export to finish"   # C moved up
    with pytest.raises(CommandError) as err:
        await store.execute("cancel_export", {"jobId": b["id"]})
    assert err.value.code == "invalid_state"

    release(a)
    await wait_for(store, c, "running")
    release(c)
    await wait_for(store, c, "done")
    assert stand_in == ["A", "C"] and b["id"] not in store.services.exporter.threads
    assert store.services.jobs.get(b["id"])["status"] == "cancelled"
    assert not Path(b["outputPath"]).exists()


async def test_cancelling_the_running_export_starts_the_next(store, stand_in):
    a = await start(store, "A")
    b = await start(store, "B")
    await wait_for(store, a, "running")
    exporter = store.services.exporter
    proc = exporter._procs[a["id"]]
    await store.execute("cancel_export", {"jobId": a["id"]})
    await wait_for(store, b, "running")
    assert proc.poll() is not None and not exporter.threads[a["id"]].is_alive()
    assert stand_in.busy == [0, 0]                    # B began only after A's process had exited
    assert not Path(a["outputPath"]).exists()
    release(b)
    await wait_for(store, b, "done")


async def test_a_failed_export_does_not_hold_up_the_next(store, stand_in):
    a = await start(store, "A")
    b = await start(store, "B")
    release(a, code=1)
    failed = await wait_for(store, a, "failed")
    assert failed["message"] == "FFmpeg failed" and failed["error"]
    assert not Path(a["outputPath"]).exists()
    await wait_for(store, b, "running")
    release(b)
    await wait_for(store, b, "done")
    assert stand_in == ["A", "B"]


async def test_an_export_whose_worker_cannot_start_fails_and_the_next_runs(store, stand_in, monkeypatch):
    a, b, c = [await start(store, name) for name in "ABC"]

    class NoThreadForB(threading.Thread):
        def start(self):
            if self.name == f"export-{b['id']}":
                raise RuntimeError("can't start new thread")
            super().start()

    monkeypatch.setattr(threading, "Thread", NoThreadForB)
    release(a)
    failed = await wait_for(store, b, "failed")
    assert "can't start new thread" in failed["error"]
    assert not Path(b["outputPath"]).exists()
    await wait_for(store, c, "running")
    release(c)
    await wait_for(store, c, "done")
    assert stand_in == ["A", "C"]


# ------------------------------------------------------------------ shutdown

async def test_shutdown_cancels_the_running_and_the_queued_exports(store, stand_in):
    a, b, c = [await start(store, name) for name in "ABC"]
    await wait_for(store, a, "running")
    exporter = store.services.exporter
    proc = exporter._procs[a["id"]]
    async with saor.render.mount(FastAPI(), store.services):   # what the server enters and exits
        pass
    assert proc.poll() is not None and not exporter.threads[a["id"]].is_alive()
    await asyncio.sleep(0.2)                                    # A's "finished" hop runs: it must start nothing
    for job in (a, b, c):
        final = store.services.jobs.get(job["id"])
        assert final["status"] == "cancelled" and "shut down" in final["message"]
        assert not Path(job["outputPath"]).exists()
    assert set(exporter.threads) == {a["id"]} and stand_in == ["A"]


async def test_shutdown_after_a_worker_ended_on_a_closed_loop(store, stand_in):
    """With the event loop gone, Jobs.call_soon runs the worker's "finished" hop on the worker
    thread itself: the slot is freed, but the next export must not start from that thread."""
    a = await start(store, "A")
    b = await start(store, "B")
    await wait_for(store, a, "running")
    jobs, exporter = store.services.jobs, store.services.exporter
    gone = asyncio.new_event_loop()
    gone.close()
    live, jobs.loop = jobs.loop, gone
    try:
        release(a)
        exporter.threads[a["id"]].join(timeout=30)
        assert jobs.get(a["id"])["status"] == "done"            # applied on the worker thread, as Jobs does
        assert exporter._running == set()                       # A's slot is free...
        assert b["id"] not in exporter.threads and jobs.get(b["id"])["status"] == "queued"   # ...B not started
        assert stand_in == ["A"]
    finally:
        jobs.loop = live
    async with saor.render.mount(FastAPI(), store.services):   # shutdown still cleans up the one in line
        pass
    final = jobs.get(b["id"])
    assert final["status"] == "cancelled" and "shut down" in final["message"]
    assert not Path(b["outputPath"]).exists() and stand_in == ["A"]
