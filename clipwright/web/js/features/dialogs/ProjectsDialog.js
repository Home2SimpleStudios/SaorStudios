// Projects: open, create, rename and delete saved projects.
import { html, useEffect, useState } from '../../lib/html.js';
import { Badge, Button, Dialog, Field, Icon, IconButton, MenuButton, Select, TextField, toast } from '../../ui/index.js';
import { command } from '../../core/api.js';
import { relativeTime } from '../../core/activity.js';
import { useStore } from '../../core/hooks.js';
import { setLocal, store } from '../../core/store.js';
import { PROJECT_PRESETS, FPS_OPTIONS } from './options.js';

const fail = (err) => toast(err.message, { kind: 'error' });

function NewProjectForm({ onCancel, onDone }) {
  const [name, setName] = useState('Untitled');
  const [preset, setPreset] = useState(PROJECT_PRESETS[0].id);
  const [fps, setFps] = useState('30');
  const [busy, setBusy] = useState(false);

  const create = async () => {
    const { width, height } = PROJECT_PRESETS.find((p) => p.id === preset);
    setBusy(true);
    try {
      await command('new_project', { name: name.trim() || 'Untitled', width, height, fps: Number(fps) });
      onDone();
    } catch (err) {
      fail(err);
      setBusy(false);
    }
  };

  return html`
    <form class="dialog-form" onSubmit=${(e) => { e.preventDefault(); create(); }}>
      <${Field} label="Name"><${TextField} size="md" value=${name} onInput=${setName} aria-label="Project name" /></${Field}>
      <${Field} label="Format">
        <${Select} size="md" value=${preset} onChange=${setPreset} aria-label="Format"
          options=${PROJECT_PRESETS.map((p) => ({ value: p.id, label: p.label }))} />
      </${Field}>
      <${Field} label="Frame rate">
        <${Select} size="md" value=${fps} onChange=${setFps} aria-label="Frame rate"
          options=${FPS_OPTIONS.map((f) => ({ value: String(f), label: `${f} fps` }))} />
      </${Field}>
      <div class="dialog-form-actions">
        <${Button} variant="ghost" onClick=${onCancel}>Back to projects</${Button}>
        <${Button} variant="primary" type="submit" icon="plus" loading=${busy}>Create project</${Button}>
      </div>
    </form>
  `;
}

function ProjectRow({ project, current, selected, onSelect, onOpen, onRenamed, onDeleted }) {
  const [mode, setMode] = useState(null); // null | 'rename' | 'delete'
  const [name, setName] = useState(project.name);

  const rename = async () => {
    setMode(null);
    const next = name.trim();
    if (!next || next === project.name) { setName(project.name); return; }
    try {
      // rename_project works on any saved project, open or not.
      await command('rename_project', { projectId: project.id, name: next });
      onRenamed();
    } catch (err) {
      setName(project.name);
      fail(err);
    }
  };
  const remove = async () => {
    try {
      await command('delete_project', { projectId: project.id });
      onDeleted(project.id);
    } catch (err) { fail(err); setMode(null); }
  };

  const meta = `${project.width}×${project.height} · ${project.fps} fps · edited ${relativeTime(project.updatedAt)}`;
  if (mode === 'delete') {
    return html`
      <div class="project-row is-confirming" role="option" aria-selected="true">
        <span class="project-thumb project-thumb--icon"><${Icon} name="trash" /></span>
        <span class="project-info">
          <span class="project-name">Delete “${project.name}”?</span>
          <span class="project-meta">Its folder and imported media copies are deleted. This cannot be undone.</span>
        </span>
        <${Button} size="sm" variant="ghost" onClick=${() => setMode(null)}>Cancel</${Button}>
        <${Button} size="sm" variant="danger" onClick=${remove}>Delete</${Button}>
      </div>
    `;
  }
  return html`
    <div role="option" tabindex="0" aria-selected=${selected ? 'true' : 'false'} class="project-row"
      onClick=${onSelect} onDblClick=${onOpen}
      onKeyDown=${(e) => { if (e.key === 'Enter' && e.target === e.currentTarget) onOpen(); }}>
      <span class="project-thumb project-thumb--icon"><${Icon} name="clapperboard" /></span>
      <span class="project-info">
        ${mode === 'rename'
          ? html`<input class="project-rename" value=${name} aria-label="Project name" maxlength="200" ref=${(el) => el?.focus()}
              onInput=${(e) => setName(e.currentTarget.value)} onBlur=${rename}
              onKeyDown=${(e) => {
                e.stopPropagation();
                if (e.key === 'Enter') e.currentTarget.blur();
                if (e.key === 'Escape') { setName(project.name); setMode(null); }
              }} />`
          : html`<span class="project-name">${project.name} ${current && html`<${Badge} tone="accent">Open</${Badge}>`}</span>`}
        <span class="project-meta tnum">${meta}</span>
      </span>
      <${MenuButton} label=${`Actions for ${project.name}`} items=${[
        { label: 'Open', icon: 'folder', disabled: current, onSelect: onOpen },
        { label: 'Rename', icon: 'pencil', onSelect: () => setMode('rename') },
        { separator: true },
        { label: current ? 'Delete (open another project first)' : 'Delete…', icon: 'trash', danger: true, disabled: current,
          onSelect: () => setMode('delete') },
      ]} />
    </div>
  `;
}

