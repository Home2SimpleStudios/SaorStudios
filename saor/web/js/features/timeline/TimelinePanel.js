// The timeline panel: toolbar, one scroll container with a sticky ruler and
// sticky track headers, lanes of DOM clips, and an overlay (playhead, marker
// lines, marquee, snap guide, drop ghosts). Everything comes from the store
// (drafts merged) and the clock. This file is layout and wiring: scroll sync
// and the view live in viewport.js, the playhead in playhead.js, input in
// bodyInput.js and the gesture modules, library drops in drops.js.
import { html, useEffect, useMemo, useRef, useState } from '../../lib/html.js';
import { useStore } from '../../core/hooks.js';
import { selectDuration, selectProject } from '../../core/store.js';
import { Button, EmptyState } from '../../ui/index.js';
import { run } from './actions.js';
import { bodyHandlers } from './bodyInput.js';
import { dropHandlers } from './drops.js';
import { tickSpacing } from './geometry.js';
import { displayTracks, trackKind } from './layout.js';
import { Overlay } from './Overlay.js';
import { usePlayhead } from './playhead.js';
import { Ruler } from './Ruler.js';
import { TimelineToolbar } from './TimelineToolbar.js';
import { DeleteTrackDialog, TrackHeader } from './TrackHeader.js';
import { TrackLane } from './TrackLane.js';
import { useScrollSync, useTimelineView } from './viewport.js';

const EMPTY = [];

export function TimelinePanel() {
  const project = useStore(selectProject);
  const tool = useStore((s) => s.activeTool);
  const pps = useStore((s) => s.timeline.pxPerSecond);
  const viewportWidth = useStore((s) => s.timeline.viewportWidth ?? 0);
  const drag = useStore((s) => s.drag ?? null);
  const duration = useStore(selectDuration);

  const [fx, setFxState] = useState(null); // drag feedback from gestures and drops
  const [renamingMarker, setRenamingMarker] = useState(null);
  const [deletingTrack, setDeletingTrack] = useState(null);
  const [scroller, setScroller] = useState(null);
  const overlayRef = useRef(null);
  const zoneRef = useRef(null);
  const lineRef = useRef(null);
  const headRef = useRef(null);
  const timecodeRef = useRef(null);
  const razorRef = useRef(null);

  const fps = project?.fps ?? 30;
  const live = useRef({});
  live.current = { pps, fps, scroller };
  const contentW = Math.ceil(duration * pps + Math.max(viewportWidth, 200));

  const view = useTimelineView({ live, overlayRef, zoneRef, setFxState });
  const onScroll = useScrollSync({ live, scroller, pps, contentW });
  usePlayhead({ lineRef, headRef, timecodeRef, live, deps: [pps, fps, !!project] });
  const drops = useMemo(() => dropHandlers(view), [view]);
  useEffect(() => { if (!drag) drops.clear(); }, [drag]);
  const input = bodyHandlers({ view, tool, razorLine: () => razorRef.current, onRenameMarker: setRenamingMarker });

  const tracks = project?.tracks ?? EMPTY;
  const markers = project?.markers ?? EMPTY;
  const zoneActive = fx?.zone === 'top' || (fx?.zone && !tracks.length);
  // Ghosts of a move into a new-track zone get their box at render time; drop ghosts carry one.
  const ghosts = fx?.zoneGhosts?.map((g) => (g.top === undefined ? { ...view.ghostBox({ zone: fx.zone }), ...g } : g));
  const onRenameDone = (m, label) => {
    setRenamingMarker(null);
    if (label !== null && label !== m.label) run('update_marker', { markerId: m.id, patch: { label } });
  };

  return html`
    <section class="panel timeline" aria-label="Timeline">
      <${TimelineToolbar} />
      <div
        class=${`timeline-body tool-${tool}`}
        ref=${setScroller}
        tabindex="-1"
        style=${{ '--pps': `${pps}px`, '--content-w': `${contentW}px`, '--grid-px': `${tickSpacing(pps, fps).major * pps}px` }}
        onScroll=${onScroll}
        ...${input}
        onDragOver=${drops.onDragOver}
        onDragLeave=${drops.onDragLeave}
        onDrop=${drops.onDrop}
      >
        <div class="timeline-grid">
          <div class="timeline-corner"><span class="timecode" ref=${timecodeRef} /></div>
          <${Ruler} scroller=${scroller} width=${viewportWidth} pps=${pps} fps=${fps} markers=${markers}
            markerDraft=${fx?.markerDraft} renamingMarker=${renamingMarker} onRenameDone=${onRenameDone} headRef=${headRef} />
          <div class="track-zone-header" aria-hidden="true" />
          <div ref=${zoneRef} class=${`track-zone ${zoneActive ? 'is-drop-target' : ''}`} aria-hidden="true">
            ${zoneActive && html`<span class="track-zone-hint">New track</span>`}
          </div>
          <${TrackRows} tracks=${tracks} pps=${pps} fx=${fx} onConfirmDelete=${setDeletingTrack} />
          <${Overlay} overlayRef=${overlayRef} razorRef=${razorRef} lineRef=${lineRef}
            markers=${markers} pps=${pps} fx=${fx} ghosts=${ghosts} />
        </div>
        ${project && !tracks.length && html`<${EmptyTimeline} />`}
      </div>
      <${DeleteTrackDialog} track=${deletingTrack} onClose=${() => setDeletingTrack(null)} />
    </section>
  `;
}

/**
 * Header + lane per track, top layer first (a fragment: the rows are grid children).
 * Track kinds come from the committed project so row heights never change mid-drag.
 */
function TrackRows({ tracks, pps, fx, onConfirmDelete }) {
  const committed = useStore((s) => s.project);
  const selection = useStore((s) => s.selection);
  const assetList = useStore((s) => selectProject(s)?.assets);
  const kinds = useMemo(() => new Map((committed?.tracks ?? []).map((t) => [t.id, trackKind(t)])), [committed]);
  const assets = useMemo(() => new Map((assetList ?? []).map((a) => [a.id, a])), [assetList]);
  const selected = useMemo(() => new Set(selection), [selection]);
  // Committed copies of the clips being moved, drawn as ghosts at their original place.
  const ghostsByTrack = useMemo(() => {
    if (!fx?.moving || fx.zone || !committed) return null;
    const ids = new Set(fx.moving);
    return new Map(committed.tracks.map((t) => [t.id, t.clips.filter((c) => ids.has(c.id))]));
  }, [fx?.moving, fx?.zone, committed]);

  return displayTracks(tracks).map(({ track, index }) => {
    const kind = kinds.get(track.id) ?? 'empty';
    return html`
      <${TrackHeader} key=${`h-${track.id}`} track=${track} index=${index} count=${tracks.length}
        kind=${kind} onConfirmDelete=${onConfirmDelete} />
      <${TrackLane} key=${`l-${track.id}`} track=${track} index=${index} kind=${kind}
        pps=${pps} selection=${selected} assets=${assets} ghosts=${ghostsByTrack?.get(track.id)} fx=${fx}
        dropTarget=${fx?.dropIndex === index} />
    `;
  });
}

/** Zero tracks: invite a drop. */
function EmptyTimeline() {
  return html`
    <div class="timeline-empty">
      <${EmptyState} compact icon="layers" title="The timeline is empty"
        description="Drag media, text or shapes here from the library, or add a track."
        action=${html`<${Button} class="timeline-empty-action" size="sm" icon="add-track"
          onClick=${() => run('add_track', {})}>Add track</${Button}>`} />
    </div>
  `;
}
