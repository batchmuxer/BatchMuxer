import { useState } from 'react';
import { basename } from './types';
import type { Api } from './api';
import type { FileMetadataChanges, MetadataSource, MetadataTagMode, MetadataTrackChange } from './types';
import { TVmazeFileImport } from './TVmazeFileImport';

export type MetadataDraft = FileMetadataChanges & { media: MetadataSource; selected: boolean; episode: string };

export function MetadataEditWorkspace({ api, files, single, series, network, destination, busy, onChange, onReview, onSources }: {
  api: Api;
  files: MetadataDraft[];
  single: boolean;
  series: boolean;
  network: boolean;
  destination: string;
  busy: boolean;
  onChange: (files: MetadataDraft[]) => void;
  onReview: () => void;
  onSources: () => void;
}) {
  const [focused, setFocused] = useState('');
  const [batchTrackMessage, setBatchTrackMessage] = useState('');
  const file = files.find(item => item.source.path === focused) ?? files.find(item => item.selected) ?? files[0];
  if (!file) return <p className="empty">Inspect Matroska files in Input to edit their metadata. <button onClick={onSources}>Go to Input</button></p>;
  const active = files.filter(item => item.selected);
  const changed = active.filter(item => item.title !== null || item.tags_mode !== 'preserve' || item.tracks.length);
  const invalid = changed.some(item => (item.tags_mode === 'merge' || item.tags_mode === 'replace') &&
    (!item.tags.length || item.tags.some(tag => !/^[A-Z][A-Z0-9_]{0,79}$/.test(tag.name)) ||
     new Set(item.tags.map(tag => tag.name)).size !== item.tags.length));

  function update(patch: Partial<MetadataDraft>) {
    onChange(files.map(item => item === file ? { ...item, ...patch } : item));
  }
  function updateTrack(number: number, patch: Partial<MetadataTrackChange>) {
    const edited = { ...file.tracks.find(track => track.number === number), number, ...patch };
    const remaining = file.tracks.filter(track => track.number !== number);
    update({ tracks: Object.entries(edited).some(([key, value]) => key !== 'number' && value != null) ? [...remaining, edited] : remaining });
  }

  function applyTrackChanges() {
    const sameTrack = (a: MetadataSource['tracks'][number], b: MetadataSource['tracks'][number]) =>
      a.kind === b.kind && a.codec === b.codec && a.language === b.language && a.name === b.name;
    const skipped: string[] = [];
    let applied = 0;
    onChange(files.map(item => {
      if (!item.selected || item === file) return item;
      const tracks = new Map(item.tracks.map(track => [track.number, track]));
      for (const edit of file.tracks) {
        const sourceTrack = file.media.tracks.find(track => track.number === edit.number);
        const candidates = sourceTrack ? item.media.tracks.filter(track => sameTrack(sourceTrack, track)) : [];
        if (!sourceTrack || candidates.length !== 1 || file.media.tracks.filter(track => sameTrack(sourceTrack, track)).length !== 1) {
          skipped.push(`${basename(item.source.path)} #${edit.number}`);
          continue;
        }
        const number = candidates[0].number;
        const changes = Object.fromEntries(Object.entries(edit).filter(([, value]) => value != null));
        tracks.set(number, { ...tracks.get(number), ...changes, number });
        applied++;
      }
      return { ...item, tracks: [...tracks.values()] };
    }));
    setBatchTrackMessage(`${applied} track edits applied.${skipped.length ? ` Review these unmatched or ambiguous tracks: ${skipped.join(', ')}.` : ''}`);
  }

  return <section className="panel">
    <div className="panel-head"><div><h2>MKV metadata editor</h2><p>MKVPropEdit writes metadata to new copies in the destination directory.</p></div>
      <button type="button" onClick={onSources}>Change sources</button></div>
    <div className="table-wrap"><table aria-label="Files for metadata editing">
      <thead><tr><th>Edit</th><th>Source file</th>{series && <th>Episode</th>}<th>Current container title</th><th>Output filename</th></tr></thead>
      <tbody>{files.map(item => <tr key={item.source.path} className={file === item ? 'metadata-active-row' : undefined}>
        <td><input type={single ? 'radio' : 'checkbox'} aria-label={`Edit ${basename(item.source.path)}`} checked={item.selected}
          onChange={() => {
            setFocused(item.source.path);
            onChange(files.map(candidate => ({ ...candidate, selected: single ? candidate === item : candidate === item ? !candidate.selected : candidate.selected })));
          }} /></td>
        <td><button type="button" aria-pressed={file === item} title={item.source.path} onClick={() => setFocused(item.source.path)}>{basename(item.source.path)}</button></td>
        {series && <td><input className="metadata-episode" aria-label={`Episode for ${basename(item.source.path)}`} value={item.episode}
          placeholder="S01E01" onChange={event => onChange(files.map(candidate => candidate === item
            ? { ...candidate, episode: event.target.value } : candidate))} /></td>}
        <td>{item.media.title ?? '—'}</td>
        <td><input aria-label={`Output filename for ${basename(item.source.path)}`} value={item.filename}
          onChange={event => onChange(files.map(candidate => candidate === item ? { ...candidate, filename: event.target.value } : candidate))} /></td>
      </tr>)}</tbody>
    </table></div>
    {series && network && <TVmazeFileImport api={api} files={files} onApply={onChange} />}
    <div className="form">
      <h3 title={file.source.path}>{basename(file.source.path)}</h3>
      <div className="columns metadata-edit-fields">
        <label className="field">Container title
          <select value={file.title === null ? 'preserve' : 'edit'} onChange={event => update({ title: event.target.value === 'preserve' ? null : file.media.title ?? '' })}>
            <option value="preserve">Keep existing title</option><option value="edit">Set or clear title</option>
          </select>
        </label>
        {file.title !== null && <label className="field">New container title<input value={file.title} maxLength={1000}
          placeholder="Leave blank to clear" onChange={event => update({ title: event.target.value })} /></label>}
        <label className="field">Global tags
          <select value={file.tags_mode} onChange={event => update({ tags_mode: event.target.value as MetadataTagMode })}>
            <option value="preserve">Keep existing tags</option><option value="merge">Update named global tags</option>
            <option value="replace">Replace global tags</option><option value="remove">Remove global tags</option>
          </select>
        </label>
      </div>
      {(file.tags_mode === 'merge' || file.tags_mode === 'replace') && <>
        {file.tags.map((tag, index) => <div className="row-actions" key={index}>
          <input aria-label={`Tag name ${index + 1}`} placeholder="TITLE" maxLength={80} value={tag.name} onChange={event =>
            update({ tags: file.tags.map((item, i) => i === index ? { ...item, name: event.target.value.toUpperCase() } : item) })} />
          <input aria-label={`Tag value ${index + 1}`} value={tag.value} onChange={event =>
            update({ tags: file.tags.map((item, i) => i === index ? { ...item, value: event.target.value } : item) })} />
          <button type="button" onClick={() => update({ tags: file.tags.filter((_, i) => i !== index) })}>Remove tag</button>
        </div>)}
        <div className="row-actions"><button type="button" onClick={() => update({ tags: [...file.tags, { name: '', value: '' }] })}>Add tag</button></div>
      </>}
      {!single && active.length > 1 && file.tags_mode !== 'preserve' && <div className="row-actions">
        <button type="button" onClick={() => onChange(files.map(item => item.selected ? { ...item, tags_mode: file.tags_mode, tags: file.tags } : item))}>
          Apply global tag settings to selected files
        </button>
      </div>}
    </div>
    <div className="table-wrap"><table aria-label="Editable track headers">
      <thead><tr><th>Track</th><th>Name</th><th>Language</th><th>Default</th><th>Forced</th></tr></thead>
      <tbody>{file.media.tracks.map(track => {
        const edit = file.tracks.find(item => item.number === track.number);
        return <tr key={track.number}>
          <td>#{track.number} {track.kind} · {track.codec}</td>
          <td><div className="row-actions"><input type="checkbox" aria-label={`Change name of track ${track.number}`}
            checked={edit?.name != null} onChange={event => updateTrack(track.number, { name: event.target.checked ? track.name ?? '' : null })} />
            <input aria-label={`Name for track ${track.number}`} disabled={edit?.name == null}
              value={edit?.name ?? track.name ?? ''} maxLength={1000} onChange={event => updateTrack(track.number, { name: event.target.value })} /></div></td>
          <td><input aria-label={`Language for track ${track.number}`} placeholder={track.language ?? 'BCP 47'}
            value={edit?.language ?? ''} onChange={event => updateTrack(track.number, { language: event.target.value || null })} /></td>
          {(['default', 'forced'] as const).map(flag => <td key={flag}><select aria-label={`${flag} flag for track ${track.number}`}
            value={edit?.[flag] == null ? '' : String(edit[flag])}
            onChange={event => updateTrack(track.number, { [flag]: event.target.value === '' ? null : event.target.value === 'true' })}>
            <option value="">Keep ({track[flag] ? 'yes' : 'no'})</option><option value="true">Yes</option><option value="false">No</option>
          </select></td>)}
        </tr>;
      })}</tbody>
    </table></div>
    {!single && active.some(item => item !== file) && !!file.tracks.length && <div className="row-actions plan-meta">
      <button type="button" onClick={applyTrackChanges}>Apply track header changes to selected files</button>
    </div>}
    {batchTrackMessage && <p className="plan-meta" role="status">{batchTrackMessage}</p>}
    {invalid && <p className="error" role="alert">Choose unique tag names using letters, numbers or underscores, starting with a letter.</p>}
    <div className="row-actions plan-meta">
      <button type="button" className="primary" disabled={busy || !destination.trim() || !changed.length || invalid} onClick={onReview}>Review metadata changes</button>
      <span>{changed.length} {changed.length === 1 ? 'file with edits' : 'files with edits'}</span>
    </div>
  </section>;
}
