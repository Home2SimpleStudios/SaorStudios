// Kitchen-sink page for the UI kit (kit.html). Renders every component and state
// in the current theme. Not part of the app; safe to extend when adding components.
import { html, render, useState } from './lib/html.js';
import {
  Button, IconButton, ToggleButton, Icon, ICON_NAMES, Switch, Checkbox, SegmentedControl, Tabs, Slider,
  NumberField, TextField, TextArea, Field, Select, ColorField, Section, Dialog, MenuList, MenuButton,
  openContextMenu, Tooltip, toast, ProgressBar, EmptyState, Kbd, Badge, KitHosts, toggleTheme, useTheme,
} from './ui/index.js';

const MENU = [
  { heading: 'Clip' },
  { label: 'Split at playhead', icon: 'split', shortcut: 'S' },
  { label: 'Duplicate', icon: 'copy', shortcut: 'Ctrl+D' },
  { label: 'Snapping', checked: true },
  { label: 'Disabled item', icon: 'lock', disabled: true },
  { separator: true },
  { label: 'Delete', icon: 'trash', shortcut: 'Del', danger: true },
];

function Block({ title, note, children, wide = false }) {
  return html`
    <section class=${`kit-block ${wide ? 'kit-block--wide' : ''}`}>
      <h2 class="kit-block-title">${title}</h2>
      ${note && html`<p class="kit-block-note">${note}</p>`}
      <div class="kit-block-body">${children}</div>
    </section>
  `;
}
const Row = ({ children }) => html`<div class="kit-row">${children}</div>`;

const SURFACES = ['--surface-0', '--bg', '--surface-1', '--surface-2', '--surface-3', '--surface-4'];
const TEXTS = ['--text', '--text-muted', '--text-subtle', '--text-disabled'];
const SIGNALS = ['--accent', '--focus-ring', '--playhead', '--marker', '--success', '--warning', '--danger', '--info', '--record', '--agent', '--snap-guide'];
const CLIP_TYPES = ['video', 'audio', 'image', 'text', 'shape'];

function Swatch({ name }) {
  return html`<div class="kit-swatch"><span class="kit-swatch-chip" style=${{ background: `var(${name})` }} /><code>${name}</code></div>`;
}

