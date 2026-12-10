// Transform: x, y, scale, rotation, opacity with keyframe toggles, keyframe
// navigation and quick actions. Animated properties show their value at the
// playhead; each row subscribes to the clock itself (only while animated), so
// playback never re-renders the whole inspector.

import { html } from '../../lib/html.js';
import { clock } from '../../core/clock.js';
import { commitClipProps, draftClipProps, localTime } from '../../core/edits.js';
import { naturalSize } from '../../core/timing.js';
import { Button, Field, IconButton, Switch, ToggleButton } from '../../ui/index.js';
import { ANIMATABLE } from './fields.js';
import {
  adjacentKeyframe, displayValue, frameTolerance, framesOf, keyframeNavLabel, keyframeState, keyframeTimes,
  toggleKeyframeCommand,
} from './keyframes.js';
import { centreProps, frameScale, resetTransformCommands } from './commands.js';
import { send, sendAll, serverClip, settle, updateClip, useClockValue } from './bind.js';
import { ClipSection, PropRow } from './controls.js';

/** Commit transform props through core/edits (keyframed → keyframe at the playhead). */
const commitTransform = (clipId, props, opts) => settle(() => commitClipProps(serverClip(clipId), props, opts), [clipId]);

function KeyframeToggle({ clip, prop, state, fps }) {
  const toggle = () => {
    const server = serverClip(clip.id);
    send(toggleKeyframeCommand(server, prop, localTime(server), frameTolerance(fps)));
  };
  return html`
    <${ToggleButton} class=${`kf-toggle kf-toggle--${state}`} pressed=${state === 'on'} onChange=${toggle}
      icon=${state === 'none' ? 'diamond' : 'keyframe-add'} iconPressed="keyframe"
      label=${state === 'on' ? `Remove ${prop} keyframe` : `Add ${prop} keyframe at playhead`} />
  `;
}

function AnimatedRow({ clip, prop, fps }) {
  const frames = framesOf(clip, prop);
  const tol = frameTolerance(fps);
  // "state|value" while animated; the base value never depends on time.
  const live = useClockValue((t) => {
    if (!frames.length) return 'none';
    const local = localTime(clip, t);
    return `${keyframeState(frames, local, tol)}|${displayValue(clip, prop, local)}`;
  });
  const [state, value] = live === 'none' ? ['none', clip[prop]] : [live.split('|')[0], Number(live.split('|')[1])];
  return html`
    <${PropRow} clip=${clip} path=${prop} value=${value}
      trailing=${html`<${KeyframeToggle} clip=${clip} prop=${prop} state=${state} fps=${fps} />`}
      onDraft=${(v) => draftClipProps(serverClip(clip.id), { [prop]: v })}
      onSend=${(v, opts) => commitTransform(clip.id, { [prop]: v }, opts)} />
  `;
}

function KeyframeNav({ clip, fps }) {
  const times = keyframeTimes(clip);
  const tol = frameTolerance(fps);
  const local = () => localTime(clip, clock.time);
  const label = useClockValue((t) => keyframeNavLabel(times, localTime(clip, t), tol));
  const go = (dir) => {
    const t = adjacentKeyframe(times, local(), dir, tol);
    if (t != null) clock.seek(clip.start + t);
  };
  return html`
    <div class="kf-nav">
      <${IconButton} icon="chevron-left" label="Previous keyframe" onClick=${() => go(-1)} />
      <span class="kf-nav-label tnum">${label}</span>
      <${IconButton} icon="chevron-right" label="Next keyframe" onClick=${() => go(1)} />
    </div>
  `;
}

export function TransformSection({ clip, project, asset }) {
  // Fit/fill need the natural size: media (with a probed asset) and shapes; text boxes depend on font metrics.
  const natural = clip.type === 'shape' || (asset?.width && asset?.height) ? naturalSize(clip, project, asset) : null;
  const animated = keyframeTimes(clip).length > 0;
  const commit = (props) => commitTransform(clip.id, props);
  const summary = `${Math.round(clip.scale * 100)}% · ${Math.round(clip.rotation)}°${clip.flipX ? ' · mirrored' : ''}`;
  return html`
    <${ClipSection} title="Transform" summary=${summary}>
      ${ANIMATABLE.map((prop) => html`<${AnimatedRow} key=${prop} clip=${clip} prop=${prop} fps=${project.fps} />`)}
      ${animated && html`<${KeyframeNav} clip=${clip} fps=${project.fps} />`}
      <${Field} label="Mirror">
        <${Switch} checked=${!!clip.flipX} aria-label="Mirror left to right"
          onChange=${(flipX) => updateClip(clip.id, { flipX })} />
      </${Field}>
      <div class="prop-actions">
        <${Button} size="sm" variant="ghost" onClick=${() => commit(centreProps(project))}>Centre</${Button}>
        ${natural && html`
          <${Button} size="sm" variant="ghost" onClick=${() => commit({ ...centreProps(project), scale: frameScale(natural, project, 'fit') })}>Fit</${Button}>
          <${Button} size="sm" variant="ghost" onClick=${() => commit({ ...centreProps(project), scale: frameScale(natural, project, 'fill') })}>Fill</${Button}>
        `}
        <${Button} size="sm" variant="ghost" icon="rotate"
          onClick=${() => sendAll(resetTransformCommands(serverClip(clip.id), project))}>Reset</${Button}>
      </div>
    </${ClipSection}>
  `;
}
