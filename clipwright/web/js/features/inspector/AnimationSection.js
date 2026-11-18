// Animation: the clip's keyframes per property (seek, easing, delete), clear
// all, and the Zoom & pan helper (add_zoom at the playhead).

import { html, useState } from '../../lib/html.js';
import { clock } from '../../core/clock.js';
import { Button, Field, IconButton, NumberField, Select, Switch, toast } from '../../ui/index.js';
import { ANIMATABLE, EASINGS, FIELDS, toDisplay } from './fields.js';
import { framesOf } from './keyframes.js';
import { zoomParams } from './commands.js';
import { send } from './bind.js';
import { ClipSection } from './controls.js';

const EASING_OPTIONS = EASINGS.map((e) => ({ value: e, label: { linear: 'Linear', easeIn: 'Ease in', easeOut: 'Ease out', easeInOut: 'Ease in-out', hold: 'Hold' }[e] }));

function formatValue(prop, value) {
  const f = FIELDS[prop];
  return `${toDisplay(prop, value).toFixed(f.precision)}${f.unit}`;
}

function KeyframeList({ clip, prop }) {
  const kf = (name, k, extra = {}) => ({ name, params: { clipId: clip.id, property: prop, time: k.time, ...extra } });
  return html`
    <div class="kf-list" role="group" aria-label=${`${FIELDS[prop].label} keyframes`}>
      <div class="kf-list-title">${FIELDS[prop].label}</div>
      ${framesOf(clip, prop).map((k) => html`
        <div class="kf-row" key=${k.time}>
          <button type="button" class="kf-time tnum" title="Go to keyframe"
            onClick=${() => clock.seek(clip.start + k.time)}>${k.time.toFixed(2)}s</button>
          <span class="kf-value tnum">${formatValue(prop, k.value)}</span>
          <${Select} value=${k.easing} options=${EASING_OPTIONS} aria-label=${`Easing after ${k.time.toFixed(2)} s`}
            onChange=${(easing) => send(kf('set_keyframe', k, { value: k.value, easing }))} />
          <${IconButton} icon="x" label="Delete keyframe" onClick=${() => send(kf('remove_keyframe', k))} />
        </div>
      `)}
    </div>
  `;
}

function ZoomHelper({ clip, project }) {
  const [form, setForm] = useState({ scale: 2, duration: 3, ramp: 0.6, focusX: null, focusY: null, zoomOut: true });
  const set = (key) => (v) => setForm((f) => ({ ...f, [key]: v }));
  const add = () => {
    const params = zoomParams(clip, project, clock.time, form);
    if (!params) toast('Move the playhead inside the clip to add a zoom there.', { kind: 'warning' });
    else send({ name: 'add_zoom', params });
  };
  const num = (key, path, extra) => html`
    <${NumberField} value=${form[key]} min=${FIELDS[path].min} max=${FIELDS[path].max} step=${FIELDS[path].step}
      precision=${FIELDS[path].precision} unit=${FIELDS[path].unit} onCommit=${set(key)} ...${extra} />
  `;
  return html`
    <div class="zoom-helper">
      <div class="kf-list-title">Zoom & pan</div>
      <${Field} label="Zoom">${num('scale', 'zoom.scale', { 'aria-label': 'Zoom factor' })}</${Field}>
      <${Field} label="Focus point" layout="stacked">
        <div class="prop-grid">
          <${NumberField} label="X" value=${form.focusX ?? project.width / 2} unit="px" onCommit=${set('focusX')} aria-label="Focus X" />
          <${NumberField} label="Y" value=${form.focusY ?? project.height / 2} unit="px" onCommit=${set('focusY')} aria-label="Focus Y" />
        </div>
      </${Field}>
      <${Field} label="Length">${num('duration', 'zoom.duration', { 'aria-label': 'Zoom length including ramps' })}</${Field}>
      <${Field} label="Ramp">${num('ramp', 'zoom.ramp', { 'aria-label': 'Ramp duration' })}</${Field}>
      <${Field} label="Zoom out">
        <${Switch} checked=${form.zoomOut} onChange=${set('zoomOut')} aria-label="Zoom back out at the end" />
      </${Field}>
      <${Button} size="sm" icon="zoom-in" block onClick=${add}>Add zoom at playhead</${Button}>
    </div>
  `;
}

export function AnimationSection({ clip, project }) {
  const animated = ANIMATABLE.filter((p) => framesOf(clip, p).length);
  const count = animated.reduce((n, p) => n + framesOf(clip, p).length, 0);
  return html`
    <${ClipSection} title="Animation" defaultOpen=${false} summary=${count ? `${count} keyframes` : 'None'}
      actions=${html`<${IconButton} icon="trash" label="Clear all keyframes" disabled=${!count}
        onClick=${() => send({ name: 'clear_keyframes', params: { clipId: clip.id } })} />`}>
      ${count
        ? animated.map((p) => html`<${KeyframeList} key=${p} clip=${clip} prop=${p} />`)
        : html`<p class="inspector-note">No keyframes. Use the diamonds in Transform to animate a property.</p>`}
      <${ZoomHelper} clip=${clip} project=${project} />
    </${ClipSection}>
  `;
}
