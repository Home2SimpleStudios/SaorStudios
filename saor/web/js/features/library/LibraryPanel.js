// Library panel: tabs (media, text, shapes, transitions, activity) + the agent card.
// The current tab is shared state (`libraryTab`) so the top bar can open Activity.
import { html, useRef } from '../../lib/html.js';
import { IconButton, Tabs } from '../../ui/index.js';
import { useAgentPresence, useStore } from '../../core/hooks.js';
import { setLocal } from '../../core/store.js';
import { MediaGrid, pickAndImport } from './MediaGrid.js';
import { ShapePresets, TextPresets, TransitionPresets } from './PresetGrids.js';
import { ActivityFeed } from './ActivityFeed.js';
import { AgentCard } from './AgentCard.js';

const TABS = [
  { id: 'media', label: 'Media', icon: 'clapperboard' },
  { id: 'text', label: 'Text', icon: 'text' },
  { id: 'shapes', label: 'Shapes', icon: 'shape' },
  { id: 'transitions', label: 'Transitions', icon: 'transition' },
  { id: 'activity', label: 'Activity', icon: 'activity' },
];

export function LibraryPanel() {
  const tab = useStore((s) => s.libraryTab);
  const presence = useAgentPresence();
  const body = useRef(null);
  const active = TABS.find((t) => t.id === tab) ?? TABS[0];
  // The Activity tab shows a live dot while the agent is acting and the tab is not open.
  const items = TABS.map((t) => (t.id === 'activity' && presence === 'acting' && tab !== 'activity' ? { ...t, dot: true } : t));

  return html`
    <aside class="panel library" aria-label="Library">
      <div class="panel-header library-tabs">
        <${Tabs} items=${items} value=${active.id} onChange=${(id) => setLocal({ libraryTab: id })}
          variant="icon" idPrefix="library" aria-label="Library sections" />
      </div>
      <div class="library-subheader">
        <span class="panel-title">${active.label}</span>
        <div class="panel-header-actions">
          ${active.id === 'media' && html`<${IconButton} icon="upload" label="Import media" onClick=${pickAndImport} />`}
        </div>
      </div>
      <div ref=${body} class="panel-body library-body" role="tabpanel" id=${`library-panel-${active.id}`}
        aria-labelledby=${`library-tab-${active.id}`}>
        ${active.id === 'media' && html`<${MediaGrid} />`}
        ${active.id === 'text' && html`<${TextPresets} />`}
        ${active.id === 'shapes' && html`<${ShapePresets} />`}
        ${active.id === 'transitions' && html`<${TransitionPresets} />`}
        ${active.id === 'activity' && html`<${ActivityFeed} scroller=${body} />`}
      </div>
      <${AgentCard} detailed=${active.id === 'activity'} />
    </aside>
  `;
}
