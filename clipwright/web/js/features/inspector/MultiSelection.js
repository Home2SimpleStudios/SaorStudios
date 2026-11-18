// Several clips selected: a few unambiguous bulk edits, each sent as ONE
// batch (one undo step). Fields show the common value, or the first clip's
// value marked "mixed". Clips on locked tracks are skipped.

import { html } from '../../lib/html.js';
import { useStore } from '../../core/hooks.js';
import { clipPropCommands, draftClipProps } from '../../core/edits.js';
import { selectProject } from '../../core/store.js';
import { Button, Field, Icon, NumberField, Select, Slider, Switch, toast } from '../../ui/index.js';
import { applies, toDisplay, fromDisplay, numberProps } from './fields.js';
import { bulkTargets, bulkTransitionBatch, commonValue } from './commands.js';
import { send, sendAll, serverClip } from './bind.js';
import { TRANSITION_OPTIONS } from './TransitionsSection.js';
import { TYPE_ICON } from './ClipInspector.js';

function lockedClipIds(project) {
  return new Set(project.tracks.filter((t) => t.locked).flatMap((t) => t.clips.map((c) => c.id)));
}

/** Set `path` on every applicable unlocked clip as one undo step (keyframed props → keyframe at the playhead). */
function bulkSet(clips, path, value, locked) {
  const { targets, skipped } = bulkTargets(clips, path, locked);
  if (skipped) toast(`${skipped} clip${skipped > 1 ? 's' : ''} on locked tracks left unchanged.`, { kind: 'warning' });
  const commands = targets.flatMap((c) => clipPropCommands(serverClip(c.id), { [path]: value }));
  return sendAll(commands, clips.map((c) => c.id));
}

/** Slider + number for one numeric field across the selection. */
function BulkNumber({ clips, path, label, locked }) {
  const targets = clips.filter((c) => applies(c.type, path));
  const common = commonValue(targets, (c) => c[path]);
  const { min, max, step, precision, unit, slider } = numberProps(path, null);
  const value = toDisplay(path, common ?? targets[0][path]);
  const draft = (v) => {
    for (const c of targets) if (!locked.has(c.id)) draftClipProps(serverClip(c.id), { [path]: fromDisplay(path, v) });
  };
  const commit = (v) => bulkSet(targets, path, fromDisplay(path, v), locked);
  return html`
    <${Field} label=${label} hint=${common === undefined ? 'Mixed values' : undefined}>
      <div class="prop-slider">
        <${Slider} value=${value} min=${slider.min} max=${slider.max} step=${step} onInput=${draft} onCommit=${commit} aria-label=${label} />
        <${NumberField} value=${value} min=${min} max=${max} step=${step} precision=${precision} unit=${unit}
          onInput=${draft} onCommit=${commit} aria-label=${label} />
      </div>
    </${Field}>
  `;
}

export function MultiSelection({ clips }) {
  const project = useStore(selectProject);
  const locked = lockedClipIds(project);
  const ids = clips.map((c) => c.id);
  const visual = clips.filter((c) => applies(c.type, 'opacity'));
  const audible = clips.filter((c) => applies(c.type, 'volume'));
  const types = [...new Set(clips.map((c) => c.type))];
  const allMuted = audible.length > 0 && audible.every((c) => c.muted);
  const unlockedIds = ids.filter((id) => !locked.has(id));
  const setTransition = (which, type) => send(bulkTransitionBatch(visual, which, type, 0.5, locked));
  return html`
    <div class="panel-header inspector-header">
      <span class="clip-type-chip" aria-hidden="true"><${Icon} name="layers" size="sm" /></span>
      <div class="inspector-heading">
        <span class="panel-title">${clips.length} clips selected</span>
        <span class="panel-subtitle">${types.map((t) => t[0].toUpperCase() + t.slice(1)).join(', ')}</span>
      </div>
      <div class="panel-header-actions">
        ${types.map((t) => html`<span key=${t} class=${`clip-type-chip clip-type-chip--${t}`} aria-hidden="true"><${Icon} name=${TYPE_ICON[t]} size="sm" /></span>`)}
      </div>
    </div>
    <div class="panel-body inspector-body">
      <div class="inspector-sections inspector-bulk">
        ${locked.size > 0 && ids.some((id) => locked.has(id)) && html`
          <div class="inspector-locked" role="status"><${Icon} name="lock" size="sm" /><span>Clips on locked tracks are skipped.</span></div>
        `}
        ${visual.length > 0 && html`
          <${BulkNumber} clips=${visual} path="opacity" label="Opacity" locked=${locked} />
          <${Field} label="In">
            <${Select} value=${commonValue(visual, (c) => c.transitionIn?.type ?? 'none') ?? ''} aria-label="Transition in for all"
              options=${[{ value: '', label: 'Mixed', disabled: true }, ...TRANSITION_OPTIONS]} onChange=${(t) => setTransition('in', t)} />
          </${Field}>
          <${Field} label="Out">
            <${Select} value=${commonValue(visual, (c) => c.transitionOut?.type ?? 'none') ?? ''} aria-label="Transition out for all"
              options=${[{ value: '', label: 'Mixed', disabled: true }, ...TRANSITION_OPTIONS]} onChange=${(t) => setTransition('out', t)} />
          </${Field}>
        `}
        ${audible.length > 0 && html`
          <${BulkNumber} clips=${audible} path="volume" label="Volume" locked=${locked} />
          <${Field} label="Mute">
            <${Switch} checked=${allMuted} aria-label="Mute all selected clips"
              onChange=${(muted) => bulkSet(audible, 'muted', muted, locked)} />
          </${Field}>
        `}
        <div class="prop-actions">
          <${Button} size="sm" variant="danger" icon="trash" disabled=${!unlockedIds.length}
            onClick=${() => send({ name: 'remove_clips', params: { clipIds: unlockedIds } })}>
            Delete ${unlockedIds.length} clips
          </${Button}>
        </div>
      </div>
    </div>
  `;
}
