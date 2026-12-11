# Saor Studios architecture

How Saor Studios is built, for contributors. Read sections 1, 2 and 6 first, then
the sections for the part you are changing. Section 11 lists the files to touch
for the common kinds of change.

If this document and the code disagree, the code (and its tests) is the
reference; fix the document in the same change.

Contents

1. Overview
2. Process model and security
3. Repository layout
4. Data model
5. Rendering spec (normative)
6. Commands: execution model
7. Command catalogue
8. HTTP and WebSocket contract
9. Python module interfaces
10. Front-end core and feature conventions
11. Where things live and how to extend
12. Running and testing

---

## 1. Overview

Saor Studios is a browser-based video editor that an AI agent can fully control
over MCP. One local Python process owns the project. The browser GUI and MCP
agents are both clients of the same command layer.

```
 Browser (plain ES modules, Preact + htm, no build)        AI agent
 ┌───────────────────────────────────────────────┐   ┌──────────────────┐
 │ features/ topbar library preview inspector     │   │ MCP client       │
 │           timeline dialogs recording           │   └───┬──────────┬───┘
 │ core/ store.js (state + drafts)  clock.js      │       │ HTTP     │ stdio
 │       api.js (commands, WS)      timing.js     │       │          ▼
 └──────┬──────────────▲───────────────┬──────────┘       │   saor mcp
        │POST          │WS push        │GET media,        │   (stdio proxy)
        │/api/command  │/ws            │fonts, frames     │          │
 ┌──────▼──────────────┴───────────────▼───────────────────▼──────────▼─────┐
 │ saor serve  (FastAPI + uvicorn, 127.0.0.1:8760)                    │
 │                                                                          │
 │  server/ routes_core  ws.Hub  security        mcp/  /mcp: one tool per   │
 │      │                  ▲                           registered command   │
 │      ▼                  │ publish(project | ui | job | activity)         │
 │  core/ Store.execute(name, params, source, coalesce)                     │
 │        ├─ Registry (commands + JSON Schemas) ── core/commands/*          │
 │        ├─ History (undo/redo snapshots)      ── media/commands.py        │
 │        ├─ Workspace (autosave project.json)  ── render/commands.py       │
 │        └─ Jobs (exports, proxies)                                        │
 │  media/   ffprobe, thumbnails, waveforms, proxies, uploads, HTML drawing │
 │  render/  FFmpeg filter graph, Pillow text/shapes, export jobs, fonts    │
 │  ffmpeg.py  the one place that finds and runs ffmpeg / ffprobe           │
 └──────────────────────────────────────────────────────────────────────────┘
            │ reads/writes
   <workspace>/projects/<id>/{project.json, media/, cache/}   <workspace>/exports/
```

Principles

- **Server-authoritative.** The project is a plain JSON document held by the
  server. The browser never edits it locally; it sends commands and receives the
  new project over the WebSocket.
- **One command layer.** Every edit from the GUI, HTTP or MCP is a named command
  with JSON params run by `Store.execute`. MCP tools are generated from the
  registry, so anything the GUI can do an agent can do.
- **Full-state push.** After every mutating command the whole project is
  broadcast. Projects are small (kilobytes); no patches, no client-side merging.
- **Same maths everywhere.** Preview (Canvas 2D) and export (FFmpeg) implement
  the rendering spec in section 5, using `timing.py` / `timing.js`, which are
  checked against one shared file of test vectors.

---

## 2. Process model and security

- `saor serve [--host 127.0.0.1] [--port 8760] [--workspace DIR] [--no-open]`
  runs one uvicorn process serving:
  - `/` the static front-end (`saor/web/`) with `Cache-Control: no-cache`
    (there is no build step and file names never change, so browsers revalidate).
  - `/api/*` HTTP API, `/media/*` media, `/fonts/*` font files, `/ws` WebSocket,
    `/mcp` MCP (streamable HTTP).
- `saor mcp [--url http://127.0.0.1:8760/mcp] [--no-autostart]` is a stdio
  MCP server that forwards everything to the HTTP endpoint. It holds no state.
  If nothing answers at the URL and the host is a loopback name, it starts
  `python -m saor serve --no-open --host … --port …` as a detached
  background process (log: `<temp dir>/saor-serve-<port>.log`) and waits up
  to 60 s for `/api/health`. If something other than Saor Studios answers on the
  port, it exits with an error. `--no-autostart` prints how to start the server
  and exits 1 instead.
- One project is "current" at a time. All clients see the same project.
- Workspace: `--workspace`, else `$SAOR_HOME`, else `~/SaorStudios`, made
  absolute at startup (layout in 9.1). On start the last project is reopened
  (from `settings.json`), otherwise an "Untitled" project is created. A last
  project that cannot be loaded (corrupt, or written by a newer version) is
  reported on stderr, left untouched on disk, and a new untitled project opens.
- On shutdown, running FFmpeg processes (proxy transcodes and exports) are
  killed and their partial output files removed.

**Request hygiene** (`saor/server/security.py`, `LocalOnlyMiddleware`;
wraps every HTTP and WebSocket route, `/mcp` included):

1. **Host.** The `Host` header's hostname must be in the allowed list (default
   `127.0.0.1`, `localhost`, `::1`, plus the bind host). This defeats DNS
   rebinding. Other hosts get `403 {"ok": false, "error": {"code": "forbidden", …}}`
   (WebSockets are closed with code 1008).
2. **Origin (always on).** If an `Origin` header is present on a WebSocket
   handshake or on a non-GET/HEAD/OPTIONS request, it must be same-origin (its
   `host[:port]` equals the `Host` header, port included) or its hostname must
   be an allowed name; `Origin: null` is refused. Browsers always send `Origin`
   there, so other websites cannot drive the editor. CLI and MCP clients send no
   `Origin` and pass.
3. `$SAOR_ALLOWED_HOSTS` (comma-separated) adds names. `*` in that
   variable, or binding to `0.0.0.0` / `::`, relaxes **only** the Host check
   (LAN mode). The Origin check still applies.

The MCP SDK's own DNS-rebinding protection is configured with the same allowed
names; in LAN mode it is turned off and `LocalOnlyMiddleware` enforces the
Origin rule.

**There is no authentication.** Anyone who can reach the port can edit and
delete projects, import any file the server process can read, have a headless
browser open any page (`import_html`), and write exports wherever it can write.
LAN mode is for trusted networks only (see [MCP.md](MCP.md), "LAN mode").

---

## 3. Repository layout

```
saor/
  __init__.py  __main__.py  cli.py  config.py
  app.py                    composition root: Services, build_services()
  ffmpeg.py                 locate and run ffmpeg/ffprobe; FFmpegError; version()
  core/                     pure Python: no FastAPI, FFmpeg or Pillow
    errors.py               CommandError, HTTP status map, not_found()
    schema.py               JSON Schema helpers + validator
    registry.py             Registry, REGISTRY, @command, image_result(), markdown_result()
    model.py                field schemas, defaults, factories, lookups, validation
    timing.py               NORMATIVE maths (mirrored in web/js/core/timing.js)
    store.py                Store (execute, history, coalescing, ui, activity), History, Context
    workspace.py            on-disk layout, atomic save/load/list/delete
    jobs.py                 background job registry (exports, proxies)
    commands/               project commands: project, tracks, clips, animation,
                            markers, history, batch, ui
  server/
    app.py                  create_app(config, services)
    ws.py                   Hub (fan-out) + ui_state intake
    security.py             LocalOnlyMiddleware
    routes_core.py          /api/health /api/state /api/commands /api/command
  media/                    import, probe, HTML drawing (headless browser), thumbnails, filmstrips,
                            waveforms, proxies, uploads
  render/                   frame render, export, text/shape rasterising, bundled fonts
  mcp/                      MCP server (server.py), stdio proxy (stdio.py), agent guide (guide.md)
                            and its command (commands.py)
  web/
    index.html  kit.html    the editor and the UI-kit reference page
    css/  assets/  vendor/  tokens and styles, logo/favicon, third-party files (never edited)
    js/app.js               app shell
    js/shortcuts.js         the keymap and OS file drops
    js/theme-boot.js        applies the saved theme before first paint
    js/lib/html.js          the only import point for Preact + htm
    js/ui/                  UI kit (docs/DESIGN.md)
    js/core/                store, clock, api, timing, edits, keys, activity, uploads, fonts, format, hooks
    js/features/            topbar, library, preview, inspector, timeline, dialogs, recording
docs/        ARCHITECTURE.md (this file), DESIGN.md, MCP.md
examples/mcp/              MCP client configuration examples
tests/       conftest.py  test_*.py  fixtures/timing_cases.json  media_fixtures/  js/*.test.js
```

---

## 4. Data model

Units: time in **seconds** (float); positions and sizes in **project pixels**,
origin top-left, y down; angles in **degrees clockwise**; colours `#rrggbb` or
`#rrggbbaa`. All keys are camelCase. The authoritative field list, defaults and
ranges are in `saor/core/model.py` (`PROJECT_SETTINGS`, `FIELD_SCHEMAS`,
`TEXT_FIELDS`, `SHAPE_FIELDS`, `TIMING_FIELDS`, `NULL_BASES`, factories). This
section restates them.

### 4.1 Ids

`<prefix>_<8 hex>`: `proj_`, `asset_`, `track_`, `clip_`, `marker_`; jobs are
`job_<n>`. Creation commands accept an optional caller-chosen `id` (pattern
`^[A-Za-z0-9_-]{1,64}$`, unique in the project) so a `batch` can refer to
objects it creates. Ids are permanent: later commands can use them too.

### 4.2 Project

```json
{
  "version": 1,
  "id": "proj_8eefcb5f",
  "name": "Untitled",
  "width": 1920, "height": 1080, "fps": 30,
  "backgroundColor": "#000000",
  "assets": [], "tracks": [], "markers": [],
  "createdAt": "2026-11-17T23:40:00Z", "updatedAt": "2026-11-17T23:41:12Z"
}
```

| field | type / range | default | notes |
|---|---|---|---|
| version | int | 1 | the loader rejects other versions (`unsupported`) |
| name | string 1..200 | "Untitled" | |
| width, height | even int, 16..7680 / 16..4320 | 1920 × 1080 | even for yuv420 encoders |
| fps | number 1..120 | 30 | preview snaps seeks to frames; default export frame rate |
| backgroundColor | colour | "#000000" | painted under all tracks |
| assets | asset[] | [] | order = import order |
| tracks | track[] | [] | **z-order: index 0 = bottom layer, last = top** |
| markers | marker[] | [] | sorted by time |
| createdAt, updatedAt | ISO-8601 UTC | | updatedAt set by the store on each commit |

Duration is derived: end of the last clip (`timing.project_duration`), never
stored. `revision` is not part of the document; it is a server-session counter
(6.3).

### 4.3 Asset

Filled from ffprobe by `media/probe.py` on import.

```json
{"id": "asset_1a2b3c4d", "kind": "video", "name": "screen.mp4",
 "path": "C:/Users/me/Videos/screen.mp4",
 "duration": 12.48, "width": 2560, "height": 1440, "fps": 60,
 "hasVideo": true, "hasAudio": true, "hasAlpha": false, "channels": 2, "size": 48211234,
 "codecs": {"video": "h264", "audio": "aac"},
 "createdAt": "2026-11-17T23:41:00Z"}
```

| field | notes |
|---|---|
| kind | `video` (a video stream with more than one frame; animated GIFs count), `audio` (audio only), `image` (a still) |
| path | **absolute** path of the original file. Uploads, recordings, URL downloads and `copy: true` imports live in `projects/<id>/media/`; other imports point at the file where it is. Export always reads this file. Moving the file breaks the asset. |
| duration | seconds; `null` for images |
| width, height | display size after rotation metadata (phone videos); `null` for audio |
| fps | average frame rate; `null` for images and audio |
| hasVideo, hasAudio | stream presence |
| hasAlpha | the pictures carry transparency (a PNG with an alpha channel, a WebM with an alpha plane). Absent on assets imported before this field existed, which reads as false. The exporter needs it to pick a decoder that keeps a WebM's alpha (5.7) |
| channels | channel count of the first audio stream, or `null` |
| size | bytes |
| codecs | `{video, audio}` codec names or null; used to decide on proxies |

