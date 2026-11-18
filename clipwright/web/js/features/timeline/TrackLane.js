// One track lane: its clips (ghosts of dragged originals first) and transition chips.
import { html, useRef } from '../../lib/html.js';
import { Clip, TransitionMark } from './Clip.js';

/**
 * Clip vnodes are cached per clip and reused while nothing they show changed:
 * Preact skips re-rendering an identical vnode, so a drag or a selection change
 * only re-renders the clips it touches, even with hundreds on the timeline.
 */
function useClipNodes(clips, propsOf) {
  const cache = useRef(new Map());
  const next = new Map(); // only clips still on this lane, so a vnode is never reused after unmounting
  const nodes = clips.map((clip) => {
    const props = propsOf(clip);
    const prev = cache.current.get(clip.id);
    const same = prev && prev.clip === clip && Object.keys(props).every((k) => prev.props[k] === props[k]);
    const entry = same ? prev : { clip, props, node: html`<${Clip} key=${clip.id} clip=${clip} ...${props} />` };
    next.set(clip.id, entry);
    return entry.node;
  });
  cache.current = next;
  return nodes;
}

/**
 * track: draft-merged track; kind: cosmetic kind; selection: Set of ids; assets: id → asset;
 * ghosts: committed clips of this track being dragged (drawn at their original place);
 * fx: drag feedback ({moving, invalid, zone}); dropTarget: true when a library drop would land here.
 */
export function TrackLane({ track, index, kind, pps, selection, assets, ghosts, fx, dropTarget }) {
  const moving = fx?.moving;
  const clipNodes = useClipNodes(track.clips, (c) => {
    const isMoving = moving?.includes(c.id);
    return {
      pps,
      asset: c.assetId ? assets.get(c.assetId) : undefined,
      selected: selection.has(c.id),
      locked: track.locked,
      muted: track.muted && (c.type === 'video' || c.type === 'audio'),
      state: isMoving ? (fx.zone ? 'ghost' : 'dragging') : undefined,
      invalid: isMoving && fx.invalid,
    };
  });
  const transitions = [];
  for (const c of track.clips) {
    if (c.transitionIn) transitions.push({ clip: c, which: 'in', at: c.start + c.transitionIn.duration / 2, t: c.transitionIn });
    if (c.transitionOut) transitions.push({ clip: c, which: 'out', at: c.start + c.duration - c.transitionOut.duration / 2, t: c.transitionOut });
  }
  const classes = ['track-lane', `track-lane--${kind}`, track.locked && 'is-locked', track.hidden && 'is-hidden',
    dropTarget && 'is-drop-target'].filter(Boolean).join(' ');
  return html`
    <div class=${classes} data-index=${index} data-track-id=${track.id}>
      ${!fx?.zone && ghosts?.map((c) => html`<${Clip} key=${`ghost-${c.id}`} clip=${c} pps=${pps} state="ghost" />`)}
      ${clipNodes}
      ${transitions.map(({ clip, which, at, t }) => html`
        <${TransitionMark} key=${`${clip.id}-${which}`} at=${at} duration=${t.duration} type=${t.type} pps=${pps}
          which=${which} />
      `)}
    </div>
  `;
}
