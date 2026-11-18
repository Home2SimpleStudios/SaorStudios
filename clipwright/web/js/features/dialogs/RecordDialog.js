// Record: pick sources -> countdown -> recording (elapsed, Stop) -> upload and add to the timeline.
import { html, useEffect, useRef, useState } from '../../lib/html.js';
import { Button, Dialog, Icon, ProgressBar, Select, Switch, toast } from '../../ui/index.js';
import { command } from '../../core/api.js';
import { newId } from '../../core/edits.js';
import { useStore } from '../../core/hooks.js';
import { store } from '../../core/store.js';
import { importFiles } from '../../core/uploads.js';
import {
  acquireStreams, recordingCommands, recordingSupport, startRecording, stopStreams,
} from '../recording/index.js';

const clockText = (s) => `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
const SOURCE_ORDER = ['screen', 'camera', 'mic'];

function SourceCard({ icon, title, detail, on, disabled, onChange }) {
  return html`
    <label class=${`source-card ${on ? 'is-on' : ''} ${disabled ? 'is-disabled' : ''}`}>
      <span class="source-card-icon"><${Icon} name=${icon} /></span>
      <span class="source-card-text">
        <span class="source-card-title">${title}</span>
        <span class="source-card-detail">${detail}</span>
      </span>
      <${Switch} checked=${on} disabled=${disabled} onChange=${onChange} aria-label=${title} />
    </label>
  `;
}

/** A <video> showing a live MediaStream. */
function LiveVideo({ stream, class: cls }) {
  const ref = useRef(null);
  useEffect(() => { if (ref.current) ref.current.srcObject = stream ?? null; }, [stream]);
  return html`<video ref=${ref} class=${cls} autoplay muted playsinline />`;
}

/** Upload the recorded files ({source: File}); resolves to {source: asset}. */
async function uploadRecording(files) {
  const sources = SOURCE_ORDER.filter((s) => files[s]);
  const { assets } = await importFiles(sources.map((s) => files[s]));
  return Object.fromEntries(sources.map((s, i) => [s, assets[i]]));
}

/** Download links for recorded files, so a failed save never loses a recording. */
function DownloadLinks({ files }) {
  const [urls, setUrls] = useState([]);
  useEffect(() => {
    const list = Object.values(files).map((f) => ({ name: f.name, url: URL.createObjectURL(f) }));
    setUrls(list);
    return () => list.forEach((u) => URL.revokeObjectURL(u.url));
  }, [files]);
  return html`
    <ul class="record-downloads">
      ${urls.map((u) => html`
        <li key=${u.url}><a class="btn btn--secondary btn--sm" href=${u.url} download=${u.name}>
          <${Icon} name="download" size="sm" /><span class="btn-label">${u.name}</span></a></li>`)}
    </ul>
  `;
}

export function RecordDialog({ onClose }) {
  const support = recordingSupport();
  const uploads = useStore((s) => s.uploads);
  const [sources, setSources] = useState({ screen: support.screen, camera: false, mic: support.devices });
  const [countdown, setCountdown] = useState('3');
  const [phase, setPhase] = useState('setup'); // setup | acquiring | countdown | recording | saving | failed
  const [error, setError] = useState(null);
  const [streams, setStreams] = useState(null);
  const [n, setN] = useState(0); // countdown seconds left, or elapsed seconds while recording
  // What was recorded: { files: {source: File}, assets: {source: asset} | null once uploaded }.
  // Kept until it is on the timeline, so a failed save can be retried or downloaded.
  const [recorded, setRecorded] = useState(null);
  const session = useRef(null);
  const streamsRef = useRef(null);
  streamsRef.current = streams;

  // Never leave a camera/mic/screen capture running when the dialog goes away.
  useEffect(() => () => { if (streamsRef.current) stopStreams(streamsRef.current); }, []);

  useEffect(() => {
    if (phase !== 'countdown') return undefined;
    if (n <= 0) { begin(); return undefined; }
    const id = setTimeout(() => setN(n - 1), 1000);
    return () => clearTimeout(id);
  }, [phase, n]);

  useEffect(() => {
    if (phase !== 'recording') return undefined;
    const started = Date.now();
    const id = setInterval(() => setN((Date.now() - started) / 1000), 500);
    return () => clearInterval(id);
  }, [phase]);

  const usable = support.recorder && (sources.screen || sources.camera || sources.mic);
  const set = (key) => (on) => setSources((s) => ({ ...s, [key]: on }));

  const start = async () => {
    setError(null);
    setPhase('acquiring');
    try {
      const acquired = await acquireStreams(sources);
      setStreams(acquired);
      // The browser's own "Stop sharing" button ends the screen track: treat it as Stop.
      acquired.screen?.getVideoTracks()[0]?.addEventListener('ended', () => stopRef.current?.());
      const c = Number(countdown);
      if (c > 0) { setN(c); setPhase('countdown'); } else begin(acquired);
    } catch (err) {
      setError(err.message);
      setPhase('setup');
    }
  };

  function begin(acquired = streamsRef.current) {
    session.current = startRecording(acquired);
    setN(0);
    setPhase('recording');
  }

  /** Upload (once) and add to the timeline in one batch; on failure keep everything for Retry. */
  const save = async (rec) => {
    setError(null);
    setPhase('saving');
    try {
      const assets = rec.assets ?? await uploadRecording(rec.files);
      setRecorded({ ...rec, assets });
      await command('batch', { commands: recordingCommands(store.getState().project, assets, newId) });
      toast('Recording added to the end of the timeline.', { kind: 'success' });
      onClose();
    } catch (err) {
      setError(`Saving the recording failed: ${err.message}`);
      setPhase('failed');
    }
  };

  const stop = async () => {
    if (!session.current) return;
    const current = session.current;
    session.current = null;
    setPhase('saving');
    let files;
    try {
      files = await current.stop();
    } catch (err) {
      setStreams(null);
      setError(`Recording failed: ${err.message}`);
      setPhase('setup');
      return;
    }
    setStreams(null);
    const rec = { files, assets: null };
    setRecorded(rec);
    save(rec);
  };
  const stopRef = useRef(null);
  stopRef.current = phase === 'recording' ? stop : null;

  const discard = () => {
    if (streams) stopStreams(streams);
    session.current = null;
    setStreams(null);
    setRecorded(null);
    setError(null);
    setPhase('setup');
  };

  const main = streams?.screen ?? streams?.camera;
  const pip = streams?.screen && streams?.camera;
  const busy = phase !== 'setup';

  let footer;
  if (phase === 'setup' || phase === 'acquiring') {
    footer = html`
      <${Button} variant="ghost" onClick=${onClose}>Cancel</${Button}>
      <${Button} variant="danger" disabled=${!usable} loading=${phase === 'acquiring'} onClick=${start}>
        <span class="record-dot record-dot--on-danger" aria-hidden="true" />Start recording
      </${Button}>
    `;
  } else if (phase === 'saving') {
    footer = html`<span class="dialog-footer-start">Saving the recording…</span>`;
  } else if (phase === 'failed') {
    footer = html`
      <${Button} variant="ghost" icon="trash" onClick=${discard}>Discard recording</${Button}>
      <${Button} variant="primary" icon="rotate" onClick=${() => save(recorded)}>Retry</${Button}>
    `;
  } else {
    footer = html`
      <${Button} variant="secondary" icon="x" onClick=${discard}>Discard</${Button}>
      <${Button} variant="danger" icon="rect" disabled=${phase !== 'recording'} onClick=${stop}>Stop</${Button}>
    `;
  }

  return html`
    <${Dialog} open onClose=${onClose} title="Record" description="Capture your screen, camera and microphone."
      icon="record" dismissible=${!busy} footer=${footer}>
      <div class="record-preview">
        ${main
          ? html`<${LiveVideo} stream=${main} class="record-preview-video" />`
          : html`<span class="record-preview-empty">
              ${phase === 'saving' || phase === 'failed' ? '' : sources.screen ? 'You pick the screen, window or tab after pressing Start.' : 'Preview appears when recording starts.'}
            </span>`}
        ${pip && html`<${LiveVideo} stream=${streams.camera} class="record-preview-cam" />`}
        ${phase === 'countdown' && html`<div class="record-countdown tnum" aria-live="assertive">${n}</div>`}
        ${phase === 'recording' && html`
          <div class="record-live" aria-live="polite">
            <span class="status-dot status-dot--record is-live" />
            <span class="tnum">REC ${clockText(n)}</span>
          </div>
        `}
        ${phase === 'saving' && html`
          <div class="record-saving">
            <${ProgressBar} value=${uploads[0] && uploads[0].progress < 1 ? uploads[0].progress : null} label="Saving recording" />
            <span>${uploads.length ? 'Uploading…' : 'Adding to the timeline…'}</span>
          </div>
        `}
      </div>

      ${!support.recorder && html`
        <div class="dialog-callout dialog-callout--warning"><${Icon} name="warning" size="sm" />
          <span>This browser cannot record (no MediaRecorder). Use a recent Chrome, Edge or Firefox.</span></div>`}
      ${error && html`<div class="dialog-callout dialog-callout--danger" role="alert"><${Icon} name="error" size="sm" /><span>${error}</span></div>`}
      ${phase === 'failed' && html`
        <p class="dialog-hint">The recording is kept until you discard it. Retry, or download the files and import them later.</p>
        <${DownloadLinks} files=${recorded.files} />
      `}

      ${!busy && html`
        <div class="source-list">
          <${SourceCard} icon="monitor" title="Screen" on=${sources.screen} disabled=${!support.screen} onChange=${set('screen')}
            detail=${support.screen ? 'Screen, window or tab — with its audio when the browser offers it' : 'Not supported in this browser'} />
          <${SourceCard} icon="camera" title="Camera" on=${sources.camera} disabled=${!support.devices} onChange=${set('camera')}
            detail=${sources.screen ? 'Placed bottom-right over the screen' : 'Full frame'} />
          <${SourceCard} icon=${sources.mic ? 'mic' : 'mic-off'} title="Microphone" on=${sources.mic} disabled=${!support.devices}
            onChange=${set('mic')} detail="Recorded as its own audio clip" />
        </div>
        <div class="record-options">
          <label class="record-option-label" for="rec-countdown">Countdown</label>
          <${Select} id="rec-countdown" value=${countdown} onChange=${setCountdown} options=${[
            { value: '0', label: 'Off' }, { value: '3', label: '3 seconds' }, { value: '5', label: '5 seconds' },
          ]} />
        </div>
      `}
    </${Dialog}>
  `;
}
