// Crop: fractions hidden at each edge, shown as %; opposite edges keep at least 1% visible.

import { html } from '../../lib/html.js';
import { IconButton } from '../../ui/index.js';
import { CROP_NONE } from './fields.js';
import { updateClip } from './bind.js';
import { ClipSection, PropNumber } from './controls.js';

const EDGES = ['crop.left', 'crop.top', 'crop.right', 'crop.bottom'];
const pct = (v) => `${Math.round(v * 100)}`;

export function CropSection({ clip }) {
  const { left, top, right, bottom } = clip.crop;
  const cropped = left || top || right || bottom;
  return html`
    <${ClipSection} title="Crop" defaultOpen=${false}
      summary=${cropped ? `${pct(left)} · ${pct(top)} · ${pct(right)} · ${pct(bottom)} %` : 'None'}
      actions=${html`<${IconButton} icon="rotate" label="Reset crop" disabled=${!cropped}
        onClick=${() => updateClip(clip.id, { crop: CROP_NONE })} />`}>
      <div class="prop-grid">
        ${EDGES.map((path) => html`<${PropNumber} key=${path} clip=${clip} path=${path} aria-label=${`Crop ${path.slice(5)}`} />`)}
      </div>
    </${ClipSection}>
  `;
}
