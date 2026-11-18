// Menus: one global <MenuHost/> renders whichever menu is open.
//   openMenu({ anchor: buttonEl, items })        dropdown under an element
//   openContextMenu(event, items)                at the pointer (right-click)
//   closeMenu()
// Item shapes:
//   { label, icon?, shortcut?, onSelect, danger?, disabled?, checked? }
//   { separator: true }
//   { heading: 'Section name' }
import { html, useEffect, useLayoutEffect, useRef, useState } from '../lib/html.js';
import { Icon } from './Icon.js';
import { IconButton } from './Button.js';

let current = null;          // { x, y, items, align, restoreFocus }
const subscribers = new Set();
const publish = () => subscribers.forEach((fn) => fn(current));

/** Open a menu at {x,y} or under `anchor`. */
export function openMenu({ x, y, anchor, items, align = 'start' }) {
  let pos = { x, y };
  if (anchor) {
    const r = anchor.getBoundingClientRect();
    pos = { x: align === 'end' ? r.right : r.left, y: r.bottom + 4 };
  }
  current = { ...pos, items, align: anchor ? align : 'start', restoreFocus: document.activeElement };
  publish();
}

/** Right-click handler helper: onContextMenu=${(e) => openContextMenu(e, items)} */
export function openContextMenu(event, items) {
  event.preventDefault();
  event.stopPropagation();
  openMenu({ x: event.clientX, y: event.clientY, items });
}

export function closeMenu() {
  if (!current) return;
  const { restoreFocus } = current;
  current = null;
  publish();
  restoreFocus?.focus?.();
}

/**
 * Presentational menu list (also usable inline, e.g. in kit.html).
 * @param {object} p
 * @param {object[]} p.items
 * @param {()=>void} [p.onClose]
 */
export function MenuList({ items, onClose, class: cls = '', ...rest }) {
  const ref = useRef(null);
  const focusables = () => [...ref.current.querySelectorAll('.menu-item:not([disabled])')];
  const onKeyDown = (e) => {
    const list = focusables();
    const i = list.indexOf(document.activeElement);
    if (e.key === 'ArrowDown') { e.preventDefault(); list[(i + 1) % list.length]?.focus(); }
    if (e.key === 'ArrowUp') { e.preventDefault(); list[(i - 1 + list.length) % list.length]?.focus(); }
    if (e.key === 'Home') { e.preventDefault(); list[0]?.focus(); }
    if (e.key === 'End') { e.preventDefault(); list[list.length - 1]?.focus(); }
    if (e.key === 'Escape' || e.key === 'Tab') { e.preventDefault(); onClose?.(); }
  };
  return html`
    <div ref=${ref} role="menu" class=${`menu ${cls}`} onKeyDown=${onKeyDown} ...${rest}>
      ${items.map((it, i) => {
        if (it.separator) return html`<div key=${i} role="separator" class="menu-separator" />`;
        if (it.heading) return html`<div key=${i} class="menu-heading">${it.heading}</div>`;
        const role = it.checked != null ? 'menuitemcheckbox' : 'menuitem';
        return html`
          <button
            key=${i}
            type="button"
            role=${role}
            aria-checked=${it.checked != null ? String(!!it.checked) : undefined}
            class=${`menu-item ${it.danger ? 'menu-item--danger' : ''}`}
            disabled=${it.disabled}
            tabindex="-1"
            onClick=${() => { onClose?.(); it.onSelect?.(); }}
          >
            <span class="menu-item-icon">
              ${it.checked ? html`<${Icon} name="check" />` : it.icon && html`<${Icon} name=${it.icon} />`}
            </span>
            <span class="menu-item-label">${it.label}</span>
            ${it.shortcut && html`<span class="menu-item-shortcut">${it.shortcut}</span>`}
          </button>
        `;
      })}
    </div>
  `;
}

/** Mount once near the app root. */
export function MenuHost() {
  const [menu, setMenu] = useState(current);
  const ref = useRef(null);
  const [pos, setPos] = useState(null);

  useEffect(() => {
    subscribers.add(setMenu);
    return () => subscribers.delete(setMenu);
  }, []);

  // Position inside the viewport, then focus the first item.
  useLayoutEffect(() => {
    if (!menu || !ref.current) { setPos(null); return; }
    const el = ref.current;
    const { width, height } = el.getBoundingClientRect();
    let x = menu.align === 'end' ? menu.x - width : menu.x;
    let y = menu.y;
    x = Math.max(8, Math.min(x, window.innerWidth - width - 8));
    if (y + height > window.innerHeight - 8) y = Math.max(8, window.innerHeight - height - 8);
    setPos({ x, y });
  }, [menu]);

  // Focus the first item once visible (hidden elements can't take focus).
  useEffect(() => {
    if (menu && pos) ref.current?.querySelector('.menu-item:not([disabled])')?.focus();
  }, [menu, pos]);

  // Close on outside pointerdown, scroll, resize.
  useEffect(() => {
    if (!menu) return undefined;
    const onDown = (e) => { if (!ref.current?.contains(e.target)) closeMenu(); };
    // Escape closes the menu first, before any dialog underneath sees it.
    const onKey = (e) => { if (e.key === 'Escape') { e.stopPropagation(); e.preventDefault(); closeMenu(); } };
    window.addEventListener('keydown', onKey, true);
    const onBlur = () => closeMenu();
    window.addEventListener('pointerdown', onDown, true);
    window.addEventListener('resize', onBlur);
    window.addEventListener('blur', onBlur);
    return () => {
      window.removeEventListener('pointerdown', onDown, true);
      window.removeEventListener('keydown', onKey, true);
      window.removeEventListener('resize', onBlur);
      window.removeEventListener('blur', onBlur);
    };
  }, [menu]);

  if (!menu) return null;
  return html`
    <div
      ref=${ref}
      class="menu-layer"
      style=${{ left: `${pos?.x ?? menu.x}px`, top: `${pos?.y ?? menu.y}px`, visibility: pos ? 'visible' : 'hidden' }}
    >
      <${MenuList} items=${menu.items} onClose=${closeMenu} />
    </div>
  `;
}

/**
 * Convenience: an IconButton that opens a dropdown menu.
 * @param {object} p
 * @param {object[]} p.items
 * @param {string} [p.icon='more']
 * @param {string} p.label
 * @param {'start'|'end'} [p.align='end']
 */
export function MenuButton({ items, icon = 'more', label, align = 'end', ...rest }) {
  return html`
    <${IconButton}
      icon=${icon}
      label=${label}
      aria-haspopup="menu"
      onClick=${(e) => openMenu({ anchor: e.currentTarget, items, align })}
      ...${rest}
    />
  `;
}
