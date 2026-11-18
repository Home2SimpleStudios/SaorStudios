import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  applyServerMessage, clearDrafts, createStore, initialState, mergePatch, selectClip,
  selectDuration, selectProject, setDraft, setSelection, shallowEqual,
} from '../../clipwright/web/js/core/store.js';

const clip = (id, start, duration, extra = {}) => ({ id, type: 'text', start, duration, x: 0, text: { content: id, color: '#fff' }, ...extra });
const project = () => ({
  id: 'p', width: 1920, height: 1080, assets: [],
  tracks: [
    { id: 't0', clips: [clip('a', 0, 2), clip('b', 2, 2)] },
    { id: 't1', clips: [clip('c', 0, 5)] },
  ],
});
const hello = (p, revision = 1) => ({ type: 'hello', revision, project: p, ui: {}, canUndo: false, canRedo: false, jobs: [], activity: [] });

function fresh() {
  const s = createStore(initialState());
  applyServerMessage(hello(project()), s);
  return s;
}

test('hello and project messages replace server state; stale revisions are ignored', () => {
  const s = fresh();
  assert.equal(s.getState().connection, 'open');
  const p2 = project();
  p2.tracks[1].clips = [];
  applyServerMessage({ type: 'project', revision: 2, project: p2, canUndo: true, canRedo: false }, s);
  assert.equal(s.getState().revision, 2);
  applyServerMessage({ type: 'project', revision: 1, project: project(), canUndo: false, canRedo: false }, s);
  assert.equal(s.getState().project, p2);
});

test('selection and drafts of deleted clips are pruned', () => {
  const s = fresh();
  setSelection(['a', 'c'], s);
  setDraft('c', { x: 5 }, s);
  const p2 = project();
  p2.tracks[1].clips = [];
  applyServerMessage({ type: 'project', revision: 2, project: p2, canUndo: true, canRedo: false }, s);
  assert.deepEqual(s.getState().selection, ['a']);
  assert.deepEqual(s.getState().drafts, {});
});

test('drafts merge deeply, move between tracks, and keep identity of untouched parts', () => {
  const s = fresh();
  const base = s.getState().project;
  setDraft('a', { text: { color: '#f00' } }, s);
  setDraft('a', { start: 6, trackId: 't1' }, s);
  const merged = selectProject(s.getState());
  assert.equal(selectProject(s.getState()), merged, 'memoised');
  const a = selectClip(s.getState(), 'a');
  assert.deepEqual(a.text, { content: 'a', color: '#f00' });
  assert.equal(a.start, 6);
  assert.equal(a.trackId, undefined);
  assert.deepEqual(merged.tracks[1].clips.map((c) => c.id), ['c', 'a']);
  assert.deepEqual(merged.tracks[0].clips.map((c) => c.id), ['b']);
  assert.equal(merged.tracks[0].clips[0], base.tracks[0].clips[1], 'untouched clip keeps identity');
  assert.equal(selectDuration(s.getState()), 8);
  clearDrafts(['a'], s);
  assert.equal(selectProject(s.getState()), base);
});

test('job and activity messages', () => {
  const s = fresh();
  applyServerMessage({ type: 'job', job: { id: 'job_1', status: 'running' } }, s);
  applyServerMessage({ type: 'job', job: { id: 'job_1', status: 'done' } }, s);
  assert.deepEqual(s.getState().jobs, [{ id: 'job_1', status: 'done' }]);
  applyServerMessage({ type: 'activity', entry: { id: 1 } }, s);
  assert.equal(s.getState().activity.length, 1);
});

test('mergePatch and shallowEqual', () => {
  assert.deepEqual(mergePatch({ a: { b: 1, c: 2 }, d: null }, { a: { b: 3 }, d: { e: 1 } }), { a: { b: 3, c: 2 }, d: { e: 1 } });
  assert.deepEqual(mergePatch({ a: { b: 1 } }, { a: null }), { a: null });
  const x = {};
  assert.ok(shallowEqual([x, 1], [x, 1]));
  assert.ok(!shallowEqual([x], [{}]));
  assert.ok(shallowEqual({ a: x }, { a: x }));
});
