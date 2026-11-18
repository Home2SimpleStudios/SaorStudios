// Transitions: type and duration of the in and out edges → set_transition.

import { html } from '../../lib/html.js';
import { Field, Select } from '../../ui/index.js';
import { TRANSITION_TYPES } from './fields.js';
import { transitionCommand } from './commands.js';
import { send } from './bind.js';
import { ClipSection, PropRow } from './controls.js';

const LABELS = { none: 'None', fade: 'Fade', 'slide-left': 'Slide left', 'slide-right': 'Slide right', 'slide-up': 'Slide up', 'slide-down': 'Slide down', zoom: 'Zoom' };
export const TRANSITION_OPTIONS = ['none', ...TRANSITION_TYPES].map((value) => ({ value, label: LABELS[value] }));

function EdgeRow({ clip, which }) {
  const key = which === 'in' ? 'transitionIn' : 'transitionOut';
  const current = clip[key];
  const label = which === 'in' ? 'In' : 'Out';
  return html`
    <${Field} label=${label}>
      <${Select} value=${current?.type ?? 'none'} aria-label=${`Transition ${which}`}
        options=${TRANSITION_OPTIONS}
        onChange=${(type) => send(transitionCommand(clip, which, type, current?.duration ?? 0.5))} />
    </${Field}>
    ${current && html`
      <${PropRow} clip=${clip} path=${`${key}.duration`} label="Length" aria-label=${`Transition ${which} duration`}
        toPatch=${(duration) => ({ [key]: { ...current, duration } })}
        onSend=${(duration, opts) => send(transitionCommand(clip, which, current.type, duration), [clip.id], opts)} />
    `}
  `;
}

export function TransitionsSection({ clip }) {
  const name = (t) => (t ? LABELS[t.type] : 'None');
  return html`
    <${ClipSection} title="Transitions" defaultOpen=${false}
      summary=${`${name(clip.transitionIn)} · ${name(clip.transitionOut)}`}>
      <${EdgeRow} clip=${clip} which="in" />
      <${EdgeRow} clip=${clip} which="out" />
    </${ClipSection}>
  `;
}
