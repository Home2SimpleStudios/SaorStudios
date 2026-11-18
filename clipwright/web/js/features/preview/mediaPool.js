// Media elements for the clips near the playhead, slaved to the clock.
//
// One <video>/<audio>/<img> per clip (keyed by clip id, so two clips of the
// same asset never fight over one element's position). Elements are created
// PREROLL seconds before their clip and released KEEP_BEHIND after it.
// Seeks are serialised: while an element is seeking, only the latest wanted
// position is remembered and applied on `seeked`, so fast scrubbing never
// starves. `onFrame` is called whenever an element has a new frame to draw.

import { mediaUrl } from '../../core/api.js';
import { audioReady, registerElement, releaseElement, setElementGain } from './audio.js';
import { clipGains, nearbyMediaClips, syncAction } from './mediaSync.js';

const READY = 2; // HTMLMediaElement.HAVE_CURRENT_DATA

/** A new element entry for `clip` loading `src`; `onFrame` fires when it has something new to draw. */
function createEntry(clip, src, version, onFrame) {
  const kind = clip.type === 'image' ? 'img' : clip.type;
  const el = document.createElement(kind);
  const entry = { clip, el, assetId: clip.assetId, version, pending: null, failed: false };
  el.addEventListener('error', () => { entry.failed = true; onFrame(); });
  if (kind === 'img') {
    el.addEventListener('load', onFrame);
  } else {
    el.preload = 'auto';
    el.playsInline = true;
    el.preservesPitch = true;
    el.addEventListener('loadeddata', onFrame);
    el.addEventListener('seeked', () => {
      if (entry.pending !== null) {
        const to = entry.pending;
        entry.pending = null;
        if (Math.abs(el.currentTime - to) > 1e-4) el.currentTime = to;
      }
      onFrame();
    });
    registerElement(el);
  }
  el.src = src;
  return entry;
}

function releaseEntry({ el }) {
  if (el.tagName !== 'IMG') {
    el.pause();
    releaseElement(el);
  }
  el.removeAttribute('src'); // frees the decoder
  if (el.load) el.load();
}

/** One seek in flight per element: while seeking, remember only the latest target. */
function seek(entry, time) {
  if (entry.el.seeking) entry.pending = time;
  else entry.el.currentTime = time;
}

function play(el) {
  el.play().catch((err) => {
    // Autoplay rules: without a user gesture, sound is refused. Play muted
    // (the picture stays in sync) and unmute once the audio graph is running.
    if (err.name === 'NotAllowedError' && !el.muted) {
      el.muted = true;
      el.play().catch(() => {});
    }
  });
}

export function createMediaPool({ onFrame }) {
  const entries = new Map(); // clipId -> {clip, el, assetId, version, pending, failed}
  const versions = new Map(); // assetId -> reload counter (cache-busting query)

  function create(clip) {
    const v = versions.get(clip.assetId) ?? 0;
    const entry = createEntry(clip, v ? `${mediaUrl(clip.assetId)}?v=${v}` : mediaUrl(clip.assetId), v, onFrame);
    entries.set(clip.id, entry);
    return entry;
  }

  function release(id) {
    releaseEntry(entries.get(id));
    entries.delete(id);
  }

  return {
    /** Create/release elements and seek/play/pause them for clock time t. */
    sync(project, t, playing) {
      const wanted = nearbyMediaClips(project, t);
      const ids = new Set(wanted.map((w) => w.clip.id));
      for (const id of [...entries.keys()]) {
        const e = entries.get(id);
        const clip = wanted.find((w) => w.clip.id === id)?.clip;
        if (!ids.has(id) || clip.assetId !== e.assetId || (versions.get(e.assetId) ?? 0) !== e.version) release(id);
      }
      const gains = clipGains(project, t);
      for (const { clip } of wanted) {
        const entry = entries.get(clip.id) ?? create(clip);
        entry.clip = clip;
        const el = entry.el;
        if (clip.type === 'image' || entry.failed) continue;
        const rate = clip.speed ?? 1;
        if (el.playbackRate !== rate) el.playbackRate = rate;
        if (el.readyState >= 1) {
          const action = syncAction(clip, t, playing, el);
          if (action.seekTo !== null) seek(entry, action.seekTo);
          if (action.play && el.paused) play(el);
          else if (!action.play && !el.paused) el.pause();
        }
        if (el.muted && audioReady()) el.muted = false; // muted by the autoplay fallback in play()
        setElementGain(el, gains.get(clip.id) ?? 0);
      }
    },

    /**
     * What to draw for a media clip: {image, width, height} once a frame is
     * available, {placeholder} if it failed, null while loading.
     */
    source(clip) {
      const entry = entries.get(clip.id);
      if (!entry) return null;
      if (entry.failed) return { placeholder: 'Media unavailable' };
      const el = entry.el;
      if (el.tagName === 'IMG') {
        return el.complete && el.naturalWidth ? { image: el, width: el.naturalWidth, height: el.naturalHeight } : null;
      }
      if (el.readyState < READY || !el.videoWidth) return null;
      return { image: el, width: el.videoWidth, height: el.videoHeight };
    },

    /** A proxy finished for this asset: reload its elements on the next sync. */
    reload(assetId) {
      versions.set(assetId, (versions.get(assetId) ?? 0) + 1);
      onFrame();
    },

    /** Release every element, e.g. when the project changes: /media/<id> serves the open project only. */
    clear() {
      for (const id of [...entries.keys()]) release(id);
      versions.clear();
    },
  };
}
