// Rasterise text (5.9) and shape (5.10) clips into offscreen layers.
//
// Text and shapes are drawn into their own canvas first so that opacity, blur
// and crop apply to the finished layer (5.7): drawing stroke and fill straight
// onto the frame with globalAlpha would let the stroke show through the fill.
// A layer is rendered at `k` device px per natural-box px. Text layers get a
// margin for ink outside the box (stroke, shadow, italics), which 5.9 does not
// clip; shapes are clipped to their box, as the exporter does.

import { cropRect } from '../../core/timing.js';

const MAX_LAYER = 8192; // px: browsers refuse larger canvases; above this we upsample
const hasCrop = (c) => c.left > 0 || c.top > 0 || c.right > 0 || c.bottom > 0;

function newCanvas() {
  return typeof OffscreenCanvas === 'function' ? new OffscreenCanvas(1, 1) : document.createElement('canvas');
}

/** Margin (natural-box px) around the box that ink may reach. Shapes are clipped to their box. */
function inkMargin(clip) {
  if (clip.type === 'shape') return 0;
  const t = clip.text;
  const shadow = t.shadow ? Math.abs(t.shadow.offsetX) + Math.abs(t.shadow.offsetY) + t.shadow.blur * 1.5 : 0;
  return (t.stroke ? t.stroke.width : 0) + shadow + t.fontSize * 0.5;
}

// ------------------------------------------------------------------ shapes

/** Draw a shape in its natural box (box px, origin top-left). */
export function drawShape(ctx, shape) {
  const { kind, width: w, height: h, fill, stroke } = shape;
  const sw = shape.strokeWidth;
  if (kind === 'rect' || kind === 'ellipse') {
    ctx.beginPath();
    const iw = Math.max(0, w - sw), ih = Math.max(0, h - sw);
    if (kind === 'rect') ctx.roundRect(sw / 2, sw / 2, iw, ih, Math.min(shape.radius, w / 2, h / 2));
    else ctx.ellipse(w / 2, h / 2, iw / 2, ih / 2, 0, 0, Math.PI * 2);
    if (fill) { ctx.fillStyle = fill; ctx.fill(); }
    if (stroke && sw > 0) { ctx.lineWidth = sw; ctx.strokeStyle = stroke; ctx.stroke(); }
    return;
  }
  if (!stroke || sw <= 0) return;
  const L = kind === 'arrow' ? Math.min(w, 4 * sw) : 0;
  ctx.lineCap = 'butt';
  ctx.lineWidth = sw;
  ctx.strokeStyle = stroke;
  ctx.beginPath();
  ctx.moveTo(0, h / 2);
  ctx.lineTo(w - L, h / 2);
  ctx.stroke();
  if (kind === 'arrow') {
    ctx.fillStyle = stroke;
    ctx.beginPath();
    ctx.moveTo(w - L, h / 2 - 1.5 * sw);
    ctx.lineTo(w, h / 2);
    ctx.lineTo(w - L, h / 2 + 1.5 * sw);
    ctx.closePath();
    ctx.fill();
  }
}

// -------------------------------------------------------------------- text

const glyphCanvas = newCanvas(); // scratch: glyphs + stroke, composited with the shadow in one go

function drawGlyphs(ctx, text, layout) {
  const f = text.fontSize / 1000; // layout.fontCss is at the 1000 px reference size
  ctx.font = layout.fontCss;
  ctx.fontKerning = 'none';
  ctx.letterSpacing = '0px';
  ctx.textAlign = 'left';
  ctx.textBaseline = 'alphabetic';
  const eachLine = (paint) => {
    for (const line of layout.lines) {
      ctx.save();
      ctx.translate(line.x, line.baseline);
      ctx.scale(f, f);
      paint(line.text);
      ctx.restore();
    }
  };
  // All strokes before any fill: the stroke is one fattened silhouette under the
  // fill (as the exporter draws it), so a line's stroke never covers another's fill.
  if (text.stroke && text.stroke.width > 0) {
    ctx.lineJoin = 'round';
    ctx.lineWidth = (2 * text.stroke.width) / f; // half of it lies outside the glyph edge
    ctx.strokeStyle = text.stroke.color;
    eachLine((s) => ctx.strokeText(s, 0, 0));
  }
  ctx.fillStyle = text.color;
  eachLine((s) => ctx.fillText(s, 0, 0));
}

