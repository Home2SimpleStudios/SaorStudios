import base64
import json

import pytest

from saor.core import commands  # noqa: F401  (registers core commands)
from saor.core.errors import CommandError
from saor.core.registry import REGISTRY, Registry, image_result
from saor.core.schema import array, integer, num, obj, string, validate


def make_registry():
    reg = Registry()

    @reg.command("set_level", category="clips", summary="Set a level.",
                 params=obj({
                     "level": num("Level.", 0, 1),
                     "mode": string("Mode.", enum=["a", "b"], default="a"),
                     "tags": array(string("Tag."), "Tags."),
                     "count": integer("Count.", 1, 5),
                 }, required=["level"]))
    def set_level(ctx, p):
        return p

    return reg


def test_defaults_are_filled():
    reg = make_registry()
    params = reg.validate_params(reg.get("set_level"), {"level": 0.5})
    assert params == {"level": 0.5, "mode": "a"}


@pytest.mark.parametrize("params, fragment", [
    ({}, "missing required field 'level'"),
    ({"level": 2}, "above the maximum 1 (allowed range 0..1)"),
    ({"level": "x"}, "expected number"),
    ({"level": True}, "expected number"),
    ({"level": 0.1, "mode": "c"}, "not one of a, b"),
    ({"level": 0.1, "tags": ["ok", 3]}, "params.tags[1]: expected string"),
    ({"level": 0.1, "count": 2.5}, "expected integer"),
    ({"level": 0.1, "levle": 1}, "unknown field 'levle'; valid fields are: level, mode, tags, count"),
])
def test_validation_messages(params, fragment):
    reg = make_registry()
    with pytest.raises(CommandError) as info:
        reg.validate_params(reg.get("set_level"), params)
    assert info.value.code == "invalid_params"
    assert fragment in info.value.message


def test_validation_messages_use_json_spellings():
    schema = obj({"kind": string("Kind.", enum=["a", None]), "flag": num("Flag.")}, required=["kind"])
    problems = validate(schema, {"kind": "c", "flag": True}) + validate(schema, {"kind": [None, False]})
    assert problems == ["params.kind: 'c' is not one of a, null", "params.flag: expected number, got true",
                        "params.kind: expected string, got [null, false]"]


def test_unknown_command_suggests_close_names():
    with pytest.raises(CommandError) as info:
        make_registry().get("set_levl")
    assert info.value.code == "unknown_command"
    assert "set_level" in info.value.message


@pytest.mark.parametrize("name, params", [
    ("BadName", obj({})),
    ("ok_name", obj({"x": {"type": "number"}})),          # missing description
    ("ok_name", {"type": "string", "description": "x"}),  # params must be an object
])
def test_registration_rules(name, params):
    with pytest.raises(ValueError):
        Registry().command(name, category="clips", summary="s", params=params)(lambda c, p: None)


def test_duplicate_registration_rejected():
    reg = make_registry()
    with pytest.raises(ValueError):
        reg.command("set_level", category="clips", summary="again")(lambda c, p: None)


def test_core_catalogue_is_complete_and_serialisable():
    catalogue = REGISTRY.catalogue()
    names = {c["name"] for c in catalogue}
    assert set(CORE_COMMANDS) <= names
    json.dumps(catalogue)
    for c in catalogue:
        assert c["summary"] and c["params"]["type"] == "object"
        assert not (c["readOnly"] and c["mutates"])
        assert not (c["undoable"] and not c["mutates"])


