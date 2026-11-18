// Load the server's fonts into the page so Canvas text matches the export.
//
// GET /api/fonts lists the font files the server renders text clips with; each style
// is registered as a FontFace under its family name. The list is kept in the
// store (`fonts`) for font pickers. Call once at startup (app.js).

import { getJson } from './api.js';
import { store } from './store.js';

export async function loadFonts() {
  const { fonts } = await getJson('/api/fonts');
  const loads = [];
  for (const font of fonts) {
    for (const style of font.styles) {
      const face = new FontFace(font.family, `url(${style.url})`, {
        weight: String(style.weight),
        style: style.italic ? 'italic' : 'normal',
      });
      document.fonts.add(face);
      loads.push(face.load());
    }
  }
  await Promise.allSettled(loads);
  store.setState({ fonts });
  return fonts;
}
