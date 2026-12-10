// Export: settings -> live progress (cancel) -> done (download) or failed; recent exports.
import { html, useState } from '../../lib/html.js';
import {
  Button, Dialog, Field, Icon, IconButton, NumberField, ProgressBar, SegmentedControl, Select, Switch, toast,
} from '../../ui/index.js';
import { command, exportDownloadUrl } from '../../core/api.js';
import { shortDuration } from '../../core/format.js';
import { relativeTime } from '../../core/activity.js';
import { useStore } from '../../core/hooks.js';
import { selectDuration } from '../../core/store.js';
import { defaultExportForm, exportParams, exportTitle, fpsOptions, outputHeight, resolutionOptions } from './options.js';

const FORMATS = [{ value: 'mp4', label: 'MP4' }, { value: 'webm', label: 'WebM' }, { value: 'gif', label: 'GIF' }];
const QUALITIES = [{ value: 'high', label: 'High' }, { value: 'medium', label: 'Medium' }, { value: 'low', label: 'Low' }];
const ACTIVE = ['queued', 'running'];
const STATUS_ICONS = { queued: 'clock', running: 'loader', done: 'success', failed: 'error' };
const fileName = (path) => path?.split(/[\\/]/).pop() ?? '';
const fail = (err) => toast(err.message, { kind: 'error' });

function copyPath(path) {
  navigator.clipboard.writeText(path).then(() => toast('Path copied', { kind: 'success', duration: 2000 }), () => {});
}

function SettingsForm({ project, duration, form, set }) {
  return html`
    <div class="dialog-form">
      <${Field} label="Format">
        <${SegmentedControl} block size="md" value=${form.format} options=${FORMATS} aria-label="Format"
          onChange=${(format) => set({ ...defaultExportForm(project, format), range: form.range, start: form.start, end: form.end })} />
      </${Field}>
      <${Field} label="Resolution">
        <${Select} size="md" value=${String(form.width)} aria-label="Resolution" onChange=${(w) => set({ width: Number(w) })}
          options=${resolutionOptions(project).map((o) => ({ value: String(o.width), label: o.label }))} />
      </${Field}>
      <${Field} label="Frame rate">
        <${Select} size="md" value=${String(form.fps)} aria-label="Frame rate" onChange=${(f) => set({ fps: Number(f) })}
          options=${fpsOptions(project.fps, form.format).map((f) => ({ value: String(f), label: f === project.fps ? `${f} fps (project)` : `${f} fps` }))} />
      </${Field}>
      <${Field} label="Quality">
        <${SegmentedControl} block size="md" value=${form.quality} options=${QUALITIES} aria-label="Quality" onChange=${(quality) => set({ quality })} />
      </${Field}>
      <${Field} label="Range">
        <${Select} size="md" value=${form.range} aria-label="Range" onChange=${(range) => set({ range })} options=${[
          { value: 'all', label: `Whole timeline (${shortDuration(duration)})` },
          { value: 'custom', label: 'Custom start and end' },
        ]} />
      </${Field}>
      ${form.range === 'custom' && html`
        <${Field} label="From / to">
          <div class="export-range">
            <${NumberField} value=${form.start} unit="s" min=${0} max=${duration} step=${0.1} precision=${2}
              aria-label="Range start" onCommit=${(start) => set({ start })} />
            <span class="export-range-sep">→</span>
            <${NumberField} value=${form.end ?? duration} unit="s" min=${0} max=${duration} step=${0.1} precision=${2}
              aria-label="Range end" onCommit=${(end) => set({ end })} />
          </div>
        </${Field}>
      `}
      <${Field} label="Audio">
        <${Switch} checked=${form.format !== 'gif' && form.includeAudio} disabled=${form.format === 'gif'}
          label=${form.format === 'gif' ? 'GIFs have no audio' : 'Include audio'} onChange=${(includeAudio) => set({ includeAudio })} />
      </${Field}>
    </div>
  `;
}

function JobProgress({ job }) {
  const done = job.status === 'done';
  const failed = job.status === 'failed';
  const queued = job.status === 'queued';   // waiting for earlier exports: a still bar and the message, no percent
  return html`
    <div class="export-progress">
      <div class="export-progress-head">
        <span class="export-progress-title">${exportTitle(job)}</span>
        ${!failed && !queued && html`<span class="export-progress-pct tnum">${Math.round((done ? 1 : job.progress ?? 0) * 100)}%</span>`}
      </div>
      <${ProgressBar} value=${done ? 1 : job.progress ?? 0}
        tone=${done ? 'success' : failed ? 'danger' : 'accent'} label="Export progress" />
      ${failed
        ? html`<div class="dialog-callout dialog-callout--danger"><${Icon} name="error" size="sm" /><span>${job.error?.message ?? job.error ?? job.message ?? 'The export failed.'}</span></div>`
        : html`<div class="export-progress-meta tnum"><span>${job.message ?? ''}</span><span>${fileName(job.outputPath)}</span></div>`}
      ${done && html`
        <div class="export-output">
          <code class="export-output-path" title=${job.outputPath}>${job.outputPath}</code>
          <${IconButton} icon="copy" label="Copy path" onClick=${() => copyPath(job.outputPath)} />
        </div>
      `}
    </div>
  `;
}

