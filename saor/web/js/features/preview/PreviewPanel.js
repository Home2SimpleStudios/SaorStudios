// Preview panel: header (format badge, guide toggles), the stage and the transport.

import { useStore } from '../../core/hooks.js';
import { html, useEffect, useRef, useState } from '../../lib/html.js';
import { Badge, EmptyState, ToggleButton } from '../../ui/index.js';
import { unlockAudio } from './audio.js';
import { Transport } from './Transport.js';
import { Viewport } from './Viewport.js';

const selectFormat = (s) => (s.project ? { width: s.project.width, height: s.project.height, fps: s.project.fps } : null);

export function PreviewPanel() {
  const format = useStore(selectFormat);
  const [zoom, setZoom] = useState('fit');
  const [grid, setGrid] = useState(false);
  const [safe, setSafe] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);
  const panelRef = useRef(null);

  useEffect(() => {
    // Browsers only start audio after a user gesture; any press or key in the page counts.
    // (Not a shortcut handler: it never acts on the key.)
    document.addEventListener('pointerdown', unlockAudio, true);
    document.addEventListener('keydown', unlockAudio, true);
    const onFullscreen = () => setFullscreen(document.fullscreenElement === panelRef.current);
    document.addEventListener('fullscreenchange', onFullscreen);
    return () => {
      document.removeEventListener('pointerdown', unlockAudio, true);
      document.removeEventListener('keydown', unlockAudio, true);
      document.removeEventListener('fullscreenchange', onFullscreen);
    };
  }, []);

  const toggleFullscreen = () => {
    if (document.fullscreenElement) document.exitFullscreen();
    else panelRef.current.requestFullscreen?.();
  };

  return html`
    <section class="panel preview" aria-label="Preview" ref=${panelRef}>
      <div class="panel-header">
        <span class="panel-title">Preview</span>
        ${format && html`<${Badge} class="tnum">${format.width}×${format.height} · ${format.fps} fps</${Badge}>`}
        <div class="panel-header-actions">
          <${ToggleButton} icon="grid" label="Show grid" pressed=${grid} onChange=${setGrid} />
          <${ToggleButton} icon="zoom-fit" label="Show safe areas" pressed=${safe} onChange=${setSafe} />
        </div>
      </div>
      ${format
        ? html`<${Viewport} zoom=${zoom === 'fit' ? 'fit' : Number(zoom)} grid=${grid} safe=${safe} />`
        : html`<div class="preview-viewport"><${EmptyState} icon="monitor" title="Connecting…" compact /></div>`}
      <${Transport} zoom=${zoom} onZoom=${setZoom} fullscreen=${fullscreen} onFullscreen=${toggleFullscreen} />
    </section>
  `;
}
