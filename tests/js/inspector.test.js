import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  FIELDS, applies, clampField, fromDisplay, getPath, limits, numberProps, patchAt, toDisplay,
} from '../../saor/web/js/features/inspector/fields.js';
import {
  adjacentKeyframe, displayValue, frameTolerance, keyframeNavLabel, keyframeState, keyframeTimes,
  toggleKeyframeCommand,
} from '../../saor/web/js/features/inspector/keyframes.js';
import {
  bulkTargets, bulkTransitionBatch, commonValue, frameScale, nullableGroupPatch, resetTransformCommands,
  sourceRange, speedDraft, transitionCommand, zoomParams,
} from '../../saor/web/js/features/inspector/commands.js';
import {
  evenSize, fontFamilies, fontWeights, fpsOptions, joinColor, nearestWeight, resolutionKey, splitColor,
} from '../../saor/web/js/features/inspector/values.js';

const project = { width: 1920, height: 1080, fps: 30 };
const textClip = (extra = {}) => ({
  id: 'c1', type: 'text', start: 2, duration: 4, x: 960, y: 540, scale: 1, rotation: 0, opacity: 1,
  crop: { left: 0.2, top: 0, right: 0.3, bottom: 0 }, keyframes: {}, ...extra,
});

// ------------------------------------------------------------------ fields

test('paths: get and nested patch', () => {
  assert.equal(getPath({ text: { stroke: { width: 3 } } }, 'text.stroke.width'), 3);
  assert.equal(getPath({ text: { stroke: null } }, 'text.stroke.width'), undefined);
  assert.deepEqual(patchAt('text.stroke.width', 2), { text: { stroke: { width: 2 } } });
  assert.deepEqual(patchAt('opacity', 0.5), { opacity: 0.5 });
});

test('display conversion: opacity/scale as %, rounding noise removed', () => {
  assert.equal(toDisplay('opacity', 0.35), 35);
  assert.equal(fromDisplay('opacity', 35), 0.35);
  assert.equal(toDisplay('scale', 1.5), 150);
  assert.equal(fromDisplay('effects.brightness', 120), 1.2);
  assert.equal(toDisplay('x', 12.5), 12.5);
});

test('limits: crop keeps opposite edges below 1, fades and transitions within the clip', () => {
  const clip = textClip();
  assert.deepEqual(limits('crop.left', clip), { min: 0, max: 0.69 });
  assert.equal(clampField('crop.right', 0.95, clip), 0.79);
  assert.equal(limits('audioFadeIn', { duration: 3 }).max, 3);
  assert.equal(limits('transitionIn.duration', { duration: 100 }).max, 60);
  assert.equal(limits('x', clip).max, 100000);
});

test('numberProps are in display units with the slider range', () => {
  const p = numberProps('opacity', null);
  assert.equal(p.max, 100);
  assert.equal(p.unit, '%');
  assert.deepEqual(p.slider, { min: 0, max: 100 });
  assert.equal(numberProps('x', null).slider, undefined);
});

test('applies follows EDITABLE_BY_TYPE', () => {
  assert.ok(applies('text', 'text.color'));
  assert.ok(!applies('audio', 'x'));
  assert.ok(applies('audio', 'volume'));
  assert.ok(!applies('image', 'speed'));
  assert.ok(applies('video', 'trimStart'));
  assert.ok(applies('shape', 'crop.left'));
  assert.ok(!applies('text', 'volume'));
  for (const type of ['video', 'image', 'text', 'shape']) assert.ok(applies(type, 'flipX'), type);
  assert.ok(!applies('audio', 'flipX'));
});

test('every field has a label and a valid range', () => {
  for (const [path, f] of Object.entries(FIELDS)) {
    assert.ok(f.label !== undefined, path);
    assert.ok(f.min < f.max, path);
  }
});

// --------------------------------------------------------------- keyframes

const animated = textClip({
  keyframes: {
    y: [{ time: 0, value: 1000, easing: 'linear' }, { time: 2, value: 600, easing: 'linear' }],
    scale: [{ time: 1, value: 2, easing: 'hold' }],
  },
});

