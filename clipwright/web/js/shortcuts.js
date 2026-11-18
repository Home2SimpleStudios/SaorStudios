// The keymap (ARCHITECTURE 10.9): ONE table drives both the window key handler
// and the Shortcuts dialog. Also handles OS file drops anywhere in the window (10.7).
//
// Features add no window key listeners. A focused widget that handles a key
// itself calls preventDefault(), and the keymap then leaves that key alone.

import { command } from './core/api.js';
import { clock } from './core/clock.js';
import {
  localTime, isKeyframed, commitClipProps, splitTargets, zoomAround, zoomToFit,
} from './core/edits.js';
import { COMBOS, IS_MAC, isTypingTarget, matchCombo } from './core/keys.js';
import { importFiles } from './core/uploads.js';
import {
  selectDuration, selectProject, selectSelectedClips, setLocal, setSelection, setTimeline, store,
} from './core/store.js';
import { frameIndex, frameTime, keyframeValue } from './core/timing.js';
import { toast } from './ui/index.js';

const state = () => store.getState();
const fps = () => state().project?.fps ?? 30;
const VISUAL = ['video', 'image', 'text', 'shape'];

/** Run a command; show its readable error as a toast. */
const run = (name, params, opts) => command(name, params, opts)
  .catch((err) => toast(err.message, { kind: 'error' }));

function step(seconds) {
  const t = clock.time + seconds;
  clock.seek(frameTime(frameIndex(Math.max(0, t), fps()), fps()));
}

function stepFrames(n) {
  clock.seek(frameTime(Math.max(0, frameIndex(clock.time, fps()) + n), fps()));
}

function removeSelected(ripple) {
  const clipIds = state().selection;
  if (clipIds.length) run('remove_clips', { clipIds, ripple });
}

function split() {
  const t = clock.time;
  const ids = splitTargets(selectProject(state()), state().selection, t);
  if (!ids.length) return;
  const commands = ids.map((clipId) => ({ name: 'split_clip', params: { clipId, time: t } }));
  run('batch', { commands });
}

function duplicate() {
  const clipIds = state().selection;
  if (clipIds.length) run('duplicate_clips', { clipIds });
}

function selectAll() {
  const project = state().project;
  setSelection(project ? project.tracks.flatMap((t) => t.clips.map((c) => c.id)) : []);
}

/** Alt+arrows: nudge the selected visual clips; one coalesced undo step per burst. */
async function nudge(dx, dy) {
  const clips = selectSelectedClips(state()).filter((c) => VISUAL.includes(c.type));
  if (!clips.length) return;
  const coalesce = `nudge:${clips.map((c) => c.id).join(',')}`;
  const value = (clip, prop) => (isKeyframed(clip, prop)
    ? keyframeValue(clip.keyframes[prop], localTime(clip), clip[prop]) : clip[prop]);
  try {
    for (const clip of clips) {
      const props = {};
      if (dx) props.x = value(clip, 'x') + dx;
      if (dy) props.y = value(clip, 'y') + dy;
      await commitClipProps(clip, props, { coalesce });
    }
  } catch (err) {
    toast(err.message, { kind: 'error' });
  }
}

const zoom = (factor) => setTimeline(zoomAround(state().timeline, factor, clock.time));
const fit = () => setTimeline(zoomToFit(state().timeline.viewportWidth ?? 800, selectDuration(state())));
const tool = (activeTool) => () => setLocal({ activeTool });
const dialog = (name) => () => setLocal({ dialog: name });

/**
 * The keymap. `combos` are alternatives; `run(index)` gets the matched combo's
 * index so one row can cover e.g. "previous / next frame". `repeat: true` keeps
 * firing while the key is held. `sheet` overrides the key caps shown in the
 * Shortcuts dialog when listing every combo would be too long.
 */
