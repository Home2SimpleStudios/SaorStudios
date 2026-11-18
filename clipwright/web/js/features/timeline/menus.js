// Context-menu item lists for clips, tracks and markers (openContextMenu item format).
import { clock } from '../../core/clock.js';
import { EPS, clipEnd } from '../../core/timing.js';
import { deleteClips, duplicateClips, run } from './actions.js';

const SPEEDS = [0.25, 0.5, 1, 1.5, 2, 4];
const VISUAL = new Set(['video', 'image', 'text', 'shape']);

/** Marker colour presets (marker colours are project data, not theme tokens). */
export const MARKER_COLORS = [
  { label: 'Amber', value: '#f5a524' },
  { label: 'Red', value: '#ef4444' },
  { label: 'Green', value: '#22c55e' },
  { label: 'Blue', value: '#3b82f6' },
  { label: 'Violet', value: '#a855f7' },
];

/** `ids` = the selection the menu acts on (contains clip). */
export function clipMenu({ clip, track, asset, ids }) {
  const editable = !track.locked;
  const t = clock.time;
  const canSplit = editable && clip.start + EPS < t && t < clipEnd(clip) - EPS;
  const items = [
    { label: 'Split at playhead', icon: 'split', shortcut: 'S', disabled: !canSplit,
      onSelect: () => run('split_clip', { clipId: clip.id, time: t }) },
    { label: ids.length > 1 ? `Duplicate ${ids.length} clips` : 'Duplicate', icon: 'copy', shortcut: 'Ctrl+D',
      onSelect: () => duplicateClips(ids) },
  ];
  if (clip.type === 'video' && asset?.hasAudio && !clip.muted) { // detach_audio mutes the video: offer it once
    items.push({ label: 'Detach audio', icon: 'audio', disabled: !editable, onSelect: () => run('detach_audio', { clipId: clip.id }) });
  }
  if (VISUAL.has(clip.type) && (clip.transitionIn || clip.transitionOut)) {
    items.push({ label: 'Remove transitions', icon: 'transition', disabled: !editable,
      onSelect: () => run('set_transition', { clipId: clip.id, which: 'both', type: null }) });
  }
  if (clip.type === 'video' || clip.type === 'audio') {
    items.push({ separator: true }, { heading: 'Speed' });
    for (const speed of SPEEDS) {
      items.push({ label: `${speed}×`, checked: Math.abs((clip.speed ?? 1) - speed) < 1e-9, disabled: !editable,
        onSelect: () => run('set_clip_speed', { clipId: clip.id, speed }) });
    }
  }
  items.push(
    { separator: true },
    { label: 'Ripple delete', icon: 'trash', shortcut: 'Shift+Del', disabled: !editable, onSelect: () => deleteClips(ids, true) },
    { label: ids.length > 1 ? `Delete ${ids.length} clips` : 'Delete', icon: 'trash', shortcut: 'Del', danger: true,
      disabled: !editable, onSelect: () => deleteClips(ids) },
  );
  return items;
}

/** index = model index (0 = bottom); count = number of tracks. */
export function trackMenu({ track, index, count, onRename, onDelete }) {
  return [
    { label: 'Rename track', icon: 'pencil', onSelect: onRename },
    { label: 'Add track above', icon: 'add-track', onSelect: () => run('add_track', { index: index + 1 }) },
    { label: 'Add track below', icon: 'add-track', onSelect: () => run('add_track', { index }) },
    { separator: true },
    { label: 'Move up', icon: 'chevron-up', disabled: index >= count - 1,
      onSelect: () => run('move_track', { trackId: track.id, index: index + 1 }) },
    { label: 'Move down', icon: 'chevron-down', disabled: index === 0,
      onSelect: () => run('move_track', { trackId: track.id, index: index - 1 }) },
    { separator: true },
    { label: 'Delete track', icon: 'trash', danger: true, disabled: track.locked, onSelect: onDelete },
  ];
}

export function markerMenu({ marker, onRename }) {
  return [
    { label: 'Rename marker', icon: 'pencil', onSelect: onRename },
    { heading: 'Colour' },
    ...MARKER_COLORS.map(({ label, value }) => ({
      label, checked: marker.color.toLowerCase() === value,
      onSelect: () => run('update_marker', { markerId: marker.id, patch: { color: value } }),
    })),
    { separator: true },
    { label: 'Delete marker', icon: 'trash', danger: true, onSelect: () => run('remove_marker', { markerId: marker.id }) },
  ];
}
