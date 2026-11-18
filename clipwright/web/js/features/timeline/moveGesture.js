// Drag selected clips in time and across tracks (drafts while dragging, ONE command on release).
import { clock } from '../../core/clock.js';
import { clearDrafts, setDraft, setSelection, store } from '../../core/store.js';
import { runOnTrack } from './actions.js';
import { startGesture } from './gesture.js';
import { roundToFrame } from './geometry.js';
import { clickSelection, rowAt } from './layout.js';
import { resolveMove } from './placement.js';
import { SNAP_PX, snapDelta, snapPoints } from './snapping.js';

/**
 * Pointerdown on a clip with the select tool. Updates the selection (Ctrl/Cmd
 * toggles, Shift adds) and, once the pointer moves, drags every selected clip
 * on an unlocked track.
 */
export function beginMove(e, view, clipId) {
  const state = store.getState();
  const project = state.project;
  const toggle = e.ctrlKey || e.metaKey;
  const wasSelected = state.selection.includes(clipId);
  if (toggle || e.shiftKey || !wasSelected) setSelection(clickSelection(state.selection, clipId, { toggle, add: e.shiftKey }));
  const selection = store.getState().selection;
  if (!selection.includes(clipId)) return; // Ctrl-click deselected it: nothing to drag

  const moving = [];
  project.tracks.forEach((track, trackIndex) => {
    if (track.locked) return;
    for (const c of track.clips) {
      if (selection.includes(c.id)) moving.push({ id: c.id, type: c.type, trackIndex, trackId: track.id, start: c.start, duration: c.duration });
    }
  });
  const grabbed = moving.find((m) => m.id === clipId);
  if (!grabbed) return; // on a locked track: selection only

  const ids = moving.map((m) => m.id);
  const points = snapPoints(project, { exclude: new Set(ids), playhead: clock.time });
  const oneTrack = moving.every((m) => m.trackIndex === grabbed.trackIndex);
  const longest = Math.max(...moving.map((m) => m.duration));
  const p0 = view.point(e);
  let rows = null;
  let result = null; // {dt, dIndex, zone, valid}

  const onMove = (ev) => {
    rows ??= view.rows(); // rows do not change during the drag (kinds come from the committed project)
    const pps = view.pps;
    const p = view.point(ev);
    let dt = (p.x - p0.x) / pps;
    const row = rowAt(rows, p.y);
    // The new-track zones only take clips that come from one track; otherwise clamp to the edge track.
    const zone = row.zone && oneTrack ? row.zone : null;
    let dIndex = 0;
    if (row.index !== undefined) dIndex = row.index - grabbed.trackIndex;
    else if (!zone) dIndex = (row.zone === 'top' ? project.tracks.length - 1 : 0) - grabbed.trackIndex;

    let snapAt = null;
    if (store.getState().snapping && !ev.altKey) {
      const edges = moving.flatMap((m) => [m.start + dt, m.start + m.duration + dt]);
      const s = snapDelta(edges, points, SNAP_PX / pps);
      if (s) { dt += s.delta; snapAt = s.at; }
    }
    if (snapAt === null) dt = roundToFrame(grabbed.start + dt, project.fps) - grabbed.start; // land on frames
    const minStart = Math.min(...moving.map((m) => m.start));
    const r = zone
      ? { dt: Math.max(dt, -minStart), valid: true }
      : resolveMove(project.tracks, moving, dt, dIndex, longest + 100 / pps);
    if (snapAt !== null && Math.abs(r.dt - dt) > 1e-9) snapAt = null; // pushed off the snap by a collision
    result = { dt: r.dt, dIndex, zone, valid: r.valid };

    for (const m of moving) {
      if (zone) setDraft(m.id, { start: m.start, trackId: m.trackId }); // shown as a ghost in the zone instead
      else setDraft(m.id, { start: m.start + r.dt, trackId: project.tracks[m.trackIndex + dIndex]?.id ?? m.trackId });
    }
    view.setFx({
      moving: ids,
      invalid: !r.valid,
      snapAt,
      zone,
      zoneGhosts: zone ? moving.map((m) => ({ type: m.type, start: m.start + r.dt, duration: m.duration })) : null,
    });
  };

  const reset = () => { clearDrafts(ids); view.setFx(null); };

  const onEnd = async (_ev, moved) => {
    if (!moved) {
      // A plain click on a clip of a multi-selection selects just that clip.
      if (wasSelected && !toggle && !e.shiftKey) setSelection([clipId]);
      return;
    }
    const r = result;
    if (!r || !r.valid || (!r.zone && Math.abs(r.dt) < 1e-9 && r.dIndex === 0)) { reset(); return; }
    const moves = moving.map((m) => {
      const mv = { clipId: m.id, start: Math.max(0, m.start + r.dt) };
      if (r.dIndex) mv.trackId = project.tracks[m.trackIndex + r.dIndex].id;
      return mv;
    });
    const cmd = moves.length === 1
      ? { name: 'move_clip', params: moves[0] }
      : { name: 'move_clips', params: { moves } };
    view.setFx(null);
    try {
      await runOnTrack(r.zone, cmd);
    } finally {
      clearDrafts(ids);
    }
  };

  startGesture(e, view, { onMove, onEnd, onCancel: reset });
}
