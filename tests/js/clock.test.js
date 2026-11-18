import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createClock } from '../../clipwright/web/js/core/clock.js';

// A manual clock: wall time and animation frames advance only when the test says so.
function harness(duration = 10) {
  let wall = 0;
  let pending = null;
  const clock = createClock({
    now: () => wall,
    requestFrame: (cb) => { pending = cb; return 1; },
    cancelFrame: () => { pending = null; },
    getDuration: () => duration,
  });
  const advance = (seconds) => {
    wall += seconds;
    const cb = pending;
    pending = null;
    if (cb) cb();
  };
  return { clock, advance };
}

test('plays in wall time and stops at the end', () => {
  const { clock, advance } = harness(2);
  const seen = [];
  clock.subscribe((t, playing) => seen.push([t, playing]));
  clock.play();
  advance(0.5);
  assert.equal(clock.time, 0.5);
  advance(2);
  assert.equal(clock.time, 2);
  assert.equal(clock.playing, false);
  assert.deepEqual(seen.at(-1), [2, false]);
});

test('seek clamps, keeps playing, and play from the end restarts', () => {
  const { clock, advance } = harness(4);
  clock.seek(-3);
  assert.equal(clock.time, 0);
  clock.seek(99);
  assert.equal(clock.time, 4);
  clock.play();
  assert.equal(clock.time, 0);
  advance(1);
  clock.seek(3);
  advance(0.5);
  assert.equal(clock.time, 3.5);
  clock.pause();
  advance(1);
  assert.equal(clock.time, 3.5);
});

test('play is a no-op on an empty timeline; unsubscribe works', () => {
  const { clock } = harness(0);
  let calls = 0;
  const off = clock.subscribe(() => calls++);
  clock.play();
  assert.equal(clock.playing, false);
  off();
  clock.seek(0);
  assert.equal(calls, 0);
});
