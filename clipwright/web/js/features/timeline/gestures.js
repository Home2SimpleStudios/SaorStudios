// The smaller timeline gestures: marquee selection, hand-tool pan, ruler scrub, marker drag.
import { clock } from '../../core/clock.js';
import { setSelection, store } from '../../core/store.js';
import { run } from './actions.js';
import { roundToFrame, snapToFrame } from './geometry.js';
import { isDoubleClick, startGesture } from './gesture.js';
import { clipsInRect } from './layout.js';
import { SNAP_PX, snapPoints, snapTime } from './snapping.js';

/** Rubber-band selection from empty lane space; a plain click clears the selection. */
export function beginMarquee(e, view) {
  const additive = e.ctrlKey || e.metaKey || e.shiftKey;
  const base = additive ? store.getState().selection : [];
  const p0 = view.point(e);
  let rows = null;
  const onMove = (ev) => {
    rows ??= view.rows();
    const p = view.point(ev);
    const rect = { x0: Math.min(p0.x, p.x), x1: Math.max(p0.x, p.x), y0: Math.min(p0.y, p.y), y1: Math.max(p0.y, p.y) };
    const hits = clipsInRect(store.getState().project.tracks, rows, view.pps, rect);
    const next = [...new Set([...base, ...hits])];
    const cur = store.getState().selection;
    if (next.length !== cur.length || next.some((id, i) => id !== cur[i])) setSelection(next);
    view.setFx({ marquee: rect });
  };
  const onEnd = (_ev, moved) => {
    view.setFx(null);
    if (!moved && !additive) setSelection([]);
  };
  startGesture(e, view, { onMove, onEnd, onCancel: () => { setSelection(base); view.setFx(null); } });
}

/** Hand tool: drag to pan. */
export function beginPan(e, view) {
  const { scroller } = view;
  const s0 = [scroller.scrollLeft, scroller.scrollTop];
  const onMove = (ev) => {
    scroller.scrollLeft = s0[0] - (ev.clientX - e.clientX);
    scroller.scrollTop = s0[1] - (ev.clientY - e.clientY);
  };
  startGesture(e, view, { onMove, autoScroll: false, threshold: 0 });
}

/** Seek to the pointer and follow it (ruler, playhead head). Snaps to frames when paused. */
export function beginScrub(e, view) {
  const fps = store.getState().project?.fps ?? 30;
  const seek = (ev) => {
    const t = Math.max(0, view.point(ev).x / view.pps);
    clock.seek(clock.playing ? t : snapToFrame(t, fps));
  };
  seek(e);
  startGesture(e, view, { onMove: seek, autoScroll: 'x', threshold: 0 });
}

/**
 * Marker flag: drag to move (update_marker on release), click to seek,
 * double-click to rename (calls onRename).
 */
export function beginMarkerDrag(e, view, marker, onRename) {
  const { project } = store.getState();
  const fps = project.fps;
  const points = snapPoints({ ...project, markers: project.markers.filter((m) => m.id !== marker.id) }, { playhead: clock.time });
  const x0 = view.point(e).x;
  let time = marker.time;
  const onMove = (ev) => {
    const pps = view.pps;
    let t = Math.max(0, marker.time + (view.point(ev).x - x0) / pps);
    let snapAt = null;
    if (store.getState().snapping && !ev.altKey) ({ time: t, at: snapAt } = snapTime(t, points, SNAP_PX / pps));
    time = snapAt ?? roundToFrame(t, fps);
    view.setFx({ markerDraft: { id: marker.id, time }, snapAt });
  };
  const onEnd = async (_ev, moved) => {
    if (!moved) {
      if (isDoubleClick(marker.id)) onRename(marker.id);
      else clock.seek(marker.time);
    } else if (Math.abs(time - marker.time) > 1e-9) {
      await run('update_marker', { markerId: marker.id, patch: { time } }); // keep the draft until the project lands
    }
    view.setFx(null);
  };
  startGesture(e, view, { onMove, onEnd, onCancel: () => view.setFx(null), autoScroll: 'x' });
}
