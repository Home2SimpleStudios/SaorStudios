// Tooltips are attribute-driven so any element can have one without wrappers:
//   <button data-tooltip="Split at playhead" data-tooltip-kbd="S" data-tooltip-side="bottom">
// IconButton / ToggleButton / icon Tabs set these automatically.
// Mount <TooltipHost/> once. <Tooltip> is a convenience wrapper for arbitrary content.
import { html, useEffect, useRef, useState } from '../lib/html.js';

const SHOW_DELAY = 450;   // ms before the first tooltip appears
const SKIP_DELAY = 300;   // moving between targets within this window shows instantly

/**
 * Wrap content that should show a tooltip.
 * @param {object} p
 * @param {string} p.label
 * @param {string} [p.shortcut]
 * @param {'top'|'bottom'|'left'|'right'} [p.side='top']
 */
export function Tooltip({ label, shortcut, side, children }) {
  return html`<span class="tooltip-anchor" data-tooltip=${label} data-tooltip-kbd=${shortcut} data-tooltip-side=${side}>${children}</span>`;
}

export function TooltipHost() {
  const [tip, setTip] = useState(null); // { text, kbd, rect, side }
  const ref = useRef(null);
  const [pos, setPos] = useState(null);

  useEffect(() => {
    let timer = 0;
    let lastHide = 0;
    let target = null;
    const hide = () => {
      clearTimeout(timer);
      if (target) lastHide = performance.now();
      target = null;
      setTip(null);
    };
    const show = (el) => {
      const text = el.getAttribute('data-tooltip');
      if (!text) return;
      target = el;
      const open = () => {
        if (target !== el || !el.isConnected) return;
        setTip({
          text,
          kbd: el.getAttribute('data-tooltip-kbd'),
          side: el.getAttribute('data-tooltip-side') || 'top',
          rect: el.getBoundingClientRect(),
        });
      };
      clearTimeout(timer);
      if (performance.now() - lastHide < SKIP_DELAY) open();
      else timer = setTimeout(open, SHOW_DELAY);
    };
    const onOver = (e) => {
      const el = e.target.closest?.('[data-tooltip]');
      if (el === target) return;
      if (target) hide();
      if (el) show(el);
    };
    const onFocus = (e) => {
      const el = e.target.closest?.('[data-tooltip]');
      if (el && e.target.matches(':focus-visible')) show(el);
    };
    document.addEventListener('pointerover', onOver);
    document.addEventListener('focusin', onFocus);
    document.addEventListener('focusout', hide);
    document.addEventListener('pointerdown', hide, true);
    document.addEventListener('keydown', hide, true);
    window.addEventListener('scroll', hide, true);
    return () => {
      clearTimeout(timer);
      document.removeEventListener('pointerover', onOver);
      document.removeEventListener('focusin', onFocus);
      document.removeEventListener('focusout', hide);
      document.removeEventListener('pointerdown', hide, true);
      document.removeEventListener('keydown', hide, true);
      window.removeEventListener('scroll', hide, true);
    };
  }, []);

  // Place next to the target, flipped/clamped to stay on screen.
  useEffect(() => {
    if (!tip || !ref.current) { setPos(null); return; }
    const { width, height } = ref.current.getBoundingClientRect();
    const r = tip.rect;
    const gap = 6;
    let side = tip.side;
    if (side === 'top' && r.top - height - gap < 4) side = 'bottom';
    if (side === 'bottom' && r.bottom + height + gap > window.innerHeight - 4) side = 'top';
    let x;
    let y;
    if (side === 'top' || side === 'bottom') {
      x = r.left + r.width / 2 - width / 2;
      y = side === 'top' ? r.top - height - gap : r.bottom + gap;
    } else {
      y = r.top + r.height / 2 - height / 2;
      x = side === 'left' ? r.left - width - gap : r.right + gap;
    }
    x = Math.max(4, Math.min(x, window.innerWidth - width - 4));
    y = Math.max(4, Math.min(y, window.innerHeight - height - 4));
    setPos({ x, y });
  }, [tip]);

  if (!tip) return null;
  return html`
    <div
      ref=${ref}
      class="tooltip-layer"
      style=${{ left: `${pos?.x ?? -9999}px`, top: `${pos?.y ?? -9999}px`, opacity: pos ? 1 : 0 }}
    >
      <div class="tooltip" role="tooltip">
        <span>${tip.text}</span>
        ${tip.kbd && html`<kbd class="tooltip-kbd">${tip.kbd}</kbd>`}
      </div>
    </div>
  `;
}
