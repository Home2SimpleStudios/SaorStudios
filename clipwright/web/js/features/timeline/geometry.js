// Timeline geometry: zoom, scroll, frames and ruler ticks. Pure (no DOM).
import { clamp, frameIndex, frameTime } from '../../core/timing.js';

export const PPS_MIN = 2;
export const PPS_MAX = 2000;

export const clampPps = (pps) => clamp(pps, PPS_MIN, PPS_MAX);

/** The frame time at or before t (ARCHITECTURE 5.1: GUI seeks snap to frames). */
export const snapToFrame = (t, fps) => Math.max(0, frameTime(frameIndex(t, fps), fps));

/** The nearest frame time (edits made by dragging land on frames). */
export const roundToFrame = (t, fps) => Math.round(t * fps) / fps;

/** Zoom to fit (ARCHITECTURE 10.6). */
export const fitPps = (viewportWidth, duration) => clampPps((viewportWidth - 48) / Math.max(duration, 1));

/** scrollX after a zoom that keeps the time under `anchorPx` (px from the lane viewport's left) in place. */
export function zoomScroll(scrollX, pps, nextPps, anchorPx) {
  const t = (scrollX + anchorPx) / pps;
  return Math.max(0, t * nextPps - anchorPx);
}

// The zoom slider is logarithmic so every step feels the same at any zoom level.
const LOG_RANGE = Math.log(PPS_MAX / PPS_MIN);
export const SLIDER_MAX = 1000;
export const ppsToSlider = (pps) => Math.round((SLIDER_MAX * Math.log(clampPps(pps) / PPS_MIN)) / LOG_RANGE);
export const sliderToPps = (v) => clampPps(PPS_MIN * Math.exp((v / SLIDER_MAX) * LOG_RANGE));

const SECOND_STEPS = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600];
const FRAME_STEPS = [1, 2, 5, 10, 15];
const MIN_MAJOR_PX = 80;
const MIN_MINOR_PX = 10;

/** Candidate tick steps in seconds, smallest first: frame multiples below 1 s, then seconds. */
function steps(fps) {
  const frames = FRAME_STEPS.map((k) => k / fps).filter((s) => s < 1 - 1e-9);
  return [...frames, ...SECOND_STEPS];
}

/**
 * Ruler tick spacing for a zoom level: `major` (labelled, >= 80 px apart) and
 * `minor` (>= 10 px apart, dividing major evenly), both in seconds; `ratio` = major / minor.
 */
export function tickSpacing(pps, fps) {
  const all = steps(fps);
  const major = all.find((s) => s * pps >= MIN_MAJOR_PX) ?? all[all.length - 1];
  const minor = all.find((s) => {
    if (s >= major || s * pps < MIN_MINOR_PX) return false;
    const r = major / s;
    return Math.abs(r - Math.round(r)) < 1e-6;
  }) ?? major;
  return { major, minor, ratio: Math.round(major / minor) };
}

const pad = (n) => String(n).padStart(2, '0');

/** Ruler label: m:ss (h:mm:ss past an hour) on whole seconds, "12f" between them. */
export function rulerLabel(t, fps) {
  const whole = Math.round(t);
  if (Math.abs(t - whole) > 1e-6) return `${Math.round((t - Math.floor(t + 1e-9)) * fps)}f`;
  const h = Math.floor(whole / 3600);
  const m = Math.floor(whole / 60) % 60;
  const s = whole % 60;
  return h ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`;
}

/** Visible tick list for a time window: [{t, major}] (indices keep it free of float drift). */
export function ticks(startT, endT, spacing) {
  const out = [];
  const first = Math.max(0, Math.floor(startT / spacing.minor));
  const last = Math.ceil(endT / spacing.minor);
  for (let i = first; i <= last; i++) out.push({ t: i * spacing.minor, major: i % spacing.ratio === 0 });
  return out;
}
