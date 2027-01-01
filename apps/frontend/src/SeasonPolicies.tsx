import { basename } from './types';
import type { Inspection, SeasonPolicy, SourceGroup } from './types';

const actionLabels = {
  ask: 'Ask me',
  prefer_source: 'Prefer a named source',
  first: 'Take the first match',
  omit: 'Omit the ambiguous track',
};

export function SeasonPolicies({ inspection, policies, sources, onChange }: {
  inspection: Inspection;
  policies: SeasonPolicy[];
  sources: SourceGroup[];
  onChange: (value: SeasonPolicy[]) => void;
}) {
  const seasons = [...new Set(inspection.matches.groups.flatMap(group => group.episode ? [group.episode.season] : []))];
  const chosenSources = sources.map(source => ({ label: source.label, paths: source.paths, excluded: source.excluded }));
  // Local imports can contain several separately chosen files or directories under one label.
  for (const source of sources) {
    if (source.paths.length > 1) {
      for (const path of source.paths) chosenSources.push({ label: basename(path), paths: [path], excluded: source.excluded });
    }
  }
  if (!chosenSources.length) {
    const directories = new Set(inspection.session.sources.map(source => source.path.slice(0, source.path.lastIndexOf('/')) || '/'));
    for (const path of directories) chosenSources.push({ label: basename(path), paths: [path], excluded: [] });
  }

  function change(season: number, action: SeasonPolicy['action'], sourceIndex?: number) {
    const others = policies.filter(policy => policy.season !== season);
    if (action === 'prefer_source') {
      const source = chosenSources[sourceIndex ?? 0];
      if (source) onChange([...others, { season, action, source_label: source.label,
        preferred_paths: source.paths, excluded_paths: source.excluded }]);
    } else {
      onChange(action === 'ask' ? others : [...others, { season, action }]);
    }
  }

  return <section className="panel season-policies" aria-labelledby="season-policies-heading">
    <div className="panel-head"><h2 id="season-policies-heading">Ambiguous tracks by season</h2></div>
    <p className="muted">Applies when a reference track has several matches. First match follows source path, then stream ID. Episode overrides take priority.</p>
    <div className="table-wrap"><table aria-label="Season ambiguity policies">
      <thead><tr><th scope="col">Season</th><th scope="col">When multiple tracks match</th><th scope="col">Preferred source</th></tr></thead>
      <tbody>{seasons.map(season => {
        const policy = policies.find(item => item.season === season);
        const preferred = chosenSources.findIndex(source => source.label === policy?.source_label
          && JSON.stringify(source.paths) === JSON.stringify(policy.preferred_paths));
        return <tr key={season}>
          <th scope="row">Season {season}</th>
          <td><select aria-label={`Season ${season} ambiguity policy`} value={policy?.action ?? 'ask'}
            onChange={event => change(season, event.target.value as SeasonPolicy['action'])}>
            {Object.entries(actionLabels).map(([action, label]) =>
              <option key={action} value={action} disabled={action === 'prefer_source' && !chosenSources.length}>{label}</option>)}
          </select></td>
          <td>{policy?.action === 'prefer_source' && <select aria-label={`Season ${season} preferred source`}
            value={preferred} onChange={event => change(season, 'prefer_source', Number(event.target.value))}>
            {preferred < 0 && <option value={-1}>{policy.source_label}</option>}
            {chosenSources.map((source, index) => <option key={index} value={index} title={source.paths.join('\n')}>{source.label}</option>)}
          </select>}</td>
        </tr>;
      })}</tbody>
    </table></div>
  </section>;
}
