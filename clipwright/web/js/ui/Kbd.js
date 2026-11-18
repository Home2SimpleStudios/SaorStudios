// <Kbd> keyboard shortcut and <Badge> status chip.
import { html } from '../lib/html.js';
import { Icon } from './Icon.js';

/**
 * Keyboard shortcut. <Kbd keys=${['Ctrl', 'Shift', 'Z']} /> or <Kbd>S</Kbd>
 */
export function Kbd({ keys, children, class: cls = '' }) {
  if (!keys) return html`<kbd class=${`kbd ${cls}`}>${children}</kbd>`;
  return html`
    <span class=${`kbd-combo ${cls}`}>
      ${keys.map((k) => html`<kbd key=${k} class="kbd">${k}</kbd>`)}
    </span>
  `;
}

/**
 * Small status/count chip.
 * @param {'neutral'|'accent'|'success'|'warning'|'danger'|'info'} [p.tone='neutral']
 */
export function Badge({ tone = 'neutral', icon, children, class: cls = '' }) {
  return html`
    <span class=${`badge badge--${tone} ${cls}`}>
      ${icon && html`<${Icon} name=${icon} size="sm" />`}${children}
    </span>
  `;
}
