// <Slider> — styled native range input. Same onInput/onCommit contract as NumberField.
import { html } from '../lib/html.js';

/**
 * @param {object} p
 * @param {number} p.value
 * @param {(v:number)=>void} [p.onInput]   while dragging
 * @param {(v:number)=>void} [p.onCommit]  on release / keyboard change
 * @param {number} [p.min=0]
 * @param {number} [p.max=100]
 * @param {number} [p.step=1]
 * @param {string} p['aria-label']  required (sliders rarely have a visible label element)
 * @param {boolean} [p.disabled]
 */
export function Slider({ value, onInput, onCommit, min = 0, max = 100, step = 1, disabled, class: cls = '', ...rest }) {
  const pct = max > min ? ((value - min) / (max - min)) * 100 : 0;
  return html`
    <input
      type="range"
      class=${`slider ${cls}`}
      style=${{ '--slider-fill': `${pct}%` }}
      min=${min}
      max=${max}
      step=${step}
      value=${value}
      disabled=${disabled}
      onInput=${(e) => onInput?.(Number(e.currentTarget.value))}
      onChange=${(e) => onCommit?.(Number(e.currentTarget.value))}
      ...${rest}
    />
  `;
}
