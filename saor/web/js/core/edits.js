// Shared editing helpers for clip properties that may be keyframed.
//
// The inspector and the stage gizmo both change x / y / scale / rotation /
// opacity. If such a property has keyframes its base value is ignored by the
// renderer, so the edit must become a keyframe at the playhead instead. Both
// features go through these helpers so the rule lives in exactly one place:
//
//   while dragging:  draftClipProps(clip, { x, y })      // live in every view
//   on release:      await commitClipProps(clip, { x, y }); clearDrafts([clip.id]);
//
// Pass the clip as committed on the server (not the draft-merged one) to commit.

import { command } from './api.js';
import { clock } from './clock.js';
import { setDraft } from './store.js';
import { ANIMATABLE, EPS, clamp } from './timing.js';

/** Id for an object created inside a `batch`, so later commands in it can refer to it. */
export const newId = (prefix) => `${prefix}_${Math.random().toString(16).slice(2, 10).padEnd(8, '0')}`;

/** Clip-local time (seconds from the clip start) of a timeline time, clamped to the clip. */
export const localTime = (clip, time = clock.time) => clamp(time - clip.start, 0, clip.duration);

export const isKeyframed = (clip, prop) => ANIMATABLE.includes(prop) && (clip.keyframes?.[prop]?.length ?? 0) > 0;

/** Sorted copy of `frames` with the keyframe at `time` inserted or replaced (a replaced keyframe keeps its easing). */
export function upsertKeyframe(frames, time, value, easing) {
  const existing = frames.find((k) => Math.abs(k.time - time) <= EPS);
  const next = frames.filter((k) => k !== existing);
  next.push({ time, value, easing: easing ?? existing?.easing ?? 'linear' });
  return next.sort((a, b) => a.time - b.time);
}

/** Split props into a plain update_clip patch and keyframes to set at the playhead. */
function splitProps(clip, props) {
  const time = localTime(clip);
  const patch = {};
  const keyframes = [];
  for (const [prop, value] of Object.entries(props)) {
    if (isKeyframed(clip, prop)) keyframes.push({ prop, time, value });
    else patch[prop] = value;
  }
  return { patch, keyframes };
}

/** Show a property change live everywhere (store draft) without touching the server. */
export function draftClipProps(clip, props) {
  const { patch, keyframes } = splitProps(clip, props);
  for (const { prop, time, value } of keyframes) {
    patch.keyframes = { ...patch.keyframes, [prop]: upsertKeyframe(clip.keyframes[prop], time, value) };
  }
  setDraft(clip.id, patch);
}

/**
 * Clips to split at `time` (strictly inside them): the selected ones, or with no
 * selection every clip under the playhead on unlocked tracks.
 */
export function splitTargets(project, selection, time) {
  const ids = [];
  for (const track of project?.tracks ?? []) {
    for (const clip of track.clips) {
      const inside = clip.start + EPS < time && time < clip.start + clip.duration - EPS;
      if (inside && (selection.length ? selection.includes(clip.id) : !track.locked)) ids.push(clip.id);
    }
  }
  return ids;
}

export const PPS_MIN = 2;
export const PPS_MAX = 2000;

/** Timeline zoom by `factor` keeping `time` (the playhead) at the same screen x (ARCHITECTURE 10.6). */
export function zoomAround({ pxPerSecond, scrollX }, factor, time) {
  const pps = clamp(pxPerSecond * factor, PPS_MIN, PPS_MAX);
  return { pxPerSecond: pps, scrollX: Math.max(0, time * pps - (time * pxPerSecond - scrollX)) };
}

/** Zoom to fit: the whole project in the visible lane width. */
export const zoomToFit = (viewportWidth, duration) => ({
  pxPerSecond: clamp((viewportWidth - 48) / Math.max(duration, 1), PPS_MIN, PPS_MAX),
  scrollX: 0,
});

/**
 * The commands that apply a property change to one clip: update_clip for plain
 * props, set_keyframe (at the playhead) for keyframed ones. Use this to build a
 * single `batch` when several clips change together (multi-clip drags, bulk edits).
 */
export function clipPropCommands(clip, props) {
  const { patch, keyframes } = splitProps(clip, props);
  const commands = keyframes.map(({ prop, time, value }) => {
    const existing = clip.keyframes[prop].find((k) => Math.abs(k.time - time) <= EPS);
    const params = { clipId: clip.id, property: prop, time, value, easing: existing?.easing ?? 'linear' };
    return { name: 'set_keyframe', params };
  });
  if (Object.keys(patch).length) commands.unshift({ name: 'update_clip', params: { clipId: clip.id, patch } });
  return commands;
}

/** Send a command list as ONE undo step (a lone command goes as itself, several as a `batch`). */
export function sendCommands(commands, opts) {
  if (commands.length === 0) return Promise.resolve({});
  if (commands.length === 1) return command(commands[0].name, commands[0].params, opts);
  return command('batch', { commands }, opts);
}

/** Commit a property change to one clip as ONE undo step. */
export const commitClipProps = (clip, props, opts) => sendCommands(clipPropCommands(clip, props), opts);
