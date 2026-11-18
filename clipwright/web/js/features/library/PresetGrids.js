// Text / shape / transition presets: drag onto the timeline or stage, or click to add.
import { html, useState } from '../../lib/html.js';
import { Icon, NumberField, SegmentedControl, toast } from '../../ui/index.js';
import { command } from '../../core/api.js';
import { useStore } from '../../core/hooks.js';
import { selectSelectedClips, store } from '../../core/store.js';
import { addAtPlayhead, dragSource } from './drag.js';
import { SHAPE_PRESETS, TEXT_PRESETS, TRANSITION_PRESETS, transitionCommands } from './presets.js';

const FALLBACK_FRAME = { width: 1920, height: 1080 };

/** Text presets are placed relative to the frame, so build the payload at drag/click time. */
const textPayload = (preset) => () => ({ kind: 'text', params: preset.params(store.getState().project ?? FALLBACK_FRAME) });

function PresetCard({ name, payload, onActivate, title, children }) {
  return html`
    <button type="button" class="preset-card" title=${title} ...${dragSource(payload)} onClick=${onActivate}>
      ${children}
      <span class="preset-name">${name}</span>
    </button>
  `;
}

export function TextPresets() {
  return html`
    <div class="preset-grid preset-grid--wide">
      ${TEXT_PRESETS.map((p) => html`
        <${PresetCard} key=${p.id} name=${p.name} payload=${textPayload(p)} title="Click to add at the playhead, or drag onto the timeline"
          onActivate=${() => addAtPlayhead(textPayload(p)())}>
          <div class=${`preset-preview text-preview text-preview--${p.look}`}><span>${p.sample}</span></div>
        </${PresetCard}>
      `)}
    </div>
    <p class="library-hint">Click to add at the playhead, or drag onto the timeline or the stage. Edit the text in the inspector.</p>
  `;
}

export function ShapePresets() {
  return html`
    <div class="preset-grid">
      ${SHAPE_PRESETS.map((s) => {
        const payload = { kind: 'shape', params: s.params };
        return html`
          <${PresetCard} key=${s.id} name=${s.name} payload=${payload} title="Click to add at the playhead, or drag onto the timeline"
            onActivate=${() => addAtPlayhead(payload)}>
            <div class=${`preset-preview shape-preview ${s.look ? `shape-preview--${s.look}` : ''}`}>
              <${Icon} name=${s.icon} size="lg" />
            </div>
          </${PresetCard}>
        `;
      })}
    </div>
    <p class="library-hint">Click to add at the playhead, or drag onto the timeline or the stage.</p>
  `;
}

export function TransitionPresets() {
  const selected = useStore(selectSelectedClips);
  const [which, setWhich] = useState('in');
  const [duration, setDuration] = useState(0.5);

  const apply = async (type) => {
    const commands = transitionCommands(selected, which, type, duration);
    if (!commands.length) {
      toast('Select one or more visual clips first, or drag the transition onto a clip.', { kind: 'info' });
      return;
    }
    try {
      await command('batch', { commands });
    } catch (err) {
      toast(err.message, { kind: 'error' });
    }
  };

  return html`
    <div class="transition-options">
      <${SegmentedControl} aria-label="Apply to" block value=${which} onChange=${setWhich} options=${[
        { value: 'in', label: 'In' }, { value: 'out', label: 'Out' }, { value: 'both', label: 'Both' },
      ]} />
      <${NumberField} label="Duration" value=${duration} unit="s" min=${0.05} max=${60} step=${0.1} precision=${2}
        onCommit=${setDuration} aria-label="Transition duration" />
    </div>
    <div class="preset-grid">
      ${TRANSITION_PRESETS.map((t) => html`
        <${PresetCard} key=${t.type} name=${t.name} payload=${() => ({ kind: 'transition', type: t.type, duration })}
          title=${`Click to apply to the selected clips (${which}), or drag onto a clip`} onActivate=${() => apply(t.type)}>
          <div class=${`preset-preview transition-preview transition-preview--${t.look}`}>
            <span class="transition-a" /><span class="transition-b" />
          </div>
        </${PresetCard}>
      `)}
    </div>
    <p class="library-hint">
      ${selected.length
        ? `Click to apply to the ${selected.length} selected clip${selected.length === 1 ? '' : 's'}.`
        : 'Select clips and click a transition, or drag one onto a clip: the left half sets the in transition, the right half the out.'}
      ${' '}<button type="button" class="link-button" disabled=${!selected.length} onClick=${() => apply(null)}>Remove transitions</button>
    </p>
  `;
}
