// Keyboard shortcuts sheet, generated from the keymap table (js/shortcuts.js).
import { html } from '../../lib/html.js';
import { Dialog, Kbd } from '../../ui/index.js';
import { comboKeys, IS_MAC } from '../../core/keys.js';
import { KEYMAP } from '../../shortcuts.js';

const groups = () => [...new Set(KEYMAP.map((e) => e.group))]
  .map((title) => ({ title, entries: KEYMAP.filter((e) => e.group === title) }));

export function ShortcutsDialog({ onClose }) {
  return html`
    <${Dialog} open onClose=${onClose} title="Keyboard shortcuts" icon="keyboard" size="lg"
      description="Shortcuts work whenever focus is not in a text field.">
      <div class="shortcut-groups">
        ${groups().map((g) => html`
          <section key=${g.title} class="shortcut-group">
            <h3 class="eyebrow">${g.title}</h3>
            <dl>
              ${g.entries.map((e) => html`
                <div key=${e.label} class="shortcut-row">
                  <dt>${e.label}</dt>
                  <dd>${(e.sheet ?? e.combos.map((c) => comboKeys(c, IS_MAC))).map((keys, i) => html`
                    ${i > 0 && html`<span class="shortcut-or">/</span>`}<${Kbd} keys=${keys} />
                  `)}</dd>
                </div>
              `)}
            </dl>
          </section>
        `)}
      </div>
    </${Dialog}>
  `;
}
