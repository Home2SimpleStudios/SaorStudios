// Keyframe logic for the inspector (pure): the toggle state of a property at
// the playhead, prev/next navigation and the command a toggle sends.
//
// "At the playhead" uses half a frame of tolerance: the playhead snaps to
// frame times, but agents may put keyframes between frames.

import { ANIMATABLE, keyframeValue } from '../../core/timing.js';

export const frameTolerance = (fps) => 0.5 / (fps || 30);

export const framesOf = (clip, prop) => clip.keyframes?.[prop] ?? [];

/** The keyframe of `frames` at clip-local time `local` (± tol), or null. */
export const keyframeAt = (frames, local, tol) => frames.find((k) => Math.abs(k.time - local) <= tol) ?? null;

/** 'none' (static) | 'animated' (keyframes, none here) | 'on' (keyframe at the playhead). */
export function keyframeState(frames, local, tol) {
  if (!frames.length) return 'none';
  return keyframeAt(frames, local, tol) ? 'on' : 'animated';
}

/** Value shown for a property at clip-local time: interpolated when animated, else the base value. */
export const displayValue = (clip, prop, local) => keyframeValue(framesOf(clip, prop), local, clip[prop]);

/** Sorted, de-duplicated keyframe times over the given properties (default: all animatable). */
export function keyframeTimes(clip, props = ANIMATABLE) {
  const times = props.flatMap((p) => framesOf(clip, p).map((k) => k.time)).sort((a, b) => a - b);
  return times.filter((t, i) => i === 0 || t - times[i - 1] > 1e-6);
}

/** Nearest keyframe time strictly before (dir -1) or after (dir 1) `local`, or null. */
export function adjacentKeyframe(times, local, dir, tol) {
  if (dir < 0) return [...times].reverse().find((t) => t < local - tol) ?? null;
  return times.find((t) => t > local + tol) ?? null;
}

/** "2 / 3" when the playhead sits on a keyframe, else "3 keyframes". */
export function keyframeNavLabel(times, local, tol) {
  const i = times.findIndex((t) => Math.abs(t - local) <= tol);
  if (i >= 0) return `Keyframe ${i + 1} of ${times.length}`;
  return `${times.length} keyframe${times.length === 1 ? '' : 's'}`;
}

/**
 * Command for the keyframe toggle: remove the keyframe at the playhead, or add
 * one there holding the value currently shown.
 */
export function toggleKeyframeCommand(clip, prop, local, tol) {
  const frames = framesOf(clip, prop);
  const existing = keyframeAt(frames, local, tol);
  if (existing) return { name: 'remove_keyframe', params: { clipId: clip.id, property: prop, time: existing.time } };
  const value = displayValue(clip, prop, local);
  return { name: 'set_keyframe', params: { clipId: clip.id, property: prop, time: local, value, easing: 'linear' } };
}
