// Value helpers for the inspector (pure): colours with alpha, frame sizes,
// frame rates and font choices.

// ----------------------------------------------------------------- colour

/** '#rrggbbaa' | '#rrggbb' → {rgb: '#rrggbb', alpha: 0..1}. */
export function splitColor(value) {
  const hex = (value || '#000000').toLowerCase();
  const alpha = hex.length === 9 ? parseInt(hex.slice(7, 9), 16) / 255 : 1;
  return { rgb: hex.slice(0, 7), alpha };
}

/** Inverse of splitColor; opaque colours stay '#rrggbb'. */
export function joinColor(rgb, alpha) {
  const a = Math.round(Math.min(1, Math.max(0, alpha)) * 255);
  return a >= 255 ? rgb.toLowerCase() : `${rgb.toLowerCase()}${a.toString(16).padStart(2, '0')}`;
}

// ----------------------------------------------------------- frame size

export const RESOLUTION_PRESETS = [
  { width: 1920, height: 1080, label: '1920 × 1080 (1080p)' },
  { width: 3840, height: 2160, label: '3840 × 2160 (4K)' },
  { width: 1280, height: 720, label: '1280 × 720 (720p)' },
  { width: 1080, height: 1920, label: '1080 × 1920 (Vertical)' },
  { width: 1080, height: 1080, label: '1080 × 1080 (Square)' },
];

/** Select value for a frame size: 'WxH' of a preset, else 'custom'. */
export function resolutionKey(width, height) {
  return RESOLUTION_PRESETS.some((p) => p.width === width && p.height === height) ? `${width}x${height}` : 'custom';
}

/** Nearest even integer inside [min, max] (yuv420 encoders need even sizes). */
export function evenSize(v, min, max) {
  const even = Math.round(v / 2) * 2;
  return Math.min(max - (max % 2), Math.max(min + (min % 2), even));
}

export const FPS_PRESETS = [23.976, 24, 25, 29.97, 30, 50, 59.94, 60];

/** Frame-rate options; a non-standard current value is listed too so the Select can show it. */
export function fpsOptions(current) {
  const values = FPS_PRESETS.includes(current) ? FPS_PRESETS : [...FPS_PRESETS, current].sort((a, b) => a - b);
  return values.map((v) => ({ value: String(v), label: `${v} fps` }));
}

// ----------------------------------------------------------------- fonts

const ALL_WEIGHTS = [100, 200, 300, 400, 500, 600, 700, 800, 900];
const WEIGHT_NAMES = { 100: 'Thin', 200: 'Extra light', 300: 'Light', 400: 'Regular', 500: 'Medium', 600: 'Semibold', 700: 'Bold', 800: 'Extra bold', 900: 'Black' };

export const weightLabel = (w) => (WEIGHT_NAMES[w] ? `${WEIGHT_NAMES[w]} ${w}` : String(w));

const findFamily = (fonts, family) => fonts.find((f) => f.family.toLowerCase() === String(family).toLowerCase());

/** Family names for the picker; "Inter" while the font list is not loaded; the current family is always listed. */
export function fontFamilies(fonts, current) {
  const names = fonts.length ? fonts.map((f) => f.family) : ['Inter'];
  if (current && !names.some((n) => n.toLowerCase() === current.toLowerCase())) names.push(current);
  return names;
}

/** Weights the family offers (all nine while the family is unknown); the current weight is always listed. */
export function fontWeights(fonts, family, current) {
  const fam = findFamily(fonts, family);
  const weights = new Set(fam ? fam.styles.map((s) => s.weight) : ALL_WEIGHTS);
  if (current != null) weights.add(current);
  return [...weights].sort((a, b) => a - b);
}

/** Weight closest to `weight` that the family offers (ties → heavier, as the renderer resolves it). */
export function nearestWeight(fonts, family, weight) {
  const fam = findFamily(fonts, family);
  if (!fam) return weight;
  const ws = fam.styles.map((s) => s.weight);
  return ws.reduce((best, w) => {
    const d = Math.abs(w - weight), bd = Math.abs(best - weight);
    return d < bd || (d === bd && w > best) ? w : best;
  }, ws[0]);
}
