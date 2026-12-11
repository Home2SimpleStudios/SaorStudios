# Saor Studios over MCP

Saor Studios' headline feature: an AI agent edits your video through the
[Model Context Protocol](https://modelcontextprotocol.io) while you watch the
editor update live in your browser. Anything you can do in the GUI, the agent
can do — the GUI and the agent call the same commands.

## What the server offers

- **Tools** — one per editor command, generated from the command
  registry, so the list always matches the build you are running. Each tool has
  the command's summary, a description written for agents, a JSON Schema for its
  parameters (ranges, enums, defaults) and the hints `readOnlyHint` /
  `destructiveHint`.
- **Instructions** — a short operating guide sent when a client connects
  (units, coordinates, what scale 1 means, track order, the recommended loop).
- **The agent guide** — the `get_guide` tool returns a longer guide as
  Markdown: data-model cheat-sheet and worked examples (title card,
  zoom-and-pan, cross-dissolve, picture-in-picture, a logo at a set size, a
  vertical short from landscape footage, levels and looks that change
  part-way, lower thirds, graphics from HTML). It is a tool because many clients give the model the tools
  but never show it resources.
- **Resources**
  - `saor://project` — the full current project document (JSON).
  - `saor://timeline` — the compact timeline summary (`get_timeline`).
  - `saor://guide` — the agent guide again, for clients that attach
    resources.
- **Images** — `render_frame` returns the composited frame as an image, so a
  multimodal agent can look at its work.
- **Sound levels** — `get_audio_levels` measures the export's own mix over a
  time range and returns peak and RMS per window in dBFS, as small JSON, so an
  agent can check a volume, a fade or a silent stretch without listening.

Every tool call shows up in the editor's activity log (source `mcp`), and every
edit can be undone with `undo` or Ctrl+Z in the GUI.

Two ways in:

| transport | endpoint | use it for |
|---|---|---|
| Streamable HTTP | `http://127.0.0.1:8760/mcp` | Claude Code and any client that speaks HTTP. Needs `saor serve` running. |
| stdio | `saor mcp` | Clients that only launch stdio servers (Claude Desktop). Forwards to the HTTP endpoint and starts `saor serve` in the background if it is not running. |

## Setup

Start the editor first (it opens the GUI in your browser):

```
saor serve
```

### Claude Code

```
claude mcp add --transport http saor http://127.0.0.1:8760/mcp
```

Add `--scope project` to share it with your team through a `.mcp.json` in the
project root, or write that file yourself
([examples/mcp/claude-code.mcp.json](../examples/mcp/claude-code.mcp.json)):

```json
{
  "mcpServers": {
    "saor": {
      "type": "http",
      "url": "http://127.0.0.1:8760/mcp"
    }
  }
}
```

Prefer stdio (so Claude Code starts the editor for you)?

```
claude mcp add --transport stdio saor -- saor mcp
```

### Claude Desktop

Edit `claude_desktop_config.json` (Settings → Developer → Edit Config) and
restart Claude Desktop
([examples/mcp/claude-desktop.json](../examples/mcp/claude-desktop.json)):

```json
{
  "mcpServers": {
    "saor": {
      "command": "saor",
      "args": ["mcp"]
    }
  }
}
```

If `saor` is installed in a virtual environment that is not on `PATH`,
point `command` at that environment's Python and use
`"args": ["-m", "saor", "mcp"]`
([examples/mcp/claude-desktop-windows-venv.json](../examples/mcp/claude-desktop-windows-venv.json)).

`saor mcp` options:

| option | default | meaning |
|---|---|---|
| `--url URL` | `http://127.0.0.1:8760/mcp` | the HTTP endpoint to forward to |
| `--no-autostart` | off | do not start `saor serve`; print how to start it and exit 1 |

The auto-started server runs without opening a browser tab; open
`http://127.0.0.1:8760/` yourself to watch. It uses the default workspace
(`$SAOR_HOME`, else `~/SaorStudios`); to use another one, set
`SAOR_HOME` to an **absolute** path in the client's server config
(`"env": {"SAOR_HOME": "D:/Videos/SaorStudios"}`) — a relative path would
be resolved against whatever folder the client starts the proxy in. Its log is
`<temp dir>/saor-serve-<port>.log`. A cold start normally takes a few
seconds; the proxy waits up to 60 s on a busy machine. Depending on how the
MCP client manages its child processes, the auto-started server may stop when
the client closes; the next session starts it again.

### Other clients

- Streamable HTTP: point the client at `http://127.0.0.1:8760/mcp` (or
  `/mcp/` — both work, no redirect). The endpoint is stateless and answers
  every POST with a single JSON response; there is no session id and no
  server-to-client stream (`GET` returns 405). Protocol versions from
  2024-11-05 to 2026-07-28 are accepted.
- stdio: run `saor mcp` (or `python -m saor mcp`).

## The tools

| category | tools |
|---|---|
| Project | `get_timeline`, `get_project`, `update_project`, `rename_project`, `new_project`, `open_project`, `list_projects`, `delete_project` |
| Assets | `import_media`, `import_html`, `list_assets`, `rename_asset`, `remove_asset` |
| Tracks | `add_track`, `update_track`, `move_track`, `remove_track` |
| Clips | `add_clip`, `add_text`, `add_shape`, `update_clip`, `get_clip`, `move_clip`, `move_clips`, `trim_clip`, `split_clip`, `duplicate_clips`, `set_clip_speed`, `detach_audio`, `remove_clips` |
| Animation | `set_keyframe`, `remove_keyframe`, `clear_keyframes`, `add_zoom`, `set_transition` |
| Markers | `add_marker`, `update_marker`, `remove_marker` |
| History | `undo`, `redo`, `batch` |
| GUI | `get_ui_state`, `set_playhead`, `select_clips`, `play`, `pause` |
| Render | `render_frame`, `get_audio_levels`, `export_video`, `get_export_status`, `cancel_export`, `list_exports`, `list_fonts` |
| Help | `get_guide` |

Your client's tool list is authoritative; this table is a map.

## Recommended agent workflow

1. **Read the guide** — `get_guide`, once per session, before the first
   multi-step edit.
2. **Look** — `get_timeline` gives the project settings, assets, tracks (index
   0 = bottom layer) with their clips and ids, markers, and the user's playhead
   and selection. Each clip also lists the look and sound fields that differ
   from the defaults (position, scale, flip, opacity, crop, effects, volume,
   fades).
3. **Edit** — prefer one `batch` per logical change: it is all-or-nothing and
   one undo step. Give new tracks/clips your own ids (`"id": "title"`); ids are
   permanent, so later commands, in the batch or after it, can refer to them.
   Each result in a batch is a snapshot taken when that command ran.
4. **Check** — `render_frame {"time": t}` and look at the picture.
   `get_audio_levels {"start": a, "end": b}` measures the sound: one
   `[time, peak, rms]` row per window (default 0.5 s, at most 200 rows), in
   dBFS with -100 for silence. `trackIds` / `clipIds` measure part of the mix
   (the music without the speech). Read levels relative to each other: a volume
   ratio r is 20·log10(r) dB, so 0.15 against 0.6 is −12 dB. Tell the user the
   sound was measured, not listened to.
5. **Show the user** — `set_playhead` / `select_clips` move the GUI to what
   you changed.
6. **Export** — `export_video` returns a `jobId`; poll `get_export_status`
   until `status` is `done` (the job has `outputPath`) or `failed` (the job has `error`);
   `cancel_export` stops it. Exports run one at a time, in the order asked: the
   others stay `queued`, with their place in line in `message`, and start by
   themselves. Without `outputPath` the file goes to the
   workspace's `exports` folder. A range `end` past the timeline is cut to its
   end (with a warning); a `start` at or after the end is `invalid_state`.

Scale 1 is the natural size, which for video and images means fitted to the
frame, not the file's pixel size: a 400x200 image is 1920 px wide at scale 1
in a 1920x1080 project. So the agent does not have to guess sizes, `add_clip`,
`add_text`, `add_shape`, `update_clip` and `get_clip` return `box`
{left, top, width, height}: the rectangle the clip is drawn in at its first
frame, in project pixels, with crop applied (rotation and transitions are not).

Results may carry `warnings` when a call succeeded but probably did not do
what was meant: `set_keyframe` with a time past the clip's end (keyframe times
count from the clip's start), `update_clip` setting a keyframed property's base
value, `export_video` with a range cut to the timeline.

Errors come back as tool results with `isError: true`, written so the agent
can correct itself, e.g.

```
conflict: 2s-3s on track 't1' overlaps clip 'clip_88413a24' ("Text", 0s-5s). Free ranges on this track: 5-end. Use another start, another track, or add_track.
Details: {"blockingClipId": "clip_88413a24", "freeRanges": [[5, null]]}
```

## Example prompts

**Tidy up a screen recording**

> Import C:/Users/me/Videos/demo.mp4, cut the first 3 seconds, zoom in 2x on
> the top-right corner from 0:12 to 0:16, add a "Product tour" title card at
> the start, and export an MP4.

Typical calls: `import_media` → `add_clip` → `trim_clip` → `add_zoom` →
`batch` (title track + text + fade) → `render_frame` at 0:02 and 0:14 →
`export_video` → `get_export_status`.

**Work on what the user has selected**

> Make the selected clip fade in and out, and put a lower third with my name
> under it.

Typical calls: `get_ui_state` (selection) → `get_clip` → `set_transition
{"which": "both"}` → `add_text` with a background → `render_frame`.

**Music under speech**

> Put music.mp3 under the interview at 60 %, drop it to 15 % when the speaker
> starts at 0:05, and fade it out over the last two seconds.

Typical calls: `import_media` → `batch` (two music clips on two tracks, as in
the guide's "A level or a look that changes part-way through") →
`get_audio_levels` with the music's `trackIds` around 0:05 and over the end,
and once with the interview's, to compare → the agent reports the levels as
measured, not listened to.

**Graphics designed in HTML**

> Design a lower third for "Jane Doe, Head of Design" in our brand colours as
> HTML, bring it in as layers, and animate it in over the interview from 0:03
> to 0:08.

Typical calls: `import_html {"html": …, "layers": "[data-layer]", "pixelRatio": 2}`
→ `batch` (a track and an `add_clip` with the returned `props` per layer, then
`set_keyframe` / `set_transition`) → `render_frame`. For a background that
moves by itself, `import_html` with `duration` returns a video instead. The
agent needs Chrome, Edge or Chromium on the machine that runs Saor Studios.

**Review**

> Walk me through the timeline and point out gaps or clips that are cut off.

Typical calls: `get_timeline` → `set_playhead` / `select_clips` on each issue
while explaining → `render_frame` where a picture helps → `get_audio_levels`
with a 0.02 s `window` around each cut, where a word may be cut off.

## Skills

The server teaches mechanics; a skill adds judgement for one kind of job. The
repository ships one:

| skill | for |
|---|---|
| [`saor-shorts`](../skills/saor-shorts/SKILL.md) | A set of vertical shorts (1080x1920, for YouTube Shorts, Reels, TikTok and LinkedIn) from a long landscape recording and its timed transcript: choosing the moments, cut points, reframing, titles and captions, sound, and a frame-by-frame checking routine. It includes notes on Restream split-track downloads. |

To install it for Claude Code, copy the folder into your skills folder: `~/.claude/skills/saor-shorts/`
for every project, or `.claude/skills/saor-shorts/` inside one project. Claude then
uses it when you ask for shorts or clips from a recording, with the Saor tools
connected. Its helper script, `scripts/shorts.py`, needs Python 3.10+ and the
FFmpeg that Saor Studios already uses, and no other packages. Without a shell (for example in
Claude Desktop), the skill still works and tells you which steps it estimated.

## Troubleshooting

- **"No Saor Studios server at http://127.0.0.1:8760"** — start it with
  `saor serve`, or drop `--no-autostart` so `saor mcp` starts it.
  If auto-start fails, read `<temp dir>/saor-serve-8760.log`.
- **Port in use** — `saor mcp` reports when something other than
  Saor Studios answers on the port. Run the editor elsewhere
  (`saor serve --port 8770`) and use that URL
  (`http://127.0.0.1:8770/mcp`, or `saor mcp --url http://127.0.0.1:8770/mcp`).
- **403 "Host ... is not allowed" / 421 "Invalid Host header"** — Saor Studios
  only accepts requests addressed to `127.0.0.1`, `localhost` or `::1` (DNS
  rebinding protection), and rejects browser requests from other websites
  (`Origin`). To reach it under another name, set
  `SAOR_ALLOWED_HOSTS=name1,name2` before `saor serve`.
- **The agent's edits do not appear** — make sure the browser tab and the
  agent use the same server (port). Edits by an agent appear in the activity
  log with source `mcp`.
- **Tool list looks outdated** — the list is generated per request; reconnect
  the client (Claude Code: `/mcp`) after upgrading Saor Studios.
- **`import_html`: "none was found" / "did not start in headless mode"** — it
  draws with the Chrome, Edge, Chromium or Brave installed on the machine that
  runs `saor serve`. Install one, or set `SAOR_BROWSER` to the
  browser's executable before starting Saor Studios.
- **`import_html` takes long** — a video is drawn at about 8 frames per second
  at 1080p, and the tool call returns only when it is done. If your client
  gives up on long tool calls, draw shorter pieces (`start`, `duration`) and
  place the clips back to back.

## LAN mode (no authentication)

`saor serve --host 0.0.0.0` (or `SAOR_ALLOWED_HOSTS=*`) lets other
machines reach the editor and its MCP endpoint, e.g. an agent on another
computer at `http://<your-ip>:8760/mcp`. In this mode any Host name is
accepted; browser requests are still refused unless they come from the editor's
own page (same origin) or an allowed name, so other websites cannot drive it.

**There is no authentication.** Anyone who can reach the port can edit and
delete your projects, import files the server can read, and write exports
wherever the server process may write. Use LAN mode only on a network you
trust, and stop the server when you are done.
