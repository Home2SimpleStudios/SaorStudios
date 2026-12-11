// Library presets and helpers, export dialog options, recording placement on the timeline.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  assetMeta, bucketPeaks, filterAssets, proxyJob, transitionCommands, usageCounts, TEXT_PRESETS, SHAPE_PRESETS,
  TRANSITION_PRESETS,
} from '../../saor/web/js/features/library/presets.js';
import {
  defaultExportForm, exportParams, exportTitle, fpsOptions, outputHeight, resolutionOptions,
} from '../../saor/web/js/features/dialogs/options.js';
import { pipProps, recordingCommands } from '../../saor/web/js/features/recording/layout.js';

const project = { width: 1920, height: 1080, fps: 30, tracks: [] };

test('presets: six transitions of the model types, shapes and text produce command params', () => {
  assert.deepEqual(TRANSITION_PRESETS.map((t) => t.type).sort(),
    ['fade', 'slide-down', 'slide-left', 'slide-right', 'slide-up', 'zoom']);
  for (const s of SHAPE_PRESETS) assert.ok(['rect', 'ellipse', 'line', 'arrow'].includes(s.params.kind));
  for (const t of TEXT_PRESETS) {
    const p = t.params(project);
    assert.equal(typeof p.content, 'string');
    if (p.y !== undefined) assert.ok(p.y > 0 && p.y < 1080);
  }
});

test('transitionCommands: visual clips only, duration clamped to the clip', () => {
  const clips = [{ id: 'v', type: 'video', duration: 0.3 }, { id: 'a', type: 'audio', duration: 5 }, { id: 't', type: 'text', duration: 5 }];
  assert.deepEqual(transitionCommands(clips, 'in', 'fade', 0.5), [
    { name: 'set_transition', params: { clipId: 'v', which: 'in', type: 'fade', duration: 0.3 } },
    { name: 'set_transition', params: { clipId: 't', which: 'in', type: 'fade', duration: 0.5 } },
  ]);
});

test('usageCounts, filterAssets, assetMeta, proxyJob', () => {
  const p = { tracks: [{ clips: [{ assetId: 'a1' }, { assetId: 'a1' }, { type: 'text' }] }, { clips: [{ assetId: 'a2' }] }] };
  assert.deepEqual(usageCounts(p), { a1: 2, a2: 1 });
  const assets = [{ name: 'Screen.mp4', kind: 'video' }, { name: 'voice.wav', kind: 'audio' }];
  assert.equal(filterAssets(assets, 'screen', 'all').length, 1);
  assert.equal(filterAssets(assets, '', 'audio')[0].name, 'voice.wav');
  assert.equal(assetMeta({ kind: 'video', width: 640, height: 360, fps: 29.97 }), '640×360 · 29.97 fps');
  assert.equal(assetMeta({ kind: 'image', width: 10, height: 20 }), '10×20 · image');
  const jobs = [{ kind: 'proxy', assetId: 'a1', status: 'done' }, { kind: 'proxy', assetId: 'a1', status: 'running', progress: 0.5 }];
  assert.equal(proxyJob(jobs, 'a1').progress, 0.5);
  assert.equal(proxyJob(jobs, 'a2'), undefined);
  // One job serves every asset that uses the same file, in any project.
  const shared = [{ kind: 'proxy', assetId: 'a1', assetIds: ['a1', 'b7'], status: 'running', progress: 0.25 }];
  assert.equal(proxyJob(shared, 'b7').progress, 0.25);
  assert.equal(proxyJob(shared, 'a1').progress, 0.25);
  assert.equal(proxyJob(shared, 'a2'), undefined);
});

test('bucketPeaks keeps the maximum of each bucket', () => {
  assert.deepEqual(bucketPeaks([0.1, 0.9, 0.2, 0.4], 2), [0.9, 0.4]);
  assert.equal(bucketPeaks([0.5], 4).length, 4);
  assert.deepEqual(bucketPeaks([], 4), []);
});

test('resolutionOptions keep the project aspect with even sizes; project size first in its place', () => {
  const opts = resolutionOptions(project);
  assert.deepEqual(opts.map((o) => o.width), [3840, 2560, 1920, 1280, 854, 640]);
  for (const o of opts) assert.ok(o.width % 2 === 0 && o.height % 2 === 0);
  const vertical = resolutionOptions({ width: 1080, height: 1920 });
  assert.ok(vertical.some((o) => o.width === 720 && o.height === 1280));
  assert.equal(outputHeight(project, 854), 480);
});

test('fpsOptions: GIF capped at 30; video includes the project rate', () => {
  assert.ok(fpsOptions(30, 'gif').every((f) => f <= 30));
  assert.ok(fpsOptions(29.97, 'mp4').includes(29.97));
});

test('exportParams maps the form to export_video params', () => {
  const form = defaultExportForm(project);
  assert.deepEqual(exportParams(form, 12).params, { format: 'mp4', width: 1920, fps: 30, quality: 'high', includeAudio: true });
  const gif = defaultExportForm(project, 'gif');
  assert.deepEqual(exportParams(gif, 12).params, { format: 'gif', width: 854, fps: 15, quality: 'high', includeAudio: false });
  const custom = { ...form, range: 'custom', start: 2, end: 99 };
  assert.deepEqual([exportParams(custom, 12).params.start, exportParams(custom, 12).params.end], [2, 12]);
  assert.match(exportParams({ ...form, range: 'custom', start: 5, end: 5 }, 12).error, /after its start/);
  assert.match(exportParams(form, 0).error, /empty/);
});

test('exportTitle: a queued export reads as waiting its turn, not as starting', () => {
  assert.equal(exportTitle({ status: 'queued', message: 'waiting for 2 earlier exports to finish' }), 'Queued');
  assert.equal(exportTitle({ status: 'running', progress: 0.4 }), 'Rendering…');
  assert.equal(exportTitle({ status: 'done' }), 'Export complete');
  assert.equal(exportTitle({ status: 'failed' }), 'Export failed');
});

test('pipProps: a quarter of the frame width, bottom-right inside the margin', () => {
  const pip = pipProps(project, { width: 1280, height: 720 });
  assert.equal(pip.scale, 0.25);
  const w = 1920 * 0.25, h = 1080 * 0.25, margin = Math.round(1080 * 0.03);
  assert.equal(pip.x + w / 2, 1920 - margin);
  assert.equal(pip.y + h / 2, 1080 - margin);
});

test('recordingCommands: tracks mic < screen < camera, all at the project end, PiP only with a screen', () => {
  let n = 0;
  const makeId = (p) => `${p}_${++n}`;
  const p = { ...project, tracks: [{ clips: [{ start: 0, duration: 7.5 }] }] };
  const cmds = recordingCommands(p, {
    screen: { id: 's' }, camera: { id: 'c', width: 1280, height: 720 }, mic: { id: 'm' },
  }, makeId);
  assert.deepEqual(cmds.map((c) => c.name), ['add_track', 'add_clip', 'add_track', 'add_clip', 'add_track', 'add_clip']);
  assert.deepEqual(cmds.filter((c) => c.name === 'add_track').map((c) => c.params.name), ['Microphone', 'Screen', 'Camera']);
  for (const c of cmds.filter((x) => x.name === 'add_clip')) assert.equal(c.params.start, 7.5);
  assert.equal(cmds[1].params.trackId, cmds[0].params.id);
  assert.ok(cmds[5].params.props.scale > 0);
  const cameraOnly = recordingCommands(project, { camera: { id: 'c', width: 1280, height: 720 } }, makeId);
  assert.equal(cameraOnly[1].params.props, undefined);
});
