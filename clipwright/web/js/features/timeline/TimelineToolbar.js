// Timeline toolbar: tools, edit actions, snapping, markers, tracks and zoom.
import { html } from '../../lib/html.js';
import { clock } from '../../core/clock.js';
import { selectDuration, setLocal, setTimeline, store } from '../../core/store.js';
import { useStore } from '../../core/hooks.js';
import { IconButton, SegmentedControl, Slider, ToggleButton } from '../../ui/index.js';
import { addMarkerAtPlayhead, deleteClips, run, splitAtPlayhead } from './actions.js';
import { SLIDER_MAX, clampPps, fitPps, ppsToSlider, sliderToPps, zoomScroll } from './geometry.js';

const TOOLS = [
  { value: 'select', icon: 'pointer', ariaLabel: 'Select tool (V)' },
  { value: 'razor', icon: 'razor', ariaLabel: 'Razor tool (C)' },
  { value: 'hand', icon: 'grip', ariaLabel: 'Hand tool (H)' },
];

/** Zoom keeping the playhead in place when it is on screen, else the viewport centre (10.6). */
function zoomTo(nextPps) {
  const { pxPerSecond: pps, scrollX, viewportWidth = 0 } = store.getState().timeline;
  const next = clampPps(nextPps);
  const playheadPx = clock.time * pps - scrollX;
  const anchor = playheadPx >= 0 && playheadPx <= viewportWidth ? playheadPx : viewportWidth / 2;
  setTimeline({ pxPerSecond: next, scrollX: zoomScroll(scrollX, pps, next, anchor) });
}

function zoomToFit() {
  const state = store.getState();
  setTimeline({ pxPerSecond: fitPps(state.timeline.viewportWidth ?? 0, selectDuration(state)), scrollX: 0 });
}

export function TimelineToolbar() {
  const tool = useStore((s) => s.activeTool);
  const snapping = useStore((s) => s.snapping);
  const pps = useStore((s) => s.timeline.pxPerSecond);
  const hasSelection = useStore((s) => s.selection.length > 0);
  const hasProject = useStore((s) => !!s.project);

  return html`
    <div class="timeline-toolbar" role="toolbar" aria-label="Timeline tools">
      <${SegmentedControl} aria-label="Tool" value=${tool} onChange=${(activeTool) => setLocal({ activeTool })} options=${TOOLS} />
      <span class="divider divider--vertical" />
      <${IconButton} icon="split-playhead" label="Split at playhead" shortcut="S" disabled=${!hasProject} onClick=${splitAtPlayhead} />
      <${IconButton} icon="trash" label="Delete selection" shortcut="Del" disabled=${!hasSelection}
        onClick=${() => deleteClips(store.getState().selection)} />
      <span class="divider divider--vertical" />
      <${ToggleButton} icon="magnet" label=${snapping ? 'Snapping on' : 'Snapping off'} shortcut="N"
        pressed=${snapping} onChange=${(on) => setLocal({ snapping: on })} />
      <${IconButton} icon="marker" label="Add marker at playhead" shortcut="M" disabled=${!hasProject} onClick=${addMarkerAtPlayhead} />
      <${IconButton} icon="add-track" label="Add track" disabled=${!hasProject} onClick=${() => run('add_track', {})} />

      <div class="timeline-toolbar-end">
        <${IconButton} icon="zoom-out" label="Zoom out" shortcut="-" onClick=${() => zoomTo(pps / 1.5)} />
        <${Slider} class="timeline-zoom" min=${0} max=${SLIDER_MAX} value=${ppsToSlider(pps)}
          onInput=${(v) => zoomTo(sliderToPps(v))} aria-label="Timeline zoom" />
        <${IconButton} icon="zoom-in" label="Zoom in" shortcut="+" onClick=${() => zoomTo(pps * 1.5)} />
        <${IconButton} icon="zoom-fit" label="Zoom to fit" shortcut="Shift+Z" onClick=${zoomToFit} />
      </div>
    </div>
  `;
}
