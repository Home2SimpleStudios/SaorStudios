// Theme state + token access. The inline script in index.html applies the saved
// theme before first paint; this module keeps it in sync afterwards.
import { useEffect, useState } from '../lib/html.js';

const STORAGE_KEY = 'clipwright.theme';
const THEMES = ['dark', 'light'];
const listeners = new Set();

/** @returns {'dark'|'light'} */
export function getTheme() {
  const t = document.documentElement.getAttribute('data-theme');
  return THEMES.includes(t) ? t : 'dark';
}

/** Apply and persist a theme, then notify listeners. */
export function setTheme(theme) {
  if (!THEMES.includes(theme)) throw new Error(`Unknown theme "${theme}"`);
  if (theme === getTheme()) return;
  document.documentElement.setAttribute('data-theme', theme);
  try { localStorage.setItem(STORAGE_KEY, theme); } catch { /* private mode: not persisted */ }
  listeners.forEach((cb) => cb(theme));
}

export function toggleTheme() {
  setTheme(getTheme() === 'dark' ? 'light' : 'dark');
}

/** Subscribe to theme changes. Returns an unsubscribe function. */
export function onThemeChange(cb) {
  listeners.add(cb);
  return () => listeners.delete(cb);
}

/**
 * Read a design token (CSS custom property) as resolved for the current theme.
 * For canvas-drawn UI: token('--ruler-text') -> '#8b92a0'.
 * Re-read after onThemeChange fires; do not cache across themes.
 */
export function token(name, el = document.documentElement) {
  return getComputedStyle(el).getPropertyValue(name).trim();
}

/** Read a px-sized token as a number: tokenPx('--track-h') -> 52 */
export function tokenPx(name, el) {
  return parseFloat(token(name, el)) || 0;
}

/** Hook: re-render when the theme changes. Returns the current theme. */
export function useTheme() {
  const [theme, setState] = useState(getTheme);
  useEffect(() => onThemeChange(setState), []);
  return theme;
}

// Keep tabs in sync when the theme is changed in another window.
window.addEventListener('storage', (e) => {
  if (e.key === STORAGE_KEY && THEMES.includes(e.newValue)) setTheme(e.newValue);
});
