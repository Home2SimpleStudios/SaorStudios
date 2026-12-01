"""Atomic multi-command execution.

Every nested command is validated and its `prepare` step (downloads, copies,
probes) runs before the store lock is taken, so a slow import inside a batch
never freezes other edits. The handlers then run in order under the lock on one
working copy: one undo step, all or nothing for the project. Files staged by
prepare steps stay on disk if a later command fails (like a failed or undone
import; they are simply not referenced).
"""

import contextlib
import copy

from ..errors import CommandError
from ..registry import command
from ..schema import array, obj, string


@contextlib.contextmanager
def _blame(i, item):
    """Name the failing command in the error, as agents need to know which one to fix."""
    try:
        yield
    except CommandError as err:
        raise CommandError(err.code, f"batch command {i} ({item['name']}) failed: {err.message} "
                                     "No changes were applied.", {"index": i, "cause": err.to_dict()}) from err


async def _prepare(services, p):
    staged = []
    for i, item in enumerate(p["commands"]):
        with _blame(i, item):
            staged.append(await services.store.prepare_nested(item["name"], item.get("params") or {}))
    return staged


@command(
    "batch", category="history",
    summary="Run several commands atomically as one undo step.",
    description="""
Runs in order on one working copy: one undo step, all or nothing (the error
names the failing index). Allowed: undoable edits and read-only commands.
Caller-chosen ids (`id` of add_track/add_clip/add_text/add_shape/add_marker/
detach_audio, split_clip.rightId) can be used by later commands. Result
{results: [...]}.""",
    params=obj({
        "commands": array(obj({
            "name": string(None),
            "params": obj({}, additional=True),
        }, required=["name"]), "Commands to run in order.", min_items=1, max_items=500),
    }, required=["commands"]),
    mutates=True,
    prepare=_prepare,
    activity=lambda p, r: f"Batch of {len(p['commands'])}: " + ", ".join(c["name"] for c in p["commands"][:6]),
)
async def batch(ctx, p):
    staged, results = ctx.prepared, []
    for i, item in enumerate(p["commands"]):
        with _blame(i, item):
            result = await ctx.store.run_nested(ctx, item["name"], item.get("params") or {}, staged[i])
        results.append(copy.deepcopy(result))   # a snapshot: later commands may change live objects it holds
    return {"results": results}
