// How inspector controls talk to the server (ARCHITECTURE 10.4):
// live feedback via drafts → ONE command on commit → clearDrafts in finally;
// errors become a toast and the field falls back to the server value.

import { createContext, useEffect, useRef, useState } from '../../lib/html.js';
import { command } from '../../core/api.js';
import { sendCommands } from '../../core/edits.js';
import { clock } from '../../core/clock.js';
import { clearDrafts, store } from '../../core/store.js';
import { toast } from '../../ui/index.js';

/** True while the clip being inspected sits on a locked track (controls render disabled). */
export const LockedContext = createContext(false);

/** The clip as committed on the server (no drafts) — what commitClipProps and keyframe edits need. */
export function serverClip(clipId) {
  for (const track of store.getState().project?.tracks ?? []) {
    for (const clip of track.clips) if (clip.id === clipId) return clip;
  }
  return null;
}

/** Await `run()`, report a failure, and always drop the drafts of `clipIds`. */
export async function settle(run, clipIds = []) {
  try {
    return await run();
  } catch (err) {
    toast(err.message, { kind: 'error' });
    return null;
  } finally {
    if (clipIds.length) clearDrafts(clipIds);
  }
}

/** Send one {name, params} command (or nothing for null) with error handling. */
export const send = (cmd, clipIds = [], opts) => (cmd ? settle(() => command(cmd.name, cmd.params, opts), clipIds) : null);

/** update_clip for one clip. */
export const updateClip = (clipId, patch, opts) => send({ name: 'update_clip', params: { clipId, patch } }, [clipId], opts);

/** Several commands as one undo step (a single command is sent as itself). */
export const sendAll = (commands, clipIds = [], opts) => (commands.length ? settle(() => sendCommands(commands, opts), clipIds) : null);

/**
 * Command options for a NumberField commit: a run of arrow-key/wheel steps on
 * one field coalesces into one undo step; typed and scrubbed edits stay separate.
 * `info` is the kit's second onCommit argument ({via: 'scrub'|'type'|'step'}).
 */
export const stepOpts = (path, clipId, info) => (info?.via === 'step' ? { coalesce: `${path}:${clipId}` } : undefined);

/**
 * A primitive derived from the playhead, e.g. the value of an animated
 * property. The component re-renders only when the derived value changes, so
 * only the small widget using it updates while playing.
 */
export function useClockValue(compute) {
  const computeRef = useRef(compute);
  const last = useRef();
  const [, force] = useState(0);
  computeRef.current = compute;
  last.current = compute(clock.time);
  useEffect(() => clock.subscribe((time) => {
    const next = computeRef.current(time);
    if (next !== last.current) { last.current = next; force((n) => n + 1); }
  }), []);
  return last.current;
}
