// Command and patch builders for the inspector (pure: they return
// {name, params} objects or patches; the components send them).

import { ANIMATABLE, clamp, clipEnd } from '../../core/timing.js';
import { NULL_BASES, applies, patchAt } from './fields.js';
import { framesOf } from './keyframes.js';

/** Enable a nullable group with its complete "first set" default, or clear it (4.8). */
export const nullableGroupPatch = (path, on) => patchAt(path, on ? { ...NULL_BASES[path] } : null);

/** set_transition for one edge; type 'none' removes it. Duration is kept inside (0, min(60, clip duration)]. */
export function transitionCommand(clip, which, type, duration = 0.5) {
  const d = clamp(duration, 0.01, Math.min(60, clip.duration));
  return { name: 'set_transition', params: { clipId: clip.id, which, type: type === 'none' ? null : type, duration: d } };
}

// -------------------------------------------------------------- transform

export const centreProps = (project) => ({ x: project.width / 2, y: project.height / 2 });

/** Scale that makes a natural-size box fit inside ('fit') or cover ('fill') the frame. */
export function frameScale(natural, project, mode) {
  const sx = project.width / natural.width, sy = project.height / natural.height;
  return mode === 'fill' ? Math.max(sx, sy) : Math.min(sx, sy);
}

/** Reset x/y/scale/rotation/opacity to the static defaults: drop transform keyframes, then set the base values. */
export function resetTransformCommands(clip, project) {
  const patch = { ...centreProps(project), scale: 1, rotation: 0, opacity: 1 };
  const commands = [];
  if (ANIMATABLE.some((p) => framesOf(clip, p).length)) commands.push({ name: 'clear_keyframes', params: { clipId: clip.id } });
  commands.push({ name: 'update_clip', params: { clipId: clip.id, patch } });
  return commands;
}

// ----------------------------------------------------------------- timing

/** Draft for a speed change: by default the source range is kept, so the duration scales by old/new. */
export function speedDraft(clip, speed, keepDuration) {
  return keepDuration ? { speed } : { speed, duration: (clip.duration * (clip.speed ?? 1)) / speed };
}

/** Source seconds used by a media clip: [trimStart, trimStart + duration × speed]. */
export const sourceRange = (clip) => [clip.trimStart ?? 0, (clip.trimStart ?? 0) + clip.duration * (clip.speed ?? 1)];

// ------------------------------------------------------------------- zoom

/**
 * add_zoom params for the Zoom & pan helper, starting at timeline time `time`
 * (clamped into the clip) and shortened to end with the clip. null when there
 * is no room left in the clip.
 */
export function zoomParams(clip, project, time, { scale, duration, ramp, focusX, focusY, zoomOut }) {
  const start = clamp(time, clip.start, clipEnd(clip));
  const d = Math.min(duration, clipEnd(clip) - start);
  if (d < 0.1) return null;
  return {
    clipId: clip.id, start, duration: d, scale,
    focusX: focusX ?? project.width / 2, focusY: focusY ?? project.height / 2,
    rampDuration: Math.min(ramp, zoomOut ? d / 2 : d), easing: 'easeInOut', zoomOut,
  };
}

// ------------------------------------------------------------------- bulk

/**
 * Clips a bulk edit of `path` touches: those it applies to, minus clips on
 * locked tracks (counted in `skipped`). The commands themselves come from
 * core/edits.js clipPropCommands, sent together with sendCommands.
 */
export function bulkTargets(clips, path, lockedIds = new Set()) {
  const applicable = clips.filter((c) => applies(c.type, path));
  const targets = applicable.filter((c) => !lockedIds.has(c.id));
  return { targets, skipped: applicable.length - targets.length };
}

/** One `batch` setting a transition edge on every selected visual clip (locked ones skipped). */
export function bulkTransitionBatch(clips, which, type, duration, lockedIds = new Set()) {
  const targets = clips.filter((c) => applies(c.type, 'transitionIn') && !lockedIds.has(c.id));
  const commands = targets.map((c) => transitionCommand(c, which, type, duration));
  return commands.length ? { name: 'batch', params: { commands } } : null;
}

/** Common value of a field over clips, or undefined when they differ / none has it. */
export function commonValue(clips, read) {
  const values = clips.map(read).filter((v) => v !== undefined);
  if (!values.length) return undefined;
  return values.every((v) => v === values[0]) ? values[0] : undefined;
}