There is no `proxy` field. Whether a browser-playable proxy exists is service
state (a file in the workspace's `proxies/`, progress reported as a job of kind `proxy`), so undo
snapshots and background work never conflict. `/media/{id}` serves the proxy
when it is ready.

### 4.4 Track

```json
{"id": "track_f6a17dfd", "name": "Track 1", "muted": false, "hidden": false, "locked": false, "clips": []}
```

- Untyped: any clip type on any track.
- `hidden`: visual clips on it are not drawn (preview and export).
- `muted`: audio of clips on it is silent.
- `locked`: commands that change clips on it fail with code `locked`
  (`update_track` still works, so it can be unlocked). Applies to agents too.
- `clips` sorted by `start`; **no overlaps** (half-open intervals, 1e-6 s
  tolerance). Commands that would overlap fail with `conflict`, naming the
  blocking clip, its range and the free ranges on the track.

### 4.5 Clip

Flat dict; which groups exist depends on `type`:

| group | fields | types |
|---|---|---|
| common | id, type, name, start, duration | all |
| asset | assetId | video, audio, image |
| source timing | trimStart, speed | video, audio |
| visual | x, y, scale, rotation, flipX, opacity, crop, effects, transitionIn, transitionOut, keyframes | video, image, text, shape |
| audio | volume, muted, audioFadeIn, audioFadeOut | video, audio |
| text | text {…} | text |
| shape | shape {…} | shape |

| field | range | default | meaning |
|---|---|---|---|
| name | string ≤200 | asset name, or "Text"/"Shape" | display only |
| start | ≥0 s | placement rule (add_clip) | timeline start |
| duration | ≥0.01 s | rest of asset (video/audio), 5 s otherwise | timeline length |
| trimStart | ≥0 s | 0 | source seconds skipped |
| speed | 0.1..10 | 1 | playback rate, pitch preserved. Source time at timeline t: `trimStart + (t - start) * speed`. Invariant: `trimStart + duration*speed ≤ asset.duration` (+1 ms tolerance) |
| x, y | ±100000 | canvas centre (width/2, height/2) | centre of the clip in project px |
| scale | 0..100 | 1 | 1 = natural size (5.6): media fitted to the frame, not its pixel size |
| rotation | ±36000° | 0 | clockwise about the centre |
| flipX | bool | false | mirror left-right in place: about the centre line of the visible (cropped) part, so `box` does not move (5.7 step 3b). Not animatable. Projects saved before the field existed load with false (`model.fill_defaults`); older builds ignore it |
| opacity | 0..1 | 1 | |
| crop | {left,top,right,bottom} each 0..1, left+right<1, top+bottom<1 | all 0 | fractions of the source hidden at each edge; masks only, does not move or re-fit |
| effects | {brightness 0..3 (1), contrast 0..3 (1), saturation 0..3 (1), blur 0..100 (0)} | | CSS filter semantics (5.8) |
| transitionIn / transitionOut | null or {type, duration} | null; when first set: {"fade", 0.5} | type ∈ fade, slide-left, slide-right, slide-up, slide-down, zoom; 0 < duration ≤ min(60, clip duration) |
| keyframes | {prop: [{time, value, easing}]} | {} | prop ∈ x, y, scale, rotation, opacity (4.6, 5.4) |
| volume | 0..2 | 1 | linear gain |
| muted | bool | false | |
| audioFadeIn / audioFadeOut | 0..duration s | 0 | linear ramps |

`text` (text clips):

| field | range | default |
|---|---|---|
| content | string ≤10000, `\n` = new line | "Text" |
| fontFamily | family name from `list_fonts` | "Inter" |
| fontSize | 1..2000 px | 96 |
| fontWeight | 100..900 | 700 |
| italic | bool | false |
| color | colour | "#ffffff" |
| align | left / center / right | "center" |
| lineHeight | 0.5..5 (× fontSize) | 1.2 |
| boxWidth | null (no wrap) or 1..100000 px (content width, excluding padding) | null |
| background | null or {color, padding 0..1000, radius 0..1000} | null; when first set: {"#000000b3", 24, 12} |
| stroke | null or {color, width 0..100} (outside the glyph edge) | null; when first set: {"#000000", 4} |
| shadow | null or {color, offsetX ±1000, offsetY ±1000, blur 0..200} | null; when first set: {"#00000080", 4, 4, 8} |

`shape` (shape clips):

| field | range | default |
|---|---|---|
| kind | rect / ellipse / line / arrow | "rect" |
| width, height | 1..100000 px | 400 × 225 |
| fill | colour or null (rect/ellipse only) | "#ffffff" |
| stroke | colour or null (outline; the line colour for line/arrow) | null |
| strokeWidth | 0..1000 px | 0 |
| radius | 0..100000 px (rect corners) | 0 |

`add_shape` sets kind-appropriate defaults for line/arrow (fill null, stroke
"#ffffff", strokeWidth 8, height 40).

Example text clip:

```json
{"id": "clip_7cf2aa05", "type": "text", "name": "Title", "start": 1.0, "duration": 4.0,
 "x": 960, "y": 900, "scale": 1, "rotation": 0, "opacity": 1,
 "crop": {"left": 0, "top": 0, "right": 0, "bottom": 0},
 "effects": {"brightness": 1, "contrast": 1, "saturation": 1, "blur": 0},
 "transitionIn": {"type": "fade", "duration": 0.5}, "transitionOut": null,
 "keyframes": {"y": [{"time": 0, "value": 1000, "easing": "easeOut"}, {"time": 0.8, "value": 900, "easing": "linear"}]},
 "text": {"content": "Hello\nworld", "fontFamily": "Inter", "fontSize": 96, "fontWeight": 700,
          "italic": false, "color": "#ffffff", "align": "center", "lineHeight": 1.2, "boxWidth": null,
          "background": {"color": "#000000b3", "padding": 24, "radius": 12}, "stroke": null, "shadow": null}}
```

### 4.6 Keyframes

`keyframes[prop]` is a list sorted by `time` (seconds from the clip start,
≥0; may exceed the duration), no two within 1e-6 s. `easing` ∈ `linear |
easeIn | easeOut | easeInOut | hold` and applies to the segment **starting** at
that keyframe. A property with a non-empty list ignores its base value. Moving
a clip moves its keyframes with it (they are clip-relative). Trimming or
splitting the start shifts them so the animation stays put on the timeline;
`set_clip_speed` (default mode) scales their times with the content.

### 4.7 Marker

`{"id": "marker_…", "time": 12.5, "label": "Intro ends", "color": "#f5a524"}` — time ≥0, label ≤200 chars.

### 4.8 Patch semantics (update_clip and drafts)

Deep merge: objects merge key by key; `null` replaces (clears a nullable
object); scalars and lists replace. Setting a nullable object that is currently
null starts from the "when first set" defaults above, so `{"text":
{"background": {"color": "#f00"}}}` produces a complete background
(`model.NULL_BASES`). Fields that do not apply to the clip's type are rejected.
`update_clip` also accepts the timing fields `start`, `duration` (any clip) and
`trimStart`, `speed` (video/audio) as raw values (7, Clips).

---

## 5. Rendering spec (normative)

Preview (Canvas 2D, `web/js/features/preview/`) and export / `render_frame`
(FFmpeg + Pillow, `saor/render/`) MUST implement exactly this. Reference
implementations: `saor/core/timing.py` and
`saor/web/js/core/timing.js` (same functions, camelCase in JS), validated
by `tests/fixtures/timing_cases.json` in `tests/test_timing.py` and
`tests/js/timing.test.js`. Changing a formula means changing all three.

### 5.1 Time and frames

- A clip is **active** at timeline time t iff `start ≤ t + ε` and `t + ε < start + duration`, ε = 1e-6 (`is_active`).
- Project duration = max clip end (0 when empty).
- Frame n shows time `n / fps`; the frame shown at t is `floor(t*fps + ε)`
  (`frame_index`). An export of length D has `ceil(D*fps - ε)` frames
  (`frame_count`), frame n at `rangeStart + n/fps`.
- Preview playhead: continuous while playing; seeks from the GUI snap to frame
  times (`frame_time(frame_index(t))`).
- Source time at t: `trimStart + (t - start) * speed` (`source_time`). The
  displayed video frame is the last source frame with pts ≤ source time + ε
  (hold the last frame past the end). Image clips show the still.

### 5.2 Layering

1. Fill the frame with `project.backgroundColor`.
2. For each track from index 0 (bottom) to last (top), skipping `hidden`
   tracks, draw its active visual clip (at most one per track) — `visible_clips`.
3. Each clip is composited "source-over" in non-linear sRGB with straight-alpha
   semantics (the Canvas default). The exporter builds premultiplied layers and
   overlays them with `overlay=…:alpha=premultiplied`, which gives the same
   source-over result.

### 5.3 Resolved visual state — THE function

`resolve_visual(clip, t, project) → {x, y, scale, rotation, opacity}`:

1. `local = t - clip.start`.
2. For each of x, y, scale, rotation, opacity: if `keyframes[prop]` is
   non-empty, value = `keyframe_value(frames, local, base)`, else the base field.
3. If `transitionIn`: `e = transition_progress(clip, local, "transitionIn")`,
   apply the modifier (5.5) with `entering = true`.
4. If `transitionOut`: same with `"transitionOut"`, `entering = false`.
5. `opacity = clamp(opacity, 0, 1)`; `scale = max(0, scale)`.

### 5.4 Keyframe interpolation and easing

`keyframe_value(frames, local, base)`: empty → base; `local ≤ first.time` →
first.value; `local ≥ last.time` → last.value; otherwise find `a, b` with
`a.time ≤ local < b.time`, `u = (local - a.time)/(b.time - a.time)`,
value = `a.value + (b.value - a.value) * ease(a.easing, u)`.

`ease(name, u)` with u clamped to [0,1]:

| easing | formula |
|---|---|
| linear | u |
| easeIn | u² |
| easeOut | 1 − (1 − u)² |
| easeInOut | u²(3 − 2u) |
| hold | 0 (value stays at a.value until b.time, then jumps) |

All are polynomials, so the exporter can inline them in FFmpeg expressions
(`render/expr.py`). Rotation interpolates numerically (no shortest path).

### 5.5 Transitions

Progress (eased, 1 = fully visible):

- in: `p = clamp(local / d, 0, 1)`
- out: `p = clamp((duration − local) / d, 0, 1)`
- `e = ease("easeInOut", p)`

Modifiers (W, H = project width, height):

| type | effect |
|---|---|
| fade | opacity ×= e |
| zoom | scale ×= 0.5 + 0.5e; opacity ×= e |
| slide-left | x += (1−e)·W when entering; x −= (1−e)·W when leaving (motion is leftwards) |
| slide-right | x −= (1−e)·W entering; x += (1−e)·W leaving |
| slide-up | y += (1−e)·H entering; y −= (1−e)·H leaving |
| slide-down | y −= (1−e)·H entering; y += (1−e)·H leaving |

In and out may overlap on short clips; both apply (multiplicative for
opacity/scale, additive for x/y). Transitions do not affect audio. A
cross-dissolve is two clips on two tracks with a fade-out over a fade-in.

### 5.6 Natural size

Size at scale = 1:

- video / image: the asset size fitted inside the project frame preserving
  aspect: `s = min(W/aw, H/ah)`, natural = `(aw·s, ah·s)` (`contain_size`).
- text: the laid-out box (5.9).
- shape: `(shape.width, shape.height)`.

Natural size never depends on crop.

Commands get it from `known_natural_size(ctx, clip)` (`core/commands/clips.py`),
which returns None when it is not known (audio, media without a size). Text
size needs fonts and Pillow, which the core does not import (section 3), so
`render.setup` attaches `services.text_size(clip["text"]) -> {width, height}`
(from `render/text.layout`); without the render extension text has no known
size. Clip results use it for `box`: the visible drawn rect at clip time 0, in
project px, `{left, top, width, height}` rounded to 0.01. It is `drawn_rect`
of the natural size with x, y, scale at their (keyframed) values at local time
0, narrowed by `crop_rect`; rotation, transitions and effects are not applied.

### 5.7 Geometry and order of operations

For a visual clip at t with state S and natural size (nw, nh):

1. **Source**: the video frame / image at native resolution, or the text/shape
   rendered into its natural box (renderers may rasterise at a higher
   resolution, e.g. natural × S.scale × outputScale, for sharpness).
2. **Map to the natural box** (nw × nh), local coordinates origin top-left.
3. **Crop** (mask): only the local rect `crop_rect` =
   `(left·nw, top·nh, (1−left−right)·nw, (1−top−bottom)·nh)` stays visible; the
   rest is transparent. The visible part does not move. Shapes are always
   clipped to their natural box. Text is not clipped when all crop values are 0
   (stroke, shadow and italics may spill out of the box, 5.9); with any crop set
   it is clipped to the crop rect.
3b. **Flip** (`flipX`): the visible part is mirrored left-right about its own
   vertical centre line, `x' = 2·cx − x` with `cx = nw·(1 + left − right)/2`
   (the centre of `crop_rect`). The visible rect, and so `box`, does not move.
   `crop` stays in source coordinates: on a flipped clip the source's left edge
   is drawn on the right, and changing an uneven crop slides the picture.
4. **Scale** about the box centre by S.scale → drawn rect
   `drawn_rect = (x − nw·s/2, y − nh·s/2, nw·s, nh·s)`.
5. **Effects** (5.8) on the scaled layer.
6. **Rotate** by S.rotation degrees clockwise about (S.x, S.y).
7. **Opacity**: alpha ×= S.opacity.
8. **Composite** over the frame (5.2).

Preview draws in project space scaled by `viewScale = canvasPx / project.width`
(×devicePixelRatio); export by `outputScale = outputWidth / project.width`.
Every project-px quantity (positions, sizes, blur, stroke, padding) is
multiplied by that scale.

Canvas recipe: `ctx.save(); ctx.translate(x, y); ctx.rotate(rad); ctx.scale(s, s);
ctx.globalAlpha = opacity; ctx.filter = effectsFilter; clip to crop rect
(centred box coords); drawImage(source, -nw/2, -nh/2, nw, nh); ctx.restore()`.
A flipped clip adds `ctx.translate(2·a, 0); ctx.scale(-1, 1)` after the rotation,
with `a = (left − right)·nw/2` (`mirrorAxis` in `compositor.js`).

FFmpeg recipe (`render/graph.py`): each visual clip becomes one layer stream on
the output frame grid: timing (seek, speed, hold last frame) → crop → pre-scale
→ flip (`hflip`, with the layer origin mirrored about `cx`: `graph.mirror`)
→ colour effects → opacity → premultiply → blur → one `perspective` warp whose
destination corners are the rotated, scaled box (corners are FFmpeg expressions
of the frame number when the clip moves; a clip that never moves or rotates is
overlaid at its rounded position instead) → `overlay`. Animated opacity and
blur, which FFmpeg cannot take as expressions, are sampled with
`resolve_visual` at every output frame and sent with `sendcmd`.

Transparency in the source (a PNG's alpha channel, a WebM's alpha plane) is
kept on both sides: the canvas draws it as it is, and the exporter's layers are
RGBA from the first filter on. One special case: FFmpeg's own VP8/VP9 decoders
drop a WebM's alpha plane, so an asset with `hasAlpha` and one of those codecs
is opened with the libvpx decoder (`ALPHA_DECODERS` in `render/graph.py`).

### 5.8 Effects

Applied per pixel on non-linear sRGB channels in [0,1], clamping to [0,1]
after each step, in this order (identical to the CSS filter
`brightness(b) contrast(k) saturate(s) blur(σpx)`):

1. brightness b: `c' = c·b`
2. contrast k: `c' = (c − 0.5)·k + 0.5`
3. saturation s (CSS `saturate`):
   ```
   R' = (0.2126+0.7874s)R + (0.7152−0.7152s)G + (0.0722−0.0722s)B
   G' = (0.2126−0.2126s)R + (0.7152+0.2848s)G + (0.0722−0.0722s)B
   B' = (0.2126−0.2126s)R + (0.7152−0.7152s)G + (0.0722+0.9278s)B
   ```
4. blur: Gaussian with standard deviation `blur` **project px** (× view/output
   scale), applied to the scaled layer including alpha (edges soften). Blur does
   not grow with clip scale.

Canvas: `ctx.filter = \`brightness(${b}) contrast(${k}) saturate(${s}) blur(${blur*viewScale}px)\``.
FFmpeg: `lutrgb` for 1–2, `colorchannelmixer` in float for 3 (two passes of √s
above s = 2, because mixer coefficients are limited to ±2), `gblur` for 4.

### 5.9 Text layout and drawing

Font resolution (both sides): family matched case-insensitively among
`list_fonts`; unknown → "Inter". Within the family pick the styles with matching
`italic` if any exist, then the smallest |style.weight − fontWeight| (ties →
heavier). Both sides use the **same font file**; the browser loads it via
`core/fonts.js` (FontFace) and must request the resolved weight in `ctx.font`.

Metrics, identical on both sides, all derived at a reference size of 1000 px and
scaled linearly (avoids hinting/rounding differences):

- `measure(s) = advance(s at 1000px) × fontSize / 1000`, no kerning
  (Canvas: `ctx.fontKerning = "none"`, `measureText(s).width`; Pillow:
  `ImageFont.truetype(file, 1000, layout_engine=ImageFont.Layout.BASIC).getlength(s)`).
- `ascent`, `descent` = font ascender / descender (positive) at 1000 px ×
  fontSize/1000 (Canvas `fontBoundingBoxAscent/Descent`; Pillow `getmetrics()`).

Layout (`layout_text(text, measure, ascent, descent)`):

1. Lines: split `content` on `\n`. If `boxWidth` is not null, greedily pack each
   paragraph's space-separated words: append `" " + word` while
   `measure(line + " " + word) ≤ boxWidth + ε` (ε = 1e-6, so a line that fits
   exactly is not broken by rounding), otherwise start a new line. A word
   wider than the box sits alone on its line and is not broken. Spaces are not
   collapsed or trimmed.
2. `pad` = background.padding (0 without background); `advance = fontSize × lineHeight`.
3. `contentW = boxWidth ?? max(measure(line))`; box = `(contentW + 2·pad) ×
   (lines·advance + 2·pad)` — this is the natural size.
4. Line i: `x = pad + (contentW − w_i)·{left:0, center:0.5, right:1}`,
   `baseline = pad + i·advance + (advance − (ascent + descent))/2 + ascent`
   (alphabetic baseline; text drawn left-to-right from x).

Drawing inside the box, in order: (1) background: rounded rect over the whole
box, radius clamped to min(w, h)/2; (2) shadow: the glyphs (and stroke)
in shadow.color offset by (offsetX, offsetY), Gaussian σ = shadow.blur/2;
(3) stroke: outline of thickness stroke.width **outside** the glyph edge
(Canvas `lineWidth = 2·width`, `lineJoin = "round"`, `strokeText` before
`fillText`; Pillow `stroke_width = width`, `stroke_fill`); (4) glyph fill
`color`. Ink outside the box (stroke, shadow, italics) is not clipped unless a
crop is set (5.7 step 3); rasterisers add a margin but keep the box centre at
(x, y).

### 5.10 Shapes

In the natural box (w × h), `sw = strokeWidth`:

- rect: rounded rect inset by sw/2 on each side, corner radius
  `min(radius, w/2, h/2)`; fill with `fill` (if not null), then stroke the same
  path with width sw in `stroke` (if not null and sw > 0). The stroke stays
  inside the box.
- ellipse: ellipse inscribed in the box inset by sw/2; fill then stroke as rect.
- line: segment (0, h/2) → (w, h/2), width sw, butt caps, colour `stroke`.
- arrow: head length `L = min(w, 4·sw)`, head width `3·sw`; shaft (0, h/2) →
  (w − L, h/2) width sw; filled triangle (w − L, h/2 − 1.5sw), (w, h/2),
  (w − L, h/2 + 1.5sw) in `stroke`. Nothing is drawn when sw = 0 or stroke is null.

Shapes are clipped to their natural box (5.7 step 3).

### 5.11 Audio

- Contributing clips at t: `audible_clips` (video/audio clips, not muted, track
  not muted, active); renderers additionally skip clips whose asset has
  `hasAudio: false`.
- Each plays its asset's audio from source time, tempo = speed with pitch
  preserved (FFmpeg chained `atempo`; browser `preservesPitch = true`).
- Gain = `audio_gain(clip, t)` = `volume × clamp(local/audioFadeIn) ×
  clamp((duration − local)/audioFadeOut)` (each factor only when its fade > 0), 0
  when muted. Linear amplitude.
- Mix = plain sum (FFmpeg `amix=normalize=0`), clipped by the encoder. Output
  48 kHz stereo (mono sources duplicated to both channels at full level). Preview
  uses a Web Audio GainNode per element because `element.volume` cannot exceed 1.
- Levels (`get_audio_levels`, `render/levels.py`): `graph.build_audio_graph` builds
  the same clip chains and mix as export, without the picture, from the same files:
  both open media through `graph.media_file`, which only ever uses the asset's own
  `path`, never the browser preview proxy. `asetnsamples` cuts the mix into blocks
  and `astats` (reset per block, overall over both channels) prints each block's
  peak = max |sample| and RMS = √(mean of squares), in dBFS; −inf (digital
  silence) is reported as −100, one decimal. A window ≤ 1 s is one block; a longer
  window is whole seconds, measured in 1 s blocks and combined (max peak,
  sample-weighted mean square). Measured on the float mix before encoding, so a
  peak above 0 dBFS is where the export clips.

### 5.12 Known preview/export differences

Measured on the development machine: drawn boxes match within 1 px; glyph
anti-aliasing differs slightly; stroked text can sit about 1 px off
horizontally. Preview playback can trail the clock by up to about two frames;
export is frame-exact.

---

## 6. Commands: execution model

### 6.1 Envelope

```json
POST /api/command
{"name": "update_clip", "params": {"clipId": "clip_1", "patch": {"opacity": 0.5}},
 "coalesce": "opacity:clip_1", "source": "gui"}
```

`name` required; `params` default `{}`; `coalesce` optional string; `source`
∈ `gui | api | mcp` (default `api`; the browser sends `gui`; the MCP layer
passes `mcp`).

### 6.2 Declaring a command

```python
from saor.core.registry import command
from saor.core.schema import obj, num, ident, boolean

@command(
    "set_clip_speed", category="clips",
    summary="Change a video/audio clip's speed (pitch preserved).",
    description="""Longer text for an AI agent: semantics, defaults, edge cases.""",
    params=obj({
        "clipId": ident("Video or audio clip."),
        "speed": num("Playback rate.", 0.1, 10),
        "keepDuration": boolean("Keep the timeline duration instead of the source range.", default=False),
    }, required=["clipId", "speed"]),
    mutates=True,
    activity=lambda p, r: f"Speed of {p['clipId']} -> {p['speed']}x",
)
def set_clip_speed(ctx, p):
    track, clip = find_clip(ctx.project, p["clipId"])
    ...
    return {"clipId": clip["id"], "speed": clip["speed"], "duration": clip["duration"]}
```

Rules:

- Names are snake_case (`^[a-z][a-z0-9_]{1,63}$`); they are the MCP tool names.
- `category` is one of `registry.CATEGORIES` (project, assets, tracks, clips,
  animation, markers, history, ui, render, fonts, help).
- Every top-level param has a description (enforced at registration), except
  id references built with `schema.ref()`. Param keys are camelCase.
- Top-level `default`s are filled before the handler runs.
- Reuse `model.FIELD_SCHEMAS` / `TEXT_FIELDS` / `SHAPE_FIELDS` pieces instead
  of re-declaring ranges. Nested objects that repeat the `update_clip` patch
  (`add_clip.props`, `add_text.style`) are compact in the schema and validated
  at runtime against the same field schemas.
- The whole catalogue is the MCP tool list an agent loads; `tests/test_registry.py`
  keeps it under a 50 KB budget. Keep descriptions short and specific.
- Times and positions use `schema.seconds()` / `schema.pixels()`: their sanity caps
  (±1,000,000 s, ±100,000 px) are kept under the private keywords `_minimum` /
  `_maximum`, which the validator enforces (errors still state the range) and
  `schema.published()` leaves out of the catalogue. Publish a limit only when an
  agent needs to know it.
- Results are JSON-serialisable dicts that echo the ids an agent needs next.

Flags (`Registry.command`):

| flag | default | meaning |
|---|---|---|
| mutates | False | changes the project → runs under the lock on a copy, revision+1, autosave, `project` broadcast |
| undoable | = mutates | push an undo snapshot (False for undo/redo/new_project/open_project/rename_project) |
| read_only | = not mutates | no side effects at all (MCP `readOnlyHint`). UI commands, export_video, cancel_export and delete_project are neither mutating nor read-only |
| destructive | False | deletes user data / hard to reverse (MCP `destructiveHint`) |
| activity | None | `fn(params, result) → str` short summary for the activity log |
| prepare | None | `async fn(services, params) → data`, runs **before** the lock (slow I/O: downloads, ffprobe, copying); the handler reads `ctx.prepared`. Must not touch the project |

Handler signature: `handler(ctx, params)`, sync or `async`. `ctx` fields:
`project` (working copy for mutating commands; the committed project — do not
modify — for others; a handler may assign a new dict), `store`, `services`,
`source`, `prepared`. Blocking work inside handlers must use
`await asyncio.to_thread(...)`.

### 6.3 Execution (`Store.execute(name, params, source="api", coalesce=None)`)

1. Look up (unknown → `unknown_command` with close-match suggestions), validate
   params (→ `invalid_params` listing every problem with path and allowed range).
2. Run `prepare` if any (outside the lock).
3. Mutating: take the store lock; deep-copy the project; run the handler on the
   copy; set `updatedAt`; **save to disk** (atomic write). Only if the handler
   and the save succeed: push the previous project on the undo stack (unless
   coalesced, below), clear redo, swap in the copy, `revision += 1`, broadcast
   `project`. On any error the copy is discarded and the history restored —
   memory, disk and clients still show the previous project.
4. Read-only / non-mutating commands run without the lock against the committed
   project (committed projects are never mutated in place).
5. Every command, ok or failed, appends an activity entry and broadcasts it.
6. Unexpected exceptions become `internal` errors (the server stays up).

**Coalescing.** If an undoable command carries `coalesce` equal to the previous
undoable command's key and arrives within 1.0 s of it, no new undo snapshot is
pushed — the run collapses into one undo step. Any other undoable command,
undo/redo, or a gap > 1 s ends the run.

**Undo/redo.** Whole-project snapshots, bounded to 200. `undo`/`redo` are
mutating but not undoable. `new_project`/`open_project` clear history.

**Batch.** `batch {commands: [{name, params}]}` runs commands in order on one
working copy: one undo step, one broadcast, all-or-nothing. Allowed inside:
undoable project edits and read-only commands (not `batch` itself). Every
nested command is checked, validated and its `prepare` step (downloads, copies,
probes) run before the store lock is taken; the handlers then run under the
lock. Files staged by an earlier nested `prepare` stay on disk, unreferenced,
if a later command fails (as after an undone import). Errors name the
failing index: `batch command 2 (update_clip) failed: … No changes were applied.`
Each nested result is deep-copied as it is returned, so it is a snapshot of
that moment (a `set_keyframe` result does not show keyframes added later in
the batch).

**revision** is a per-server-session counter (starts at 0 on server start,
+1 per committed mutation, including undo/redo/project switches). Clients treat
a `hello` as a reset.

### 6.4 Errors

`CommandError(code, message, details=None)`; HTTP body `{"ok": false, "error":
{"code", "message", "details"?}}`.

| code | HTTP | when |
|---|---|---|
| invalid_params | 422 | schema/range/cross-field validation; `details.problems` lists all |
| unknown_command | 404 | no such command |
| not_found | 404 | unknown id; message lists existing ids (`errors.not_found`) |
| conflict | 409 | overlap (details: `blockingClipId`, `freeRanges`), duplicate id, asset in use |
| locked | 409 | target track locked |
| invalid_state | 409 | nothing to undo, empty timeline, deleting the open project, missing media file |
| unsupported | 400 | valid request this build cannot do (FFmpeg missing, encoder missing, project version) |
| internal | 500 | bug or failed save; message has the exception |
| forbidden | 403 | security middleware only |

Messages are written for an agent: what was wrong, the valid range/ids, and
which command fixes it.

### 6.5 Results with images or documents

A command returning a picture uses `registry.image_result(png_bytes,
mime_type="image/png", **extra)` → `{"image": {"mimeType": "image/png",
"data": "<base64>"}, ...extra}`. HTTP returns it as JSON; MCP converts `image`
into an `ImageContent` block and the rest into a JSON text block. Raw PNG is
also available at `GET /api/frame`.

A command returning a document for an agent to read uses
`registry.markdown_result(text)` → `{"markdown": text}`. HTTP returns it as
JSON; MCP sends the text itself as the only content block, with no
`structuredContent`, so every client hands the model the document as written
and not as an escaped JSON string.

### 6.6 Activity entries

```json
{"id": 17, "at": "2026-11-17T23:41:12Z", "source": "mcp", "name": "add_clip",
 "summary": "Added text clip clip_7cf2aa05 at 0s", "ok": true, "error": null, "durationMs": 3.1}
```

Summaries are cut to 120 characters. The last 200 entries are kept in memory;
`GET /api/state` and `hello` include the last 50.

### 6.7 Shared UI state

`store.ui = {"playhead": 0.0, "selection": [], "playing": false}` — not
persisted, not undoable. The browser reports its state with `ui_state` WS
messages (at most every 250 ms); the server mirrors them **silently** (no echo,
so no feedback loops). Agent/API UI commands (`set_playhead`, `select_clips`,
`play`, `pause`) change it and broadcast a `ui` message that browsers apply.
Switching projects resets it.

---

## 7. Command catalogue

54 commands. Legend: **M** mutates (undoable unless noted), **R** read-only,
**S** side effect only (neither). Every param is camelCase; "→" is the result.
Unless stated, unknown ids → `not_found`, locked track → `locked`. The
authoritative list is `GET /api/commands` (or the MCP tool list); each entry's
`description` has the details an agent needs.

### Project — `core/commands/project.py`

- `new_project` M (not undoable; clears history) — `{name="Untitled", width=1920, height=1080, fps=30}` → `{projectId}`. Odd width/height → invalid_params.
- `open_project` M (not undoable; clears history) — `{projectId}` → `{projectId, name}`. Unknown → not_found listing saved projects.
- `rename_project` M (not undoable) — `{projectId, name}` → renames any saved project, open or not. For the open project, `update_project {name}` is the undoable way.
- `list_projects` R — `{}` → `{currentId, projects: [{id, name, width, height, fps, createdAt, updatedAt}]}` (most recent first).
- `delete_project` S destructive — `{projectId}` → `{deleted: projectId}`. Runs under the store lock; the folder is first renamed out of `projects/` (fails cleanly if a file in it is in use), then removed. Deletes uploads, recordings and copies inside the project folder; original files elsewhere on disk are never touched. Cannot be undone. Current project → invalid_state ("open another project first").
- `update_project` M — `{name?, width?, height?, fps?, backgroundColor?}` (at least one) → the five settings. Resize keeps the layout: x/y and their keyframes scale per axis; pixel sizes (font size, padding, stroke, shadow, shape size, blur) scale by min(sx, sy) (`model.rescale_project`).
- `get_project` R — `{}` → `{revision, project}`.
- `get_timeline` R — `{}` → compact summary for agents:
  ```json
  {"project": {"id": "…", "name": "…", "width": 1920, "height": 1080, "fps": 30, "duration": 12.5, "backgroundColor": "#000000"},
   "assets": [{"id": "asset_1", "kind": "video", "name": "screen.mp4", "duration": 30.0, "width": 2560, "height": 1440, "usedBy": 2}],
   "tracks": [{"id": "track_1", "index": 0, "name": "Track 1", "muted": false, "hidden": false, "locked": false,
     "clips": [{"id": "clip_1", "type": "video", "name": "screen.mp4", "start": 0, "end": 10, "duration": 10,
                "assetId": "asset_1", "trimStart": 0, "speed": 1, "label": "screen.mp4",
                "animated": ["scale", "x", "y"], "transitionIn": "fade", "transitionOut": null}]}],
   "markers": [{"id": "marker_1", "time": 5, "label": "cut here"}],
   "ui": {"playhead": 3.2, "selection": ["clip_1"], "playing": false}}
  ```
  `label` = text content (first 60 chars) for text, `kind` for shapes, name otherwise. Tracks listed bottom (index 0) to top. A clip also carries each look field (visual clips: x, y, scale, rotation, flipX, opacity, crop, effects) and sound field (video/audio: volume, muted, audioFadeIn, audioFadeOut) whose value differs from a new clip's default; for `effects` only the changed keys. An untouched clip carries none (e.g. `"volume": 0.6, "effects": {"saturation": 0}`).

### Assets — `media/commands.py`

- `import_media` M — `{sources: [string] (absolute local paths or http(s) URLs, 1..50), copy=false, names?: [string]}` → `{assets: [asset]}`. `prepare` does downloads (URLs always land in `media/`, at most 4 GB each), copying (`copy: true`) and ffprobe outside the lock; the handler appends the assets. All sources succeed or nothing is imported. Starts `proxy` jobs for media the browser cannot play. Recordings without a duration are repaired (8.2). Errors: missing file / unreadable media → invalid_params naming the source; download failure → invalid_params with the HTTP status. Undo removes the assets (files stay on disk).
- `import_html` M — `{html | source (absolute .html path or http(s) URL), name?, width?, height? (page size in CSS px; default: the project's), pixelRatio=1 (1..4), layers? (CSS selector), duration? (s; makes a video), start=0 (page time of the still / first frame), fps? (default: project fps), transparent=false (video only)}` → `{assets: [asset], placements: [{assetId, name, props: {x, y, scale}}]}`. `prepare` draws the page in a headless browser (below) and probes the files, which land in `media/`; the handler appends the assets like `import_media`. One of three results: a **still** (one PNG of the page, transparent where the page paints nothing); **layers** (one PNG per element matching `layers`, cut to the pixels it draws and named after its `data-layer` attribute, id, or `layer-N`; a layer inside another is left out of the outer one); or a **video** (`ceil(duration·fps)` frames, frame n at page time `start + n/fps`; H.264 MP4 on a white page, or VP9 WebM with alpha when `transparent`). `props` are the clip fields that show the picture where it sat on the page at its designed size, taking page px as project px: x, y = the centre of its box, `scale = box width / natural width` (5.6). Errors: neither or both of html/source, layers with duration, an odd video size, more than 900 frames, a bad path, a page that does not open, an invalid or unmatched selector, a layer that draws nothing, a script error in the page → invalid_params; no browser, or no encoder → unsupported. Files written before a failure are removed. Undo removes the assets (files stay).
- `list_assets` R — `{}` → `{assets: [asset + {"usedBy": n}]}`.
- `rename_asset` M — `{assetId, name}` → `{assetId, name}`. The file on disk is not renamed.
- `remove_asset` M — `{assetId, removeClips=false}` → `{assetId, removedClipIds}`. In use and not removeClips → conflict listing the clip ids. Files are never deleted, so undo restores everything.

### Tracks — `core/commands/tracks.py`

- `add_track` M — `{name?, index? (0..len, default top), id?}` → `{trackId, index}`.
- `update_track` M — `{trackId, patch: {name?, muted?, hidden?, locked?}}` → `{trackId}`. Works on locked tracks.
- `move_track` M — `{trackId, index}` → `{trackId, index}` (0 = bottom). Works on locked tracks (their clips do not change).
- `remove_track` M — `{trackId, removeClips=false}` → `{trackId, removedClipIds}`. Has clips and not removeClips → conflict. Locked → locked.

### Clips — `core/commands/clips.py`

- `add_clip` M — `{type?, assetId?, trackId?, start?, duration?, trimStart?, id?, props?}` → `{clipId, trackId, type, start, duration, box?}`. Type inferred from the asset (a video asset may also make an `audio` clip). Placement: with trackId → that track, start defaults to its end; without → start defaults to the timeline end, on the topmost unlocked free track, else a new track on top. `props` = an `update_clip` patch. `box` = the drawn rect (5.6), present when the natural size is known (not for audio).
- `add_text` M — `{content, start?, duration?, trackId?, x?, y?, id?, style?: <text fields patch>}` → like add_clip (`box` when `services.text_size` is set, which the render extension does).
- `add_shape` M — `{kind, start?, duration?, trackId?, x?, y?, width?, height?, fill?, stroke?, strokeWidth?, radius?, id?}` → like add_clip. Line/arrow defaults per 4.5.
- `update_clip` M — `{clipId, patch}` → `{clipId, warnings?, box?}`. Deep merge (4.8). Warns when a keyframed property's base value is set (use `set_keyframe`). Use `coalesce` for scrubbing. Timing fields in the patch are raw: `start`/`duration` move or resize in place (any clip), `trimStart`/`speed` keep the duration within the asset (video/audio); overlaps are re-checked, the asset invariant is enforced, and transitions/fades that no longer fit are shortened. `trim_clip` and `set_clip_speed` have editor semantics.
- `get_clip` R — `{clipId}` → `{clip, trackId, trackIndex, end, box?, asset?}`.
- `move_clip` M — `{clipId, start?, trackId?}` (one required) → `{clipId, trackId, start}`. Overlap → conflict with free ranges.
- `move_clips` M — `{moves: [{clipId, start?, trackId?}] (1..500)}` → `{moved: [{clipId, trackId, start}]}`. All or nothing; overlaps are checked against the final arrangement only, so swaps and multi-clip drags work.
- `trim_clip` M — `{clipId, start?, end?}` new timeline edges → `{clipId, start, duration, trimStart}`. Moving the start of a video/audio clip changes `trimStart` by Δ·speed (must stay ≥0) and shifts keyframes by −Δ so animation stays put on the timeline; the end is limited by the asset (`max end` in the error). Transitions/fades longer than the new duration are clamped.
- `split_clip` M — `{clipId, time (timeline, strictly inside), rightId?}` → `{leftId, rightId}`. Right part: `start = time`, `trimStart += (time − start)·speed`, keyframes shifted by −(time − start); left keeps transitionIn/audioFadeIn, right keeps transitionOut/audioFadeOut.
- `remove_clips` M — `{clipIds (1+), ripple=false}` → `{removed}`. Ripple shifts later clips on the same track left.
- `duplicate_clips` M — `{clipIds, offset?}` → `{clipIds: {originalId: newId}}`. Default: right after the original on the same track if free, else a free/new track; with offset: start + offset.
- `set_clip_speed` M — `{clipId, speed (0.1..10), keepDuration=false}` → `{clipId, speed, duration}`. Default keeps the source range: duration ×= old/new, and keyframe times, transitions and audio fades scale with the content. `keepDuration` keeps the timeline length (and leaves keyframes, transitions and fades as they are) but fails with `details.maxSpeed` if the source would run past the asset end.
- `detach_audio` M — `{clipId, trackId?, id?}` → `{clipId, audioClipId, trackId}`. For a video clip whose asset has audio: creates an `audio` clip from the same asset with identical timing, volume and fades on `trackId` (else the nearest free track below, else a new bottom track) and mutes the video clip. No audio → invalid_state.

### Animation — `core/commands/animation.py`

- `set_keyframe` M — `{clipId, property (x|y|scale|rotation|opacity), time (clip-local s), value, easing="linear"}` → `{clipId, property, keyframes, warnings?}`. Replaces a keyframe within 1e-6 s. Value range = property range. A time past the clip's duration is accepted (playback never reaches it) with a warning that keyframe times count from the clip's start and how to convert a timeline time.
- `remove_keyframe` M — `{clipId, property, time}` → `{clipId, property, keyframes}`. None at that time → not_found listing the times.
- `clear_keyframes` M — `{clipId, property?}` → `{clipId, cleared: [props]}`. The base value applies again.
- `add_zoom` M — zoom-and-pan on a visual clip (typically a screen recording): `{clipId, start (timeline s), duration (s held zoomed, ramps included), scale (zoom factor, 1.05..20), focusX, focusY (project px of the point to zoom into), rampDuration=0.6, easing="easeInOut", zoomOut=true}` → `{clipId, keyframes: {scale, x, y}}`. Maths: with the resolved state `(x0, y0, s0)` at the zoom start, target `s1 = s0·scale`, `x1 = W/2 + (x0 − focusX)·scale`, `y1 = H/2 + (y0 − focusY)·scale` (the focus point moves to the frame centre); then, if the natural size is known (`known_natural_size`, 5.6: media, shapes, and text when the render extension is loaded) and the drawn rect covered the frame before, clamp x1 to `[W − w1/2, w1/2]` and y1 to `[H − h1/2, h1/2]` (no empty edges), with `w1, h1` the new drawn size. Writes keyframes (clip-local `a = start − clip.start`): at `a` the current values (easing = given), at `a + ramp` the targets (linear), and if zoomOut at `a + duration − ramp` the targets (easing) and at `a + duration` the original values; existing x/y/scale keyframes inside `[a, a + duration]` are replaced. Range outside the clip → invalid_params.
- `set_transition` M — `{clipId, which (in|out|both), type (or null to remove), duration=0.5}` → `{clipId, transitionIn, transitionOut}`.

### Markers — `core/commands/markers.py`

- `add_marker` M — `{time, label="", color="#f5a524", id?}` → `{markerId}`.
- `update_marker` M — `{markerId, patch: {time?, label?, color?}}` → `{markerId}`.
- `remove_marker` M — `{markerId}` → `{markerId}`.

### History — `core/commands/history.py`, `batch.py`

- `undo` M (not undoable) — `{}` → `{canUndo, canRedo}`; empty → invalid_state.
- `redo` M (not undoable) — same.
- `batch` M — `{commands: [{name, params}] (1..500)}` → `{results: [...]}` (6.3).

### UI — `core/commands/ui.py`

- `set_playhead` S — `{time}` → `{ui}`; clamped to 0..duration.
- `select_clips` S — `{clipIds, mode="replace"|"add"|"remove"}` → `{ui}`.
- `play` S — `{}` → `{ui}`; empty timeline → invalid_state.
- `pause` S — `{}` → `{ui}`.
- `get_ui_state` R — `{}` → `{ui}`.

### Render — `render/commands.py`

- `render_frame` R — `{time, width=960 (16..3840; height keeps the aspect, even)}` → `image_result(png, time, width, height)`. Uses the same FFmpeg pipeline as export, in a worker thread. This is how an agent sees the edit. A missing media file in use at that time → invalid_state.
- `export_video` S — `{format="mp4"|"webm"|"gif", width? (default project width, even; height keeps the aspect), fps? (default project fps; gif default 15, max 30), quality="high"|"medium"|"low", start=0, end? (default duration), outputPath? (absolute; default `<workspace>/exports/<name>-<YYYYmmdd-HHMMSS>.<ext>`), includeAudio=true}` → `{jobId, outputPath, job, warnings?}`. Range: `start` at or after the end of the timeline → invalid_state; an `end` past it is cut to the timeline's end with a warning. Snapshots the project when called, so editing can continue. One export runs at a time (`MAX_RUNNING` in `render/export.py`): later ones stay `queued`, in the order asked, with `message` = their place in line ("waiting for 2 earlier exports to finish"), and start by themselves when the one before ends (done, failed or cancelled). Its output name is reserved as an empty file while it waits. An existing file is never overwritten (a numeric suffix is added). mp4 = H.264 (yuv420p, BT.709, CRF 18/23/28, preset medium) + AAC 192k, `+faststart`; webm = VP9 (CRF 28/33/40, `-b:v 0`) + Opus 160k; gif = palettegen/paletteuse, no audio. Empty range → invalid_state; missing media → invalid_state naming the asset; encoder missing from this FFmpeg → unsupported.
- `get_audio_levels` R — `{start=0, end? (default duration), window? (s, ≥0.01, default 0.5), trackIds?, clipIds?}` → `{start, end, window, columns: ["time", "peak", "rms"], levels: [[time, peak, rms], …], warnings?}`. How an agent hears the edit: the export's mix measured per window (5.11); `time` = timeline seconds at the window's start, levels in dBFS with −100 for silence. `trackIds`/`clipIds` mix only those clips (their union), as if the rest were muted. At most 200 rows: a window that would give more is widened to the next 1-2-5 step (warning when the caller set it); a window above 1 s is whole seconds. Runs on a deep copy of the project in a worker thread (600 s FFmpeg timeout; about 10 s for a one-hour timeline). Warnings: `end` past the timeline (cut to it), a widened window, a requested track or clip that adds no sound (and why), peaks above 0 dBFS. Empty timeline or `start` at/after its end → invalid_state; `end` < `start` + 0.01 → invalid_params; unknown id → not_found; missing media → invalid_state.
- `get_export_status` R — `{jobId}` → `{job}`.
- `cancel_export` S — `{jobId}` → `{job}` (status `cancelled`; partial file removed). Already finished → invalid_state.
- `list_exports` R — `{}` → `{jobs}` (kind export, newest first, this server session).

Export job:
```json
{"id": "job_3", "kind": "export", "status": "running", "progress": 0.42, "message": "frame 302/720",
 "createdAt": "…", "finishedAt": null, "format": "mp4", "outputPath": "C:/Users/me/SaorStudios/exports/demo-20261117-234500.mp4",
 "downloadUrl": "/api/exports/job_3/download", "error": null}
```
`status`: queued → running → done | failed | cancelled. Jobs live in memory only. A queued export that is cancelled never starts FFmpeg; its reserved file is deleted.

### Fonts — `render/commands.py`

- `list_fonts` R — `{}` → `{fonts: [{family, styles: [{weight, italic}]}]}`.

### Help — `mcp/commands.py`

- `get_guide` R — `{}` → `markdown_result(guide)`: the agent guide (`mcp/guide.md`), the same text as the `saor://guide` resource. It is a command because many MCP clients give the model the tools but never show it resources.

Not implemented: captions/transcription, cursor effects, nested timelines.

---

## 8. HTTP and WebSocket contract

### 8.1 Core — `server/routes_core.py`

| route | response |
|---|---|
| `GET /api/health` | `{"ok": true, "version": "0.1.0", "projectId": "…", "revision": 3}` |
| `GET /api/state` | `{revision, project, ui, canUndo, canRedo, jobs, activity}` (activity = last 50) |
| `GET /api/commands` | `{"commands": [{name, category, summary, description, params, mutates, undoable, readOnly, destructive}]}` sorted by name |
| `POST /api/command` | 200 `{"ok": true, "result": {…}, "revision": 4}` or 4xx/500 `{"ok": false, "error": {code, message, details?}}` |
| `GET /api/docs` | FastAPI's interactive docs (`/api/openapi.json`) |

### 8.2 Media — `media/routes.py`

| route | contract |
|---|---|
| `POST /api/upload` | multipart, field `files` (one or more). Files are streamed to `projects/<id>/media/` (unique names), then `import_media {sources: [paths]}` runs with `source="gui"`. Response = the `/api/command` envelope of that command; on failure the uploaded files are removed. |
| `GET /media/{assetId}` (and HEAD) | the browser-playable file: the proxy if ready, else the original, with the right `Content-Type`. Unknown id or missing file → 404 JSON error. |
| `GET /media/{assetId}/thumbnail?time=0&height=120` | `image/jpeg` (height 8..2160); video frame nearest `time` (clamped), or the scaled image. Audio-only → 404. Cached in `cache/`. |
| `GET /media/{assetId}/filmstrip?height=48&count=20` | `image/jpeg` horizontal sprite of `count` (1..200) tiles; tile i is the frame at `(i + 0.5)·duration/count`; tile width `round(height·width/height_asset)`; header `X-Tile-Width`. Video only. |
| `GET /media/{assetId}/waveform?peaksPerSecond=100` | `{"peaksPerSecond": 100, "duration": 12.48, "peaks": [0.0, 0.12, …]}` — max \|sample\| of the mono mix per bucket, 0..1, 3 decimals, `ceil(duration·pps)` values (pps 1..1000). No audio → 404. |

Proxies (`media/transcode.py`; `proxy_kind(asset)` decides): media the browser
cannot play gets a `proxy` job that writes
`<workspace>/proxies/<pathKey>-<versionKey>.<ext>`. A proxy belongs to the
source file as it is, not to an asset or a project: `pathKey` is a hash of the
file's path (`normpath` + `normcase`, so one file however it is spelled) and
`versionKey` a hash of its size and modification time. Every project in the
workspace that imports the same file uses the same proxy, so a second project
plays it at once, and assets asking while it is being made join the running job
(their ids are added to the job's `assetIds`). At most one job runs per file.
When the file changes, its name no longer matches the old proxy, which is never
served again; a new one is made and the old version deleted. Copies of a file
at different paths (`import_media copy=true`, uploads) are different files and
get their own proxies. A missing file gets no job.

| asset | plays as-is when | otherwise proxied to |
|---|---|---|
| video | `.mp4`/`.m4v`/`.mov`/`.webm` file with H.264/VP8/VP9/AV1 video and AAC/Opus/MP3/Vorbis or no audio | H.264 + AAC `.mp4`, fitted inside 1920×1080 (1080×1920 for portrait), never upscaled |
| audio | `.mp3`/`.m4a`/`.aac`/`.mp4`/`.ogg`/`.oga`/`.opus`/`.wav`/`.flac`/`.webm`/`.weba` file with AAC/MP3/Opus/Vorbis/FLAC/PCM | AAC `.m4a` |
| image | `.png`/`.apng`/`.jpg`/`.jpeg`/`.jfif`/`.webp`/`.gif`/`.avif` | `.png` (e.g. BMP, TIFF) |

While a proxy is pending, `/media/{id}` serves the original. On completion the
`job` message (kind `proxy`, `assetIds`) tells the preview to reload those
elements. `/media/{id}` also starts a missing proxy, which covers server
restarts and reopened projects. A failed proxy is not retried until the server
restarts (or the file changes). Proxies are a preview convenience only; export
always reads the original file.

Proxy clean-up happens once, at server start, before requests are taken
(`MediaLibrary.tidy_proxies`). Deleting a project never deletes a proxy. The
pass:

- adopts proxies that versions before shared proxies kept per project
  (`cache/proxy-<assetId>.<ext>`): one is moved to its shared name when its
  file still has the size recorded at import and was not modified after the
  proxy was written. The move is a rename, so it is instant. Stale ones stay
  where they are, unused. `ensure_proxy` makes the same check before it would
  start a job, which covers a file that comes back during a session;
- deletes proxies of paths no project uses, leftover partial files, and other
  versions of a file. It keeps the version matching the file as it is now; if
  the file cannot be read, it keeps the newest.

The pass only deletes names it makes, and nothing written in the last hour.
Another server on the same workspace may be writing or serving such a file;
ffmpeg writes its output every few seconds. If any `project.json` cannot be
read, the pass deletes nothing.

After the first start on this version, proxies live in `proxies/`; an older
build no longer finds them and makes them again.

Recordings without a duration (browser `MediaRecorder` WebM) are repaired on
import: stream-copy remux, falling back to a re-encode. A file the user owns is
never modified — the repaired copy lands in `media/` and becomes the asset's
`path`.

Filmstrips pick one of two strategies by keyframe spacing (seek per tile, or
one decoding pass); tiles may differ by about one frame between them.

**Drawing HTML** (`import_html`; `media/browser.py`, `media/html.py`,
`media/html_page.js`). There is no route for it: the command does the work.

- *Browser.* The Chrome, Edge, Chromium or Brave already installed is started
  headless with a throwaway profile (`$SAOR_BROWSER` names another
  executable), driven over the DevTools protocol through one WebSocket, and
  stopped when the command ends, whatever happens. Nothing is downloaded.
  The process that is started is not always the browser (Edge on Windows
  hands over to a second process and exits), so `browser.py` never relies on
  it: the DevTools address is read from the `DevToolsActivePort` file in the
  profile, the browser is asked to close itself (`Browser.close`), and force,
  when needed, goes to the process id the browser reported for itself.
- *Page.* Inline markup is written to a temporary file (with `<!doctype html>`
  added if it has none) and opened as a `file:` URL, so it can refer to local
  files; a path or URL is opened as it is. Local pages get the bundled fonts
  (`render/fonts/`) as `FontFace`s under their family names. Before a picture
  is taken the page's `load` event, `document.fonts.ready` and, if the page
  sets it, the promise `window.ready` are awaited.
- *Time is stepped, never played.* The page's animation clock is stopped
  before it loads (`Animation.setPlaybackRate 0`). To show page time t,
  `seek(t)` in `html_page.js` calls the page's `window.renderAt(t)` if it
  defines one, then pauses every CSS animation, CSS transition and Web
  Animation at `t − (the time it first appeared)` — 0 for those present at the
  first seek — and every SVG at t, and waits one frame. So a video frame shows
  exactly its page time however slow the drawing is, and an animation can be
  drawn in pieces. Timers, `requestAnimationFrame` loops and `<video>`
  elements run in real time and are not synchronised.
- *Layers.* For each matching element in turn, everything else is hidden with
  `visibility` (other layers nested inside it included), the viewport is
  captured on a transparent background, and the picture is cut to the bounding
  box of its non-transparent pixels. Ink outside the page is lost.
- *Video.* Each frame is a PNG screenshot piped into FFmpeg: H.264 (CRF 16) or,
  with transparency, VP9 with an alpha plane (CRF 20); BT.709, one keyframe per
  second. Measured at about 8 frames per second at 1080p; at most 900 frames
  per call and 15 minutes per job.

### 8.3 Render — `render/routes.py`

| route | contract |
|---|---|
| `GET /api/frame?time=1.5&width=960` | `image/png` composite at that time (section 5). Any `rev` query param is ignored (cache busting). Errors → JSON 4xx. |
| `GET /api/exports/{jobId}/download` | the finished file as an attachment; 409 if not done. |
| `GET /api/fonts` | `{"fonts": [{"family": "Inter", "styles": [{"weight": 400, "italic": false, "file": "Inter-Regular.ttf", "url": "/fonts/Inter-Regular.ttf"}, …]}]}` |
| `GET /fonts/{file}` | a listed font file (`font/ttf`, `font/otf` or `font/woff2`). |

### 8.4 MCP — `mcp/`

- `/mcp` and `/mcp/` are plain routes (no redirect: many MCP clients do not
  follow a 307 on POST). Streamable HTTP, **stateless** (no session ids; all
  state lives in the Store) with **JSON responses** (one POST → one JSON body,
  no SSE). `GET` answers 405.
- Tools = `registry.catalogue()` 1:1, generated on every `tools/list`.
- Resources: `saor://project` (full document), `saor://timeline`
  (the `get_timeline` result), `saor://guide` (`mcp/guide.md`, which the
  `get_guide` tool returns too).
- Client setup and the agent workflow: [MCP.md](MCP.md).

### 8.5 WebSocket `/ws`

Server → client (one JSON object per message):

```json
{"type": "hello", "revision": 3, "project": {…}, "ui": {"playhead": 0, "selection": [], "playing": false},
 "canUndo": true, "canRedo": false, "jobs": [], "activity": [ … ]}
{"type": "project", "revision": 4, "project": {…}, "canUndo": true, "canRedo": false}
{"type": "ui", "ui": {"playhead": 2.0, "selection": ["clip_1"], "playing": false}, "changed": ["playhead"], "source": "mcp"}
{"type": "job", "job": { …job dict… }}
{"type": "activity", "entry": { …activity entry… }}
```

- `hello` is sent once on connect (same body as `GET /api/state` plus `type`).
- A mutating command produces `project` then `activity`. UI commands produce
  `ui` then `activity`.
- A client that falls 256 messages behind is closed (code 1013); it reconnects
  and gets a fresh `hello`.

Client → server:

```json
{"type": "ui_state", "ui": {"playhead": 4.2, "playing": true, "selection": ["clip_1"]}}
```

Any subset of the three fields; malformed fields are ignored. Mirrored
silently (not echoed). Sent by `api.connect()` at most every 250 ms, only when
changed.

---

## 9. Python module interfaces

### 9.1 core

```python
# errors.py
class CommandError(Exception): code, message, details, http_status, to_dict()
def not_found(kind, wanted, existing_ids) -> CommandError

# schema.py
num(desc, minimum=None, maximum=None, default=None, exclusive_minimum=None)
integer(desc, minimum=None, maximum=None, default=None)
string(desc, enum=None, pattern=None, default=None, min_length=None, max_length=None)
boolean(desc, default=None); color(desc, default=None); hex_color(desc=None, default=None)
ident(desc)            # an id with the id pattern
ref(desc=None)         # a reference to an existing id (no pattern; description optional)
array(items, desc, min_items=None, max_items=None); obj(props, required=(), description=None, additional=False)
nullable(schema); defaults_of(schema); validate(schema, value, path="params") -> [problem strings]

# registry.py
class Registry: command(...) decorator, add(spec), get(name), validate_params(spec, params), catalogue()
REGISTRY; command = REGISTRY.command; CATEGORIES; image_result(data, mime_type="image/png", **extra)
markdown_result(text)

# model.py  (constants: PROJECT_VERSION, MIN_DURATION, SPEED_RANGE, CLIP_TYPES, SOURCE_TYPES, ASSET_TYPES,
#            VISUAL_TYPES, AUDIO_TYPES, EASINGS, TRANSITION_TYPES, DEFAULT_DURATION, PROJECT_SETTINGS,
#            TEXT_FIELDS, SHAPE_FIELDS, FIELD_SCHEMAS, TIMING_FIELDS, EDITABLE_BY_TYPE, NULL_BASES,
#            TEXT_DEFAULT, SHAPE_DEFAULT, KEYFRAME)
new_id(prefix); now_iso()
new_project(name, width, height, fps, project_id=None); new_track(name, track_id=None)
new_clip(project, clip_type, asset=None, clip_id=None); clip_type_for_asset(asset)
find_track(project, id); find_clip(project, id) -> (track, clip); find_asset(project, id); iter_clips(project)
all_ids(project); claim_id(project, wanted, prefix); ensure_unlocked(track)
free_gaps(track, ignore_id=None); is_free(track, start, dur, ignore_id=None); check_free(track, start, dur, ignore_id=None)
insert_clip(track, clip); sort_clips(track); fit_to_duration(clip, keep=())
shift_keyframes(clip, delta); scale_keyframe_times(clip, factor)
deep_merge(target, patch); validate_patch(clip, patch); validate_clip(project, clip); validate_project(project)
patch_schema(clip_type); any_patch_schema(); rescale_project(project, w, h)
# clip_end / project_duration / ANIMATABLE / EPS come from timing.py

# timing.py — section 5: clamp, ease, keyframe_value, clip_end, is_active, source_time, project_duration,
#   frame_index, frame_time, frame_count, visible_clips, audible_clips, audio_gain, transition_progress,
#   resolve_visual, contain_size, natural_size, drawn_rect, crop_rect, wrap_lines, layout_text;
#   EPS, ANIMATABLE, SLIDE_DIRECTIONS

# store.py
class Store:
    project, revision, ui, activity, history, services, workspace, registry, lock
    open_initial()
    async execute(name, params=None, source="api", coalesce=None) -> dict
    async prepare_nested(name, params) -> (params, prepared)   # batch: before the lock
    async run_nested(ctx, name, params, staged=None) -> dict    # batch: on the shared working copy
    set_ui(changes, source, broadcast=True) -> ui dict
    can_undo, can_redo, project_message(), state()
class History: push(snapshot), undo(current), redo(current), clear(), undo_stack, redo_stack, limit
class Context: project, store, services, source, prepared

# workspace.py
class Workspace(root): root, projects_dir, exports_dir, proxies_dir, project_dir(id), media_dir(id), cache_dir(id),
    exists(id), save(project), load(id), list(), trash(id), delete(id), last_project_id(), set_last_project_id(id)
write_json_atomic(path, data)

# jobs.py
class Jobs(publish): create(kind, **fields) -> job; update(id, **fields); update_threadsafe(id, **fields);
    get(id); list(kind=None); loop  # set at startup
TERMINAL  # ("done", "failed", "cancelled"): updates to a job in one of these states are ignored
```

Workspace layout:

```
<workspace>/settings.json                    {"lastProjectId": "proj_…"}
<workspace>/projects/<projectId>/project.json
<workspace>/projects/<projectId>/media/       files Saor Studios owns (uploads, recordings, downloads, copies)
<workspace>/projects/<projectId>/cache/       thumbnails, filmstrips, waveforms (deletable)
<workspace>/proxies/                          browser-playable proxies shared by all projects (deletable; 8.2)
<workspace>/exports/                          default export folder
<workspace>/trash/                            transient: a deleted project's folder while it is removed
```

### 9.2 Composition root — `saor/app.py`

```python
@dataclass
class Services:
    config: Config; registry: Registry; workspace: Workspace; hub: Hub; jobs: Jobs; store: Store
    media      # media.library.MediaLibrary   (set by media.setup)
    exporter   # render.export.Exporter       (set by render.setup)
    fonts      # render.fonts.FontRegistry    (set by render.setup)
    text_size  # clip["text"] -> {width, height} natural size (set by render.setup; used for `box`, 5.6)
    extensions # the EXTENSIONS modules, in setup order

EXTENSIONS = (media, render, mcp)   # imported directly; a broken install fails at startup
def build_services(config) -> Services
```

`build_services` imports `core.commands` (registering the core commands),
builds the core services, opens the initial project, then calls `setup(services)`
of the `media`, `render` and `mcp` packages, in that order. `server.app.create_app`
then calls each package's `mount(app, services)`. Each package's `__init__.py`
defines:

```python
def setup(services) -> None:
    """Create service objects, attach them to services, import the commands module
    (so @command registrations run). Must be fast and must not need FFmpeg
    (tests build services many times)."""

def mount(app, services):   # optional
    """app.include_router(...) / add routes. May return an async context manager
    that is entered at startup and exited at shutdown (the MCP session manager)."""
```

### 9.3 Server — `saor/server/`

```python
server/app.py         create_app(config=None, services=None) -> FastAPI   # app.state.services
server/ws.py          class Hub: publish(message) (sync, event-loop thread); serve(websocket, store)
server/security.py    class LocalOnlyMiddleware(app, allowed_hosts)
server/routes_core.py router
```

Route handlers get services via `request.app.state.services`. Each package's
routes live in its own `routes.py` and are included by its `mount()`; mount
order is core → media → render → mcp → `/ws` → static `/` (the static mount
must come last).

Threading rule: `Hub.publish`, `Store.*` and `Jobs.update` must be called on
the event loop. Worker threads use `Jobs.update_threadsafe` (or
`loop.call_soon_threadsafe`).

### 9.4 FFmpeg — `saor/ffmpeg.py`

```python
binary(name) -> str          # absolute path of "ffmpeg"/"ffprobe", or CommandError("unsupported", how to install)
argv(name, args) -> list     # adds -hide_banner (and -nostdin for ffmpeg)
run(name, args, timeout=600) -> bytes   # stdout; raises FFmpegError(message, stderr) on failure/timeout
run_argv(command, timeout=600) -> bytes # same for a complete command line built with argv()
popen(name, args, **kwargs)  # long-running process (progress parsing); caller reaps it
kill(proc)                   # stop a process and everything it started (also used for the headless browser)
remove_output(path)          # delete a (partial) output file, retrying briefly while Windows holds a lock
version() -> (major, minor)  # cached; (99, 0) for git builds
encoders() -> frozenset      # cached; this build's encoder names
require_encoders(names, what)  # CommandError("unsupported", ...) if one is missing
stderr_tail(data, lines=6)
class FFmpegError(Exception): message, stderr
NO_WINDOW, PIPE, DEVNULL
```

Every ffmpeg/ffprobe call goes through this module and has a timeout (600 s by
default; `render_frame` uses 120 s and reports a timeout as `internal`;
`get_audio_levels` uses 600 s). Long
jobs (proxies, exports) are tracked and killed on shutdown; short calls
(thumbnails, filmstrips, waveforms) are bounded by their timeouts. Render-only
helpers stay in `render/` (`filter_script_args` and `audio_channels` in
`graph.py`). Callers turn `FFmpegError`
into the `CommandError` that fits (bad input media vs. a rendering failure).
Nothing runs at import time, so the app starts and the tests build services
without FFmpeg installed. FFmpeg 7.1 is what Saor Studios was tested with; the
missing-binary message asks for FFmpeg 6 or newer, and `render/graph.py`
switches between `-/filter_complex` (FFmpeg 7+) and `-filter_complex_script`
(older) by `version()`; versions before 7 have not been tested.

### 9.5 Media — `saor/media/`

```python
media/__init__.py   setup(services): services.media = MediaLibrary(services); import commands
                    mount(app, services): include routes; returns a context that calls shutdown() on exit
media/probe.py      probe(path) -> dict   # asset fields except id/name/createdAt; raises CommandError
media/files.py      URL download (4 GB cap, per-read timeout, overall deadline), safe file names, copying into media/
media/browser.py    find_browser() -> path | CommandError("unsupported"); candidates();
                    async with open_page(width, height, pixel_ratio=1, transparent=True) as page:
                        page.send(method, **params), page.evaluate(js), page.event(name), page.screenshot()
media/html.py       async render(job, media_dir, fonts) -> [{"path", "name", "box"}]   # still, layers or video
                    default_name(job); frame_count(job); MAX_FRAMES, MAX_LAYERS
media/html_page.js  runs inside the drawn page: ready(), seek(seconds), findLayers(selector), solo(index)
media/library.py    class MediaLibrary:
                        async stage(sources, copy, project_id) -> list[dict]   # import_media's prepare step
                        async stage_html(job, project_id) -> [(asset, box)]    # import_html's prepare step
                        playable_path(project, asset_id) -> Path   # proxy if ready, else original
                        async thumbnail(project, asset_id, time, height) -> Path
                        async filmstrip(project, asset_id, height, count) -> (Path, tileWidth)
                        async waveform(project, asset_id, peaks_per_second) -> dict
                        proxy_path(asset) -> Path | None   # shared name for the file as it is now
                        ensure_proxy(asset, project_id=None) -> job | None   # joins a running job for the file
                        tidy_proxies() -> (adopted, removed)   # blocking; the start-up pass (8.2)
                        async shutdown()     # kill running proxy transcodes, delete partial files
media/frames.py     thumbnails, filmstrip tiles, waveform peaks
media/transcode.py  proxy_kind(asset), make_proxy(...), repair_duration(...)
media/commands.py   import_media, import_html, list_assets, rename_asset, remove_asset
media/routes.py     /api/upload, /media/{assetId}[/thumbnail|/filmstrip|/waveform]
```

FFmpeg/ffprobe calls run in worker threads (`asyncio.to_thread`) and never
block the event loop. Cache file names include the asset id and parameters.
The browser is driven from the event loop (it is all awaits); starting and
stopping it, and Pillow work on screenshots, run in worker threads.

### 9.6 Render — `saor/render/`

```python
render/__init__.py  setup(services): services.fonts = FontRegistry(); services.exporter = Exporter(services);
                        services.text_size = text size from layout(text, fonts); import commands
                    mount(app, services): include routes (frame, export download, font list, font files);
                        returns a context that calls exporter.shutdown() on exit
render/fonts.py     class FontRegistry: list() -> /api/fonts shape; resolve(family, weight, italic) -> Path (5.9);
                        path_of(file_name)
                    # every .ttf/.otf/.woff2 in render/fonts/ is picked up; family/style from the name table
render/text.py      layout(text, fonts); rasterize_text(text, scale, fonts)   # Pillow, 5.9
render/shapes.py    rasterize_shape(shape, scale)                              # Pillow, 5.10
render/expr.py      FFmpeg expressions of keyframes, easing and transitions (mirrors resolve_visual)
render/graph.py     build_graph(project, start, end, width, fps, include_audio, tmpdir, fonts=None, out_filter="null")
                        -> ffmpeg argv (filter graph written to a file in tmpdir)
                    build_audio_graph(project, start, end, tmpdir, keep=None, out_filter="anull")
                        -> (argv mapping [aout], ids of the clips that sound)   # sound only, for levels
render/frame.py     render_frame(project, time, width=None, fonts=None) -> PNG bytes
render/levels.py    audio_levels(project, start, end, window, track_ids, clip_ids) -> get_audio_levels result;
                        choose_window(length, wanted); measure(project, start, end, window, keep)
render/export.py    class Exporter: async start(project, options) -> (job, warnings); status(job_id);
                        cancel(job_id, message=...)   # kills FFmpeg; the worker removes the partial file
                        list(); async shutdown()      # cancel unfinished exports, join workers, remove partial files
                    # FIFO queue on the event loop, MAX_RUNNING = 1; a job's worker thread starts at its turn
                    # ffmpeg with -progress pipe:1 in a worker thread; job updates hop onto the event loop
render/commands.py  render_frame, get_audio_levels, export_video, get_export_status, cancel_export, list_exports,
                    list_fonts
render/routes.py    GET /api/frame, GET /api/exports/{jobId}/download, GET /api/fonts, GET /fonts/{file}
render/fonts/       bundled OFL fonts + licences (README.md lists them)
```

Text and shape rasterisation and all per-frame values come from
`core/timing.py` (resolve_visual, layout_text, crop_rect, …). Values that
FFmpeg cannot take as expressions are sampled per output frame (5.7), so every
output frame matches `resolve_visual` at that frame's time.

### 9.7 MCP — `saor/mcp/`

```python
mcp/__init__.py   setup(services): registers get_guide; nothing to attach
                  mount(app, services): StreamableHTTPSessionManager(app=build_server(services),
                      stateless=True, json_response=True, security_settings=…);
                      adds plain routes /mcp and /mcp/ (GET -> 405); returns manager.run()
mcp/server.py     build_server(services) -> mcp.server.lowlevel.Server
mcp/stdio.py      main(url, autostart=True) -> exit code    # `saor mcp`
mcp/commands.py   get_guide
mcp/guide.md      the agent guide: the saor://guide resource and the get_guide result
```

- `list_tools`: one Tool per catalogue entry: `name`, `title = summary`,
  `description = summary + "\n\n" + description`, `inputSchema = params`,
  annotations `readOnlyHint = readOnly`, `destructiveHint = destructive`,
  `idempotentHint = False`, `openWorldHint = False`.
- `call_tool`: `await services.store.execute(name, arguments, source="mcp")`.
  Result → a TextContent with `json.dumps(result)` (without `image`) plus an
  ImageContent when `image` is present; `structuredContent` = result minus
  image. A `markdown_result` → one TextContent holding the document, no
  `structuredContent`. `CommandError` → `isError=True` with
  `"<code>: <message>"` and the details.
- `instructions`: a short briefing sent on connect: the data model and units
  (with what scale 1 means and the `box` in results), when to reuse the open
  project and when to make a new one, the workflow (get_timeline → edit with batch → render_frame and
  get_audio_levels to check → export_video → get_export_status), `warnings`, and a pointer to
  `get_guide`.
- `stdio.py`: forwards tools, resources, instructions and results from the HTTP
  endpoint; auto-starts the server as described in section 2. Only MCP protocol
  goes to stdout; human messages go to stderr.

---

## 10. Front-end core and feature conventions

Plain ES modules served as-is: no TypeScript, no bundler, no build step.
Third-party code (Preact, htm) is vendored under `web/vendor/` and resolved by
the import map in `index.html` / `kit.html`.

### 10.1 Core modules (`saor/web/js/core/`)

| module | exports |
|---|---|
| `timing.js` | section 5 functions (camelCase), `EPS`, `ANIMATABLE`, `clamp` |
| `store.js` | `store` ({getState, setState, subscribe}), `createStore`, `initialState`; actions `applyServerMessage(msg)`, `setSelection(ids)`, `setTimeline(patch)`, `setLocal(patch)`, `setDraft(clipId, patch)`, `clearDrafts(clipIds?)`; selectors `selectProject(state)` (drafts merged, memoised), `selectClip(state, id)`, `selectTrackOfClip(state, id)`, `selectAsset(state, id)`, `selectSelectedClips(state)`, `selectDuration(state)`; `findClip(project, clipId)` → `{track, clip}` or null; `mergePatch`, `shallowEqual` |
| `clock.js` | `clock` ({time, playing, seek(t), play(), pause(), toggle(), subscribe(fn(time, playing)) → unsubscribe}), `createClock(opts)` |
| `api.js` | `command(name, params, {coalesce, source})` → result or throws `CommandError {code, message, details, status}`; `getJson(path)`; `connect({url, reportEveryMs})`; `upload(files, {onProgress})`; URL helpers `mediaUrl(id)`, `thumbnailUrl(id, {time, height})`, `filmstripUrl(id, {height, count})`, `waveformUrl(id, {peaksPerSecond})`, `exportDownloadUrl(jobId)` |
| `edits.js` | `draftClipProps`, `commitClipProps`, `clipPropCommands`, `sendCommands`, `upsertKeyframe`, `isKeyframed`, `localTime`, `newId`, `splitTargets`, `zoomAround`, `zoomToFit`, `PPS_MIN`, `PPS_MAX` (10.8) |
| `keys.js` | `parseCombo`, `eventKey`, `matchCombo`, `comboKeys`, `comboLabel`, `isTypingTarget`, `IS_MAC`, `COMBOS`, `shortcutLabel` |
| `activity.js` | `ACTING_MS`, `CONNECTED_MS`, `agentPresence`, `actingRemainingMs`, `nextPresenceChangeMs`, `actorOf`, `relativeTime` (10.10) |
| `uploads.js` | `importFiles(files)` — upload + import, progress in `state.uploads` |
| `fonts.js` | `loadFonts()` — registers the `/api/fonts` files as FontFaces, stores the list in `state.fonts` |
| `format.js` | `timecode(seconds, fps)` → `HH:MM:SS:FF`, `shortDuration(seconds)` → `m:ss` |
| `hooks.js` | `useStore(selector)` (shallowEqual re-render), `useAgentPresence()`, `useNow(ms)`. The only core module importing Preact (`../lib/html.js`) |

Store state shape:

```js
{
  // server state
  connection: 'connecting' | 'open' | 'closed',
  revision, project, canUndo, canRedo, jobs /* newest first */, activity /* oldest first */, fonts,
  // local UI state
  selection: [clipId], activeTool: 'select' | 'razor' | 'hand', snapping: true,
  timeline: { pxPerSecond: 100, scrollX: 0, scrollY: 0 },
  drafts: { [clipId]: patch },
  // shell state (10.6)
  dialog, projectsView, libraryTab, agentCardOpen, drag, pending, uploads, fileDragOver,
}
```

The pure modules (`timing.js`, `store.js`, `clock.js`, `keys.js`,
`activity.js`, `format.js`, and the pure helpers inside features) have no DOM
or Preact imports and are tested with `node --test`; keep them that way.

### 10.2 Startup (`app.js`)

`app.js` imports every feature statically, calls `connect()` (feeds the store,
reports `ui_state`) and `loadFonts()` (before the preview draws text; on
failure a warning toast appears and text falls back to a system font in the
preview only), installs the keymap (`installShortcuts`) and renders the shell.
Each of the library, preview, inspector and timeline panels is wrapped in a
small error boundary, so a crash in one panel shows "<Panel> stopped working"
with a Reload button instead of blanking the app. Panel sizes start from the
tokens and persist in `localStorage` once dragged. `js/theme-boot.js` (a
classic script in `<head>`) applies the saved theme before first paint.

### 10.3 Feature layout

```
web/js/features/<feature>/index.js   exports the feature's root component(s), no required props
web/js/features/<feature>/*.js        private modules
```

| feature | export | what it holds |
|---|---|---|
| `topbar` | `TopBar` | brand, project name, undo/redo, save state, agent presence, theme, Record, Export |
| `library` | `LibraryPanel` | tabs (media, text, shapes, transitions, activity), agent card, drag sources |
| `preview` | `PreviewPanel` | canvas compositor, media elements slaved to the clock, stage gizmo, in-place text editing, transport |
| `inspector` | `InspectorPanel` | project settings (nothing selected), one clip, or bulk edits for several |
| `timeline` | `TimelinePanel` | toolbar, ruler, track headers, lanes, gestures, drops, menus |
| `dialogs` | `Dialogs` | renders whichever dialog `state.dialog` names (export, record, projects, shortcuts) |
| `recording` | capture helpers | screen / camera / microphone capture used by the Record dialog |

Within a feature, pure logic (geometry, placement, snapping, sync decisions,
presets, option tables) lives in its own modules without DOM access so it can
be unit-tested; components and event wiring stay thin.

### 10.4 Conventions

1. **All edits go through `api.command`.** Never mutate `store.project`.
   The new project arrives via the WebSocket; do not apply results locally.
2. **Optimistic drags via drafts.** During a drag (timeline move/trim,
   preview move/scale/rotate, inspector scrub) call `setDraft(clipId, patch)`
   on every pointermove; every view reads `selectProject`/`selectClip` and shows
   it live. On release send ONE command (`move_clip`, `trim_clip`,
   `update_clip`, `move_clips` for multi-clip timeline drags, or a `batch` for
   multi-clip stage drags), then `clearDrafts([ids])` in `finally` (the
   `project` message usually lands first; clearing after the await avoids
   flicker). On error clear drafts and show the message in a toast.
3. **Keyframed properties.** If the dragged property has keyframes, commit
   with `set_keyframe` at the playhead (`clock.time − clip.start`) instead of
   `update_clip`. `core/edits.js` does this (10.8).
4. **Coalesce** keyboard nudges / repeated steppers with
   `{coalesce: \`${field}:${clipId}\`}`.
5. **No feature imports another feature.** Communicate only through the store
   (selection, drafts, timeline zoom, shared keys in 10.6) and the clock.
6. **Per-frame work subscribes to `clock`** and updates canvas/DOM through refs;
   never put per-frame values in the store, never re-render Preact trees per frame.
7. **Playback**: Space → `clock.toggle()`; the timeline sets time with
   `clock.seek(t)` (snapped to frames when paused). Agent `ui` messages are
   applied by `api.connect` automatically.
8. **Global keys** live only in `js/shortcuts.js` (10.9).
9. **Errors**: catch `CommandError` and show `err.message` (it is written to be
   readable).
10. **Preview**: draw by the section 5 spec using `timing.js` (crop rectangles
    always from `cropRect`); slave one `<video>`/`<audio>` element per active
    media clip to `clock` (re-seek a playing element when it drifts more than
    0.15 s, exact seek when paused); `preservesPitch`; a Web Audio gain per
    element; reload elements when a `proxy` job finishes. Stage drags commit x/y
    as whole pixels, scale to 3 decimals and rotation to 1 decimal.
11. **Timeline**: the last track is drawn at the top; filmstrips/waveforms come
    from the URL helpers; snapping to clip edges, playhead and markers when
    `state.snapping`; zoom/scroll in `state.timeline`.

### 10.5 Feature entry points

Each feature's `index.js` exports one root component that takes **no props**
and reads everything from the store and the clock (table in 10.3). `app.js`
lays them out.

### 10.6 Shared local state keys

Set with `setLocal(patch)` / `setTimeline(patch)`; read with `useStore`.

| key | values | written by → read by |
|---|---|---|
| `selection` | clip ids | timeline, preview, shortcuts → everyone |
| `activeTool` | `select` \| `razor` \| `hand` | timeline toolbar, shortcuts → timeline |
| `snapping` | bool | timeline toolbar, shortcuts → timeline, preview |
| `timeline.pxPerSecond` | 2..2000 (`PPS_MIN`/`PPS_MAX`) | timeline, shortcuts |
| `timeline.scrollX`, `timeline.scrollY` | px | timeline, shortcuts |
| `timeline.viewportWidth` | px width of the visible lane area | timeline → shortcuts |
| `dialog` | `null` \| `export` \| `record` \| `projects` \| `shortcuts` | anyone → `Dialogs` |
| `projectsView` | `null` \| `new` | anyone → Projects dialog (open on the "new project" form) |
| `libraryTab` | `media` \| `text` \| `shapes` \| `transitions` \| `activity` | topbar, shortcuts, library |
| `agentCardOpen` | `null` \| bool. `null` = as remembered in `localStorage["saor.agentCard"]` (open unless the user folded the card) | library (the card's title row, which also saves the choice), topbar ("Connect an AI agent" unfolds it without saving) → library |
| `drag` | `null` or a drag payload (10.7) | library → timeline, preview |
| `pending` | count of GUI mutating commands in flight | `api.command` → topbar ("Saving…") |
| `uploads` | `[{id, label, progress}]` | `core/uploads.js` → library |
| `fileDragOver` | bool | shortcuts (OS file drags) → library |

Feature-private state stays in component state. A feature that needs a new
shared key prefixes it with its own name (e.g. `previewZoom`).

Zoom to fit (toolbar button and `Shift+Z` — same formula):
`pxPerSecond = clamp((viewportWidth − 48) / max(duration, 1), 2, 2000)`, `scrollX = 0`.
Zoom in/out by keyboard keeps the playhead in place:
`scrollX' = t·pps' − (t·pps − scrollX)` with `t = clock.time`.

### 10.7 Drag and drop from the library

HTML5 drag and drop. On `dragstart` the source calls
`dataTransfer.setData('application/x-saor', JSON.stringify(payload))`,
sets `effectAllowed = 'copy'` and `setLocal({ drag: payload })` (browsers hide
`getData` during `dragover`, so targets read `state.drag`). On `dragend`:
`setLocal({ drag: null })`.

| payload | command run by the drop target |
|---|---|
| `{kind: "asset", assetId}` | `add_clip {assetId, …}` |
| `{kind: "text", params: {content, style}}` | `add_text {…params, …}` |
| `{kind: "shape", params: {kind, width?, height?, fill?, stroke?, strokeWidth?, radius?}}` | `add_shape {…params, …}` |
| `{kind: "transition", type, duration}` | on a clip: `set_transition {clipId, which, type, duration}`; `which` = `in` on the left half of the clip, `out` on the right half |

Targets:

- **Timeline lane**: `trackId` = that lane, `start` = the snapped drop
  time. Shows a ghost of the default duration (the asset's duration for
  video/audio, 5 s otherwise); positions that would overlap or hit a locked
  track show "not allowed". Dropping above the top track or below the bottom
  track creates the track in the same `batch` (caller-chosen ids, `newId`).
- **Stage**: adds at the playhead (`start = clock.time`, no `trackId` — the
  server picks or creates a track); visual items get `x, y` at the drop point.
- **Without dragging**: double-click or Enter on a media card, or a click on a
  text/shape/transition preset, runs the same command at the playhead with no
  `trackId` (transitions apply to the selected visual clips).
- **OS files**: `js/shortcuts.js` handles `Files` drops anywhere in the window
  (upload → library). Timeline and stage ignore `Files` drags (they do not
  `preventDefault` for them).

### 10.8 Clip property edits (`core/edits.js`)

Any UI that changes `x / y / scale / rotation / opacity` (inspector fields, the
stage gizmo, keyboard nudges) MUST go through `draftClipProps(clip, props)`
while dragging and `commitClipProps(clip, props, opts)` on release. They turn
an edit of a keyframed property into a keyframe at the playhead, so the rule
lives in one place. For several clips at once, build the command list with
`clipPropCommands(clip, props)` per clip and send it with
`sendCommands(commands, opts)` — one command is sent as itself, several as one
`batch` (one undo step).

### 10.9 Keyboard shortcuts (`js/shortcuts.js`)

All window-level key handling lives in that one file; the Shortcuts dialog is
generated from the same `KEYMAP` table, and tooltips use `keys.COMBOS`, so they
cannot disagree. Features add no window key listeners (element-level handlers
inside a focused widget — renaming a track, Escape to cancel a drag — are fine;
a widget that handles a key calls `preventDefault()` and the keymap leaves it
alone). Keys are ignored while focus is in a text input or a modal dialog is
open. "Mod" is Cmd on macOS and Ctrl elsewhere.

| keys | action |
|---|---|
| Space | play / pause |
| ← / → | previous / next frame |
| Shift+← / Shift+→ | back / forward 1 second |
| Home / End | go to start / end |
| Mod+Z; Mod+Shift+Z or Ctrl+Y | undo; redo |
| Delete / Backspace (Shift: ripple) | remove selected clips |
| S | split at the playhead: the selected clips, or with no selection every clip under the playhead on unlocked tracks |
| Mod+D | duplicate selected clips |
| Mod+A, Escape | select all clips, clear selection |
| Alt+arrows (Alt+Shift: 10 px) | nudge selected visual clips by 1 px (coalesced) |
| V, C, H | select, razor, hand tool |
| N | toggle snapping |
| M | add a marker at the playhead |
| + / − , Shift+Z | zoom the timeline in / out, zoom to fit |
| Mod+E, Mod+O, Shift+R, ? | export, projects, record, shortcuts dialog |

### 10.10 Agent presence

Derived from `state.activity` (`core/activity.js`); MCP is stateless, so there
is no session to watch and presence means "used recently":

| state | condition | top-bar label |
|---|---|---|
| `acting` | an entry with `source: "mcp"` in the last 2.5 s | "Agent is editing" |
| `connected` | one in the last 5 minutes | "Agent active" |
| `disconnected` | otherwise | "No agent active" |

The UI says "Agent" (any MCP client can connect) — never a product name.

---

## 11. Where things live and how to extend

### Add a command

1. Pick the module by category: `core/commands/<category>.py` for pure project
   edits, `media/commands.py` for anything needing media I/O,
   `render/commands.py` for rendering. A new module under `core/commands/` must
   be added to the import list in `core/commands/__init__.py`.
2. Declare it with `@command` (6.2): params schema built from `core/schema.py`
   and the `model.py` field schemas, `mutates` / `destructive` / `prepare` as
   needed, an `activity` summary, and a description written for an agent.
3. Raise `CommandError` with an actionable message for every failure.
4. Add tests in `tests/test_commands_<category>.py` (or `test_media_*`,
   `test_render_*`): the happy path, each documented error, and that undo
   restores the project (`tests/conftest.py` has `expect_error` and
   `undo_restores`). Keep `tests/test_registry.py`'s catalogue budget green.
5. Document it in section 7 here and in the tool table in [MCP.md](MCP.md).

That is all: the command is now in `GET /api/commands`, callable at
`POST /api/command`, and listed as an MCP tool (with its schema and hints) on
the next `tools/list`. To expose it in the GUI, call `api.command(name, params)`
from a feature.

### Add a clip property

- `core/model.py`: the field schema in `FIELD_SCHEMAS` (or `TEXT_FIELDS` /
  `SHAPE_FIELDS`), its type list in `EDITABLE_BY_TYPE`, the default in
  `new_clip` (or `TEXT_DEFAULT` / `SHAPE_DEFAULT`), a `NULL_BASES` entry if it
  is a nullable object, and `rescale_project` if it is a pixel size.
  `validate_project` runs on load, so decide how existing `project.json` files
  without the field are handled.
- If it affects rendering: section 5 of this document, the exporter
  (`render/graph.py`, `render/text.py` or `render/shapes.py`) and the preview
  (`features/preview/compositor.js` / `raster.js`), plus render tests that
  measure the exported output.
- If it is time-dependent maths shared by both renderers, it belongs in
  `core/timing.py`, `web/js/core/timing.js` and `tests/fixtures/timing_cases.json`
  — **these three always change together**, and both `tests/test_timing.py` and
  `tests/js/timing.test.js` must pass.
- Inspector: the field row in `features/inspector/fields.js` (it mirrors the
  model ranges) and the section that shows it.
- `mcp/guide.md` if agents should know about it.

### Add a transition type

`model.TRANSITION_TYPES`; the modifier in `timing.py` (`_apply_transition`,
`SLIDE_DIRECTIONS`) and `timing.js`, with new cases in `timing_cases.json`;
the FFmpeg expression in `render/expr.py`; the table in 5.5; the library preset
(`features/library/presets.js`) and the inspector's transition options;
`mcp/guide.md`.

### Add a font for text clips

Drop the `.ttf`/`.otf`/`.woff2` files and the font's licence text into
`saor/render/fonts/`. They are picked up automatically (family and style
come from the font's name table), served at `/fonts/<file>`, loaded by the
preview and used by the exporter. Update `render/fonts/README.md` and
`THIRD_PARTY_NOTICES.md`. Only fonts whose licence allows redistribution
(e.g. SIL OFL).

### Add a UI section or control

- Inspector section: a component in `features/inspector/` added to
  `ClipInspector.js` for the clip types it applies to. Bind controls with
  `PropRow` (`controls.js`) and commit through `bind.js` so drafts, one command
  per edit and error toasts work the same everywhere. Pure logic goes in
  `commands.js` / `keyframes.js` / `values.js` with tests in
  `tests/js/inspector.test.js`.
- Use kit components from `js/ui/index.js` and tokens only (see
  [DESIGN.md](DESIGN.md)); feature styles go in that feature's stylesheet.
- A new global shortcut is a row in `KEYMAP` (`js/shortcuts.js`).
- A new kit component: one file in `js/ui/`, exported from `js/ui/index.js`,
  styled in `css/components.css`, shown on `kit.html` (`js/kit.js`), listed in
  DESIGN.md.

### Upgrade a vendored front-end library

See "Updating a vendored item" in [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).

---

## 12. Running and testing

```
.venv/Scripts/python.exe -m saor serve --port 8760 [--workspace DIR] [--no-open]   # Windows venv
python -m pytest -q
node --test "tests/js/*.test.js"
```

- pytest uses `asyncio_mode=auto`; build services per test from the
  `tests/conftest.py` fixtures (`config`, `services`, `store` — the store
  fixture records broadcasts in `store.published`).
- Tests that need FFmpeg/ffprobe are skipped when they are not on `PATH`.
  Render and export tests measure the produced video and audio (geometry,
  animation, effects, levels, fades, speed). Test media is generated with
  `ffmpeg -f lavfi` (`tests/media_fixtures/`).
- `tests/test_media_html.py` draws small pages and measures the pictures: where
  each layer lands, and which page time each video frame shows. Those tests
  need a Chromium-family browser as well and are skipped without one.
- HTTP tests: `httpx.ASGITransport` with `base_url="http://127.0.0.1:8760"`
  (the security middleware rejects the default `testserver` host). WebSocket
  tests: `starlette.testclient.TestClient(app, base_url=…)` and
  `client.websocket_connect("ws://127.0.0.1:8760/ws")`.
- JavaScript tests cover the pure front-end modules (timing, store, clock,
  keymap, timeline, preview, inspector, library, dialogs, recording helpers);
  they need Node 22 or newer and no `npm install`.
- Every new command needs tests for its happy path and each documented error.
- Parity: preview and export are compared by rendering the same project in both;
  boxes must match within 1 px.
