// Clip imagery: video filmstrip, image thumbnail, audio waveform — loaded lazily
// when the clip nears the viewport; nothing is drawn until the endpoint answers.
import { html, useLayoutEffect, useMemo, useRef, useState } from '../../lib/html.js';
import { useStore } from '../../core/hooks.js';
import { filmstripUrl, thumbnailUrl } from '../../core/api.js';
import { loadImage, loadPeaks, useLoaded, useNearViewport } from './media.js';
import { spriteCount, spriteIndex, tileCount, visibleTiles } from './filmstrip.js';
import { resamplePeaks, wavePath } from './waveform.js';

const STRIP_H = 48; // requested tile height (CSS scales it to the lane)

/** Mirrored waveform from 0..1 values (fill: currentColor via .clip-wave). */
function Waveform({ values }) {
  const d = wavePath(values);
  if (!d) return null;
  return html`
    <svg class="clip-wave" viewBox=${`0 0 ${values.length - 1} 100`} preserveAspectRatio="none" aria-hidden="true">
      <path d=${d} />
    </svg>
  `;
}

export function ClipMedia({ clip, asset, pps }) {
  if (!asset) return null;
  if (clip.type === 'video' && asset.duration && asset.width && asset.height) return html`<${Filmstrip} clip=${clip} asset=${asset} pps=${pps} />`;
  if (clip.type === 'image') return html`<${Thumbs} asset=${asset} />`;
  if (clip.type === 'audio' && asset.hasAudio !== false) return html`<${AudioWave} clip=${clip} asset=${asset} pps=${pps} />`;
  return null;
}

/** Element height, kept current (a clip can move to a lane of another height). */
function useHeight(ref) {
  const [height, setHeight] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    setHeight(el.clientHeight);
    const ro = new ResizeObserver(() => setHeight(el.clientHeight));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return height;
}

/**
 * Aspect-correct filmstrip (layout in filmstrip.js). Only tiles in or near the
 * visible range are rendered, which also keeps loading lazy.
 */
function Filmstrip({ clip, asset, pps }) {
  const ref = useRef(null);
  const height = useHeight(ref);
  const tileW = height ? (height * asset.width) / asset.height : 0;
  const speed = clip.speed ?? 1;
  const tiles = tileW ? tileCount(clip.duration, pps, tileW) : 0;
  const range = useStore((s) => (tileW
    ? visibleTiles({ left: clip.start * pps, tiles, tileW, scrollX: s.timeline.scrollX ?? 0, viewportWidth: s.timeline.viewportWidth ?? 0 })
    : null));
  const count = tileW ? spriteCount({ assetDuration: asset.duration, speed, pps, tileW }) : 1;
  const url = filmstripUrl(asset.id, { height: STRIP_H, count });
  const ok = useLoaded(loadImage, url, !!range);
  const layout = { trimStart: clip.trimStart ?? 0, speed, pps, tileW, assetDuration: asset.duration, count };
  const nodes = [];
  if (ok && range) {
    for (let k = range[0]; k < range[1]; k++) {
      const i = spriteIndex(k, layout);
      nodes.push(html`<span key=${k} class="clip-tile" style=${{
        left: `${k * tileW}px`, width: `${tileW}px`, backgroundImage: `url("${url}")`,
        backgroundSize: `${count * tileW}px 100%`, backgroundPosition: `${-i * tileW}px 0`,
      }} />`);
    }
  }
  return html`<div ref=${ref} class="clip-thumbs">${nodes}</div>`;
}

function Thumbs({ asset }) {
  const ref = useRef(null);
  const url = thumbnailUrl(asset.id, { height: STRIP_H });
  const ok = useLoaded(loadImage, url, useNearViewport(ref));
  return html`<div ref=${ref} class="clip-thumbs" style=${ok ? { backgroundImage: `url("${url}")` } : null} />`;
}

function AudioWave({ clip, asset, pps }) {
  const ref = useRef(null);
  const data = useLoaded(loadPeaks, asset.id, useNearViewport(ref));
  const speed = clip.speed ?? 1;
  const from = clip.trimStart ?? 0;
  const columns = Math.max(2, Math.min(2000, Math.round((clip.duration * pps) / 3)));
  const values = useMemo(
    () => data && resamplePeaks(data.peaks, data.peaksPerSecond, from, from + clip.duration * speed, columns),
    [data, from, clip.duration, speed, columns],
  );
  return html`<div ref=${ref} class="clip-media">${values && html`<${Waveform} values=${values} />`}</div>`;
}
