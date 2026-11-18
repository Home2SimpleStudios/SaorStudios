// The lane overlay: marker lines, snap guide, marquee, drop/new-track ghosts,
// transition drop target, razor line and the playhead line (the last two are
// positioned through refs, outside of rendering).
import { html } from '../../lib/html.js';

const px = (v) => `${v}px`;

/** fx: drag feedback; ghosts: [{type, start, duration, top, height}]; *Ref: refs for the DOM nodes. */
export function Overlay({ overlayRef, razorRef, lineRef, markers, pps, fx, ghosts }) {
  const draft = fx?.markerDraft;
  const m = fx?.marquee;
  const box = fx?.box;
  return html`
    <div class="timeline-overlay" ref=${overlayRef} aria-hidden="true">
      ${markers.map((mk) => html`
        <span key=${mk.id} class="marker-line"
          style=${{ left: px((draft?.id === mk.id ? draft.time : mk.time) * pps), '--marker-color': mk.color }} />
      `)}
      ${fx?.snapAt != null && html`<span class="snap-guide" style=${{ left: px(fx.snapAt * pps) }} />`}
      ${m && html`<span class="timeline-marquee"
        style=${{ left: px(m.x0), top: px(m.y0), width: px(m.x1 - m.x0), height: px(m.y1 - m.y0) }} />`}
      ${ghosts?.map((g, i) => html`
        <div key=${i} class=${`clip clip--${g.type} is-dragging timeline-ghost ${fx.invalid ? 'is-invalid' : ''}`}
          style=${{ left: px(g.start * pps), width: px(g.duration * pps), top: px(g.top), height: px(g.height) }} />
        ${i === 0 && html`<span class="drop-indicator"
          style=${{ left: px(g.start * pps), top: px(g.top - 2), height: px(g.height + 4) }} />`}
      `)}
      ${box && html`<span class=${`timeline-transition-target ${fx.invalid ? 'is-invalid' : ''}`}
        style=${{ left: px(box.left), top: px(box.top), width: px(box.width), height: px(box.height) }} />`}
      <span class="razor-line" ref=${razorRef} hidden />
      <span class="playhead-line" ref=${lineRef} />
    </div>
  `;
}
