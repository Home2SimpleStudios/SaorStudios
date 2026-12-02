# Restream recordings (program feed, split tracks, transcript)

Measured on a real Restream Studio download (72 min, two people, six screen shares).
Re-check the numbers on every new download: the method carries over, the values do not.

## What is in the download

| file | what it is |
|---|---|
| `<title>.mp4` | **Program feed**: what viewers saw, 1920x1080 H.264, 30 fps. Layout changes: two cameras side by side (each a 960x1080 half), one camera, or a screen share with the cameras as small thumbnails at the right. Restream draws name labels into it ("Name / Role" at the bottom-left of each camera). |
| `<title>.txt` | **Transcript on the program feed's timeline**: `HH:MM:SS [Speaker N]` then the text, blank lines between turns. Speakers are numbered, not named. Names and technical terms are often misheard: check every name against the on-screen labels. |
| `<title>.mkv`, `<title> (2).mkv`, ... | **Split tracks**, VP8 + AAC, variable frame rate. Each person's camera runs for the whole session, with that person's own sound. Each screen share is its own shorter file starting at its own t=0. Tell them apart by duration (cameras are as long as the program) and by rendering a frame. |
| `<Name> • Camera • Audio 1.m4a` | Each person's own sound. Its offset is not the camera track's (measured 4.45-4.52 s against the cameras' 4.58 s, and it moved during the session). The program feed's sound is the safe choice; if you need one of these, measure it at the passage you use. |

## Default: build from the program feed

The transcript was made from the program feed, so a short built from it needs no
offset, has one copy of each voice, and starts no preview job (it is an MP4). For a
conversation, the two-people layout A in `layouts.md` crops each 960x1080 half into
a 1080-wide panel at 1.125x, and the bottom crop removes Restream's name labels. For a
screen share, crop to the share (about 1300 px wide in the feed) and zoom into the
part being discussed.

Snap cut points with `shorts.py pauses <title>.mp4 ...` on the program feed.

## When a split track is worth it

Use a person's own camera track only when the feed cannot give the shot:

- **The feed shows them mirrored.** In the measured download, the feed showed one
  guest the way his own preview did: the text on his shirt read backwards. His camera
  track was the right way round. Saor cannot flip a clip, so look for text on clothes,
  signs or a whiteboard in the feed. If it reads backwards, use that person's track.
- A one-person layout where the feed's half would be upscaled too far.
- A passage where the feed shows that person smaller than a half.
- Someone who sits so low in their camera that the feed's name label gets in the way.

For a 1080p camera, the feed's half was a 1:1 crop of it. Side by side at 1080 wide,
the camera track was only slightly sharper. Before using a track, render one frame of
it next to the same moment in the feed. A track costs three things:

1. **An offset.** The camera tracks share one timeline, a constant few seconds off the
   program feed (`camera = program + 4.58 s` in the measured download, the same at
   minute 0.5 and minute 70). Measure it:

   ```
   python scripts/shorts.py offset "<title>.mp4" "<title> (2).mkv" --at T1 --at T2
   ```

   T1 and T2 must sit inside long turns by **that** track's person. Where they are
   silent there is nothing to match: the result is a wrong number, marked "not clear".
2. **Its sound must stay off.** Mute the camera clip (`"muted": true`) and keep the
   program feed's sound, or you hear every word twice.
3. **A preview job.** Each project that imports an `.mkv` starts a background copy of
   the **whole** file for the editor's preview. That takes about 20 minutes for a
   70-minute track, and it runs again in every project that imports the file. It does
   not hold you up, but it slows exports. You can avoid it by remuxing once to WebM:
   the video is copied, only the sound is re-encoded, it takes about a minute per
   track, and the result needs no preview job. The copy is as large as the original
   (often 0.5-1 GB per track), so **ask the user first, stating the size**, and write
   it only to a folder they name. Never write into the download folder or over the
   originals.

   ```
   ffmpeg -i "<title> (2).mkv" -map 0:v:0 -map 0:a:0 -c:v copy -c:a libopus -b:a 128k "<named folder>/camera-2.webm"
   ```

## Thumbnail-size cameras during screen shares

While a screen share is live, **every camera track drops to about 326x183**, and a
track may switch between 960x540 and 1920x1080 at other times. Saor scales whatever
it decodes to the clip's size, so a thumbnail section does not fail. It just looks
blurry. Map it once per camera track:

```
python scripts/shorts.py sizes "<title>.mkv" --step 10
```

Spans at full size (1920x1080 or 960x540) are usable camera shots. Subtract the
offset to get program/transcript times. Spans at 326x183 mean a screen share was live;
"no picture" means no frames were decoded there (camera off or frozen). In the measured
download only about 40 % of the 72 minutes had full-size cameras. The program feed
shows the same thing: render it at the candidate time and look.

## Names and labels

The program feed's name labels show how people spell their names; use that spelling
in chips and captions, and `--fix` the transcript's versions. Speaker 1 is usually the
host, who opens the show. Confirm by rendering a moment where only Speaker 2 talks and
seeing who is talking.
