// Toasts: call toast() from anywhere; mount <ToastHost/> once.
//   toast('Exported clip.mp4', { kind: 'success', action: { label: 'Show', onClick } })
import { html, useEffect, useState } from '../lib/html.js';
import { Icon } from './Icon.js';
import { IconButton } from './Button.js';

const KIND_ICON = { info: 'info', success: 'success', warning: 'warning', error: 'error', agent: 'bot' };
let toasts = [];
let nextId = 1;
const subscribers = new Set();
const timers = new Map();
const publish = () => subscribers.forEach((fn) => fn(toasts));

/**
 * Show a toast. Returns its id.
 * @param {string} message
 * @param {object} [opts]
 * @param {'info'|'success'|'warning'|'error'|'agent'} [opts.kind='info']
 * @param {string} [opts.title]  bold first line
 * @param {{label:string, onClick:()=>void}} [opts.action]
 * @param {number} [opts.duration=4000]  ms; 0 = stays until dismissed
 */
export function toast(message, { kind = 'info', title, action, duration = 4000 } = {}) {
  const id = nextId++;
  toasts = [...toasts, { id, message, kind, title, action }].slice(-4);
  publish();
  if (duration > 0) timers.set(id, setTimeout(() => dismissToast(id), duration));
  return id;
}

export function dismissToast(id) {
  clearTimeout(timers.get(id));
  timers.delete(id);
  toasts = toasts.filter((t) => t.id !== id);
  publish();
}

export function ToastHost() {
  const [list, setList] = useState(toasts);
  useEffect(() => {
    subscribers.add(setList);
    return () => subscribers.delete(setList);
  }, []);
  return html`
    <div class="toast-region" role="region" aria-label="Notifications" aria-live="polite">
      ${list.map((t) => html`
        <div key=${t.id} class=${`toast toast--${t.kind}`} role=${t.kind === 'error' ? 'alert' : 'status'}>
          <${Icon} name=${KIND_ICON[t.kind] || 'info'} class="toast-icon" />
          <div class="toast-content">
            ${t.title && html`<div class="toast-title">${t.title}</div>`}
            <div class="toast-message">${t.message}</div>
          </div>
          ${t.action && html`
            <button type="button" class="toast-action" onClick=${() => { t.action.onClick?.(); dismissToast(t.id); }}>
              ${t.action.label}
            </button>
          `}
          <${IconButton} icon="x" label="Dismiss" class="toast-close" onClick=${() => dismissToast(t.id)} />
        </div>
      `)}
    </div>
  `;
}
