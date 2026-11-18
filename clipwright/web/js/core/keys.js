// Keyboard combo matching and display for the keymap (js/shortcuts.js).
// Pure module: no DOM, testable with `node --test`.
//
// A combo is a string like "Mod+Shift+Z", "Alt+ArrowLeft", "Space" or "?".
// "Mod" is Cmd on macOS and Ctrl elsewhere. Matching is exact on modifiers,
// except that Shift is ignored for symbol keys ("?", "+") because typing them
// needs Shift on many layouts.

const MODIFIERS = ['Mod', 'Ctrl', 'Shift', 'Alt'];

/**
 * Combos of the keymap actions that also appear in tooltips and menus. The keymap
 * (js/shortcuts.js) binds exactly these, so a tooltip can never disagree with the key.
 */
export const COMBOS = {
  undo: ['Mod+Z'],
  redo: ['Mod+Shift+Z', 'Ctrl+Y'],
  export: ['Mod+E'],
  projects: ['Mod+O'],
  record: ['Shift+R'],
  shortcuts: ['?'],
};

/** Tooltip text for an action's first combo: shortcutLabel('undo') -> "Ctrl+Z". */
export const shortcutLabel = (action, isMac = IS_MAC) => comboLabel(COMBOS[action][0], isMac);

export function parseCombo(combo) {
  const parts = combo === '+' ? ['+'] : combo.split('+').map((p) => (p === '' ? '+' : p));
  const key = parts[parts.length - 1];
  const mods = new Set(parts.slice(0, -1));
  for (const m of mods) if (!MODIFIERS.includes(m)) throw new Error(`Unknown modifier "${m}" in "${combo}"`);
  return { key, mod: mods.has('Mod'), ctrl: mods.has('Ctrl'), shift: mods.has('Shift'), alt: mods.has('Alt') };
}

const isSymbol = (key) => key.length === 1 && !/[a-z0-9 ]/i.test(key);

/** Normalised key of a KeyboardEvent-like object: letters lower-case, " " -> "Space". */
export function eventKey(e) {
  if (e.key === ' ' || e.code === 'Space') return 'Space';
  return e.key.length === 1 ? e.key.toLowerCase() : e.key;
}

/** Does the event match the combo? `isMac` decides what "Mod" means. */
export function matchCombo(combo, e, isMac = false) {
  const c = typeof combo === 'string' ? parseCombo(combo) : combo;
  const key = c.key.length === 1 ? c.key.toLowerCase() : c.key;
  if (eventKey(e) !== key) return false;
  const wantCtrl = c.ctrl || (c.mod && !isMac);
  const wantMeta = c.mod && isMac;
  if (!!e.ctrlKey !== wantCtrl || !!e.metaKey !== wantMeta || !!e.altKey !== c.alt) return false;
  return isSymbol(key) || !!e.shiftKey === c.shift;
}

const KEY_LABELS = {
  ArrowLeft: '←', ArrowRight: '→', ArrowUp: '↑', ArrowDown: '↓',
  Delete: 'Del', Backspace: 'Backspace', Escape: 'Esc', '-': '−',
};

/** Key caps for display: "Mod+Shift+Z" -> ["Ctrl", "Shift", "Z"] (["⌘", "⇧", "Z"] on macOS). */
export function comboKeys(combo, isMac = false) {
  const c = parseCombo(combo);
  const keys = [];
  if (c.ctrl) keys.push(isMac ? '⌃' : 'Ctrl');
  if (c.mod) keys.push(isMac ? '⌘' : 'Ctrl');
  if (c.alt) keys.push(isMac ? '⌥' : 'Alt');
  if (c.shift) keys.push(isMac ? '⇧' : 'Shift');
  keys.push(KEY_LABELS[c.key] ?? (c.key.length === 1 ? c.key.toUpperCase() : c.key));
  return keys;
}

/** Combo as one tooltip string: "Ctrl+Shift+Z". */
export const comboLabel = (combo, isMac = false) => comboKeys(combo, isMac).join(isMac ? '' : '+');

/** True when keys should go to a text field instead of the keymap. */
export function isTypingTarget(el) {
  if (!el || !el.tagName) return false;
  if (el.isContentEditable) return true;
  if (el.tagName === 'TEXTAREA' || el.tagName === 'SELECT') return true;
  if (el.tagName !== 'INPUT') return false;
  return !['checkbox', 'radio', 'button', 'range', 'color', 'file'].includes((el.type || 'text').toLowerCase());
}

export const IS_MAC = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || '');
