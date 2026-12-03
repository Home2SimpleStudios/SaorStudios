# Vertical layouts with worked numbers

All numbers are for a 1080x1920 project and a 1920x1080 source, checked on a real
recording. Your footage will differ: use these as the starting point, then follow the
framing routine in SKILL.md section 4. Read `box`, move by the difference, then render.

Ids: tracks and clips share one set of ids, so a track and a clip cannot both be
called `caps`. Name tracks `t_<role>` (`t_top`, `t_bottom`, `t_caps`) and clips
after what they are (`guest`, `host`, `cap00`).

Track order, bottom to top: footage, seam, kicker, headline, name chips, captions.
Captions go on top so nothing ever hides them. Two chips that show at the same time
need a track each (`t_chip1`, `t_chip2`): clips on one track cannot overlap.

## How crop and scale combine

- `crop` cuts fractions off the source frame (left, top, right, bottom of the
  *whole* source frame). The clip does not move: what is left stays where it was, and
  `box` reports the visible part.
- `scale` multiplies the size of the whole frame about its centre `x, y`. At scale 1 a
  1920x1080 source is 1080x607.5 in a 1080x1920 project (0.5625 project px per source
  px), so scale 2 is 1.125 project px per source px.
- To fill a panel W x H from a source region of w x h source px, you need
  `scale = (W / w) / 0.5625` for a 1920-wide source, and the region's aspect must
  equal the panel's (w / h = W / H). Pick the region, set crop and scale, then move by
  the box difference.

## A. Two people stacked (side-by-side source, e.g. a Restream program feed)

The source shows person A on the right half and person B on the left half, each
960x1080, with name labels near the bottom of each half (y 960-1060 in source px).

| | top panel (A) | bottom panel (B) |
|---|---|---|
| panel | x 0-1080, y 440-1180 | x 0-1080, y 1180-1920 |
| source region | right half, rows 216-874 | left half, rows 216-874 |
| `scale` | 2 | 2 |
| `crop` | left 0.5, right 0, top 0.2, bottom 0.1907 | left 0, right 0.5, top 0.2, bottom 0.1907 |
| `x`, `y` | 0, 804.5 | 1080, 1544.5 |
| resulting `box` | left 0, top 440, 1080 x 740.3 | left 0, top 1180, 1080 x 740.3 |

The bottom crop (0.19) also removes the source's own name labels.

Above the panels: kicker at y 215 and headline at y 330 (its box is about y 236-424
for two lines). A 6 px `#0b0f17` rect at y 1180 makes a clean seam. Each name chip goes
50 px below the top of its own panel and clear of the captions: guest chip at y 490,
host chip at y 1290.

**The caption band.** Captions sit centred on the seam (y 1180). Their boxes cover
**y 1115-1245** for two lines, or y 1147-1213 for one. That band belongs to the
captions, so no face may enter it:

- the upper person's **chin ends above y 1110**;
- the lower person's **head starts below y 1250**.

Check it in the frames, not from the numbers: people lean forward. If someone crosses
the band, fix it in this order:

1. Reframe. Move the upper face up or the lower face down with the crop shift below.
2. Use one-line captions (`shorts.py captions --max-chars 20`), so the band shrinks to
   y 1147-1213.
3. Move the captions to a place the frames show is clear of every face, inside the safe
   area, and check again.

Never let a caption lie over a mouth or chin.

**Where faces land, and moving them.** Aim for eyes about 35-40 % down each panel: about
y 700-740 in the upper panel and y 1440-1480 in the lower one. The lower one must stay
above y 1500. With the numbers above, the upper face sits around y 600-900 and the lower
one around y 1300-1550, depending on how each person sits in their camera. To move a face
**up** in its panel:

- increase that clip's crop top and lower its crop bottom by the same amount, so the
  region keeps its height;
- then move `y` so `box.top` is the panel's top again;
- each 0.05 of crop moves the face 61 px.

To move it **down**, do the opposite. In the lower panel keep enough crop bottom to hide
the feed's name label. Watch that the top of the head stays in.

Sometimes this runs out: someone who sits low in their camera can't be raised without
bringing the feed's name label into the panel. In a test, a host's eyes were still at
y 1690 with crop top 0.27. Then either put that person in the **upper** panel, or use
their own camera track for that panel (`restream.md`: it has no burnt-in label), or zoom
in further (a higher `scale` with a narrower crop). Do not ship the face under the
platform buttons.

Use the same layout with two separate camera tracks: crop each to the panel aspect
(1.459:1) around the face instead of halving a side-by-side frame.

Footage is upscaled in most vertical layouts. Up to about 2x on a 1080p source is fine.
A 326x183 thumbnail blown up to panel size is not: use another source or another
moment.

## B. One person

Cover scale from the guide: for a 1920x1080 source, scale 3.161 fills 1080x1920
(box 3414 x 1920), which shows a 607 px wide strip of the source at 1.78x. That is
acceptable from 1080p and soft from 720p or smaller. With no headline band, the
headline then sits over the footage: give it a dark background. A layout that keeps
the headline band:

| | value |
|---|---|
| panel | x 0-1080, y 440-1920 (1080 x 1480) |
| source region | 790 x 1080 around the face |
| `scale` | 1480 / 1080 / 0.5625 = 2.436 |
| `x` | start at 540, then move so the face is centred: the face's source x f maps to project x `x + (f - 960) * 1.3704` |
| `y` | 1180 (box top 440, bottom 1920) |

Captions for one person: y 1250-1350, under the chin and above the bottom overlay
zone. Never put them on the face.

## C. Screen share with the speaker

| | value |
|---|---|
| screen | top panel y 440-1180: zoom so the part being discussed fills 1080 wide; crop away browser chrome and the share's own camera thumbnails |
| speaker | bottom panel y 1180-1920, from a **full-size** camera track |
| captions | on the seam, as in A |

Text in the screen must end up at least 28 px tall. A slide with 30 px body text in a
1920-wide share is about 17 px when the share is 1080 wide: zoom to the half that
matters (scale x2 → 34 px). If there is no full-size camera for that time (the
person's track is a thumbnail during the share), drop the speaker panel. Give the
screen the whole area below the headline instead.

## Checking a layout before copying it to the rest of the set

Render 0 s, the middle and the last frame at width 540. Check that both faces are
visible, that no labels from the source show, that captions clear the chips, and
that no background shows at any panel edge. Then copy the numbers, unchanged, to
every short that uses the same source and layout. Change only `trimStart` and the
text.
