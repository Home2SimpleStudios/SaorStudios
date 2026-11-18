// The timeline's scroll container: the `view` the gestures work in, and the
// two-way sync of zoom/scroll/viewport with store.timeline (ARCHITECTURE 10.6).
import { useEffect, useLayoutEffect, useMemo, useRef } from '../../lib/html.js';
import { setTimeline, store } from '../../core/store.js';
import { tokenPx } from '../../ui/index.js';

export const headerWidth = () => tokenPx('--track-header-w');

/** Shallow equality for feedback objects, so identical pointer moves do not re-render. */
function sameFx(a, b) {
  if (a === b) return true;
  if (!a || !b) return false;
  const ka = Object.keys(a);
  return ka.length === Object.keys(b).length && ka.every((k) => a[k] === b[k]);
}

/**
 * What gestures and drops need from the DOM, in content coordinates (x from the
 * lane origin at time 0, y from the top of the grid). Stable across renders;
 * `live` holds the current {pps, scroller}.
 *   setFx(next)      drag feedback (skipped when shallow-equal)
 *   updateFx(fn)     functional update of the feedback state
 *   ghostBox(target) top/height of a drop or new-track ghost for a row or zone
 */
export function useTimelineView({ live, overlayRef, zoneRef, setFxState }) {
  return useMemo(() => {
    const view = {
      get scroller() { return live.current.scroller; },
      get pps() { return live.current.pps; },
      get headerWidth() { return headerWidth(); },
      point(ev) {
        const r = overlayRef.current.getBoundingClientRect();
        return { x: ev.clientX - r.left, y: ev.clientY - r.top };
      },
      rows() {
        const top = overlayRef.current.getBoundingClientRect().top;
        return [...overlayRef.current.parentElement.querySelectorAll('.track-lane[data-index]')].map((el) => {
          const r = el.getBoundingClientRect();
          return { index: Number(el.dataset.index), top: r.top - top, bottom: r.bottom - top };
        });
      },
      ghostBox(target) {
        const rows = view.rows();
        if (target.index !== undefined) {
          const row = rows.find((r) => r.index === target.index);
          return { top: row.top + 3, height: row.bottom - row.top - 6 };
        }
        const h = tokenPx('--track-h-compact') - 6;
        if (target.zone === 'top' || !rows.length) {
          const zoneTop = zoneRef.current.getBoundingClientRect().top - overlayRef.current.getBoundingClientRect().top;
          return { top: zoneTop + 1, height: Math.max(h, 10) };
        }
        return { top: rows[rows.length - 1].bottom + 3, height: h };
      },
      setFx(next) { setFxState((prev) => (sameFx(prev, next) ? prev : next)); },
      updateFx(fn) { setFxState(fn); },
    };
    return view;
  }, []);
}

/**
 * Keep the scroll container and store.timeline in step: store → DOM after a
 * zoom re-render or an outside change (keyboard zoom), DOM → store on scroll,
 * and the lane viewport width on resize. Returns the onScroll handler.
 */
export function useScrollSync({ live, scroller, pps, contentW }) {
  const lastTimeline = useRef(null);
  const applyScroll = () => {
    const el = live.current.scroller;
    if (!el) return;
    const { scrollX = 0, scrollY = 0 } = store.getState().timeline;
    if (Math.abs(el.scrollLeft - scrollX) > 0.5) el.scrollLeft = scrollX;
    if (Math.abs(el.scrollTop - scrollY) > 0.5) el.scrollTop = scrollY;
  };
  // After a zoom re-render the content is wide enough for the new scrollX.
  useLayoutEffect(applyScroll, [scroller, pps, contentW]);
  useEffect(() => store.subscribe((st) => {
    if (st.timeline === lastTimeline.current) return; // only timeline changes, not drafts
    lastTimeline.current = st.timeline;
    if (st.timeline.pxPerSecond === live.current.pps) applyScroll(); // else the layout effect applies it
  }), []);
  useEffect(() => {
    if (!scroller) return undefined;
    const ro = new ResizeObserver(() => setTimeline({ viewportWidth: Math.max(0, scroller.clientWidth - headerWidth()) }));
    ro.observe(scroller);
    return () => ro.disconnect();
  }, [scroller]);

  return (e) => {
    const { scrollLeft, scrollTop } = e.currentTarget;
    const tl = store.getState().timeline;
    if (Math.abs((tl.scrollX ?? 0) - scrollLeft) > 0.5 || Math.abs((tl.scrollY ?? 0) - scrollTop) > 0.5) {
      setTimeline({ scrollX: scrollLeft, scrollY: scrollTop });
    }
  };
}
