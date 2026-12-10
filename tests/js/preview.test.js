// Pure preview logic: geometry/gizmo maths, media sync decisions, font
// resolution + text measurement glue, drops and the effects filter.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  boxStyle, buildLayers, clientToProject, editableProps, handleReach, hitTest, rotateBy,
  scaleFromHandle, snapAngle, snapMove, toLocal,
} from '../../saor/web/js/features/preview/geometry.js';
import { DRIFT, SEEK_EPS, clipGains, nearbyMediaClips, syncAction } from '../../saor/web/js/features/preview/mediaSync.js';
import { cssFont, measureTextClip, resolveFont } from '../../saor/web/js/features/preview/textLayout.js';
import { accepts, dropCommand } from '../../saor/web/js/features/preview/drop.js';
import { effectsFilter, mirrorAxis } from '../../saor/web/js/features/preview/compositor.js';

const close = (a, b, tol = 1e-9) => assert.ok(Math.abs(a - b) <= tol, `${a} != ${b}`);
const W = 1920, H = 1080;
const NO_CROP = { left: 0, top: 0, right: 0, bottom: 0 };

function visual(id, props = {}) {
  return {
    id, type: 'shape', start: 0, duration: 5, x: 960, y: 540, scale: 1, rotation: 0, opacity: 1,
    crop: NO_CROP, keyframes: {}, transitionIn: null, transitionOut: null,
    shape: { kind: 'rect', width: 400, height: 200 }, ...props,
  };
}
const project = (tracks, assets = []) => ({ width: W, height: H, assets, tracks });
const track = (clips, extra = {}) => ({ id: `tr_${clips[0]?.id}`, hidden: false, muted: false, locked: false, clips, ...extra });
const natural = (clip) => ({ width: clip.shape.width, height: clip.shape.height });

// ---------------------------------------------------------------- geometry

test('buildLayers: bottom track first, hidden tracks skipped, drawn box from resolved state', () => {
  const a = visual('a'), b = visual('b', { x: 100, scale: 2 }), c = visual('c');
  const layers = buildLayers(project([track([a]), track([b]), track([c], { hidden: true })]), 1, natural);
  assert.deepEqual(layers.map((l) => l.clip.id), ['a', 'b']);
  assert.deepEqual(layers[1].box, { cx: 100, cy: 540, w: 800, h: 400, rotation: 0 });
});

test('hitTest picks the topmost clip and respects rotation and crop', () => {
  const bottom = visual('bottom', { shape: { kind: 'rect', width: 1920, height: 1080 } });
  const top = visual('top', { rotation: 90 }); // 400x200 turned upright: 200 wide, 400 tall
  const layers = buildLayers(project([track([bottom]), track([top])]), 0, natural);
  assert.equal(hitTest(layers, 960, 540 + 150).clip.id, 'top'); // inside the rotated box
  assert.equal(hitTest(layers, 960 + 150, 540).clip.id, 'bottom'); // inside unrotated, outside rotated
  assert.equal(hitTest(layers, -5, -5), null);
  const cropped = buildLayers(project([track([visual('c', { crop: { left: 0.5, top: 0, right: 0, bottom: 0 } })])]), 0, natural);
  assert.equal(hitTest(cropped, 960 - 100, 540), null); // left half cropped away
  assert.equal(hitTest(cropped, 960 + 100, 540).clip.id, 'c');
});

test('toLocal undoes a clockwise rotation', () => {
  const p = toLocal({ cx: 0, cy: 0, w: 10, h: 10, rotation: 90 }, 0, 5); // below centre, y down
  close(p.x, 5);
  close(p.y, 0);
});

