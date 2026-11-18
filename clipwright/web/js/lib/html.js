// The one place components get Preact + htm from.
// Usage: import { html, useState } from '../lib/html.js';
import { h, render, Fragment, createContext, createRef } from 'preact';
import htm from 'htm';

export { h, render, Fragment, createContext, createRef };
export * from 'preact/hooks';

/** Tagged-template JSX replacement: html`<div class="x">${child}</div>` */
export const html = htm.bind(h);
