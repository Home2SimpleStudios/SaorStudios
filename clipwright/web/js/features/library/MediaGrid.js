// Media tab: the project's assets as draggable cards, search + type filter,
// import (button, drop zone, OS drops are handled by the shell), uploads in progress.
import { html, useEffect, useState } from '../../lib/html.js';
import {
  Button, Dialog, EmptyState, Icon, ProgressBar, SegmentedControl, TextField, openContextMenu, toast,
} from '../../ui/index.js';
import { command, getJson, thumbnailUrl, waveformUrl } from '../../core/api.js';
import { shortDuration } from '../../core/format.js';
import { useStore } from '../../core/hooks.js';
import { importFiles } from '../../core/uploads.js';
import { setLocal } from '../../core/store.js';
import { addAtPlayhead, dragSource } from './drag.js';
import { assetMeta, bucketPeaks, filterAssets, proxyJob, usageCounts } from './presets.js';

const TYPE_ICON = { video: 'video', audio: 'audio', image: 'image' };

/** Upload files and report the outcome as a toast. */
export async function importAndReport(files) {
  try {
    const { assets } = await importFiles(files);
    if (assets.length) toast(`Imported ${assets.length === 1 ? assets[0].name : `${assets.length} files`}`, { kind: 'success' });
  } catch (err) {
    toast(err.message, { kind: 'error' });
  }
}

/** Open the OS file picker and import what the user picks. */
export function pickAndImport() {
  const input = document.createElement('input');
  input.type = 'file';
  input.multiple = true;
  input.accept = 'video/*,audio/*,image/*';
  input.onchange = () => importAndReport(input.files);
  input.click();
}

// Waveform peaks per asset, fetched once per page load.
const waveCache = new Map();

function MiniWave({ asset }) {
  const [bars, setBars] = useState(() => waveCache.get(asset.id) ?? null);
  useEffect(() => {
    if (bars || !asset.duration) return;
    const pps = Math.min(100, Math.max(1, Math.ceil(40 / asset.duration)));
    getJson(waveformUrl(asset.id, { peaksPerSecond: pps }))
      .then(({ peaks }) => { const b = bucketPeaks(peaks, 40); waveCache.set(asset.id, b); setBars(b); })
      .catch(() => { /* no waveform (e.g. no audio stream): the type icon is enough */ });
  }, [asset.id]);
  if (!bars) return html`<span class="asset-thumb-icon"><${Icon} name="audio" size="lg" /></span>`;
  const d = bars.map((v, i) => `M${i * 4 + 2} ${45 - Math.max(0.04, v) * 40}V${45 + Math.max(0.04, v) * 40}`).join('');
  return html`<svg class="asset-wave" viewBox="0 0 160 90" preserveAspectRatio="none" aria-hidden="true"><path d=${d} /></svg>`;
}

function Thumb({ asset }) {
  const [failed, setFailed] = useState(false);
  if (asset.kind === 'audio') return html`<${MiniWave} asset=${asset} />`;
  if (failed) return html`<span class="asset-thumb-icon"><${Icon} name=${TYPE_ICON[asset.kind]} size="lg" /></span>`;
  return html`<img class="asset-thumb-img" src=${thumbnailUrl(asset.id, { height: 180 })} alt="" loading="lazy"
    draggable="false" onError=${() => setFailed(true)} />`;
}

function AssetName({ asset, renaming, onDone }) {
  const [value, setValue] = useState(asset.name);
  if (!renaming) return html`<span class="asset-name" title=${asset.name}>${asset.name}</span>`;
  const commit = async () => {
    onDone();
    const name = value.trim();
    if (!name || name === asset.name) return;
    try { await command('rename_asset', { assetId: asset.id, name }); } catch (err) { toast(err.message, { kind: 'error' }); }
  };
  return html`
    <input class="asset-rename" value=${value} aria-label="Asset name" maxlength="200" ref=${(el) => el?.focus()}
      onInput=${(e) => setValue(e.currentTarget.value)} onBlur=${commit}
      onClick=${(e) => e.stopPropagation()}
      onKeyDown=${(e) => {
        e.stopPropagation();
        if (e.key === 'Enter') e.currentTarget.blur();
        if (e.key === 'Escape') { setValue(asset.name); onDone(); }
      }} />
  `;
}

function AssetCard({ asset, used, job, selected, onSelect, onRemove }) {
  const [renaming, setRenaming] = useState(false);
  const add = () => addAtPlayhead({ kind: 'asset', assetId: asset.id });
  const menu = [
    { label: 'Add to timeline at playhead', icon: 'plus', shortcut: 'Enter', onSelect: add },
    { label: 'Rename', icon: 'pencil', shortcut: 'F2', onSelect: () => setRenaming(true) },
    { separator: true },
    { label: 'Remove from project', icon: 'trash', danger: true, onSelect: onRemove },
  ];
  const processing = job != null;
  return html`
    <div class=${`asset-card asset-card--${asset.kind} ${selected ? 'is-selected' : ''} ${processing ? 'is-processing' : ''}`}
      role="button" tabindex="0" aria-pressed=${selected ? 'true' : 'false'}
      aria-label=${`${asset.kind} ${asset.name}. Enter adds it at the playhead`}
      ...${dragSource({ kind: 'asset', assetId: asset.id })}
      onClick=${onSelect}
      onDblClick=${add}
      onKeyDown=${(e) => {
        if (e.target !== e.currentTarget) return;
        if (e.key === 'Enter') { e.preventDefault(); add(); }
        if (e.key === 'F2') { e.preventDefault(); setRenaming(true); }
      }}
      onContextMenu=${(e) => { onSelect(); openContextMenu(e, menu); }}
    >
      <div class="asset-thumb">
        <${Thumb} asset=${asset} />
        <span class="asset-type" aria-hidden="true"><${Icon} name=${TYPE_ICON[asset.kind]} size="sm" /></span>
        ${asset.duration != null && !processing && html`<span class="asset-duration tnum">${shortDuration(asset.duration)}</span>`}
        ${used > 0 && html`<span class="asset-used" data-tooltip=${`Used by ${used} clip${used === 1 ? '' : 's'}`} />`}
        ${processing && html`
          <div class="asset-processing" data-tooltip="Making a browser-playable preview copy">
            <${ProgressBar} value=${job.status === 'running' ? job.progress ?? null : null} size="sm" label="Processing" />
          </div>
        `}
      </div>
      <div class="asset-info">
        <${AssetName} asset=${asset} renaming=${renaming} onDone=${() => setRenaming(false)} />
        <span class="asset-meta tnum">${used > 0 ? `${assetMeta(asset)} · used ${used}×` : assetMeta(asset)}</span>
      </div>
    </div>
  `;
}

