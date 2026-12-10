// Library presets and pure helpers (no DOM; tested in tests/js/library-dialogs-recording.test.js).
// Preset params are command params: add_text / add_shape / set_transition (ARCHITECTURE 7, 10.7).

/** Text presets. `params(project)` places them relative to the frame (lower third near the bottom…). */
export const TEXT_PRESETS = [
  { id: 'title', name: 'Title', sample: 'Big title', look: 'title',
    params: () => ({ content: 'Title', style: { fontSize: 120, fontWeight: 800 } }) },
  { id: 'subtitle', name: 'Subtitle', sample: 'A short subtitle', look: 'subtitle',
    params: (p) => ({ content: 'Subtitle', y: Math.round(p.height * 0.62), style: { fontSize: 56, fontWeight: 500 } }) },
  { id: 'lower-third', name: 'Lower third', sample: 'Name · Role', look: 'lower',
    params: (p) => ({
      content: 'Name · Role', x: Math.round(p.width * 0.28), y: Math.round(p.height * 0.82),
      style: { fontSize: 48, fontWeight: 600, align: 'left', background: { color: '#000000b3', padding: 24, radius: 8 } },
    }) },
  { id: 'caption', name: 'Caption', sample: 'Spoken words appear here', look: 'caption',
    params: (p) => ({
      content: 'Spoken words appear here', y: Math.round(p.height * 0.9),
      style: { fontSize: 44, fontWeight: 500, background: { color: '#000000b8', padding: 14, radius: 6 } },
    }) },
  { id: 'callout', name: 'Callout', sample: 'Click here', look: 'callout',
    params: () => ({
      content: 'Click here',
      style: { fontSize: 40, fontWeight: 650, color: '#1a1205', background: { color: '#f5a524', padding: 18, radius: 40 } },
    }) },
  { id: 'chapter', name: 'Chapter', sample: '02  Trimming', look: 'chapter',
    params: () => ({ content: '02  CHAPTER', style: { fontSize: 64, fontWeight: 650, color: '#d8dce4' } }) },
];

export const SHAPE_PRESETS = [
  { id: 'rect', name: 'Rectangle', icon: 'rect', params: { kind: 'rect' } },
  { id: 'rounded', name: 'Rounded', icon: 'rect', look: 'rounded', params: { kind: 'rect', radius: 40 } },
  { id: 'ellipse', name: 'Ellipse', icon: 'ellipse', params: { kind: 'ellipse', width: 300, height: 300 } },
  { id: 'line', name: 'Line', icon: 'line', params: { kind: 'line' } },
  { id: 'arrow', name: 'Arrow', icon: 'arrow', params: { kind: 'arrow' } },
  { id: 'highlight', name: 'Highlight box', icon: 'rect', look: 'highlight',
    params: { kind: 'rect', fill: null, stroke: '#f5a524', strokeWidth: 8, radius: 12 } },
];

/** The six transition types (ARCHITECTURE 4.5); `look` picks the preview illustration. */
export const TRANSITION_PRESETS = [
  { type: 'fade', name: 'Fade', look: 'crossfade' },
  { type: 'zoom', name: 'Zoom', look: 'zoom' },
  { type: 'slide-left', name: 'Slide left', look: 'slide-left' },
  { type: 'slide-right', name: 'Slide right', look: 'slide-right' },
  { type: 'slide-up', name: 'Slide up', look: 'slide-up' },
  { type: 'slide-down', name: 'Slide down', look: 'slide-down' },
];

const VISUAL = ['video', 'image', 'text', 'shape'];

/** set_transition commands for the selected visual clips (click-to-apply). */
export function transitionCommands(clips, which, type, duration) {
  return clips
    .filter((c) => VISUAL.includes(c.type))
    .map((c) => ({ name: 'set_transition', params: { clipId: c.id, which, type, duration: Math.min(duration, c.duration) } }));
}

/** { assetId: number of clips using it } */
export function usageCounts(project) {
  const counts = {};
  for (const track of project?.tracks ?? []) {
    for (const clip of track.clips) if (clip.assetId) counts[clip.assetId] = (counts[clip.assetId] ?? 0) + 1;
  }
  return counts;
}

/** Assets matching a search string and a kind filter ('all' | 'video' | 'audio' | 'image'). */
export function filterAssets(assets, query, kind) {
  const q = query.trim().toLowerCase();
  return assets.filter((a) => (kind === 'all' || a.kind === kind) && (!q || a.name.toLowerCase().includes(q)));
}

/** Second line of an asset card: "1920×1080 · 30 fps", "48 kHz audio"… */
export function assetMeta(asset) {
  if (asset.kind === 'audio') return asset.codecs?.audio ? `Audio · ${asset.codecs.audio}` : 'Audio';
  const size = asset.width && asset.height ? `${asset.width}×${asset.height}` : '';
  if (asset.kind === 'image') return size ? `${size} · image` : 'Image';
  return [size, asset.fps ? `${Math.round(asset.fps * 100) / 100} fps` : ''].filter(Boolean).join(' · ');
}

/** Reduce waveform peaks to `n` bars (max per bucket). */
export function bucketPeaks(peaks, n) {
  if (!peaks.length) return [];
  const out = [];
  for (let i = 0; i < n; i++) {
    const from = Math.floor((i * peaks.length) / n);
    const to = Math.max(from + 1, Math.floor(((i + 1) * peaks.length) / n));
    let max = 0;
    for (let j = from; j < to && j < peaks.length; j++) max = Math.max(max, peaks[j]);
    out.push(max);
  }
  return out;
}

/** The running proxy job of an asset, if any. One job can serve several assets that use the same file (`assetIds`). */
export const proxyJob = (jobs, assetId) => jobs.find(
  (j) => j.kind === 'proxy' && (j.assetIds ?? [j.assetId]).includes(assetId) && (j.status === 'queued' || j.status === 'running'),
);
