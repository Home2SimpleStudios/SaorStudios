# Checking the sound with get_audio_levels

`get_audio_levels` measures the edit's own mix: the same mix `export_video` writes, with
volumes, fades, speed and muted clips and tracks applied.

- **The result.** One `[time, peak, rms]` row per window: time is in timeline seconds,
  and levels are in dBFS (0 = full scale, -100 = silence).
- **Parameters.** `start` and `end` are in timeline seconds. `window` is seconds per row:
  default 0.5, smallest 0.01. `trackIds` or `clipIds` measure only those parts of the
  mix.
- **At most 200 rows.** A longer range widens the window, and the result gives the one
  used. At 0.02 s that means 4 s or less.
- **Warnings.** It warns about peaks above 0 dBFS (clipping), an `end` past the
  timeline, a window that had to grow, and a selected track or clip that is silent in
  the range.

It cannot read a source file that is not on the timeline. For that, use
`scripts/shorts.py pauses` (SKILL.md, section 3).

It is fast. In testing, a whole 60-80 s short at the default window took 0.3-0.6 s,
and 4 s at 0.02 took about 0.2 s, so check freely.

The numbers below were measured on five test shorts cut from a two-person livestream:
speech at about -18 to -23 dBFS rms, room noise at about -55 to -90. Read levels
against each other, not as absolutes. A volume ratio r moves a level by 20*log10(r) dB
(0.5 = -6 dB).

## A cut: a real pause, not a word cut off

Look for pauses at `window` 0.02, never at the default 0.5. A 0.3-0.4 s pause averaged
into a 0.5 s row disappears. At two of three real cuts, the row holding the cut read at
speech level.

Measure an **internal cut** at 0.5 s either side:

```json
{"name": "get_audio_levels", "arguments": {"start": 23.5, "end": 24.5, "window": 0.02}}
```

- **A good cut sits inside a quiet run of 0.2 s or more, every row 20 dB or more below
  the speech around it.** At the three real cuts measured, the run lasted 0.26-0.42 s
  and sat 35-70 dB below the speech. The cut's own 0.04 s fades add only about 0.08 s
  to that run.
- **Shorter dips are not pauses.** Inside continuous speech, runs 20 dB down shorter
  than 0.15 s came up dozens of times in 40 s. They are gaps between words.
- **Speech within a row or two of the cut means a word is cut off.** A test cut moved
  0.25 s into a word read -32, then -24 dBFS from the first rows after it; the good
  cut read -79 to -66 for 0.1 s. Move the cut into the pause.

The **first and last cut** of a short have nothing outside them, so read one side.

- **First 0.5 s** (`start` 0, `end` 0.5). About the first 0.1 s should stay at
  room-noise level, -50 to -87 dBFS in the measured shorts, with the 0.1 s fade-in
  inside it. The first word then rises, at 0.12-0.26 s in. A test start moved 0.3 s
  into speech read -30, -21, -18 in its first three rows: the fade-in did not hide it.
  Rows within about 15 dB of the speech in the first 0.06 s mean the in-point is
  inside a word.
- **Last 0.5 s** (`start` = length - 0.5). The last word ends, then the final 0.1 s
  drops to room noise, -53 to -80 dBFS in the measured shorts. A test end placed
  inside speech kept the final 0.1 s at -28 to -37 against speech at -17: the 0.1 s
  fade-out softened the cut word but did not reach room noise. Final rows within about
  20 dB of the speech mean the last word is cut off.

The fades barely show as a ramp, because room noise is already far down.

**Without a shell**, find a cut this way:
1. Place the clip with about a second to spare at the end you are cutting.
2. Measure 2 s around the transcript stamp at 0.02.
3. Trim the clip to the middle of a quiet run of 0.2 s or more.
4. Measure again.

## The whole short: clipping and level jumps

Measure the whole short at the default window:

```json
{"name": "get_audio_levels", "arguments": {"start": 0}}
```

- **Clipping.** There must be no warning about peaks above 0 dBFS. If there is one,
  lower the volume of the clip that is too loud there.
- **Level jumps, only where the two sides of a cut differ in file or volume.** Within
  one recording at one volume there is no jump to find. Natural speech moved 3.3 dB
  from row to row at 0.5 s (median), and 6 dB or more in a quarter of rows, with no cut
  anywhere near. So never judge a jump from single rows.
- **How to compare instead.** Take the typical speech level: the median rms of the
  speech rows (ignore pauses), over about 3 s each side of the cut. With no cut, that
  difference stayed within 8 dB in 98 % of places, and 11 dB at most. **Treat more than
  12 dB as a jump**, and even it out with the second clip's `volume`.

## Music under speech (rule of thumb: not measured)

No music was tested. Measure the music alone and the speech alone over the same range,
each with its own `trackIds`:

```json
{"name": "get_audio_levels", "arguments": {"start": 0, "end": 20, "trackIds": ["t_music"]}}
```

Music that sits under speech usually reads **at least 10 dB below it** in the median
rms. A music fade reads as a steady ramp down to -100 (or up from it); a hard step is a
jump between two rows.

## What it does not tell you

- **Overall loudness.** The rows are peak and rms per window, not the LUFS figure
  platforms normalise to.
- **How the words sound.** It does not show crosstalk, a cough under a sentence, or
  whether a cut reads naturally.

Report the sound as measured, not listened to.
