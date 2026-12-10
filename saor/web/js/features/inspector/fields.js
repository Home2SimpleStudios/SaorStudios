// The inspector's field table: every numeric clip property it edits, with the
// model range (mirrors saor/core/model.py FIELD_SCHEMAS / TEXT_FIELDS /
// SHAPE_FIELDS / TIMING_FIELDS), how it is shown (unit, factor, precision) and
// the slider range where a slider makes sense. Rows are generated from this
// table so ranges live in one place. Pure module: no DOM, no Preact.
//
// Paths are dotted ("effects.blur", "text.background.padding"); values in the
// table are MODEL units, `factor` converts to display units (opacity 0..1 → %).

import { ANIMATABLE } from '../../core/timing.js';

export { ANIMATABLE };
export const EASINGS = ['linear', 'easeIn', 'easeOut', 'easeInOut', 'hold'];
export const TRANSITION_TYPES = ['fade', 'slide-left', 'slide-right', 'slide-up', 'slide-down', 'zoom'];
export const SPEED_PRESETS = [0.25, 0.5, 0.75, 1, 1.25, 1.5, 2, 3, 4];

const px = (label, min, max, extra) => ({ label, min, max, step: 1, precision: 0, unit: 'px', ...extra });
const pct = (label, max, extra) => ({ label, min: 0, max, factor: 100, step: 1, precision: 0, unit: '%', ...extra });
const secs = (label, min, max, extra) => ({ label, min, max, step: 0.1, precision: 2, unit: 's', ...extra });

export const FIELDS = {
  // transform (animatable)
  x: px('X', -100000, 100000),
  y: px('Y', -100000, 100000),
  scale: pct('Scale', 100, { slider: [0, 4] }),
  rotation: { label: 'Rotation', min: -36000, max: 36000, step: 1, precision: 1, unit: '°' },
  opacity: pct('Opacity', 1, { slider: [0, 1] }),
  // crop: fractions hidden at each edge; `opposite` keeps left+right / top+bottom below 1
  'crop.left': pct('L', 1, { precision: 1, opposite: 'crop.right' }),
  'crop.top': pct('T', 1, { precision: 1, opposite: 'crop.bottom' }),
  'crop.right': pct('R', 1, { precision: 1, opposite: 'crop.left' }),
  'crop.bottom': pct('B', 1, { precision: 1, opposite: 'crop.top' }),
  // effects
  'effects.brightness': pct('Brightness', 3, { slider: [0, 3], default: 1 }),
  'effects.contrast': pct('Contrast', 3, { slider: [0, 3], default: 1 }),
  'effects.saturation': pct('Saturation', 3, { slider: [0, 3], default: 1 }),
  'effects.blur': px('Blur', 0, 100, { step: 0.5, precision: 1, slider: [0, 50], default: 0 }),
  // timing
  start: secs('Start', 0, 1e6),
  duration: secs('Duration', 0.01, 1e6),
  trimStart: secs('In point', 0, 1e6),
  speed: { label: 'Speed', min: 0.1, max: 10, step: 0.05, precision: 2, unit: '×' },
  // audio
  volume: pct('Volume', 2, { slider: [0, 2] }),
  audioFadeIn: secs('Fade in', 0, 3600, { maxDuration: true }),
  audioFadeOut: secs('Fade out', 0, 3600, { maxDuration: true }),
  // transitions (duration ≤ min(60, clip duration))
  'transitionIn.duration': secs('In', 0.01, 60, { maxDuration: true }),
  'transitionOut.duration': secs('Out', 0.01, 60, { maxDuration: true }),
  // text
  'text.fontSize': px('Size', 1, 2000),
  'text.lineHeight': { label: 'Line height', min: 0.5, max: 5, step: 0.05, precision: 2, unit: '×' },
  'text.boxWidth': px('Width', 1, 100000),
  'text.background.padding': px('Padding', 0, 1000),
  'text.background.radius': px('Radius', 0, 1000),
  'text.stroke.width': px('Width', 0, 100, { step: 0.5, precision: 1 }),
  'text.shadow.offsetX': px('X', -1000, 1000),
  'text.shadow.offsetY': px('Y', -1000, 1000),
  'text.shadow.blur': px('Blur', 0, 200),
  // shape
  'shape.width': px('W', 1, 100000),
  'shape.height': px('H', 1, 100000),
  'shape.strokeWidth': px('Width', 0, 1000),
  'shape.radius': px('Corners', 0, 100000),
  // zoom helper (add_zoom params, not clip fields)
  'zoom.scale': { label: 'Zoom', min: 1.05, max: 20, step: 0.05, precision: 2, unit: '×' },
  'zoom.duration': secs('Hold', 0.1, 1e6),
  'zoom.ramp': secs('Ramp', 0.05, 30),
};

