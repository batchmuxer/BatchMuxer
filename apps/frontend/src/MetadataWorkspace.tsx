import { useState } from 'react';
import type { Api } from './api';
import type { Asset, Episode, Inspection, Metadata, Tag } from './types';
import { MatroskaMetadata } from './MatroskaMetadata';
import { basename, episodeLabel } from './types';

const tvmazeTags = {
  EPISODE_TITLE: 'Episode title', PART_NUMBER: 'Episode number', SEASON_NUMBER: 'Season number',
  SERIES_TITLE: 'Series title', DATE_RELEASED: 'Air date', SUMMARY: 'Description',
  TVMAZE_ID: 'TVmaze episode ID', TVMAZE_SERIES_ID: 'TVmaze series ID',
};
type TVmazeTag = keyof typeof tvmazeTags;

function toggleValue<T>(values: Set<T>, item: T) {
  const next = new Set(values);
  if (next.has(item)) next.delete(item);
  else next.add(item);
  return next;
}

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
  const [tvmazeEpisodes, setTvmazeEpisodes] = useState(new Set<string>());
  const [tvmazeSelectedTags, setTvmazeSelectedTags] = useState(new Set<TVmazeTag>());
  const [tvmazeReferences, setTvmazeReferences] = useState(true);
  const [tvmazeSeriesTitle, setTvmazeSeriesTitle] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [movieSource, setMovieSource] = useState('');
  const [episodeDetails, setEpisodeDetails] = useState('');
  const [episodeSource, setEpisodeSource] = useState('');
  const series = inspection.session.kind === 'series';
  const episodes = inspection.matches.groups.flatMap(group => group.episode ? [group.episode] : []);
  const episodeMetadata = metadata?.episodes ?? [];
  const pendingEpisodes = pending?.episodes ?? [];
  const matchedTvmaze = new Set(pendingEpisodes.map(item => episodeLabel(item.episode)));
  const unmatchedTvmaze = pending ? episodes.filter(item => !matchedTvmaze.has(episodeLabel(item))) : [];
  const current = { ...metadata, title: { ...metadata?.title, title, year: year ? Number(year) : null } };
  const movieAssets = series ? [] : inspection.matches.groups[0]?.assets ?? [];
  const movieAsset = movieAssets.find(item => item.source.path === movieSource)
    ?? movieAssets.find(item => item.source.path === inspection.matches.groups[0]?.primary_path) ?? movieAssets[0];
  const detailEpisode = episodes.find(episode => episodeLabel(episode) === episodeDetails);
  const detailEntry = episodeMetadata.find(item => episodeLabel(item.episode) === episodeDetails);
  const episodeAssets = inspection.matches.groups.find(group => group.episode
    && episodeLabel(group.episode) === episodeDetails)?.assets ?? [];
  const selectedSource = episodeAssets.find(asset => asset.source.path === episodeSource) ?? episodeAssets[0];

  function importedTags(asset: Asset): Tag[] {
    return (asset.format_tags ?? []).filter(([name, value]) => /^[A-Z][A-Z0-9_]{0,79}$/.test(name)
      && !['TITLE', 'ENCODER', 'MUXING_APP', 'WRITING_APP'].includes(name) && value.length <= 16000)
      .map(([name, value]) => ({ name, value }));
  }

  function useEpisodeSource() {
    if (!selectedSource || !detailEpisode) return;
    const tags = new Map((detailEntry?.extra_tags ?? []).map(tag => [tag.name, tag]));
    const literal = (text: string) => detailEntry?.format_tokens ? text.replaceAll('{', '{{').replaceAll('}', '}}') : text;
    for (const tag of importedTags(selectedSource)) tags.set(tag.name, { ...tag, value: literal(tag.value) });
    updateEpisodes([{ ...detailEntry, episode: detailEpisode, container_title: literal(selectedSource.title ?? ''),
      extra_tags: [...tags.values()],
      remove_tags: (detailEntry?.remove_tags ?? []).filter(tag => !tags.has(tag)) }]);
  }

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


  return <div className="metadata-workspace">
    <section className="panel" aria-labelledby="metadata-title">
      <div className="panel-head"><h2 id="metadata-title">{series ? 'Batch metadata' : 'Movie metadata'}</h2></div>
      <div className="form">
        <div className="columns">
          <label className="field">{series ? 'Series title for filenames' : 'Movie title'}<input value={title} onChange={event => onTitle(event.target.value)} /></label>
          <label className="field">{series ? 'Reference year' : 'Release year'}<input type="number" min={1800} max={9999} value={year} onChange={event => onYear(event.target.value)} /></label>
        </div>
        {!series && <label className="field">Description<textarea rows={2} value={current.title.synopsis ?? ''}
          onChange={event => onMetadata({ ...current, title: { ...current.title, synopsis: event.target.value || null } })} /></label>}
        {!!movieAssets.length && <div className="inline-form">
          <label className="field">Existing metadata source<select value={movieAsset?.source.path ?? ''}
            onChange={event => setMovieSource(event.target.value)}>
            {movieAssets.map(asset => <option key={asset.source.path} value={asset.source.path}>{basename(asset.source.path)}</option>)}
          </select></label>
          <button type="button" onClick={useMovieSource}>Use existing media metadata</button>
        </div>}
        <MatroskaMetadata scope="Batch" series={series} defaultTitle={series ? 'Leave title empty' : 'Use movie title'} value={current.title}
          onChange={value => onMetadata({ ...current, title: { ...current.title, ...value } })} />
      </div>
    </section>
    {series && <section className="panel" aria-labelledby="episode-metadata-title">
      <div className="panel-head"><h2 id="episode-metadata-title">Episode reference titles</h2></div>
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
            const retrieved = await api.request<Metadata>('/api/metadata/resolve', {
              session_id: inspection.session.id, show_id: Number(lookup), allow_network: true,
            });
            setPending(retrieved);
            setTvmazeEpisodes(new Set((retrieved.episodes ?? []).map(item => episodeLabel(item.episode))));
            setTvmazeSelectedTags(new Set());
            setTvmazeReferences(true);
            setTvmazeSeriesTitle(false);
          })}>Preview retrieved metadata</button>
        </div>
        {pending && <div className="tvmaze-import form">
          <div className="row-actions"><strong>{pending.title.title}</strong>
            <span>{pendingEpisodes.length} matched episodes</span>
            <a href={`https://www.tvmaze.com/shows/${pending.title.tvmaze_id}`} target="_blank" rel="noreferrer">TVmaze</a>
          </div>
          {!!unmatchedTvmaze.length && <p className="muted">Unavailable on TVmaze: {unmatchedTvmaze.map(episodeLabel).join(', ')}</p>}
          <div className="tvmaze-episodes" aria-label="TVmaze episodes">
            {pendingEpisodes.map(item => {
              const key = episodeLabel(item.episode);
              return <label className="check-row" key={key}><input type="checkbox" checked={tvmazeEpisodes.has(key)}
                onChange={() => setTvmazeEpisodes(values => toggleValue(values, key))} /> {key} {item.title}</label>;
            })}
          </div>
          <label className="check-row"><input type="checkbox" checked={tvmazeReferences}
            onChange={event => setTvmazeReferences(event.target.checked)} /> Use fetched episode reference titles and dates</label>
          <label className="check-row"><input type="checkbox" checked={tvmazeSeriesTitle}
            onChange={event => setTvmazeSeriesTitle(event.target.checked)} /> Use TVmaze series title and year for naming</label>
          <fieldset className="tvmaze-tags"><legend>Embed selected MKV tags</legend>
            {(Object.keys(tvmazeTags) as TVmazeTag[]).map(name => <label className="check-row" key={name}>
              <input type="checkbox" aria-label={`Embed ${name}`} checked={tvmazeSelectedTags.has(name)}
                onChange={() => setTvmazeSelectedTags(values => toggleValue(values, name))} />
              {tvmazeTags[name]} <small>{name}</small>
            </label>)}
          </fieldset>
          <button type="button" disabled={loading || (!tvmazeSeriesTitle && (!tvmazeEpisodes.size || (!tvmazeReferences && !tvmazeSelectedTags.size)))}
            onClick={() => tvmaze(async () => {
              const next = await api.request<Metadata>('/api/metadata/apply-tvmaze', {
                current, retrieved: pending, options: {
                  episodes: pendingEpisodes.filter(item => tvmazeEpisodes.has(episodeLabel(item.episode))).map(item => item.episode),
                  reference_titles: tvmazeReferences, series_title: tvmazeSeriesTitle, tags: [...tvmazeSelectedTags],
                },
              });
              onTitle(next.title.title);
              onYear(next.title.year?.toString() ?? '');
              onMetadata(next);
              setPending(null);
            })}>Apply selected TVmaze fields</button>
        </div>}
      </div>}
      <div className="form">
        <label className="field">Bulk reference titles <code>{'{episode_title}'}</code>
          <textarea aria-label="Bulk reference titles" rows={3} value={bulk} onChange={event => setBulk(event.target.value)} />
        </label>
        <div className="inline-form">
          <label className="field">Bulk title separator<input value={separator} onChange={event => setSeparator(event.target.value)} placeholder="One title per line" /></label>
          <button type="button" disabled={!bulk.trim() || episodes.length === 0} onClick={applyBulk}>Apply reference titles</button>
          <small>{checked.size ? `${checked.size} selected` : `All ${episodes.length} episodes`}</small>
        </div>
      </div>
      <div className="table-wrap episode-reference-table"><table aria-label="Episode reference titles">
        <thead><tr><th>Bulk</th><th>Episode</th><th>Reference title</th><th>Reference date</th></tr></thead>
        <tbody>{episodes.map(episode => {
          const key = episodeLabel(episode);
          const entry = episodeMetadata.find(item => episodeLabel(item.episode) === key);
          return <tr key={key} className={episodeDetails === key ? 'selected-track' : undefined}>
            <td><input type="checkbox" aria-label={`Select ${key} for bulk titles`} checked={checked.has(key)} onChange={() => toggle(episode)} /></td>
            <td><button type="button" className="link-button" onClick={() => { setEpisodeDetails(key); setEpisodeSource(''); }}>{key}</button></td>
            <td><input aria-label={`${key} reference title`} value={entry?.title ?? ''} placeholder={key}
              onChange={event => updateEpisodes([{ ...entry, episode, title: event.target.value || null }])} /></td>
            <td><input type="date" aria-label={`${key} reference date`} value={entry?.airdate ?? ''}
              onChange={event => updateEpisodes([{ ...entry, episode, airdate: event.target.value || null }])} /></td>
          </tr>;
        })}</tbody>
      </table></div>
    </section>}
    {series && <section className="panel" aria-labelledby="embedded-episode-title">
      <div className="panel-head"><h2 id="embedded-episode-title">Embedded episode metadata</h2></div>
      <div className="form">
        <label className="field">Episode to edit
          <select aria-label="Episode to edit" value={episodeDetails} onChange={event => {
            setEpisodeDetails(event.target.value);
            setEpisodeSource('');
          }}>
            <option value="">Choose an episode</option>
            {episodes.map(episode => <option key={episodeLabel(episode)}>{episodeLabel(episode)}</option>)}
          </select>
        </label>
        {detailEpisode && <>
          <strong>{detailEntry?.title || episodeDetails}</strong>
          {!!episodeAssets.length && <div className="inline-form">
            <label className="field">Source metadata<select aria-label="Episode source metadata"
              value={selectedSource?.source.path ?? ''} onChange={event => setEpisodeSource(event.target.value)}>
              {episodeAssets.map(asset => <option key={asset.source.path} value={asset.source.path}>{basename(asset.source.path)}</option>)}
            </select></label>
            <button type="button" onClick={useEpisodeSource}>Copy source title and tags</button>
          </div>}
          <MatroskaMetadata key={episodeDetails} scope={episodeDetails} value={detailEntry ?? {}}
            defaultTitle={current.title.container_title ? 'Use batch title' : 'Leave title empty'}
            series inherited={current.title.extra_tags}
            onChange={value => updateEpisodes([{ ...detailEntry, ...value, episode: detailEpisode }])} />
        </>}
      </div>
    </section>}
    {error && <p className="error" role="alert">{error}</p>}
  </div>;
}