/** Remove an asset; if clips use it, ask before removing them too. */
function useRemoveAsset() {
  const [confirm, setConfirm] = useState(null); // { asset, clipCount }
  const remove = async (asset, removeClips = false) => {
    try {
      await command('remove_asset', { assetId: asset.id, removeClips });
      setConfirm(null);
      toast(`Removed ${asset.name}`, { action: { label: 'Undo', onClick: () => command('undo').catch(() => {}) } });
    } catch (err) {
      if (err.code === 'conflict' && !removeClips) setConfirm({ asset });
      else { setConfirm(null); toast(err.message, { kind: 'error' }); }
    }
  };
  return { confirm, remove, cancel: () => setConfirm(null) };
}

function RemoveDialog({ asset, used, onConfirm, onCancel }) {
  return html`
    <${Dialog} open title="Remove media in use?" icon="trash" size="sm" onClose=${onCancel}
      footer=${html`
        <${Button} variant="ghost" onClick=${onCancel}>Cancel</${Button}>
        <${Button} variant="danger" onClick=${onConfirm}>Remove media and clips</${Button}>
      `}>
      <p>“${asset.name}” is used by ${used || 'some'} clip${used === 1 ? '' : 's'} on the timeline.
        Removing it also removes ${used === 1 ? 'that clip' : 'those clips'}. You can undo this.</p>
    </${Dialog}>
  `;
}

export function MediaGrid() {
  const assets = useStore((s) => s.project?.assets ?? []);
  const tracks = useStore((s) => s.project?.tracks);
  const jobs = useStore((s) => s.jobs);
  const uploads = useStore((s) => s.uploads);
  const fileDragOver = useStore((s) => s.fileDragOver);
  const [query, setQuery] = useState('');
  const [kind, setKind] = useState('all');
  const [selected, setSelected] = useState(null);
  const removal = useRemoveAsset();

  const used = usageCounts({ tracks });
  const list = filterAssets(assets, query, kind);

  const uploading = uploads.map((u) => html`
    <div key=${`u${u.id}`} class="media-upload">
      <${ProgressBar} value=${u.progress < 1 ? u.progress : null} size="sm" label=${`Uploading ${u.label}`} />
      <span class="media-upload-label">${u.progress < 1 ? 'Uploading' : 'Importing'} ${u.label}…</span>
    </div>
  `);

  if (!assets.length) {
    return html`
      <div class="media">
        ${uploading}
        <div class=${`media-empty ${fileDragOver ? 'is-drag-over' : ''}`}>
          <${EmptyState} icon="clapperboard" title="No media yet"
            description="Import video, audio or images — or drop files anywhere in the window. You can also record your screen."
            action=${html`
              <div class="media-empty-actions">
                <${Button} variant="primary" icon="upload" onClick=${pickAndImport}>Import media</${Button}>
                <${Button} variant="secondary" icon="record" onClick=${() => setLocal({ dialog: 'record' })}>Record</${Button}>
              </div>
            `} />
        </div>
      </div>
    `;
  }

  return html`
    <div class="media">
      <div class="media-filters">
        <${TextField} icon="search" placeholder="Search media" value=${query} onInput=${setQuery} aria-label="Search media" />
        <${SegmentedControl} aria-label="Filter by type" block value=${kind} onChange=${setKind} options=${[
          { value: 'all', label: 'All' },
          { value: 'video', icon: 'video', ariaLabel: 'Video' },
          { value: 'audio', icon: 'audio', ariaLabel: 'Audio' },
          { value: 'image', icon: 'image', ariaLabel: 'Images' },
        ]} />
      </div>
      ${uploading}
      ${!list.length && html`<p class="library-hint">No media matches “${query}”.</p>`}
      <div class="media-grid">
        ${list.map((a) => html`
          <${AssetCard} key=${a.id} asset=${a} used=${used[a.id] ?? 0} job=${proxyJob(jobs, a.id)}
            selected=${selected === a.id} onSelect=${() => setSelected(a.id)} onRemove=${() => removal.remove(a)} />
        `)}
        <button type="button" class=${`drop-zone ${fileDragOver ? 'is-drag-over' : ''}`} onClick=${pickAndImport}>
          <${Icon} name="upload" />
          <span class="drop-zone-title">Import media</span>
          <span class="drop-zone-hint">or drop files here</span>
        </button>
      </div>
      ${removal.confirm && html`
        <${RemoveDialog} asset=${removal.confirm.asset} used=${used[removal.confirm.asset.id] ?? 0}
          onConfirm=${() => removal.remove(removal.confirm.asset, true)} onCancel=${removal.cancel} />
      `}
    </div>
  `;
}
