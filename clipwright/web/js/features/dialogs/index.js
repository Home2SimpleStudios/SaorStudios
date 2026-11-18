// Dialogs feature entry point: renders whichever dialog `state.dialog` names (ARCHITECTURE 10.5).
import { html } from '../../lib/html.js';
import { useStore } from '../../core/hooks.js';
import { setLocal } from '../../core/store.js';
import { ExportDialog } from './ExportDialog.js';
import { RecordDialog } from './RecordDialog.js';
import { ProjectsDialog } from './ProjectsDialog.js';
import { ShortcutsDialog } from './ShortcutsDialog.js';

const DIALOGS = { export: ExportDialog, record: RecordDialog, projects: ProjectsDialog, shortcuts: ShortcutsDialog };

export function Dialogs() {
  const name = useStore((s) => s.dialog);
  const hasProject = useStore((s) => s.project !== null);
  const Component = DIALOGS[name];
  // Every dialog but the shortcuts sheet needs the project (it is null until the first `hello`).
  if (!Component || (!hasProject && name !== 'shortcuts')) return null;
  return html`<${Component} onClose=${() => setLocal({ dialog: null })} />`;
}
