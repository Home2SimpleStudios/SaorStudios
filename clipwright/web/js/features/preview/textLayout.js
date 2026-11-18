// Text clip glue for section 5.9: font resolution, 1000 px reference metrics and
// the shared layoutText(). Takes a 2D context to measure with, so it runs in
// Node tests with a fake context. Drawing lives in raster.js.

import { layoutText } from '../../core/timing.js';

export const REF_SIZE = 1000; // px: metrics are taken at this size and scaled linearly (5.9)

/**
 * Font resolution rule (5.9): family matched case-insensitively among `fonts`
 * (unknown -> Inter); prefer styles with the requested italic, then the
 * smallest |weight - wanted|, ties to the heavier. `known: false` when the
 * server has no fonts at all (renders with the UI font instead).
 */
export function resolveFont(fonts, family, weight, italic) {
  const byName = (name) => fonts.find((f) => f.family.toLowerCase() === String(name).toLowerCase());
  const fam = byName(family) ?? byName('Inter');
  if (!fam || fam.styles.length === 0) return { family, weight, italic: !!italic, known: false };
  const sameSlant = fam.styles.filter((s) => !!s.italic === !!italic);
  const pool = sameSlant.length ? sameSlant : fam.styles;
  let best = pool[0];
  for (const s of pool) {
    const d = Math.abs(s.weight - weight), bd = Math.abs(best.weight - weight);
    if (d < bd || (d === bd && s.weight > best.weight)) best = s;
  }
  return { family: fam.family, weight: best.weight, italic: !!best.italic, known: true };
}

/** CSS font shorthand for a resolved font at `size` px, with an optional fallback stack. */
export function cssFont(font, size, fallback = '') {
  const family = `"${font.family.replace(/"/g, '')}"`;
  return `${font.italic ? 'italic ' : ''}${font.weight} ${size}px ${family}${fallback ? `, ${fallback}` : ''}`;
}

/**
 * Layout of a text clip: layoutText() fed with measurements taken at the
 * reference size, kerning off. Returns {width, height, lines, font, fontCss}
 * where fontCss is the reference-size font to draw with (scaled by fontSize/1000).
 */
export function measureTextClip(ctx, text, fonts, fallback) {
  const font = resolveFont(fonts, text.fontFamily, text.fontWeight, text.italic);
  const fontCss = cssFont(font, REF_SIZE, font.known ? '' : fallback);
  ctx.font = fontCss;
  ctx.fontKerning = 'none';
  ctx.letterSpacing = '0px';
  const k = text.fontSize / REF_SIZE;
  const m = ctx.measureText('Hg');
  const layout = layoutText(
    text,
    (s) => ctx.measureText(s).width * k,
    m.fontBoundingBoxAscent * k,
    m.fontBoundingBoxDescent * k,
  );
  return { ...layout, font, fontCss };
}

/**
 * Memoising wrapper: layouts keyed by the text object's content, so a clip that
 * did not change is not re-measured every frame. clear() after fonts load.
 */
export function createTextLayouts(ctx, getFonts, getFallback) {
  let cache = new Map();
  return {
    get(text) {
      const key = JSON.stringify(text);
      let hit = cache.get(key);
      if (!hit) {
        if (cache.size > 300) cache = new Map();
        hit = measureTextClip(ctx, text, getFonts(), getFallback());
        cache.set(key, hit);
      }
      return hit;
    },
    clear() { cache = new Map(); },
  };
}
