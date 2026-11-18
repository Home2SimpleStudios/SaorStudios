// One timeline clip (DESIGN.md §4 "Timeline clip contract"). Presentational:
// pointer and keyboard handling is delegated to the timeline body via data-clip-id.
import { html } from '../../lib/html.js';
import { Icon } from '../../ui/index.js';
import { ClipMedia } from './ClipMedia.js';

const TYPE_ICON = { video: 'video', audio: 'audio', image: 'image', text: 'text', shape: 'shape' };

/** Text clips show their content, shapes their kind, everything else its name. */
function clipLabel(clip) {
  if (clip.type === 'text' && clip.text?.content) return clip.text.content.split('\n')[0];
  if (clip.type === 'shape' && clip.shape?.kind && clip.name === 'Shape') return clip.shape.kind;
  return clip.name;
}

/** Distinct keyframe times (clip-local seconds) inside the clip. */
function keyframeTimes(clip) {
  const times = new Set();
  for (const frames of Object.values(clip.keyframes ?? {})) {
    for (const k of frames) if (k?.time >= 0 && k.time <= clip.duration) times.add(k.time);
  }
  return [...times];
}

/**
 * state: undefined | 'dragging' | 'ghost'. invalid: the drag would not be allowed here.
 * muted: the clip or its track is muted.
 */
export function Clip({ clip, pps, asset, selected, locked, muted, state, invalid }) {
  const classes = ['clip', `clip--${clip.type}`, selected && 'is-selected', locked && 'is-locked',
    state && `is-${state}`, invalid && 'is-invalid'].filter(Boolean).join(' ');
  const speed = clip.speed ?? 1;
  return html`
    <div
      class=${classes}
      style=${{ left: `${clip.start * pps}px`, width: `${clip.duration * pps}px` }}
      data-clip-id=${state === 'ghost' ? undefined : clip.id}
      role="button"
      tabindex=${state === 'ghost' ? -1 : 0}
      aria-pressed=${selected ? 'true' : 'false'}
      aria-label=${`${clip.type} clip ${clipLabel(clip)}`}
    >
      ${asset && html`<${ClipMedia} clip=${clip} asset=${asset} pps=${pps} />`}
      <div class="clip-label">
        <${Icon} name=${TYPE_ICON[clip.type]} size="sm" />
        <span class="clip-name">${clipLabel(clip)}</span>
        ${speed !== 1 && html`<span class="clip-badge tnum">${speed}×</span>`}
        ${(muted || clip.muted) && html`<span class="clip-badge" title="Muted"><${Icon} name="volume-off" size="sm" /></span>`}
      </div>
      ${clip.audioFadeIn > 0 && html`<div class="clip-fade clip-fade--in" style=${{ width: `${clip.audioFadeIn * pps}px` }} />`}
      ${clip.audioFadeOut > 0 && html`<div class="clip-fade clip-fade--out" style=${{ width: `${clip.audioFadeOut * pps}px` }} />`}
      ${keyframeTimes(clip).map((t) => html`<span key=${t} class="clip-keyframe" style=${{ left: `${t * pps}px` }} />`)}
      ${!locked && !state && html`
        <span class="clip-handle clip-handle--start" data-edge="start" aria-hidden="true" />
        <span class="clip-handle clip-handle--end" data-edge="end" aria-hidden="true" />
      `}
    </div>
  `;
}

/** A transition as a translucent ramp over the clip edge; `at` is the centre time, `which` 'in' | 'out'. */
export function TransitionMark({ at, duration, type, pps, which }) {
  return html`
    <div
      class=${`clip-transition clip-transition--${which}`}
      style=${{ left: `${(at - duration / 2) * pps}px`, width: `${duration * pps}px` }}
      aria-label=${`${type} transition, ${duration} seconds`}
    />
  `;
}
