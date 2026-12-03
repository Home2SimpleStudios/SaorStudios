---
name: saor-shorts
description: Cut a set of vertical shorts (YouTube Shorts, Instagram Reels, TikTok, LinkedIn; 1080x1920) from a long landscape recording such as a podcast, livestream, webinar, interview or talk, using its timed transcript, by driving the Saor Studios video editor through its MCP tools. Covers choosing the moments, cut points, reframing landscape footage to vertical, titles and captions, sound, a frame-by-frame checking routine and producing a consistent set. Use it whenever the user asks for shorts, reels, clips, highlights or social cuts from a recording, an episode, a stream or a Restream download and the Saor tools (get_guide, add_clip, render_frame, export_video...) are connected, even if they never say "short".
---

# Shorts from a long recording

The Saor server teaches the mechanics: `get_guide` explains units, `box`, scale, the
cover-scale formula and the recipes. Read it once before the first edit. This skill
adds the editing judgement the server cannot supply: which moments to cut, where to
cut them, where people and text sit in a tall frame, and how to check the result.
In testing, agents that rendered many frames caught their own mistakes. Agents that
rendered two or three shipped them. Look often.

`scripts/shorts.py` in this skill's folder does the jobs that need the audio or
exact arithmetic. It needs Python 3.10+ and the ffmpeg that Saor already uses. If you
cannot run commands on the machine that holds the media, do without it:

| script command | what it gives | without a shell |
|---|---|---|
| `lines` | each transcript line with start, end and speaker | read the transcript file; a line ends where the next one starts |
| `pauses` | the real quiet gap at a cut point, in the source file | place the cut, then check it in the edit with `get_audio_levels` (section 3) |
| `captions` | caption chunks timed from the transcript, or a ready `batch` | build them by hand from the transcript lines, following section 5 |
| `offset` | how far another track's timeline is from the transcript's | not possible: use only the file the transcript was made from (the program mix) |
| `sizes` | where a track's picture drops to thumbnail size | render source frames at each candidate time and look |

The script reads the source file before anything is on the timeline; `get_audio_levels`
reads the edit's own mix after, to confirm cuts and sound (`references/sound.md`).

## 1. What to ask and what to decide

Ask in one message, and only for what you cannot find yourself:

- **The recording and its timed transcript.** Look next to the recording first. The
  transcript is the timing source. Never transcribe the audio or propose installing
  speech recognition: the user supplied the times, so use them.
- **Names and roles** of the people, if neither the transcript nor the on-screen labels
  give them. Transcripts often say "Speaker 1" and misspell names, so take spellings
  from the user or from name labels in the picture.
- **Show name and episode** for the small line above the title, if not obvious.

Use these defaults unless the user said otherwise, and list them in the report:

| setting | default |
|---|---|
| number of shorts | 5 |
| length | 20-90 s each; the passage decides, not a target |
| platforms | YouTube Shorts, Reels, TikTok and LinkedIn: one 1080x1920 file per short, laid out for the safe area all four share |
| look | the default style in section 5, unless the user gives one in words or as a style file; set its background with `update_project` `backgroundColor` |
| source | the program mix the transcript was made from (section 2) |
| music | none, unless the user gives a file |
| where files go | the workspace exports folder (leave `outputPath` out unless the user named a place) |

Decide yourself: which moments, cut points, framing, titles and caption wording.
Before building, show the shortlist (one line per short: source time range, length,
title, why it works). If the user is there, give them a moment to swap one. If they
said to go ahead, or nobody is there to answer, go ahead without waiting.

## 2. Read the source

1. `get_guide`, then `get_timeline`. If the open project is empty, use it for the
   first short; if it holds anything, leave it alone and use `new_project`. Leave no
   extra projects behind. If you make one to survey the source, name it in the report.
2. Find out what each file is. A session recorded in Restream, Riverside, Zoom or
   StreamYard often comes as a program mix (what viewers saw) plus one track per
   person plus screen shares. **Restream downloads: read `references/restream.md` now.**
3. **Build from the program mix by default.** The transcript was made from it, so its
   times are seconds in that file. It is already mixed, so there is one copy of each
   voice. In an MP4 it needs no preview copy. A 960-wide half of a side-by-side frame
   fills a 1080-wide panel at about 1.1x. Use a person's own track only when the mix
   cannot give the shot: the person is a thumbnail in the mix, the mix shows them
   mirrored (text on clothes reads backwards; Saor cannot flip), or the mix's crop
   would be far too soft. A separate track has its own zero, so measure it; never
   assume or guess it. Run `shorts.py offset PROGRAM.mp4 CAMERA.mkv --at T1 --at T2`
   with T1 and T2 inside long turns by that track's person, and use the result only if
   its verdict is `agreed`. A clip of that track at transcript time R then has
   `trimStart = R + delta`. Mute it: the sound stays the mix's.
