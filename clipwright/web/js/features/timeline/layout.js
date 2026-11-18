// Track rows on screen: cosmetic track kind, row hit-testing and marquee hits. Pure (no DOM).

// Tracks are untyped in the model; the row look (height, colour stripe) follows
// its tallest clip type so a track of video clips gets room for a filmstrip.
const KIND_ORDER = ['video', 'image', 'audio', 'text', 'shape'];

/** 'video' | 'image' | 'audio' | 'text' | 'shape' | 'empty' */
export function trackKind(track) {
  const types = new Set(track.clips.map((c) => c.type));
  return KIND_ORDER.find((k) => types.has(k)) ?? 'empty';
}

/** Tracks in display order: the top layer (last in the model) first, with its model index. */
export const displayTracks = (tracks) => tracks.map((track, index) => ({ track, index })).reverse();

/**
 * Which row a content-space y falls in. rows = [{index, top, bottom}] top to
 * bottom. Above the first row → {zone: 'top'} (new track on top), below the
 * last → {zone: 'bottom'} (new track at the bottom); no rows → {zone: 'bottom'}.
 */
export function rowAt(rows, y) {
  if (!rows.length || y >= rows[rows.length - 1].bottom) return { zone: 'bottom' };
  if (y < rows[0].top) return { zone: 'top' };
  const row = rows.find((r) => y < r.bottom);
  return { index: row.index };
}

/** Ids of clips intersecting a content-space rect {x0, x1, y0, y1} (x in px at `pps`). */
export function clipsInRect(tracks, rows, pps, rect) {
  const ids = [];
  for (const row of rows) {
    if (row.bottom <= rect.y0 || row.top >= rect.y1) continue;
    for (const c of tracks[row.index].clips) {
      const x0 = c.start * pps, x1 = (c.start + c.duration) * pps;
      if (x1 > rect.x0 && x0 < rect.x1) ids.push(c.id);
    }
  }
  return ids;
}

/** Selection after a click: plain replaces, Ctrl/Cmd toggles, Shift adds. */
export function clickSelection(selection, id, { toggle = false, add = false } = {}) {
  if (toggle) return selection.includes(id) ? selection.filter((s) => s !== id) : [...selection, id];
  if (add) return selection.includes(id) ? selection : [...selection, id];
  return [id];
}