// Which top-level fields each clip type has (model.EDITABLE_BY_TYPE + timing fields).
const VISUAL = [
  'x', 'y', 'scale', 'rotation', 'flipX', 'opacity', 'crop', 'effects', 'transitionIn', 'transitionOut', 'keyframes',
];
const AUDIO = ['volume', 'muted', 'audioFadeIn', 'audioFadeOut'];
const TIMING = ['start', 'duration'];
const SOURCE = ['trimStart', 'speed'];
export const EDITABLE_BY_TYPE = {
  video: ['name', ...TIMING, ...SOURCE, ...VISUAL, ...AUDIO],
  audio: ['name', ...TIMING, ...SOURCE, ...AUDIO],
  image: ['name', ...TIMING, ...VISUAL],
  text: ['name', ...TIMING, ...VISUAL, 'text'],
  shape: ['name', ...TIMING, ...VISUAL, 'shape'],
};

/** Does `path` (or its top-level field) apply to clips of `type`? */
export const applies = (type, path) => (EDITABLE_BY_TYPE[type] ?? []).includes(path.split('.')[0]);

// "When first set" defaults of nullable groups (model.NULL_BASES). Drafts need complete objects.
export const NULL_BASES = {
  transitionIn: { type: 'fade', duration: 0.5 },
  transitionOut: { type: 'fade', duration: 0.5 },
  'text.background': { color: '#000000b3', padding: 24, radius: 12 },
  'text.stroke': { color: '#000000', width: 4 },
  'text.shadow': { color: '#00000080', offsetX: 4, offsetY: 4, blur: 8 },
};

export const CROP_NONE = { left: 0, top: 0, right: 0, bottom: 0 };
export const EFFECTS_NONE = { brightness: 1, contrast: 1, saturation: 1, blur: 0 };

// ---------------------------------------------------------------- paths

export function getPath(obj, path) {
  let v = obj;
  for (const key of path.split('.')) v = v == null ? undefined : v[key];
  return v;
}

/** Nested patch setting `path` to `value`: patchAt('text.stroke.width', 2) → {text:{stroke:{width:2}}}. */
export function patchAt(path, value) {
  return path.split('.').reduceRight((acc, key) => ({ [key]: acc }), value);
}

// ---------------------------------------------------------- ranges / units

const round = (v, digits = 6) => Math.round(v * 10 ** digits) / 10 ** digits;

/** Model-unit {min, max} of a field for this clip (crop opposite edge, fades/transitions ≤ duration). */
export function limits(path, clip) {
  const f = FIELDS[path];
  let { min, max } = f;
  if (f.opposite && clip) max = Math.min(max, round(0.99 - (getPath(clip, f.opposite) ?? 0)));
  if (f.maxDuration && clip) max = Math.min(max, clip.duration);
  return { min, max: Math.max(min, max) };
}

export const toDisplay = (path, v) => (v == null ? v : round(v * (FIELDS[path].factor ?? 1)));
export const fromDisplay = (path, v) => round(v / (FIELDS[path].factor ?? 1));

/** Clamp a model value into the field's limits for this clip. */
export function clampField(path, v, clip) {
  const { min, max } = limits(path, clip);
  return Math.min(max, Math.max(min, v));
}

/** Props for a kit NumberField/Slider in display units. */
export function numberProps(path, clip) {
  const f = FIELDS[path];
  const { min, max } = limits(path, clip);
  return {
    min: toDisplay(path, min), max: toDisplay(path, max), step: f.step, precision: f.precision, unit: f.unit,
    slider: f.slider && { min: toDisplay(path, f.slider[0]), max: toDisplay(path, f.slider[1]) },
  };
}
