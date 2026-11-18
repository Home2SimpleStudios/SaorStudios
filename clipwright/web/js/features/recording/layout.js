// Where a finished recording goes on the timeline. Pure (tested in tests/js/library-dialogs-recording.test.js).
//
// Everything starts at the end of the project. Each recorded source gets its own
// new track: the microphone (lowest), the screen above it, the camera on top as
// picture-in-picture (a quarter of the frame width, bottom-right) when the
// screen was recorded too. One `batch` = one undo step.

import { containSize, projectDuration } from '../../core/timing.js';

export const PIP_WIDTH = 0.25; // fraction of the frame width
export const PIP_MARGIN = 0.03; // fraction of the shorter frame side

/** x / y / scale that put a camera clip in the bottom-right corner. */
export function pipProps(project, camera) {
  const { width: W, height: H } = project;
  const natural = containSize(camera.width, camera.height, W, H);
  const scale = (W * PIP_WIDTH) / natural.width;
  const margin = Math.round(Math.min(W, H) * PIP_MARGIN);
  return {
    scale: Math.round(scale * 10000) / 10000,
    x: Math.round(W - margin - (natural.width * scale) / 2),
    y: Math.round(H - margin - (natural.height * scale) / 2),
  };
}

/**
 * Commands adding recorded assets ({screen?, camera?, mic?}: asset dicts) to the project.
 * `makeId(prefix)` creates the caller-chosen track ids the batch refers to.
 */
export function recordingCommands(project, assets, makeId) {
  const start = projectDuration(project);
  const commands = [];
  const add = (name, asset, props) => {
    if (!asset) return;
    const trackId = makeId('track');
    commands.push({ name: 'add_track', params: { name, id: trackId } });
    commands.push({ name: 'add_clip', params: { assetId: asset.id, trackId, start, ...(props && { props }) } });
  };
  add('Microphone', assets.mic);
  add('Screen', assets.screen);
  add('Camera', assets.camera, assets.screen && assets.camera?.width ? pipProps(project, assets.camera) : null);
  return commands;
}
