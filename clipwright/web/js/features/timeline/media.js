// Clip imagery loaders. Each URL is fetched at most once per page; a 404 (media
// backend not mounted, audio-only asset, no audio stream) resolves to a falsy
// value so clips fall back to the plain look.
import { useEffect, useState } from '../../lib/html.js';
import { waveformUrl } from '../../core/api.js';

const images = new Map(); // url -> Promise<boolean>
const peaks = new Map(); // assetId -> Promise<{peaksPerSecond, peaks} | null>

export function loadImage(url) {
  if (!images.has(url)) {
    images.set(url, new Promise((resolve) => {
      const img = new Image();
      img.onload = () => resolve(true);
      img.onerror = () => resolve(false);
      img.src = url;
    }));
  }
  return images.get(url);
}

export function loadPeaks(assetId) {
  if (!peaks.has(assetId)) {
    peaks.set(assetId, fetch(waveformUrl(assetId, { peaksPerSecond: 100 }))
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => (Array.isArray(d?.peaks) ? d : null))
      .catch(() => null));
  }
  return peaks.get(assetId);
}

/** Resolve a loader when `enabled`; returns its value (undefined while pending). */
export function useLoaded(load, key, enabled) {
  const [value, setValue] = useState();
  useEffect(() => {
    if (!enabled || !key) return undefined;
    let live = true;
    load(key).then((v) => live && setValue(() => v));
    return () => { live = false; };
  }, [key, enabled]);
  return enabled && key ? value : undefined;
}

/** True once the element has come near the visible area (lazy loading; stays true). */
export function useNearViewport(ref) {
  const [near, setNear] = useState(false);
  useEffect(() => {
    if (near || !ref.current) return undefined;
    const io = new IntersectionObserver((entries) => {
      if (entries.some((en) => en.isIntersecting)) setNear(true);
    }, { rootMargin: '300px' });
    io.observe(ref.current);
    return () => io.disconnect();
  }, [near]);
  return near;
}
