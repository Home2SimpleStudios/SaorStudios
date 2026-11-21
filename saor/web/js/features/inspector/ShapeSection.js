// Shape clips: kind, size, fill (nullable), stroke colour (nullable) and width, rect corner radius.

import { html } from '../../lib/html.js';
import { Field, SegmentedControl, Switch } from '../../ui/index.js';
import { updateClip } from './bind.js';
import { ClipColor, ClipSection, PropNumber, PropRow } from './controls.js';

const KIND_OPTIONS = [
  { value: 'rect', icon: 'rect', ariaLabel: 'Rectangle' },
  { value: 'ellipse', icon: 'ellipse', ariaLabel: 'Ellipse' },
  { value: 'line', icon: 'line', ariaLabel: 'Line' },
  { value: 'arrow', icon: 'arrow', ariaLabel: 'Arrow' },
];

/** Switch for a nullable colour ("none" when off) + the colour while on. */
function OptionalColor({ clip, field, label, fallback }) {
  const value = clip.shape[field];
  // An outline of width 0 draws nothing, so switching the stroke on also gives it a width.
  const enable = field === 'stroke' && !clip.shape.strokeWidth ? { stroke: fallback, strokeWidth: 4 } : { [field]: fallback };
  return html`
    <${Field} label=${label}>
      <${Switch} checked=${value != null} aria-label=${`${label} on`}
        onChange=${(on) => updateClip(clip.id, { shape: on ? enable : { [field]: null } })} />
      ${value == null && html`<span class="prop-readout">None</span>`}
    </${Field}>
    ${value != null && html`<${Field} label=""><${ClipColor} clip=${clip} path=${`shape.${field}`} label=${`${label} colour`} /></${Field}>`}
  `;
}

export function ShapeSection({ clip }) {
  const s = clip.shape;
  const closed = s.kind === 'rect' || s.kind === 'ellipse';
  return html`
    <${ClipSection} title="Shape" summary=${`${s.kind} · ${Math.round(s.width)} × ${Math.round(s.height)}`}>
      <${Field} label="Kind">
        <${SegmentedControl} block value=${s.kind} options=${KIND_OPTIONS} aria-label="Shape kind"
          onChange=${(kind) => updateClip(clip.id, { shape: { kind } })} />
      </${Field}>
      <div class="prop-grid">
        <${PropNumber} clip=${clip} path="shape.width" aria-label="Shape width" />
        <${PropNumber} clip=${clip} path="shape.height" aria-label="Shape height" />
      </div>
      ${closed && html`<${OptionalColor} clip=${clip} field="fill" label="Fill" fallback="#ffffff" />`}
      <${OptionalColor} clip=${clip} field="stroke" label=${closed ? 'Outline' : 'Colour'} fallback="#ffffff" />
      <${PropRow} clip=${clip} path="shape.strokeWidth" label=${closed ? 'Outline' : 'Thickness'} />
      ${s.kind === 'rect' && html`<${PropRow} clip=${clip} path="shape.radius" />`}
    </${ClipSection}>
  `;
}
