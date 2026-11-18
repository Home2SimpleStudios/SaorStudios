// Selection overlay on the stage: one .stage-selection box per selected clip.
//
// Preact renders the boxes when the selection changes; their position is set
// imperatively by placeGizmo() after every painted frame, so they follow
// animated clips during playback without re-rendering (10.4 point 6).

import { html } from '../../lib/html.js';
import { boxStyle, HANDLES } from './geometry.js';

/**
 * @param {object} p
 * @param {string[]} p.ids        selected clip ids
 * @param {Set<string>} p.locked  ids on locked tracks (outline only, no handles)
 */
export function Gizmo({ ids, locked }) {
  const handles = ids.length === 1 && !locked.has(ids[0]);
  return ids.map((id) => html`
    <div key=${id} class=${`stage-selection${locked.has(id) ? ' is-locked' : ''}`} data-clip-id=${id} hidden>
      ${handles && html`
        <span class="stage-rotate-stem" aria-hidden="true" />
        <span class="stage-handle stage-handle--rotate" data-handle="rotate" aria-hidden="true" />
        ${HANDLES.map((d) => html`<span key=${d} class=${`stage-handle stage-handle--${d}`} data-handle=${d} aria-hidden="true" />`)}
      `}
      <span class="stage-selection-label tnum" hidden />
    </div>
  `);
}

/** Position each box over its clip's drawn rect; hide boxes of clips not on screen. */
export function placeGizmo(stage, layers, project) {
  for (const el of stage.querySelectorAll('.stage-selection')) {
    const layer = layers.find((l) => l.clip.id === el.dataset.clipId);
    el.hidden = !layer;
    if (layer) Object.assign(el.style, boxStyle(layer.box, project));
  }
}

/** Show `text` in a box's label while dragging (null hides it). */
export function setGizmoLabel(stage, clipId, text) {
  const label = stage.querySelector(`.stage-selection[data-clip-id="${CSS.escape(clipId)}"] .stage-selection-label`);
  if (!label) return;
  label.hidden = text === null;
  if (text !== null) label.textContent = text;
}