function Kit() {
  const theme = useTheme();
  const [sw, setSw] = useState(true);
  const [cb, setCb] = useState(true);
  const [seg, setSeg] = useState('mp4');
  const [tab, setTab] = useState('media');
  const [tab2, setTab2] = useState('all');
  const [tab3, setTab3] = useState('a');
  const [slider, setSlider] = useState(64);
  const [num, setNum] = useState(112);
  const [log, setLog] = useState([]);
  const [text, setText] = useState('Getting started');
  const [area, setArea] = useState('Multi-line text\ncontent');
  const [sel, setSel] = useState('1080');
  const [color, setColor] = useState('#ff8a3d');
  const [pressed, setPressed] = useState(true);
  const [dialog, setDialog] = useState(false);
  const pushLog = (kind) => (v, info) => setLog((l) => [`${kind}(${v}${info ? `, { via: '${info.via}' }` : ''})`, ...l].slice(0, 6));


  return html`
    <header class="kit-header">
      <div>
        <h1>Saor Studios UI kit</h1>
        <p class="text-muted">Every component and state in the <strong>${theme}</strong> theme. Source: <code>js/ui/</code>, styles: <code>css/components.css</code>. Contract: <code>docs/DESIGN.md</code>.</p>
      </div>
      <div class="kit-header-actions">
        <a href="./" class="btn btn--ghost btn--md">Open the editor</a>
        <${Button} icon=${theme === 'dark' ? 'sun' : 'moon'} onClick=${toggleTheme}>${theme === 'dark' ? 'Light' : 'Dark'} theme</${Button}>
      </div>
    </header>

    <main class="kit-grid">
      <${Block} title="Colour tokens" wide>
        <div class="kit-swatches">
          ${SURFACES.map((n) => html`<${Swatch} key=${n} name=${n} />`)}
          ${TEXTS.map((n) => html`<${Swatch} key=${n} name=${n} />`)}
          ${SIGNALS.map((n) => html`<${Swatch} key=${n} name=${n} />`)}
        </div>
      </${Block}>

      <${Block} title="Clip types" note="hue / bg / border / fg / detail — see --clip-{type}-*" wide>
        <div class="kit-cliptypes">
          ${CLIP_TYPES.map((t) => html`
            <div key=${t} class="kit-cliptype">
              <div class="kit-cliptype-chips">
                ${['', '-bg', '-border', '-fg', '-detail'].map((s) => html`<span key=${s} style=${{ background: `var(--clip-${t}${s})` }} title=${`--clip-${t}${s}`} />`)}
              </div>
              <code>--clip-${t}</code>
            </div>
          `)}
        </div>
      </${Block}>

      <${Block} title="Button">
        <${Row}>
          <${Button} variant="primary" icon="export">Export</${Button}>
          <${Button}>Secondary</${Button}>
          <${Button} variant="ghost">Ghost</${Button}>
          <${Button} variant="danger" icon="trash">Delete</${Button}>
        </${Row}>
        <${Row}>
          <${Button} variant="primary" size="sm">Small</${Button}>
          <${Button} size="lg" iconRight="chevron-down">Large</${Button}>
          <${Button} variant="primary" loading>Saving</${Button}>
          <${Button} disabled>Disabled</${Button}>
        </${Row}>
      </${Block}>

      <${Block} title="IconButton / ToggleButton" note="label → aria-label + tooltip; shortcut shown in tooltip">
        <${Row}>
          <${IconButton} icon="undo" label="Undo" shortcut="Ctrl+Z" />
          <${IconButton} icon="pointer" label="Active tool" active />
          <${IconButton} icon="settings" label="Secondary, md" variant="secondary" size="md" />
          <${IconButton} icon="play" label="Primary, lg" variant="primary" size="lg" />
          <${IconButton} icon="trash" label="Disabled" disabled />
        </${Row}>
        <${Row}>
          <${ToggleButton} icon="magnet" label="Snapping" pressed=${pressed} onChange=${setPressed} />
          <${ToggleButton} icon="volume" iconPressed="volume-off" tone="danger" label="Mute" pressed=${true} />
          <${ToggleButton} icon="lock" tone="warning" label="Lock" pressed=${true} />
          <${ToggleButton} icon="eye" iconPressed="eye-off" tone="neutral" label="Hide" pressed=${false} />
          <${ToggleButton} class="kf-toggle kf-toggle--none" icon="diamond" label="Keyframe: none" pressed=${false} />
          <${ToggleButton} class="kf-toggle kf-toggle--animated" icon="keyframe-add" label="Keyframe: animated" pressed=${false} />
          <${ToggleButton} class="kf-toggle" icon="diamond" iconPressed="keyframe" label="Keyframe: on" pressed=${true} />
        </${Row}>
      </${Block}>

      <${Block} title="Switch / Checkbox">
        <${Row}>
          <${Switch} checked=${sw} onChange=${setSw} aria-label="Demo switch" />
          <${Switch} checked=${false} aria-label="Off" />
          <${Switch} checked=${true} disabled aria-label="Disabled" />
        </${Row}>
        <${Switch} label="Labelled switch" checked=${sw} onChange=${setSw} />
        <${Row}>
          <${Checkbox} label="Checked" checked=${cb} onChange=${setCb} />
          <${Checkbox} label="Indeterminate" checked=${false} indeterminate />
          <${Checkbox} label="Disabled" checked=${false} disabled />
        </${Row}>
      </${Block}>

      <${Block} title="SegmentedControl">
        <${SegmentedControl} aria-label="Format" value=${seg} onChange=${setSeg} options=${[{ value: 'mp4', label: 'MP4' }, { value: 'webm', label: 'WebM' }, { value: 'gif', label: 'GIF' }]} />
        <${SegmentedControl} aria-label="Align" value="center" options=${[
          { value: 'left', icon: 'align-left', ariaLabel: 'Left' }, { value: 'center', icon: 'align-center', ariaLabel: 'Centre' }, { value: 'right', icon: 'align-right', ariaLabel: 'Right' },
        ]} />
        <${SegmentedControl} size="md" block aria-label="Quality" value="good" options=${[{ value: 'draft', label: 'Draft' }, { value: 'good', label: 'Good' }, { value: 'best', label: 'Best' }]} />
      </${Block}>

      <${Block} title="Tabs" note="variants: line · icon · pill">
        <${Tabs} idPrefix="k1" value=${tab3} onChange=${setTab3} items=${[{ id: 'a', label: 'Properties' }, { id: 'b', label: 'Keyframes', badge: 3 }, { id: 'c', label: 'Notes' }]} />
        <${Tabs} idPrefix="k2" variant="icon" value=${tab} onChange=${setTab} items=${[
          { id: 'media', label: 'Media', icon: 'clapperboard' }, { id: 'text', label: 'Text', icon: 'text' },
          { id: 'shapes', label: 'Shapes', icon: 'shape' }, { id: 'activity', label: 'Activity', icon: 'activity', dot: true },
        ]} />
        <${Tabs} idPrefix="k3" variant="pill" value=${tab2} onChange=${setTab2} items=${[{ id: 'all', label: 'All' }, { id: 'agent', label: 'Agent' }, { id: 'user', label: 'You' }]} />
      </${Block}>

      <${Block} title="NumberField" note="Drag the label to scrub (Shift ×10, Alt ×0.1). ↑/↓ step. onCommit(v, { via: scrub | type | step }). Event log below.">
        <div class="kit-fields">
          <${NumberField} label="Scale" value=${num} unit="%" min=${0} max=${400} onInput=${(v) => { setNum(v); pushLog('onInput')(v); }} onCommit=${pushLog('onCommit')} />
          <${NumberField} label="X" value=${1630} />
          <${NumberField} label=${html`<${Icon} name="rotate" size="sm" />`} value=${12.5} step=${0.1} unit="°" aria-label="Rotation" />
          <${NumberField} value=${0.8} step=${0.1} unit="s" aria-label="No label" />
          <${NumberField} label="W" value=${1920} unit="px" disabled />
        </div>
        <code class="kit-log">${log.length ? log.join('  ') : 'scrub or type to see onInput / onCommit'}</code>
      </${Block}>

      <${Block} title="Slider">
        <${Slider} value=${slider} onInput=${setSlider} aria-label="Demo slider" />
        <${Slider} value=${30} disabled aria-label="Disabled slider" />
      </${Block}>

      <${Block} title="TextField / TextArea / Select / ColorField">
        <div class="kit-fields">
          <${TextField} value=${text} onInput=${setText} aria-label="Text" />
          <${TextField} icon="search" placeholder="Search media" value="" aria-label="Search" suffix=${html`<${Kbd}>/</${Kbd}>`} />
          <${TextField} size="md" value="bad value" invalid aria-label="Invalid" />
          <${TextArea} value=${area} onInput=${setArea} rows=${2} aria-label="Text area" />
          <${Select} value=${sel} onChange=${setSel} aria-label="Resolution" options=${[{ value: '2160', label: '3840 × 2160' }, { value: '1080', label: '1920 × 1080' }, { value: '720', label: '1280 × 720' }]} />
          <${Select} variant="ghost" value="fit" aria-label="Zoom" options=${[{ value: 'fit', label: 'Fit' }, { value: '100', label: '100%' }]} />
          <${ColorField} value=${color} onInput=${setColor} aria-label="Colour" />
          <${ColorField} value="#3b6ef5" disabled aria-label="Disabled colour" />
        </div>
      </${Block}>

      <${Block} title="Field + Section" note="Inspector building blocks">
        <div class="kit-inspector inspector-body">
          <${Section} title="Transform" summary="112% · 0°" actions=${html`<${IconButton} icon="rotate" label="Reset" />`}>
            <${Field} label="Position" trailing=${html`<${ToggleButton} class="kf-toggle kf-toggle--animated" icon="keyframe-add" label="Add keyframe" pressed=${false} />`}>
              <${NumberField} label="X" value=${1630} /><${NumberField} label="Y" value=${774} />
            </${Field}>
            <${Field} label="Opacity" hint="Hint text sits under the control.">
              <${Slider} value=${80} aria-label="Opacity" />
            </${Field}>
          </${Section}>
          <${Section} title="Crop" defaultOpen=${false} summary="0 · 120 · 0 · 0"><p>Hidden</p></${Section}>
        </div>
      </${Block}>

      <${Block} title="Menu / ContextMenu" note="Right-click the box, or use the button. Inline MenuList shown for reference.">
        <${Row}>
          <div class="kit-context-target" onContextMenu=${(e) => openContextMenu(e, MENU)}>Right-click me</div>
          <${MenuButton} label="Open menu" items=${MENU} align="start" />
        </${Row}>
        <${MenuList} items=${MENU} />
      </${Block}>

      <${Block} title="Tooltip / Kbd / Badge">
        <${Row}>
          <${Tooltip} label="Tooltip on any element" shortcut="Ctrl+K"><span class="kit-chip">Hover me</span></${Tooltip}>
          <${Kbd}>S</${Kbd}>
          <${Kbd} keys=${['Ctrl', 'Shift', 'Z']} />
        </${Row}>
        <${Row}>
          <${Badge}>Neutral</${Badge}>
          <${Badge} tone="accent">Open</${Badge}>
          <${Badge} tone="success" icon="check">Saved</${Badge}>
          <${Badge} tone="warning">Proxy</${Badge}>
          <${Badge} tone="danger">Offline</${Badge}>
          <${Badge} tone="info">Beta</${Badge}>
        </${Row}>
        <${Row}>
          <span class="kit-chip"><span class="status-dot status-dot--agent is-live" /> agent acting</span>
          <span class="kit-chip"><span class="status-dot status-dot--record is-live" /> recording</span>
          <span class="kit-chip"><span class="status-dot" /> idle</span>
        </${Row}>
      </${Block}>

      <${Block} title="Toast / Dialog">
        <${Row}>
          <${Button} onClick=${() => toast('Project saved')}>Info</${Button}>
          <${Button} onClick=${() => toast('Exported product-demo.mp4', { kind: 'success', title: 'Export complete', action: { label: 'Show' } })}>Success</${Button}>
          <${Button} onClick=${() => toast('Proxy files are still generating', { kind: 'warning' })}>Warning</${Button}>
          <${Button} onClick=${() => toast('Could not read voiceover.wav', { kind: 'error', duration: 0 })}>Error (sticky)</${Button}>
          <${Button} onClick=${() => toast('Split screen-recording.mp4 at 00:20', { kind: 'agent', title: 'Claude', action: { label: 'Undo' } })}>Agent</${Button}>
        </${Row}>
        <${Button} variant="primary" onClick=${() => setDialog(true)}>Open dialog</${Button}>
        <${Dialog}
          open=${dialog}
          onClose=${() => setDialog(false)}
          title="Delete track?"
          description="“Annotations” and its 3 clips will be removed."
          icon="trash"
          size="sm"
          footer=${html`<${Button} variant="ghost" onClick=${() => setDialog(false)}>Cancel</${Button}><${Button} variant="danger" onClick=${() => { setDialog(false); toast('Track deleted', { action: { label: 'Undo' } }); }}>Delete track</${Button}>`}
        >
          <p class="text-muted">You can undo this with <${Kbd} keys=${['Ctrl', 'Z']} />.</p>
          <div style=${{ marginTop: '12px' }}><${MenuButton} label="Menus work inside dialogs" items=${MENU} align="start" /></div>
        </${Dialog}>
      </${Block}>

      <${Block} title="ProgressBar">
        <${ProgressBar} value=${0.42} showValue label="Export" />
        <${ProgressBar} value=${1} tone="success" showValue label="Done" />
        <${ProgressBar} value=${null} label="Indeterminate" />
        <${ProgressBar} value=${0.7} size="sm" tone="danger" label="Small" />
      </${Block}>

      <${Block} title="EmptyState">
        <div class="kit-empty">
          <${EmptyState} icon="clapperboard" title="No media yet" description="Import video, audio or images, or record your screen." action=${html`<${Button} variant="primary" icon="upload">Import media</${Button}>`} />
        </div>
        <${EmptyState} compact icon="pointer" title="No clip selected" description="Select a clip to edit its properties." />
      </${Block}>

      <${Block} title=${`Icons (${ICON_NAMES.length})`} wide>
        <div class="kit-icons">
          ${ICON_NAMES.map((n) => html`<div key=${n} class="kit-icon" title=${n}><${Icon} name=${n} /><span>${n}</span></div>`)}
        </div>
      </${Block}>
    </main>
    <${KitHosts} />
  `;
}

render(html`<${Kit} />`, document.getElementById('app'));
