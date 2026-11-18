// Snapping: collect snap targets and find the closest one within a threshold. Pure (no DOM).

export const SNAP_PX = 8; // threshold in screen pixels; divide by pps for seconds

/**
 * Sorted, de-duplicated snap targets in seconds: time 0, the playhead, markers
 * and the edges of every clip not in `exclude` (the clips being dragged).
 */
export function snapPoints(project, { exclude = new Set(), playhead = null } = {}) {
  const pts = [0];
  if (playhead !== null) pts.push(playhead);
  for (const m of project?.markers ?? []) pts.push(m.time);
  for (const track of project?.tracks ?? []) {
    for (const c of track.clips) if (!exclude.has(c.id)) pts.push(c.start, c.start + c.duration);
  }
  pts.sort((a, b) => a - b);
  return pts.filter((p, i) => i === 0 || p - pts[i - 1] > 1e-9);
}

/** Closest point to t in a sorted array (binary search), or null when empty. */
export function nearest(points, t) {
  if (!points.length) return null;
  let lo = 0, hi = points.length - 1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (points[mid] < t) lo = mid + 1;
    else hi = mid;
  }
  const a = points[lo], b = points[lo - 1];
  return b !== undefined && t - b <= a - t ? b : a;
}

/**
 * Best snap for a set of moving edges (seconds): the shift that brings one edge
 * onto a point, smallest first, if within `threshold` seconds.
 * Returns {delta, at} or null.
 */
export function snapDelta(edges, points, threshold) {
  let best = null;
  for (const e of edges) {
    const p = nearest(points, e);
    if (p === null) continue;
    const d = p - e;
    if (Math.abs(d) <= threshold && (!best || Math.abs(d) < Math.abs(best.delta))) best = { delta: d, at: p };
  }
  return best;
}

/** Snap one time: {time, at} where `at` is the snapped point or null. */
export function snapTime(t, points, threshold) {
  const s = snapDelta([t], points, threshold);
  return s ? { time: s.at, at: s.at } : { time: t, at: null };
}
