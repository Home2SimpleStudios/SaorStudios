// Shared stage helpers for the event modules (gestures, drops, text editing):
// pointer -> project px, hit-testing at the playhead, snap-guide display.
// Built once per Viewport from its refs; values are read at call time.

import { clock } from '../../core/clock.js';
import { clientToProject, hitTest } from './geometry.js';

/**
 * @param {object} refs  Preact refs: stage, viewport, canvas, guideX, guideY,
 *                       renderer (createRenderer result) and frame ({width, height})
 */
export function createStageView(refs) {
  const frame = () => refs.frame.current;
  const rect = () => refs.stage.current.getBoundingClientRect();
  const view = {
    refs,
    frame,
    /** Pointer position in project px. */
    point: (e) => clientToProject(rect(), frame(), e.clientX, e.clientY),
    /** Project px per screen px. */
    projectPerScreenPx: () => frame().width / rect().width,
    /** Screen px per project px. */
    screenPerProjectPx: () => rect().width / frame().width,
    /** Visual layers of `project` at the playhead. */
    layers: (project) => refs.renderer.current.layersAt(project, clock.time),
    /** Topmost clip layer under the pointer at the playhead, or null. */
    hitAt(e, project) {
      const p = view.point(e);
      return hitTest(view.layers(project), p.x, p.y);
    },
    /** Show/hide the smart-guide lines ({axis, pos} in project px). */
    showGuides(guides) {
      const f = frame();
      const gx = guides.find((g) => g.axis === 'x'), gy = guides.find((g) => g.axis === 'y');
      refs.guideX.current.hidden = !gx;
      refs.guideY.current.hidden = !gy;
      if (gx) refs.guideX.current.style.left = `${(gx.pos / f.width) * 100}%`;
      if (gy) refs.guideY.current.style.top = `${(gy.pos / f.height) * 100}%`;
    },
  };
  return view;
}
