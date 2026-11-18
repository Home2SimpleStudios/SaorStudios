// Playhead placement: the clock moves the line, the ruler head and the corner
// timecode through refs (never by re-rendering), and pages the view while playing.
import { useLayoutEffect } from '../../lib/html.js';
import { clock } from '../../core/clock.js';
import { timecode } from '../../core/format.js';
import { headerWidth } from './viewport.js';

const AUTO_SCROLL_MARGIN = 16;

/** refs: {lineRef, headRef, timecodeRef}; live.current = {pps, fps, scroller}. */
export function usePlayhead({ lineRef, headRef, timecodeRef, live, deps }) {
  useLayoutEffect(() => {
    const place = (time, playing) => {
      const { pps, fps, scroller } = live.current;
      const x = time * pps;
      if (lineRef.current) lineRef.current.style.left = `${x}px`;
      if (headRef.current) headRef.current.style.left = `${x}px`;
      if (timecodeRef.current) timecodeRef.current.textContent = timecode(time, fps);
      if (playing && scroller) {
        const vw = scroller.clientWidth - headerWidth();
        const off = x > scroller.scrollLeft + vw - AUTO_SCROLL_MARGIN || x < scroller.scrollLeft;
        if (off) scroller.scrollLeft = Math.max(0, x - AUTO_SCROLL_MARGIN);
      }
    };
    place(clock.time, false);
    return clock.subscribe(place);
  }, deps);
}
