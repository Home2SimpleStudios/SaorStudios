// Shell logic: key matching, agent presence, split/zoom helpers used by the keymap.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { COMBOS, comboKeys, isTypingTarget, matchCombo, parseCombo, shortcutLabel } from '../../clipwright/web/js/core/keys.js';
import { actorOf, agentPresence, actingRemainingMs, nextPresenceChangeMs, relativeTime } from '../../clipwright/web/js/core/activity.js';
import { splitTargets, zoomAround, zoomToFit } from '../../clipwright/web/js/core/edits.js';

const key = (k, mods = {}) => ({ key: k, ctrlKey: false, metaKey: false, shiftKey: false, altKey: false, ...mods });

test('parseCombo reads modifiers and the key, including "+" and "-"', () => {
  assert.deepEqual(parseCombo('Mod+Shift+Z'), { key: 'Z', mod: true, ctrl: false, shift: true, alt: false });
  assert.equal(parseCombo('+').key, '+');
  assert.equal(parseCombo('-').key, '-');
  assert.throws(() => parseCombo('Hyper+K'));
});

test('matchCombo: exact modifiers, Mod = Ctrl or Cmd, letters case-insensitive', () => {
  assert.ok(matchCombo('Mod+Z', key('z', { ctrlKey: true })));
  assert.ok(!matchCombo('Mod+Z', key('z', { ctrlKey: true, shiftKey: true })));
  assert.ok(matchCombo('Mod+Shift+Z', key('Z', { ctrlKey: true, shiftKey: true })));
  assert.ok(matchCombo('Mod+Z', key('z', { metaKey: true }), true));
  assert.ok(!matchCombo('Mod+Z', key('z', { ctrlKey: true }), true));
  assert.ok(matchCombo('Ctrl+Y', key('y', { ctrlKey: true }), true));
  assert.ok(matchCombo('S', key('s')));
  assert.ok(!matchCombo('S', key('S', { shiftKey: true })));
  assert.ok(matchCombo('Shift+R', key('R', { shiftKey: true })));
  assert.ok(!matchCombo('ArrowLeft', key('ArrowLeft', { altKey: true })));
  assert.ok(matchCombo('Alt+Shift+ArrowUp', key('ArrowUp', { altKey: true, shiftKey: true })));
});

test('matchCombo: Space, and symbols ignore Shift', () => {
  assert.ok(matchCombo('Space', key(' ')));
  assert.ok(matchCombo('?', key('?', { shiftKey: true })));
  assert.ok(matchCombo('+', key('+', { shiftKey: true })));
  assert.ok(matchCombo('=', key('=')));
  assert.ok(!matchCombo('-', key('_', { shiftKey: true })));
});

test('comboKeys renders key caps per platform', () => {
  assert.deepEqual(comboKeys('Mod+Shift+Z'), ['Ctrl', 'Shift', 'Z']);
  assert.deepEqual(comboKeys('Mod+Shift+Z', true), ['⌘', '⇧', 'Z']);
  assert.deepEqual(comboKeys('ArrowLeft'), ['←']);
  assert.deepEqual(comboKeys('Delete'), ['Del']);
});

test('isTypingTarget: text inputs, textareas, selects and contenteditable', () => {
  assert.ok(isTypingTarget({ tagName: 'INPUT', type: 'text' }));
  assert.ok(isTypingTarget({ tagName: 'INPUT' }));
  assert.ok(!isTypingTarget({ tagName: 'INPUT', type: 'checkbox' }));
  assert.ok(isTypingTarget({ tagName: 'TEXTAREA' }));
  assert.ok(isTypingTarget({ tagName: 'DIV', isContentEditable: true }));
  assert.ok(!isTypingTarget({ tagName: 'BUTTON' }));
  assert.ok(!isTypingTarget(null));
});

