// Track header: name (double-click to rename), hide / mute / lock, context menu, delete confirm.
import { html, useState } from '../../lib/html.js';
import { Button, Dialog, Icon, ToggleButton, openContextMenu } from '../../ui/index.js';
import { run } from './actions.js';
import { trackMenu } from './menus.js';
import { RenameInput } from './RenameInput.js';

const KIND_ICON = { video: 'video', audio: 'audio', image: 'image', text: 'text', shape: 'shape', empty: 'layers' };
const VISUAL = new Set(['video', 'image', 'text', 'shape']);
const AUDIBLE = new Set(['video', 'audio']);

/** index = model index (0 = bottom); count = number of tracks; onConfirmDelete(track) asks before deleting clips. */
export function TrackHeader({ track, index, count, kind, onConfirmDelete }) {
  const [renaming, setRenaming] = useState(false);
  const types = new Set(track.clips.map((c) => c.type));
  const empty = types.size === 0;
  const visual = empty || [...types].some((t) => VISUAL.has(t));
  const audible = empty || [...types].some((t) => AUDIBLE.has(t));
  const toggle = (key) => (value) => run('update_track', { trackId: track.id, patch: { [key]: value } });

  const remove = () => {
    if (track.clips.length) onConfirmDelete(track);
    else run('remove_track', { trackId: track.id });
  };
  const menu = () => trackMenu({ track, index, count, onRename: () => setRenaming(true), onDelete: remove });

  const classes = ['track-header', `track-header--${kind}`, track.locked && 'is-locked',
    (track.hidden || track.muted) && 'is-dimmed'].filter(Boolean).join(' ');
  return html`
    <div class=${classes} onContextMenu=${(e) => openContextMenu(e, menu())}>
      <span class="track-kind" aria-hidden="true"><${Icon} name=${KIND_ICON[kind]} size="sm" /></span>
      ${renaming
        ? html`<${RenameInput} value=${track.name} onDone=${(name) => {
          setRenaming(false);
          if (name && name !== track.name) run('update_track', { trackId: track.id, patch: { name } });
        }} />`
        : html`<span class="track-name" title=${`${track.name} — double-click to rename`} onDblClick=${() => setRenaming(true)}>${track.name}</span>`}
      <div class="track-toggles">
        ${visual && html`<${ToggleButton} icon="eye" iconPressed="eye-off" tone="neutral"
          label=${track.hidden ? `Show ${track.name}` : `Hide ${track.name}`} pressed=${track.hidden} onChange=${toggle('hidden')} />`}
        ${audible && html`<${ToggleButton} icon="volume" iconPressed="volume-off" tone="danger"
          label=${track.muted ? `Unmute ${track.name}` : `Mute ${track.name}`} pressed=${track.muted} onChange=${toggle('muted')} />`}
        <${ToggleButton} icon="lock" tone="warning"
          label=${track.locked ? `Unlock ${track.name}` : `Lock ${track.name}`} pressed=${track.locked} onChange=${toggle('locked')} />
      </div>
    </div>
  `;
}

/** Confirm deleting a track that still has clips (rendered once by the panel, outside the sticky headers). */
export function DeleteTrackDialog({ track, onClose }) {
  const n = track?.clips.length ?? 0;
  return html`
    <${Dialog}
      open=${!!track}
      onClose=${onClose}
      title="Delete track"
      size="sm"
      icon="trash"
      footer=${html`
        <${Button} variant="ghost" onClick=${onClose}>Cancel</${Button}>
        <${Button} variant="danger" onClick=${() => {
          onClose();
          run('remove_track', { trackId: track.id, removeClips: true });
        }}>Delete track and clips</${Button}>
      `}
    >
      <p>“${track?.name}” has ${n} clip${n === 1 ? '' : 's'}. Deleting the track deletes them too. You can undo this.</p>
    </${Dialog}>
  `;
}
