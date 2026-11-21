// Inspector root: project settings when nothing is selected, the clip
// inspector for one clip, bulk edits for several. Reads only the store.

import { html } from '../../lib/html.js';
import { useStore } from '../../core/hooks.js';
import { selectSelectedClips } from '../../core/store.js';
import { ClipInspector } from './ClipInspector.js';
import { MultiSelection } from './MultiSelection.js';
import { ProjectSettings } from './ProjectSettings.js';

export function InspectorPanel() {
  const clips = useStore(selectSelectedClips);
  let content;
  if (clips.length === 0) content = html`<${ProjectSettings} />`;
  else if (clips.length === 1) content = html`<${ClipInspector} clip=${clips[0]} />`;
  else content = html`<${MultiSelection} clips=${clips} />`;
  return html`<aside class="panel inspector" aria-label="Inspector">${content}</aside>`;
}
