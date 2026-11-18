// <Switch> on/off toggle and <Checkbox>.
import { html, useEffect, useRef } from '../lib/html.js';
import { Icon } from './Icon.js';

/**
 * @param {object} p
 * @param {boolean} p.checked
 * @param {(next:boolean)=>void} p.onChange
 * @param {string} [p.label]  visible label (rendered to the left); else pass aria-label
 * @param {boolean} [p.disabled]
 */
export function Switch({ checked, onChange, label, disabled, class: cls = '', ...rest }) {
  const control = html`
    <button
      type="button"
      role="switch"
      class="switch"
      aria-checked=${checked ? 'true' : 'false'}
      disabled=${disabled}
      onClick=${() => onChange?.(!checked)}
      ...${label ? {} : rest}
    ><span class="switch-thumb" /></button>
  `;
  if (!label) return control;
  return html`<label class=${`switch-field ${cls}`}><span class="switch-label">${label}</span>${control}</label>`;
}

/**
 * @param {object} p
 * @param {boolean} p.checked
 * @param {(next:boolean)=>void} p.onChange
 * @param {string} [p.label]
 * @param {boolean} [p.indeterminate]
 * @param {boolean} [p.disabled]
 */
export function Checkbox({ checked, onChange, label, indeterminate = false, disabled, class: cls = '', ...rest }) {
  const ref = useRef(null);
  useEffect(() => { if (ref.current) ref.current.indeterminate = indeterminate; }, [indeterminate]);
  return html`
    <label class=${`checkbox ${disabled ? 'is-disabled' : ''} ${cls}`}>
      <input
        ref=${ref}
        type="checkbox"
        class="checkbox-input"
        checked=${checked}
        disabled=${disabled}
        onChange=${(e) => onChange?.(e.currentTarget.checked)}
        ...${rest}
      />
      <span class="checkbox-box" aria-hidden="true">
        <${Icon} name=${indeterminate ? 'minus' : 'check'} size="sm" />
      </span>
      ${label && html`<span class="checkbox-label">${label}</span>`}
    </label>
  `;
}
