// Library items as drag sources and click-to-add (ARCHITECTURE 10.7).
import { command } from '../../core/api.js';
import { clock } from '../../core/clock.js';
import { setLocal, setSelection } from '../../core/store.js';
import { toast } from '../../ui/index.js';

export const DRAG_TYPE = 'application/x-clipwright';

/** Props that make an element a drag source for `payload` (or a function returning it at drag time). */
export function dragSource(payload) {
  return {
    draggable: true,
    onDragStart: (e) => {
      const data = typeof payload === 'function' ? payload() : payload;
      e.dataTransfer.setData(DRAG_TYPE, JSON.stringify(data));
      e.dataTransfer.effectAllowed = 'copy';
      // Targets read state.drag: browsers hide getData() during dragover.
      setLocal({ drag: data });
    },
    onDragEnd: () => setLocal({ drag: null }),
  };
}

/** The drop command for a payload, run at the playhead with no trackId (the server picks a track). */
export async function addAtPlayhead(payload) {
  const start = clock.time;
  const [name, params] = payload.kind === 'asset' ? ['add_clip', { assetId: payload.assetId, start }]
    : payload.kind === 'text' ? ['add_text', { ...payload.params, start }]
      : ['add_shape', { ...payload.params, start }];
  try {
    const result = await command(name, params);
    setSelection([result.clipId]);
  } catch (err) {
    toast(err.message, { kind: 'error' });
  }
}
