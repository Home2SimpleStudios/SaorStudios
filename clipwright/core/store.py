"""The store: owns the current project and runs every command.

    result = await store.execute("update_clip", {"clipId": "clip_1", "patch": {"opacity": 0.5}},
                                 source="mcp", coalesce=None)

Execution rules (ARCHITECTURE.md "Command execution"):
- Mutating commands run one at a time under a lock, on a deep copy of the
  project. Only if the handler succeeds does the copy become the project, so a
  failing command (or batch) never leaves a half-applied edit.
- Committed projects are never mutated in place; the previous one simply
  becomes the undo snapshot. Read-only commands get the committed project and
  must not modify it.
- Commit order: save to disk first; only if that works does the copy become
  current (history push, revision += 1, broadcast a `project` message).
- Every command (ok or failed) appends an activity entry and broadcasts it.
"""

import asyncio
import collections
import copy
import inspect
import itertools
import json
import sys
import time

from .errors import CommandError
from .model import new_project, now_iso

UI_DEFAULT = {"playhead": 0.0, "selection": [], "playing": False}


class History:
    """Bounded undo/redo stacks of whole-project snapshots."""

    def __init__(self, limit=200):
        self.limit = limit
        self.undo_stack = []
        self.redo_stack = []

    def push(self, snapshot):
        self.undo_stack.append(snapshot)
        del self.undo_stack[:-self.limit]

    def undo(self, current):
        self.redo_stack.append(current)
        return self.undo_stack.pop()

    def redo(self, current):
        self.undo_stack.append(current)
        return self.redo_stack.pop()

    def clear(self):
        self.undo_stack.clear()
        self.redo_stack.clear()


class Context:
    """What a handler sees. Handlers may replace `project` (e.g. undo, open_project)."""

    def __init__(self, project, store, source, prepared=None):
        self.project = project
        self.store = store
        self.services = store.services
        self.source = source
        self.prepared = prepared        # result of the command's `prepare` step, if any


