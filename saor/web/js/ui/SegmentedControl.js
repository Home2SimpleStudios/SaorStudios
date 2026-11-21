// <SegmentedControl> — one-of-N choice rendered as joined buttons (radiogroup).
import { html } from '../lib/html.js';
import { Icon } from './Icon.js';

/**
 * @param {object} p
 * @param {{value:string, label?:string, icon?:string, ariaLabel?:string}[]} p.options
 *        icon-only options must give ariaLabel (also used as tooltip)
 * @param {string} p.value
 * @param {(value:string)=>void} p.onChange
 * @param {'sm'|'md'} [p.size='sm']
 * @param {boolean} [p.block]  stretch to full width, equal segments
 * @param {string} [p['aria-label']]
 */
export function SegmentedControl({ options, value, onChange, size = 'sm', block = false, class: cls = '', ...rest }) {
  const onKeyDown = (e) => {
    const i = options.findIndex((o) => o.value === value);
    let next = -1;
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') next = (i + 1) % options.length;
    if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') next = (i - 1 + options.length) % options.length;
    if (next < 0) return;
    e.preventDefault();
    onChange?.(options[next].value);
    e.currentTarget.querySelectorAll('[role="radio"]')[next]?.focus();
  };
  return html`
    <div
      role="radiogroup"
      class=${`segmented segmented--${size} ${block ? 'segmented--block' : ''} ${cls}`}
      onKeyDown=${onKeyDown}
      ...${rest}
    >
      ${options.map((o) => {
        const selected = o.value === value;
        const iconOnly = o.icon && !o.label;
        return html`
          <button
            key=${o.value}
            type="button"
            role="radio"
            class="segmented-item"
            aria-checked=${selected ? 'true' : 'false'}
            aria-label=${o.ariaLabel}
            data-tooltip=${iconOnly ? o.ariaLabel : undefined}
            tabindex=${selected ? 0 : -1}
            onClick=${() => onChange?.(o.value)}
          >
            ${o.icon && html`<${Icon} name=${o.icon} />`}
            ${o.label && html`<span>${o.label}</span>`}
          </button>
        `;
      })}
    </div>
  `;
}