test('handles scale uniformly about the centre, relative to the grab point', () => {
  const box = { cx: 960, cy: 540, w: 400, h: 200, rotation: 0 };
  close(handleReach('se', box, 1160, 640), 1);
  close(handleReach('e', box, 1360, 9999), 2); // edge handles only read their own axis
  close(scaleFromHandle('se', box, 1.5, { x: 1160, y: 640 }, { x: 1360, y: 740 }), 3);
  close(scaleFromHandle('nw', box, 1, { x: 760, y: 440 }, { x: 860, y: 490 }), 0.5);
  close(scaleFromHandle('n', box, 1, { x: 960, y: 440 }, { x: 960, y: 700 }), 0); // past the centre clamps to 0
  const turned = { ...box, rotation: 90 }; // 'e' handle now points down
  close(scaleFromHandle('e', turned, 1, { x: 960, y: 740 }, { x: 960, y: 940 }), 2);
});

test('rotateBy accumulates across ±180° and snapAngle rounds to 15°', () => {
  const box = { cx: 0, cy: 0, w: 10, h: 10, rotation: 0 };
  let r = rotateBy(box, 0, { x: 0, y: -10 }, { x: 10, y: 0 }); // top -> right = 90° clockwise
  close(r, 90);
  r = rotateBy(box, r, { x: 10, y: 0 }, { x: 0, y: 10 });
  r = rotateBy(box, r, { x: 0, y: 10 }, { x: -10, y: 0.001 });
  close(r, 270, 0.01);
  assert.equal(snapAngle(52), 45);
  assert.equal(snapAngle(-8), -15);
});

test('snapMove snaps bounds edges/centre to the frame and reports guides', () => {
  const box = { cx: 300, cy: 300, w: 200, h: 100, rotation: 0 };
  const s = snapMove(box, -195, 238, { width: W, height: H }, 8); // left edge -> 5 (snap 0); centre y -> 538 (snap 540)
  assert.deepEqual(s, { dx: -200, dy: 240, guides: [{ axis: 'x', pos: 0 }, { axis: 'y', pos: 540 }] });
  assert.deepEqual(snapMove(box, 50, 50, { width: W, height: H }, 8).guides, []);
  const rotated = snapMove({ ...box, rotation: 90 }, -248, 0, { width: W, height: H }, 4); // bounds now 100 wide
  assert.equal(rotated.dx, -250);
});

test('editableProps reads keyframes at the playhead but ignores transitions', () => {
  const clip = visual('k', {
    start: 2, keyframes: { x: [{ time: 0, value: 0, easing: 'linear' }, { time: 2, value: 100, easing: 'linear' }] },
    transitionIn: { type: 'slide-left', duration: 1 },
  });
  const p = editableProps(clip, 3);
  assert.equal(p.x, 50);
  assert.equal(p.y, 540);
});

test('view helpers: client -> project px and selection box CSS', () => {
  assert.deepEqual(clientToProject({ left: 10, top: 20, width: 480, height: 270 }, { width: W, height: H }, 250, 155), { x: 960, y: 540 });
  const css = boxStyle({ cx: 960, cy: 540, w: 960, h: 540, rotation: 30 }, { width: W, height: H });
  assert.deepEqual(css, { left: '25%', top: '25%', width: '50%', height: '50%', transform: 'rotate(30deg)' });
});

// --------------------------------------------------------------- media sync

const media = (props = {}) => ({ id: 'v', type: 'video', assetId: 'a', start: 10, duration: 5, trimStart: 2, speed: 2, ...props });
const el = (props = {}) => ({ paused: true, ended: false, currentTime: 0, duration: 100, ...props });

test('nearbyMediaClips: pre-roll ahead, keep a little behind, ignore text/shapes', () => {
  const p = project([track([media({ id: 'soon', start: 11 }), media({ id: 'later', start: 20 })]), track([visual('t')])]);
  assert.deepEqual(nearbyMediaClips(p, 9.5).map((x) => x.clip.id), ['soon']);
  assert.deepEqual(nearbyMediaClips(p, 16.5).map((x) => x.clip.id), ['soon']);
  assert.deepEqual(nearbyMediaClips(p, 17.5).map((x) => x.clip.id), []);
});

