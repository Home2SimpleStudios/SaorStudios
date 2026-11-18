// The app shell: connects to the server, lays out the features in the grid with
// resizable panels, mounts the kit hosts, the dialogs and the global keymap.
import { html, render, useEffect, useErrorBoundary, useState } from './lib/html.js';
import { Button, EmptyState, KitHosts, Splitter, toast, tokenPx } from './ui/index.js';
import { connect } from './core/api.js';
import { loadFonts } from './core/fonts.js';
import { useStore } from './core/hooks.js';
import { installShortcuts } from './shortcuts.js';
import { TopBar } from './features/topbar/index.js';
import { LibraryPanel } from './features/library/index.js';
import { Dialogs } from './features/dialogs/index.js';
import { PreviewPanel } from './features/preview/index.js';
import { InspectorPanel } from './features/inspector/index.js';
import { TimelinePanel } from './features/timeline/index.js';

// ---- Panel sizes: CSS tokens by default, then whatever the user dragged (persisted).

const SIZES_KEY = 'clipwright.panels';
const SIZE_TOKENS = { library: '--library-w', inspector: '--inspector-w', timeline: '--timeline-h' };
const defaultSize = (key) => tokenPx(SIZE_TOKENS[key]);

function loadSizes() {
  try { return JSON.parse(localStorage.getItem(SIZES_KEY)) || {}; } catch { return {}; }
}

function usePanelSizes() {
  const [sizes, setSizes] = useState(loadSizes);
  useEffect(() => {
    try { localStorage.setItem(SIZES_KEY, JSON.stringify(sizes)); } catch { /* private mode */ }
  }, [sizes]);
  const size = (key) => sizes[key] ?? defaultSize(key);
  const change = (key) => (px) => setSizes((s) => ({ ...s, [key]: px }));
  const reset = (key) => () => setSizes(({ [key]: _, ...rest }) => rest);
  // Only overridden sizes go inline, so untouched panels keep following the responsive tokens.
  const style = Object.fromEntries(Object.entries(sizes).map(([k, px]) => [SIZE_TOKENS[k], `${px}px`]));
  return { size, change, reset, style };
}

// ---- Each panel renders behind its own error boundary, so a crash in one panel
// shows an error with a Reload button instead of blanking the whole app.

function PanelBoundary({ area, title, children }) {
  const [error] = useErrorBoundary((err) => console.error(`${title} panel crashed:`, err));
  if (!error) return children;
  return html`
    <section class=${`panel ${area} panel--failed`} aria-label=${title}>
      <${EmptyState} icon="warning" title=${`${title} stopped working`} description=${String(error.message || error)}
        action=${html`<${Button} size="sm" icon="rotate" onClick=${() => location.reload()}>Reload</${Button}>`} />
    </section>
  `;
}

// ---- Connection state

function ConnectionBanner() {
  const connection = useStore((s) => s.connection);
  const hadProject = useStore((s) => s.project !== null);
  if (connection === 'open') return null;
  return html`
    <div class=${`connection-banner ${hadProject ? 'is-lost' : ''}`} role="status">
      <span class="spin connection-banner-spinner" aria-hidden="true" />
      ${hadProject
        ? 'Connection to the Clipwright server lost — reconnecting… Edits are paused.'
        : 'Connecting to the Clipwright server…'}
    </div>
  `;
}

function App() {
  const panels = usePanelSizes();
  useEffect(installShortcuts, []);

  return html`
    <div class="app" style=${panels.style}>
      <${TopBar} />
      <${PanelBoundary} area="library" title="Library"><${LibraryPanel} /></${PanelBoundary}>
      <${Splitter} class="splitter--library" orientation="vertical" label="Resize library"
        value=${panels.size('library')} min=${220} max=${480}
        onChange=${panels.change('library')} onReset=${panels.reset('library')} />
      <${PanelBoundary} area="preview" title="Preview"><${PreviewPanel} /></${PanelBoundary}>
      <${Splitter} class="splitter--inspector" orientation="vertical" label="Resize inspector" reverse
        value=${panels.size('inspector')} min=${248} max=${480}
        onChange=${panels.change('inspector')} onReset=${panels.reset('inspector')} />
      <${PanelBoundary} area="inspector" title="Inspector"><${InspectorPanel} /></${PanelBoundary}>
      <${Splitter} class="splitter--timeline" orientation="horizontal" label="Resize timeline" reverse
        value=${panels.size('timeline')} min=${180} max=${640}
        onChange=${panels.change('timeline')} onReset=${panels.reset('timeline')} />
      <${PanelBoundary} area="timeline" title="Timeline"><${TimelinePanel} /></${PanelBoundary}>
      <${Dialogs} />
      <${ConnectionBanner} />
      <${KitHosts} />
    </div>
  `;
}

connect();
loadFonts().catch((err) => {
  // Text clips then draw with a system fallback font in the preview; export is unaffected.
  console.warn('Fonts not loaded:', err.message);
  toast(`Could not load the text fonts: ${err.message}`, { kind: 'warning' });
});
render(html`<${App} />`, document.getElementById('app'));
