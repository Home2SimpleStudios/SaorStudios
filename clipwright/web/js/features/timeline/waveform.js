// Waveform geometry: peaks (0..1 per bucket) to a mirrored SVG path. Pure (no DOM).

/**
 * Max peak per output column over source seconds [from, to).
 * peaks are sampled at `peaksPerSecond`; returns `columns` values (0 past the end).
 */
export function resamplePeaks(peaks, peaksPerSecond, from, to, columns) {
  const out = new Array(columns).fill(0);
  const span = (to - from) / columns;
  for (let c = 0; c < columns; c++) {
    const i0 = Math.max(0, Math.floor((from + c * span) * peaksPerSecond));
    const i1 = Math.min(peaks.length, Math.max(i0 + 1, Math.ceil((from + (c + 1) * span) * peaksPerSecond)));
    let m = 0;
    for (let i = i0; i < i1; i++) if (peaks[i] > m) m = peaks[i];
    out[c] = m;
  }
  return out;
}

/** Closed path mirrored around y = 50 in a `values.length − 1` × 100 viewBox. */
export function wavePath(values) {
  const n = values.length;
  if (n < 2) return '';
  const y = (v, sign) => (50 + sign * Math.min(1, v) * 46).toFixed(1);
  let d = `M0 ${y(values[0], -1)}`;
  for (let i = 1; i < n; i++) d += `L${i} ${y(values[i], -1)}`;
  for (let i = n - 1; i >= 0; i--) d += `L${i} ${y(values[i], 1)}`;
  return `${d}Z`;
}
