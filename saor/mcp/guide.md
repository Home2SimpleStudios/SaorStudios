# Saor Studios agent guide

Saor Studios is a video editor running on the user's machine. You edit the
*current project* with tools; the user watches the editor GUI update live.
Every tool is an editor command, validated and logged exactly like a click in
the GUI. Every project edit can be undone with `undo`.

## Data model cheat-sheet

Units and coordinates

- Time: seconds (float). Keyframe times are seconds **from the clip start**.
- Space: project pixels, origin top-left, y down. A clip's `x`, `y` is its
  **centre**; the default is the frame centre (`width/2`, `height/2`).
- `scale` 1 = natural size. For video and images that is **fitted to the
  frame** (aspect kept), not the file's pixel size: a 400x200 logo is 1920x960
  at scale 1 in a 1920x1080 project. Text is its laid-out box, shapes are
  `shape.width x shape.height`. For a wanted width, scale = wanted width /
  width at scale 1; the `box` in clip results gives the drawn size.
- `rotation` in degrees clockwise; `opacity` 0..1; colours `#rrggbb` or
  `#rrggbbaa`.
- `flipX: true` mirrors a clip left-right in place (same `box`): use it for a
  source that arrives mirrored, such as a camera or programme feed whose text
  reads backwards. `crop` stays in source coordinates, so on a mirrored clip
  the source's left edge is drawn on the right, and changing an uneven crop
  afterwards slides the picture: crop first, then flip.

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

Visual fields (video, image, text, shape): `x, y, scale, rotation, flipX,
opacity`, `crop` {left, top, right, bottom as fractions 0..1}, `effects`
{brightness, contrast, saturation (1 = unchanged), blur (px)}, `transitionIn` /
`transitionOut` {type: fade | zoom | slide-left | slide-right | slide-up |
slide-down, duration}, `keyframes` {x|y|scale|rotation|opacity: [{time, value,
easing}]}. Easing: linear, easeIn, easeOut, easeInOut, hold. A property with
keyframes ignores its base value.

`update_clip` patches are deep-merged: `{"text": {"color": "#ff0000"}}` keeps
the other text fields; `null` clears a nullable object (`transitionIn`,
`text.background`, ...).

## Working loop

1. `get_timeline` - ids, positions and the user's playhead/selection. Clips
   also list any look and sound fields changed from the defaults (x, y,
   scale, opacity, crop, effects, volume, audio fades, ...).
2. Edit. Prefer one `batch` for several steps: atomic (all or nothing) and a
   single undo step. Give new objects your own ids (`"id": "title"`); ids are
   permanent, so later commands, in the batch or after it, can use them.
