// The one way to bind an inspector control to a clip property.
//
//   <${PropRow} clip=${clip} path="effects.blur" />        label + slider/number from FIELDS
//   <${PropNumber} clip=${clip} path="crop.left" />         bare number field (grids)
//   <${ClipColor} clip=${clip} path="text.color" label="Colour" />
//
// While scrubbing: setDraft (live in preview/timeline). On commit: ONE command
// (default update_clip; arrow-key step runs carry a coalesce key so they are
// one undo step), then clearDrafts. Options for fields that work differently:
// `value` (shown value), `toPatch` (draft + update_clip patch), `onDraft` /
// `onSend(value, opts)` (replace the draft / the command; onSend must clear
// its drafts and should pass `opts` on so step runs coalesce).
// On locked tracks ClipSection wraps everything in <fieldset disabled>, which
// disables the native controls; number fields also get `disabled` so their
// scrub labels stop too.

import { html, useContext, useState } from '../../lib/html.js';
import { setDraft } from '../../core/store.js';
import { ColorField, Field, Icon, NumberField, Section, Slider, Switch } from '../../ui/index.js';
import { FIELDS, clampField, fromDisplay, getPath, numberProps, patchAt, toDisplay } from './fields.js';
import { nullableGroupPatch } from './commands.js';
import { splitColor, joinColor } from './values.js';
import { LockedContext, stepOpts, updateClip } from './bind.js';

function useBinding({ clip, path, toPatch, onDraft, onSend, value }) {
  const locked = useContext(LockedContext);
  const props = numberProps(path, clip);
  const toModel = (v) => clampField(path, fromDisplay(path, v), clip);
  const patch = (v) => (toPatch ? toPatch(v) : patchAt(path, v));
  return {
    props,
    disabled: locked,
    value: toDisplay(path, value ?? getPath(clip, path)),
    onInput: (v) => (onDraft ? onDraft(toModel(v)) : setDraft(clip.id, patch(toModel(v)))),
    onCommit: (v, info) => {
      const m = toModel(v);
      const opts = stepOpts(path, clip.id, info);
      return onSend ? onSend(m, opts) : updateClip(clip.id, patch(m), opts);
    },
  };
}

/** Bare NumberField bound to a clip field; `label` (default: the table's) is the scrub handle. */
export function PropNumber({ clip, path, label, ...opts }) {
  const b = useBinding({ clip, path, ...opts });
  const { min, max, step, precision, unit } = b.props;
  return html`
    <${NumberField} label=${label ?? FIELDS[path].label} value=${b.value} min=${min} max=${max} step=${step}
      precision=${precision} unit=${unit} disabled=${b.disabled} onInput=${b.onInput} onCommit=${b.onCommit}
      aria-label=${opts['aria-label'] ?? FIELDS[path].label} />
  `;
}

/** Labelled row: slider + number when the table gives a slider range, else a scrubbable number. */
export function PropRow({ clip, path, label, trailing, ...opts }) {
  const b = useBinding({ clip, path, ...opts });
  const name = label ?? FIELDS[path].label;
  const ariaLabel = opts['aria-label'] ?? name;
  const { min, max, step, precision, unit, slider } = b.props;
  const number = html`
    <${NumberField} label=${slider ? undefined : html`<${Icon} name="grip" size="sm" />`} value=${b.value}
      min=${min} max=${max} step=${step} precision=${precision} unit=${unit} disabled=${b.disabled}
      onInput=${b.onInput} onCommit=${b.onCommit} aria-label=${ariaLabel} />
  `;
  return html`
    <${Field} label=${name} trailing=${trailing}>
      ${slider
        ? html`<div class="prop-slider">
            <${Slider} value=${b.value} min=${slider.min} max=${Math.min(max, slider.max)} step=${step}
              disabled=${b.disabled} onInput=${b.onInput} onCommit=${b.onCommit} aria-label=${ariaLabel} />
            ${number}
          </div>`
        : number}
    </${Field}>
  `;
}

/** Kit ColorField plus an alpha percentage, for '#rrggbbaa' values. */
export function AlphaColor({ value, onInput, onCommit, label, disabled }) {
  const { rgb, alpha } = splitColor(value);
  const pct = Math.round(alpha * 100);
  return html`
    <div class="alpha-color">
      <${ColorField} value=${rgb} disabled=${disabled} aria-label=${label}
        onInput=${(v) => onInput(joinColor(v, alpha))} onCommit=${(v) => onCommit(joinColor(v, alpha))} />
      <${NumberField} value=${pct} min=${0} max=${100} disabled=${disabled}
        aria-label=${`${label} opacity (%)`}
        onInput=${(v) => onInput(joinColor(rgb, v / 100))} onCommit=${(v) => onCommit(joinColor(rgb, v / 100))} />
    </div>
  `;
}

/** Colour of a clip field (alpha allowed), drafted while picking. */
export function ClipColor({ clip, path, label }) {
  return html`
    <${AlphaColor} value=${getPath(clip, path)} label=${label}
      onInput=${(v) => setDraft(clip.id, patchAt(path, v))}
      onCommit=${(v) => updateClip(clip.id, patchAt(path, v))} />
  `;
}

// Open/closed state per section title, kept while switching between clips.
const openSections = new Map();

/** Inspector section: remembers its open state and disables its controls on locked tracks. */
export function ClipSection({ title, defaultOpen = true, summary, actions, children }) {
  const locked = useContext(LockedContext);
  const [open, setOpen] = useState(() => openSections.get(title) ?? defaultOpen);
  const toggle = (next) => { openSections.set(title, next); setOpen(next); };
  const wrap = (content) => html`<fieldset class="inspector-fieldset" disabled=${locked}>${content}</fieldset>`;
  return html`
    <${Section} title=${title} open=${open} onToggle=${toggle} summary=${summary} actions=${actions && wrap(actions)}>
      ${wrap(children)}
    </${Section}>
  `;
}

/** Switch row for a nullable group (text background/stroke/shadow); its fields show while enabled. */
export function NullableGroup({ clip, path, label, children }) {
  const on = getPath(clip, path) != null;
  return html`
    <${Field} label=${label}>
      <${Switch} checked=${on} aria-label=${label}
        onChange=${(next) => updateClip(clip.id, nullableGroupPatch(path, next))} />
    </${Field}>
    ${on && html`<div class="prop-group">${children}</div>`}
  `;
}
