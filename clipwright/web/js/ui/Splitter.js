// <Splitter> — draggable, keyboard-accessible separator that resizes a panel.
// The parent owns the size (px) and applies it (e.g. as a CSS variable on .app).
import { html, useRef } from '../lib/html.js';

/**
 * @param {object} p
 * @param {'vertical'|'horizontal'} p.orientation
 *        vertical = a vertical bar that changes a WIDTH; horizontal = changes a HEIGHT
 * @param {number} p.value       current size of the controlled panel in px
 * @param {(px:number)=>void} p.onChange
 * @param {number} [p.min=120]
 * @param {number} [p.max=800]
 * @param {boolean} [p.reverse]  true when dragging left/up should GROW the panel
 *                               (panel sits right of / below the splitter)
 * @param {()=>void} [p.onReset] double-click / Enter resets to default
 * @param {string} p.label       accessible name, e.g. "Resize library"
 */
export function Splitter({ orientation, value, onChange, min = 120, max = 800, reverse = false, onReset, label, class: cls = '' }) {
  const drag = useRef(null);
  const vertical = orientation === 'vertical';
  const clamp = (v) => Math.round(Math.min(max, Math.max(min, v)));

  const onPointerDown = (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    e.currentTarget.classList.add('is-dragging');
    document.body.classList.add(vertical ? 'is-resizing-col' : 'is-resizing-row');
    drag.current = { start: vertical ? e.clientX : e.clientY, value };
  };
  const onPointerMove = (e) => {
    if (!drag.current) return;
    const delta = (vertical ? e.clientX : e.clientY) - drag.current.start;
    onChange(clamp(drag.current.value + (reverse ? -delta : delta)));
  };
  const onPointerUp = (e) => {
    if (!drag.current) return;
    drag.current = null;
    e.currentTarget.classList.remove('is-dragging');
    document.body.classList.remove('is-resizing-col', 'is-resizing-row');
  };
  const onKeyDown = (e) => {
    const step = e.shiftKey ? 48 : 12;
    const grow = vertical ? (reverse ? 'ArrowLeft' : 'ArrowRight') : (reverse ? 'ArrowUp' : 'ArrowDown');
    const shrink = vertical ? (reverse ? 'ArrowRight' : 'ArrowLeft') : (reverse ? 'ArrowDown' : 'ArrowUp');
    if (e.key === grow) { e.preventDefault(); onChange(clamp(value + step)); }
    if (e.key === shrink) { e.preventDefault(); onChange(clamp(value - step)); }
    if (e.key === 'Home') { e.preventDefault(); onChange(min); }
    if (e.key === 'End') { e.preventDefault(); onChange(max); }
    if (e.key === 'Enter' && onReset) { e.preventDefault(); onReset(); }
  };

  return html`
    <div
      class=${`splitter splitter--${orientation} ${cls}`}
      role="separator"
      tabindex="0"
      aria-label=${label}
      aria-orientation=${vertical ? 'vertical' : 'horizontal'}
      aria-valuenow=${value}
      aria-valuemin=${min}
      aria-valuemax=${max}
      onPointerDown=${onPointerDown}
      onPointerMove=${onPointerMove}
      onPointerUp=${onPointerUp}
      onPointerCancel=${onPointerUp}
      onDblClick=${onReset}
      onKeyDown=${onKeyDown}
    />
  `;
}
