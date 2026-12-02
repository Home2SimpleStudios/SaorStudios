"""Tiny JSON Schema helpers and validator.

Command params and clip fields are declared as plain JSON Schema dicts (so the
same dict is served to the GUI and published as an MCP tool input schema).
The helpers below only exist to keep those dicts short and to make sure every
property has a description.

The validator supports exactly the subset the helpers produce: type (one or a
list), enum, minimum/maximum/exclusiveMinimum, minLength/maxLength, pattern,
properties/required/additionalProperties, items/minItems/maxItems. It reports
every problem with a JSON-path-like location and the allowed range, because the
reader is often an AI agent that will retry with corrected params.

Two private keywords, `_minimum` and `_maximum`, are limits that are enforced
but not published: `published()` (used by `Registry.catalogue()`) leaves them
out. They hold the sanity caps on times and positions (`seconds()`, `pixels()`),
which no agent needs to read and which would cost tool-list bytes on every
command that takes a time.
"""

import copy
import json
import re

ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
COLOR_PATTERN = r"^#([0-9a-fA-F]{6}|[0-9a-fA-F]{8})$"
MAX_SECONDS = 1_000_000    # cap on any time or length, s (enforced, not published)
MAX_PX = 100_000           # cap on any position, project px (enforced, not published)
PRIVATE_KEYWORDS = ("_minimum", "_maximum")


# ---------------------------------------------------------------- helpers

def _base(type_, description, default, extra):
    """description=None leaves it out (allowed for nested fields whose key and range say it all)."""
    schema = {"type": type_}
    if description:
        schema["description"] = description
    if default is not None:
        schema["default"] = default
    schema.update({k: v for k, v in extra.items() if v is not None})
    return schema


def num(description, minimum=None, maximum=None, default=None, exclusive_minimum=None):
    return _base("number", description, default,
                 {"minimum": minimum, "maximum": maximum, "exclusiveMinimum": exclusive_minimum})


def seconds(description, minimum=0, default=None, exclusive_minimum=None, signed=False):
    """A time or length in seconds, capped at MAX_SECONDS (and at -MAX_SECONDS when `signed`).
    The cap is enforced but not published; `minimum` / `exclusive_minimum` are published."""
    if signed or exclusive_minimum is not None:
        minimum = None
    schema = num(description, minimum, None, default, exclusive_minimum)
    if signed:
        schema["_minimum"] = -MAX_SECONDS
    schema["_maximum"] = MAX_SECONDS
    return schema


def pixels(description, default=None):
    """A position in project px, within -MAX_PX..MAX_PX (enforced, not published)."""
    schema = num(description, default=default)
    schema.update(_minimum=-MAX_PX, _maximum=MAX_PX)
    return schema


def integer(description, minimum=None, maximum=None, default=None):
    return _base("integer", description, default, {"minimum": minimum, "maximum": maximum})


def string(description, enum=None, pattern=None, default=None, min_length=None, max_length=None):
    return _base("string", description, default,
                 {"enum": enum, "pattern": pattern, "minLength": min_length, "maxLength": max_length})


def boolean(description, default=None):
    return _base("boolean", description, default, {})


def color(description, default=None):
    return string(description + " CSS hex colour '#rrggbb' or '#rrggbbaa'.", pattern=COLOR_PATTERN, default=default)


def hex_color(description=None, default=None):
    """Colour without the format hint (for schemas that state the colour format once, at the top)."""
    return string(description, pattern=COLOR_PATTERN, default=default)


def ident(description):
    return string(description, pattern=ID_PATTERN)


def ref(description=None):
    """Id of an existing object. No pattern: an unknown id fails the lookup with not_found
    (which lists the valid ids), and the pattern would only bloat the tool list."""
    return string(description)


def array(items, description, min_items=None, max_items=None):
    return _base("array", description, None, {"items": items, "minItems": min_items, "maxItems": max_items})


def obj(properties, required=(), description=None, additional=False):
    schema = {"type": "object", "properties": properties, "additionalProperties": additional}
    if required:
        schema["required"] = list(required)
    if description:
        schema["description"] = description
    return schema


def nullable(schema):
    """Allow `null` in addition to the schema's type (used for optional sub-objects)."""
    out = dict(schema)
    types = out["type"] if isinstance(out["type"], list) else [out["type"]]
    out["type"] = types + ["null"]
    return out


def defaults_of(schema):
    """Top-level defaults of an object schema, as a fresh dict."""
    return {k: copy.deepcopy(p["default"]) for k, p in schema.get("properties", {}).items() if "default" in p}


def published(schema):
    """The schema as published to agents and the GUI: a copy without the private keywords.

    Only keyword positions are filtered (the schema itself, each property schema,
    `items`); property names are never touched.
    """
    out = {k: v for k, v in schema.items() if k not in PRIVATE_KEYWORDS}
    if isinstance(out.get("properties"), dict):
        out["properties"] = {name: published(prop) for name, prop in out["properties"].items()}
    if isinstance(out.get("items"), dict):
        out["items"] = published(out["items"])
    return out


# ---------------------------------------------------------------- validator

_PY_TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "integer": lambda v: (isinstance(v, int) and not isinstance(v, bool)) or (isinstance(v, float) and v.is_integer()),
}


def _json(value):
    """A value as the agent sent it: JSON spelling (null, true, false), strings as they are."""
    return value if isinstance(value, str) else json.dumps(value, default=repr)


def _show(value):
    text = f"'{value}'" if isinstance(value, str) else _json(value)
    return text if len(text) <= 60 else text[:57] + "..."


def validate(schema, value, path="params"):
    """Return a list of human-readable problems (empty when valid)."""
    errors = []
    _check(schema, value, path, errors)
    return errors


def _check(schema, value, path, errors):
    types = schema.get("type")
    if types is not None:
        types = types if isinstance(types, list) else [types]
        if not any(_PY_TYPES[t](value) for t in types):
            errors.append(f"{path}: expected {' or '.join(types)}, got {_show(value)}")
            return
    if value is None:
        return
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: {_show(value)} is not one of {', '.join(map(_json, schema['enum']))}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        lo, hi = schema.get("minimum", schema.get("_minimum")), schema.get("maximum", schema.get("_maximum"))
        rng = f" (allowed range {lo if lo is not None else '-inf'}..{hi if hi is not None else 'inf'})"
        if lo is not None and value < lo:
            errors.append(f"{path}: {value} is below the minimum {lo}{rng}")
        if hi is not None and value > hi:
            errors.append(f"{path}: {value} is above the maximum {hi}{rng}")
        ex = schema.get("exclusiveMinimum")
        if ex is not None and value <= ex:
            errors.append(f"{path}: {value} must be greater than {ex}")
        if value != value or value in (float("inf"), float("-inf")):
            errors.append(f"{path}: must be a finite number")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{path}: must be at least {schema['minLength']} characters")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"{path}: must be at most {schema['maxLength']} characters")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append(f"{path}: {_show(value)} does not match pattern {schema['pattern']}")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{path}: needs at least {schema['minItems']} item(s)")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{path}: allows at most {schema['maxItems']} item(s)")
        if "items" in schema:
            for i, item in enumerate(value):
                _check(schema["items"], item, f"{path}[{i}]", errors)
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}: missing required field '{key}'")
        for key, item in value.items():
            if key in props:
                _check(props[key], item, f"{path}.{key}", errors)
            elif schema.get("additionalProperties") is False:
                errors.append(f"{path}: unknown field '{key}'; valid fields are: {', '.join(props)}")
