// Pointer gestures on the stage: click-select, move / scale / rotate drags
// (drafts while dragging, ONE command on release) and panning a zoomed stage.
// The maths lives in geometry.js; this module wires it to pointer events.

import { clock } from '../../core/clock.js';
import { clipPropCommands, draftClipProps, sendCommands } from '../../core/edits.js';
import { clearDrafts, findClip, selectProject, setSelection, store } from '../../core/store.js';
import { toast } from '../../ui/index.js';
import { unlockAudio } from './audio.js';
import { editableProps, rotateBy, scaleFromHandle, snapAngle, snapMove } from './geometry.js';
import { setGizmoLabel } from './Gizmo.js';

const SNAP_PX = 6; // screen px within which moves snap to the frame guides
const DRAG_PX = 3; // screen px before a press becomes a drag
const round = (v, digits) => Math.round(v * 10 ** digits) / 10 ** digits;

/** Props and label for a move by the pointer; whole px except the main clip on a snapped axis. */
function moveProps(view, d, p, e) {
  const primary = d.targets[0];
  let dx = p.x - d.grab.x, dy = p.y - d.grab.y;
  let guides = [];
  if (store.getState().snapping && !e.altKey) {
    ({ dx, dy, guides } = snapMove(primary.layer.box, dx, dy, view.frame(), SNAP_PX * view.projectPerScreenPx()));
  }
  view.showGuides(guides);
  const exact = (t, axis) => t === primary && guides.some((g) => g.axis === axis);
  for (const t of d.targets) {
    const x = t.start.x + dx, y = t.start.y + dy;
    t.props = { x: exact(t, 'x') ? x : Math.round(x), y: exact(t, 'y') ? y : Math.round(y) };
  }
  return `${Math.round(primary.props.x)}, ${Math.round(primary.props.y)}`;
}

function scaleProps(d, p) {
  const primary = d.targets[0];
  const s = round(scaleFromHandle(d.handle, primary.layer.box, primary.start.scale, d.grab, p), 3);
  primary.props = { scale: s };
  const { natural } = primary.layer;
  return `${Math.round(natural.width * s)} × ${Math.round(natural.height * s)}`;
}

function rotateProps(d, p, e) {
  const primary = d.targets[0];
  d.rotation = rotateBy(primary.layer.box, d.rotation, d.last, p); // accumulates past ±180°
  d.last = p;
  const r = e.shiftKey ? snapAngle(d.rotation) : round(d.rotation, 1);
  primary.props = { rotation: r };
  return `${Math.round(r)}°`;
}

/** Drag state for a move / scale / rotate of the given clips (locked or off-screen ones skipped), or null. */
function beginDrag(view, e, mode, ids, handle) {
  const state = store.getState();
  const layers = view.layers(selectProject(state));
  const targets = [];
  for (const id of ids) {
    const layer = layers.find((l) => l.clip.id === id);
    const found = findClip(state.project, id); // committed clip: commits/keyframes are relative to it
    if (!layer || !found || found.track.locked) continue;
    targets.push({ id, committed: found.clip, layer, start: editableProps(layer.clip, clock.time), props: null });
  }
  if (!targets.length) return null;
  const grab = view.point(e);
  view.refs.stage.current.setPointerCapture(e.pointerId);
  return { mode, handle, targets, grab, last: grab, moved: false, rotation: targets[0].start.rotation, clientX: e.clientX, clientY: e.clientY };
}

/** Release: ONE command for all dragged clips (a batch when several), then clear the drafts. */
async function finishDrag(view, d, cancelled) {
  view.showGuides([]);
  setGizmoLabel(view.refs.stage.current, d.targets[0].id, null);
  const ids = d.targets.map((t) => t.id);
  if (!d.moved || cancelled) { clearDrafts(ids); return; }
  try {
    await sendCommands(d.targets.filter((t) => t.props).flatMap((t) => clipPropCommands(t.committed, t.props)));
  } catch (err) {
    toast(err.message, { kind: 'error' });
  } finally {
    clearDrafts(ids);
  }
}

/** Returns {onPointerDown, onPointerMove, onPointerUp(e, cancelled)} for the stage element. */
export function createGestures(view) {
  const { refs } = view;
  let drag = null;

  function update(e) {
    if (!drag.moved && Math.hypot(e.clientX - drag.clientX, e.clientY - drag.clientY) < DRAG_PX) return;
    drag.moved = true;
    const p = view.point(e);
    let label;
    if (drag.mode === 'move') label = moveProps(view, drag, p, e);
    else if (drag.mode === 'scale') label = scaleProps(drag, p);
    else label = rotateProps(drag, p, e);
    setGizmoLabel(refs.stage.current, drag.targets[0].id, label);
    for (const t of drag.targets) if (t.props) draftClipProps(t.committed, t.props);
  }

  /** Click selects (Shift toggles); pressing a clip or handle starts a drag. */
  function select(e) {
    const handle = e.target.closest('.stage-handle');
    if (handle) {
      const which = handle.dataset.handle;
      drag = beginDrag(view, e, which === 'rotate' ? 'rotate' : 'scale', [handle.closest('.stage-selection').dataset.clipId], which);
      return;
    }
    const state = store.getState();
    const hit = view.hitAt(e, selectProject(state));
    if (!hit) {
      if (!e.shiftKey) setSelection([]);
      return;
    }
    const id = hit.clip.id;
    const selected = state.selection.includes(id);
    if (e.shiftKey) {
      setSelection(selected ? state.selection.filter((x) => x !== id) : [...state.selection, id]);
      return;
    }
    if (!selected) setSelection([id]);
    drag = beginDrag(view, e, 'move', selected ? [id, ...state.selection.filter((x) => x !== id)] : [id]);
  }

  function onPointerDown(e) {
    unlockAudio(); // a press on the stage is a user gesture
    if (e.button === 1 || (e.button === 0 && store.getState().activeTool === 'hand')) {
      e.preventDefault();
      refs.stage.current.setPointerCapture(e.pointerId);
      drag = { mode: 'pan', x: e.clientX, y: e.clientY };
    } else if (e.button === 0 && !e.target.closest('.stage-text-editor')) {
      select(e);
    }
  }

  function onPointerMove(e) {
    if (drag?.mode === 'pan') {
      refs.viewport.current.scrollLeft -= e.clientX - drag.x;
      refs.viewport.current.scrollTop -= e.clientY - drag.y;
      drag.x = e.clientX;
      drag.y = e.clientY;
    } else if (drag) {
      update(e);
    } else if (refs.renderer.current && e.target === refs.canvas.current) {
      const project = selectProject(store.getState());
      const hit = view.hitAt(e, project);
      const movable = hit && !findClip(project, hit.clip.id)?.track.locked;
      refs.stage.current.style.cursor = movable ? 'move' : '';
    }
  }

  function onPointerUp(e, cancelled = false) {
    if (!drag) return;
    const stage = refs.stage.current;
    if (stage.hasPointerCapture(e.pointerId)) stage.releasePointerCapture(e.pointerId);
    const d = drag;
    drag = null;
    if (d.mode !== 'pan') finishDrag(view, d, cancelled);
  }

  return { onPointerDown, onPointerMove, onPointerUp };
}