3. `render_frame` {"time": t} - look at the result. Check one frame per change.
   For sound, `get_audio_levels` {"start", "end"} measures the mix (see "A level
   or a look that changes part-way through").
4. `export_video` - returns a `jobId`; poll `get_export_status` until `done`
   (or `failed`, with the error).

Working with the user: `get_ui_state` gives their playhead and selection
("this clip" usually means the selection). `set_playhead` and `select_clips`
show them what you changed. If you get something wrong, `undo`.

Results of `add_clip`, `add_text`, `add_shape`, `update_clip` and `get_clip`
carry `box` {left, top, width, height}: where a visual clip is drawn at its
first frame, in project px (crop applied; rotation and transitions not). Size
and place things from it. A result may also carry `warnings`: the edit was
made, but likely not as you meant (e.g. a keyframe past the clip's end).
Always read them. Batch results are snapshots taken as each command ran.

Errors name the problem, the valid range or the existing ids, and the command
that fixes it - read them and retry.

## Worked examples

A top-level tool call is written `{"name", "arguments"}`, where the arguments
are the tool's parameters; commands inside `batch` are `{"name", "params"}`.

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

### Logo in a corner at a set size

A 400x200 logo `asset_logo`, 200 px wide, 40 px from the top-right corner of a
1920x1080 frame. At scale 1 it is 1920 px wide, so scale = 200 / 1920 =
0.104167; it is then 200x100, so its centre goes to 1920 - 40 - 100, 40 + 50:

```json
{"name": "add_clip", "arguments": {"assetId": "asset_logo", "start": 0, "duration": 10,
                                   "props": {"scale": 0.104167, "x": 1780, "y": 90}}}
```

The result's `box` is {"left": 1680, "top": 40, "width": 200, "height": 100}.
If you do not know the width at scale 1, add the clip without `scale`, read
`box.width`, then `update_clip`.

### Vertical short from landscape footage

In an empty project (`new_project` if the open one holds the user's work), make
the frame 1080x1920 and add the 1920x1080 footage:

```json
{"name": "update_project", "arguments": {"width": 1080, "height": 1920}}
{"name": "add_clip", "arguments": {"id": "main", "assetId": "asset_interview", "start": 0, "duration": 20}}
```

At scale 1 it is fitted to the width: `box` {"left": 0, "top": 656.25,
"width": 1080, "height": 607.5}. To fill the frame, scale = max(frameWidth /
box.width, frameHeight / box.height) with that box: 1920 / 607.5 = 3.1605,
rounded up:

```json
{"name": "update_clip", "arguments": {"clipId": "main", "patch": {"scale": 3.161}}}
```

Now `box` is {"left": -1166.94, "top": -0.15, "width": 3413.88, "height":
1920.31}. A higher `x` shows more of the picture's left side; the frame stays
covered while box.left <= 0 and box.left + box.width >= 1080 (here x from -626
to 1706). Render across the clip: the subject may move.

### A level or a look that changes part-way through

Volume and effects cannot be keyframed. Use two clips of the same source
instead: for a hard step, back to back on one track, the second with
`trimStart` at the source time where the first ends (`split_clip` at the change
does this for a clip already placed), each with its own `volume` or `effects`.
For a gradual change, overlap them on two tracks by the ramp length and fade
across. Music at 60 % that drops to 15 % between 5 and 6 s:

```json
{"name": "batch", "arguments": {"commands": [
  {"name": "add_track", "params": {"id": "music"}},
  {"name": "add_clip", "params": {"id": "music-loud", "assetId": "asset_music", "trackId": "music", "start": 0,
                                  "duration": 6, "props": {"volume": 0.6, "audioFadeOut": 1}}},
  {"name": "add_track", "params": {"id": "music-2"}},
  {"name": "add_clip", "params": {"id": "music-low", "assetId": "asset_music", "trackId": "music-2", "start": 5,
                                  "duration": 15, "trimStart": 5, "props": {"volume": 0.15, "audioFadeIn": 1}}}
]}}
```

A look works the same way: to turn the picture black and white from 14 to 15 s,
lay a copy (`start` 14, `trimStart` 14) on the track above with `"effects":
{"saturation": 0}`, `"muted": true` (so the sound is not doubled) and a 1 s
fade `transitionIn`. Check it with `render_frame` {"time": 14.5}.

Check the sound with `get_audio_levels`. It measures the export's own mix and
returns one `[time, peak, rms]` row per window: time in timeline seconds,
levels in dBFS (0 = full scale, -100 = silence). Measure the music alone
around the change:

```json
{"name": "get_audio_levels", "arguments": {"start": 4, "end": 7, "trackIds": ["music", "music-2"]}}
```

```json
{"start": 4, "end": 7, "window": 0.5, "columns": ["time", "peak", "rms"],
 "levels": [[4.0, -13.5, -16.5], [4.5, -13.5, -16.5], [5.0, -13.5, -18.2],
            [5.5, -17.6, -23.4], [6.0, -25.5, -28.5], [6.5, -25.5, -28.5]]}
```

How to read the numbers:

- They are relative. A volume ratio r moves a level by 20*log10(r) dB: 0.5 is
  -6 dB, and 0.15 against 0.6 is -12 dB. Here the rms holds at -16.5, ramps
  over 5-6 s and settles at -28.5: 12 dB lower, as set. Do not chase an
  absolute value; the source decides where it starts.
- Compare. Before and after an edit, or music against speech: measure each with
  its own `trackIds` or `clipIds` and read the gap in the rms column. Music
  meant to sit under speech usually reads at least 10 dB below it.
- A fade reads as a steady ramp down to -100 (or up from it); a hard step is a
  jump between two rows.
- Small windows (0.02 to 0.05 s) around a cut show what happens there: a gap
  reads as a run of rows far below the speech, and a word cut off reads as speech
  level right up to the cut. In a real recording a pause is not -100 but the room
  noise, often -50 to -70 dB: look for a drop of 20 dB or more. At most 200 rows
  come back, so measure 4 s or less at 0.02 s.

The numbers are a measurement, not listening: tell the user the levels were
measured, not listened to.

### Captions / lower thirds

`add_text` with `"y"` near the bottom and a background box:

```json
{"name": "add_text", "arguments": {"content": "Jane Doe\nHead of Design", "start": 3, "duration": 4,
                                   "x": 400, "y": 930,
                                   "style": {"fontSize": 48, "align": "left", "background": {"color": "#000000b3"}}}}
```

### Graphics designed in HTML

When text and shape clips are not enough (brand cards, icons, gradients,
glows, charts), write the graphic as an HTML page the size of the project and
bring it in with `import_html`. Pick the result by what has to happen to it:

| it should... | ask for | then |
|---|---|---|
| just sit there | a still (the default) | `add_clip` |
| move, fade, scale or rotate, part by part | `layers` | one clip per layer, keyframes and transitions |
| change shape (lines drawing, counters, particles) | a video (`duration`) | `add_clip`; `transparent: true` to lay it over footage |

A lower third in three layers. Each element that should move on its own gets a
`data-layer` name; `pixelRatio` 2 keeps them sharp:

```json
{"name": "import_html", "arguments": {"name": "lower-third", "layers": "[data-layer]", "pixelRatio": 2,
  "html": "<style>div{position:absolute;font-family:Inter;color:#fff}.bar{left:80px;top:860px;width:640px;height:120px;border-radius:16px;background:linear-gradient(90deg,#0b1220,#1d4ed8);box-shadow:0 12px 40px #0008}.name{left:112px;top:876px;font-size:44px;font-weight:700}.role{left:112px;top:934px;font-size:26px;color:#bfdbfe}</style><div class=bar data-layer=bar></div><div class=name data-layer=name>Jane Doe</div><div class=role data-layer=role>Head of Design</div>"}}
```

The result has one asset per layer and, for each, the `props` that put it back
where it sat on the page (page px = project px):

```json
{"placements": [{"assetId": "asset_3f2a9c1d", "name": "bar", "props": {"x": 401.5, "y": 932.5, "scale": 0.39219}},
                {"assetId": "asset_77b0e2aa", "name": "name", "props": {"x": 212, "y": 903, "scale": 0.10312}},
                {"assetId": "asset_c41d5e09", "name": "role", "props": {"x": 207.25, "y": 951.75, "scale": 0.09714}}]}
```

One track per layer (later tracks are on top), then animate. The bar moves in
from the left edge, the name rises into place while it fades in, the role
fades in last. The bar's `box` is 753 px wide, so at x -380 it is just off the
left edge:

```json
{"name": "batch", "arguments": {"commands": [
  {"name": "add_track", "params": {"id": "lt-bar"}},
  {"name": "add_clip", "params": {"id": "bar", "assetId": "asset_3f2a9c1d", "trackId": "lt-bar", "start": 3,
                                  "duration": 5, "props": {"x": 401.5, "y": 932.5, "scale": 0.39219}}},
  {"name": "set_keyframe", "params": {"clipId": "bar", "property": "x", "time": 0, "value": -380, "easing": "easeOut"}},
  {"name": "set_keyframe", "params": {"clipId": "bar", "property": "x", "time": 0.5, "value": 401.5}},
  {"name": "add_track", "params": {"id": "lt-name"}},
  {"name": "add_clip", "params": {"id": "name", "assetId": "asset_77b0e2aa", "trackId": "lt-name", "start": 3.3,
                                  "duration": 4.7, "props": {"x": 212, "y": 903, "scale": 0.10312}}},
  {"name": "set_keyframe", "params": {"clipId": "name", "property": "y", "time": 0, "value": 933, "easing": "easeOut"}},
  {"name": "set_keyframe", "params": {"clipId": "name", "property": "y", "time": 0.4, "value": 903}},
  {"name": "set_transition", "params": {"clipId": "name", "which": "in", "type": "fade", "duration": 0.3}},
  {"name": "add_track", "params": {"id": "lt-role"}},
  {"name": "add_clip", "params": {"id": "role", "assetId": "asset_c41d5e09", "trackId": "lt-role", "start": 3.5,
                                  "duration": 4.5, "props": {"x": 207.25, "y": 951.75, "scale": 0.09714}}},
  {"name": "set_transition", "params": {"clipId": "role", "which": "in", "type": "fade", "duration": 0.4}}
]}}
```

A keyframed property ignores its base value, so build keyframes from the
returned numbers: to pop a layer to 110 %, key `scale` at 1.1 x its `props.scale`.
A slide transition moves a clip a full frame width or height (`slide-right`
enters from the left and leaves to the right), so it suits full-frame clips; a
small element like this bar would be off-screen for most of it.

A moving background or overlay is a video. CSS animations, transitions and SVG
animations are stepped to each frame's time automatically; anything driven by
script must be a function of time that the page exposes:

```html
<canvas id="c" width="1920" height="1080"></canvas>
<script>
  const ctx = document.getElementById('c').getContext('2d');
  window.renderAt = (seconds) => {           // called before every frame
    ctx.clearRect(0, 0, 1920, 1080);
    ctx.fillStyle = '#22d3ee';
    ctx.fillRect(200 + 300 * seconds, 500, 80, 80);
  };
</script>
```

`import_html {"source": "C:/work/bg.html", "duration": 6}` returns a 6 s video.
Timers and `requestAnimationFrame` loops are not stepped, so libraries that run
on them must be driven from `renderAt` (e.g. `timeline.seek(seconds)`). Drawing
takes about a second per 8 frames at 1080p and one call draws at most 900
frames: for more, call again with `start` 30, 60... and place the clips back
to back. Because every frame is a function of page time, the cuts do not show.

## Tips

- Import media with `import_media` (absolute paths or URLs), then `add_clip`
  {assetId}. Without `trackId`/`start`, clips are appended at the end of the
  timeline on a free track.
- Cut with `split_clip`, shorten with `trim_clip`, remove gaps with
  `remove_clips` {"ripple": true}.
- `get_clip` returns every field of one clip and its `box`; `get_project` the
  whole document.
- `get_audio_levels` checks the sound after any volume, fade, mute or cut: peak
  and rms per window in dBFS, -100 = silence. `trackIds` / `clipIds` measure
  one part of the mix; a smaller `window` (down to 0.01 s) shows more detail.
  Read levels against each other (20*log10 of a volume ratio), and tell the
  user they were measured, not listened to.
- `play` / `pause` drive the GUI preview; they do not affect the project.
- `list_fonts` lists the font families for `text.fontFamily` (unknown names
  fall back to Inter).
- Exports go to the workspace `exports` folder unless you give `outputPath`;
  leave it out unless the user named a place. `export_video` accepts
  `start`/`end` for a range (an `end` past the timeline is cut to its end) and
  `format` mp4, webm or gif. Exports run one at a time: start several and the
  later ones stay `queued` (their `message` says how many are ahead) and start
  by themselves; poll each `jobId`. `cancel_export` stops a queued or running
  export.
