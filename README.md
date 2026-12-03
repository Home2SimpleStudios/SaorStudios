# Saor Studios

Saor Studios is an open-source (MIT) video editor that runs in your browser and
that an AI agent can fully control over the [Model Context
Protocol](https://modelcontextprotocol.io). It is aimed at the kind of editing
people do in Camtasia: screen recordings, titles, callouts, zoom-and-pan,
trims and transitions, then an MP4. What makes it different: the GUI and the
agent use **one command layer**. Every click in the editor is a named command,
and every command is also an MCP tool, so an agent can do everything the GUI
can — and you watch its edits appear live in the editor while it works, with
undo for every step.

*Saor* (say "seer") is Irish for a craftsman or wright, and also for "free".
The package and the command are just `saor`.

It is a small local Python server (FastAPI + FFmpeg + Pillow) and a plain
JavaScript front-end with no build step. There is no TypeScript anywhere.

> Status: version 0.1.0, first public release. Read
> [Status and known limitations](#status-and-known-limitations) before relying on it.

## Features

**Editing**
- Multi-track timeline: tracks are layers (bottom to top), clips never overlap on a track.
- Move, trim, split (razor), ripple delete, duplicate, multi-select, snapping to edges, playhead and markers.
- Clip speed 0.1×–10× with pitch preserved; detach a video's audio into its own clip.
- Per-clip volume (0–200 %), mute, linear audio fades; mute / hide / lock per track.
- Position, scale, rotation, opacity and crop, with on-stage handles; brightness, contrast, saturation and blur.
- Markers, unlimited projects in a workspace, autosave, undo/redo (200 steps).

**Titles and shapes**
- Text clips with bundled fonts (Inter, Crimson Text, IBM Plex Mono, Bebas Neue), weight, italic,
  alignment, line height, wrapping, background box, outline and drop shadow; edit text in place on the stage.
- Rectangles, ellipses, lines and arrows with fill, outline and corner radius.

**Animation**
- Keyframes on x, y, scale, rotation and opacity with linear, ease-in, ease-out, ease-in-out and hold easing.
- **Zoom-and-pan**: zoom into a point of a screen recording and back out in one step (`add_zoom`).
- In/out transitions per clip: fade, zoom, slide left/right/up/down. A cross-dissolve is two clips
  on two tracks with a fade-out over a fade-in.

**Recording**
- Record screen, camera and microphone from the browser; the recording is uploaded and placed on the timeline.

**Import and export**
- Import anything FFmpeg reads: local files (drag and drop or a path), or http(s) URLs. Formats the
  browser cannot play (e.g. HEVC, ProRes) get a preview proxy automatically; export always uses the original.
- Export MP4 (H.264 + AAC), WebM (VP9 + Opus) or animated GIF; choose size, frame rate, quality and range.
- Pictures and video with transparency (PNG, WebM with alpha) keep it on the timeline and in the export.

**Graphics from HTML**
- `import_html` draws a web page (markup, a file or a URL) with the Chrome or Edge already on the
  machine and imports the result: one transparent image; one image per element (*layers*), each
  with the position and scale that put it back where it sat on the page, ready to animate with
  keyframes; or a video stepped frame by frame, opaque or with transparency.
- CSS animations, transitions and SVG animations are stepped, never played, so every frame shows
  the exact page time. The bundled text-clip fonts work in the page by family name.

**Agent control (MCP)**
- One MCP tool per editor command (54 today), generated from the command registry with JSON Schemas
  and read-only/destructive hints.
- `render_frame` returns the composited frame as an image, so a multimodal agent can look at its work.
- `get_audio_levels` measures the export's mix (peak and RMS in dBFS per time window), so an agent can
  check volumes, fades and cuts without listening.
- `get_guide` returns the agent guide (data-model cheat-sheet and worked examples) as a tool result,
  so it reaches clients that give the model tools but not resources.
- Every agent command appears in the editor's Activity feed; the top bar shows when an agent is editing.
- Streamable HTTP endpoint at `/mcp`, plus a stdio proxy (`saor mcp`) for clients that only launch stdio servers.

**Interface**
- Dark theme by default, and a designed light theme; switch in the top bar.
- Keyboard shortcuts for playback, editing, tools and zoom.

## Requirements

- **Python 3.10 or newer** (developed and tested with 3.11).
- **FFmpeg and ffprobe on `PATH`.** Tested with FFmpeg 7.1. The code asks for FFmpeg 6 or newer
  and has a code path for versions before 7, but only 7.1 has been tested. Without FFmpeg the
  editor still starts; importing media, rendering frames and exporting fail with a message that
  says how to install it. MP4 export needs `libx264` and `aac`, WebM needs `libvpx-vp9` and
  `libopus` (full FFmpeg builds include them).
- **A Chromium-based browser** (Chrome, Edge). Other browsers have not been tested. `import_html`
  runs the same browser headless; it looks in the usual install locations, and the
  `SAOR_BROWSER` environment variable names another executable.
- Node.js 22+ only if you want to run the front-end unit tests.

## Install and run

```
git clone <repository-url> saor
cd saor
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS / Linux
pip install .
saor serve
```

`saor serve` starts the server and opens the editor at **http://127.0.0.1:8760**.
`python -m saor serve` works too.

| option | default | meaning |
|---|---|---|
| `--host HOST` | `127.0.0.1` | bind address (see [Security](#security)) |
| `--port PORT` | `8760` | port |
| `--workspace DIR` | `$SAOR_HOME`, else `~/SaorStudios` | where projects, media copies, caches and exports live |
| `--no-open` | off | do not open a browser tab |

The workspace holds `projects/<id>/project.json` (the project, autosaved after every edit),
`projects/<id>/media/` (uploads, recordings, downloads and copies), `projects/<id>/cache/`
(thumbnails, waveforms, proxies — safe to delete) and `exports/` (default export folder). On
start the last project is reopened.

For development, install in editable mode with the test dependencies:

```
pip install -e ".[dev]"
```

## Connect an AI agent

Start the editor (`saor serve`), then point your MCP client at it.

Claude Code, over HTTP:

```
claude mcp add --transport http saor http://127.0.0.1:8760/mcp
```

Any client that launches stdio servers (for example Claude Desktop) uses the command
`saor mcp`. It forwards to the HTTP endpoint and, if the editor is not running, starts it in
the background:

```json
{ "mcpServers": { "saor": { "command": "saor", "args": ["mcp"] } } }
```

Then ask for an edit, e.g. *"Import C:/Videos/demo.mp4, cut the first 3 seconds, zoom in 2× on the
top-right corner from 0:12 to 0:16, add a title card and export an MP4."* Keep the browser tab open
to watch.

Full setup for other clients, options, the recommended agent workflow and troubleshooting:
[docs/MCP.md](docs/MCP.md). Ready-to-copy client configurations: [examples/mcp/](examples/mcp/).

Cutting vertical shorts from a long recording? The Claude skill in
[skills/saor-shorts/](skills/saor-shorts/) adds the editing judgement the tools cannot supply:
choosing moments from a timed transcript, reframing, captions and a checking routine. Installing it
is described in [docs/MCP.md](docs/MCP.md#skills).

## A short tour

```
┌──────────────────────────── top bar: project · undo/redo · agent status · theme · Record · Export ┐
│ Library              │ Preview (stage + transport)               │ Inspector                       │
│ media · text ·       │ drag clips on the stage to move, scale,   │ the selected clip's properties: │
│ shapes · transitions │ rotate; double-click text to edit it      │ transform, crop, effects, text, │
│ · activity           │                                           │ audio, timing, transitions,     │
│                      │                                           │ animation; project settings     │
├──────────────────────┴───────────────────────────────────────────┴─────────────────────────────────┤
│ Timeline: toolbar (tools, snapping, markers, zoom) · ruler · tracks with clips                       │
└─────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

- **Library** — your media (import button, drop zone, or drop files anywhere on the window), text,
  shape and transition presets. Drag an item onto the timeline or the stage, or double-click / click
  to add it at the playhead.
- **Preview** — the composited frame at the playhead, drawn live in the browser by the same rules
  the exporter uses.
- **Inspector** — edits the selection; with nothing selected it shows the project settings
  (name, frame size, frame rate, background). Diamond buttons add keyframes at the playhead.
- **Timeline** — drag clips to move them, drag their edges to trim, right-click for clip, track and
  marker actions.
- **Activity** (library tab) — every command run by you, an agent or a script, with errors. The
  "Connect an AI agent" card there shows the MCP URL and the setup command. Click the card's title
  to fold it away; the editor remembers that.

Main keyboard shortcuts (Mod = Ctrl, or Cmd on macOS; press `?` in the editor for the full list):

| keys | action |
|---|---|
| Space | play / pause |
| ← / → (Shift: 1 s) | previous / next frame |
| Home / End | go to start / end |
| Mod+Z, Mod+Shift+Z or Ctrl+Y | undo, redo |
| S | split at the playhead |
| Delete (Shift+Delete) | delete selected clips (ripple delete) |
| Mod+D | duplicate |
| Mod+A, Esc | select all, clear selection |
| Alt+arrows (Alt+Shift: 10 px) | nudge selected clips 1 px |
| V, C, H | select, razor, hand tool |
| N | toggle snapping |
| M | add a marker |
| + / −, Shift+Z | zoom timeline in / out, zoom to fit |
| Mod+E, Mod+O, Shift+R | export, projects, record |

## How it works

```
 Browser GUI (Preact + htm, no build)            AI agent (MCP client)
        │ POST /api/command   ▲ WebSocket push         │ /mcp (HTTP)  or  saor mcp (stdio)
        ▼                     │                        ▼
 ┌──────────────────────────────────────────────────────────────┐
 │ saor serve: Store.execute(name, params)                │
 │   registry of commands (JSON Schema) ─ also the MCP tool list │
 │   undo history · autosave · activity log · background jobs    │
 │   media (ffprobe, proxies) · render (FFmpeg filter graph)     │
 └──────────────────────────────────────────────────────────────┘
```

1. The server owns the project, a plain JSON document saved in the workspace.
2. Every edit — a GUI drag, an HTTP call or an MCP tool call — is a named command with JSON params,
   validated against the command's schema and run by `Store.execute`.
3. After each edit the server pushes the whole project to every browser over a WebSocket, so the
   GUI shows agent edits immediately.
4. MCP tools are generated from the same registry, so the agent and the GUI cannot drift apart.
5. The preview draws frames in the browser (Canvas 2D); export and `render_frame` build an FFmpeg
   filter graph. Both follow one written rendering spec, and the shared maths (`timing.py` /
   `timing.js`) is checked against one set of test vectors.

Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (data model, rendering spec, command
catalogue, HTTP/WebSocket contract), [docs/DESIGN.md](docs/DESIGN.md) (UI tokens and kit),
[docs/MCP.md](docs/MCP.md) (agent setup).

## Project layout

```
saor/
  cli.py, config.py, app.py   command line, configuration, service wiring
  ffmpeg.py                   the one place that runs ffmpeg / ffprobe
  core/                       project model, commands, undo, workspace, normative timing maths (pure Python)
  server/                     FastAPI app, WebSocket hub, local-only request checks
  media/                      import, probing, HTML drawing, thumbnails, waveforms, proxies, uploads
  render/                     frame rendering, export jobs, text/shape rasterising, bundled fonts
  mcp/                        MCP server and stdio proxy
  web/                        the front-end: index.html, css/, js/ (plain ES modules), vendor/
docs/                         architecture, design system, MCP guide
examples/mcp/                 MCP client configurations
skills/                       Claude skills that drive the editor (saor-shorts: shorts from a long recording)
tests/                        pytest suite; tests/js/ front-end unit tests (node --test)
```

## Development

```
pip install -e ".[dev]"
python -m pytest -q                   # Python tests; FFmpeg tests are skipped if it is not on PATH
node --test "tests/js/*.test.js"      # front-end unit tests (Node 22+, no npm install)
```

There is no build step: edit a file under `saor/web/` and reload the browser.

**Adding a command** is one decorated function: declare it with `@command(...)` in the right
module under `saor/core/commands/` (or `media/commands.py`, `render/commands.py`) with a
JSON Schema for its params and a description written for an agent. It is then available at
`POST /api/command`, listed at `GET /api/commands`, and exposed as an MCP tool automatically — no
MCP code to write. The GUI calls it with `api.command(name, params)`. See
[docs/ARCHITECTURE.md §11](docs/ARCHITECTURE.md#11-where-things-live-and-how-to-extend) for
commands, clip properties, transitions, fonts and UI sections, and
[CONTRIBUTING.md](CONTRIBUTING.md) for the ground rules.

## Status and known limitations

- **Version 0.1.0.** Built and used on Windows 11 with FFmpeg 7.1 and a Chromium-based browser.
  The automated tests also pass in CI on Linux and macOS (`.github/workflows/ci.yml`), but nobody
  has used the editor by hand there. Firefox and Safari are untested.
- **What is tested.** Automated tests measure the exported video and audio (geometry, animation,
  effects, audio levels, fades and speed) and unit-test the front-end logic. The browser preview
  was compared with the server render: boxes match within 1 px; glyph anti-aliasing differs
  slightly; stroked text can sit about 1 px off horizontally.
- **Not verified:** preview audio by ear; screen, camera and microphone recording with real capture
  devices (the pipeline was exercised with synthetic streams); a real mouse drag-and-drop from the
  library (exercised with dispatched drag events); real MCP clients such as Claude Code or Claude
  Desktop (the official MCP SDK client and raw JSON-RPC were used).
- **Preview vs. export.** Preview playback can trail the clock by up to about two frames; export is
  frame-exact.
- **Scope.** Transitions are per-clip in/out effects (a cross-dissolve is two clips on two tracks).
  There are no captions or transcription, no cursor effects and no nested timelines.
- **HTML graphics.** `import_html` has been run with Chrome and Edge on Windows, and by the
  automated tests with the browser on CI's Linux and macOS machines. A page's timers,
  `requestAnimationFrame` loops and `<video>` elements are not stepped (script-driven motion needs
  a `renderAt(seconds)` function on the page). Drawing is about 8 frames per second at 1080p and
  one call draws at most 900 frames. There is no button for it in the editor yet: it is a command
  (MCP or HTTP) only. Transparent video previews in Chromium-based browsers; thumbnails of
  transparent video show it without its transparency.
- **Media files.** Asset paths are stored as absolute paths: moving or renaming source media breaks
  the link (import with `copy: true`, or upload, to keep a copy in the workspace). Deleting an asset
  or a project never deletes your own media files — only copies inside the workspace.
- **Security.** The server binds to localhost by default and has **no authentication**. See below.
- **Performance** (measured on the development machine): a server-rendered frame takes about
  0.5–1 s; a 10 s 1080p30 MP4 export takes about 9 s.

## Security

By default Saor Studios listens on `127.0.0.1` only, refuses requests addressed to other host names
(DNS-rebinding protection) and refuses browser requests from other websites. There is no login.
`--host 0.0.0.0` (or `SAOR_ALLOWED_HOSTS`) makes the editor and its MCP endpoint reachable
from other machines; anyone who can reach the port can then edit or delete your projects, import
files the server can read and write exports where it can write. Use that only on a trusted network
— see [LAN mode in docs/MCP.md](docs/MCP.md#lan-mode-no-authentication).

`import_html` opens the page it is given in a headless browser with a throwaway profile: the
page's scripts run, it can load from the network, and a local page can show local files. Give it
pages you would be willing to open in your own browser.

## Roadmap ideas (not implemented)

None of these exist yet; they are directions, not promises.

- Captions and transcription.
- More transition types, including true cross-clip transitions on one track.
- Cursor effects for screen recordings (highlight, click rings, smoothing).
- Nested timelines / compound clips.
- Relinking moved media.

## Licence and credits

Saor Studios is released under the [MIT License](LICENSE). Contributions are accepted under the same
licence.

It bundles Preact, htm, the Inter variable font, Lucide icon paths, and the Inter, Crimson Text,
IBM Plex Mono and Bebas Neue fonts for text clips, each under its own licence; it depends on
FastAPI, Uvicorn, python-multipart, Pillow, the MCP Python SDK, HTTPX and websockets, and uses
FFmpeg and, for `import_html`, your own Chromium-based browser (neither is bundled). Details and licence texts: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
