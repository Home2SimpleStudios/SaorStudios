// Text clips: content, font, size, colour, alignment, wrapping and the
// nullable background / stroke / shadow groups (enable = complete default
// object, disable = null; ARCHITECTURE 4.8).

import { html } from '../../lib/html.js';
import { useStore } from '../../core/hooks.js';
import { clearDrafts, setDraft } from '../../core/store.js';
import { Field, SegmentedControl, Select, Switch, TextArea } from '../../ui/index.js';
import { fontFamilies, fontWeights, nearestWeight, weightLabel } from './values.js';
import { serverClip, updateClip } from './bind.js';
import { ClipColor, ClipSection, NullableGroup, PropNumber, PropRow } from './controls.js';

const ALIGN_OPTIONS = [
  { value: 'left', icon: 'align-left', ariaLabel: 'Align left' },
  { value: 'center', icon: 'align-center', ariaLabel: 'Align centre' },
  { value: 'right', icon: 'align-right', ariaLabel: 'Align right' },
];

// Starting wrap width when wrapping is switched on: the project width minus margins.
const defaultBoxWidth = (project) => Math.round(project.width * 0.8);

export function TextSection({ clip, project }) {
  const fonts = useStore((s) => s.fonts);
  const t = clip.text;
  const set = (patch) => updateClip(clip.id, { text: patch });
  // TextArea commits on every blur: only send when the text really changed.
  const commitContent = (content) => (serverClip(clip.id)?.text.content === content ? clearDrafts([clip.id]) : set({ content }));
  const families = fontFamilies(fonts, t.fontFamily).map((f) => ({ value: f, label: f }));
  const weights = fontWeights(fonts, t.fontFamily, t.fontWeight).map((w) => ({ value: String(w), label: weightLabel(w) }));
  return html`
    <${ClipSection} title="Text" summary=${`${t.fontFamily} · ${t.fontSize}px`}>
      <${TextArea} class="text-content" value=${t.content} rows=${2} aria-label="Text content"
        onInput=${(content) => setDraft(clip.id, { text: { content } })}
        onCommit=${commitContent} />
      <${Field} label="Font">
        <${Select} value=${t.fontFamily} options=${families} aria-label="Font family"
          onChange=${(fontFamily) => set({ fontFamily, fontWeight: nearestWeight(fonts, fontFamily, t.fontWeight) })} />
      </${Field}>
      <${Field} label="Weight">
        <${Select} value=${String(t.fontWeight)} options=${weights} aria-label="Font weight"
          onChange=${(w) => set({ fontWeight: Number(w) })} />
      </${Field}>
      <${Field} label="Italic">
        <${Switch} checked=${t.italic} aria-label="Italic" onChange=${(italic) => set({ italic })} />
      </${Field}>
      <${PropRow} clip=${clip} path="text.fontSize" />
      <${Field} label="Colour"><${ClipColor} clip=${clip} path="text.color" label="Text colour" /></${Field}>
      <${Field} label="Align">
        <${SegmentedControl} block value=${t.align} options=${ALIGN_OPTIONS} aria-label="Text alignment"
          onChange=${(align) => set({ align })} />
      </${Field}>
      <${PropRow} clip=${clip} path="text.lineHeight" />
      <${Field} label="Wrap">
        <${Switch} checked=${t.boxWidth != null} aria-label="Wrap text at a fixed width"
          onChange=${(on) => set({ boxWidth: on ? defaultBoxWidth(project) : null })} />
        ${t.boxWidth == null
          ? html`<span class="prop-readout">Auto width</span>`
          : html`<${PropNumber} clip=${clip} path="text.boxWidth" aria-label="Wrap width" />`}
      </${Field}>
      <${NullableGroup} clip=${clip} path="text.background" label="Box">
        <${Field} label="Colour"><${ClipColor} clip=${clip} path="text.background.color" label="Box colour" /></${Field}>
        <div class="prop-grid">
          <${PropNumber} clip=${clip} path="text.background.padding" label="Pad" aria-label="Box padding" />
          <${PropNumber} clip=${clip} path="text.background.radius" label="R" aria-label="Box corner radius" />
        </div>
      </${NullableGroup}>
      <${NullableGroup} clip=${clip} path="text.stroke" label="Outline">
        <${Field} label="Colour"><${ClipColor} clip=${clip} path="text.stroke.color" label="Outline colour" /></${Field}>
        <${PropRow} clip=${clip} path="text.stroke.width" />
      </${NullableGroup}>
      <${NullableGroup} clip=${clip} path="text.shadow" label="Shadow">
        <${Field} label="Colour"><${ClipColor} clip=${clip} path="text.shadow.color" label="Shadow colour" /></${Field}>
        <div class="prop-grid">
          <${PropNumber} clip=${clip} path="text.shadow.offsetX" aria-label="Shadow offset X" />
          <${PropNumber} clip=${clip} path="text.shadow.offsetY" aria-label="Shadow offset Y" />
        </div>
        <${PropRow} clip=${clip} path="text.shadow.blur" />
      </${NullableGroup}>
    </${ClipSection}>
  `;
}
