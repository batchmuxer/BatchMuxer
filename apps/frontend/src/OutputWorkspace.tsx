import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import type { Api } from './api';
import type { Episode, OutputNaming, Tag } from './types';
import { episodeLabel } from './types';
import { FormatTokens, insertToken } from './FormatTokens';

type OutputRow = { episode: Episode | null; title: string | null; path: string; tags?: Tag[]; issues: string[] };

export function OutputWorkspace({ api, request, series, pattern, naming, busy, onChange, onReview, onMetadata, children }: {
  api: Api;
  request: string | null;
  series: boolean;
  pattern: string;
  naming: OutputNaming;
  busy: boolean;
  onChange: (pattern: string, naming: OutputNaming) => void;
  onReview: (event: FormEvent) => void;
  onMetadata: () => void;
  children: React.ReactNode;
}) {
  const fileInput = useRef<HTMLInputElement>(null);
  const directoryInput = useRef<HTMLInputElement>(null);
  const [formatField, setFormatField] = useState<'filename' | 'directory'>('filename');
  const [preview, setPreview] = useState<{ request: string; rows: OutputRow[]; error?: string } | null>(null);
  useEffect(() => {
    if (!request) return;
    let active = true;
    const delay = window.setTimeout(() => {
      api.request<OutputRow[]>('/api/workspace/output-preview', JSON.parse(request)).then(rows => {
        if (active) setPreview({ request, rows });
      }, reason => {
        if (active) setPreview({ request, rows: [], error: reason instanceof Error ? reason.message : String(reason) });
      });
    }, 250);
    return () => { active = false; window.clearTimeout(delay); };
  }, [api, request]);
  const current = preview?.request === request ? preview : null;
  const rows = current?.rows ?? [];
  const blocked = !rows.length || rows.some(row => row.issues.length > 0);

  return <section className="panel" aria-labelledby="output-configuration-title">
    <div className="panel-head"><h2 id="output-configuration-title">Output configuration</h2></div>
    <form className="form" onSubmit={event => { if (blocked) event.preventDefault(); else onReview(event); }}>
      <div className="output-layout">
        <div className="output-settings">
          <label className="field">Output type
            <select aria-label="Output type" value={naming.mode ?? 'matroska'} onChange={event => onChange(pattern, {
              ...naming, mode: event.target.value as OutputNaming['mode'],
            })}>
              <option value="matroska">Matroska file</option>
              <option value="standalone">Standalone audio and subtitle files</option>
            </select>
            <small>{naming.mode === 'standalone' ? 'One file per selected audio or subtitle track. The selected codec determines the extension.'
              : 'One MKV per movie or episode. Supports any combination of video, audio, and subtitles, plus Matroska metadata and attachments.'}</small>
          </label>
          {naming.mode === 'standalone' && <>
            <label className="field">Extract selected tracks
              <select aria-label="Extract selected tracks" value={naming.standalone_tracks ?? 'both'}
                onChange={event => onChange(pattern, { ...naming, standalone_tracks: event.target.value as OutputNaming['standalone_tracks'] })}>
                <option value="both">Audio and subtitles</option>
                <option value="audio">Audio only</option>
                <option value="subtitle">Subtitles only</option>
              </select>
            </label>
            <p className="muted">Choose Matroska to include container titles, MKV tags, track flags, attachments, or sync settings.</p>
          </>}
          <div className="row-actions" aria-label="Output layout presets">
            <button type="button" onClick={() => onChange(pattern, { ...naming, directory_pattern: null })}>Flat layout</button>
            {series && <button type="button" onClick={() => onChange(pattern, { ...naming, directory_pattern: '{series}/Season {season_number:02}' })}>Show and season folders</button>}
          </div>
          <label className="field">Filename format
            <input ref={fileInput} onFocus={() => setFormatField('filename')} value={pattern} onChange={event => onChange(event.target.value, naming)}
              placeholder={series ? '{series} - {episode_label}' : '{title}{year_suffix}'} />
          </label>
          <div className="columns">
            <label className="field">Directory format
              <input ref={directoryInput} onFocus={() => setFormatField('directory')} aria-label="Directory format" value={naming.directory_pattern ?? ''} onChange={event => onChange(pattern, { ...naming, directory_pattern: event.target.value || null })}
                placeholder={series ? '{series}/Season {season_number:02}' : '{title}'} />
            </label>
            <label className="field">Title separator
              <select value={naming.separator ?? ''} onChange={event => onChange(pattern, { ...naming, separator: (event.target.value || null) as OutputNaming['separator'] })}>
                <option value="">Preserve spaces</option><option value=".">Period</option><option value="_">Underscore</option>
                <option value="-">Hyphen</option><option value=" ">Single space</option>
              </select>
            </label>
          </div>
          <div className="format-control">
            <small>Insert into {formatField === 'filename' ? 'filename' : 'directory'} format</small>
            <FormatTokens series={series} onInsert={token => {
              if (formatField === 'directory')
                insertToken(naming.directory_pattern ?? '', token, directoryInput.current, directory_pattern =>
                  onChange(pattern, { ...naming, directory_pattern }));
              else insertToken(pattern, token, fileInput.current, value => onChange(value, naming));
            }} />
          </div>
          {naming.mode !== 'standalone' && children}
        </div>
        <section className="output-preview" aria-labelledby="output-preview-heading">
          <h3 id="output-preview-heading">Output preview</h3>
          {current?.error && <p className="error" role="alert">{current.error}</p>}
          {request && !current && <p role="status">Updating output preview…</p>}
          {!request && <p className="muted">Select tracks in Multiplexer and choose a destination to preview output names.</p>}
          {!!rows.length && <div className="table-wrap"><table aria-label="Output filenames">
            <thead><tr><th>{series ? 'Episode' : 'Movie'}</th><th>Output path</th>{naming.mode !== 'standalone' && <th>MKV metadata</th>}<th>Validation</th></tr></thead>
            <tbody>{rows.map(row => <tr key={`${episodeLabel(row.episode)}-${row.path}`}>
              <td>{row.episode ? episodeLabel(row.episode) : 'Movie'}</td><td title={row.path}>{row.path}</td>
              {naming.mode !== 'standalone' && <td>{row.title || 'Empty title'}<small>{row.tags?.length || 0} tags</small></td>}
              <td>{row.issues.length ? row.issues.join('. ') : 'Ready'}</td>
            </tr>)}</tbody>
          </table></div>}
        </section>
      </div>
      <div className="row-actions">
        <button type="button" onClick={onMetadata}>Edit metadata</button>
        <button className="primary" disabled={busy || blocked}>Review outputs</button>
      </div>
    </form>
  </section>;
}
