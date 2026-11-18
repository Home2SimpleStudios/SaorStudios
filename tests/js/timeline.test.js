import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  clampPps, fitPps, ppsToSlider, roundToFrame, rulerLabel, sliderToPps, snapToFrame, tickSpacing, ticks, zoomScroll,
} from '../../clipwright/web/js/features/timeline/geometry.js';
import { nearest, snapDelta, snapPoints, snapTime } from '../../clipwright/web/js/features/timeline/snapping.js';
import {
  clampTrim, nearestValidShift, placeNew, resolveMove, trimBounds, trimPatch,
} from '../../clipwright/web/js/features/timeline/placement.js';
import { clickSelection, clipsInRect, displayTracks, rowAt, trackKind } from '../../clipwright/web/js/features/timeline/layout.js';
import { spriteCount, spriteIndex, tileCount, visibleTiles } from '../../clipwright/web/js/features/timeline/filmstrip.js';
import { resamplePeaks, wavePath } from '../../clipwright/web/js/features/timeline/waveform.js';

const close = (a, b, eps = 1e-9) => assert.ok(Math.abs(a - b) < eps, `${a} ≈ ${b}`);
const clip = (id, start, duration, extra = {}) => ({ id, type: 'text', start, duration, ...extra });

// ---------------------------------------------------------------- geometry

test('pps clamps to 2..2000 and zoom-to-fit follows 10.6', () => {
  assert.equal(clampPps(1), 2);
  assert.equal(clampPps(5000), 2000);
  close(fitPps(1048, 10), 100);
  close(fitPps(1048, 0), 1000); // duration floor of 1 s
});

test('zoomScroll keeps the anchored time in place', () => {
  const scroll = zoomScroll(500, 100, 200, 300); // t = 8 s under x = 300
  close((scroll + 300) / 200, 8);
  assert.equal(zoomScroll(0, 100, 50, 10), 0); // never negative
});

test('slider mapping is logarithmic and round-trips', () => {
  assert.equal(ppsToSlider(2), 0);
  assert.equal(ppsToSlider(2000), 1000);
  for (const pps of [2, 10, 100, 777, 2000]) assert.ok(Math.abs(sliderToPps(ppsToSlider(pps)) / pps - 1) < 0.01);
});

test('snapToFrame floors to the frame time', () => {
  close(snapToFrame(1.0499, 10), 1.0);
  close(snapToFrame(0.1 * 3, 10), 0.3); // float noise handled by EPS
  assert.equal(snapToFrame(-1, 30), 0);
  close(roundToFrame(1.049, 10), 1.0);
  close(roundToFrame(1.051, 10), 1.1);
});

test('tick spacing adapts from frames to minutes', () => {
  const fine = tickSpacing(2000, 30);
  close(fine.major, 2 / 30); // 133 px
  close(fine.minor, 1 / 30);
  const mid = tickSpacing(100, 30);
  assert.equal(mid.major, 1);
  close(mid.minor, 5 / 30);
  assert.equal(mid.ratio, 6);
  const coarse = tickSpacing(2, 30);
  assert.equal(coarse.major, 60);
  assert.ok(coarse.minor * 2 >= 10 && Number.isInteger(coarse.major / coarse.minor));
  for (const pps of [2, 7, 33, 100, 250, 900, 2000]) {
    const s = tickSpacing(pps, 24);
    assert.ok(s.major * pps >= 80, `major at ${pps}`);
    assert.ok(Math.abs(s.major / s.minor - s.ratio) < 1e-6);
  }
});

test('ruler labels and tick lists', () => {
  assert.equal(rulerLabel(0, 30), '0:00');
  assert.equal(rulerLabel(75, 30), '1:15');
  assert.equal(rulerLabel(3723, 30), '1:02:03');
  assert.equal(rulerLabel(1.5, 30), '15f');
  const list = ticks(0.9, 2.1, { major: 1, minor: 0.5, ratio: 2 });
  assert.deepEqual(list.map((t) => [t.t, t.major]), [[0.5, false], [1, true], [1.5, false], [2, true], [2.5, false]]);
});

// ---------------------------------------------------------------- snapping

const project = {
  markers: [{ id: 'm', time: 7 }],
  tracks: [{ id: 't0', clips: [clip('a', 0, 2), clip('b', 4, 2)] }, { id: 't1', clips: [clip('c', 1, 1)] }],
};

test('snap points include 0, playhead, markers and clip edges except excluded', () => {
  assert.deepEqual(snapPoints(project, { exclude: new Set(['b']), playhead: 3.5 }), [0, 1, 2, 3.5, 7]);
  assert.deepEqual(snapPoints(project), [0, 1, 2, 4, 6, 7]);
});