test('syncAction paused: exact seek to the source time (+SEEK_EPS), no play', () => {
  const clip = media();
  const a = syncAction(clip, 11, false, el()); // source = 2 + 1*2 = 4
  close(a.seekTo, 4 + SEEK_EPS);
  assert.equal(a.play, false);
  assert.equal(syncAction(clip, 11, false, el({ currentTime: 4 + SEEK_EPS })).seekTo, null);
  close(syncAction(clip, 11, false, el({ duration: 3 })).seekTo, 3 - 1e-3); // holds the last frame
});

test('syncAction playing: play, re-seek only beyond the drift threshold', () => {
  const clip = media();
  assert.deepEqual(syncAction(clip, 11, true, el({ currentTime: 4 + DRIFT / 2 })), { seekTo: null, play: true });
  const far = syncAction(clip, 11, true, el({ currentTime: 4 + DRIFT * 2, paused: false }));
  close(far.seekTo, 4);
  assert.equal(syncAction(clip, 11, true, el({ ended: true, currentTime: 4 })).play, false);
});

test('syncAction outside the clip: cue the first frame before it, leave it after', () => {
  const clip = media();
  const before = syncAction(clip, 9, true, el({ currentTime: 50 }));
  close(before.seekTo, 2 + SEEK_EPS);
  assert.equal(before.play, false);
  assert.deepEqual(syncAction(clip, 15.5, true, el({ paused: false })), { seekTo: null, play: false });
});

test('clipGains: shared audioGain, muted tracks/clips and silent assets excluded', () => {
  const base = { start: 0, duration: 10, volume: 2, muted: false, audioFadeIn: 2, audioFadeOut: 0 };
  const p = project([
    track([media({ id: 'loud', ...base })]),
    track([media({ id: 'quiet', ...base, assetId: 'silent' })]),
    track([media({ id: 'trackMuted', ...base })], { muted: true }),
  ], [{ id: 'a', hasAudio: true }, { id: 'silent', hasAudio: false }]);
  const g = clipGains(p, 1);
  assert.deepEqual([...g.keys()], ['loud']);
  close(g.get('loud'), 1); // volume 2 × fade-in 1/2
});

// --------------------------------------------------------------------- text

const FONTS = [
  { family: 'Inter', styles: [{ weight: 400, italic: false }, { weight: 700, italic: false }, { weight: 400, italic: true }] },
  { family: 'Roboto Mono', styles: [{ weight: 300, italic: false }, { weight: 500, italic: false }] },
];

test('resolveFont follows 5.9: family case-insensitive, unknown -> Inter, italic first, nearest weight, ties heavier', () => {
  assert.deepEqual(resolveFont(FONTS, 'roboto mono', 400, false), { family: 'Roboto Mono', weight: 500, italic: false, known: true });
  assert.deepEqual(resolveFont(FONTS, 'Nope', 650, false), { family: 'Inter', weight: 700, italic: false, known: true });
  assert.deepEqual(resolveFont(FONTS, 'Inter', 700, true), { family: 'Inter', weight: 400, italic: true, known: true });
  assert.deepEqual(resolveFont(FONTS, 'Roboto Mono', 700, true), { family: 'Roboto Mono', weight: 500, italic: false, known: true });
  assert.equal(resolveFont([], 'Inter', 700, false).known, false);
  assert.equal(cssFont({ family: 'Inter', weight: 700, italic: true }, 1000, 'sans-serif'), 'italic 700 1000px "Inter", sans-serif');
});

