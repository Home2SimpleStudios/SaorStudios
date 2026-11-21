// Talking to the server: commands, the WebSocket, uploads and URL helpers.
//
// Every edit goes through `command()`; the resulting project arrives via the
// WebSocket `project` message (server-authoritative), so callers normally do
// not apply results themselves.

import { applyServerMessage, setSelection, store } from './store.js';
import { clock } from './clock.js';

export class CommandError extends Error {
  constructor(code, message, details = null, status = 0) {
    super(message);
    this.name = 'CommandError';
    this.code = code;
    this.details = details;
    this.status = status;
  }
}

async function parseResponse(res) {
  let body = null;
  try { body = await res.json(); } catch { /* non-JSON error page */ }
  if (body && body.ok === false) {
    throw new CommandError(body.error.code, body.error.message, body.error.details ?? null, res.status);
  }
  if (!res.ok || !body) throw new CommandError('internal', `HTTP ${res.status} ${res.statusText}`, null, res.status);
  return body;
}

/**
 * Run a command. Resolves to the command's result; rejects with CommandError.
 * opts.coalesce: same key within ~1 s => one undo step (slider scrubbing).
 */
export async function command(name, params = {}, { coalesce, source = 'gui' } = {}) {
  // `pending` counts in-flight MUTATING commands so the top bar can show "Saving…"
  // honestly (the server autosaves before it answers); reads never count.
  const saves = mutatingCommands.has(name);
  if (saves) store.setState((s) => ({ pending: s.pending + 1 }));
  try {
    const res = await fetch('/api/command', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ name, params, coalesce, source }),
    });
    return (await parseResponse(res)).result;
  } catch (err) {
    if (err instanceof CommandError) throw err;
    throw new CommandError('internal', `Could not reach the Saor Studios server (${err.message}).`);
  } finally {
    if (saves) store.setState((s) => ({ pending: s.pending - 1 }));
  }
}

// Names of commands with `mutates: true`, from GET /api/commands (loaded by connect()).
const mutatingCommands = new Set();

async function loadCatalogue() {
  try {
    const { commands } = await getJson('/api/commands');
    for (const c of commands) if (c.mutates) mutatingCommands.add(c.name);
  } catch { /* retried on the next connection */ }
}

/** GET a JSON endpoint (e.g. '/api/commands', '/api/fonts'). */
export async function getJson(path) {
  return parseResponse(await fetch(path));
}

/**
 * Upload files (File objects) to the current project; the server imports them
 * as assets through the import_media command. Resolves to that command's result.
 */
export function upload(files, { onProgress } = {}) {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    for (const file of files) form.append('files', file, file.name);
    const xhr = new XMLHttpRequest();
    xhr.open('POST', '/api/upload');
    xhr.responseType = 'json';
    if (onProgress) xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    xhr.onload = () => {
      const body = xhr.response;
      if (body && body.ok) resolve(body.result);
      else if (body && body.error) reject(new CommandError(body.error.code, body.error.message, body.error.details, xhr.status));
      else reject(new CommandError('internal', `Upload failed: HTTP ${xhr.status}`, null, xhr.status));
    };
    xhr.onerror = () => reject(new CommandError('internal', 'Upload failed: network error'));
    xhr.send(form);
  });
}

// ------------------------------------------------------------------ URLs

const q = (params) => new URLSearchParams(
  Object.entries(params).filter(([, v]) => v !== undefined && v !== null).map(([k, v]) => [k, String(v)]),
).toString();
const enc = encodeURIComponent;

export const mediaUrl = (assetId) => `/media/${enc(assetId)}`;
export const thumbnailUrl = (assetId, { time = 0, height = 120 } = {}) => `/media/${enc(assetId)}/thumbnail?${q({ time, height })}`;
export const filmstripUrl = (assetId, { height = 48, count = 20 } = {}) => `/media/${enc(assetId)}/filmstrip?${q({ height, count })}`;
export const waveformUrl = (assetId, { peaksPerSecond = 100 } = {}) => `/media/${enc(assetId)}/waveform?${q({ peaksPerSecond })}`;
export const exportDownloadUrl = (jobId) => `/api/exports/${enc(jobId)}/download`;

// -------------------------------------------------------------- WebSocket

function defaultWsUrl() {
  const { protocol, host } = globalThis.location;
  return `${protocol === 'https:' ? 'wss' : 'ws'}://${host}/ws`;
}

/**
 * Open the live connection: feeds server messages into the store, applies
 * agent-driven `ui` messages to the clock/selection, and reports the local
 * playhead/selection/playing state (`ui_state`) at most every `reportEveryMs`.
 * Reconnects with exponential backoff (0.5 s .. 10 s). Returns { close() }.
 */
export function connect({ url = defaultWsUrl(), reportEveryMs = 250 } = {}) {
  let ws = null;
  let attempt = 0;
  let closed = false;
  let retryTimer = null;
  let firstHello = true;
  let lastReport = '';

  function applyUi(ui, changed) {
    if (changed.includes('selection')) setSelection(ui.selection);
    if (changed.includes('playhead')) clock.seek(ui.playhead);
    if (changed.includes('playing')) (ui.playing ? clock.play() : clock.pause());
  }

  function onMessage(event) {
    const msg = JSON.parse(event.data);
    applyServerMessage(msg);
    if (msg.type === 'ui') applyUi(msg.ui, msg.changed);
    if (msg.type === 'hello') {
      // On page load adopt the server's playhead/selection; after a reconnect ours wins.
      if (firstHello) applyUi({ ...msg.ui, playing: false }, ['selection', 'playhead']);
      firstHello = false;
      if (!mutatingCommands.size) loadCatalogue();
      lastReport = '';
    }
  }

  function open() {
    store.setState({ connection: 'connecting' });
    ws = new WebSocket(url);
    ws.onopen = () => { attempt = 0; };
    ws.onmessage = onMessage;
    ws.onclose = () => {
      store.setState({ connection: 'closed' });
      if (closed) return;
      retryTimer = setTimeout(open, Math.min(10000, 500 * 2 ** attempt++));
    };
  }

  const reporter = setInterval(() => {
    if (!ws || ws.readyState !== 1) return;
    const ui = {
      playhead: Math.round(clock.time * 1000) / 1000,
      playing: clock.playing,
      selection: store.getState().selection,
    };
    const text = JSON.stringify(ui);
    if (text !== lastReport) {
      ws.send(JSON.stringify({ type: 'ui_state', ui }));
      lastReport = text;
    }
  }, reportEveryMs);

  open();
  return {
    close() {
      closed = true;
      clearInterval(reporter);
      clearTimeout(retryTimer);
      ws?.close();
    },
  };
}
