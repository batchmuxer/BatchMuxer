import { useRef, useState } from 'react';
import type { Api } from './api';
import type { MetadataDraft } from './MetadataEditWorkspace';
import { tvmazeTags } from './MetadataWorkspace';
import type { TVmazeTag } from './MetadataWorkspace';
import { basename, episodeLabel } from './types';
import type { Episode, Metadata } from './types';

function readEpisode(value: string): Episode | null {
  const match = /^s(\d{1,4})e(\d{1,4})$/i.exec(value.trim());
  return match && Number(match[2]) > 0 ? { season: Number(match[1]), episode: Number(match[2]) } : null;
}

export function TVmazeFileImport({ api, files, onApply }: {
  api: Api; files: MetadataDraft[]; onApply: (files: MetadataDraft[]) => void;
}) {
  const latestFiles = useRef(files);
  latestFiles.current = files;
  const [query, setQuery] = useState('');
  const [showId, setShowId] = useState('');
  const [shows, setShows] = useState<Metadata['title'][]>([]);
  const [retrieved, setRetrieved] = useState<Metadata | null>(null);
  const [selectedTags, setSelectedTags] = useState<TVmazeTag[]>([]);
  const [tagNames, setTagNames] = useState<Partial<Record<TVmazeTag, string>>>({});
  const [containerTitle, setContainerTitle] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const selected = files.filter(file => file.selected);
  const keys = new Map(selected.flatMap(file => {
    const key = readEpisode(file.episode);
    return key ? [[episodeLabel(key), key] as const] : [];
  }));
  const results = new Map((retrieved?.episodes ?? []).map(episode => [episodeLabel(episode.episode), episode]));
  const matched = [...keys].filter(([key]) => results.has(key));

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError('');
    setMessage('');
    try {
      await action();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }

  function moveTag(index: number, direction: number) {
    setSelectedTags(previous => {
      const next = [...previous];
      [next[index], next[index + direction]] = [next[index + direction], next[index]];
      return next;
    });
  }

  return <details className="tvmaze-lookup">
    <summary>TVmaze batch metadata</summary>
    <div className="form">
      <div className="row-actions">
        <label className="field">Search TVmaze<input value={query} onChange={event => setQuery(event.target.value)} /></label>
        <button type="button" disabled={busy || !query.trim()} onClick={() => void run(async () => {
          const parameters = new URLSearchParams({ q: query.trim(), allow_network: 'true' });
          setShows(await api.request<Metadata['title'][]>(`/api/metadata/search?${parameters}`));
        })}>Search</button>
        <label className="field">Show search results<select value={shows.some(show => String(show.tvmaze_id) === showId) ? showId : ''}
          onChange={event => { setShowId(event.target.value); setRetrieved(null); }}>
          <option value="">Choose a series</option>
          {shows.map(show => <option key={show.tvmaze_id} value={show.tvmaze_id ?? ''}>{show.title}{show.year ? ` (${show.year})` : ''}</option>)}
        </select></label>
        <label className="field">TVmaze show ID<input inputMode="numeric" value={showId}
          onChange={event => { setShowId(event.target.value); setRetrieved(null); }} /></label>
        <button type="button" disabled={busy || !/^[1-9]\d{0,9}$/.test(showId) || !keys.size} onClick={() => void run(async () => {
          setRetrieved(await api.request<Metadata>('/api/metadata/resolve-files', {
            show_id: Number(showId), episodes: [...keys.values()], allow_network: true,
          }));
        })}>Fetch episode details</button>
      </div>
      {!keys.size && <p className="muted">Assign an episode number to at least one selected file.</p>}
      {retrieved && <>
        <strong>{retrieved.title.title}</strong>
        <div className="table-wrap"><table aria-label="TVmaze match preview">
          <thead><tr><th>Source file</th><th>Episode</th><th>Title</th><th>Released</th><th>Rating</th><th>Description</th></tr></thead>
          <tbody>{selected.map(file => {
            const key = readEpisode(file.episode);
            const label = key && episodeLabel(key);
            const match = label ? results.get(label) : null;
            return <tr key={file.source.path}>
              <td>{basename(file.source.path)}</td><td>{label || 'Unassigned'}</td><td>{match?.title || 'No match'}</td>
              <td>{match?.airdate || '—'}</td><td>{match?.rating ?? '—'}</td><td>{match?.synopsis || '—'}</td>
            </tr>;
          })}</tbody>
        </table></div>
        <label className="check-row"><input type="checkbox" checked={containerTitle}
          onChange={event => setContainerTitle(event.target.checked)} /> Set the container title to the episode title</label>
        <fieldset className="tvmaze-tags"><legend>Global tags to update</legend>
          {(Object.keys(tvmazeTags) as TVmazeTag[]).map(field => <label className="check-row" key={field}>
            <input type="checkbox" checked={selectedTags.includes(field)} onChange={event => setSelectedTags(previous =>
              event.target.checked ? [...previous, field] : previous.filter(tag => tag !== field))} />{tvmazeTags[field]}
          </label>)}
        </fieldset>
        {!!selectedTags.length && <ol className="tvmaze-tag-order">
          {selectedTags.map((field, index) => <li key={field}><code>{field}</code>
            <input aria-label={`Tag name for ${tvmazeTags[field]}`} placeholder={field} maxLength={80}
              value={tagNames[field] ?? ''} onChange={event => setTagNames({ ...tagNames, [field]: event.target.value })} />
            <button type="button" aria-label={`Move ${tvmazeTags[field]} up`} disabled={!index} onClick={() => moveTag(index, -1)}>↑</button>
            <button type="button" aria-label={`Move ${tvmazeTags[field]} down`} disabled={index === selectedTags.length - 1} onClick={() => moveTag(index, 1)}>↓</button>
          </li>)}
        </ol>}
        <div className="row-actions"><button type="button" disabled={busy || !matched.length || (!containerTitle && !selectedTags.length)}
          onClick={() => void run(async () => {
            const imported = await api.request<Metadata>('/api/metadata/apply-tvmaze', {
              current: { title: retrieved.title }, retrieved, options: {
                episodes: matched.map(([, episode]) => episode), reference_titles: containerTitle,
                tags: selectedTags, tag_names: Object.fromEntries(selectedTags.flatMap(tag => {
                  const name = tagNames[tag]?.trim();
                  return name ? [[tag, name]] : [];
                })),
              },
            });
            const byEpisode = new Map((imported.episodes ?? []).map(episode => [episodeLabel(episode.episode), episode]));
            let changed = 0;
            const edits = latestFiles.current.map(file => {
              const episode = readEpisode(file.episode);
              const match = episode && byEpisode.get(episodeLabel(episode));
              if (!file.selected || !match) return file;
              const tags = match.extra_tags ?? [];
              const title = containerTitle ? match.title ?? file.title : file.title;
              if (!tags.length && title === file.title) return file;
              const replaced = new Set(tags.map(tag => tag.name));
              changed++;
              return { ...file, title,
                tags_mode: tags.length ? file.tags_mode === 'replace' || file.tags_mode === 'remove' ? 'replace' as const : 'merge' as const : file.tags_mode,
                tags: tags.length ? [...file.tags.filter(tag => !replaced.has(tag.name)), ...tags] : file.tags };
            });
            onApply(edits);
            setMessage(`${changed} ${changed === 1 ? 'file updated' : 'files updated'}. Review the changes before queueing.`);
          })}>Apply TVmaze metadata to selected files</button></div>
      </>}
      {error && <p className="error" role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}
    </div>
  </details>;
}
