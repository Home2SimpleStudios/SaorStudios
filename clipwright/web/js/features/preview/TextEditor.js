// In-place text editing: double-click a text clip on the stage, edit its
// content in a textarea over the clip, commit with Ctrl/Cmd+Enter or blur,
// cancel with Escape.

import { command } from '../../core/api.js';
import { findClip, selectProject, store } from '../../core/store.js';
import { html } from '../../lib/html.js';
import { toast } from '../../ui/index.js';

/** Editor state for a double-click on the stage, or null when no unlocked text clip is hit. */
export function editTarget(e, view) {
  if (e.target.closest('.stage-text-editor')) return null;
  const project = selectProject(store.getState());
  const hit = view.hitAt(e, project);
  if (!hit || hit.clip.type !== 'text' || findClip(project, hit.clip.id)?.track.locked) return null;
  const { box, clip, state } = hit;
  const f = view.frame();
  return {
    clipId: clip.id,
    content: clip.text.content,
    style: {
      left: `${((box.cx - box.w / 2) / f.width) * 100}%`,
      top: `${((box.cy - box.h / 2) / f.height) * 100}%`,
      minWidth: `${(box.w / f.width) * 100}%`,
      minHeight: `${(box.h / f.height) * 100}%`,
      fontSize: `${Math.max(11, clip.text.fontSize * state.scale * view.screenPerProjectPx())}px`,
      textAlign: clip.text.align,
    },
  };
}

/**
 * @param {object} p
 * @param {{clipId, content, style}} p.editing
 * @param {()=>void} p.onClose
 */
export function TextEditor({ editing, onClose }) {
  async function commit(e) {
    const content = e.currentTarget.value;
    const cancelled = !!e.currentTarget.dataset.cancel;
    onClose();
    if (cancelled || content === editing.content) return;
    try {
      await command('update_clip', { clipId: editing.clipId, patch: { text: { content } } });
    } catch (err) {
      toast(err.message, { kind: 'error' });
    }
  }

  function onKeyDown(e) {
    e.stopPropagation(); // typing must not trigger editor shortcuts
    if (e.key === 'Escape') e.currentTarget.dataset.cancel = '1';
    if (e.key === 'Escape' || (e.key === 'Enter' && (e.ctrlKey || e.metaKey))) e.currentTarget.blur();
  }

  return html`
    <textarea
      class="stage-text-editor" style=${editing.style} aria-label="Text content"
      ref=${(el) => el && document.activeElement !== el && el.focus()}
      defaultValue=${editing.content} onBlur=${commit} onKeyDown=${onKeyDown}
    />
  `;
}
