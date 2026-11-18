"""Commands that drive or read the GUI (playhead, selection, playback).

They change the mirrored `ui` state and broadcast a `ui` message that the
browser applies. Not undoable and not saved in the project.
"""

from ..errors import CommandError
from ..model import find_clip, project_duration
from ..registry import command
from ..schema import array, ref, num, obj, string


def _ui(ctx, **changes):
    return {"ui": ctx.store.set_ui(changes, source=ctx.source)}


@command("set_playhead", category="ui",
         summary="Move the GUI playhead (seconds).",
         description="""
Clamped to 0..duration; GUIs jump there. To see a frame use render_frame.""",
         params=obj({"time": num("Timeline seconds.", 0, 1_000_000)}, required=["time"]),
         read_only=False,
         activity=lambda p, r: f"Playhead -> {r.get('ui', {}).get('playhead', p['time']):g}s")
def set_playhead(ctx, p):
    return _ui(ctx, playhead=min(p["time"], project_duration(ctx.project)))


@command("select_clips", category="ui",
         summary="Select clips in the GUI.",
         description="""
Points a person at clips. Unknown ids -> not_found.""",
         params=obj({
             "clipIds": array(ref(), "Clips to (de)select; [] + replace clears."),
             "mode": string("Combine with the current selection.",
                            enum=["replace", "add", "remove"], default="replace"),
         }, required=["clipIds"]),
         read_only=False,
         activity=lambda p, r: f"Selected {len(r.get('ui', {}).get('selection', []))} clip(s)")
def select_clips(ctx, p):
    for cid in p["clipIds"]:
        find_clip(ctx.project, cid)
    current = list(ctx.store.ui["selection"])
    if p["mode"] == "replace":
        selection = list(dict.fromkeys(p["clipIds"]))
    elif p["mode"] == "add":
        selection = list(dict.fromkeys(current + p["clipIds"]))
    else:
        selection = [c for c in current if c not in p["clipIds"]]
    return _ui(ctx, selection=selection)


@command("play", category="ui", summary="Start GUI playback from the playhead.",
         description="Needs a connected browser. Empty timeline -> invalid_state.",
         params=obj({}), read_only=False, activity=lambda p, r: "Play")
def play(ctx, p):
    if project_duration(ctx.project) <= 0:
        raise CommandError("invalid_state", "The timeline is empty; add clips before playing.")
    return _ui(ctx, playing=True)


@command("pause", category="ui", summary="Pause playback in the GUI.",
         description="The playhead stays where playback stopped.",
         params=obj({}), read_only=False, activity=lambda p, r: "Pause")
def pause(ctx, p):
    return _ui(ctx, playing=False)


@command("get_ui_state", category="ui",
         summary="Read the GUI playhead, selection and playing flag.",
         description="As last reported by the browser (a few updates per second).",
         params=obj({}), activity=lambda p, r: "Read UI state")
def get_ui_state(ctx, p):
    return {"ui": dict(ctx.store.ui)}
