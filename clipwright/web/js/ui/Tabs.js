// <Tabs> — tablist with roving focus. Render the panel content yourself
// (give it role="tabpanel" id=`${idPrefix}-panel-${value}`).
import { html } from '../lib/html.js';
import { Icon } from './Icon.js';

/**
 * @param {object} p
 * @param {{id:string, label:string, icon?:string, badge?:string|number, dot?:boolean}[]} p.items
 *        dot: small live indicator (e.g. agent activity while another tab is open)
 * @param {string} p.value      active tab id
 * @param {(id:string)=>void} p.onChange
 * @param {'line'|'icon'|'pill'} [p.variant='line']
 *        line: text tabs with an underline; icon: icon-only tabs (label → tooltip + aria-label);
 *        pill: compact rounded tabs for small switches
 * @param {string} [p.idPrefix='tabs']
 * @param {string} [p['aria-label']]
 */
export function Tabs({ items, value, onChange, variant = 'line', idPrefix = 'tabs', class: cls = '', ...rest }) {
  const onKeyDown = (e) => {
    const i = items.findIndex((t) => t.id === value);
    let next = -1;
    if (e.key === 'ArrowRight') next = (i + 1) % items.length;
    if (e.key === 'ArrowLeft') next = (i - 1 + items.length) % items.length;
    if (e.key === 'Home') next = 0;
    if (e.key === 'End') next = items.length - 1;
    if (next < 0) return;
    e.preventDefault();
    onChange?.(items[next].id);
    e.currentTarget.querySelectorAll('[role="tab"]')[next]?.focus();
  };
  return html`
    <div role="tablist" class=${`tabs tabs--${variant} ${cls}`} onKeyDown=${onKeyDown} ...${rest}>
      ${items.map((t) => {
        const selected = t.id === value;
        const iconOnly = variant === 'icon';
        return html`
          <button
            key=${t.id}
            type="button"
            role="tab"
            id=${`${idPrefix}-tab-${t.id}`}
            class="tab"
            aria-selected=${selected ? 'true' : 'false'}
            aria-controls=${`${idPrefix}-panel-${t.id}`}
            aria-label=${iconOnly ? t.label : undefined}
            data-tooltip=${iconOnly ? t.label : undefined}
            data-tooltip-side=${iconOnly ? 'bottom' : undefined}
            tabindex=${selected ? 0 : -1}
            onClick=${() => onChange?.(t.id)}
          >
            ${t.icon && html`<${Icon} name=${t.icon} />`}
            ${!iconOnly && html`<span class="tab-label">${t.label}</span>`}
            ${t.badge != null && html`<span class="tab-badge tnum">${t.badge}</span>`}
            ${t.dot && html`<span class="tab-dot status-dot status-dot--agent is-live" aria-hidden="true" />`}
          </button>
        `;
      })}
    </div>
  `;
}