4. **Read the whole transcript**, not a sample. `shorts.py lines TRANSCRIPT` prints
   every line with start, end and speaker turns. Where a file gives start times only,
   the script estimates ends: lines that share a stamp split the time between them.
5. **Learn what the picture does over time**: two people side by side, one person,
   a screen share with small cameras, slides. Render source frames at your candidate
   times (section 3). `shorts.py sizes TRACK.mkv` shows where a person's track drops
   to thumbnail size. That happens during screen shares: there is no usable full-size
   shot of anyone then.

## 3. Choose the moments

A short works when someone who never saw the recording gets it, and wants to keep
watching, within the first two seconds. For each candidate, ask:

- **Does it stand alone?** No "as I said", no "this one here" pointing at a screen
  the short doesn't show, no answer whose question is cut off. If the setup is 20 s
  earlier, either include it or skip the moment.
- **Is there a hook in the first sentence?** That means a claim, a number, a question,
  a surprise or a strong opinion. Warm-ups like "So, yeah, I think the thing is" go;
  start on the sentence that carries the idea.
- **Does it pay off and end?** It needs a conclusion, a punchline, a lesson or the end
  of a story. Do not end mid-argument or on "and".
- **One idea.** Two ideas make two shorts or one weak one.
- **Does the picture work?** The speaker is on camera at full size, or the screen
  share shows something legible that the words are about. Long screen-share stretches
  where the words are about the screen rarely make good shorts, because the screen is
  unreadable at phone size unless you zoom in.

Process: list about twice as many candidates as you need, with transcript times, and
drop the weakest. Spread the set across the recording, the topics and the speakers.
Avoid overlaps between shorts, and avoid two shorts making the same point.

### Cut points

- **Cut on sentence boundaries**: start on the first word of a sentence, end after the
  last word of one. Transcript stamps are only good to about a second, and in one
  Restream transcript they were up to 1.5 s off in places. Snap each cut to the real
  pause:

  ```
  python scripts/shorts.py pauses PROGRAM.mp4 T_start T_end
  ```

  It lists the quiet gaps nearest each time. Start the short at a gap's `in` (0.12 s
  before the first word) and end it at a gap's `out` (0.15 s after the last word).
  Sentence breaks are usually 0.2 s or longer; a 0.12 s gap may be a breath. No gap
  near the time means the speech runs on: choose another sentence end.
- **Confirm every cut in the edit** with `get_audio_levels` at `window` 0.02; the
  default 0.5 averages a pause away. At an internal cut, measure 0.5 s either side: the
  cut must sit in a quiet run of 0.2 s or more, every row 20 dB or more under the
  speech (shorter dips are gaps between words). At the first cut, the first 0.5 s
  shows about 0.1 s of quiet, then the first word. At the last cut, the last 0.5 s
  shows the last word, then about 0.15 s of quiet. Without the script, place the clip
  with a second to spare and find the pause this way (`references/sound.md`).
- **No dead air.** The first syllable should land within about 0.2 s of the first frame.
- **Internal cuts** (removing a tangent, a false start, a long "um") are fine, a few
  per short, each one snapped to pauses on both sides. Every cut is a jump in the
  picture. Hide it by changing the shot: switch to the other speaker, or scale the
  second part of a single shot 8-15 % larger (a punch-in). Never cut inside a word.

## 4. Reframe for 1080x1920

`references/layouts.md` has worked numbers for the three layouts below. The judgement:

- **One speaker:** the face fills the frame horizontally. Eyes sit about 35-40 % down
  the frame (around y 700), and there is headroom: the top of the head is not cut off.
- **Two speakers stacked** (conversation): one panel each, one above the other, both
  faces visible all the time. Put the person who speaks most in the upper panel, which
  is where people look first, unless the other one sits too low for the lower panel.
  In each panel the eyes sit about 35-40 % down it, and no face enters the caption band.
- **Screen share:** zoom into the part that matters (a slide title, a code line, a
  chart) so text is at least 28 px tall in the 1080-wide frame. Put the speaker below
  if a full-size camera exists for that time; otherwise go without the speaker rather
  than blow up a 326x183 thumbnail.

**The framing routine, every clip:**

1. Place it with `scale` (and `crop` for panels), then read `box`. To put the box's
   left edge at L, add `L - box.left` to `x`; the same goes for `y`. The box moves
   exactly with x and y.