test('measureTextClip measures at 1000 px with kerning off and scales to fontSize', () => {
  const calls = [];
  const ctx = {
    font: '', fontKerning: 'normal', letterSpacing: '',
    measureText(s) {
      calls.push([this.font, this.fontKerning]);
      return { width: s.length * 500, fontBoundingBoxAscent: 900, fontBoundingBoxDescent: 300 };
    },
  };
  const text = {
    content: 'ab\nabcd', fontFamily: 'Inter', fontSize: 100, fontWeight: 700, italic: false,
    align: 'center', lineHeight: 1.2, boxWidth: null, background: { padding: 10 },
  };
  const l = measureTextClip(ctx, text, FONTS, 'sans-serif');
  assert.ok(calls.every(([font, kern]) => font === '700 1000px "Inter"' && kern === 'none'));
  close(l.width, 200 + 20); // widest line 4 chars × 50 px + 2·pad
  close(l.height, 2 * 120 + 20);
  close(l.lines[0].x, 10 + 50); // centred
  close(l.lines[0].baseline, 10 + (120 - 120) / 2 + 90);
});

// -------------------------------------------------------------------- drops

test('dropCommand maps library payloads to commands at the playhead', () => {
  const opts = { time: 3, point: { x: 100.4, y: 200.6 } };
  assert.equal(accepts({ kind: 'files' }), false);
  assert.deepEqual(dropCommand({ kind: 'asset', assetId: 'a' }, { ...opts, asset: { id: 'a', kind: 'video' } }),
    { name: 'add_clip', params: { assetId: 'a', start: 3, props: { x: 100, y: 201 } } });
  assert.deepEqual(dropCommand({ kind: 'asset', assetId: 'm' }, { ...opts, asset: { id: 'm', kind: 'audio' } }),
    { name: 'add_clip', params: { assetId: 'm', start: 3 } });
  assert.deepEqual(dropCommand({ kind: 'text', params: { content: 'Hi', style: { fontSize: 50 } } }, opts),
    { name: 'add_text', params: { content: 'Hi', style: { fontSize: 50 }, start: 3, x: 100, y: 201 } });
  assert.deepEqual(dropCommand({ kind: 'shape', params: { kind: 'arrow' } }, opts),
    { name: 'add_shape', params: { kind: 'arrow', start: 3, x: 100, y: 201 } });
  const hit = { id: 'c', start: 2, duration: 4 };
  assert.equal(dropCommand({ kind: 'transition', type: 'fade', duration: 0.5 }, { ...opts, hit }).params.which, 'in');
  assert.equal(dropCommand({ kind: 'transition', type: 'fade', duration: 0.5 }, { ...opts, time: 5, hit }).params.which, 'out');
  assert.equal(dropCommand({ kind: 'transition', type: 'fade' }, opts), null);
});

// ------------------------------------------------------------------ effects

test('mirrorAxis: a flipped clip mirrors its visible part onto itself (5.7 step 3b)', () => {
  const w = 400;
  assert.equal(mirrorAxis(NO_CROP, w), 0);                             // uncropped: the box centre
  const crops = [{ ...NO_CROP, left: 0.25 }, { ...NO_CROP, right: 0.4 }, { left: 0.1, top: 0.2, right: 0.35, bottom: 0 }];
  for (const crop of crops) {
    const a = mirrorAxis(crop, w);
    const visible = [-w / 2 + crop.left * w, w / 2 - crop.right * w];    // box-centre coordinates
    const mirrored = visible.map((x) => 2 * a - x).reverse();             // x -> 2a - x
    close(mirrored[0], visible[0]);
    close(mirrored[1], visible[1]);
    // Same line as the renderer's: the centre of cropRect (timing.crop_rect), here from the box's left edge.
    close(a + w / 2, crop.left * w + ((1 - crop.left - crop.right) * w) / 2);
  }
});

test('effectsFilter: none when neutral, CSS order with blur in view px', () => {
  assert.equal(effectsFilter({ brightness: 1, contrast: 1, saturation: 1, blur: 0 }, 0.5), 'none');
  assert.equal(effectsFilter({ brightness: 1.2, contrast: 0.8, saturation: 0, blur: 10 }, 0.5),
    'brightness(1.2) contrast(0.8) saturate(0) blur(5px)');
});
