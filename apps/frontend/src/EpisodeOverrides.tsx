import { useState } from 'react';
import { basename, episodeLabel, episodeKey, trackKey } from './types';
import type { Choice, Episode, EpisodeOverride, Inspection, Preview, Stream, TrackRule } from './types';

const trackKinds = new Set(['video', 'audio', 'subtitle', 'attachment']);

function trackLabel(path: string, track: Stream) {
  return [basename(path), `#${track.index} ${track.kind}`, track.language, track.title].filter(Boolean).join(' · ');
}

function updateEpisode(overrides: EpisodeOverride[], episode: Episode | null, update: (value: EpisodeOverride) => EpisodeOverride) {
  const key = episodeKey(episode);
  const current = overrides.find(value => episodeKey(value.episode) === key);
  const next = update(current ?? { episode, rules: [], additional_tracks: [] });
  const other = overrides.filter(value => episodeKey(value.episode) !== key);
  return next.rules.length || next.additional_tracks.length ? [...other, next] : other;
}

function setRule(overrides: EpisodeOverride[], episode: Episode | null, rule: string, replacement: Choice | null | undefined) {
  return updateEpisode(overrides, episode, value => ({ ...value, rules: [
    ...value.rules.filter(edit => edit.rule_id !== rule),
    ...(replacement === undefined ? [] : [{rule_id: rule, replacement}]),
  ] }));
}

export function EpisodeOverrides({ inspection, rules, overrides, preview, onChange }: {
  inspection: Inspection;
  rules: TrackRule[];
  overrides: EpisodeOverride[];
  preview: Preview | null;
  onChange: (value: EpisodeOverride[]) => void;
}) {
  const firstEpisode = inspection.matches.groups[0]?.episode ?? null;
  const [selectedEpisode, setSelectedEpisode] = useState(episodeKey(firstEpisode));
  const [additional, setAdditional] = useState('');
  const group = inspection.matches.groups.find(value => episodeKey(value.episode) === selectedEpisode);
  if (!group) return null;

  const current = overrides.find(value => episodeKey(value.episode) === selectedEpisode);
  const resolved = preview?.selections.find(value => episodeKey(value.episode) === selectedEpisode);
  const tracks = group.assets.flatMap(asset => asset.streams
    .filter(track => trackKinds.has(track.kind) && !track.disposition.attached_pic)
    .map(track => ({ track, path: asset.source.path, key: trackKey(asset.source.path, track.index) })));
  const taken = new Set([...(current?.additional_tracks ?? []), ...(resolved?.tracks ?? [])].map(choice => trackKey(choice.source_path, choice.stream_index)));
  const additions = tracks.filter(track => !taken.has(track.key));

  return <section className="override-editor" aria-label="Episode overrides">
    <label className="field">Edit episode
      <select value={selectedEpisode} onChange={event => { setSelectedEpisode(event.target.value); setAdditional(''); }}>
        {inspection.matches.groups.map(value => {
          const key = episodeKey(value.episode);
          const edited = overrides.some(entry => episodeKey(entry.episode) === key);
          return <option value={key} key={key}>{episodeLabel(value.episode)}{edited ? ' · edited' : ''}</option>;
        })}
      </select>
    </label>
    <div className="table-wrap"><table aria-label="Template rule overrides">
      <thead><tr><th scope="col">Template track</th><th scope="col">Episode action</th><th scope="col">Batch action</th></tr></thead>
      <tbody>{rules.map(rule => {
        const override = current?.rules.find(edit => edit.rule_id === rule.id);
        const action = override ? (override.replacement ? trackKey(override.replacement.source_path, override.replacement.stream_index) : 'omit') : 'inherit';
        const label = rule.selector.title || [rule.selector.language, rule.selector.kind].filter(Boolean).join(' ');
        const missing = rule.selector.kind !== 'video' ? preview?.selections.filter(item => item.issues.some(issue => issue.rule_id === rule.id && issue.code === 'missing_track')) ?? [] : [];
        return <tr key={rule.id}>
          <td>{label}<small>{rule.id}</small></td>
          <td><select aria-label={`Action for ${label} (${rule.id})`} value={action} onChange={event => {
            const value = event.target.value;
            const replacement = tracks.find(track => track.key === value);
            const { id, selector, ...settings } = rule;
            onChange(setRule(overrides, group.episode, id, replacement ? {
              ...settings, kind: replacement.track.kind, source_path: replacement.path, stream_index: replacement.track.index,
            } : value === 'omit' ? null : undefined));
          }}>
            <option value="inherit">Inherit</option>
            {rule.selector.kind !== 'video' && <option value="omit">Omit in this episode</option>}
            {tracks.filter(track => track.track.kind === rule.selector.kind).map(item =>
              <option value={item.key} key={item.key}>{trackLabel(item.path, item.track)}</option>)}
          </select></td>
          <td>{missing.length > 0 && <button type="button" onClick={() => {
            onChange(missing.reduce((values, item) => setRule(values, item.episode, rule.id, null), overrides));
          }}>Omit where missing ({missing.length})</button>}</td>
        </tr>;
      })}</tbody>
    </table></div>
    <div className="row-actions">
      <label className="field">Add a track to {episodeLabel(group.episode)}
        <select value={additional} onChange={event => setAdditional(event.target.value)}>
          <option value="">Choose a track</option>
          {additions.map(item => <option value={item.key} key={item.key}>{trackLabel(item.path, item.track)}</option>)}
        </select>
      </label>
      <button type="button" disabled={!additional} onClick={() => {
        const item = additions.find(value => value.key === additional);
        if (!item) return;
        onChange(updateEpisode(overrides, group.episode, value => ({ ...value, additional_tracks: [
          ...value.additional_tracks, { source_path: item.path, stream_index: item.track.index, kind: item.track.kind,
            action: 'copy', audio_codec: null, default: null, forced: null, language: null, title: null },
        ] })));
        setAdditional('');
      }}>Add track</button>
      {current && <button type="button" onClick={() => onChange(overrides.filter(value => episodeKey(value.episode) !== selectedEpisode))}>Reset episode overrides</button>}
    </div>
    {current?.additional_tracks.map(choice => {
      const key = trackKey(choice.source_path, choice.stream_index);
      const track = tracks.find(value => value.key === key);
      return <div className="row-actions" key={key}>
        <span>{track ? trackLabel(track.path, track.track) : `Track #${choice.stream_index}`}</span>
        <button type="button" onClick={() => onChange(updateEpisode(overrides, group.episode, value => ({
          ...value, additional_tracks: value.additional_tracks.filter(item => trackKey(item.source_path, item.stream_index) !== key),
        })))}>Remove added track</button>
      </div>;
    })}
  </section>;
}