2. Check the frame is covered: in a panel or a full-frame shot, no background may show
   at any edge (`box.left <= panel left`, `box.left + box.width >= panel right`, and the
   same for top and bottom).
3. Render frames across the clip: first, last and every 5-10 s between. People lean,
   stand up and gesture. If the face drifts out of the frame or under text, move `x` to
   a position that works for the whole clip. If no single position works, split the
   clip at a pause and frame each part.
4. **Look for the footage's own text.** Name labels, logos, lower thirds, "LIVE" badges
   and slide titles are part of the picture. Note where they sit in project px. Then
   either crop them out (crop, then re-check coverage) or keep your text clear of them.
   Never lay your text over theirs. If the footage already shows a name label, crop it
   off and use your own, so the set looks the same everywhere. Crop it out; never paint
   a box over it: a painted patch shows.

## 5. Layout, titles and captions

**Safe area.** Each platform draws its own buttons, captions and names over the video:
the right edge holds like and share icons, and the bottom holds the caption, account
name and audio line. Keep every face, title and caption inside **x 60-960, y 180-1500**
of the 1080x1920 frame. Footage can and should fill the whole frame; only what must be
seen has to stay inside.

**Default style.** A style the user gives, in words or as a style file, wins over this
one. Otherwise use these exact numbers, so the set looks like one series. The fonts
ship with Saor.

| element | where | style |
|---|---|---|
| background | whole frame | `#0b0f17` (project `backgroundColor`) |
| kicker (show and episode) | centre x 540, y 215 | Inter 600, 27 px, `#9fb3c8`, caps, e.g. `EP. 42  ·  THE BUILD SHOW` |
| headline | centre x 540, y 330 | Bebas Neue 400, 96 px, white, caps, `lineHeight` 0.98, at most 2 lines of about 20 characters |
| name chip | about 50 px below the top of each person's panel and clear of the captions, 0-6 s, `transitionOut` fade 0.4 s | Inter 600, 27 px, white, caps, background `#000000b8` padding 13 radius 10: `NAME  ·  ROLE` |
| captions | x 540, at one fixed height: the seam between two panels, or y 1150-1300 for one speaker | `assets/caption-style.json`: Inter 900, 58 px, white, caps, `align` center, `boxWidth` 840, `lineHeight` 1.12, stroke `#000000` width 9, shadow `#000000b0` offset 0,6 blur 14 |

- **The headline** is the short's promise in at most about 6 words: a claim or a
  question the clip answers. It is not clickbait the clip doesn't deliver. It shows
  from the first frame to the end, because the first frame is the thumbnail. Give the
  headline and kicker no `boxWidth`, so their box is the text itself. Break a long
  headline into two lines with `\n` until its box fits x 60-960.
- **Captions** follow the speech one phrase at a time: at most 32 characters (two lines
  in the default style), 0.7-3.5 s on screen, one speaker per caption, no gaps shorter
  than 0.4 s (they flicker). Write the words as spoken, with these fixes: correct
  misheard names and terms, drop stutters ("it's been it's been" → "it's been") and
  drop filler ("you know", "um") where it doesn't change the meaning.
  `shorts.py captions TRANSCRIPT --from A --to B --upper --fix Jaimie=Jamie`
  times the chunks from the transcript, with 0 at the short's first frame (pass the
  short's real in-point as A). It folds stutters. With
  `--style assets/caption-style.json --track t_caps` it prints a ready `batch` in the
  default style; set the file's `y` to your caption height first. Read the chunks before
  sending them: fix what the transcript misheard and drop filler. Keep each chunk's
  times when you edit its words: they already close small gaps and never overlap, so
  don't re-time them. If the short has internal cuts, run it once per piece and use
  `--shift` for the piece's start in the short.
- **Read the `box` of every text clip.** The batch result has one per caption. A
  caption more than two lines tall (about 130 px in the default style) is too long:
  split it. A box that crosses the safe area, a face or the footage's own text must
  move.

## 6. Sound

- **One copy of each voice.** If the program mix and a person's own track both play,
  you hear an echo. Use the mix's sound and mute the camera clips
  (`"muted": true`), or the reverse, but not both.
- **Short audio fades at every cut**: `audioFadeIn` and `audioFadeOut` of 0.03-0.05 s
  on each clip (0.1 s at the very start and end of the short). They stop clicks without
  eating words.
- **Music** only if the user supplied it: about 0.10-0.15 volume under speech, a 1 s
  fade in and out, and no lyrics under talking. The guide's "level that changes
  part-way" recipe covers a louder intro.
