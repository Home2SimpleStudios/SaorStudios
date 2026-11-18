// The stage: compositor canvas, selection gizmo, guides and the in-place text
// editor, wired to the event modules (gestures.js, stageDrop.js, TextEditor.js).

import { useStore } from '../../core/hooks.js';
import { findClip, selectProject } from '../../core/store.js';
import { html, useEffect, useMemo, useRef, useState } from '../../lib/html.js';
import { createGestures } from './gestures.js';
import { Gizmo, placeGizmo } from './Gizmo.js';
import { createRenderer } from './renderer.js';
import { onStageDragOver, onStageDrop } from './stageDrop.js';
import { createStageView } from './stageView.js';
import { editTarget, TextEditor } from './TextEditor.js';

const selectFrame = (s) => (s.project ? { width: s.project.width, height: s.project.height } : null);

/** Ids of selected clips that sit on locked tracks (outline only, no handles). */
function lockedSelection(state) {
  const project = selectProject(state);
  return state.selection.filter((id) => findClip(project, id)?.track.locked);
}

/**
 * @param {object} p
 * @param {'fit'|number} p.zoom  fit, or CSS px per project px
 * @param {boolean} p.grid       rule-of-thirds overlay
 * @param {boolean} p.safe       safe-area overlay
 */
export function Viewport({ zoom, grid, safe }) {
  const frame = useStore(selectFrame);
  const selection = useStore((s) => s.selection);
  const lockedIds = useStore(lockedSelection);
  const locked = useMemo(() => new Set(lockedIds), [lockedIds]);
  const [editing, setEditing] = useState(null);
  const refs = {
    stage: useRef(null), viewport: useRef(null), canvas: useRef(null),
    guideX: useRef(null), guideY: useRef(null), renderer: useRef(null), frame: useRef(frame),
  };
  refs.frame.current = frame;
  const view = useMemo(() => createStageView(refs), []);
  const gestures = useMemo(() => createGestures(view), [view]);

  useEffect(() => {
    const stage = refs.stage.current;
    refs.renderer.current = createRenderer(refs.canvas.current, (layers, project) => placeGizmo(stage, layers, project));
    return () => { refs.renderer.current.destroy(); refs.renderer.current = null; };
  }, []);

  const fixed = zoom !== 'fit';
  const stageStyle = {
    '--stage-aspect': `${frame.width} / ${frame.height}`,
    '--stage-ratio': frame.width / frame.height,
    ...(fixed ? { width: `${frame.width * zoom}px` } : {}),
  };
  return html`
    <div class=${`preview-viewport${fixed ? ' is-zoomed' : ''}`} ref=${refs.viewport}>
      <div
        class="stage" ref=${refs.stage} style=${stageStyle}
        onPointerDown=${gestures.onPointerDown} onPointerMove=${gestures.onPointerMove}
        onPointerUp=${(e) => gestures.onPointerUp(e)} onPointerCancel=${(e) => gestures.onPointerUp(e, true)}
        onDblClick=${(e) => { const target = editTarget(e, view); if (target) setEditing(target); }}
        onDragOver=${onStageDragOver} onDrop=${(e) => onStageDrop(e, view)}
      >
        <canvas class="stage-canvas" ref=${refs.canvas} role="img" aria-label="Preview of the current frame" />
        ${grid && html`<div class="stage-grid" aria-hidden="true" />`}
        ${safe && html`<div class="stage-safe-area" aria-hidden="true"><span /></div>`}
        <div class="stage-snap-guide stage-snap-guide--x" ref=${refs.guideX} hidden />
        <div class="stage-snap-guide stage-snap-guide--y" ref=${refs.guideY} hidden />
        <${Gizmo} ids=${selection} locked=${locked} />
        ${editing && html`<${TextEditor} editing=${editing} onClose=${() => setEditing(null)} />`}
      </div>
    </div>
  `;
}
