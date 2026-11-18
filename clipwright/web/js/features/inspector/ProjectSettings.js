// Nothing selected: project settings (→ update_project) and a short summary.

import { html, useState } from '../../lib/html.js';
import { useStore } from '../../core/hooks.js';
import { timecode } from '../../core/format.js';
import { selectDuration, selectProject } from '../../core/store.js';
import { EmptyState, Field, Icon, NumberField, Section, Select, TextField } from '../../ui/index.js';
import { RESOLUTION_PRESETS, evenSize, fpsOptions, resolutionKey } from './values.js';
import { send } from './bind.js';
import { AlphaColor } from './controls.js';

const RESOLUTION_OPTIONS = [
  ...RESOLUTION_PRESETS.map((p) => ({ value: `${p.width}x${p.height}`, label: p.label })),
  { value: 'custom', label: 'Custom' },
];

const updateProject = (params) => send({ name: 'update_project', params });

export function ProjectSettings() {
  const project = useStore(selectProject);
  const duration = useStore(selectDuration);
  const [name, setName] = useState(null); // typing draft
  if (!project) return html`<${EmptyState} compact icon="loader" title="Connecting…" />`;
  const { width, height, fps } = project;
  const clipCount = project.tracks.reduce((n, t) => n + t.clips.length, 0);
  const pickResolution = (key) => {
    if (key === 'custom') return; // the W/H fields below are always editable
    const [w, h] = key.split('x').map(Number);
    updateProject({ width: w, height: h });
  };
  return html`
    <div class="panel-header inspector-header">
      <span class="clip-type-chip" aria-hidden="true"><${Icon} name="settings" size="sm" /></span>
      <div class="inspector-heading">
        <span class="panel-title">Project</span>
        <span class="panel-subtitle">Nothing selected</span>
      </div>
    </div>
    <div class="panel-body inspector-body">
      <div class="inspector-sections">
        <${Section} title="Project">
          <${Field} label="Name">
            <${TextField} value=${name ?? project.name} aria-label="Project name" onInput=${setName}
              onCommit=${(v) => { setName(null); if (v.trim() && v !== project.name) updateProject({ name: v.trim() }); }} />
          </${Field}>
          <${Field} label="Size">
            <${Select} value=${resolutionKey(width, height)} options=${RESOLUTION_OPTIONS} aria-label="Resolution preset"
              onChange=${pickResolution} />
          </${Field}>
          <div class="prop-grid">
            <${NumberField} label="W" value=${width} min=${16} max=${7680} step=${2} unit="px" aria-label="Frame width"
              onCommit=${(v) => updateProject({ width: evenSize(v, 16, 7680) })} />
            <${NumberField} label="H" value=${height} min=${16} max=${4320} step=${2} unit="px" aria-label="Frame height"
              onCommit=${(v) => updateProject({ height: evenSize(v, 16, 4320) })} />
          </div>
          <${Field} label="Frame rate">
            <${Select} value=${String(fps)} options=${fpsOptions(fps)} aria-label="Frame rate"
              onChange=${(v) => updateProject({ fps: Number(v) })} />
          </${Field}>
          <${Field} label="Backdrop">
            <${AlphaColor} value=${project.backgroundColor} label="Background colour" onInput=${() => {}}
              onCommit=${(backgroundColor) => updateProject({ backgroundColor })} />
          </${Field}>
        </${Section}>
        <${Section} title="Summary">
          <dl class="summary-list">
            <div><dt>Duration</dt><dd class="timecode">${timecode(duration, fps)}</dd></div>
            <div><dt>Tracks</dt><dd class="tnum">${project.tracks.length}</dd></div>
            <div><dt>Clips</dt><dd class="tnum">${clipCount}</dd></div>
            <div><dt>Assets</dt><dd class="tnum">${project.assets.length}</dd></div>
          </dl>
        </${Section}>
        <${EmptyState} compact icon="pointer" title="No clip selected"
          description="Select a clip on the timeline or stage to edit its properties." />
      </div>
    </div>
  `;
}
