// Drops from the library (ARCHITECTURE 10.7). The payload is read from
// state.drag because browsers hide dataTransfer contents during dragover.
// OS file drags (state.drag null) are left alone: the app shell handles those.
import { clock } from '../../core/clock.js';
import { findClip, setSelection, store } from '../../core/store.js';
import { run, runOnTrack } from './actions.js';
import { rowAt } from './layout.js';
import { placeNew } from './placement.js';
import { SNAP_PX, snapPoints, snapTime } from './snapping.js';

const DEFAULT_DURATION = 5;
const VISUAL = new Set(['video', 'image', 'text', 'shape']);

/** Clip type and timeline length a payload would create. */
function ghostOf(payload, project) {
  if (payload.kind === 'text') return { type: 'text', duration: DEFAULT_DURATION };
  if (payload.kind === 'shape') return { type: 'shape', duration: DEFAULT_DURATION };
  const asset = project.assets.find((a) => a.id === payload.assetId);
  if (!asset) return null;
  return { type: asset.kind, duration: asset.duration ?? DEFAULT_DURATION };
}

/**
 * Where a drag at `ev` would land:
 *   {kind: 'clip', type, start, duration, index | zone, valid}  (asset/text/shape)
 *   {kind: 'transition', clipId, which, valid}                  (transition onto a clip half)
 * or null when the payload is not ours.
 */
export function dropTarget(ev, view) {
  const { drag, project, snapping } = store.getState();
  if (!drag || !project) return null;
  if (drag.kind === 'transition') {
    const el = ev.target.closest?.('.clip[data-clip-id]');
    const hit = el && findClip(project, el.dataset.clipId);
    if (!hit) return { kind: 'transition', valid: false };
    const r = el.getBoundingClientRect();
    const which = ev.clientX < r.left + r.width / 2 ? 'in' : 'out';
    return { kind: 'transition', clipId: hit.clip.id, which, valid: !hit.track.locked && VISUAL.has(hit.clip.type) };
  }
  const ghost = ghostOf(drag, project);
  if (!ghost) return null;
  const pps = view.pps;
  const p = view.point(ev);
  let start = Math.max(0, p.x / pps);
  if (snapping && !ev.altKey) start = snapTime(start, snapPoints(project, { playhead: clock.time }), SNAP_PX / pps).time;
  const row = rowAt(view.rows(), p.y);
  const track = row.zone ? null : project.tracks[row.index];
  const placed = placeNew(track, start, ghost.duration, ghost.duration + 100 / pps);
  return { kind: 'clip', ...ghost, ...row, start: placed.start, valid: placed.valid };
}

/** Run the command for a drop at `target` (from dropTarget). */
export async function performDrop(target) {
  const { drag, project } = store.getState();
  if (!target?.valid || !drag) return;
  if (target.kind === 'transition') {
    const { clip } = findClip(project, target.clipId);
    const duration = Math.min(drag.duration ?? 0.5, clip.duration);
    run('set_transition', { clipId: clip.id, which: target.which, type: drag.type, duration });
    return;
  }
  const at = { start: target.start };
  if (!target.zone) at.trackId = project.tracks[target.index].id;
  const cmd = drag.kind === 'asset' ? { name: 'add_clip', params: { assetId: drag.assetId, ...at } }
    : drag.kind === 'text' ? { name: 'add_text', params: { ...drag.params, ...at } }
      : { name: 'add_shape', params: { ...drag.params, ...at } };
  const res = await runOnTrack(target.zone ?? null, cmd);
  if (res?.clipId) setSelection([res.clipId]);
}

const clearDropFx = (prev) => (prev?.drop || prev?.transition ? null : prev);

/**
 * dragover / dragleave / drop handlers for the timeline body. Feedback goes to
 * the view's fx state; dragover repeats while the pointer rests, so it only
 * re-renders when the landing spot changes.
 */
export function dropHandlers(view) {
  const transitionFx = (e, target) => {
    const el = target.clipId && e.target.closest('.clip');
    if (!el) { view.setFx(null); return; }
    const r = el.getBoundingClientRect();
    const p = view.point({ clientX: r.left, clientY: r.top });
    const half = r.width / 2;
    const key = `${target.clipId}:${target.which}:${target.valid}`;
    view.updateFx((prev) => (prev?.transition === key ? prev : {
      transition: key,
      invalid: !target.valid,
      box: { left: p.x + (target.which === 'out' ? half : 0), top: p.y, width: half, height: r.height },
    }));
  };
  const clipFx = (target) => {
    const key = `${target.index ?? target.zone}:${target.start}:${target.valid}`;
    view.updateFx((prev) => (prev?.drop === key ? prev : {
      drop: key,
      dropIndex: target.index,
      zone: target.zone ?? null,
      invalid: !target.valid,
      zoneGhosts: [{ type: target.type, start: target.start, duration: target.duration, ...view.ghostBox(target) }],
    }));
  };
  return {
    onDragOver(e) {
      const target = dropTarget(e, view);
      if (!target) return;
      if (target.valid) {
        e.preventDefault();
        e.dataTransfer.dropEffect = 'copy';
      }
      if (target.kind === 'transition') transitionFx(e, target);
      else clipFx(target);
    },
    onDragLeave(e) {
      if (!e.currentTarget.contains(e.relatedTarget)) view.updateFx(clearDropFx);
    },
    onDrop(e) {
      const target = dropTarget(e, view);
      if (!target) return;
      e.preventDefault();
      view.setFx(null);
      performDrop(target);
    },
    /** Call when state.drag becomes null: a drag that ended elsewhere leaves no feedback behind. */
    clear() { view.updateFx(clearDropFx); },
  };
}