/**
 * Text layer: (1) background, (2) shadow of glyphs+stroke, (3) stroke, (4) fill.
 * The glyphs go to a scratch canvas so one drawImage with canvas shadow settings
 * yields exactly "shadow under stroke+fill" (shadowBlur = 2σ, σ = shadow.blur/2).
 */
function drawTextLayer(ctx, text, layout, k, margin, size) {
  const bg = text.background;
  if (bg) {
    ctx.beginPath();
    ctx.roundRect(0, 0, layout.width, layout.height, Math.min(bg.radius, layout.width / 2, layout.height / 2));
    ctx.fillStyle = bg.color;
    ctx.fill();
  }
  glyphCanvas.width = size.width;
  glyphCanvas.height = size.height;
  const g = glyphCanvas.getContext('2d');
  g.setTransform(k, 0, 0, k, margin * k, margin * k);
  drawGlyphs(g, text, layout);
  ctx.save();
  ctx.setTransform(1, 0, 0, 1, 0, 0); // shadow offsets/blur are in device px
  if (text.shadow) {
    ctx.shadowColor = text.shadow.color;
    ctx.shadowOffsetX = text.shadow.offsetX * k;
    ctx.shadowOffsetY = text.shadow.offsetY * k;
    ctx.shadowBlur = text.shadow.blur * k;
  }
  ctx.drawImage(glyphCanvas, 0, 0);
  ctx.restore();
}

// ------------------------------------------------------------------- cache

/**
 * Layer cache, one entry per clip. get(clip, natural, layout, k) returns
 * {canvas, k, margin}: draw it with its top-left at the box's top-left minus
 * `margin`, one canvas px = 1/k natural px.
 */
export function createRasterCache() {
  let entries = new Map();
  return {
    get(clip, natural, layout, wantK) {
      const margin = inkMargin(clip);
      const span = Math.max(natural.width, natural.height) + 2 * margin;
      const k = Math.min(wantK, MAX_LAYER / Math.max(span, 1));
      const content = clip.type === 'text' ? clip.text : clip.shape;
      const key = JSON.stringify([content, clip.crop, layout?.fontCss, Math.round(k * 1000)]);
      let entry = entries.get(clip.id);
      if (entry && entry.key === key) return entry;
      const canvas = entry?.canvas ?? newCanvas();
      const size = {
        width: Math.max(1, Math.ceil((natural.width + 2 * margin) * k)),
        height: Math.max(1, Math.ceil((natural.height + 2 * margin) * k)),
      };
      canvas.width = size.width;
      canvas.height = size.height;
      const ctx = canvas.getContext('2d');
      ctx.setTransform(k, 0, 0, k, margin * k, margin * k);
      if (clip.type === 'shape' || hasCrop(clip.crop)) {
        // Crop is a mask on the natural box (5.7 step 3). Shapes are always clipped
        // to it (an arrow head or thick line ends at the box edge, as in the export);
        // text only when a crop is set, so its stroke/shadow may spill out (5.9).
        const r = cropRect(natural, clip.crop);
        ctx.beginPath();
        ctx.rect(r.left, r.top, r.width, r.height);
        ctx.clip();
      }
      if (clip.type === 'text') drawTextLayer(ctx, clip.text, layout, k, margin, size);
      else drawShape(ctx, clip.shape);
      entry = { key, canvas, k, margin };
      entries.set(clip.id, entry);
      return entry;
    },
    /** Drop entries of clips not in `ids` (called after each frame). */
    retain(ids) {
      for (const id of entries.keys()) if (!ids.has(id)) entries.delete(id);
    },
    clear() { entries = new Map(); },
  };
}
