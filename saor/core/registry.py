"""The command registry: the single list of everything that can be done.

A command is a plain dict built by `@command(...)`. The HTTP API, the GUI and
the MCP server all read the same registry, so an MCP tool exists for every
command by construction.

    @command("add_track", category="tracks",
             summary="Add an empty track on top of the stack.",
             params=obj({"name": string("Track name.")}),
             mutates=True)
    def add_track(ctx, p):
        ...
        return {"trackId": track["id"]}

Handlers receive `(ctx, params)`; params are already validated and have
top-level schema defaults filled in. They may be sync or async and return a
JSON-serialisable dict (see `image_result` for commands that return a picture
and `markdown_result` for commands that return a document).
"""

import base64
import difflib
import re

from .errors import CommandError
from .schema import defaults_of, obj, published, validate

NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
CATEGORIES = ("project", "assets", "tracks", "clips", "animation", "markers",
              "history", "ui", "render", "fonts", "help")


class Registry:
    def __init__(self):
        self.commands = {}

    def command(self, name, *, category, summary, description="", params=None,
                mutates=False, undoable=None, read_only=None, destructive=False, activity=None,
                prepare=None):
        """Decorator that registers a handler. See ARCHITECTURE.md "Commands" for the flags.

        mutates     -- changes the project document (revision bump, autosave, broadcast).
        undoable    -- push an undo snapshot first (default: same as mutates).
        read_only   -- no side effects at all (default: not mutates). UI and export
                       commands are neither mutating nor read-only.
        destructive -- deletes user data or is hard to reverse (MCP destructiveHint).
        activity    -- optional fn(params, result) -> short summary for the activity log.
        prepare     -- optional async fn(services, params) -> data, run BEFORE the store
                       lock is taken (slow I/O such as downloading or probing media);
                       the handler gets the data as ctx.prepared. It must not touch
                       the project.
        """
        def register(handler):
            self.add({
                "name": name, "category": category, "summary": summary,
                "description": description.strip(), "params": params or obj({}),
                "mutates": mutates,
                "undoable": mutates if undoable is None else undoable,
                "readOnly": (not mutates) if read_only is None else read_only,
                "destructive": destructive, "activity": activity, "prepare": prepare,
                "handler": handler,
            })
            return handler
        return register

    def add(self, spec):
        name = spec["name"]
        if not NAME_PATTERN.match(name):
            raise ValueError(f"command name '{name}' must be snake_case")
        if name in self.commands:
            raise ValueError(f"command '{name}' registered twice")
        if spec["category"] not in CATEGORIES:
            raise ValueError(f"command '{name}': unknown category '{spec['category']}'")
        if spec["params"].get("type") != "object":
            raise ValueError(f"command '{name}': params must be an object schema")
        _require_descriptions(spec["params"], name)
        self.commands[name] = spec

    def get(self, name):
        spec = self.commands.get(name)
        if spec is None:
            close = difflib.get_close_matches(str(name), self.commands, n=3)
            hint = f" Did you mean: {', '.join(close)}?" if close else ""
            raise CommandError("unknown_command",
                               f"Unknown command '{name}'.{hint} See the command (tool) list for valid names.")
        return spec

    def validate_params(self, spec, params):
        """Return a new params dict with top-level defaults filled, or raise invalid_params."""
        if params is None:
            params = {}
        if not isinstance(params, dict):
            raise CommandError("invalid_params", f"{spec['name']}: params must be a JSON object")
        schema = spec["params"]
        filled = defaults_of(schema)
        filled.update(params)
        problems = validate(schema, filled)
        if problems:
            raise CommandError("invalid_params", f"{spec['name']}: " + "; ".join(problems[:10]),
                               {"problems": problems})
        return filled

    def catalogue(self):
        """Public description of every command (what /api/commands and MCP publish).
        Params are published without the enforced-but-unpublished limits (schema.published)."""
        keys = ("name", "category", "summary", "description", "params",
                "mutates", "undoable", "readOnly", "destructive")
        return [{**{k: spec[k] for k in keys}, "params": published(spec["params"])}
                for spec in sorted(self.commands.values(), key=lambda s: s["name"])]


def _require_descriptions(schema, name):
    """Every top-level param needs a description, except id references (`clipId`,
    `trackIds`...) whose name says it all. Nested fields may omit one when the key
    and range say it all. Both keep the MCP tool list small."""
    for key, prop in schema.get("properties", {}).items():
        if not prop.get("description") and not re.search(r"Ids?$", key):
            raise ValueError(f"command '{name}': params.{key} needs a description")


def image_result(data, mime_type="image/png", **extra):
    """Result convention for commands that return a picture (e.g. render_frame).

    The image travels base64-encoded under the reserved key "image"; HTTP returns
    the dict as JSON, MCP turns "image" into an ImageContent block and the rest
    into a JSON text block.
    """
    return {"image": {"mimeType": mime_type, "data": base64.b64encode(data).decode("ascii")}, **extra}


def markdown_result(text):
    """Result convention for commands that return a document to read (e.g. get_guide).

    The document travels under the reserved key "markdown"; HTTP returns the dict
    as JSON, MCP sends the document itself as the tool's text, exactly as written,
    so an agent does not read it through JSON escaping.
    """
    return {"markdown": text}


# The process-wide registry. Command modules register into it on import.
REGISTRY = Registry()
command = REGISTRY.command