test('keyframe state: none / animated / on with half-frame tolerance', () => {
  const tol = frameTolerance(30);
  assert.equal(keyframeState([], 1, tol), 'none');
  assert.equal(keyframeState(animated.keyframes.y, 1, tol), 'animated');
  assert.equal(keyframeState(animated.keyframes.y, 2.01, tol), 'on');
  assert.equal(keyframeState(animated.keyframes.y, 2.02, tol), 'animated');
});

test('displayValue interpolates animated props and falls back to the base value', () => {
  assert.equal(displayValue(animated, 'y', 1), 800);
  assert.equal(displayValue(animated, 'x', 1), 960);
});

test('keyframe times, prev/next navigation and the nav label', () => {
  const times = keyframeTimes(animated);
  assert.deepEqual(times, [0, 1, 2]);
  const tol = frameTolerance(30);
  assert.equal(adjacentKeyframe(times, 1, 1, tol), 2);
  assert.equal(adjacentKeyframe(times, 1, -1, tol), 0);
  assert.equal(adjacentKeyframe(times, 0.5, -1, tol), 0);
  assert.equal(adjacentKeyframe(times, 2, 1, tol), null);
  assert.equal(keyframeNavLabel(times, 1, tol), 'Keyframe 2 of 3');
  assert.equal(keyframeNavLabel(times, 1.5, tol), '3 keyframes');
});

test('toggle adds the shown value at the playhead, or removes the keyframe there', () => {
  const tol = frameTolerance(30);
  assert.deepEqual(toggleKeyframeCommand(animated, 'y', 1, tol), {
    name: 'set_keyframe', params: { clipId: 'c1', property: 'y', time: 1, value: 800, easing: 'linear' },
  });
  assert.deepEqual(toggleKeyframeCommand(animated, 'y', 2.01, tol), {
    name: 'remove_keyframe', params: { clipId: 'c1', property: 'y', time: 2 },
  });
  assert.equal(toggleKeyframeCommand(animated, 'x', 1, tol).params.value, 960);
});

// ---------------------------------------------------------------- commands

test('nullable groups: enable with the complete default, disable with null', () => {
  assert.deepEqual(nullableGroupPatch('text.background', true), { text: { background: { color: '#000000b3', padding: 24, radius: 12 } } });
  assert.deepEqual(nullableGroupPatch('text.shadow', false), { text: { shadow: null } });
});

test('transition command: none removes, duration clamped to the clip', () => {
  const clip = textClip({ duration: 0.4 });
  assert.deepEqual(transitionCommand(clip, 'in', 'none').params, { clipId: 'c1', which: 'in', type: null, duration: 0.4 });
  assert.equal(transitionCommand(clip, 'out', 'fade', 2).params.duration, 0.4);
});

test('fit / fill scale and reset transform', () => {
  assert.equal(frameScale({ width: 960, height: 1080 }, project, 'fit'), 1);
  assert.equal(frameScale({ width: 960, height: 1080 }, project, 'fill'), 2);
  const cmds = resetTransformCommands(animated, project);
  assert.deepEqual(cmds.map((c) => c.name), ['clear_keyframes', 'update_clip']);
  assert.deepEqual(cmds[1].params.patch, { x: 960, y: 540, scale: 1, rotation: 0, opacity: 1 });
  assert.deepEqual(resetTransformCommands(textClip(), project).map((c) => c.name), ['update_clip']);
  // A flip corrects the source, like crop: Reset leaves it alone.
  assert.ok(!('flipX' in resetTransformCommands(textClip({ flipX: true }), project)[0].params.patch));
});

test('speed draft keeps the source range unless keepDuration', () => {
  const clip = { duration: 6, speed: 1, trimStart: 1 };
  assert.deepEqual(speedDraft(clip, 2, false), { speed: 2, duration: 3 });
  assert.deepEqual(speedDraft(clip, 2, true), { speed: 2 });
  assert.deepEqual(sourceRange({ duration: 4, speed: 1.5, trimStart: 1 }), [1, 7]);
});