test('nearest / snapDelta / snapTime', () => {
  const pts = [0, 1, 2, 4];
  assert.equal(nearest(pts, 2.9), 2);
  assert.equal(nearest(pts, 3.1), 4);
  assert.equal(nearest([], 1), null);
  assert.deepEqual(snapDelta([1.95, 3.97], pts, 0.1), { delta: 4 - 3.97, at: 4 });
  assert.equal(snapDelta([2.5], pts, 0.1), null);
  assert.deepEqual(snapTime(0.96, pts, 0.05), { time: 1, at: 1 });
  assert.deepEqual(snapTime(0.5, pts, 0.05), { time: 0.5, at: null });
});

// ---------------------------------------------------------------- placement

const tracks = () => [
  { id: 't0', locked: false, clips: [clip('a', 0, 2), clip('b', 4, 2)] },
  { id: 't1', locked: false, clips: [clip('c', 10, 1)] },
  { id: 't2', locked: true, clips: [] },
];

test('a free move keeps its delta; time 0 clamps', () => {
  const t = tracks();
  assert.deepEqual(resolveMove(t, [{ id: 'b', trackIndex: 0, start: 4, duration: 2 }], 1, 0), { dt: 1, valid: true });
  assert.deepEqual(resolveMove(t, [{ id: 'c', trackIndex: 1, start: 10, duration: 1 }], -20, 0), { dt: -10, valid: true });
});

test('a colliding move lands flush on the nearer side', () => {
  const t = tracks();
  const b = [{ id: 'b', trackIndex: 0, start: 4, duration: 2 }];
  close(resolveMove(t, b, -2.5, 0).dt, -2); // would overlap a (0..2): lands at 2
  const c = [{ id: 'c', trackIndex: 1, start: 10, duration: 1 }];
  close(resolveMove(t, c, -5.2, -1).dt, -4); // onto t0 at 4.8 → after b at 6
  assert.equal(resolveMove(t, c, -5.2, -1, 0.5).valid, false); // too far with maxShift
});

test('moves onto locked or missing tracks are invalid; multi-clip moves ignore themselves', () => {
  const t = tracks();
  assert.equal(resolveMove(t, [{ id: 'c', trackIndex: 1, start: 10, duration: 1 }], 0, 1).valid, false);
  assert.equal(resolveMove(t, [{ id: 'a', trackIndex: 0, start: 0, duration: 2 }], 0, -1).valid, false);
  const both = [{ id: 'a', trackIndex: 0, start: 0, duration: 2 }, { id: 'b', trackIndex: 0, start: 4, duration: 2 }];
  assert.deepEqual(resolveMove(t, both, 3, 0), { dt: 3, valid: true });
});

test('nearestValidShift with no room near reports invalid', () => {
  const r = nearestValidShift([{ start: 1, end: 2, others: [clip('x', 0, 10)] }], 0, 1);
  assert.equal(r.valid, false);
});

test('placeNew finds a slot for a drop', () => {
  const t = tracks();
  assert.deepEqual(placeNew(t[0], 2, 2), { start: 2, valid: true });
  assert.deepEqual(placeNew(t[0], 2.5, 2), { start: 2, valid: true });
  assert.equal(placeNew(t[2], 0, 1).valid, false); // locked
  assert.deepEqual(placeNew(null, 3, 5), { start: 3, valid: true }); // new track
});

test('trim bounds: neighbours, min duration, source limits with speed', () => {
  const c = clip('v', 5, 4, { type: 'video', trimStart: 1, speed: 2 });
  const others = [clip('a', 0, 2), c, clip('n', 12, 1)];
  const b = trimBounds(c, others, { duration: 20 });
  close(b.minStart, 4.5); // trimStart 1 at speed 2 → 0.5 s earlier
  close(b.maxStart, 8.99);
  close(b.minEnd, 5.01);
  close(b.maxEnd, 12); // asset would allow 5 + 19/2 = 14.5; neighbour at 12 wins
  const t = trimBounds(clip('t', 5, 1), others, null);
  close(t.minStart, 2);
  close(t.maxEnd, 12);
  assert.equal(clampTrim(b, 'start', 0), b.minStart);
  assert.equal(clampTrim(b, 'end', 99), 12);
});

test('trimPatch mirrors trim_clip', () => {
  const c = clip('v', 5, 4, { type: 'video', trimStart: 1, speed: 2, keyframes: { x: [{ time: 1, value: 0, easing: 'linear' }] } });
  const p = trimPatch(c, 'start', 6);
  assert.equal(p.start, 6);
  assert.equal(p.duration, 3);
  assert.equal(p.trimStart, 3);
  assert.equal(p.keyframes.x[0].time, 0);
  assert.deepEqual(trimPatch(c, 'end', 7), { duration: 2 });
  assert.equal(trimPatch(clip('t', 1, 2), 'start', 1.5).trimStart, undefined);
});

// ---------------------------------------------------------------- layout

test('track kind follows the tallest clip type', () => {
  assert.equal(trackKind({ clips: [] }), 'empty');
  assert.equal(trackKind({ clips: [clip('a', 0, 1, { type: 'text' }), clip('b', 1, 1, { type: 'audio' })] }), 'audio');
  assert.equal(trackKind({ clips: [clip('a', 0, 1, { type: 'image' }), clip('b', 1, 1, { type: 'video' })] }), 'video');
});