class Store:
    def __init__(self, registry, workspace, publish=None, history_limit=200,
                 coalesce_window=1.0, now=time.monotonic):
        self.registry = registry
        self.workspace = workspace
        self.publish = publish or (lambda message: None)
        self.services = None            # set by the composition root (clipwright.app)
        self.history = History(history_limit)
        self.coalesce_window = coalesce_window
        self.project = None
        self.revision = 0
        self.ui = copy.deepcopy(UI_DEFAULT)
        self.activity = collections.deque(maxlen=200)
        self._now = now
        self._lock = asyncio.Lock()
        self._coalesce = None           # (key, time) of the last coalescable command
        self._seq = itertools.count(1)

    # ------------------------------------------------------------ lifecycle

    def open_initial(self):
        """Reopen the last project, or create and save an untitled one.

        A last project that cannot be loaded (corrupt, or from a newer version)
        must not stop the server: it is reported on stderr, left untouched on
        disk, and a new untitled project is opened instead.
        """
        last = self.workspace.last_project_id()
        if last and self.workspace.exists(last):
            try:
                self.project = self.workspace.load(last)
                return
            except Exception as err:  # noqa: BLE001 - any bad file must not stop startup
                reason = err.message if isinstance(err, CommandError) else f"{type(err).__name__}: {err}"
                path = self.workspace.project_dir(last) / "project.json"
                print(f"Clipwright: could not open {path} ({reason}); it was left untouched and a new "
                      "project was created.", file=sys.stderr, flush=True)
        self.project = new_project()
        self.workspace.save(self.project)
        self.workspace.set_last_project_id(self.project["id"])

    @property
    def lock(self):
        """The lock mutations run under; for commands that must not race them (delete_project)."""
        return self._lock

    # ------------------------------------------------------------ commands

    async def execute(self, name, params=None, source="api", coalesce=None):
        started = self._now()
        try:
            spec = self.registry.get(name)
            params = self.registry.validate_params(spec, params)
            prepared = await spec["prepare"](self.services, params) if spec["prepare"] else None
            if spec["mutates"]:
                async with self._lock:
                    result = await self._run_mutation(spec, params, source, coalesce, prepared)
            else:
                result = await _call(spec, Context(self.project, self, source, prepared), params)
        except CommandError as err:
            self._log(name, params, source, started, error=err.message)
            raise
        except Exception as err:  # a bug in a handler: report it, keep the server alive
            wrapped = CommandError("internal", f"{name} failed unexpectedly: {type(err).__name__}: {err}")
            self._log(name, params, source, started, error=wrapped.message)
            raise wrapped from err
        self._log(name, params, source, started, result=result, spec=spec)
        return result if result is not None else {}

    async def prepare_nested(self, name, params):
        """Check that a command may run inside `batch`, validate its params and run its
        `prepare` step. Returns (params, prepared). Called before the lock is taken."""
        spec = self.registry.get(name)
        if name == "batch" or not ((spec["mutates"] and spec["undoable"]) or spec["readOnly"]):
            raise CommandError("invalid_params", f"'{name}' cannot be used inside batch; only undoable "
                                                 "project edits and read-only commands can.")
        params = self.registry.validate_params(spec, params)
        return params, (await spec["prepare"](self.services, params) if spec["prepare"] else None)

    async def run_nested(self, ctx, name, params, staged=None):
        """Run a command inside another one (used by `batch`) on the same working copy.

        `staged` is the result of prepare_nested when that already ran (outside the lock).
        """
        params, ctx.prepared = staged if staged is not None else await self.prepare_nested(name, params)
        result = await _call(self.registry.get(name), ctx, params)
        return result if result is not None else {}

    async def _run_mutation(self, spec, params, source, coalesce, prepared):
        """Run the handler on a copy, save it, and only then make it current.

        Handlers may change the history (undo/redo, new_project), so the stacks are
        restored if the handler or the save fails: memory, disk and clients then
        all still show the previous project.
        """
        before = self.project
        stacks = (list(self.history.undo_stack), list(self.history.redo_stack))
        ctx = Context(copy.deepcopy(before), self, source, prepared)
        try:
            result = await _call(spec, ctx, params)
            # Shallow copy: ctx.project may be an undo/redo snapshot that was committed
            # before, and committed projects are never mutated in place.
            after = dict(ctx.project, updatedAt=now_iso())
            self._save(after)
        except BaseException:
            self.history.undo_stack[:], self.history.redo_stack[:] = stacks
            raise
        now = self._now()
        if spec["undoable"]:
            last = self._coalesce
            joined = coalesce and last and last[0] == coalesce and now - last[1] <= self.coalesce_window
            if not joined:
                self.history.push(before)
            self.history.redo_stack.clear()
            self._coalesce = (coalesce, now) if coalesce else None
        else:
            self._coalesce = None
        self._commit(before, after)
        return result

    def _save(self, project):
        try:
            self.workspace.save(project)
        except OSError as err:
            raise CommandError("internal", f"Could not save the project ({type(err).__name__}: {err}); "
                                           "nothing was changed.") from err

    def _commit(self, before, after):
        """Make an already saved project current: revision, settings, ui reset, broadcast."""
        self.project = after
        self.revision += 1
        if before is None or before["id"] != after["id"]:
            self.workspace.set_last_project_id(after["id"])
            self.set_ui(copy.deepcopy(UI_DEFAULT), source="server")
        self.publish(self.project_message())

    # ------------------------------------------------------------ ui state

    def set_ui(self, changes, source, broadcast=True):
        """Update the mirrored GUI state. Agent-driven changes are broadcast; browser reports are not."""
        changed = [k for k, v in changes.items() if k in UI_DEFAULT and self.ui.get(k) != v]
        for key in changed:
            self.ui[key] = changes[key]
        if broadcast and changed:
            self.publish({"type": "ui", "ui": dict(self.ui), "changed": changed, "source": source})
        return dict(self.ui)

    # ------------------------------------------------------------ views

    @property
    def can_undo(self):
        return bool(self.history.undo_stack)

    @property
    def can_redo(self):
        return bool(self.history.redo_stack)

    def project_message(self):
        return {"type": "project", "revision": self.revision, "project": self.project,
                "canUndo": self.can_undo, "canRedo": self.can_redo}

    def state(self):
        """Body of GET /api/state and of the WebSocket `hello` message."""
        jobs = self.services.jobs.list() if self.services else []
        return {"revision": self.revision, "project": self.project, "ui": dict(self.ui),
                "canUndo": self.can_undo, "canRedo": self.can_redo, "jobs": jobs,
                "activity": list(self.activity)[-50:]}

    def _log(self, name, params, source, started, result=None, error=None, spec=None):
        summary = None
        if spec and spec["activity"] and error is None:
            try:
                summary = spec["activity"](params, result or {})
            except Exception:  # a summary must never break a command
                summary = None
        if summary is None:
            text = json.dumps(params, separators=(",", ":"), default=str) if params else ""
            summary = f"{name} {text}".strip()
        entry = {
            "id": next(self._seq), "at": now_iso(), "source": source, "name": name,
            "summary": summary if len(summary) <= 120 else summary[:117] + "...",
            "ok": error is None, "error": error,
            "durationMs": round((self._now() - started) * 1000, 1),
        }
        self.activity.append(entry)
        self.publish({"type": "activity", "entry": entry})


async def _call(spec, ctx, params):
    result = spec["handler"](ctx, params)
    if inspect.isawaitable(result):
        result = await result
    return result
