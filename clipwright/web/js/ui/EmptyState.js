// <EmptyState> — icon, title, description and an optional action.
import { html } from '../lib/html.js';
import { Icon } from './Icon.js';

/**
 * @param {object} p
 * @param {string} [p.icon]
 * @param {string} p.title
 * @param {string} [p.description]
 * @param {*} [p.action]   usually a <Button>
 * @param {boolean} [p.compact]  smaller variant for narrow panels / timeline lanes
 */
export function EmptyState({ icon, title, description, action, compact = false, class: cls = '' }) {
  return html`
    <div class=${`empty-state ${compact ? 'empty-state--compact' : ''} ${cls}`}>
      ${icon && html`<div class="empty-state-icon"><${Icon} name=${icon} size="lg" /></div>`}
      <div class="empty-state-title">${title}</div>
      ${description && html`<p class="empty-state-description">${description}</p>`}
      ${action && html`<div class="empty-state-action">${action}</div>`}
    </div>
  `;
}
