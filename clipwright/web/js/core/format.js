// Display formatting shared by every feature. Pure module: no DOM, no imports.

const pad = (n, width = 2) => String(n).padStart(width, '0');

/** Timecode HH:MM:SS:FF for a time in seconds at the project frame rate. */
export function timecode(seconds, fps = 30) {
  const rate = Math.max(1, Math.round(fps));
  const total = Math.max(0, Math.floor((seconds || 0) * fps + 1e-6));
  const secs = Math.floor(total / rate);
  const hh = pad(Math.floor(secs / 3600));
  const mm = pad(Math.floor(secs / 60) % 60);
  return `${hh}:${mm}:${pad(secs % 60)}:${pad(total % rate)}`;
}

/** Short duration for lists and badges: m:ss, or h:mm:ss from one hour up. */
export function shortDuration(seconds) {
  const secs = Math.max(0, Math.round(seconds || 0));
  const h = Math.floor(secs / 3600);
  const m = Math.floor(secs / 60) % 60;
  return h ? `${h}:${pad(m)}:${pad(secs % 60)}` : `${m}:${pad(secs % 60)}`;
}