export function ProjectsDialog({ onClose }) {
  const currentName = useStore((s) => s.project?.name);
  const [view, setView] = useState(() => store.getState().projectsView ?? 'list');
  const [data, setData] = useState(null); // { currentId, projects }
  const [selected, setSelected] = useState(null);
  const [query, setQuery] = useState('');

  useEffect(() => { setLocal({ projectsView: null }); }, []);
  const refresh = () => command('list_projects').then((d) => { setData(d); setSelected((s) => s ?? d.currentId); }).catch(fail);
  useEffect(() => { refresh(); }, [currentName]);

  const open = async (id) => {
    if (id === data?.currentId) { onClose(); return; }
    try {
      await command('open_project', { projectId: id });
      onClose();
    } catch (err) { fail(err); }
  };

  if (view === 'new') {
    return html`
      <${Dialog} open onClose=${onClose} title="New project" icon="plus" size="md">
        <${NewProjectForm} onCancel=${() => setView('list')} onDone=${onClose} />
      </${Dialog}>
    `;
  }

  const q = query.trim().toLowerCase();
  const list = (data?.projects ?? []).filter((p) => !q || p.name.toLowerCase().includes(q));
  return html`
    <${Dialog} open onClose=${onClose} title="Projects" icon="folder" size="lg"
      footer=${html`
        <span class="dialog-footer-start">${data ? `${data.projects.length} saved project${data.projects.length === 1 ? '' : 's'}` : 'Loading…'}</span>
        <${Button} variant="secondary" icon="plus" onClick=${() => setView('new')}>New project</${Button}>
        <${Button} variant="primary" disabled=${!selected} onClick=${() => open(selected)}>
          ${selected && selected === data?.currentId ? 'Close' : 'Open'}
        </${Button}>
      `}>
      <div class="projects-toolbar">
        <${TextField} size="md" icon="search" placeholder="Search projects" value=${query} onInput=${setQuery} aria-label="Search projects" />
        <${IconButton} icon="rotate" label="Refresh" onClick=${refresh} />
      </div>
      <div class="project-list" role="listbox" aria-label="Projects">
        ${list.map((p) => html`
          <${ProjectRow} key=${p.id} project=${p} current=${p.id === data.currentId} selected=${selected === p.id}
            onSelect=${() => setSelected(p.id)} onOpen=${() => open(p.id)}
            onRenamed=${refresh}
            onDeleted=${(id) => { setSelected(null); setData((d) => ({ ...d, projects: d.projects.filter((x) => x.id !== id) })); }} />
        `)}
        ${data && !list.length && html`<p class="dialog-hint">No projects match “${query}”.</p>`}
      </div>
    </${Dialog}>
  `;
}
