// Timeline edits: thin command wrappers shared by the toolbar, menus and gestures.
// Every edit is one command (or one batch); failures become an error toast.
import { command } from '../../core/api.js';
import { clock } from '../../core/clock.js';
import { newId } from '../../core/edits.js';
import { setSelection, store } from '../../core/store.js';
import { EPS, clipEnd } from '../../core/timing.js';
import { toast } from '../../ui/index.js';
import { snapToFrame } from './geometry.js';

/** Run a command; on failure show the (agent-readable) message and resolve to null. */
export async function run(name, params, opts) {
  try {
    return await command(name, params, opts);
  } catch (err) {
    toast(err.message, { kind: 'error' });
    return null;
  }
}

/**
 * Run `cmd` ({name, params}) on a track; with `newTrack` ('top' | 'bottom')
 * first create that track in the same batch so it is one undo step.
 * Returns the result of `cmd` (or null on failure).
 */
export async function runOnTrack(newTrack, cmd) {
  if (!newTrack) return run(cmd.name, cmd.params);
  const trackId = newId('track');
  const index = newTrack === 'top' ? store.getState().project.tracks.length : 0;
  const params = cmd.params.moves
    ? { moves: cmd.params.moves.map((m) => ({ ...m, trackId })) }
    : { ...cmd.params, trackId };
  const res = await run('batch', { commands: [{ name: 'add_track', params: { id: trackId, index } }, { name: cmd.name, params }] });
  return res?.results?.[1] ?? null;
}

const lockedTrackIds = (project) => new Set(project.tracks.filter((t) => t.locked).map((t) => t.id));

/** Split at the playhead: the selected clips, or every clip under it on unlocked tracks (10.9 "S"). */
export function splitAtPlayhead() {
  const { project, selection } = store.getState();
  if (!project) return;
  const t = clock.time;
  const locked = lockedTrackIds(project);
  const inside = (c) => c.start + EPS < t && t < clipEnd(c) - EPS;
  const targets = [];
  for (const track of project.tracks) {
    if (locked.has(track.id)) continue;
    for (const c of track.clips) if (inside(c) && (!selection.length || selection.includes(c.id))) targets.push(c.id);
  }
  if (!targets.length) {
    toast('Nothing to split at the playhead.', { kind: 'info' });
    return;
  }
  const commands = targets.map((clipId) => ({ name: 'split_clip', params: { clipId, time: t } }));
  run(commands.length === 1 ? commands[0].name : 'batch', commands.length === 1 ? commands[0].params : { commands });
}

export function deleteClips(clipIds, ripple = false) {
  if (clipIds.length) run('remove_clips', { clipIds, ripple });
}

export async function duplicateClips(clipIds) {
  const res = clipIds.length && await run('duplicate_clips', { clipIds });
  if (res?.clipIds) setSelection(Object.values(res.clipIds));
}

export function addMarkerAtPlayhead() {
  const fps = store.getState().project?.fps ?? 30;
  run('add_marker', { time: snapToFrame(clock.time, fps) });
}
