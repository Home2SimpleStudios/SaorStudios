// Draw one frame of the project onto a canvas, per ARCHITECTURE section 5.
//
// Order per clip (5.7): crop -> flip -> scale -> effects -> rotate -> opacity -> composite.
// We never scale the canvas transform: sizes are multiplied out by hand
// (r = scale × viewScale), so ctx.filter blur stays in device px whatever the
// browser does with the transform, and the crop is a source rectangle (or a
// clip inside the text/shape layer), so blur softens the cropped edge (5.8).

import { cropRect } from '../../core/timing.js';

const RAD = Math.PI / 180;

/** CSS filter for clip effects (5.8); blur is in project px, scaled to the view. */
export function effectsFilter(effects, viewScale) {
  if (!effects) return 'none';
  const { brightness: b = 1, contrast: k = 1, saturation: s = 1, blur = 0 } = effects;
  if (b === 1 && k === 1 && s === 1 && blur === 0) return 'none';
  return `brightness(${b}) contrast(${k}) saturate(${s}) blur(${blur * viewScale}px)`;
}

/**
 * flipX (5.7 step 3b): x of the line a flipped clip mirrors about, from the centre of a
 * box `w` wide: the centre of its visible (cropped) part, so the visible rect does not move.
 */
export const mirrorAxis = (crop, w) => ((crop.left - crop.right) * w) / 2;

/**
 * Paint the frame. `layers` come from geometry.buildLayers (bottom first).
 * `source(layer)` returns what to draw for it:
 *   {image, width, height}  video frame / still, source px
 *   {raster}                text/shape layer from raster.js
 *   {placeholder: label}    missing or unplayable media
 *   null                    nothing (not loaded yet)
 */
export function drawFrame(ctx, project, layers, viewScale, source, theme) {
  const vs = viewScale;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.globalAlpha = 1;
  ctx.filter = 'none';
  ctx.fillStyle = project.backgroundColor;
  ctx.fillRect(0, 0, ctx.canvas.width, ctx.canvas.height);

  for (const layer of layers) {
    const { clip, state, natural } = layer;
    const r = state.scale * vs; // device px per natural-box px
    if (r <= 0 || state.opacity <= 0) continue;
    const src = source(layer);
    if (!src) continue;
    ctx.setTransform(1, 0, 0, 1, state.x * vs, state.y * vs);
    ctx.rotate(state.rotation * RAD);
    ctx.globalAlpha = state.opacity;
    ctx.filter = effectsFilter(clip.effects, vs);
    const w = natural.width * r, h = natural.height * r;
    if (clip.flipX && !src.placeholder) { // x -> 2·axis − x; placeholder labels stay readable
      ctx.translate(2 * mirrorAxis(clip.crop, w), 0);
      ctx.scale(-1, 1);
    }
    if (src.image) drawMedia(ctx, src, clip.crop, w, h);
    else if (src.raster) drawRaster(ctx, src.raster, w, h, r);
    else if (src.placeholder) drawPlaceholder(ctx, src.placeholder, w, h, vs, theme);
  }
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.globalAlpha = 1;
  ctx.filter = 'none';
}

/** Visible crop rect of the source mapped onto the drawn box (centre origin). */
function drawMedia(ctx, { image, width: iw, height: ih }, crop, w, h) {
  const src = cropRect({ width: iw, height: ih }, crop); // source px
  const dst = cropRect({ width: w, height: h }, crop); // drawn px, origin top-left of the box
  if (src.width <= 0 || src.height <= 0) return;
  ctx.drawImage(image, src.left, src.top, src.width, src.height, -w / 2 + dst.left, -h / 2 + dst.top, dst.width, dst.height);
}

function drawRaster(ctx, { canvas, k, margin }, w, h, r) {
  const m = margin * r;
  ctx.drawImage(canvas, -w / 2 - m, -h / 2 - m, (canvas.width * r) / k, (canvas.height * r) / k);
}

/** Labelled box where media cannot be shown; chrome-free, readable on any footage. */
function drawPlaceholder(ctx, label, w, h, vs, theme) {
  ctx.filter = 'none';
  ctx.fillStyle = theme.scrim;
  ctx.fillRect(-w / 2, -h / 2, w, h);
  ctx.strokeStyle = theme.scrimText;
  ctx.globalAlpha *= 0.6;
  ctx.setLineDash([8 * vs, 6 * vs]);
  ctx.lineWidth = 2 * vs;
  ctx.strokeRect(-w / 2, -h / 2, w, h);
  ctx.setLineDash([]);
  ctx.globalAlpha /= 0.6;
  ctx.fillStyle = theme.scrimText;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.font = `600 ${Math.max(10 * vs, Math.min(h / 10, w / 14))}px ${theme.font}`;
  ctx.fillText(label, 0, 0, w * 0.9);
  ctx.textAlign = 'left';
  ctx.textBaseline = 'alphabetic';
}
