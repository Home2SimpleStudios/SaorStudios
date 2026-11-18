// <Section> — collapsible inspector group. Uncontrolled by default (defaultOpen);
// pass open + onToggle to control it (e.g. to remember state per clip type).
import { html, useState } from '../lib/html.js';
import { Icon } from './Icon.js';

/**
 * @param {object} p
 * @param {string} p.title
 * @param {string} [p.icon]
 * @param {boolean} [p.defaultOpen=true]
 * @param {boolean} [p.open]               controlled open state
 * @param {(open:boolean)=>void} [p.onToggle]
 * @param {*} [p.actions]  header controls right of the title (IconButtons); clicks don't toggle
 * @param {*} [p.summary]  short value shown in the header while collapsed (e.g. "1.5×")
 */
export function Section({ title, icon, defaultOpen = true, open, onToggle, actions, summary, children, class: cls = '' }) {
  const [inner, setInner] = useState(defaultOpen);
  const isOpen = open ?? inner;
  const toggle = () => {
    if (open == null) setInner(!isOpen);
    onToggle?.(!isOpen);
  };
  const id = `section-${title.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`;
  return html`
    <section class=${`section ${isOpen ? 'is-open' : ''} ${cls}`}>
      <div class="section-header">
        <button
          type="button"
          class="section-toggle"
          aria-expanded=${isOpen ? 'true' : 'false'}
          aria-controls=${id}
          onClick=${toggle}
        >
          <${Icon} name="chevron-right" size="sm" class="section-chevron" />
          ${icon && html`<${Icon} name=${icon} size="sm" class="section-icon" />`}
          <span class="section-title">${title}</span>
          ${!isOpen && summary != null && html`<span class="section-summary tnum">${summary}</span>`}
        </button>
        ${actions && html`<div class="section-actions">${actions}</div>`}
      </div>
      ${isOpen && html`<div class="section-body" id=${id}>${children}</div>`}
    </section>
  `;
}