export const KEYMAP = [
  { group: 'Playback', label: 'Play / pause', combos: ['Space'], run: () => clock.toggle() },
  { group: 'Playback', label: 'Previous / next frame', combos: ['ArrowLeft', 'ArrowRight'], repeat: true,
    run: (i) => stepFrames(i ? 1 : -1) },
  { group: 'Playback', label: 'Back / forward 1 second', combos: ['Shift+ArrowLeft', 'Shift+ArrowRight'], repeat: true,
    run: (i) => step(i ? 1 : -1) },
  { group: 'Playback', label: 'Go to start / end', combos: ['Home', 'End'],
    run: (i) => clock.seek(i ? selectDuration(state()) : 0) },

  { group: 'Editing', label: 'Undo', combos: COMBOS.undo, repeat: true, run: () => run('undo') },
  { group: 'Editing', label: 'Redo', combos: COMBOS.redo, repeat: true, run: () => run('redo') },
  { group: 'Editing', label: 'Delete selected clips', combos: ['Delete', 'Backspace'], run: () => removeSelected(false) },
  { group: 'Editing', label: 'Ripple delete', combos: ['Shift+Delete', 'Shift+Backspace'], run: () => removeSelected(true) },
  { group: 'Editing', label: 'Split at playhead', combos: ['S'], run: split },
  { group: 'Editing', label: 'Duplicate', combos: ['Mod+D'], run: duplicate },
  { group: 'Editing', label: 'Select all / clear selection', combos: ['Mod+A', 'Escape'],
    run: (i) => (i ? setSelection([]) : selectAll()) },
  { group: 'Editing', label: 'Nudge 1 px', combos: ['Alt+ArrowLeft', 'Alt+ArrowRight', 'Alt+ArrowUp', 'Alt+ArrowDown'],
    sheet: [['Alt', 'Arrows']], repeat: true, run: (i) => nudge([-1, 1, 0, 0][i], [0, 0, -1, 1][i]) },
  { group: 'Editing', label: 'Nudge 10 px',
    combos: ['Alt+Shift+ArrowLeft', 'Alt+Shift+ArrowRight', 'Alt+Shift+ArrowUp', 'Alt+Shift+ArrowDown'],
    sheet: [['Alt', 'Shift', 'Arrows']], repeat: true, run: (i) => nudge([-10, 10, 0, 0][i], [0, 0, -10, 10][i]) },

  { group: 'Tools', label: 'Select tool', combos: ['V'], run: tool('select') },
  { group: 'Tools', label: 'Razor tool', combos: ['C'], run: tool('razor') },
  { group: 'Tools', label: 'Hand tool', combos: ['H'], run: tool('hand') },
  { group: 'Tools', label: 'Toggle snapping', combos: ['N'], run: () => setLocal({ snapping: !state().snapping }) },
  { group: 'Tools', label: 'Add marker at playhead', combos: ['M'], run: () => run('add_marker', { time: clock.time }) },

  { group: 'View', label: 'Zoom timeline in / out', combos: ['=', '+', '-'], repeat: true,
    run: (i) => zoom(i < 2 ? 1.25 : 0.8) },
  { group: 'View', label: 'Zoom to fit', combos: ['Shift+Z'], run: fit },
  { group: 'View', label: 'Export', combos: COMBOS.export, run: dialog('export') },
  { group: 'View', label: 'Projects', combos: COMBOS.projects, run: dialog('projects') },
  { group: 'View', label: 'Record', combos: COMBOS.record, run: dialog('record') },
  { group: 'View', label: 'Keyboard shortcuts', combos: COMBOS.shortcuts, run: dialog('shortcuts') },
];

/** Find the keymap entry and combo index for a key event. */
export function findShortcut(e, keymap = KEYMAP, isMac = IS_MAC) {
  for (const entry of keymap) {
    const i = entry.combos.findIndex((combo) => matchCombo(combo, e, isMac));
    if (i >= 0) return { entry, index: i };
  }
  return null;
}


function onKeyDown(e) {
  if (e.defaultPrevented || isTypingTarget(e.target)) return;
  if (document.body.classList.contains('has-modal')) return; // dialogs own the keyboard
  const hit = findShortcut(e);
  if (!hit) return;
  e.preventDefault();
  if (e.repeat && !hit.entry.repeat) return;
  hit.entry.run(hit.index);
}

// ---- OS file drops anywhere in the window (library drag-and-drop uses a custom type and is ignored here)

const hasFiles = (e) => [...(e.dataTransfer?.types ?? [])].includes('Files');
let dragDepth = 0;

function onDragEnter(e) {
  if (!hasFiles(e)) return;
  dragDepth += 1;
  setLocal({ fileDragOver: true });
}

function onDragLeave(e) {
  if (!hasFiles(e)) return;
  dragDepth = Math.max(0, dragDepth - 1);
  if (!dragDepth) setLocal({ fileDragOver: false });
}

function onDragOver(e) {
  if (!hasFiles(e)) return;
  e.preventDefault(); // allow the drop
  e.dataTransfer.dropEffect = 'copy';
}

async function onDrop(e) {
  if (!hasFiles(e)) return;
  e.preventDefault();
  dragDepth = 0;
  setLocal({ fileDragOver: false, libraryTab: 'media' });
  try {
    const { assets } = await importFiles(e.dataTransfer.files);
    toast(`Imported ${assets.length === 1 ? assets[0].name : `${assets.length} files`}`, { kind: 'success' });
  } catch (err) {
    toast(err.message, { kind: 'error' });
  }
}

/** Install the window-level handlers once (app.js). Returns an uninstall function. */
export function installShortcuts() {
  const handlers = { keydown: onKeyDown, dragenter: onDragEnter, dragleave: onDragLeave, dragover: onDragOver, drop: onDrop };
  for (const [type, fn] of Object.entries(handlers)) window.addEventListener(type, fn);
  return () => { for (const [type, fn] of Object.entries(handlers)) window.removeEventListener(type, fn); };
}