test('display order puts the top layer first', () => {
  assert.deepEqual(displayTracks([{ id: 'a' }, { id: 'b' }]).map((d) => [d.track.id, d.index]), [['b', 1], ['a', 0]]);
});

test('rowAt maps y to rows and the new-track zones', () => {
  const rows = [{ index: 1, top: 16, bottom: 68 }, { index: 0, top: 68, bottom: 104 }];
  assert.deepEqual(rowAt(rows, 5), { zone: 'top' });
  assert.deepEqual(rowAt(rows, 20), { index: 1 });
  assert.deepEqual(rowAt(rows, 70), { index: 0 });
  assert.deepEqual(rowAt(rows, 200), { zone: 'bottom' });
  assert.deepEqual(rowAt([], 0), { zone: 'bottom' });
});

test('marquee hits clips crossing the rectangle', () => {
  const t = tracks();
  const rows = [{ index: 1, top: 0, bottom: 50 }, { index: 0, top: 50, bottom: 100 }];
  assert.deepEqual(clipsInRect(t, rows, 10, { x0: 15, x1: 45, y0: 40, y1: 60 }), ['a', 'b']);
  assert.deepEqual(clipsInRect(t, rows, 10, { x0: 95, x1: 120, y0: 0, y1: 10 }), ['c']);
  assert.deepEqual(clipsInRect(t, rows, 10, { x0: 21, x1: 39, y0: 60, y1: 70 }), []);
});

test('click selection: replace, toggle, add', () => {
  assert.deepEqual(clickSelection(['a'], 'b'), ['b']);
  assert.deepEqual(clickSelection(['a', 'b'], 'b', { toggle: true }), ['a']);
  assert.deepEqual(clickSelection(['a'], 'b', { toggle: true }), ['a', 'b']);
  assert.deepEqual(clickSelection(['a'], 'a', { add: true }), ['a']);
});

// ---------------------------------------------------------------- waveform

test('resamplePeaks takes the max per column over the source window', () => {
  const peaks = [0.1, 0.5, 0.2, 0.9, 0.3, 0.0];
  assert.deepEqual(resamplePeaks(peaks, 2, 0, 3, 3), [0.5, 0.9, 0.3]);
  assert.deepEqual(resamplePeaks(peaks, 2, 1, 2, 2), [0.2, 0.9]);
  assert.deepEqual(resamplePeaks(peaks, 2, 2.5, 4, 3), [0.0, 0, 0]);
});

test('wavePath mirrors around the centre line', () => {
  assert.equal(wavePath([0]), '');
  assert.equal(wavePath([0, 1]), 'M0 50.0L1 4.0L1 96.0L0 50.0Z');
});

// ---------------------------------------------------------------- filmstrip

test('sprite count follows zoom in powers of two, capped at 200', () => {
  assert.equal(spriteCount({ assetDuration: 8, pps: 100, tileW: 48 }), 32); // ideal 16.7
  assert.equal(spriteCount({ assetDuration: 8, pps: 110, tileW: 48 }), 32); // same bucket: no refetch
  assert.equal(spriteCount({ assetDuration: 8, pps: 100, tileW: 48, speed: 2 }), 16);
  assert.equal(spriteCount({ assetDuration: 600, pps: 2000, tileW: 48 }), 200);
  assert.equal(spriteCount({ assetDuration: 1, pps: 2, tileW: 48 }), 1);
});

test('tiles keep their width and show the frame under them (trimStart, speed)', () => {
  assert.equal(tileCount(2, 100, 48), 5);
  const layout = { trimStart: 0, speed: 1, pps: 100, tileW: 50, assetDuration: 10, count: 20 };
  assert.equal(spriteIndex(0, layout), 0); // source 0.25 s
  assert.equal(spriteIndex(3, layout), 3); // source 1.75 s
  assert.equal(spriteIndex(0, { ...layout, trimStart: 5 }), 10);
  assert.equal(spriteIndex(3, { ...layout, speed: 2 }), 7); // source 3.5 s
  assert.equal(spriteIndex(999, layout), 19); // clamped to the last frame
  // zoomed far in: neighbouring tiles repeat a frame instead of stretching
  const zoomed = { ...layout, pps: 2000 };
  assert.equal(spriteIndex(0, zoomed), spriteIndex(1, zoomed));
});

test('only tiles near the viewport are rendered', () => {
  assert.deepEqual(visibleTiles({ left: 0, tiles: 1000, tileW: 50, scrollX: 5000, viewportWidth: 1000 }), [80, 144]);
  assert.equal(visibleTiles({ left: 9000, tiles: 10, tileW: 50, scrollX: 0, viewportWidth: 1000 }), null);
  assert.equal(visibleTiles({ left: 0, tiles: 10, tileW: 50, scrollX: 2000, viewportWidth: 1000 }), null);
  assert.deepEqual(visibleTiles({ left: 100, tiles: 10, tileW: 50, scrollX: 0, viewportWidth: 1000 }), [0, 10]);
});
