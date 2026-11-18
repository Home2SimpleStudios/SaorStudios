// Library drops on the stage (ARCHITECTURE 10.7). Only payloads in state.drag
// count: OS file drags are left alone (no preventDefault) for the app-wide upload.

import { command } from '../../core/api.js';
import { clock } from '../../core/clock.js';
import { selectProject, setSelection, store } from '../../core/store.js';
import { toast } from '../../ui/index.js';
import { accepts, dropCommand } from './drop.js';

export function onStageDragOver(e) {
  if (!accepts(store.getState().drag)) return;
  e.preventDefault();
  e.dataTransfer.dropEffect = 'copy';
}

/** Run the payload's command at the playhead and drop point; select what was added. */
export async function onStageDrop(e, view) {
  const state = store.getState();
  const payload = state.drag;
  if (!accepts(payload)) return;
  e.preventDefault();
  const project = selectProject(state);
  const hit = payload.kind === 'transition' ? view.hitAt(e, project)?.clip : null;
  const asset = payload.kind === 'asset' ? project.assets.find((a) => a.id === payload.assetId) : null;
  const cmd = dropCommand(payload, { time: clock.time, point: view.point(e), asset, hit });
  if (!cmd) {
    if (payload.kind === 'transition') toast('Drop a transition onto a clip on the stage.', { kind: 'info' });
    return;
  }
  try {
    const result = await command(cmd.name, cmd.params);
    if (result?.clipId && cmd.name !== 'set_transition') setSelection([result.clipId]);
  } catch (err) {
    toast(err.message, { kind: 'error' });
  }
}
