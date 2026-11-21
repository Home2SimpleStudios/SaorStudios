// Drag a clip's start or end handle (drafts while dragging, ONE trim_clip on release).
import { clock } from '../../core/clock.js';
import { clearDrafts, setDraft, setSelection, store } from '../../core/store.js';
import { clipEnd } from '../../core/timing.js';
import { run } from './actions.js';
import { roundToFrame } from './geometry.js';
import { startGesture } from './gesture.js';
import { clampTrim, trimBounds, trimPatch } from './placement.js';
import { SNAP_PX, snapPoints, snapTime } from './snapping.js';

export function beginTrim(e, view, clipId, edge) {
  const { project, selection } = store.getState();
  const track = project.tracks.find((t) => t.clips.some((c) => c.id === clipId));
  if (!track || track.locked) return;
  const clip = track.clips.find((c) => c.id === clipId);
  if (!selection.includes(clipId)) setSelection([clipId]);

  const asset = clip.assetId ? project.assets.find((a) => a.id === clip.assetId) : null;
  const bounds = trimBounds(clip, track.clips, asset);
  const points = snapPoints(project, { exclude: new Set([clipId]), playhead: clock.time });
  const t0 = edge === 'start' ? clip.start : clipEnd(clip);
  const x0 = view.point(e).x;
  let time = t0;

  const onMove = (ev) => {
    const pps = view.pps;
    let t = t0 + (view.point(ev).x - x0) / pps;
    let snapAt = null;
    if (store.getState().snapping && !ev.altKey) ({ time: t, at: snapAt } = snapTime(t, points, SNAP_PX / pps));
    if (snapAt === null) t = roundToFrame(t, project.fps);
    time = clampTrim(bounds, edge, t);
    if (snapAt !== null && Math.abs(time - snapAt) > 1e-9) snapAt = null;
    setDraft(clipId, trimPatch(clip, edge, time));
    view.setFx({ trimming: clipId, snapAt });
  };
  const reset = () => { clearDrafts([clipId]); view.setFx(null); };
  const onEnd = async (_ev, moved) => {
    view.setFx(null);
    if (!moved || Math.abs(time - t0) < 1e-9) { clearDrafts([clipId]); return; }
    try {
      await run('trim_clip', { clipId, [edge]: time });
    } finally {
      clearDrafts([clipId]);
    }
  };
  startGesture(e, view, { onMove, onEnd, onCancel: reset, autoScroll: 'x' });
}
