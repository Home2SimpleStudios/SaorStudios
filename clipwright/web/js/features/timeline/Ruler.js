// Time ruler: a viewport-wide canvas (sticky, redrawn on scroll/zoom/theme) plus
// marker flags and the playhead head, which live in content coordinates.
import { html, useEffect, useRef } from '../../lib/html.js';
import { token, useTheme } from '../../ui/index.js';
import { rulerLabel, tickSpacing, ticks } from './geometry.js';
import { RenameInput } from './RenameInput.js';

function draw(canvas, { width, pps, fps, scrollX }) {
  const h = canvas.clientHeight;
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * dpr);
  canvas.height = Math.round(h * dpr);
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, h);
  // Colours come from the theme on every draw (DESIGN §6).
  const tick = token('--ruler-tick');
  const tickMajor = token('--ruler-tick-major');
  const text = token('--ruler-text');
  ctx.font = `500 10px ${token('--font-sans')}`;
  ctx.textBaseline = 'top';
  const spacing = tickSpacing(pps, fps);
  for (const { t, major } of ticks(scrollX / pps, (scrollX + width) / pps, spacing)) {
    const x = Math.round(t * pps - scrollX) + 0.5;
    ctx.fillStyle = major ? tickMajor : tick;
    ctx.fillRect(x - 0.5, major ? h - 10 : h - 5, 1, major ? 10 : 5);
    if (major) {
      ctx.fillStyle = text;
      ctx.fillText(rulerLabel(t, fps), x + 4, 6);
    }
  }
}

/**
 * scroller: the timeline body element (read for scrollLeft, listened to for scroll).
 * markers: project markers (markerDraft overrides one marker's time while dragging).
 * renamingMarker / onRenameDone: inline marker rename.
 */
export function Ruler({ scroller, width, pps, fps, markers, markerDraft, renamingMarker, onRenameDone, headRef }) {
  const canvasRef = useRef(null);
  const theme = useTheme();

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !scroller || width <= 0) return undefined;
    let frame = 0;
    const redraw = () => draw(canvas, { width, pps, fps, scrollX: scroller.scrollLeft });
    const onScroll = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(redraw);
    };
    redraw();
    scroller.addEventListener('scroll', onScroll, { passive: true });
    return () => { cancelAnimationFrame(frame); scroller.removeEventListener('scroll', onScroll); };
  }, [scroller, width, pps, fps, theme]);

  return html`
    <div class="timeline-ruler" data-ruler="1">
      <canvas ref=${canvasRef} class="timeline-ruler-canvas" style=${{ width: `${width}px` }} aria-hidden="true" />
      ${markers.map((m) => {
        const time = markerDraft?.id === m.id ? markerDraft.time : m.time;
        return html`
          <span key=${m.id} class="timeline-marker" data-marker-id=${m.id}
            style=${{ left: `${time * pps}px`, '--marker-color': m.color }}
            data-tooltip=${m.label ? undefined : 'Marker — drag to move, double-click to rename'}>
            ${renamingMarker === m.id
              ? html`<${RenameInput} class="timeline-marker-input" label="Marker label" value=${m.label}
                  onDone=${(label) => onRenameDone(m, label)} />`
              : m.label && html`<span class="timeline-marker-label">${m.label}</span>`}
          </span>
        `;
      })}
      <span ref=${headRef} class="playhead-head" data-playhead="1" aria-hidden="true" />
    </div>
  `;
}
