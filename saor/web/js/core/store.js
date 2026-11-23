// Tiny observable app store: server state + local UI state + draft patches.
//
// - Server state (project, revision, canUndo/canRedo, jobs, activity) is only
//   ever replaced by messages from the server (applyServerMessage).
// - Local UI state (selection, tool, timeline zoom/scroll, snapping) is set by features.
// - Drafts are transient per-clip patches layered over the server project while
//   the user drags; `selectProject` returns the project with drafts merged, so
//   timeline, preview and inspector all show the drag live. On release the
//   feature sends ONE command and clears its draft.
//
// Per-frame values (playhead while playing) live in clock.js, not here.
// Pure module: no DOM, no Preact — testable with `node --test`.

import { projectDuration } from './timing.js';

export function createStore(initial) {
  let state = initial;
  const listeners = new Set();
  return {
    getState: () => state,
    /** Shallow-merge `update` (object or fn(state) -> object) into state and notify. */
    setState(update) {
      const patch = typeof update === 'function' ? update(state) : update;
      if (!patch) return;
      state = { ...state, ...patch };
      for (const fn of listeners) fn(state);
    },
    subscribe(fn) {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
  };
}

export const initialState = () => ({
  // server state
  connection: 'connecting', // 'connecting' | 'open' | 'closed'
  revision: 0,
  project: null,
  canUndo: false,
  canRedo: false,
  jobs: [], // newest first
  activity: [], // oldest first, capped
  fonts: [], // from GET /api/fonts (fonts.js)
  // local UI state
  selection: [], // clip ids
  activeTool: 'select', // 'select' | 'razor' | 'hand'
  snapping: true,
  timeline: { pxPerSecond: 100, scrollX: 0, scrollY: 0 },
  // transient drag overrides: { [clipId]: patch }
  drafts: {},
  // shell state (ARCHITECTURE 10.6)
  dialog: null, // null | 'export' | 'record' | 'projects' | 'shortcuts'
  projectsView: null, // null | 'new': open the Projects dialog on its "new project" form
  libraryTab: 'media', // 'media' | 'text' | 'shapes' | 'transitions' | 'activity'
  agentCardOpen: null, // the library's agent card: null = as remembered in this browser, else true | false
  drag: null, // library drag payload (10.7) while dragging
  pending: 0, // GUI commands in flight (api.command) — drives the "Saving…" indicator
  uploads: [], // [{ id, label, progress 0..1 }] uploads in progress (core/uploads.js)
  fileDragOver: false, // OS files are being dragged over the window
});

export const store = createStore(initialState());

const ACTIVITY_LIMIT = 200;

// ------------------------------------------------------------------ actions

/** Feed one server WebSocket message (hello/project/job/activity) into the store. */
export function applyServerMessage(msg, s = store) {
  const state = s.getState();
  switch (msg.type) {
    case 'hello':
      s.setState({
        connection: 'open', revision: msg.revision, project: msg.project, canUndo: msg.canUndo,
        canRedo: msg.canRedo, jobs: msg.jobs, activity: msg.activity, ...pruned(state, msg.project),
      });
      break;
    case 'project':
      if (msg.revision < state.revision) return; // stale (a hello always resets)
      s.setState({
        revision: msg.revision, project: msg.project, canUndo: msg.canUndo, canRedo: msg.canRedo,
        ...pruned(state, msg.project),
      });
      break;
    case 'job': {
      const jobs = state.jobs.filter((j) => j.id !== msg.job.id);
      s.setState({ jobs: [msg.job, ...jobs] });
      break;
    }
    case 'activity':
      s.setState({ activity: [...state.activity, msg.entry].slice(-ACTIVITY_LIMIT) });
      break;
    default:
      break; // 'ui' is applied by api.js (it needs the clock)
  }
}

/** Drop selection entries and drafts for clips that no longer exist. */
function pruned(state, project) {
  const ids = new Set();
  for (const track of project.tracks) for (const clip of track.clips) ids.add(clip.id);
  const selection = state.selection.filter((id) => ids.has(id));
  const drafts = Object.fromEntries(Object.entries(state.drafts).filter(([id]) => ids.has(id)));
  return {
    selection: selection.length === state.selection.length ? state.selection : selection,
    drafts: Object.keys(drafts).length === Object.keys(state.drafts).length ? state.drafts : drafts,
  };
}

export const setSelection = (ids, s = store) => s.setState({ selection: [...new Set(ids)] });
export const setTimeline = (patch, s = store) => s.setState((st) => ({ timeline: { ...st.timeline, ...patch } }));
export const setLocal = (patch, s = store) => s.setState(patch);

/**
 * Layer a transient patch over a clip (deep-merged into any existing draft).
 * Keys: any update_clip field plus start, duration, trimStart, speed, trackId
 * (trackId moves the clip to another track in the merged view). Set nullable
 * objects (transitionIn, text.background...) as complete objects.
 */
export function setDraft(clipId, patch, s = store) {
  s.setState((st) => ({ drafts: { ...st.drafts, [clipId]: mergePatch(st.drafts[clipId] || {}, patch) } }));
}

/** Remove drafts for the given clip ids, or all drafts. */
export function clearDrafts(clipIds = null, s = store) {
  s.setState((st) => {
    if (!clipIds) return Object.keys(st.drafts).length ? { drafts: {} } : null;
    const drafts = { ...st.drafts };
    for (const id of clipIds) delete drafts[id];
    return { drafts };
  });
}

// ---------------------------------------------------------------- selectors

/** Same merge rule as the server's update_clip: objects merge, everything else replaces. */
export function mergePatch(target, patch) {
  const out = { ...target };
  for (const [key, value] of Object.entries(patch)) {
    const isObj = value !== null && typeof value === 'object' && !Array.isArray(value);
    const cur = out[key];
    out[key] = isObj ? mergePatch(cur && typeof cur === 'object' ? cur : {}, value) : value;
  }
  return out;
}

let memo = { project: undefined, drafts: undefined, merged: null };

/** The project with drafts applied. Memoised; unchanged tracks/clips keep their identity. */
export function selectProject(state) {
  if (memo.project === state.project && memo.drafts === state.drafts) return memo.merged;
  memo = { project: state.project, drafts: state.drafts, merged: applyDrafts(state.project, state.drafts) };
  return memo.merged;
}

function applyDrafts(project, drafts) {
  if (!project || Object.keys(drafts).length === 0) return project;
  const trackIds = new Set(project.tracks.map((t) => t.id));
  const moves = [];
  const tracks = project.tracks.map((track) => {
    let changed = false;
    const clips = [];
    for (const clip of track.clips) {
      const draft = drafts[clip.id];
      if (!draft) { clips.push(clip); continue; }
      changed = true;
      const { trackId, ...patch } = draft;
      const merged = mergePatch(clip, patch);
      if (trackId && trackId !== track.id && trackIds.has(trackId)) moves.push([trackId, merged]);
      else clips.push(merged);
    }
    return changed ? { ...track, clips } : track;
  });
  for (const [trackId, clip] of moves) {
    const i = tracks.findIndex((t) => t.id === trackId);
    tracks[i] = { ...tracks[i], clips: [...tracks[i].clips, clip] };
  }
  for (let i = 0; i < tracks.length; i++) {
    if (tracks[i] !== project.tracks[i]) tracks[i].clips.sort((a, b) => a.start - b.start);
  }
  return { ...project, tracks };
}

/**
 * A clip and the track it sits on, or null. Pass `state.project` for the clip as
 * committed on the server, or `selectProject(state)` to include drafts.
 */
export function findClip(project, clipId) {
  for (const track of project?.tracks ?? []) {
    const clip = track.clips.find((c) => c.id === clipId);
    if (clip) return { track, clip };
  }
  return null;
}

export const selectClip = (state, clipId) => findClip(selectProject(state), clipId)?.clip ?? null;

export const selectTrackOfClip = (state, clipId) => findClip(selectProject(state), clipId)?.track ?? null;

export const selectAsset = (state, assetId) => state.project?.assets.find((a) => a.id === assetId) ?? null;

export const selectSelectedClips = (state) => state.selection.map((id) => selectClip(state, id)).filter(Boolean);

export function selectDuration(state) {
  const project = selectProject(state);
  return project ? projectDuration(project) : 0;
}

/** Equality used by useStore: identical, or arrays/plain objects with identical members. */
export function shallowEqual(a, b) {
  if (Object.is(a, b)) return true;
  if (typeof a !== 'object' || typeof b !== 'object' || !a || !b) return false;
  if (Array.isArray(a) !== Array.isArray(b)) return false;
  const ka = Object.keys(a), kb = Object.keys(b);
  return ka.length === kb.length && ka.every((k) => Object.is(a[k], b[k]));
}
