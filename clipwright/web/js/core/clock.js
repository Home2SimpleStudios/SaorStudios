// The playback clock: the single source of "what time is it" for the preview
// and the timeline playhead.
//
// It runs off requestAnimationFrame and wall time while playing, clamps to
// 0..project duration and stops at the end. Subscribers are called every frame
// while playing (and on seek/play/pause) with (time, playing): keep them cheap
// and update the DOM/canvas directly — never push per-frame values into the
// app store. Pure module (injectable time source), testable with `node --test`.

import { selectDuration, store } from './store.js';

export function createClock({
  now = () => performance.now() / 1000,
  requestFrame = globalThis.requestAnimationFrame
    ? (cb) => globalThis.requestAnimationFrame(cb)
    : (cb) => setTimeout(cb, 16),
  cancelFrame = globalThis.cancelAnimationFrame
    ? (id) => globalThis.cancelAnimationFrame(id)
    : (id) => clearTimeout(id),
  getDuration = () => Infinity,
} = {}) {
  let time = 0;
  let playing = false;
  let anchorTime = 0; // clock time at anchorWall
  let anchorWall = 0; // now() when playback (re)started
  let frame = null;
  const listeners = new Set();

  const emit = () => { for (const fn of listeners) fn(time, playing); };
  const current = () => (playing ? anchorTime + (now() - anchorWall) : time);

  function tick() {
    frame = null;
    if (!playing) return;
    const end = getDuration();
    const t = current();
    if (t >= end) {
      time = end;
      playing = false;
    } else {
      time = t;
      frame = requestFrame(tick);
    }
    emit();
  }

  function stopFrames() {
    if (frame !== null) cancelFrame(frame);
    frame = null;
  }

  return {
    get time() { return current(); },
    get playing() { return playing; },

    /** Jump to t (clamped to 0..duration). Keeps playing if playing. */
    seek(t) {
      time = Math.min(Math.max(0, t), Math.max(0, getDuration()));
      anchorTime = time;
      anchorWall = now();
      emit();
    },

    /** Start from the current time (from 0 if at the end). No-op on an empty timeline. */
    play() {
      const end = getDuration();
      if (playing || !(end > 0)) return;
      if (time >= end - 1e-6) time = 0;
      playing = true;
      anchorTime = time;
      anchorWall = now();
      emit();
      frame = requestFrame(tick);
    },

    pause() {
      if (!playing) return;
      time = Math.min(current(), getDuration());
      playing = false;
      stopFrames();
      emit();
    },

    toggle() {
      if (playing) this.pause();
      else this.play();
    },

    /** fn(time, playing); returns an unsubscribe function. */
    subscribe(fn) {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
  };
}

/** The app-wide clock, bounded by the (draft-merged) project duration. */
export const clock = createClock({ getDuration: () => selectDuration(store.getState()) });
