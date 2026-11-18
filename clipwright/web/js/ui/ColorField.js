// <ColorField> — swatch (opens the native picker) + hex text input.
import { html, useState } from '../lib/html.js';

const HEX = /^#?([0-9a-f]{6}|[0-9a-f]{3})$/i;
const normalize = (s) => {
  const m = HEX.exec(s.trim());
  if (!m) return null;
  let hex = m[1].toLowerCase();
  if (hex.length === 3) hex = hex.split('').map((c) => c + c).join('');
  return `#${hex}`;
};

/**
 * @param {object} p
 * @param {string} p.value          '#rrggbb'
 * @param {(v:string)=>void} [p.onInput]   while picking
 * @param {(v:string)=>void} [p.onCommit]  picker closed / hex entered
 * @param {string} p['aria-label']
 * @param {boolean} [p.disabled]
 */
export function ColorField({ value, onInput, onCommit, disabled, class: cls = '', ...rest }) {
  const [draft, setDraft] = useState(null);
  const label = rest['aria-label'] || 'Colour';
  const commitDraft = () => {
    if (draft == null) return;
    const v = normalize(draft);
    setDraft(null);
    if (v && v !== value) { onInput?.(v); onCommit?.(v); }
  };
  return html`
    <div class=${`color-field ${disabled ? 'is-disabled' : ''} ${cls}`}>
      <label class="color-field-swatch" style=${{ '--swatch': value }}>
        <input
          type="color"
          class="color-field-native"
          value=${value}
          disabled=${disabled}
          aria-label=${`${label} picker`}
          onInput=${(e) => onInput?.(e.currentTarget.value)}
          onChange=${(e) => onCommit?.(e.currentTarget.value)}
        />
      </label>
      <input
        class="color-field-hex tnum"
        type="text"
        spellcheck="false"
        maxlength="7"
        aria-label=${label}
        disabled=${disabled}
        value=${draft ?? value.replace('#', '').toUpperCase()}
        onInput=${(e) => setDraft(e.currentTarget.value)}
        onKeyDown=${(e) => { if (e.key === 'Enter') commitDraft(); if (e.key === 'Escape') setDraft(null); }}
        onBlur=${commitDraft}
      />
    </div>
  `;
}
