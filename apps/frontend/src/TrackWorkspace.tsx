import { useRef, useState } from 'react';
import type { CSSProperties, MouseEvent, PointerEvent } from 'react';
import type { Choice, Group, Inspection, Preview, Stream, TrackFlag, TrackOptionCatalog } from './types';
import { basename, episodeLabel, sizeLabel, trackFlagLabels, trackKey } from './types';
import { AudioControls } from './AudioControls';
import { TrackOptions } from './TrackOptions';

const selectableKinds = new Set(['video', 'audio', 'subtitle', 'attachment']);
const codecs = ['opus', 'aac', 'ac3', 'eac3', 'flac', 'vorbis', 'mp3', 'pcm'];

type SourceTrack = { key: string; path: string; track: Stream };

function trackName(item: SourceTrack) {
  return `${basename(item.path)} #${item.track.index}`;
}

function savedSize(key: string, fallback: number) {
  const saved = Number(localStorage.getItem(key));
  return saved >= 120 && saved <= 500 ? saved : fallback;
}

function Divider({ label, size, onResize, reverse = false }: {
  label: string;
  size: number;
  onResize: (value: number) => void;
  reverse?: boolean;
}) {
  const start = useRef<{ x: number; size: number } | null>(null);
  function move(event: PointerEvent<HTMLDivElement>) {
    if (start.current) onResize(start.current.size + (event.clientX - start.current.x) * (reverse ? -1 : 1));
  }
  return <div className="pane-divider" role="separator" tabIndex={0} aria-label={label} aria-orientation="vertical"
    aria-valuemin={120} aria-valuemax={500} aria-valuenow={size}
    onPointerDown={event => {
      start.current = { x: event.clientX, size };
      event.currentTarget.setPointerCapture(event.pointerId);
    }} onPointerMove={move} onPointerUp={() => { start.current = null; }} onPointerCancel={() => { start.current = null; }}
    onKeyDown={event => {
      if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
      event.preventDefault();
      onResize(size + (event.key === 'ArrowRight' ? 12 : -12) * (reverse ? -1 : 1));
    }} />;
}

