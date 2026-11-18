// One selected clip: header (type chip, editable name, source info), lock
// banner, and the sections that apply to the clip's type.

import { html, useState } from '../../lib/html.js';
import { useStore } from '../../core/hooks.js';
import { shortDuration } from '../../core/format.js';
import { selectAsset, selectProject, selectTrackOfClip } from '../../core/store.js';
import { Button, Icon, MenuButton, TextField } from '../../ui/index.js';
import { applies } from './fields.js';
import { LockedContext, send, updateClip } from './bind.js';
import { TransformSection } from './TransformSection.js';
import { CropSection } from './CropSection.js';
import { TimingSection } from './TimingSection.js';
import { AudioSection } from './AudioSection.js';
import { EffectsSection } from './EffectsSection.js';
import { TextSection } from './TextSection.js';
import { ShapeSection } from './ShapeSection.js';
import { TransitionsSection } from './TransitionsSection.js';
import { AnimationSection } from './AnimationSection.js';

export const TYPE_ICON = { video: 'video', audio: 'audio', image: 'image', text: 'text', shape: 'shape' };
const TYPE_LABEL = { video: 'Video', audio: 'Audio', image: 'Image', text: 'Text', shape: 'Shape' };

function assetInfo(asset) {
  if (!asset) return null;
  const parts = [asset.name];
  if (asset.width && asset.height) parts.push(`${asset.width}×${asset.height}`);
  if (asset.duration) parts.push(shortDuration(asset.duration));
  return parts.join(' · ');
}

function ClipHeader({ clip, asset, locked }) {
  const [name, setName] = useState(null); // typing draft; the server value otherwise
  const commitName = (v) => {
    setName(null);
    if (v.trim() && v !== clip.name) updateClip(clip.id, { name: v.trim() });
  };
  return html`
    <div class="panel-header inspector-header">
      <span class=${`clip-type-chip clip-type-chip--${clip.type}`} aria-hidden="true"><${Icon} name=${TYPE_ICON[clip.type]} size="sm" /></span>
      <div class="inspector-heading">
        <${TextField} class="inspector-name" value=${name ?? clip.name} aria-label="Clip name" readOnly=${locked}
          onInput=${setName} onCommit=${commitName} />
        <span class="panel-subtitle" title=${assetInfo(asset) ?? ''}>${TYPE_LABEL[clip.type]}${asset ? ` · ${assetInfo(asset)}` : ''}</span>
      </div>
      <div class="panel-header-actions">
        <${MenuButton} label="Clip actions" items=${[
          { label: 'Duplicate', icon: 'copy', disabled: locked, onSelect: () => send({ name: 'duplicate_clips', params: { clipIds: [clip.id] } }) },
          { separator: true },
          { label: 'Delete clip', icon: 'trash', danger: true, disabled: locked, onSelect: () => send({ name: 'remove_clips', params: { clipIds: [clip.id] } }) },
        ]} />
      </div>
    </div>
  `;
}

export function ClipInspector({ clip }) {
  const project = useStore(selectProject);
  const track = useStore((s) => selectTrackOfClip(s, clip.id));
  const asset = useStore((s) => (clip.assetId ? selectAsset(s, clip.assetId) : null));
  const locked = !!track?.locked;
  const has = (field) => applies(clip.type, field);
  const props = { clip, project, asset };
  return html`
    <${ClipHeader} key=${clip.id} clip=${clip} asset=${asset} locked=${locked} />
    <div class="panel-body inspector-body">
      ${locked && html`
        <div class="inspector-locked" role="status">
          <${Icon} name="lock" size="sm" />
          <span>Track “${track.name}” is locked.</span>
          <${Button} size="sm" variant="ghost" icon="unlock"
            onClick=${() => send({ name: 'update_track', params: { trackId: track.id, patch: { locked: false } } })}>Unlock</${Button}>
        </div>
      `}
      <${LockedContext.Provider} value=${locked}>
        <div class="inspector-sections" key=${clip.id}>
          ${has('text') && html`<${TextSection} ...${props} />`}
          ${has('shape') && html`<${ShapeSection} ...${props} />`}
          ${has('x') && html`<${TransformSection} ...${props} />`}
          ${has('crop') && html`<${CropSection} ...${props} />`}
          <${TimingSection} ...${props} />
          ${has('volume') && html`<${AudioSection} ...${props} />`}
          ${has('effects') && html`<${EffectsSection} ...${props} />`}
          ${has('transitionIn') && html`<${TransitionsSection} ...${props} />`}
          ${has('keyframes') && html`<${AnimationSection} ...${props} />`}
        </div>
      </${LockedContext.Provider}>
    </div>
  `;
}
