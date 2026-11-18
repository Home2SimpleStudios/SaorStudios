// Filmstrip layout: tiles keep the source aspect ratio at every zoom. Pure (no DOM).
//
// The server sprite (/media/{id}/filmstrip?count=N) holds N frames spread over
// the whole source: tile i shows source time (i + 0.5)·D/N. On the clip, tiles
// are laid out at their natural width `tileW` (lane height × aspect) and each
// shows the sprite frame nearest the source time under its centre, so trimStart
// and speed are respected and frames repeat when zoomed in past the sprite's
// resolution.

export const MAX_COUNT = 200; // endpoint cap
const CHUNK = 16; // visible ranges are rounded out to this many tiles (fewer re-renders while scrolling)

/**
 * Sprite frame count for a zoom level: about one frame per on-screen tile over
 * the source, rounded up to a power of two (so zooming rarely refetches), max 200.
 */
export function spriteCount({ assetDuration, speed = 1, pps, tileW }) {
  const ideal = (assetDuration * pps) / (tileW * speed);
  if (!(ideal > 1)) return 1;
  return Math.min(MAX_COUNT, 2 ** Math.ceil(Math.log2(ideal)));
}

/** Number of tiles across a clip of `duration` seconds. */
export const tileCount = (duration, pps, tileW) => Math.max(1, Math.ceil((duration * pps) / tileW));

/** Sprite index shown by clip tile k. */
export function spriteIndex(k, { trimStart = 0, speed = 1, pps, tileW, assetDuration, count }) {
  const source = trimStart + (((k + 0.5) * tileW) / pps) * speed;
  return Math.min(count - 1, Math.max(0, Math.floor((source / assetDuration) * count)));
}

/**
 * Tiles of a clip starting at `left` px (content coordinates) that intersect
 * the visible range [scrollX, scrollX + viewportWidth], rounded out to chunks.
 * Returns [first, end) or null when the clip is off screen.
 */
export function visibleTiles({ left, tiles, tileW, scrollX, viewportWidth }) {
  const first = Math.floor((scrollX - left) / tileW);
  const last = Math.ceil((scrollX + viewportWidth - left) / tileW);
  if (last < 0 || first >= tiles) return null;
  const a = Math.max(0, Math.floor(first / CHUNK) * CHUNK - CHUNK);
  const b = Math.min(tiles, Math.ceil(last / CHUNK) * CHUNK + CHUNK);
  return [a, b];
}
