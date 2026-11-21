// <TextField>, <TextArea>, <Field> (label + control row).
import { html, useRef } from '../lib/html.js';
import { Icon } from './Icon.js';

/**
 * Single-line text input. Controlled: pass value + onInput.
 * @param {object} p
 * @param {string} p.value
 * @param {(v:string)=>void} [p.onInput]   every keystroke
 * @param {(v:string)=>void} [p.onCommit]  Enter or blur
 * @param {string} [p.icon]       leading icon (e.g. "search")
 * @param {*} [p.suffix]          trailing content (text, Kbd, IconButton)
 * @param {'sm'|'md'} [p.size='sm']
 * @param {boolean} [p.invalid]
 * Other props (placeholder, aria-label, id, readOnly) pass through to <input>.
 */
export function TextField({
  value, onInput, onCommit, icon, suffix, size = 'sm', invalid = false, class: cls = '', type = 'text', ...rest
}) {
  // Enter followed by blur must not commit twice.
  const committed = useRef(value);
  const commit = (v) => { if (v !== committed.current) { committed.current = v; onCommit?.(v); } };
  return html`
    <div class=${`text-field text-field--${size} ${invalid ? 'is-invalid' : ''} ${cls}`}>
      ${icon && html`<${Icon} name=${icon} class="text-field-icon" />`}
      <input
        class="text-field-input"
        type=${type}
        value=${value}
        aria-invalid=${invalid ? 'true' : undefined}
        onInput=${(e) => onInput?.(e.currentTarget.value)}
        onFocus=${() => { committed.current = value; }}
        onKeyDown=${(e) => { if (e.key === 'Enter') commit(e.currentTarget.value); }}
        onBlur=${(e) => commit(e.currentTarget.value)}
        ...${rest}
      />
      ${suffix && html`<span class="text-field-suffix">${suffix}</span>`}
    </div>
  `;
}

/**
 * Multi-line text. Same props as TextField (minus icon/suffix) plus rows.
 * onCommit fires on blur or Ctrl/Cmd+Enter.
 */
export function TextArea({ value, onInput, onCommit, rows = 3, class: cls = '', ...rest }) {
  return html`
    <textarea
      class=${`text-area ${cls}`}
      rows=${rows}
      value=${value}
      onInput=${(e) => onInput?.(e.currentTarget.value)}
      onKeyDown=${(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) onCommit?.(e.currentTarget.value); }}
      onBlur=${(e) => onCommit?.(e.currentTarget.value)}
      ...${rest}
    />
  `;
}

/**
 * Labelled form row: label on the left (inline) or above (stacked).
 * @param {object} p
 * @param {string} p.label
 * @param {string} [p.htmlFor]   id of the control
 * @param {string} [p.hint]      helper text under the control
 * @param {'inline'|'stacked'} [p.layout='inline']
 * @param {*} [p.trailing]       right-aligned extra (e.g. keyframe toggle)
 */
export function Field({ label, htmlFor, hint, layout = 'inline', trailing, children, class: cls = '' }) {
  return html`
    <div class=${`field field--${layout} ${cls}`}>
      <label class="field-label" for=${htmlFor}>${label}</label>
      <div class="field-control">${children}</div>
      ${trailing && html`<div class="field-trailing">${trailing}</div>`}
      ${hint && html`<div class="field-hint">${hint}</div>`}
    </div>
  `;
}
