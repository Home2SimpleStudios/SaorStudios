// Pure option tables and mappings for the dialogs (tested in tests/js/library-dialogs-recording.test.js).

export const PROJECT_PRESETS = [
  { id: '1080p', label: '1920 × 1080 · 1080p landscape', width: 1920, height: 1080 },
  { id: '4k', label: '3840 × 2160 · 4K landscape', width: 3840, height: 2160 },
  { id: 'vertical', label: '1080 × 1920 · vertical (shorts, reels)', width: 1080, height: 1920 },
  { id: 'square', label: '1080 × 1080 · square', width: 1080, height: 1080 },
  { id: '720p', label: '1280 × 720 · 720p landscape', width: 1280, height: 720 },
];

export const FPS_OPTIONS = [24, 25, 30, 50, 60];

const even = (n) => Math.max(16, Math.round(n / 2) * 2);
const SHORT_SIDES = [2160, 1440, 1080, 720, 480, 360];
export const GIF_MAX_FPS = 30;

/** Output sizes for a project: the project size first, then common sizes with the same aspect. */
export function resolutionOptions(project) {
  const { width: pw, height: ph } = project;
  const short = Math.min(pw, ph);
  const options = [{ width: pw, height: ph, label: `${pw} × ${ph} (project)` }];
  for (const side of SHORT_SIDES) {
    const width = even((pw * side) / short);
    const height = even((ph * side) / short);
    if (width !== pw && !options.some((o) => o.width === width)) options.push({ width, height, label: `${width} × ${height}` });
  }
  return options.sort((a, b) => b.width - a.width);
}

/** Frame-rate choices for a format; GIF is capped at 30 fps. */
export function fpsOptions(projectFps, format) {
  const base = format === 'gif' ? [10, 12, 15, 20, 24, 30] : [projectFps, 24, 25, 30, 50, 60];
  const max = format === 'gif' ? GIF_MAX_FPS : 120;
  return [...new Set(base.filter((f) => f <= max))].sort((a, b) => a - b);
}

/** Sensible starting settings for a format (GIFs are small and slow by nature). */
export function defaultExportForm(project, format = 'mp4') {
  const sizes = resolutionOptions(project);
  const gifSize = sizes.find((o) => Math.min(o.width, o.height) <= 480) ?? sizes[sizes.length - 1];
  return {
    format,
    width: format === 'gif' ? gifSize.width : project.width,
    fps: format === 'gif' ? 15 : project.fps,
    quality: 'high',
    range: 'all',
    start: 0,
    end: null,
    includeAudio: true,
  };
}

/** Map the export form to export_video params. Returns { params } or { error } (readable). */
export function exportParams(form, duration) {
  if (!(duration > 0)) return { error: 'The timeline is empty — add some clips first.' };
  const params = {
    format: form.format,
    width: form.width,
    fps: form.format === 'gif' ? Math.min(form.fps, GIF_MAX_FPS) : form.fps,
    quality: form.quality,
    includeAudio: form.format !== 'gif' && form.includeAudio,
  };
  if (form.range === 'custom') {
    const start = Math.max(0, form.start ?? 0);
    const end = Math.min(duration, form.end ?? duration);
    if (!(end > start)) return { error: 'The end of the range must be after its start.' };
    params.start = start;
    params.end = end;
  }
  return { params };
}

/** Headline of an export job. Exports run one at a time, so a queued one is waiting its turn
 *  (its message says how many are ahead), not stuck. */
export function exportTitle(job) {
  if (job.status === 'done') return 'Export complete';
  if (job.status === 'failed') return 'Export failed';
  return job.status === 'queued' ? 'Queued' : 'Rendering…';
}

/** Output height for an export width, keeping the project aspect (even, like the server). */
export const outputHeight = (project, width) => even((width * project.height) / project.width);
