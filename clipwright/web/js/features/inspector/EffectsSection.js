// Effects: brightness, contrast, saturation (shown as %) and blur (px).

import { html } from '../../lib/html.js';
import { IconButton } from '../../ui/index.js';
import { EFFECTS_NONE } from './fields.js';
import { updateClip } from './bind.js';
import { ClipSection, PropRow } from './controls.js';

const PATHS = ['effects.brightness', 'effects.contrast', 'effects.saturation', 'effects.blur'];

export function EffectsSection({ clip }) {
  const changed = Object.keys(EFFECTS_NONE).filter((k) => clip.effects[k] !== EFFECTS_NONE[k]).length;
  return html`
    <${ClipSection} title="Effects" defaultOpen=${false} summary=${changed ? `${changed} adjusted` : 'None'}
      actions=${html`<${IconButton} icon="rotate" label="Reset effects" disabled=${!changed}
        onClick=${() => updateClip(clip.id, { effects: EFFECTS_NONE })} />`}>
      ${PATHS.map((path) => html`<${PropRow} key=${path} clip=${clip} path=${path} />`)}
    </${ClipSection}>
  `;
}