- **Measure the result with `get_audio_levels`**, because `render_frame` is picture
  only. It gives peak and rms per window in dBFS (-100 = silence) for the export's own
  mix. On every short there should be no clipping warning. Where the two sides of a cut
  differ in file or volume, their typical speech levels (median rms over about 3 s
  each side) should be within 12 dB. Single rows swing 6 dB or more in normal speech,
  so don't judge from one row. Music, measured alone with its `trackIds`, sits at
  least 10 dB under speech as a rule of thumb. It measures; it does not listen, so say
  so (`references/sound.md`).

## 7. The checking routine (every short, before export)

A test agent that checked three frames per short shipped mid-sentence starts, a filler
caption and a face under the platform buttons, all visible in frames it skipped. Do the
whole routine on every short, including the last.

**First, without rendering:**

- **Read the captions in order, as the viewer will.** The first one must be the start
  of a sentence that makes sense with no context: not "and...", "so...", "was a..."
  or "like, hey". There must be no filler-only captions and no trailing "..." false
  starts. Act on every `review:` line from `shorts.py captions`.
- **Read every text clip's `box`** (titles, chips, captions) and compare it with the
  safe area numbers. Don't trust that it looks centred.
- **Measure the sound** with `get_audio_levels`: each cut and the first and last 0.5 s
  at `window` 0.02 (section 3), then the whole short at the default window (section 6).

**Then write down the list of times to render**, and render every one. That is at
least 2 + (length ÷ 5) + 2 per cut frames, so about 12 for a 40 s short with one cut.
Render at width 540 for layout. Use 1080 to judge text sharpness and upscaled
footage. The list must cover:

- **0.0 s.** This is the thumbnail. Check that the headline is readable, that faces are
  there, and that no half-faded caption is showing.
- **Every 5 s** through the short. Check that framing still holds and that no screen
  share or thumbnail-size camera has appeared.
- **Each cut**: 0.05 s before and 0.05 s after. Check that the jump is acceptable and
  that no frame of an unwanted shot (a previous slide, a flash) shows.
- **The middle of every fade or transition.**
- **The longest captions**, at their midpoint. Check that they are fully on screen,
  within two lines, and clear of faces and labels.
- **The last frame** (duration - 0.05 s). Check that it ends on the speaker, not on a
  cut-away or black.

On each frame, check that:

- every face's eyes are inside the safe area (above y 1500 in the lower panel). Raise
  a low face as `layouts.md` describes. A face that leaves the frame or fills the panel
  when the person leans in gets fixed too: reframe, or split the clip at a pause and
  frame each part. Don't just report it;
- faces are whole and not under text. Captions on a seam fill a band (y 1115-1245 for
  two lines): the upper chin must end above it and the lower head start below it. If
  not, reframe or move the captions as `layouts.md` A says; never ship a caption over a
  mouth or chin;
- nothing covers the footage's own text, and nothing sits half-cropped at an edge;
- there are no black or background edges where footage should fill;
- titles and captions are inside the safe area, and nothing is blurry from upscaling;
- the name chips spell the names correctly.

Read every `warnings` entry in every result. A warning means the edit was made, but
probably not as you meant it.

Fix, then re-render the frames that changed. Any edit after the routine reopens it: redo
the text pass and re-render every frame the edit touches. No caption may be shorter
than 0.7 s. Export only when a full pass finds nothing.

## 8. Producing the set

- **One project per short**, named `<Show> Short <n> - <Title>` (e.g.
  `Ep42 Short 2 - Why the demo failed`). Each short can then be reopened
  and edited on its own, and its export is named after it, because without `outputPath`
  a file is named `<project name>-<date-time>.mp4`. If the user named a folder, pass
  `outputPath` `<folder>/<show>-short-<n>-<slug>.mp4`.
- **Make short 1 carefully, then copy its numbers.** Use the same track order, track
  ids, fonts, positions and caption style in every short. Do not re-derive the layout
  each time.
- **Export one short at a time** with `export_video` (mp4, quality high, project fps):
  in testing, parallel exports ran out of memory. Build the next short meanwhile, and
  poll `get_export_status` until `done` before starting the next export.
- **Report** when the set is done:
  - a table of the shorts: number, title, source range (transcript time), length,
    file;
  - the defaults and assumptions you used, such as names taken from labels, the
    offset, and moments the user didn't pick;
  - what you checked: per short, the frames on your list and how many you rendered;
  - **what you did not check**: always that nobody listened (the levels were measured,
    but crosstalk and how the cuts sound were not heard); any cut not confirmed with
    `get_audio_levels`; and how platform overlays really fall on each app.
