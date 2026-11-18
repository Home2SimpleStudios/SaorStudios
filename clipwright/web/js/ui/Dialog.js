// <Dialog> — modal dialog with backdrop, focus trap, Escape and focus restore.
// Not built on <dialog>.showModal(): a native modal makes the rest of the page
// inert (including our menus, tooltips and toasts), so we layer with z-index tokens instead.
import { html, useEffect, useRef } from '../lib/html.js';
import { IconButton } from './Button.js';
import { Icon } from './Icon.js';

const FOCUSABLE = 'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
let openCount = 0;

/**
 * @param {object} p
 * @param {boolean} p.open
 * @param {()=>void} p.onClose     Escape, backdrop click, or the close button
 * @param {string} p.title
 * @param {string} [p.description] one line under the title
 * @param {string} [p.icon]        optional icon left of the title
 * @param {'sm'|'md'|'lg'} [p.size='md']  400 / 520 / 720px wide
 * @param {*} [p.footer]           buttons, right-aligned (put the primary action last);
 *                                 wrap left-aligned info in <span class="dialog-footer-start">
 * @param {boolean} [p.dismissible=true]  false blocks Escape/backdrop/close (e.g. while exporting)
 */
export function Dialog({
  open, onClose, title, description, icon, size = 'md', footer, dismissible = true, children, class: cls = '',
}) {
  const ref = useRef(null);
  const titleId = `dlg-${title.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`;

  // Focus in on open, restore on close; lock background scroll-wheel shortcuts via body class.
  useEffect(() => {
    if (!open) return undefined;
    const previous = document.activeElement;
    openCount += 1;
    document.body.classList.add('has-modal');
    const el = ref.current;
    const first = el?.querySelector('.dialog-body ' + FOCUSABLE) || el?.querySelector(FOCUSABLE) || el;
    first?.focus({ preventScroll: true });
    return () => {
      openCount -= 1;
      if (openCount === 0) document.body.classList.remove('has-modal');
      previous?.focus?.({ preventScroll: true });
    };
  }, [open]);

  if (!open) return null;

  const onKeyDown = (e) => {
    if (e.key === 'Escape') {
      e.stopPropagation();
      if (dismissible) onClose?.();
      return;
    }
    if (e.key !== 'Tab') return;
    const items = [...ref.current.querySelectorAll(FOCUSABLE)].filter((n) => n.offsetParent !== null);
    if (!items.length) return;
    const first = items[0];
    const last = items[items.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  };

  return html`
    <div class="dialog-backdrop" onMouseDown=${(e) => { if (dismissible && e.target === e.currentTarget) onClose?.(); }}>
      <div
        ref=${ref}
        role="dialog"
        aria-modal="true"
        aria-labelledby=${titleId}
        tabindex="-1"
        class=${`dialog dialog--${size} ${cls}`}
        onKeyDown=${onKeyDown}
      >
        <header class="dialog-header">
          ${icon && html`<span class="dialog-icon"><${Icon} name=${icon} /></span>`}
          <div class="dialog-heading">
            <h2 class="dialog-title" id=${titleId}>${title}</h2>
            ${description && html`<p class="dialog-description">${description}</p>`}
          </div>
          ${dismissible && html`<${IconButton} icon="x" label="Close" class="dialog-close" onClick=${onClose} />`}
        </header>
        <div class="dialog-body">${children}</div>
        ${footer && html`<footer class="dialog-footer">${footer}</footer>`}
      </div>
    </div>
  `;
}