function RecentExports({ jobs, exclude }) {
  const list = jobs.filter((j) => j.kind === 'export' && j.id !== exclude).slice(0, 5);
  if (!list.length) return null;
  return html`
    <section class="recent-exports">
      <h3 class="eyebrow">Recent exports</h3>
      <ul>
        ${list.map((j) => html`
          <li key=${j.id} class=${`recent-export is-${j.status}`}>
            <${Icon} name=${STATUS_ICONS[j.status] ?? 'x'} size="sm" class=${j.status === 'running' ? 'spin' : ''} />
            <span class="recent-export-name" title=${j.outputPath}>${fileName(j.outputPath) || j.id}</span>
            <span class="recent-export-meta tnum" title=${j.status === 'queued' ? j.message : undefined}>
              ${j.status === 'running' ? `${Math.round((j.progress ?? 0) * 100)}%` : j.status === 'done' ? relativeTime(j.finishedAt ?? j.createdAt) : j.status}
            </span>
            ${j.status === 'done' && html`<a class="btn btn--ghost btn--sm recent-export-download" href=${exportDownloadUrl(j.id)} download
              aria-label=${`Download ${fileName(j.outputPath)}`} data-tooltip="Download"><${Icon} name="download" size="sm" /></a>`}
          </li>
        `)}
      </ul>
    </section>
  `;
}

export function ExportDialog({ onClose }) {
  const project = useStore((s) => s.project);
  const duration = useStore(selectDuration);
  const jobs = useStore((s) => s.jobs);
  const [form, setForm] = useState(() => defaultExportForm(project));
  const [started, setStarted] = useState(null);   // the job export_video returned
  const [starting, setStarting] = useState(false);
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));

  // Live updates arrive over the WebSocket; until then show the job as export_video returned it.
  const jobId = started?.id ?? null;
  const job = started ? jobs.find((j) => j.id === jobId) ?? started : null;
  const active = job && ACTIVE.includes(job.status);
  const { params, error } = exportParams(form, duration);
  const range = params ? (params.end ?? duration) - (params.start ?? 0) : 0;

  const start = async () => {
    setStarting(true);
    try {
      const result = await command('export_video', params);
      setStarted(result.job);
    } catch (err) {
      fail(err);
    } finally {
      setStarting(false);
    }
  };
  const cancel = () => command('cancel_export', { jobId }).then(() => setStarted(null)).catch(fail);

  let footer;
  if (!job || job.status === 'cancelled') {
    footer = html`
      <span class="dialog-footer-start tnum"><${Icon} name="info" size="sm" />
        ${error ?? `${form.width} × ${outputHeight(project, form.width)} · ${params.fps} fps · ${shortDuration(range)}`}</span>
      <${Button} variant="ghost" onClick=${onClose}>Close</${Button}>
      <${Button} variant="primary" icon="export" disabled=${!!error} loading=${starting} onClick=${start}>Export</${Button}>
    `;
  } else if (active) {
    footer = html`
      <span class="dialog-footer-start">
        You can close this window; the export ${job.status === 'queued' ? 'starts on its own' : 'keeps running'}.</span>
      <${Button} variant="secondary" onClick=${cancel}>Cancel export</${Button}>
    `;
  } else {
    footer = html`
      <${Button} variant="ghost" onClick=${() => setStarted(null)}>${job.status === 'failed' ? 'Back to settings' : 'Export another'}</${Button}>
      ${job.status === 'done' && html`
        <a class="btn btn--primary btn--md" href=${exportDownloadUrl(job.id)} download><${Icon} name="download" size="md" /><span class="btn-label">Download</span></a>`}
    `;
  }

  return html`
    <${Dialog} open onClose=${onClose} title="Export video" icon="export" footer=${footer}
      description=${`${project.name} · ${project.width}×${project.height} · ${project.fps} fps`}>
      ${job && job.status !== 'cancelled'
        ? html`<${JobProgress} job=${job} />`
        : html`<${SettingsForm} project=${project} duration=${duration} form=${form} set=${set} />`}
      <${RecentExports} jobs=${jobs} exclude=${jobId} />
    </${Dialog}>
  `;
}