test('agentPresence is by recency: acting < 2.5 s, connected < 5 min, then none; GUI entries do not count', () => {
  const now = Date.parse('2026-11-18T10:00:10Z');
  const entry = (source, at) => ({ source, at });
  assert.equal(agentPresence([], now), 'disconnected');
  assert.equal(agentPresence([entry('gui', '2026-11-18T10:00:09Z')], now), 'disconnected');
  assert.equal(agentPresence([entry('mcp', '2026-11-18T10:00:09Z')], now), 'acting');
  assert.equal(agentPresence([entry('mcp', '2026-11-18T10:00:05Z'), entry('gui', '2026-11-18T10:00:09Z')], now), 'connected');
  assert.equal(agentPresence([entry('mcp', '2026-11-18T09:55:11Z')], now), 'connected');
  assert.equal(agentPresence([entry('mcp', '2026-11-18T09:55:10Z')], now), 'disconnected'); // exactly 5 min
  assert.equal(agentPresence([entry('mcp', '2026-11-18T08:00:00Z')], now), 'disconnected');
  assert.equal(actingRemainingMs([entry('mcp', '2026-11-18T10:00:09Z')], now), 1500);
  assert.equal(actingRemainingMs([entry('mcp', '2026-11-18T10:00:00Z')], now), null);
});

test('nextPresenceChangeMs: time to the next acting -> connected -> none step', () => {
  const now = Date.parse('2026-11-18T10:00:10Z');
  const entry = (at) => ({ source: 'mcp', at });
  assert.equal(nextPresenceChangeMs([], now), null);
  assert.equal(nextPresenceChangeMs([entry('2026-11-18T10:00:09Z')], now), 1500);
  assert.equal(nextPresenceChangeMs([entry('2026-11-18T10:00:00Z')], now), 5 * 60 * 1000 - 10000);
  assert.equal(nextPresenceChangeMs([entry('2026-11-18T09:00:00Z')], now), null);
});

test('actorOf and relativeTime', () => {
  assert.equal(actorOf({ source: 'mcp' }), 'agent');
  assert.equal(actorOf({ source: 'gui' }), 'user');
  assert.equal(actorOf({ source: 'api' }), 'api');
  const now = Date.parse('2026-11-18T10:00:00Z');
  assert.equal(relativeTime('2026-11-18T09:59:58Z', now), 'just now');
  assert.equal(relativeTime('2026-11-18T09:59:30Z', now), '30 s ago');
  assert.equal(relativeTime('2026-11-18T09:55:00Z', now), '5 min ago');
  assert.equal(relativeTime('2026-11-18T07:00:00Z', now), '3 h ago');
});

test('splitTargets: selection, or everything under the playhead on unlocked tracks', () => {
  const project = {
    tracks: [
      { id: 't0', locked: false, clips: [{ id: 'a', start: 0, duration: 4 }, { id: 'b', start: 4, duration: 2 }] },
      { id: 't1', locked: true, clips: [{ id: 'c', start: 0, duration: 10 }] },
    ],
  };
  assert.deepEqual(splitTargets(project, [], 2), ['a']);
  assert.deepEqual(splitTargets(project, [], 4), []); // on an edge: nothing strictly inside
  assert.deepEqual(splitTargets(project, ['c'], 2), ['c']);
  assert.deepEqual(splitTargets(project, ['b'], 2), []);
});

test('zoomAround keeps the playhead in place; zoomToFit fits the duration', () => {
  const next = zoomAround({ pxPerSecond: 100, scrollX: 50 }, 2, 3);
  assert.equal(next.pxPerSecond, 200);
  assert.equal(3 * next.pxPerSecond - next.scrollX, 3 * 100 - 50);
  assert.equal(zoomAround({ pxPerSecond: 1500, scrollX: 0 }, 2, 0).pxPerSecond, 2000);
  assert.deepEqual(zoomToFit(1048, 10), { pxPerSecond: 100, scrollX: 0 });
  assert.equal(zoomToFit(1048, 0).pxPerSecond, 1000);
});

test('shortcutLabel reads the shared COMBOS table', () => {
  assert.equal(shortcutLabel('undo', false), 'Ctrl+Z');
  assert.equal(shortcutLabel('redo', true), '⌘⇧Z');
  for (const combos of Object.values(COMBOS)) for (const c of combos) assert.doesNotThrow(() => parseCombo(c));
});
