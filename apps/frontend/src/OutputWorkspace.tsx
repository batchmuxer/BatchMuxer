import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import type { Api } from './api';
import type { Episode, OutputNaming } from './types';
import { episodeLabel } from './types';

type OutputRow = { episode: Episode | null; title: string; path: string; issues: string[] };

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
  const [preview, setPreview] = useState<{ request: string; rows: OutputRow[]; error?: string } | null>(null);
  useEffect(() => {
    if (!request) return;
    let active = true;
    const delay = window.setTimeout(() => {
      api.request<OutputRow[]>('/api/output-preview', JSON.parse(request)).then(rows => {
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
      <div className="row-actions" aria-label="Output layout presets">
        <button type="button" onClick={() => onChange(pattern, { ...naming, directory_pattern: null })}>Flat layout</button>
        {series && <button type="button" onClick={() => onChange(pattern, { ...naming, directory_pattern: '{show}/Season {season:02}' })}>Show and season folders</button>}
      </div>
      <label className="field">Filename format
        <input value={pattern} onChange={event => onChange(event.target.value, naming)}
          placeholder={series ? '{series} - {episode_label}' : '{title}{year_suffix}'} />
        <small>{'{show} {title} {episode_title} {season:02} {episode:02} {resolution} {videoCodec} {audioCodec}'}</small>
      </label>
      <div className="columns">
        <label className="field">Directory format
          <input value={naming.directory_pattern ?? ''} onChange={event => onChange(pattern, { ...naming, directory_pattern: event.target.value || null })}
            placeholder={series ? '{show}/Season {season:02}' : '{title}'} />
        </label>
        <label className="field">Title separator
          <select value={naming.separator ?? ''} onChange={event => onChange(pattern, { ...naming, separator: (event.target.value || null) as OutputNaming['separator'] })}>
            <option value="">Preserve spaces</option><option value=".">Period</option><option value="_">Underscore</option>
            <option value="-">Hyphen</option><option value=" ">Single space</option>
          </select>
        </label>
      </div>
      {children}
      {current?.error && <p className="error" role="alert">{current.error}</p>}
      {request && !current && <p role="status">Updating output preview…</p>}
      {!request && <p className="muted">Choose a destination and resolve batch selection in Multiplexer.</p>}
      {!!rows.length && <div className="table-wrap"><table aria-label="Output filenames">
        <thead><tr><th>{series ? 'Episode' : 'Movie'}</th><th>Output path</th><th>Validation</th></tr></thead>
        <tbody>{rows.map(row => <tr key={`${episodeLabel(row.episode)}-${row.path}`}>
          <td>{row.episode ? episodeLabel(row.episode) : row.title}</td><td title={row.path}>{row.path}</td>
          <td>{row.issues.length ? row.issues.join('. ') : 'Ready'}</td>
        </tr>)}</tbody>
      </table></div>}
      <div className="row-actions">
        <button type="button" onClick={onMetadata}>Edit metadata</button>
        <button className="primary" disabled={busy || blocked}>Generate reviewable plan</button>
      </div>
    </form>
  </section>;
}
