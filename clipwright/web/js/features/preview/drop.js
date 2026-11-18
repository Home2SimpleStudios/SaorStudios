// Library drops on the stage (ARCHITECTURE 10.7): payload -> one command.
// Pure; tested in tests/js/preview.test.js.

import { clipEnd } from '../../core/timing.js';

/** Payload kinds the stage accepts (OS file drops are handled by the app-wide upload). */
export const accepts = (payload) => ['asset', 'text', 'shape', 'transition'].includes(payload?.kind);

/**
 * Command for a drop at clock time `time` and project point `point`.
 * `asset` is the dropped asset (for asset payloads), `hit` the clip under the
 * pointer (for transitions). Returns {name, params} or null when nothing applies.
 */
export function dropCommand(payload, { time, point, asset, hit }) {
  const at = { x: Math.round(point.x), y: Math.round(point.y) };
  switch (payload?.kind) {
    case 'asset': {
      if (!asset) return null;
      const visual = asset.kind === 'video' || asset.kind === 'image';
      return { name: 'add_clip', params: { assetId: asset.id, start: time, ...(visual ? { props: at } : {}) } };
    }
    case 'text':
      return { name: 'add_text', params: { ...payload.params, start: time, ...at } };
    case 'shape':
      return { name: 'add_shape', params: { ...payload.params, start: time, ...at } };
    case 'transition': {
      if (!hit) return null;
      // The stage has no clip halves in time, so use the playhead: first half -> in, second -> out.
      const which = time < (hit.start + clipEnd(hit)) / 2 ? 'in' : 'out';
      const duration = Math.min(payload.duration ?? 0.5, hit.duration);
      return { name: 'set_transition', params: { clipId: hit.id, which, type: payload.type, duration } };
    }
    default:
      return null;
  }
}
