// Pure decisions for slaving media elements to the clock: which clips need an
// element, where each element should be and whether it must seek or play.
// The DOM side lives in mediaPool.js. Tested in tests/js/preview.test.js.

import { audibleClips, audioGain, clipEnd, isActive, sourceTime } from '../../core/timing.js';

export const DRIFT = 0.15; // s: re-seek a playing element when it is further off than this
export const PREROLL = 2; // s: create and cue elements this far ahead of the playhead
export const KEEP_BEHIND = 1; // s: keep elements this long after their clip ended (scrubbing back)
// Chromium shows the frame whose interval contains currentTime; a seek to exactly
// n/fps can land a hair before frame n after float/µs rounding, so aim slightly in.
export const SEEK_EPS = 1e-4;
const PAUSED_TOLERANCE = 5e-4;

const MEDIA_TYPES = ['video', 'audio', 'image'];

/** Media clips near t that should own an element: [{clip, track}]. */
export function nearbyMediaClips(project, t) {
  const out = [];
  for (const track of project.tracks) {
    for (const clip of track.clips) {
      if (!MEDIA_TYPES.includes(clip.type)) continue;
      if (clip.start < t + PREROLL && clipEnd(clip) > t - KEEP_BEHIND) out.push({ clip, track });
    }
  }
  return out;
}

/**
 * What a video/audio element for `clip` should do at clock time t.
 * el: {paused, ended, currentTime, duration}. Returns {seekTo: number|null, play: bool}.
 * - active + playing: play at speed, re-seek only when drift > DRIFT;
 * - active + paused: paused exactly at the source time;
 * - before the clip (pre-roll): paused on its first frame;
 * - after the clip: paused where it is.
 */
export function syncAction(clip, t, playing, el) {
  const active = isActive(clip, t);
  let target = null;
  if (active) target = sourceTime(clip, t);
  else if (t < clip.start) target = clip.trimStart ?? 0;
  if (target === null) return { seekTo: null, play: false };

  const limit = Number.isFinite(el.duration) && el.duration > 0 ? el.duration - 1e-3 : Infinity;
  if (active && playing) {
    const to = Math.min(target, limit);
    return { seekTo: Math.abs(el.currentTime - to) > DRIFT ? to : null, play: !el.ended };
  }
  const to = Math.max(0, Math.min(target + SEEK_EPS, limit));
  return { seekTo: Math.abs(el.currentTime - to) > PAUSED_TOLERANCE ? to : null, play: false };
}

/** Gain per audible clip id at t (clips missing from the map are silent). */
export function clipGains(project, t) {
  const gains = new Map();
  const assets = new Map(project.assets.map((a) => [a.id, a]));
  for (const clip of audibleClips(project, t)) {
    if (assets.get(clip.assetId)?.hasAudio === false) continue;
    gains.set(clip.id, audioGain(clip, t));
  }
  return gains;
}
