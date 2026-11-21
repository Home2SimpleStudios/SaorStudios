// Delegated pointer, wheel, key and context-menu handlers for the timeline body.
// They work out what was hit (ruler, marker, clip, handle, empty lane) and hand
// off to the gesture modules, menus and commands.
import { clock } from '../../core/clock.js';
import { findClip, setSelection, setTimeline, store } from '../../core/store.js';
import { openContextMenu } from '../../ui/index.js';
import { run } from './actions.js';
import { clampPps, snapToFrame, zoomScroll } from './geometry.js';
import { beginMarkerDrag, beginMarquee, beginPan, beginScrub } from './gestures.js';
import { clipMenu, markerMenu } from './menus.js';
import { beginMove } from './moveGesture.js';
import { SNAP_PX, snapPoints, snapTime } from './snapping.js';
import { beginTrim } from './trimGesture.js';
import { headerWidth } from './viewport.js';

/** Razor time under the pointer: snapped to edges/playhead/markers, else to a frame. */
function razorTime(ev, view) {
  const { project, snapping } = store.getState();
  const t = Math.max(0, view.point(ev).x / view.pps);
  if (!snapping || ev.altKey) return snapToFrame(t, project.fps);
  return snapTime(t, snapPoints(project, { playhead: clock.time }), SNAP_PX / view.pps).at ?? snapToFrame(t, project.fps);
}

function split(clipId, time) {
  const hit = findClip(store.getState().project, clipId);
  if (!hit || hit.track.locked) return;
  const { start, duration } = hit.clip;
  if (time > start + 0.01 && time < start + duration - 0.01) run('split_clip', { clipId, time });
}

const markerOf = (el) => {
  const flag = el.closest('[data-marker-id]');
  return flag && store.getState().project?.markers.find((m) => m.id === flag.dataset.markerId);
};

/**
 * view: from useTimelineView; tool: active tool; razorLine: the overlay's razor
 * element (read at call time); onRenameMarker(id): start renaming a marker.
 */
export function bodyHandlers({ view, tool, razorLine, onRenameMarker }) {
  const onPointerDown = (e) => {
    if (e.button !== 0 || !store.getState().project) return;
    const t = e.target;
    if (t.closest('input, button, .track-header, .timeline-corner, .timeline-empty-action')) return;
    if (t.closest('.timeline-ruler')) {
      const marker = markerOf(t);
      if (marker) beginMarkerDrag(e, view, marker, onRenameMarker);
      else beginScrub(e, view);
      return;
    }
    e.preventDefault(); // no text selection / native drag while dragging on lanes
    if (tool === 'hand') { beginPan(e, view); return; }
    const clipEl = t.closest('[data-clip-id]');
    if (tool === 'razor') {
      if (clipEl) split(clipEl.dataset.clipId, razorTime(e, view));
      return;
    }
    if (!clipEl) { beginMarquee(e, view); return; }
    const handle = t.closest('[data-edge]');
    if (handle) beginTrim(e, view, clipEl.dataset.clipId, handle.dataset.edge);
    else beginMove(e, view, clipEl.dataset.clipId);
  };

  // Razor hover line, positioned directly (no re-render).
  const onPointerMove = (e) => {
    const line = razorLine();
    if (!line) return;
    const over = tool === 'razor' && e.buttons === 0 && e.target.closest('.track-lane');
    line.hidden = !over;
    if (over) line.style.left = `${razorTime(e, view) * view.pps}px`;
  };
  const onPointerLeave = () => {
    const line = razorLine();
    if (line) line.hidden = true;
  };

  const onContextMenu = (e) => {
    const project = store.getState().project;
    if (!project) return;
    const marker = markerOf(e.target);
    if (marker) {
      openContextMenu(e, markerMenu({ marker, onRename: () => onRenameMarker(marker.id) }));
      return;
    }
    const clipEl = e.target.closest('[data-clip-id]');
    const hit = clipEl && findClip(project, clipEl.dataset.clipId);
    if (!hit) return;
    if (!store.getState().selection.includes(hit.clip.id)) setSelection([hit.clip.id]);
    const asset = hit.clip.assetId ? project.assets.find((a) => a.id === hit.clip.assetId) : null;
    openContextMenu(e, clipMenu({ ...hit, asset, ids: store.getState().selection }));
  };

  const onKeyDown = (e) => {
    const clipId = e.target.dataset?.clipId;
    if (clipId && e.key === 'Enter') { e.preventDefault(); setSelection([clipId]); }
  };

  // Ctrl/Cmd+wheel zooms around the cursor; Shift+wheel scrolls sideways.
  const onWheel = (e) => {
    const el = e.currentTarget;
    if (e.ctrlKey || e.metaKey) {
      e.preventDefault();
      const pps = view.pps;
      const anchor = Math.max(0, e.clientX - el.getBoundingClientRect().left - headerWidth());
      const next = clampPps(pps * Math.exp(-e.deltaY * 0.0015));
      setTimeline({ pxPerSecond: next, scrollX: zoomScroll(el.scrollLeft, pps, next, anchor) });
    } else if (e.shiftKey && !e.deltaX) {
      e.preventDefault();
      el.scrollLeft += e.deltaY;
    }
  };

  return { onPointerDown, onPointerMove, onPointerLeave, onContextMenu, onKeyDown, onWheel };
}
