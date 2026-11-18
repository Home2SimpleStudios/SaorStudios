// Buttons: <Button>, <IconButton>, <ToggleButton>.
import { html } from '../lib/html.js';
import { Icon } from './Icon.js';

const cx = (...parts) => parts.filter(Boolean).join(' ');

/**
 * Text button.
 * @param {object} p
 * @param {'primary'|'secondary'|'ghost'|'danger'} [p.variant='secondary']
 * @param {'sm'|'md'|'lg'} [p.size='md']   28 / 32 / 36px tall
 * @param {string} [p.icon]       leading icon name
 * @param {string} [p.iconRight]  trailing icon name
 * @param {boolean} [p.loading]   shows a spinner and disables
 * @param {boolean} [p.block]     full width
 * All other props (onClick, type, disabled, title, aria-*) pass through.
 */
export function Button({
  variant = 'secondary', size = 'md', icon, iconRight, loading = false, block = false,
  class: cls, type = 'button', disabled, children, ...rest
}) {
  return html`
    <button
      type=${type}
      class=${cx('btn', `btn--${variant}`, `btn--${size}`, block && 'btn--block', loading && 'is-loading', cls)}
      disabled=${disabled || loading}
      aria-busy=${loading ? 'true' : undefined}
      ...${rest}
    >
      ${loading ? html`<${Icon} name="loader" class="spin" />` : icon && html`<${Icon} name=${icon} />`}
      ${children != null && html`<span class="btn-label">${children}</span>`}
      ${iconRight && html`<${Icon} name=${iconRight} />`}
    </button>
  `;
}

/**
 * Icon-only button. `label` is required: it becomes aria-label and the tooltip.
 * @param {object} p
 * @param {string} p.icon
 * @param {string} p.label
 * @param {string} [p.shortcut]  shown in the tooltip, e.g. "Ctrl+Z"
 * @param {'ghost'|'secondary'|'primary'|'danger'} [p.variant='ghost']
 * @param {'sm'|'md'|'lg'} [p.size='sm']  28 / 32 / 36px square
 * @param {boolean} [p.active]    persistent "on" look (e.g. current tool)
 * @param {'top'|'bottom'|'left'|'right'} [p.tooltipSide='top']
 */
export function IconButton({
  icon, label, shortcut, variant = 'ghost', size = 'sm', active = false,
  tooltipSide, class: cls, type = 'button', ...rest
}) {
  return html`
    <button
      type=${type}
      class=${cx('icon-btn', `btn--${variant}`, `icon-btn--${size}`, active && 'is-active', cls)}
      aria-label=${label}
      data-tooltip=${label}
      data-tooltip-kbd=${shortcut}
      data-tooltip-side=${tooltipSide}
      ...${rest}
    >
      <${Icon} name=${icon} size=${size === 'lg' ? 'lg' : 'md'} />
    </button>
  `;
}

/**
 * Two-state icon button (aria-pressed). Used for track mute/hide/lock,
 * keyframe toggles, snapping, etc.
 * @param {object} p
 * @param {boolean} p.pressed
 * @param {(next:boolean)=>void} p.onChange
 * @param {string} p.icon          icon when not pressed
 * @param {string} [p.iconPressed] icon when pressed (defaults to icon)
 * @param {string} p.label         aria-label + tooltip
 * @param {'accent'|'danger'|'warning'|'neutral'} [p.tone='accent'] colour when pressed
 * @param {'sm'|'md'} [p.size='sm']
 */
export function ToggleButton({
  pressed, onChange, icon, iconPressed, label, shortcut, tone = 'accent', size = 'sm',
  class: cls, ...rest
}) {
  return html`
    <button
      type="button"
      class=${cx('icon-btn', 'btn--ghost', 'toggle-btn', `icon-btn--${size}`, `toggle-btn--${tone}`, cls)}
      aria-pressed=${pressed ? 'true' : 'false'}
      aria-label=${label}
      data-tooltip=${label}
      data-tooltip-kbd=${shortcut}
      onClick=${() => onChange?.(!pressed)}
      ...${rest}
    >
      <${Icon} name=${pressed && iconPressed ? iconPressed : icon} />
    </button>
  `;
}
