// <Icon name="play" size="sm|md|lg" /> — inline SVG line icon from icons.js.
import { h } from '../lib/html.js';
import { ICONS } from './icons.js';

/**
 * @param {object} p
 * @param {string} p.name   key in ICONS
 * @param {'sm'|'md'|'lg'} [p.size='md']  14 / 16 / 20px
 * @param {string} [p.class] extra class
 * @param {string} [p.label] accessible label; omit for decorative icons (aria-hidden)
 */
export function Icon({ name, size = 'md', class: cls = '', label, ...rest }) {
  const nodes = ICONS[name];
  if (!nodes) {
    console.warn(`Icon: unknown icon "${name}"`);
    return null;
  }
  const a11y = label ? { role: 'img', 'aria-label': label } : { 'aria-hidden': 'true' };
  return h(
    'svg',
    {
      class: `icon icon--${size} ${cls}`.trim(),
      viewBox: '0 0 24 24',
      focusable: 'false',
      ...a11y,
      ...rest,
    },
    nodes.map(([tag, attrs], i) => h(tag, { key: i, ...attrs })),
  );
}