export function TrackWorkspace({ inspection, reference, choices, preview, catalog, onAddSources, onReference, onToggle, onEdit, onReorder, onUseOnly }: {
  inspection: Inspection;
  reference: number;
  choices: Record<string, Choice>;
  preview: Preview | null;
  catalog: TrackOptionCatalog;
  onAddSources: () => void;
  onReference: (index: number) => void;
  onToggle: (path: string, stream: Stream) => void;
  onEdit: (keys: string[], patch: Partial<Choice>) => void;
  onReorder: (from: string, to: string) => void;
  onUseOnly: (tracks: SourceTrack[]) => void;
}) {
  const [episode, setEpisode] = useState(reference);
  const [selected, setSelected] = useState<string[]>([]);
  const [onlyUnresolved, setOnlyUnresolved] = useState(false);
  const [showEpisodes, setShowEpisodes] = useState(true);
  const [showProperties, setShowProperties] = useState(true);
  const [episodeWidth, setEpisodeWidth] = useState(() => savedSize('batchmuxer-episode-width', 174));
  const [propertyWidth, setPropertyWidth] = useState(() => savedSize('batchmuxer-property-width', 336));
  const [dragged, setDragged] = useState<string | null>(null);
  const [filter, setFilter] = useState('');
  const [kind, setKind] = useState('');
  const series = inspection.session.kind === 'series';
  const group = inspection.matches.groups[episode];
  const editable = episode === reference;

  function resize(value: number, key: string, set: (value: number) => void) {
    const width = Math.min(500, Math.max(120, Math.round(value)));
    set(width);
    localStorage.setItem(key, String(width));
  }

  const tracks: SourceTrack[] = group?.assets.flatMap(asset => asset.streams
    .filter(stream => selectableKinds.has(stream.kind) && !stream.disposition.attached_pic)
    .map(track => ({ track, path: asset.source.path, key: trackKey(asset.source.path, track.index) }))) ?? [];
  const query = filter.trim().toLowerCase();
  const visibleTracks = tracks.filter(({ track }) => (!kind || kind === track.kind)
    && (!query || [`#${track.index}`, track.codec, track.language, track.title, track.attachment_name]
      .some(value => value?.toLowerCase().includes(query))));
  const inherited = preview?.selections.find(item => episodeLabel(item.episode) === episodeLabel(group?.episode ?? null));
  const visibleChoices = editable ? choices : Object.fromEntries((inherited?.tracks ?? []).map(choice => [trackKey(choice.source_path, choice.stream_index), choice]));
  const order = Object.entries(visibleChoices);
  const active = tracks.filter(item => selected.includes(item.key));
  const selectedTrack = active[0];
  const selectedChoice = selectedTrack ? visibleChoices[selectedTrack.key] : undefined;
  const editableTracks = active.filter(item => visibleChoices[item.key] && item.track.kind !== 'attachment');
  const sameKind = active.every(item => item.track.kind === selectedTrack?.track.kind);
  const showLeft = series && showEpisodes;
  const style = { '--episode-width': `${episodeWidth}px`, '--properties-width': `${propertyWidth}px` } as CSSProperties;

  function isUnresolved(item: Group) {
    return !item.assets.length || inspection.matches.issues.some(issue => !['ambiguous_primary', 'missing_video'].includes(issue.code ?? '')
      && issue.episode && episodeLabel(issue.episode) === episodeLabel(item.episode))
      || !!preview?.selections.find(entry => episodeLabel(entry.episode) === episodeLabel(item.episode))?.issues.length;
  }

  function selectTrack(event: MouseEvent<HTMLButtonElement>, key: string) {
    if (event.shiftKey && selected.length) {
      const from = visibleTracks.findIndex(item => item.key === selected[0]);
      const to = visibleTracks.findIndex(item => item.key === key);
      if (from >= 0) {
        setSelected(visibleTracks.slice(Math.min(from, to), Math.max(from, to) + 1).map(item => item.key));
        return;
      }
    }
    if (event.ctrlKey || event.metaKey) {
      setSelected(previous => previous.includes(key) ? previous.filter(item => item !== key) : [...previous, key]);
    } else {
      setSelected([key]);
    }
  }

  function setFlag(flag: TrackFlag, value: string) {
    onEdit(editableTracks.map(item => item.key), { [flag]: value === '' ? null : value === 'true' });
  }

  return <section aria-label="Track editor" className={`track-workspace ${showLeft ? 'with-episodes' : ''} ${showProperties ? 'with-properties' : ''}`} style={style}>
    <div className="track-toolbar row-actions">
      {series && <button type="button" aria-expanded={showEpisodes} onClick={() => setShowEpisodes(value => !value)}>Episodes</button>}
      <strong>{series ? episodeLabel(group?.episode ?? null) : inspection.session.name}</strong>
      {editable && series && <span className="badge green">Reference</span>}
      {!editable && <button type="button" disabled={!tracks.length} onClick={() => { onReference(episode); setSelected([]); }}>Use as reference</button>}
      <div className="spacer" />
      <button type="button" aria-expanded={showProperties} onClick={() => setShowProperties(value => !value)}>Track properties</button>
    </div>
    {showLeft && <aside className="episode-pane">
      <label className="check-row"><input type="checkbox" checked={onlyUnresolved} onChange={event => setOnlyUnresolved(event.target.checked)} /> Unresolved</label>
      <ul aria-label="Episode navigator">{inspection.matches.groups.map((item, index) => {
        if (onlyUnresolved && !isUnresolved(item)) return null;
        return <li key={episodeLabel(item.episode)}><button type="button" aria-current={episode === index ? 'true' : undefined}
          onClick={() => { setEpisode(index); setSelected([]); }}>
          {episodeLabel(item.episode)} {index === reference && <small>Reference</small>}{isUnresolved(item) && <small>Needs review</small>}
        </button></li>;
      })}</ul>
    </aside>}
    {showLeft && <Divider label="Resize episode navigator" size={episodeWidth} onResize={value => resize(value, 'batchmuxer-episode-width', setEpisodeWidth)} />}
    <div className="track-center">
      <section className="source-files-group" aria-labelledby="track-sources-heading">
        <div className="track-section-head"><h2 id="track-sources-heading">Source files</h2>
          <button type="button" onClick={onAddSources}>Add source files</button>
        </div>
        <div className="table-wrap"><table aria-label="Source files for this group">
          <thead><tr><th>File name</th><th>Container</th><th>Size</th><th>Directory</th></tr></thead>
          <tbody>{group?.assets.map(asset => <tr key={asset.source.path}>
            <td>{basename(asset.source.path)}</td><td>{asset.container?.split(',')[0] || '—'}</td>
            <td>{sizeLabel(asset.source.size)}</td><td title={asset.source.path}>{asset.source.path.slice(0, -basename(asset.source.path).length)}</td>
          </tr>)}</tbody>
        </table></div>
      </section>
      <h2 className="tracks-group-heading">Tracks and attachments</h2>
      {!tracks.length && <p className="muted">No selectable tracks in this group.</p>}
      <div className="row-actions track-filters">
        <label>Track type <select value={kind} onChange={event => setKind(event.target.value)}>
          <option value="">All</option>
          {[...selectableKinds].map(value => <option key={value} value={value}>{value}</option>)}
        </select></label>
        <label>Find tracks <input type="search" value={filter} onChange={event => setFilter(event.target.value)}
          placeholder="Language, codec, title or #ID" /></label>
        <small>{visibleTracks.length} of {tracks.length} tracks</small>
      </div>
      <div className="table-wrap"><table>
        <thead><tr><th>Use</th><th>Track</th><th>Type</th><th>Codec</th><th>Language</th><th>Title</th><th>Channels</th><th>Flags</th></tr></thead>
        <tbody>{group?.assets.map(asset => {
          const entries = visibleTracks.filter(item => item.path === asset.source.path);
          if (!entries.length) return null;
          return <TrackRows key={asset.source.path} entries={entries} primary={asset.source.path === group.primary_path}
            choices={visibleChoices} editable={editable} selected={selected} onSelect={selectTrack} onToggle={onToggle} />;
        })}</tbody>
      </table></div>
      {tracks.length > 0 && !visibleTracks.length && <p className="empty">No tracks match the filters.</p>}
      <div className="row-actions">
        <h2>Output track order</h2>
        {editable && <>
          <button type="button" disabled={!active.length} onClick={() => onUseOnly(active)}>Use highlighted only</button>
          <button type="button" disabled={!order.length} onClick={() => onUseOnly([])}>Clear output tracks</button>
        </>}
      </div>
      <ol className="output-tracks" aria-label="Output track order">{order.map(([key, choice], index) => {
        const label = `${basename(choice.source_path)} #${choice.stream_index}`;
        return <li key={key} draggable={editable} onDragStart={event => { setDragged(key); event.dataTransfer.effectAllowed = 'move'; }}
          onDragEnd={() => setDragged(null)} onDragOver={event => { if (dragged) event.preventDefault(); }}
          onDrop={event => { event.preventDefault(); if (dragged && dragged !== key) onReorder(dragged, key); setDragged(null); }}>
          <span>{label} · {choice.kind} · {choice.audio_codec ?? 'copy'}</span>
          {editable && <span className="row-actions">
            <button type="button" aria-label={`Move ${label} up`} disabled={index === 0} onClick={() => onReorder(key, order[index - 1][0])}>↑</button>
            <button type="button" aria-label={`Move ${label} down`} disabled={index === order.length - 1} onClick={() => onReorder(key, order[index + 1][0])}>↓</button>
          </span>}
        </li>;
      })}</ol>
    </div>
    {showProperties && <Divider label="Resize track properties" size={propertyWidth} reverse onResize={value => resize(value, 'batchmuxer-property-width', setPropertyWidth)} />}
    {showProperties && <aside className="properties-pane">
      <h2>Track properties</h2>
      {selectedTrack && <><p>{active.length > 1 ? `${active.length} tracks selected` : trackName(selectedTrack)}</p>
        {selectedTrack.track.kind === 'video' && sameKind && <p>Video stream copy</p>}
        {!editable && <p>Inherited selection</p>}
        {editable && !selectedChoice && <p>Include this track to edit its output properties.</p>}
        {!!editableTracks.length && editable && <div className="form">
          <fieldset className="property-fields"><legend>General options</legend>
          <label className="field">Track name<input placeholder={selectedChoice?.title === '' ? 'No track name' : selectedTrack.track.title ?? 'Preserve source title'}
            value={editableTracks.every(item => visibleChoices[item.key].title === selectedChoice?.title) ? selectedChoice?.title ?? '' : ''}
            onChange={event => onEdit(editableTracks.map(item => item.key), { title: event.target.value || null })} /></label>
          <div className="row-actions">
            <button type="button" onClick={() => onEdit(editableTracks.map(item => item.key), { title: '' })}>Clear track name</button>
            <button type="button" onClick={() => onEdit(editableTracks.map(item => item.key), { title: null })}>Preserve track name</button>
          </div>
          <label className="field">Language<input placeholder={selectedTrack.track.language ?? 'Preserve source language'}
            value={editableTracks.every(item => visibleChoices[item.key].language === selectedChoice?.language) ? selectedChoice?.language ?? '' : ''}
            onChange={event => onEdit(editableTracks.map(item => item.key), { language: event.target.value || null })} /></label>
          {(Object.keys(trackFlagLabels) as TrackFlag[]).map(flag => <label className="field" key={flag}>{trackFlagLabels[flag]}
            <select aria-label={trackFlagLabels[flag]} value={editableTracks.every(item => visibleChoices[item.key][flag] === selectedChoice?.[flag]) ? selectedChoice?.[flag]?.toString() ?? '' : 'mixed'}
              onChange={event => setFlag(flag, event.target.value)}>
              <option value="mixed" disabled>Mixed</option><option value="">Preserve</option><option value="true">Yes</option><option value="false">No</option>
            </select>
          </label>)}
          </fieldset>
          <fieldset className="property-fields"><legend>Timing and processing</legend>
          <label className="field">Track delay (ms)
            <input type="number" step={1} min={-3600000} max={3600000} value={selectedChoice?.delay_ms ?? ''}
              onChange={event => onEdit(editableTracks.map(item => item.key), {
                delay_ms: event.target.value === '' ? null : Number(event.target.value),
              })} />
          </label>
          {sameKind && selectedTrack.track.kind === 'audio' && <label className="field">Audio action for stream {selectedTrack.track.index}
            <select value={editableTracks.every(item => visibleChoices[item.key].audio_codec === selectedChoice?.audio_codec) ? selectedChoice?.audio_codec ?? 'copy' : 'mixed'}
              onChange={event => {
                const codec = event.target.value;
                onEdit(editableTracks.map(item => item.key), {
                  action: codec === 'copy' ? 'copy' : 'encode',
                  audio_codec: codec === 'copy' ? null : codec,
                  audio_settings: null,
                  ...(active.length === 1 ? { mux_options: Object.fromEntries(
                    Object.entries(selectedChoice?.mux_options ?? {}).filter(([option]) => {
                      const spec = catalog[option];
                      const targetCodec = codec === 'copy' ? selectedTrack.track.codec ?? '' : codec;
                      return (codec === 'copy' || option !== 'keep_track_tags') && (!spec?.codecs.length || spec.codecs.includes(targetCodec));
                    })) } : {}),
                });
              }}>
              <option value="mixed" disabled>Mixed</option><option value="copy">Copy</option>
              {codecs.map(codec => <option key={codec} value={codec}>Encode {codec.toUpperCase()}</option>)}
            </select>
          </label>}
          {active.length === 1 && selectedChoice?.action === 'encode' && selectedChoice.audio_codec &&
            <AudioControls key={selectedChoice.audio_codec} codec={selectedChoice.audio_codec}
              settings={selectedChoice.audio_settings ?? {}}
              onChange={settings => onEdit([selectedTrack.key], {
                audio_settings: Object.values(settings).some(value => value != null) ? settings : null,
              })} />}
          </fieldset>
          {active.length === 1 && selectedChoice && <TrackOptions key={selectedTrack.key} track={selectedTrack.track}
            choice={selectedChoice} catalog={catalog} onChange={mux_options => onEdit([selectedTrack.key], { mux_options })} />}
        </div>}
      </>}
      {!selectedTrack && <p>Select a track to edit its properties.</p>}
    </aside>}
  </section>;
}

