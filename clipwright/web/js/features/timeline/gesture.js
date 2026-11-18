// Pointer-gesture plumbing for the timeline: capture, drag threshold, edge
// auto-scroll and Escape-to-cancel. Gestures capture the pointer on the scroll
// container (a stable element — clips re-mount when they change track) and
// listen for Escape on it (element-level, no window listeners: ARCHITECTURE 10.9).

const THRESHOLD_PX = 3;
const EDGE_PX = 32;
const MAX_SPEED_PX = 24; // per frame at the very edge

/**
 * Start a gesture from a pointerdown event.
 *   view: { scroller, headerWidth }
 *   onMove(ev)        after the pointer moved past the threshold (and after auto-scroll)
 *   onEnd(ev, moved)  on release; moved = the threshold was passed
 *   onCancel()        Escape, pointercancel or lost capture
 *   autoScroll: 'x' | 'xy' | false
 */
export function startGesture(e, view, { onMove, onEnd, onCancel, autoScroll = 'xy', threshold = THRESHOLD_PX }) {
  const { scroller } = view;
  const x0 = e.clientX, y0 = e.clientY;
  let last = e;
  let moved = false;
  let done = false;
  let frame = 0;

  scroller.setPointerCapture(e.pointerId);
  scroller.focus({ preventScroll: true });

  const step = () => {
    frame = requestAnimationFrame(step);
    if (!moved || !autoScroll) return;
    const r = scroller.getBoundingClientRect();
    const dx = edgeSpeed(last.clientX, r.left + view.headerWidth, r.right);
    const dy = autoScroll === 'xy' ? edgeSpeed(last.clientY, r.top, r.bottom) : 0;
    if (!dx && !dy) return;
    const before = [scroller.scrollLeft, scroller.scrollTop];
    scroller.scrollLeft += dx;
    scroller.scrollTop += dy;
    if (scroller.scrollLeft !== before[0] || scroller.scrollTop !== before[1]) onMove?.(last);
  };
  frame = requestAnimationFrame(step);

  const move = (ev) => {
    if (ev.pointerId !== e.pointerId) return;
    last = ev;
    if (!moved && Math.hypot(ev.clientX - x0, ev.clientY - y0) < threshold) return;
    moved = true;
    onMove?.(ev);
  };
  const finish = (cancelled, ev) => {
    if (done) return;
    done = true;
    cancelAnimationFrame(frame);
    scroller.removeEventListener('pointermove', move);
    scroller.removeEventListener('pointerup', up);
    scroller.removeEventListener('pointercancel', cancel);
    scroller.removeEventListener('lostpointercapture', cancel);
    scroller.removeEventListener('keydown', key);
    if (scroller.hasPointerCapture(e.pointerId)) scroller.releasePointerCapture(e.pointerId);
    if (cancelled) onCancel?.();
    else onEnd?.(ev, moved);
  };
  const up = (ev) => ev.pointerId === e.pointerId && finish(false, ev);
  const cancel = () => finish(true);
  const key = (ev) => {
    if (ev.key !== 'Escape') return;
    ev.preventDefault();
    ev.stopPropagation(); // the drag swallows this Escape (it would otherwise clear the selection)
    finish(true);
  };

  scroller.addEventListener('pointermove', move);
  scroller.addEventListener('pointerup', up);
  scroller.addEventListener('pointercancel', cancel);
  scroller.addEventListener('lostpointercapture', cancel);
  scroller.addEventListener('keydown', key);
}

/** Pixels per frame to scroll when the pointer is near (or past) an edge. */
function edgeSpeed(p, lo, hi) {
  if (p < lo + EDGE_PX) return -Math.round(MAX_SPEED_PX * Math.min(1, (lo + EDGE_PX - p) / EDGE_PX / 2 + 0.25));
  if (p > hi - EDGE_PX) return Math.round(MAX_SPEED_PX * Math.min(1, (p - hi + EDGE_PX) / EDGE_PX / 2 + 0.25));
  return 0;
}

// Double-click detection for things whose pointerdown starts a gesture: with the
// pointer captured on the scroller, native dblclick never reaches them.
let lastClick = { key: null, at: 0 };
export function isDoubleClick(key) {
  const now = performance.now();
  const hit = lastClick.key === key && now - lastClick.at < 400;
  lastClick = hit ? { key: null, at: 0 } : { key, at: now };
  return hit;
}
