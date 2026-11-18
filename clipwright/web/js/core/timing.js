// Reference maths for timing, animation, geometry and text layout.
//
// Mirror of clipwright/core/timing.py — same functions (camelCase names), same
// numbers. Both are checked against tests/fixtures/timing_cases.json; change the
// three together. Pure functions over plain objects, no imports.
// Times are seconds; `local` means seconds since the clip's start.

export const EPS = 1e-6;
export const ANIMATABLE = ['x', 'y', 'scale', 'rotation', 'opacity'];
const SLIDE_DIRECTIONS = {
  'slide-left': [-1, 0], 'slide-right': [1, 0], 'slide-up': [0, -1], 'slide-down': [0, 1],
};
const VISUAL_TYPES = ['video', 'image', 'text', 'shape'];

export const clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);

// ------------------------------------------------------------------ easing

export function ease(name, u) {
  u = clamp(u, 0, 1);
  switch (name) {
    case 'linear': return u;
    case 'easeIn': return u * u;
    case 'easeOut': return 1 - (1 - u) * (1 - u);
    case 'easeInOut': return u * u * (3 - 2 * u);
    case 'hold': return 0;
    default: throw new Error(`unknown easing ${name}`);
  }
}

export function keyframeValue(frames, local, base) {
  if (!frames || frames.length === 0) return base;
  if (local <= frames[0].time) return frames[0].value;
  const last = frames[frames.length - 1];
  if (local >= last.time) return last.value;
  for (let i = 0; i < frames.length - 1; i++) {
    const a = frames[i], b = frames[i + 1];
    if (a.time <= local && local < b.time) {
      const u = (local - a.time) / (b.time - a.time);
      return a.value + (b.value - a.value) * ease(a.easing, u);
    }
  }
  return last.value;
}

// ------------------------------------------------------------- clip timing

export const clipEnd = (clip) => clip.start + clip.duration;

/** Clips occupy the half-open interval [start, start+duration). */
export const isActive = (clip, t) => clip.start <= t + EPS && t + EPS < clipEnd(clip);

/** Position in the asset (seconds) shown/heard at timeline time t. */
export const sourceTime = (clip, t) => (clip.trimStart ?? 0) + (t - clip.start) * (clip.speed ?? 1);

export function projectDuration(project) {
  let end = 0;
  for (const track of project.tracks) for (const clip of track.clips) end = Math.max(end, clipEnd(clip));
  return end;
}

export const frameIndex = (t, fps) => Math.floor(t * fps + EPS);
export const frameTime = (n, fps) => n / fps;
export const frameCount = (duration, fps) => Math.max(0, Math.ceil(duration * fps - EPS));

/** Visual clips drawn at t, bottom layer first (hidden tracks skipped). */
export function visibleClips(project, t) {
  const out = [];
  for (const track of project.tracks) {
    if (track.hidden) continue;
    for (const clip of track.clips) if (VISUAL_TYPES.includes(clip.type) && isActive(clip, t)) out.push(clip);
  }
  return out;
}

/** Clips contributing sound at t (muted tracks and clips skipped). */
export function audibleClips(project, t) {
  const out = [];
  for (const track of project.tracks) {
    if (track.muted) continue;
    for (const clip of track.clips) {
      if ((clip.type === 'video' || clip.type === 'audio') && !clip.muted && isActive(clip, t)) out.push(clip);
    }
  }
  return out;
}

/** Linear gain at timeline time t: volume x fade-in x fade-out (0 when muted). */
export function audioGain(clip, t) {
  if (clip.muted) return 0;
  const local = t - clip.start;
  let gain = clip.volume;
  if (clip.audioFadeIn > 0) gain *= clamp(local / clip.audioFadeIn, 0, 1);
  if (clip.audioFadeOut > 0) gain *= clamp((clip.duration - local) / clip.audioFadeOut, 0, 1);
  return gain;
}

// ------------------------------------------------------------ visual state

/** Eased visibility in [0,1] for 'transitionIn' / 'transitionOut'; 1 when there is none. */
export function transitionProgress(clip, local, which) {
  const tr = clip[which];
  if (!tr) return 1;
  const remaining = which === 'transitionIn' ? local : clip.duration - local;
  return ease('easeInOut', clamp(remaining / tr.duration, 0, 1));
}

