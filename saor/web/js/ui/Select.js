// <Select> — styled native <select> (keeps native keyboard + a11y behaviour).
import { html } from '../lib/html.js';
import { Icon } from './Icon.js';

/**
 * @param {object} p
 * @param {string} p.value
 * @param {(v:string)=>void} p.onChange
 * @param {({value:string,label:string,disabled?:boolean}|{group:string,options:object[]})[]} p.options
 * @param {'sm'|'md'} [p.size='sm']
 * @param {'default'|'ghost'} [p.variant='default']  ghost = borderless (toolbars)
 * Other props (aria-label, id, disabled) pass through.
 */
export function Select({ value, onChange, options, size = 'sm', variant = 'default', class: cls = '', ...rest }) {
  const opt = (o) => html`<option key=${o.value} value=${o.value} disabled=${o.disabled}>${o.label}</option>`;
  return html`
    <div class=${`select select--${size} select--${variant} ${cls}`}>
      <select class="select-input" value=${value} onChange=${(e) => onChange?.(e.currentTarget.value)} ...${rest}>
        ${options.map((o) => (o.group
          ? html`<optgroup key=${o.group} label=${o.group}>${o.options.map(opt)}</optgroup>`
          : opt(o)))}
      </select>
      <${Icon} name="chevron-down" size="sm" class="select-chevron" />
    </div>
  `;
}
