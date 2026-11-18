"""Timeline markers: labelled points in time (chapters, notes, cut points). Kept sorted by time."""

from ..errors import CommandError, not_found
from ..model import claim_id
from ..registry import command
from ..schema import ID_PATTERN, hex_color, num, obj, ref, string


def _find_marker(project, marker_id):
    for marker in project["markers"]:
        if marker["id"] == marker_id:
            return marker
    raise not_found("marker", marker_id, (m["id"] for m in project["markers"]))


def _sort(project):
    project["markers"].sort(key=lambda m: m["time"])


@command(
    "add_marker", category="markers",
    summary="Add a labelled marker at a timeline time.",
    description="Markers label points (chapters, notes, cut points); they do not affect the video.",
    params=obj({
        "time": num("Timeline seconds.", 0, 1_000_000),
        "label": string("Short text.", max_length=200, default=""),
        "color": hex_color("'#rrggbb' or '#rrggbbaa'.", default="#f5a524"),
        "id": string("Optional id for the new marker (for batch).", pattern=ID_PATTERN),
    }, required=["time"]),
    mutates=True,
    activity=lambda p, r: f"Marker \"{p['label']}\" at {p['time']:g}s",
)
def add_marker(ctx, p):
    marker = {"id": claim_id(ctx.project, p.get("id"), "marker"), "time": p["time"],
              "label": p["label"], "color": p["color"]}
    ctx.project["markers"].append(marker)
    _sort(ctx.project)
    return {"markerId": marker["id"]}


@command(
    "update_marker", category="markers",
    summary="Move, relabel or recolour a marker.",
    description="Only the fields in `patch` change; markers stay sorted by time.",
    params=obj({
        "markerId": ref(),
        "patch": obj({"time": num(None, 0, 1_000_000), "label": string(None, max_length=200),
                      "color": hex_color()}, description="At least one field, as in add_marker."),
    }, required=["markerId", "patch"]),
    mutates=True,
    activity=lambda p, r: f"Updated marker {p['markerId']}: {', '.join(p['patch'])}",
)
def update_marker(ctx, p):
    marker = _find_marker(ctx.project, p["markerId"])
    if not p["patch"]:
        raise CommandError("invalid_params", "patch is empty; give time, label and/or color.")
    marker.update(p["patch"])
    _sort(ctx.project)
    return {"markerId": marker["id"]}


@command(
    "remove_marker", category="markers",
    summary="Delete a marker.",
    description="Undoable.",
    params=obj({"markerId": ref()}, required=["markerId"]),
    mutates=True,
    activity=lambda p, r: f"Removed marker {p['markerId']}",
)
def remove_marker(ctx, p):
    ctx.project["markers"].remove(_find_marker(ctx.project, p["markerId"]))
    return {"markerId": p["markerId"]}
