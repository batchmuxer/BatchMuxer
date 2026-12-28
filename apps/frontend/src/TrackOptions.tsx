import { useState } from 'react';
import type { Choice, Stream, TrackOptionCatalog } from './types';

export function TrackOptions({ track, choice, catalog, onChange }: {
  track: Stream;
  choice: Choice;
  catalog: TrackOptionCatalog;
  onChange: (values: Record<string, string>) => void;
}) {
  const [error, setError] = useState('');
  const values = choice.mux_options ?? {};
  const codec = choice.audio_codec ?? track.codec ?? '';
  const groups = new Map<string, [string, TrackOptionCatalog[string]][]>();
  for (const [id, spec] of Object.entries(catalog)) {
    if (!spec.kinds.includes(track.kind) || (spec.codecs.length && !spec.codecs.includes(codec))
      || (id === 'keep_track_tags' && choice.action === 'encode')) continue;
    if (!groups.has(spec.group)) groups.set(spec.group, []);
    groups.get(spec.group)?.push([id, spec]);
  }

  function change(id: string, value: string) {
    const next = { ...values };
    if (value) next[id] = value;
    else delete next[id];
    if (value && ['aspect_ratio', 'aspect_ratio_factor', 'display_dimensions'].includes(id)) {
      for (const other of ['aspect_ratio', 'aspect_ratio_factor', 'display_dimensions']) {
        if (other !== id) delete next[other];
      }
    }
    if (value && id === 'track_tags') delete next.keep_track_tags;
    if (value && id === 'keep_track_tags') delete next.track_tags;
    onChange(next);
  }

  async function readFile(id: string, file: File) {
    try {
      if (file.size > 262144) throw new Error('Choose a text file smaller than 256 KiB.');
      change(id, await file.text());
      setError('');
    } catch (reason) {
      setError(String(reason instanceof Error ? reason.message : reason));
    }
  }

  return <div className="advanced-track-options" aria-label="MKVToolNix track options">
    {[...groups.entries()].map(([group, specs]) => <details key={group} open={specs.some(([name]) => !!values[name]) || undefined}>
      <summary>{group}</summary>
      <div className="property-fields">{specs.map(([id, spec]) => <div className="track-option" key={id}>
        <label className="field">{spec.label}
          {spec.choices.length ? <select aria-label={spec.label} value={values[id] ?? ''}
            onChange={event => change(id, event.target.value)}>
            <option value="">Preserve or automatic</option>
            {spec.choices.map(value => <option key={value} value={value}>{value.replaceAll('_', ' ')}</option>)}
          </select> : spec.editor === 'text' ? <input value={values[id] ?? ''} placeholder={
            id === 'display_dimensions' ? '1920x1080' : id === 'aspect_ratio' ? '16/9' :
            id === 'default_duration' ? '24000/1001fps' : id === 'sync_factor' ? '1000/1001' : 'Preserve'}
            onChange={event => change(id, event.target.value)} /> :
            <textarea rows={3} spellCheck={false} value={values[id] ?? ''} onChange={event => change(id, event.target.value)} />}
        </label>
        {spec.editor !== 'text' && <label className="field">Load {spec.label.toLowerCase()} from file
          <input type="file" accept={spec.editor === 'xml' ? '.xml,text/xml,application/xml' : '.txt,.csv,text/plain'}
            onChange={event => {
              const file = event.target.files?.[0];
              event.currentTarget.value = '';
              if (file) void readFile(id, file);
            }} />
        </label>}
      </div>)}</div>
    </details>)}
    {error && <p className="error" role="alert">{error}</p>}
  </div>;
}