function applyTransition(state, kind, e, entering, width, height) {
  if (kind === 'fade') {
    state.opacity *= e;
  } else if (kind === 'zoom') {
    state.scale *= 0.5 + 0.5 * e;
    state.opacity *= e;
  } else {
    const [dx, dy] = SLIDE_DIRECTIONS[kind];
    const sign = entering ? -1 : 1; // enter from behind the motion, leave ahead of it
    state.x += sign * dx * (1 - e) * width;
    state.y += sign * dy * (1 - e) * height;
  }
}

/** THE function: {x, y, scale, rotation, opacity} of a visual clip at timeline time t. */
export function resolveVisual(clip, t, project) {
  const local = t - clip.start;
  const kfs = clip.keyframes || {};
  const state = {};
  for (const p of ANIMATABLE) state[p] = keyframeValue(kfs[p], local, clip[p]);
  for (const [which, entering] of [['transitionIn', true], ['transitionOut', false]]) {
    const tr = clip[which];
    if (tr) applyTransition(state, tr.type, transitionProgress(clip, local, which), entering, project.width, project.height);
  }
  state.opacity = clamp(state.opacity, 0, 1);
  state.scale = Math.max(0, state.scale);
  return state;
}

// ---------------------------------------------------------------- geometry

export function containSize(srcW, srcH, frameW, frameH) {
  const s = Math.min(frameW / srcW, frameH / srcH);
  return { width: srcW * s, height: srcH * s };
}

/** Size at scale 1 for video/image (needs asset) and shape clips. Text: use layoutText. */
export function naturalSize(clip, project, asset) {
  if (clip.type === 'video' || clip.type === 'image') {
    return containSize(asset.width, asset.height, project.width, project.height);
  }
  if (clip.type === 'shape') return { width: clip.shape.width, height: clip.shape.height };
  throw new Error(`naturalSize is not defined for ${clip.type} clips`);
}

/** Axis-aligned rectangle before rotation: natural size x scale, centred at (x, y). */
export function drawnRect(natural, state) {
  const w = natural.width * state.scale, h = natural.height * state.scale;
  return { left: state.x - w / 2, top: state.y - h / 2, width: w, height: h };
}

/** Visible part of the natural box (local px, origin top-left of the box). */
export function cropRect(natural, crop) {
  const w = natural.width, h = natural.height;
  return {
    left: crop.left * w, top: crop.top * h,
    width: (1 - crop.left - crop.right) * w, height: (1 - crop.top - crop.bottom) * h,
  };
}

// ------------------------------------------------------------- text layout

/** Split on '\n'; with a box width, greedily pack space-separated words (long words are not broken). */
export function wrapLines(content, boxWidth, measure) {
  const lines = [];
  for (const paragraph of content.split('\n')) {
    if (boxWidth === null || boxWidth === undefined) { lines.push(paragraph); continue; }
    const words = paragraph.split(' ');
    let line = words[0];
    for (const word of words.slice(1)) {
      const candidate = line + ' ' + word;
      if (measure(candidate) <= boxWidth + EPS) line = candidate;
      else { lines.push(line); line = word; }
    }
    lines.push(line);
  }
  return lines;
}

/**
 * Box size and line placement of a text clip (local px, origin top-left of the box).
 * `text` is clip.text; `measure(s)` is the advance width at text.fontSize
 * (ctx.measureText(s).width with fontKerning 'none'); ascent/descent are the
 * font's fontBoundingBoxAscent/Descent at that size.
 */
export function layoutText(text, measure, ascent, descent) {
  const pad = text.background ? text.background.padding : 0;
  const advance = text.fontSize * text.lineHeight;
  const lines = wrapLines(text.content, text.boxWidth, measure);
  const widths = lines.map(measure);
  const contentW = text.boxWidth ?? Math.max(...widths);
  const offset = { left: 0, center: 0.5, right: 1 }[text.align];
  const placed = lines.map((line, i) => ({
    text: line,
    width: widths[i],
    x: pad + (contentW - widths[i]) * offset,
    baseline: pad + i * advance + (advance - (ascent + descent)) / 2 + ascent,
  }));
  return { width: contentW + 2 * pad, height: lines.length * advance + 2 * pad, lines: placed };
}
