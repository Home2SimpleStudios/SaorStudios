"""The MCP server: every registered command is an MCP tool, generated from the registry.

There is deliberately no per-tool code here (get_guide, in commands.py, is an
ordinary registered command). `list_tools` reads
`services.registry.catalogue()` on every call and `call_tool` hands the call to
`services.store.execute(..., source="mcp")`, so the GUI, the HTTP API and MCP
agents run exactly the same commands with the same validation, undo and
activity log.
"""

import json
from pathlib import Path

import mcp_types as types
from mcp.server.lowlevel import Server
from mcp.shared.exceptions import MCPError

from .. import __version__
from ..core.errors import CommandError

GUIDE_PATH = Path(__file__).with_name("guide.md")

INSTRUCTIONS = """\
Saor Studios is a video editor running on the user's machine; the user watches its GUI update live while you work.
Every tool is an editor command; every project edit is undoable (`undo`, `redo`).

Model: one current project = assets (imported media) + tracks + markers. Tracks are layers: index 0 is the BOTTOM,
the last track is drawn on top. Each track holds non-overlapping clips. Clip types: video, audio, image (need an
assetId), text, shape. Units: time in seconds (float); positions/sizes in project pixels, origin top-left, y down;
a clip's x/y is its CENTRE (default: frame centre); rotation in degrees clockwise; colours '#rrggbb' or '#rrggbbaa'.
Keyframe times are seconds from the clip start.
SCALE: 1 = media FITTED TO THE FRAME, not the file's pixel size. A 400x200 image is 1920 px wide at scale 1 in a
1920x1080 project, so 200 px wide is scale 0.104167. Clip results (add_clip, add_text, add_shape, update_clip,
get_clip) report the drawn `box` {left, top, width, height} in project px: size and place from it.

The open project may hold the user's work. If it is empty, reuse it (`update_project` sets name and size); if not,
start unrelated work with `new_project` and never resize or rename it unasked.

Recommended loop:
1. `get_timeline` - compact summary of the project, tracks, clips (with ids) and the GUI state. Start here.
2. Edit. Prefer ONE `batch` for multi-step edits: it is atomic and a single undo step. Pass your own `id` to
   creation commands (e.g. add_track/add_clip {"id": "title"}); ids are permanent, so any later command can use them.
3. `render_frame` {time} returns a PNG of the composited frame - look at your work before moving on.
   `get_audio_levels` {start, end} measures the mixed sound (peak/rms dBFS per window) - check volumes, fades and
   cuts with it, and tell the user the sound was measured, not listened to.
4. `export_video` starts a background export and returns a jobId; poll `get_export_status` until status is done
   (outputPath) or failed (error). Leave out `outputPath` unless the user named a place.

The user's GUI: `get_ui_state` tells you their playhead and selection (\"this clip\" usually means the selection);
`set_playhead` and `select_clips` move their view to show what you changed.
Results may carry `warnings`: the edit was made, but likely not as you meant. Always read them.
Errors are written for you: they name what was wrong, the valid range or ids, and which command fixes it.
Before your first multi-step edit, call `get_guide` once (or read the resource saor://guide): it is the data-model
cheat-sheet with worked examples."""

RESOURCES = {
    "saor://project": ("project", "Current project", "The full current project document (JSON), with its revision.",
                             "application/json"),
    "saor://timeline": ("timeline", "Timeline summary", "Compact timeline summary (same as the get_timeline tool).",
                              "application/json"),
    "saor://guide": ("guide", "Agent guide", "Data-model cheat-sheet and worked editing examples for agents.",
                           "text/markdown"),
}


def read_guide():
    """The agent guide (Markdown): the saor://guide resource and the get_guide command."""
    return GUIDE_PATH.read_text(encoding="utf-8")


def build_server(services):
    """Build the low-level MCP server bound to `services` (registry + store)."""

    async def list_tools(ctx, params):
        return types.ListToolsResult(tools=[tool_from_command(c) for c in services.registry.catalogue()])

    async def call_tool(ctx, params):
        try:
            result = await services.store.execute(params.name, params.arguments or {}, source="mcp")
        except CommandError as err:
            return error_result(err)
        return tool_result(result)

    async def list_resources(ctx, params):
        return types.ListResourcesResult(resources=[
            types.Resource(uri=uri, name=name, title=title, description=desc, mime_type=mime)
            for uri, (name, title, desc, mime) in RESOURCES.items()
        ])

    async def read_resource(ctx, params):
        uri = str(params.uri)
        if uri not in RESOURCES:
            raise MCPError(types.INVALID_PARAMS, f"Unknown resource '{uri}'. Available: {', '.join(RESOURCES)}.")
        mime = RESOURCES[uri][3]
        if uri == "saor://guide":
            text = read_guide()
        else:
            command = "get_project" if uri == "saor://project" else "get_timeline"
            try:
                text = json.dumps(await services.store.execute(command, {}, source="mcp"), indent=1)
            except CommandError as err:
                raise MCPError(types.INTERNAL_ERROR, f"{err.code}: {err.message}") from err
        return types.ReadResourceResult(contents=[types.TextResourceContents(uri=uri, mime_type=mime, text=text)])

    return Server(
        "saor", version=__version__, title="Saor Studios",
        description="Browser-based video editor controlled live over MCP.",
        instructions=INSTRUCTIONS,
        on_list_tools=list_tools, on_call_tool=call_tool,
        on_list_resources=list_resources, on_read_resource=read_resource,
    )


def tool_from_command(spec):
    """One registry catalogue entry -> one MCP Tool."""
    description = spec["summary"] + ("\n\n" + spec["description"] if spec["description"] else "")
    return types.Tool(
        name=spec["name"], title=spec["summary"], description=description, input_schema=spec["params"],
        annotations=types.ToolAnnotations(
            read_only_hint=spec["readOnly"], destructive_hint=spec["destructive"],
            idempotent_hint=False, open_world_hint=False,
        ),
    )


def tool_result(result):
    """Command result -> JSON text block (+ image block for `image_result`s) + structured content.

    A `markdown_result` is a document, not data: it is sent as one text block, as
    written, with no structured content, so every client hands the model the same
    readable text.
    """
    result = dict(result or {})
    if isinstance(result.get("markdown"), str):
        return types.CallToolResult(content=[types.TextContent(text=result["markdown"])])
    image = result.pop("image", None)
    content = [types.TextContent(text=json.dumps(result))]
    if isinstance(image, dict):
        content.append(types.ImageContent(data=image["data"], mime_type=image.get("mimeType", "image/png")))
    return types.CallToolResult(content=content, structured_content=result)


def error_result(err):
    """CommandError -> isError result an agent can read and correct itself from."""
    text = f"{err.code}: {err.message}"
    if err.details:
        text += "\nDetails: " + json.dumps(err.details)
    return types.CallToolResult(content=[types.TextContent(text=text)], structured_content={"error": err.to_dict()},
                                is_error=True)