CORE_COMMANDS = {
    # name: (mutates, undoable, readOnly, destructive)
    "new_project": (True, False, False, False), "open_project": (True, False, False, False),
    "list_projects": (False, False, True, False), "delete_project": (False, False, False, True),
    "update_project": (True, True, False, False), "get_project": (False, False, True, False),
    "get_timeline": (False, False, True, False),
    "add_track": (True, True, False, False), "update_track": (True, True, False, False),
    "move_track": (True, True, False, False), "remove_track": (True, True, False, False),
    "add_clip": (True, True, False, False), "add_text": (True, True, False, False),
    "add_shape": (True, True, False, False), "update_clip": (True, True, False, False),
    "move_clip": (True, True, False, False), "move_clips": (True, True, False, False),
    "trim_clip": (True, True, False, False), "split_clip": (True, True, False, False),
    "remove_clips": (True, True, False, False), "duplicate_clips": (True, True, False, False),
    "set_clip_speed": (True, True, False, False), "detach_audio": (True, True, False, False),
    "get_clip": (False, False, True, False),
    "set_keyframe": (True, True, False, False), "remove_keyframe": (True, True, False, False),
    "clear_keyframes": (True, True, False, False), "add_zoom": (True, True, False, False),
    "set_transition": (True, True, False, False), "rename_project": (True, False, False, False),
    "add_marker": (True, True, False, False), "update_marker": (True, True, False, False),
    "remove_marker": (True, True, False, False),
    "undo": (True, False, False, False), "redo": (True, False, False, False),
    "batch": (True, True, False, False),
    "set_playhead": (False, False, False, False), "select_clips": (False, False, False, False),
    "play": (False, False, False, False), "pause": (False, False, False, False),
    "get_ui_state": (False, False, True, False),
}


CORE_CATALOGUE_BUDGET = 38_000   # bytes of json.dumps(catalogue) for the core commands (was 60 KB)
FULL_CATALOGUE_BUDGET = 50_000   # whole tool list incl. media/render/mcp commands (was 70 KB)


def test_core_catalogue_stays_lean():
    """Every MCP agent loads the tool list into its context; keep it small."""
    core = [c for c in REGISTRY.catalogue() if c["name"] in CORE_COMMANDS]
    size = len(json.dumps(core))
    assert size <= CORE_CATALOGUE_BUDGET, f"core catalogue is {size} bytes (budget {CORE_CATALOGUE_BUDGET})"
    # The clip-field schema is published once (update_clip.patch); other places point to it.
    assert REGISTRY.get("add_clip")["params"]["properties"]["props"]["properties"] == {}
    assert REGISTRY.get("add_text")["params"]["properties"]["style"]["properties"] == {}
    assert "fontFamily" in REGISTRY.get("update_clip")["params"]["properties"]["patch"]["properties"]["text"]["properties"]


def test_full_catalogue_stays_lean(services):
    size = len(json.dumps(services.registry.catalogue()))
    assert size <= FULL_CATALOGUE_BUDGET, f"catalogue is {size} bytes (budget {FULL_CATALOGUE_BUDGET})"


def test_id_params_may_omit_descriptions_others_may_not():
    reg = Registry()
    reg.command("ok", category="clips", summary="s.", params=obj({"clipId": string(None)}))(lambda c, p: None)
    with pytest.raises(ValueError):
        reg.command("bad", category="clips", summary="s.", params=obj({"time": num(None)}))(lambda c, p: None)


def test_unknown_command_message_is_transport_neutral():
    with pytest.raises(CommandError) as info:
        REGISTRY.get("explode")
    assert "/api" not in info.value.message and "tool" in info.value.message


@pytest.mark.parametrize("name", sorted(CORE_COMMANDS))
def test_core_command_flags_and_docs(name):
    spec = REGISTRY.get(name)
    assert (spec["mutates"], spec["undoable"], spec["readOnly"], spec["destructive"]) == CORE_COMMANDS[name]
    assert spec["summary"].endswith(".") and len(spec["summary"]) <= 120
    assert spec["description"], f"{name} needs a description for agents"
    assert callable(spec["activity"]), f"{name} needs an activity summary"


def test_image_result_convention():
    result = image_result(b"\x89PNG", time=1.5)
    assert result["image"]["mimeType"] == "image/png"
    assert base64.b64decode(result["image"]["data"]) == b"\x89PNG"
    assert result["time"] == 1.5
