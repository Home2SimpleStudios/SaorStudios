// Top bar: brand, project name, undo/redo, save state, agent presence, theme,
// overflow menu, Record and Export.
import { html, useEffect, useRef, useState } from '../../lib/html.js';
import { Button, IconButton, Icon, MenuButton, toggleTheme, useTheme, toast } from '../../ui/index.js';
import { command } from '../../core/api.js';
import { useAgentPresence, useStore } from '../../core/hooks.js';
import { shortcutLabel as kbd } from '../../core/keys.js';
import { setLocal } from '../../core/store.js';

const openDialog = (dialog) => () => setLocal({ dialog });
const showActivity = () => setLocal({ libraryTab: 'activity' });
// The Activity tab's card has the setup command; unfold the card if the user folded it away.
const connectAgent = () => setLocal({ libraryTab: 'activity', agentCardOpen: true });

/** Saor Studios mark: an "S" drawn as one ribbon through three timeline rows.
 *  Theme-aware (uses --accent / --text-on-accent); same shape as assets/favicon.svg. */
function LogoMark({ size = 24 }) {
  return html`
    <svg class="logo-mark" width=${size} height=${size} viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="8" class="logo-mark-tile" />
      <path class="logo-mark-ribbon" d="M22 9.5H13.25a3.25 3.25 0 0 0 0 6.5h5.5a3.25 3.25 0 0 1 0 6.5H10" />
    </svg>
  `;
}

/** Inline-editable project name: Enter/blur renames (update_project), Escape reverts. */
function ProjectName() {
  const name = useStore((s) => s.project?.name ?? '');
  const [value, setValue] = useState(name);
  const editing = useRef(false);
  useEffect(() => { if (!editing.current) setValue(name); }, [name]);

  const commit = async () => {
    editing.current = false;
    const next = value.trim();
    if (!next || next === name) { setValue(name); return; }
    try {
      await command('update_project', { name: next });
    } catch (err) {
      setValue(name);
      toast(err.message, { kind: 'error' });
    }
  };

  return html`
    <div class="project-name">
      <input
        class="project-name-input"
        value=${value}
        aria-label="Project name"
        spellcheck="false"
        maxlength="200"
        disabled=${!name}
        style=${{ width: `${Math.min(40, Math.max(8, value.length + 1))}ch` }}
        onFocus=${() => { editing.current = true; }}
        onInput=${(e) => setValue(e.currentTarget.value)}
        onBlur=${() => commit()}
        onKeyDown=${(e) => {
          if (e.key === 'Enter') e.currentTarget.blur();
          if (e.key === 'Escape') { setValue(name); editing.current = false; e.currentTarget.blur(); }
        }}
      />
      <${IconButton} icon="chevron-down" label="Projects" shortcut=${kbd('projects')} tooltipSide="bottom"
        onClick=${openDialog('projects')} />
    </div>
  `;
}

/** The server autosaves every command before it answers, so "saved" is honest once nothing is in flight. */
function SaveState() {
  const connection = useStore((s) => s.connection);
  const pending = useStore((s) => s.pending);
  const [icon, text, cls, title] = connection !== 'open'
    ? ['warning', 'Offline', 'is-error', 'Not connected to the Saor Studios server; changes cannot be saved']
    : pending > 0
      ? ['loader', 'Saving…', 'is-saving', 'Saving your change']
      : ['cloud-check', 'Saved', '', 'Every change is saved to disk automatically'];
  return html`
    <span class=${`save-state ${cls}`} title=${title} role="status">
      <${Icon} name=${icon} size="sm" class=${icon === 'loader' ? 'spin' : ''} />
      <span>${text}</span>
    </span>
  `;
}

const PRESENCE_TEXT = {
  disconnected: 'No agent active',
  connected: 'Agent active',
  acting: 'Agent is editing',
};

/** Agent presence pill (ARCHITECTURE 10.10, by recency: MCP has no session); click shows the Activity tab. */
function AgentPill() {
  const status = useAgentPresence();
  const previous = useRef(status);
  useEffect(() => {
    if (previous.current === 'disconnected' && status === 'acting') {
      toast('An agent started editing this project.', {
        kind: 'agent', title: 'Agent is editing', action: { label: 'View activity', onClick: showActivity },
      });
    }
    previous.current = status;
  }, [status]);

  const text = PRESENCE_TEXT[status];
  const dot = ['status-dot', status !== 'disconnected' && 'status-dot--agent', status === 'acting' && 'is-live']
    .filter(Boolean).join(' ');
  return html`
    <button type="button" class=${`agent-pill agent-pill--${status}`} onClick=${showActivity}
      data-tooltip="Agent activity (an agent counts as active for 5 minutes after its last command)" data-tooltip-side="bottom" aria-label=${`${text}. Show agent activity`}>
      <span class=${dot} />
      <${Icon} name="bot" size="sm" />
      <span class="agent-pill-label">${text}</span>
    </button>
  `;
}

function UndoRedo() {
  const canUndo = useStore((s) => s.canUndo);
  const canRedo = useStore((s) => s.canRedo);
  const run = (name) => () => command(name).catch((err) => toast(err.message, { kind: 'error' }));
  return html`
    <${IconButton} icon="undo" label="Undo" shortcut=${kbd('undo')} tooltipSide="bottom" disabled=${!canUndo} onClick=${run('undo')} />
    <${IconButton} icon="redo" label="Redo" shortcut=${kbd('redo')} tooltipSide="bottom" disabled=${!canRedo} onClick=${run('redo')} />
  `;
}

const MENU = [
  { label: 'New project…', icon: 'plus', onSelect: () => setLocal({ dialog: 'projects', projectsView: 'new' }) },
  { label: 'Projects…', icon: 'folder', shortcut: kbd('projects'), onSelect: openDialog('projects') },
  { separator: true },
  { label: 'Keyboard shortcuts', icon: 'keyboard', shortcut: kbd('shortcuts'), onSelect: openDialog('shortcuts') },
  { label: 'Connect an AI agent (MCP)', icon: 'plug', onSelect: connectAgent },
];

export function TopBar() {
  const theme = useTheme();
  return html`
    <header class="topbar">
      <div class="topbar-section topbar-start">
        <div class="brand">
          <${LogoMark} />
          <span class="brand-wordmark">Saor <span class="brand-wordmark-rest">Studios</span></span>
        </div>
        <span class="divider divider--vertical" />
        <${ProjectName} />
        <${SaveState} />
      </div>

      <div class="topbar-section topbar-center">
        <${UndoRedo} />
        <span class="divider divider--vertical" />
        <${AgentPill} />
      </div>

      <div class="topbar-section topbar-end">
        <${IconButton}
          icon=${theme === 'dark' ? 'sun' : 'moon'}
          label=${theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
          tooltipSide="bottom"
          onClick=${toggleTheme}
        />
        <${MenuButton} label="More" tooltipSide="bottom" items=${MENU} />
        <${Button} variant="secondary" class="record-btn" onClick=${openDialog('record')}
          data-tooltip="Record screen, camera and microphone" data-tooltip-kbd=${kbd('record')} data-tooltip-side="bottom">
          <span class="record-dot" aria-hidden="true" />Record
        </${Button}>
        <${Button} variant="primary" icon="export" onClick=${openDialog('export')}
          data-tooltip="Export video" data-tooltip-kbd=${kbd('export')} data-tooltip-side="bottom">Export</${Button}>
      </div>
    </header>
  `;
}
