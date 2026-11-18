// Transport row: frame stepping, play/pause, timecode, preview volume, zoom, fullscreen.
// The current timecode is written through a ref from the clock (no per-frame renders).

import { clock } from '../../core/clock.js';
import { timecode } from '../../core/format.js';
import { useStore } from '../../core/hooks.js';
import { selectDuration } from '../../core/store.js';
import { frameIndex, frameTime } from '../../core/timing.js';
import { html, useEffect, useRef, useState } from '../../lib/html.js';
import { Icon, IconButton, Select, Slider, ToggleButton } from '../../ui/index.js';
import { setMasterLevel, unlockAudio } from './audio.js';

const ZOOM_OPTIONS = [
  { value: 'fit', label: 'Fit' },
  { value: '0.5', label: '50%' },
  { value: '1', label: '100%' },
  { value: '2', label: '200%' },
];

/** Step whole frames from the frame currently shown (pauses playback). */
function stepFrames(n, fps) {
  clock.pause();
  clock.seek(frameTime(Math.max(0, frameIndex(clock.time, fps) + n), fps));
}

/**
 * @param {object} p
 * @param {string} p.zoom            'fit' | '0.5' | '1' | '2'
 * @param {(z:string)=>void} p.onZoom
 * @param {boolean} p.fullscreen
 * @param {()=>void} p.onFullscreen
 */
export function Transport({ zoom, onZoom, fullscreen, onFullscreen }) {
  const fps = useStore((s) => s.project?.fps ?? 30);
  const duration = useStore(selectDuration);
  const [playing, setPlaying] = useState(clock.playing);
  const [volume, setVolume] = useState(1);
  const [muted, setMuted] = useState(false);
  const currentRef = useRef(null);
  const fpsRef = useRef(fps);
  fpsRef.current = fps;

  useEffect(() => {
    const update = (time, isPlaying) => {
      if (currentRef.current) currentRef.current.textContent = timecode(time, fpsRef.current);
      setPlaying(isPlaying); // Preact skips the render when unchanged
    };
    update(clock.time, clock.playing);
    return clock.subscribe(update);
  }, []);
  useEffect(() => { if (currentRef.current) currentRef.current.textContent = timecode(clock.time, fps); }, [fps]);
  useEffect(() => setMasterLevel(volume, muted), [volume, muted]);

  const togglePlay = () => {
    unlockAudio();
    clock.toggle();
  };

  return html`
    <div class="transport" role="toolbar" aria-label="Playback">
      <div class="transport-side">
        <span class="transport-timecode timecode">
          <span class="transport-current" ref=${currentRef}>${timecode(0, fps)}</span>
          <span class="transport-sep">/</span>
          <span class="transport-total">${timecode(duration, fps)}</span>
        </span>
      </div>
      <div class="transport-controls">
        <${IconButton} icon="skip-back" label="Go to start" shortcut="Home" onClick=${() => clock.seek(0)} />
        <${IconButton} icon="step-back" label="Previous frame" shortcut="←" onClick=${() => stepFrames(-1, fps)} />
        <button
          type="button" class="transport-play" onClick=${togglePlay}
          aria-label=${playing ? 'Pause' : 'Play'} data-tooltip=${playing ? 'Pause' : 'Play'} data-tooltip-kbd="Space"
        >
          <${Icon} name=${playing ? 'pause' : 'play'} />
        </button>
        <${IconButton} icon="step-forward" label="Next frame" shortcut="→" onClick=${() => stepFrames(1, fps)} />
        <${IconButton} icon="skip-forward" label="Go to end" shortcut="End" onClick=${() => clock.seek(duration)} />
      </div>
      <div class="transport-side transport-side--end">
        <${ToggleButton}
          icon="volume" iconPressed="volume-off" tone="neutral" label=${muted ? 'Unmute preview' : 'Mute preview'}
          pressed=${muted} onChange=${setMuted}
        />
        <${Slider}
          class="transport-volume" aria-label="Preview volume" min=${0} max=${1} step=${0.01}
          value=${muted ? 0 : volume} onInput=${(v) => { setVolume(v); setMuted(false); }}
        />
        <${Select} variant="ghost" aria-label="Preview zoom" value=${zoom} onChange=${onZoom} options=${ZOOM_OPTIONS} />
        <${IconButton}
          icon=${fullscreen ? 'exit-fullscreen' : 'fullscreen'} label=${fullscreen ? 'Exit fullscreen' : 'Fullscreen preview'}
          onClick=${onFullscreen}
        />
      </div>
    </div>
  `;
}