function TrackRows({ entries, primary, choices, editable, selected, onSelect, onToggle }: {
  entries: SourceTrack[];
  primary: boolean;
  choices: Record<string, Choice>;
  editable: boolean;
  selected: string[];
  onSelect: (event: MouseEvent<HTMLButtonElement>, key: string) => void;
  onToggle: (path: string, stream: Stream) => void;
}) {
  return <>
    <tr className="source-track-group"><td colSpan={8} title={entries[0].path}>{basename(entries[0].path)}{primary && ' · Primary'}</td></tr>
    {entries.map(item => {
      const stream = item.track;
      const choice = choices[item.key];
      return <tr key={item.key} className={selected.includes(item.key) ? 'selected-track' : undefined}>
        <td><input type="checkbox" checked={!!choice} disabled={!editable} aria-label={`Include ${trackName(item)}`}
          onChange={() => onToggle(item.path, stream)} /></td>
        <td><button type="button" className="link-button" aria-pressed={selected.includes(item.key)}
          onClick={event => onSelect(event, item.key)}>{`#${stream.index}`}</button></td>
        <td className="stream-type">{stream.kind}</td><td>{stream.codec || '—'}</td>
        <td>{choice?.language ?? stream.language ?? '—'}</td><td>{choice?.title ?? stream.title ?? stream.attachment_name ?? '—'}</td>
        <td>{stream.channels ?? '—'}</td>
        <td>{[(choice?.default ?? stream.disposition.default) && 'Default', (choice?.forced ?? stream.disposition.forced) && 'Forced',
          (choice?.hearing_impaired ?? stream.disposition.hearing_impaired) && 'SDH',
          (choice?.visual_impaired ?? stream.disposition.visual_impaired) && 'Visual impaired',
          (choice?.original ?? stream.disposition.original) && 'Original', choice?.enabled === false && 'Disabled',
          (choice?.commentary ?? stream.disposition.commentary) && 'Commentary'].filter(Boolean).join(', ') || '—'}</td>
      </tr>;
    })}
  </>;
}
