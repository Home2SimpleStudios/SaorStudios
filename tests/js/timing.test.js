// The JS mirror of the reference maths against the shared vectors.
// Run: node --test tests/js/
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import * as timing from '../../clipwright/web/js/core/timing.js';

const { cases } = JSON.parse(readFileSync(new URL('../fixtures/timing_cases.json', import.meta.url), 'utf8'));
const camel = (name) => name.replace(/_([a-z])/g, (_, c) => c.toUpperCase());
const measureFrom = (spec, fontSize) => (s) => s.length * spec.charWidth * (spec.fontSize ?? fontSize);

function run(c) {
  const a = c.args;
  if (c.fn === 'wrap_lines') return timing.wrapLines(a[0], a[1], measureFrom(a[2], 0));
  if (c.fn === 'layout_text') return timing.layoutText(a[0], measureFrom(a[1], a[0].fontSize), a[2], a[3]);
  const fn = timing[camel(c.fn)];
  assert.equal(typeof fn, 'function', `timing.js is missing ${camel(c.fn)}`);
  const out = fn(...a);
  return c.pluck ? out.map((x) => x[c.pluck]) : out;
}

function assertClose(actual, expected, path = 'result') {
  if (Array.isArray(expected)) {
    assert.ok(Array.isArray(actual) && actual.length === expected.length, path);
    expected.forEach((e, i) => assertClose(actual[i], e, `${path}[${i}]`));
  } else if (expected !== null && typeof expected === 'object') {
    assert.deepEqual(Object.keys(actual).sort(), Object.keys(expected).sort(), path);
    for (const k of Object.keys(expected)) assertClose(actual[k], expected[k], `${path}.${k}`);
  } else if (typeof expected === 'number') {
    assert.ok(Math.abs(actual - expected) <= 1e-9, `${path}: ${actual} != ${expected}`);
  } else {
    assert.equal(actual, expected, path);
  }
}

for (const c of cases) {
  test(c.description, () => assertClose(run(c), c.expected));
}
