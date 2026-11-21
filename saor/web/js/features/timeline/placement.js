// Where clips may go: collision-free moves, drop slots and trim limits. Pure (no DOM).
// Tracks never overlap (ARCHITECTURE 4.4): half-open intervals with a 1e-6 s tolerance.
import { EPS } from '../../core/timing.js';

export const MIN_DURATION = 0.01; // model.MIN_DURATION
const SOURCE_TYPES = new Set(['video', 'audio']);

const end = (c) => c.start + c.duration;
export const overlaps = (a0, a1, b0, b1) => a0 < b1 - EPS && b0 < a1 - EPS;

/**
 * The shift closest to `dt` that puts every item on free space at time >= 0.
 * items: [{start, end, others: [clip]}] — `others` are the static clips on the
 * item's target track. Candidates are "touch a neighbour" positions, so a
 * clip dragged into another one lands flush against it on the nearer side.
 * Shifts further than `maxShift` from dt are not considered.
 * Returns {dt, valid}.
 */
export function nearestValidShift(items, dt, maxShift = Infinity) {
  const minStart = Math.min(...items.map((i) => i.start));
  const want = Math.max(dt, -minStart);
  const fits = (d) => items.every((i) => i.start + d >= -EPS
    && i.others.every((o) => !overlaps(i.start + d, i.end + d, o.start, end(o))));
  if (fits(want)) return { dt: want, valid: true };
  const candidates = [];
  for (const i of items) {
    for (const o of i.others) candidates.push(o.start - i.end, end(o) - i.start);
  }
  candidates.sort((a, b) => Math.abs(a - want) - Math.abs(b - want));
  for (const c of candidates) {
    if (Math.abs(c - want) > maxShift) break;
    if (fits(c)) return { dt: c, valid: true };
  }
  return { dt: want, valid: false };
}

/**
 * Resolve a drag of `moving` clips ([{id, trackIndex, start, duration}]) by
 * `dt` seconds and `dIndex` tracks (model order: +1 = one layer up).
 * Returns {dt, valid}; invalid when a target track is missing or locked or no
 * free position is near enough.
 */
export function resolveMove(tracks, moving, dt, dIndex, maxShift = Infinity) {
  const ids = new Set(moving.map((m) => m.id));
  const items = [];
  for (const m of moving) {
    const track = tracks[m.trackIndex + dIndex];
    if (!track || track.locked) return { dt, valid: false };
    items.push({ start: m.start, end: m.start + m.duration, others: track.clips.filter((c) => !ids.has(c.id)) });
  }
  return nearestValidShift(items, dt, maxShift);
}

/** Free start for a new clip of `duration` dropped at `start` on `track` (null track = a new, empty one). */
export function placeNew(track, start, duration, maxShift = Infinity) {
  if (track?.locked) return { start, valid: false };
  const r = nearestValidShift([{ start, end: start + duration, others: track?.clips ?? [] }], 0, maxShift);
  return { start: start + r.dt, valid: r.valid };
}

/**
 * Trim limits for a clip on its track (`others` = the other clips there):
 * neighbours, time 0, the minimum duration and — for video/audio — the
 * source: trimStart >= 0 and trimStart + duration*speed <= asset.duration.
 */
export function trimBounds(clip, others, asset) {
  const s = clip.start, e = end(clip);
  let lo = 0, hi = Infinity;
  for (const o of others) {
    if (o.id === clip.id) continue;
    if (end(o) <= s + EPS) lo = Math.max(lo, end(o));
    if (o.start >= e - EPS) hi = Math.min(hi, o.start);
  }
  if (SOURCE_TYPES.has(clip.type)) {
    const speed = clip.speed ?? 1, trim = clip.trimStart ?? 0;
    lo = Math.max(lo, s - trim / speed);
    if (asset?.duration != null) hi = Math.min(hi, s + (asset.duration - trim) / speed);
  }
  return { minStart: lo, maxStart: e - MIN_DURATION, minEnd: s + MIN_DURATION, maxEnd: hi };
}

/** Clamp a dragged edge time into its bounds. */
export function clampTrim(bounds, edge, t) {
  return edge === 'start'
    ? Math.min(Math.max(t, bounds.minStart), bounds.maxStart)
    : Math.min(Math.max(t, bounds.minEnd), bounds.maxEnd);
}

/**
 * Draft patch for an edge at time t — mirrors trim_clip: a start trim moves
 * trimStart by Δ·speed and shifts keyframes by −Δ so the animation stays put.
 */
export function trimPatch(clip, edge, t) {
  if (edge === 'end') return { duration: t - clip.start };
  const d = t - clip.start;
  const patch = { start: t, duration: clip.duration - d };
  if (SOURCE_TYPES.has(clip.type)) patch.trimStart = Math.max(0, (clip.trimStart ?? 0) + d * (clip.speed ?? 1));
  const kf = clip.keyframes ?? {};
  if (d && Object.values(kf).some((f) => f.length)) {
    patch.keyframes = Object.fromEntries(Object.entries(kf).map(([p, f]) => [p, f.map((k) => ({ ...k, time: k.time - d }))]));
  }
  return patch;
}
