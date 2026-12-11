// The live compositor: keeps the stage canvas showing the project at clock.time.
//
// Redraws on clock ticks (synchronously), and — coalesced into one animation
// frame — on project/draft/selection/font changes, media frames becoming
// available, theme changes and resizes. Nothing else: no idle render loop.
// While a needed media frame is still loading the previous canvas is held
// (up to HOLD_MS) so scrubbing and cuts do not flash.

import { clock } from '../../core/clock.js';
import { selectProject, store } from '../../core/store.js';
import { naturalSize } from '../../core/timing.js';
import { onThemeChange, token } from '../../ui/index.js';
import { drawFrame } from './compositor.js';
import { buildLayers } from './geometry.js';
import { createMediaPool } from './mediaPool.js';
import { createRasterCache } from './raster.js';
import { createTextLayouts } from './textLayout.js';

const HOLD_MS = 300;
const MEDIA = ['video', 'image'];

/** Natural size per clip (5.6); text from the cached layout. */
function naturalOf(texts, project, assets) {
  return (clip) => {
    if (clip.type === 'text') return texts.get(clip.text);
    if (clip.type === 'shape') return naturalSize(clip, project);
    const asset = assets.get(clip.assetId);
    // Unknown size (missing asset): a frame-sized placeholder.
    return asset?.width && asset?.height ? naturalSize(clip, project, asset) : { width: project.width, height: project.height };
  };
}

/** The asset ids a proxy job serves: one job can serve several assets that use the same file. */
const proxyAssets = (job) => job.assetIds ?? [job.assetId];

function proxyPending(assetId) {
  return store.getState().jobs.some((j) => j.kind === 'proxy' && proxyAssets(j).includes(assetId) && (j.status === 'queued' || j.status === 'running'));
}

/** What the compositor draws for a layer: a text/shape raster, a media frame, a placeholder or null (loading). */
function sourceFor({ texts, rasters, pool }, assets, viewScale) {
  return ({ clip, state, natural }) => {
    if (clip.type === 'text' || clip.type === 'shape') {
      const layout = clip.type === 'text' ? texts.get(clip.text) : null;
      return { raster: rasters.get(clip, natural, layout, state.scale * viewScale) };
    }
    if (!assets.has(clip.assetId)) return { placeholder: 'Missing media' };
    const src = pool.source(clip);
    if (src?.placeholder && proxyPending(clip.assetId)) return { placeholder: 'Preparing preview…' };
    return src;
  };
}

/** Proxy jobs that finish (after now) reload their asset's elements (8.2). Returns check(jobs). */
function proxyWatcher(pool) {
  const isDone = (j) => j.kind === 'proxy' && j.status === 'done';
  const seen = new Set(store.getState().jobs.filter(isDone).map((j) => j.id));
  return (jobs) => {
    for (const job of jobs) {
      if (!isDone(job) || seen.has(job.id)) continue;
      seen.add(job.id);
      for (const assetId of proxyAssets(job)) pool.reload(assetId);
    }
  };
}

/** Size the canvas backing store to its CSS box × devicePixelRatio; true when it changed. */
function fitCanvas(canvas) {
  const rect = canvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  const w = Math.max(1, Math.round(rect.width * dpr)), h = Math.max(1, Math.round(rect.height * dpr));
  if (canvas.width === w && canvas.height === h) return false;
  canvas.width = w;
  canvas.height = h;
  return true;
}

/**
 * Start rendering into `canvas`. `afterDraw(layers, project)` runs after each
 * painted frame (the selection overlay follows the clips through it).
 * Returns {layersAt(project, t), destroy()}.
 */
export function createRenderer(canvas, afterDraw) {
  const ctx = canvas.getContext('2d');
  const texts = createTextLayouts(
    document.createElement('canvas').getContext('2d'),
    () => store.getState().fonts || [],
    () => token('--font-sans'),
  );
  const rasters = createRasterCache();
  const pool = createMediaPool({ onFrame: schedule });
  let raf = 0;
  let holdTimer = 0;
  let holdUntil = 0;

  function layersAt(project, t) {
    return buildLayers(project, t, naturalOf(texts, project, new Map(project.assets.map((a) => [a.id, a]))));
  }

  function draw() {
    cancelAnimationFrame(raf);
    raf = 0;
    const project = selectProject(store.getState());
    if (!project || canvas.width < 2) return;
    const t = clock.time;
    pool.sync(project, t, clock.playing);
    const assets = new Map(project.assets.map((a) => [a.id, a]));
    const viewScale = canvas.width / project.width;
    const layers = buildLayers(project, t, naturalOf(texts, project, assets));
    const resolve = sourceFor({ texts, rasters, pool }, assets, viewScale);
    const sources = new Map(layers.map((l) => [l, resolve(l)]));

    const waiting = layers.some((l) => MEDIA.includes(l.clip.type) && !sources.get(l));
    if (waiting) {
      const now = performance.now();
      if (!holdUntil) holdUntil = now + HOLD_MS;
      if (now < holdUntil) {
        clearTimeout(holdTimer);
        holdTimer = setTimeout(schedule, holdUntil - now + 1);
        return; // keep the previous frame; the element's loadeddata/seeked reschedules
      }
    } else {
      holdUntil = 0;
    }

    const theme = { scrim: token('--media-scrim'), scrimText: token('--media-scrim-text'), font: token('--font-sans') };
    drawFrame(ctx, project, layers, viewScale, (l) => sources.get(l), theme);
    rasters.retain(new Set(layers.map((l) => l.clip.id)));
    afterDraw(layers, project);
  }

  function schedule() {
    if (!raf) raf = requestAnimationFrame(draw);
  }

  const resize = () => { if (fitCanvas(canvas)) draw(); }; // resizing cleared the canvas

  const checkProxies = proxyWatcher(pool);

  function clearTextCaches() {
    texts.clear();
    rasters.clear();
    schedule();
  }

  // Compare against remembered values: selectProject memoises one input only,
  // so calling it with an older state would rebuild the merged project.
  let last = { ...store.getState(), merged: selectProject(store.getState()) };
  const offStore = store.subscribe((state) => {
    const merged = selectProject(state);
    const prev = last;
    last = { ...state, merged };
    // Drop the old project's elements at once, before they request /media/<old asset>.
    if (merged?.id !== prev.merged?.id) pool.clear();
    if (state.jobs !== prev.jobs) checkProxies(state.jobs);
    if (state.fonts !== prev.fonts) clearTextCaches();
    else if (merged !== prev.merged || state.selection !== prev.selection) schedule();
  });
  const offClock = clock.subscribe(draw);
  const offTheme = onThemeChange(schedule);
  document.fonts.addEventListener('loadingdone', clearTextCaches);
  const observer = new ResizeObserver(resize);
  observer.observe(canvas);
  resize();
  schedule();

  return {
    layersAt,
    destroy() {
      offStore();
      offClock();
      offTheme();
      document.fonts.removeEventListener('loadingdone', clearTextCaches);
      observer.disconnect();
      cancelAnimationFrame(raf);
      clearTimeout(holdTimer);
      pool.clear();
    },
  };
}
