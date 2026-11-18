// Inline rename field for track names and marker labels.
import { html } from '../../lib/html.js';

/** Inline name editor: Enter or blur commits, Escape cancels (element-level keys only). */
export function RenameInput({ value, onDone, class: cls = 'track-name-input', label = 'Track name' }) {
  return html`
    <input
      class=${cls}
      aria-label=${label}
      value=${value}
      maxLength=${200}
      ref=${(el) => { if (el && !el.dataset.focused) { el.dataset.focused = '1'; el.focus(); el.select(); } }}
      onKeyDown=${(e) => {
        e.stopPropagation();
        if (e.key === 'Enter') e.currentTarget.blur();
        if (e.key === 'Escape') { e.currentTarget.dataset.cancel = '1'; e.currentTarget.blur(); }
      }}
      onBlur=${(e) => onDone(e.currentTarget.dataset.cancel ? null : e.currentTarget.value.trim())}
      onPointerDown=${(e) => e.stopPropagation()}
    />
  `;
}
