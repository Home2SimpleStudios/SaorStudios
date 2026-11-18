# Clipwright agent guide

Clipwright is a video editor running on the user's machine. You edit the
*current project* with tools; the user watches the editor GUI update live.
Every tool is an editor command, validated and logged exactly like a click in
the GUI. Every project edit can be undone with `undo`.

## Data model cheat-sheet

Units and coordinates

- Time: seconds (float). Keyframe times are seconds **from the clip start**.
- Space: project pixels, origin top-left, y down. A clip's `x`, `y` is its
  **centre**; the default is the frame centre (`width/2`, `height/2`).
- `scale` 1 = natural size: video/images are fitted inside the frame (aspect
  kept), text is its laid-out box, shapes are `shape.width x shape.height`.
- `rotation` in degrees clockwise; `opacity` 0..1; colours `#rrggbb` or
  `#rrggbbaa`.

Project = settings (`width`, `height`, `fps`, `backgroundColor`) + `assets`
(imported media) + `tracks` + `markers`. Duration = end of the last clip.

Tracks are layers: **index 0 is the bottom**, the last track is drawn on top.
A track holds clips that never overlap in time (overlaps fail with `conflict`
and the error lists the free ranges). Hidden tracks are not drawn, muted tracks
are silent, locked tracks refuse clip edits (`update_track` unlocks).

Clip types

| type | needs | main fields |
|---|---|---|
| video | assetId | trimStart, speed, volume, muted, audio fades + all visual fields |
| audio | assetId | trimStart, speed, volume, muted, audioFadeIn/Out |
| image | assetId | visual fields |
| text | - | `text` {content, fontFamily, fontSize, fontWeight, italic, color, align, lineHeight, boxWidth, background, stroke, shadow} |
| shape | - | `shape` {kind rect/ellipse/line/arrow, width, height, fill, stroke, strokeWidth, radius} |

Visual fields (video, image, text, shape): `x, y, scale, rotation, opacity`,
`crop` {left, top, right, bottom as fractions 0..1}, `effects` {brightness,
contrast, saturation (1 = unchanged), blur (px)}, `transitionIn` /
`transitionOut` {type: fade | zoom | slide-left | slide-right | slide-up |
slide-down, duration}, `keyframes` {x|y|scale|rotation|opacity: [{time, value,
easing}]}. Easing: linear, easeIn, easeOut, easeInOut, hold. A property with
keyframes ignores its base value.

`update_clip` patches are deep-merged: `{"text": {"color": "#ff0000"}}` keeps
the other text fields; `null` clears a nullable object (`transitionIn`,
`text.background`, ...).

## Working loop

1. `get_timeline` - ids, positions and the user's playhead/selection.
2. Edit. Prefer one `batch` for several steps: atomic (all or nothing) and a
   single undo step. Give new objects your own ids (`"id": "title"`) so later
   commands in the batch can use them.
3. `render_frame` {"time": t} - look at the result. Check one frame per change.
4. `export_video` - returns a `jobId`; poll `get_export_status` until `done`
   (or `failed`, with the error).

Working with the user: `get_ui_state` gives their playhead and selection
("this clip" usually means the selection). `set_playhead` and `select_clips`
show them what you changed. If you get something wrong, `undo`.

Errors name the problem, the valid range or the existing ids, and the command
that fixes it - read them and retry.

## Worked examples

### Title card over a dark background (first 4 s)

```json
{"name": "batch", "arguments": {"commands": [
  {"name": "add_track", "params": {"id": "titles"}},
  {"name": "add_shape", "params": {"id": "bg", "kind": "rect", "trackId": "titles", "start": 0, "duration": 4,
                                   "width": 1920, "height": 1080, "fill": "#101820"}},
  {"name": "add_track", "params": {"id": "titles-text"}},
  {"name": "add_text", "params": {"id": "title", "trackId": "titles-text", "content": "Product tour",
                                  "start": 0, "duration": 4, "y": 500,
                                  "style": {"fontSize": 120, "fontWeight": 800}}},
  {"name": "set_transition", "params": {"clipId": "title", "which": "both", "type": "fade", "duration": 0.6}}
]}}
```

Then `render_frame` {"time": 2}. (Sizes assume a 1920x1080 project; read the
real size from `get_timeline`.)

### Zoom-and-pan on a screen recording

The recording `clip_rec` is on the timeline. Zoom 2x into the point (1500, 300)
- e.g. a button in the top right - from 12 s, holding for 4 s in total:

```json
{"name": "add_zoom", "arguments": {"clipId": "clip_rec", "start": 12, "duration": 4,
                                   "scale": 2, "focusX": 1500, "focusY": 300}}
```

It writes x/y/scale keyframes (ramp in 0.6 s, hold, ramp out). Check with
`render_frame` {"time": 14}. To stay zoomed, pass `"zoomOut": false`.

### Cross-dissolve between two clips

Transitions on one track cannot overlap, so put the second clip on a track
above and overlap it with the first by the dissolve length. Clip A
(`clip_a`, 0-10 s) is on track 0:

```json
{"name": "batch", "arguments": {"commands": [
  {"name": "add_track", "params": {"id": "upper"}},
  {"name": "add_clip", "params": {"id": "clip_b", "assetId": "asset_b", "trackId": "upper", "start": 9}},
  {"name": "set_transition", "params": {"clipId": "clip_b", "which": "in", "type": "fade", "duration": 1}},
  {"name": "set_transition", "params": {"clipId": "clip_a", "which": "out", "type": "fade", "duration": 1}}
]}}
```

Fading only the upper clip in is enough when the lower clip is opaque; fading
both also works over a coloured background.

### Picture-in-picture (webcam in the bottom-right corner)

Main video on the lower track, webcam asset `asset_cam` on a track above,
scaled to 30 % and moved to the corner (1920x1080 frame: the scaled video is
576x324, so its centre goes to 1920 - 288 - 40, 1080 - 162 - 40):

```json
{"name": "batch", "arguments": {"commands": [
  {"name": "add_track", "params": {"id": "pip"}},
  {"name": "add_clip", "params": {"id": "cam", "assetId": "asset_cam", "trackId": "pip", "start": 0,
                                  "props": {"scale": 0.3, "x": 1592, "y": 878}}}
]}}
```

Optional: a white frame behind it with `add_shape` (rect 588x336 on a track
between the two), or `"crop"` to cut away the webcam's edges.

### Captions / lower thirds

`add_text` with `"y"` near the bottom and a background box:

```json
{"name": "add_text", "arguments": {"content": "Jane Doe\nHead of Design", "start": 3, "duration": 4,
                                   "x": 400, "y": 930,
                                   "style": {"fontSize": 48, "align": "left", "background": {"color": "#000000b3"}}}}
```

## Tips

- Import media with `import_media` (absolute paths or URLs), then `add_clip`
  {assetId}. Without `trackId`/`start`, clips are appended at the end of the
  timeline on a free track.
- Cut with `split_clip`, shorten with `trim_clip`, remove gaps with
  `remove_clips` {"ripple": true}.
- `get_clip` returns every field of one clip; `get_project` the whole document.
- `play` / `pause` drive the GUI preview; they do not affect the project.
- `list_fonts` lists the font families for `text.fontFamily` (unknown names
  fall back to Inter).
- Exports go to the workspace `exports` folder unless you give `outputPath`;
  `export_video` accepts `start`/`end` for a range and `format` mp4, webm or
  gif. `cancel_export` stops a running export.
