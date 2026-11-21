"""Undo / redo. They replace the whole project with a snapshot, so they are
mutating (revision bump, save, broadcast) but not themselves undoable."""

from ..errors import CommandError
from ..registry import command
from ..schema import obj


@command("undo", category="history",
         summary="Undo the last project edit.",
         description="""
One step per command or batch (200 kept). UI commands are not undoable;
new_project/open_project clear history. Nothing to undo -> invalid_state.""",
         params=obj({}), mutates=True, undoable=False,
         activity=lambda p, r: "Undo")
def undo(ctx, p):
    if not ctx.store.history.undo_stack:
        raise CommandError("invalid_state", "Nothing to undo.")
    ctx.project = ctx.store.history.undo(ctx.project)
    return {"canUndo": ctx.store.can_undo, "canRedo": ctx.store.can_redo}


@command("redo", category="history",
         summary="Redo the last undone edit.",
         description="""
A new edit clears the redo stack. Nothing to redo -> invalid_state.""",
         params=obj({}), mutates=True, undoable=False,
         activity=lambda p, r: "Redo")
def redo(ctx, p):
    if not ctx.store.history.redo_stack:
        raise CommandError("invalid_state", "Nothing to redo.")
    ctx.project = ctx.store.history.redo(ctx.project)
    return {"canUndo": ctx.store.can_undo, "canRedo": ctx.store.can_redo}