test('zoom params start at the playhead, end with the clip, focus defaults to the centre', () => {
  const clip = textClip(); // 2..6
  const form = { scale: 2, duration: 3, ramp: 0.6, focusX: null, focusY: null, zoomOut: true };
  assert.deepEqual(zoomParams(clip, project, 4, form), {
    clipId: 'c1', start: 4, duration: 2, scale: 2, focusX: 960, focusY: 540, rampDuration: 0.6, easing: 'easeInOut', zoomOut: true,
  });
  assert.equal(zoomParams(clip, project, 0, form).start, 2);
  assert.equal(zoomParams(clip, project, 6, form), null);
  assert.equal(zoomParams(clip, project, 5.5, { ...form, focusX: 10 }).rampDuration, 0.25);
});

test('bulk targets: applicable clips only, locked ones skipped and counted', () => {
  const clips = [textClip({ id: 'a' }), { id: 'c', type: 'audio', start: 0, duration: 5 }, textClip({ id: 'd' })];
  const { targets, skipped } = bulkTargets(clips, 'opacity', new Set(['d']));
  assert.deepEqual(targets.map((c) => c.id), ['a']);
  assert.equal(skipped, 1);
  assert.deepEqual(bulkTargets(clips, 'muted').targets.map((c) => c.id), ['c']);
});

test('bulk transitions and common values', () => {
  const clips = [textClip({ id: 'a' }), { id: 'c', type: 'audio', start: 0, duration: 5 }];
  const cmd = bulkTransitionBatch(clips, 'in', 'fade', 0.5);
  assert.equal(cmd.params.commands.length, 1);
  assert.equal(bulkTransitionBatch([clips[1]], 'in', 'fade', 0.5), null);
  assert.equal(commonValue([{ v: 1 }, { v: 1 }], (c) => c.v), 1);
  assert.equal(commonValue([{ v: 1 }, { v: 2 }], (c) => c.v), undefined);
});

// ------------------------------------------------------------------ values

test('colours with alpha round-trip', () => {
  assert.deepEqual(splitColor('#000000B3'), { rgb: '#000000', alpha: 179 / 255 });
  assert.deepEqual(splitColor('#ff0000'), { rgb: '#ff0000', alpha: 1 });
  assert.equal(joinColor('#000000', 179 / 255), '#000000b3');
  assert.equal(joinColor('#FF0000', 1), '#ff0000');
  assert.equal(joinColor('#ff0000', 0), '#ff000000');
});

test('frame size helpers', () => {
  assert.equal(resolutionKey(1080, 1920), '1080x1920');
  assert.equal(resolutionKey(1000, 1000), 'custom');
  assert.equal(evenSize(1001, 16, 7680), 1002);
  assert.equal(evenSize(9999, 16, 7680), 7680);
  assert.equal(evenSize(3, 16, 4320), 16);
  assert.equal(fpsOptions(30).length, 8);
  assert.ok(fpsOptions(48).some((o) => o.value === '48'));
});

test('font choices: Inter fallback, family weights, nearest weight', () => {
  const fonts = [{ family: 'Inter', styles: [{ weight: 400 }, { weight: 700 }] }, { family: 'Mono', styles: [{ weight: 400 }] }];
  assert.deepEqual(fontFamilies([], 'Inter'), ['Inter']);
  assert.deepEqual(fontFamilies(fonts, 'Comic'), ['Inter', 'Mono', 'Comic']);
  assert.deepEqual(fontWeights(fonts, 'inter', 400), [400, 700]);
  assert.deepEqual(fontWeights(fonts, 'Mono', 700), [400, 700]);
  assert.equal(fontWeights([], 'Inter', 700).length, 9);
  assert.equal(nearestWeight(fonts, 'Inter', 550), 700);
  assert.equal(nearestWeight(fonts, 'Mono', 900), 400);
});
