// Audio (video/audio clips): volume 0–200 %, mute, linear fades.

import { html } from '../../lib/html.js';
import { Field, Switch } from '../../ui/index.js';
import { updateClip } from './bind.js';
import { ClipSection, PropRow } from './controls.js';

export function AudioSection({ clip }) {
  return html`
    <${ClipSection} title="Audio" defaultOpen=${clip.type === 'audio'}
      summary=${clip.muted ? 'Muted' : `${Math.round(clip.volume * 100)}%`}>
      <${PropRow} clip=${clip} path="volume" />
      <${Field} label="Mute">
        <${Switch} checked=${clip.muted} aria-label="Mute clip"
          onChange=${(muted) => updateClip(clip.id, { muted })} />
      </${Field}>
      <${PropRow} clip=${clip} path="audioFadeIn" />
      <${PropRow} clip=${clip} path="audioFadeOut" />
    </${ClipSection}>
  `;
}
