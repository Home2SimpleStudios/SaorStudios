"""Background job registry (exports, media proxies).

A job is a plain dict; every change is broadcast as a `job` WebSocket message.
Jobs live in memory only (they are not part of the project and not undoable).

Worker threads must not touch the dict directly: they call `update_threadsafe`,
which hops onto the event loop before changing and broadcasting. Once a job is
done, failed or cancelled it is final: later updates are ignored, so a late
progress report from a worker cannot revive a cancelled job.
"""

import asyncio
import itertools

from .errors import not_found
from .model import now_iso

STATUSES = ("queued", "running", "done", "failed", "cancelled")
TERMINAL = ("done", "failed", "cancelled")


def _running_loop():
    try:
        return asyncio.get_running_loop()
    except RuntimeError:
        return None


class Jobs:
    def __init__(self, publish=None):
        self.jobs = {}
        self.publish = publish or (lambda message: None)
        self.loop = None           # the server's event loop; set at startup or by the first create()
        self._seq = itertools.count(1)

    def create(self, kind, **fields):
        self.loop = self.loop or _running_loop()
        job = {"id": f"job_{next(self._seq)}", "kind": kind, "status": "queued", "progress": 0.0,
               "message": "", "createdAt": now_iso(), "finishedAt": None, **fields}
        self.jobs[job["id"]] = job
        self.publish({"type": "job", "job": dict(job)})
        return job

    def update(self, job_id, **fields):
        """Change and broadcast a job (event loop only). A finished job is left as it is."""
        job = self.get(job_id)
        if job["status"] in TERMINAL:
            return job
        job.update(fields)
        if job["status"] in TERMINAL:
            job["finishedAt"] = job["finishedAt"] or now_iso()
        self.publish({"type": "job", "job": dict(job)})
        return job

    def update_threadsafe(self, job_id, **fields):
        """`update` from any thread. Without a known event loop (plain sync code) it applies directly."""
        self.call_soon(lambda: self.update(job_id, **fields))

    def call_soon(self, fn, *args):
        """Run `fn(*args)` on the event loop from any thread; with no loop, or a closed one, run it right here."""
        loop = self.loop or _running_loop()
        if loop is None or loop.is_closed():
            fn(*args)
        else:
            loop.call_soon_threadsafe(fn, *args)

    def get(self, job_id):
        if job_id not in self.jobs:
            raise not_found("job", job_id, self.jobs)
        return self.jobs[job_id]

    def list(self, kind=None):
        """Newest first."""
        return [dict(j) for j in reversed(self.jobs.values()) if kind is None or j["kind"] == kind]
