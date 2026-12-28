import { useState } from 'react';
import type { Api } from './api';
import type { Episode, Inspection, Metadata } from './types';
import { MatroskaMetadata } from './MatroskaMetadata';
import { basename, episodeLabel } from './types';

export function MetadataWorkspace({ api, inspection, metadata, title, year, network, onTitle, onYear, onMetadata }: {
  api: Api;
  inspection: Inspection;
  metadata: Metadata | null;
  title: string;
  year: string;
  network: boolean;
  onTitle: (title: string) => void;
  onYear: (year: string) => void;
  onMetadata: (metadata: Metadata) => void;
}) {
  const [bulk, setBulk] = useState('');
  const [separator, setSeparator] = useState('');
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const [query, setQuery] = useState('');
  const [shows, setShows] = useState<Metadata['title'][]>([]);
  const [lookup, setLookup] = useState('');
  const [pending, setPending] = useState<Metadata | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [movieSource, setMovieSource] = useState('');
  const [episodeDetails, setEpisodeDetails] = useState('');
  const series = inspection.session.kind === 'series';
  const episodes = inspection.matches.groups.flatMap(group => group.episode ? [group.episode] : []);
  const episodeMetadata = metadata?.episodes ?? [];
  const current = { ...metadata, title: { ...metadata?.title, title, year: year ? Number(year) : null } };
  const movieAssets = series ? [] : inspection.matches.groups[0]?.assets ?? [];
  const movieAsset = movieAssets.find(item => item.source.path === movieSource)
    ?? movieAssets.find(item => item.source.path === inspection.matches.groups[0]?.primary_path) ?? movieAssets[0];
  const detailEpisode = episodes.find(episode => episodeLabel(episode) === episodeDetails);
  const detailEntry = episodeMetadata.find(item => episodeLabel(item.episode) === episodeDetails);

  function toggle(episode: Episode) {
    const key = episodeLabel(episode);
    setChecked(previous => {
      const next = new Set(previous);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  function updateEpisodes(changes: NonNullable<Metadata['episodes']>) {
    const edited = new Map(episodeMetadata.map(item => [episodeLabel(item.episode), item]));
    for (const entry of changes) edited.set(episodeLabel(entry.episode), entry);
    onMetadata({ ...current, episodes: [...edited.values()] });
  }

  function applyBulk() {
    setError('');
    const target = checked.size ? episodes.filter(episode => checked.has(episodeLabel(episode))) : episodes;
    const titles = bulk.trim().split(separator || /\r?\n/).map(item => item.trim());
    if (titles.length !== target.length || titles.some(value => !value)) {
      setError(`Enter ${target.length} nonblank ${target.length === 1 ? 'title' : 'titles'} for the chosen episodes.`);
      return;
    }
    updateEpisodes(target.map((episode, index) => ({ ...episodeMetadata.find(item => episodeLabel(item.episode) === episodeLabel(episode)),
      episode, title: titles[index] })));
  }

  async function tvmaze(action: () => Promise<void>) {
    setLoading(true);
    setError('');
    try { await action(); }
    catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setLoading(false); }
  }

  function useMovieSource() {
    if (!movieAsset) return;
    const tags = Object.fromEntries(movieAsset.format_tags ?? []);
    const release = (tags.DATE_RELEASED ?? tags.DATE ?? '').match(/^\d{4}/)?.[0];
    const sourceTitle = movieAsset.title ?? title;
    const imported = Object.entries(tags).filter(([tag, value]) => /^[A-Z][A-Z0-9_]{0,79}$/.test(tag)
      && !['TITLE', 'ENCODER', 'MUXING_APP', 'WRITING_APP'].includes(tag) && value.length <= 16000);
    const merged = new Map((current.title.extra_tags ?? []).map(tag => [tag.name, tag.value]));
    for (const [tag, value] of imported) merged.set(tag, value);
    onTitle(sourceTitle);
    if (release) onYear(release);
    onMetadata({ ...current, title: { ...current.title, title: sourceTitle, year: release ? Number(release) : current.title.year,
      container_title: movieAsset.title ?? null, synopsis: tags.SUMMARY ?? tags.DESCRIPTION ?? current.title.synopsis,
      extra_tags: [...merged].map(([name, value]) => ({ name, value })),
      remove_tags: (current.title.remove_tags ?? []).filter(tag => !merged.has(tag)),
    } });
  }


  return <>
    <section className="panel" aria-labelledby="metadata-title">
      <div className="panel-head"><h2 id="metadata-title">{series ? 'Series metadata' : 'Movie metadata'}</h2></div>
      <div className="form">
        <div className="columns">
          <label className="field">Title<input value={title} onChange={event => onTitle(event.target.value)} /></label>
          <label className="field">Release year<input type="number" min={1800} max={9999} value={year} onChange={event => onYear(event.target.value)} /></label>
        </div>
        <label className="field">Description<textarea rows={2} value={current.title.synopsis ?? ''}
          onChange={event => onMetadata({ ...current, title: { ...current.title, synopsis: event.target.value || null } })} /></label>
        {!!movieAssets.length && <div className="inline-form">
          <label className="field">Existing metadata source<select value={movieAsset?.source.path ?? ''}
            onChange={event => setMovieSource(event.target.value)}>
            {movieAssets.map(asset => <option key={asset.source.path} value={asset.source.path}>{basename(asset.source.path)}</option>)}
          </select></label>
          <button type="button" onClick={useMovieSource}>Use existing media metadata</button>
        </div>}
        <MatroskaMetadata scope="Session" value={current.title}
          onChange={value => onMetadata({ ...current, title: { ...current.title, ...value } })} />
      </div>
    </section>
    {series && <section className="panel" aria-labelledby="episode-metadata-title">
      <div className="panel-head"><h2 id="episode-metadata-title">Episode metadata</h2></div>
      {network && <div className="form">
        <div className="inline-form">
          <label className="field">Search TVmaze<input value={query} onChange={event => setQuery(event.target.value)} /></label>
          <button type="button" disabled={!query.trim() || loading} onClick={() => tvmaze(async () => {
            const parameters = new URLSearchParams({ q: query, allow_network: 'true' });
            setShows(await api.request<Metadata['title'][]>(`/api/metadata/search?${parameters}`));
            setLookup('');
            setPending(null);
          })}>Search</button>
          <label className="field">TVmaze show<select value={lookup} onChange={event => setLookup(event.target.value)}>
            <option value="">Choose a show</option>{shows.filter(show => show.tvmaze_id).map(show => <option key={show.tvmaze_id} value={String(show.tvmaze_id)}>
              {show.title}{show.year && ` (${show.year})`}
            </option>)}
          </select></label>
          <button type="button" disabled={!lookup || loading} onClick={() => tvmaze(async () => {
            setPending(await api.request<Metadata>('/api/metadata/resolve', { session_id: inspection.session.id, show_id: Number(lookup), allow_network: true }));
          })}>Preview retrieved metadata</button>
        </div>
        {pending && <div className="form">
          <p>{pending.title.title} · {pending.episodes?.length ?? 0} episode titles</p>
          <ul>{pending.episodes?.map(item => <li key={episodeLabel(item.episode)}>{episodeLabel(item.episode)} {item.title}</li>)}</ul>
          <button type="button" onClick={() => {
            onTitle(pending.title.title);
            onYear(pending.title.year?.toString() ?? '');
            onMetadata(pending);
            setPending(null);
          }}>Apply retrieved metadata</button>
        </div>}
      </div>}
      <div className="table-wrap"><table aria-label="Episode metadata">
        <thead><tr><th>Bulk</th><th>Episode</th><th>Title</th><th>Release date</th></tr></thead>
        <tbody>{episodes.map(episode => {
          const key = episodeLabel(episode);
          const entry = episodeMetadata.find(item => episodeLabel(item.episode) === key);
          return <tr key={key}>
            <td><input type="checkbox" aria-label={`Select ${key} for bulk metadata`} checked={checked.has(key)} onChange={() => toggle(episode)} /></td>
            <td>{key}</td>
            <td><input aria-label={`${key} title`} value={entry?.title ?? ''} onChange={event => updateEpisodes([
              { ...entry, episode, title: event.target.value || key },
            ])} /></td>
            <td><input type="date" aria-label={`${key} release date`} value={entry?.airdate ?? ''} onChange={event => updateEpisodes([
              { ...entry, episode, title: entry?.title ?? key, airdate: event.target.value || null },
            ])} /></td>
          </tr>;
        })}</tbody>
      </table></div>
      <div className="form">
        <label className="field">Edit episode tags and container title
          <select aria-label="Edit episode tags and container title" value={episodeDetails} onChange={event => setEpisodeDetails(event.target.value)}>
            <option value="">Choose an episode</option>
            {episodes.map(episode => <option key={episodeLabel(episode)}>{episodeLabel(episode)}</option>)}
          </select>
        </label>
        {detailEpisode && <div className="form">
          <label className="field">{episodeDetails} description
            <textarea rows={2} value={detailEntry?.synopsis ?? ''} onChange={event => updateEpisodes([
              { ...detailEntry, episode: detailEpisode, title: detailEntry?.title ?? episodeDetails,
                synopsis: event.target.value || null },
            ])} />
          </label>
          <MatroskaMetadata key={episodeDetails} scope={episodeDetails} value={detailEntry ?? {}}
            onChange={value => updateEpisodes([
              { ...detailEntry, ...value, episode: detailEpisode, title: detailEntry?.title ?? episodeDetails },
            ])} />
        </div>}
        <label className="field">Bulk episode titles<textarea rows={3} value={bulk} onChange={event => setBulk(event.target.value)} /></label>
        <label className="field">Bulk title separator<input value={separator} onChange={event => setSeparator(event.target.value)} placeholder="One title per line" /></label>
        <button type="button" disabled={!bulk.trim() || episodes.length === 0} onClick={applyBulk}>Apply episode titles</button>
      </div>
    </section>}
    {error && <p className="error" role="alert">{error}</p>}
  </>;
}
