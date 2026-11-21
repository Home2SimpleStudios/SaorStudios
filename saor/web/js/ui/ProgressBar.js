// <ProgressBar> — determinate (0..1) or indeterminate (null).
import { html } from '../lib/html.js';

/**
 * @param {object} p
 * @param {number|null} p.value  0..1, or null for indeterminate
 * @param {string} [p.label]     accessible label (and visible caption if showLabel)
 * @param {boolean} [p.showValue] show the percentage at the right
 * @param {'accent'|'success'|'danger'} [p.tone='accent']
 * @param {'sm'|'md'} [p.size='md']  4 / 6px track
 */
export function ProgressBar({ value, label, showValue = false, tone = 'accent', size = 'md', class: cls = '' }) {
  const indeterminate = value == null;
  const pct = indeterminate ? 0 : Math.round(Math.max(0, Math.min(1, value)) * 100);
  return html`
    <div class=${`progress progress--${tone} progress--${size} ${indeterminate ? 'is-indeterminate' : ''} ${cls}`}>
      <div
        class="progress-track"
        role="progressbar"
        aria-label=${label}
        aria-valuemin="0"
        aria-valuemax="100"
        aria-valuenow=${indeterminate ? undefined : pct}
      >
        <div class="progress-fill" style=${{ width: indeterminate ? undefined : `${pct}%` }} />
      </div>
      ${showValue && !indeterminate && html`<span class="progress-value tnum">${pct}%</span>`}
    </div>
  `;
}
