import { useRef, useState } from 'react';
import type { CSSProperties, DragEvent, MouseEvent, PointerEvent, ReactNode } from 'react';
import type { Choice, Group, Inspection, Preview, Stream, TrackFlag, TrackOptionCatalog } from './types';
import { baseChoice, basename, episodeLabel, sizeLabel, trackFlagLabels, trackKey } from './types';
import { AudioControls } from './AudioControls';
import { TrackOptions } from './TrackOptions';
import { FormatTokens, insertToken } from './FormatTokens';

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

export function TrackWorkspace({ inspection, reference, choices, draftTracks = {}, preview, catalog, onAddSources, onReference, onToggle, onEdit, onReorder, onUseOnly, attachments }: {
  inspection: Inspection;
  reference: number;
  choices: Record<string, Choice>;
  draftTracks?: Record<string, Choice>;
  preview: Preview | null;
  catalog: TrackOptionCatalog;
  onAddSources: () => void;
  onReference: (index: number) => void;
  onToggle: (path: string, stream: Stream) => void;
  onEdit: (keys: string[], patch: Partial<Choice>) => void;
  onReorder: (from: string, to: string) => void;
  onUseOnly: (tracks: SourceTrack[]) => void;
  attachments: ReactNode;
}) {
  const [episode, setEpisode] = useState(reference);
  const [selected, setSelected] = useState<string[]>([]);
  const [onlyUnresolved, setOnlyUnresolved] = useState(false);
  const [showEpisodes, setShowEpisodes] = useState(true);
  const [showProperties, setShowProperties] = useState(true);
  const [episodeWidth, setEpisodeWidth] = useState(() => savedSize('batchmuxer-episode-width', 174));
  const [propertyWidth, setPropertyWidth] = useState(() => savedSize('batchmuxer-property-width', 336));
  const [dragged, setDragged] = useState<string | null>(null);
  const [target, setTarget] = useState<string | null>(null);
  const nameInput = useRef<HTMLInputElement>(null);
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
  const inherited = preview?.selections.find(item => episodeLabel(item.episode) === episodeLabel(group?.episode ?? null));
  const visibleChoices = editable ? choices : Object.fromEntries((inherited?.tracks ?? []).map(choice => [trackKey(choice.source_path, choice.stream_index), choice]));
  const order = Object.entries(visibleChoices).filter(([, choice]) => choice.kind !== 'attachment').map(([key]) => key);
  const positions = new Map(order.map((key, index) => [key, index]));
  const orderedTracks = [...tracks].sort((a, b) => (positions.get(a.key) ?? order.length) - (positions.get(b.key) ?? order.length));
  const query = filter.trim().toLowerCase();
  const visibleTracks = orderedTracks.filter(({ key, track, path }) => (!kind || kind === track.kind)
    && (!query || [basename(path), `#${track.index}`, track.codec, track.language, track.title, track.attachment_name,
      visibleChoices[key]?.title, visibleChoices[key]?.title_format].some(value => value?.toLowerCase().includes(query))));
  const active = orderedTracks.filter(item => selected.includes(item.key));
  const selectedTrack = active[0];
  const editorChoices = Object.fromEntries(active.map(item => [
    item.key, visibleChoices[item.key] ?? draftTracks[item.key] ?? baseChoice(item.path, item.track),
  ]));
  const selectedChoice = selectedTrack ? editorChoices[selectedTrack.key] : undefined;
  const editableTracks = active.filter(item => item.track.kind !== 'attachment');
  const sameKind = active.every(item => item.track.kind === selectedTrack?.track.kind);
  const showLeft = series && showEpisodes;
  const style = { '--episode-width': `${episodeWidth}px`, '--properties-width': `${propertyWidth}px` } as CSSProperties;

  function isUnresolved(item: Group) {
    return !item.assets.length || inspection.matches.issues.some(issue => !['ambiguous_primary', 'missing_video'].includes(issue.code ?? '')
      && issue.episode && episodeLabel(issue.episode) === episodeLabel(item.episode))
      || !!preview?.selections.find(entry => episodeLabel(entry.episode) === episodeLabel(item.episode))?.issues.length;
  }

  function selectTrack(event: MouseEvent<HTMLElement>, key: string) {
    setShowProperties(true);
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

  function finishDrag() {
    setDragged(null);
    setTarget(null);
  }

  function beginDrag(event: DragEvent, key: string) {
    event.dataTransfer.setData('text/plain', key);
    event.dataTransfer.effectAllowed = 'move';
    setDragged(key);
  }

  function acceptDrop(event: DragEvent, key: string) {
    if (!dragged || dragged === key) return false;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';
    return true;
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
      <div className="track-section-head">
        <h2>Tracks and attachments</h2>
        {editable && <div className="row-actions">
          <button type="button" disabled={!active.length} onClick={() => onUseOnly(active)}>Use highlighted only</button>
          <button type="button" disabled={!Object.keys(visibleChoices).length} onClick={() => onUseOnly([])}>Clear output tracks</button>
        </div>}
      </div>
      {!tracks.length && <p className="muted">No selectable tracks in this group.</p>}
      <div className="row-actions track-filters">
        <label>Track type <select value={kind} onChange={event => setKind(event.target.value)}>
          <option value="">All</option>
          {[...selectableKinds].map(value => <option key={value} value={value}>{value}</option>)}
        </select></label>
        <label>Find tracks <input type="search" value={filter} onChange={event => setFilter(event.target.value)}
          placeholder="Source, language, codec, title or #ID" /></label>
        <small>{visibleTracks.length} of {tracks.length} tracks</small>
      </div>
      <div className="table-wrap"><table aria-label="Tracks and attachments">
        <thead><tr><th>Use</th><th>Order</th><th>Track</th><th>Type</th><th>Codec</th><th>Language</th><th>Title</th><th>Channels</th><th>Flags</th></tr></thead>
        <tbody>{visibleTracks.map(item => {
          const { key, path, track } = item;
          const choice = visibleChoices[key];
          const position = positions.get(key);
          const movable = editable && position !== undefined;
          return <tr key={key} draggable={movable} className={[
            'track-row',
            selected.includes(key) ? 'selected-track' : '',
            target === key && dragged ? (positions.get(dragged)! > position! ? 'track-drop-before' : 'track-drop-after') : '',
          ].filter(Boolean).join(' ')}
            onClick={event => {
              if (!(event.target as HTMLElement).closest('button,input')) selectTrack(event, key);
            }}
            onDragStart={movable ? event => beginDrag(event, key) : undefined}
            onDragEnd={finishDrag}
            onDragOver={movable ? event => { if (acceptDrop(event, key)) setTarget(key); } : undefined}
            onDrop={movable ? event => {
              if (acceptDrop(event, key) && dragged) onReorder(dragged, key);
              finishDrag();
            } : undefined}>
            <td><input type="checkbox" checked={!!choice} disabled={!editable} aria-label={`Include ${trackName(item)}`}
              onChange={() => onToggle(path, track)} /></td>
            <td className="track-position">
              {movable && <span className="track-drag-handle" aria-label={`Drag ${trackName(item)}`}
                title="Drag this row to change output order">⠿</span>}
              {position === undefined ? '—' : position + 1}
            </td>
            <td title={path}>
              <button type="button" className="link-button" aria-pressed={selected.includes(key)}
                onClick={event => selectTrack(event, key)}>{`#${track.index}`}</button>
              <small className="track-source-name">{basename(path)}</small>
            </td>
            <td><span className="stream-type" data-kind={track.kind}>{track.kind}</span></td><td>{track.codec || '—'}</td>
            <td>{choice?.language ?? track.language ?? '—'}</td>
            <td>{choice?.title_format ?? choice?.title ?? track.title ?? track.attachment_name ?? '—'}</td>
            <td>{track.channels ?? '—'}</td>
            <td>{[(choice?.default ?? track.disposition.default) && 'Default', (choice?.forced ?? track.disposition.forced) && 'Forced',
              (choice?.hearing_impaired ?? track.disposition.hearing_impaired) && 'SDH',
              (choice?.visual_impaired ?? track.disposition.visual_impaired) && 'Visual impaired',
              (choice?.original ?? track.disposition.original) && 'Original', choice?.enabled === false && 'Disabled',
              (choice?.commentary ?? track.disposition.commentary) && 'Commentary'].filter(Boolean).join(', ') || '—'}</td>
          </tr>;
        })}</tbody>
      </table></div>
      {tracks.length > 0 && !visibleTracks.length && <p className="empty">No tracks match the filters.</p>}
      {attachments}
    </div>
    {showProperties && <Divider label="Resize track properties" size={propertyWidth} reverse onResize={value => resize(value, 'batchmuxer-property-width', setPropertyWidth)} />}
    {showProperties && <aside className="properties-pane">
      <h2>Track properties</h2>
      {selectedTrack && <><p>{active.length > 1 ? `${active.length} tracks selected` : trackName(selectedTrack)}</p>
        {selectedTrack.track.kind === 'video' && sameKind && <p>Video stream copy</p>}
        {!editable && <p>Inherited selection</p>}
        {editable && !visibleChoices[selectedTrack.key] && <div className="property-notice">
          <p>Changes will apply when you include this track.</p>
          <button type="button" onClick={() => onToggle(selectedTrack.path, selectedTrack.track)}>Include selected track</button>
        </div>}
        {!!editableTracks.length && editable && <div className="form">
          <fieldset className="property-fields"><legend>General options</legend>
          <label className="field property-wide">Track name<input placeholder={selectedChoice?.title === '' ? 'No track name' : selectedTrack.track.title ?? 'Preserve source title'}
            value={editableTracks.every(item => editorChoices[item.key].title === selectedChoice?.title) ? selectedChoice?.title ?? '' : ''}
            onChange={event => onEdit(editableTracks.map(item => item.key), { title: event.target.value || null, title_format: null })} /></label>
          <div className="row-actions">
            <button type="button" onClick={() => onEdit(editableTracks.map(item => item.key), { title: '', title_format: null })}>Clear track name</button>
            <button type="button" onClick={() => onEdit(editableTracks.map(item => item.key), { title: null, title_format: null })}>Preserve track name</button>
          </div>
          <label className="field property-wide">Track name format<input ref={nameInput} maxLength={500}
            value={editableTracks.every(item => editorChoices[item.key].title_format === selectedChoice?.title_format) ? selectedChoice?.title_format ?? '' : ''}
            placeholder={series ? '{episode_label} — {episode_title}' : '{title} — {track_title}'}
            onChange={event => onEdit(editableTracks.map(item => item.key), { title_format: event.target.value || null })} /></label>
          <FormatTokens series={series} track onInsert={token => insertToken(nameInput.current?.value ?? '', token, nameInput.current,
            value => onEdit(editableTracks.map(item => item.key), { title_format: value }))} />
          {selectedTrack && positions.has(selectedTrack.key) && <div className="row-actions">
            <button type="button" disabled={positions.get(selectedTrack.key) === 0}
              onClick={() => onReorder(selectedTrack.key, order[positions.get(selectedTrack.key)! - 1])}>Move track up</button>
            <button type="button" disabled={positions.get(selectedTrack.key) === order.length - 1}
              onClick={() => onReorder(selectedTrack.key, order[positions.get(selectedTrack.key)! + 1])}>Move track down</button>
          </div>}
          <label className="field">Language<input placeholder={selectedTrack.track.language ?? 'Preserve source language'}
            value={editableTracks.every(item => editorChoices[item.key].language === selectedChoice?.language) ? selectedChoice?.language ?? '' : ''}
            onChange={event => onEdit(editableTracks.map(item => item.key), { language: event.target.value || null })} /></label>
          {(Object.keys(trackFlagLabels) as TrackFlag[]).map(flag => <label className="field" key={flag}>{trackFlagLabels[flag]}
            <select aria-label={trackFlagLabels[flag]} value={editableTracks.every(item => editorChoices[item.key][flag] === selectedChoice?.[flag]) ? selectedChoice?.[flag]?.toString() ?? '' : 'mixed'}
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
            <select value={editableTracks.every(item => editorChoices[item.key].audio_codec === selectedChoice?.audio_codec) ? selectedChoice?.audio_codec ?? 'copy' : 'mixed'}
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
