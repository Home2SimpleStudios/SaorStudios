// Timing: start (move_clip), duration (trim_clip end), source in-point
// (update_clip trimStart) and speed (set_clip_speed) for media clips.

import { html, useState } from '../../lib/html.js';
import { timecode } from '../../core/format.js';
import { setDraft } from '../../core/store.js';
import { clipEnd } from '../../core/timing.js';
import { Field, Select, Switch } from '../../ui/index.js';
import { SPEED_PRESETS, applies } from './fields.js';
import { sourceRange, speedDraft } from './commands.js';
import { send } from './bind.js';
import { ClipSection, PropRow } from './controls.js';

const secs = (v) => `${v.toFixed(2)} s`;

function SpeedRows({ clip }) {
  const [keepDuration, setKeepDuration] = useState(false);
  const setSpeed = (speed, opts) => send({ name: 'set_clip_speed', params: { clipId: clip.id, speed, keepDuration } }, [clip.id], opts);
  const preset = SPEED_PRESETS.includes(clip.speed) ? String(clip.speed) : '';
  return html`
    <${PropRow} clip=${clip} path="speed"
      onDraft=${(v) => setDraft(clip.id, speedDraft(clip, v, keepDuration))} onSend=${setSpeed} />
    <${Field} label="Presets">
      <${Select} value=${preset} aria-label="Speed preset" onChange=${(v) => v && setSpeed(Number(v))}
        options=${[{ value: '', label: 'Custom', disabled: true }, ...SPEED_PRESETS.map((s) => ({ value: String(s), label: `${s}×` }))]} />
    </${Field}>
    <${Field} label="Keep length">
      <${Switch} checked=${keepDuration} onChange=${setKeepDuration} aria-label="Keep clip duration when changing speed" />
    </${Field}>
  `;
}

export function TimingSection({ clip, project, asset }) {
  const media = applies(clip.type, 'speed');
  const [srcIn, srcOut] = sourceRange(clip);
  return html`
    <${ClipSection} title="Timing" summary=${`${secs(clip.duration)}${media ? ` · ${clip.speed}×` : ''}`}>
      <${PropRow} clip=${clip} path="start"
        onSend=${(start, opts) => send({ name: 'move_clip', params: { clipId: clip.id, start } }, [clip.id], opts)} />
      <${PropRow} clip=${clip} path="duration"
        onSend=${(d, opts) => send({ name: 'trim_clip', params: { clipId: clip.id, end: clip.start + d } }, [clip.id], opts)} />
      <${Field} label="End"><span class="prop-readout timecode">${timecode(clipEnd(clip), project.fps)}</span></${Field}>
      ${media && html`
        <${PropRow} clip=${clip} path="trimStart" />
        <${Field} label="Source">
          <span class="prop-readout tnum">${secs(srcIn)} → ${secs(srcOut)}${asset?.duration ? ` of ${secs(asset.duration)}` : ''}</span>
        </${Field}>
        <${SpeedRows} clip=${clip} />
      `}
    </${ClipSection}>
  `;
}
