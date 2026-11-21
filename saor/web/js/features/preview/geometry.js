// Pure stage geometry: drawn boxes, hit-testing, gizmo maths and snapping.
// Everything is in project pixels; no DOM. Unit-tested in tests/js/preview.test.js.

import { ANIMATABLE, cropRect, drawnRect, keyframeValue, resolveVisual, visibleClips } from '../../core/timing.js';

const RAD = Math.PI / 180;

/** Drawn box of a clip: centre, scaled size and rotation (section 5.7 steps 4 and 6). */
export function clipBox(state, natural) {
  const r = drawnRect(natural, state);
  return { cx: state.x, cy: state.y, w: r.width, h: r.height, rotation: state.rotation };
}

/**
 * Visual layers at t, bottom first: {clip, state, natural, box}. `naturalOf(clip)`
 * returns the natural size (it needs assets and text metrics, so the caller provides it).
 */
export function buildLayers(project, t, naturalOf) {
  const layers = [];
  for (const clip of visibleClips(project, t)) {
    const natural = naturalOf(clip);
    if (!natural) continue;
    const state = resolveVisual(clip, t, project);
    layers.push({ clip, state, natural, box: clipBox(state, natural) });
  }
  return layers;
}

/** A point in the box's own unrotated frame, origin at the box centre. */
export function toLocal(box, px, py) {
  const a = -box.rotation * RAD;
  const dx = px - box.cx, dy = py - box.cy;
  return { x: dx * Math.cos(a) - dy * Math.sin(a), y: dx * Math.sin(a) + dy * Math.cos(a) };
}

/** Is the point on the visible (uncropped) part of the rotated box? */
export function containsPoint(box, crop, px, py) {
  const r = cropRect({ width: box.w, height: box.h }, crop);
  const p = toLocal(box, px, py);
  const x = p.x + box.w / 2, y = p.y + box.h / 2; // box-local, origin top-left
  return x >= r.left && x <= r.left + r.width && y >= r.top && y <= r.top + r.height;
}

/** Topmost layer under the point (layers are bottom first), or null. */
export function hitTest(layers, px, py) {
  for (let i = layers.length - 1; i >= 0; i--) {
    const layer = layers[i];
    if (layer.box.w > 0 && layer.box.h > 0 && containsPoint(layer.box, layer.clip.crop, px, py)) return layer;
  }
  return null;
}

/** x / y / scale / rotation the user is editing at t: keyframed value or base, without transitions. */
export function editableProps(clip, t) {
  const local = t - clip.start;
  const out = {};
  for (const p of ANIMATABLE) out[p] = keyframeValue(clip.keyframes?.[p], local, clip[p]);
  return out;
}

// ---------------------------------------------------------------- handles

export const HANDLES = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w'];
const HANDLE_DIRS = {
  nw: [-1, -1], n: [0, -1], ne: [1, -1], e: [1, 0], se: [1, 1], s: [0, 1], sw: [-1, 1], w: [-1, 0],
};

/**
 * How far the pointer is along a handle's axis, as a multiple of the handle's
 * distance from the centre (1 = on the handle). Uniform scale about the centre:
 * new scale = start scale × handleReach(now) / handleReach(at grab).
 */
export function handleReach(handle, box, px, py) {
  const [dx, dy] = HANDLE_DIRS[handle];
  const hx = (dx * box.w) / 2, hy = (dy * box.h) / 2;
  const len2 = hx * hx + hy * hy;
  if (len2 === 0) return 1;
  const p = toLocal(box, px, py);
  return Math.max(0, (p.x * hx + p.y * hy) / len2);
}

/** New scale while dragging `handle` from `grab` to `pointer` (both project px). */
export function scaleFromHandle(handle, box, startScale, grab, pointer) {
  const g = handleReach(handle, box, grab.x, grab.y);
  if (g <= 1e-9) return startScale;
  return Math.max(0, (startScale * handleReach(handle, box, pointer.x, pointer.y)) / g);
}

/**
 * Rotation (degrees clockwise) after the pointer moved from `from` to `to` around
 * the box centre. Call it per pointermove with the previous pointer so turns
 * beyond 180° accumulate instead of wrapping.
 */
export function rotateBy(box, rotation, from, to) {
  const angle = (p) => Math.atan2(p.y - box.cy, p.x - box.cx) / RAD;
  let delta = angle(to) - angle(from);
  if (delta > 180) delta -= 360;
  if (delta < -180) delta += 360;
  return rotation + delta;
}

/** Shift-rotate: nearest multiple of 15°. */
export const snapAngle = (deg) => Math.round(deg / 15) * 15;

// ---------------------------------------------------------------- snapping

/** Half extents of the axis-aligned bounds of a rotated box. */
export function boundsHalfExtents(box) {
  const a = box.rotation * RAD;
  const c = Math.abs(Math.cos(a)), s = Math.abs(Math.sin(a));
  return { ex: (box.w / 2) * c + (box.h / 2) * s, ey: (box.w / 2) * s + (box.h / 2) * c };
}

function snapAxis(centre, extent, size, threshold) {
  let best = null;
  for (const target of [0, size / 2, size]) {
    for (const edge of [centre - extent, centre, centre + extent]) {
      const d = target - edge;
      if (Math.abs(d) <= threshold && (best === null || Math.abs(d) < Math.abs(best.d))) best = { d, pos: target };
    }
  }
  return best;
}

/**
 * Snap a move of `box` by (dx, dy) so its bounds' edges or centre meet the
 * frame's edges or centre lines. Returns the adjusted delta and guide lines
 * ({axis: 'x' | 'y', pos} in project px) to show.
 */
export function snapMove(box, dx, dy, frame, threshold) {
  const { ex, ey } = boundsHalfExtents(box);
  const sx = snapAxis(box.cx + dx, ex, frame.width, threshold);
  const sy = snapAxis(box.cy + dy, ey, frame.height, threshold);
  const guides = [];
  if (sx) { dx += sx.d; guides.push({ axis: 'x', pos: sx.pos }); }
  if (sy) { dy += sy.d; guides.push({ axis: 'y', pos: sy.pos }); }
  return { dx, dy, guides };
}

// ------------------------------------------------------------------ view

/** Pointer position in project px from a client point and the stage's client rect. */
export function clientToProject(rect, project, clientX, clientY) {
  return {
    x: ((clientX - rect.left) / rect.width) * project.width,
    y: ((clientY - rect.top) / rect.height) * project.height,
  };
}

/** CSS for a selection box: percentages of the stage plus rotation about its centre. */
export function boxStyle(box, project) {
  return {
    left: `${((box.cx - box.w / 2) / project.width) * 100}%`,
    top: `${((box.cy - box.h / 2) / project.height) * 100}%`,
    width: `${(box.w / project.width) * 100}%`,
    height: `${(box.h / project.height) * 100}%`,
    transform: box.rotation ? `rotate(${box.rotation}deg)` : '',
  };
}
