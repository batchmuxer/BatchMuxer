import { useState } from 'react';
import type { AudioSettings } from './types';

type Preset = { name: string; codec: string; settings: AudioSettings };
const qualityRange: Record<string, [number, number]> = { aac: [0.1, 5], flac: [0, 12], vorbis: [-1, 10], mp3: [0, 9] };
const preferenceKey = 'batchmuxer-audio-presets';

export function AudioControls({ codec, settings, onChange }: {
  codec: string;
  settings: AudioSettings;
  onChange: (settings: AudioSettings) => void;
}) {
  const [presets, setPresets] = useState<Preset[]>(() => {
    try {
      const stored: unknown = JSON.parse(localStorage.getItem(preferenceKey) ?? '[]');
      return Array.isArray(stored) ? stored.filter((item): item is Preset =>
        !!item && typeof item.name === 'string' && typeof item.codec === 'string' && !!item.settings) : [];
    } catch {
      return [];
    }
  });
  const [name, setName] = useState('');
  const [presetIndex, setPresetIndex] = useState('');
  const range = qualityRange[codec];
  const forCodec = presets.filter(preset => preset.codec === codec);
  const chosenPreset = presetIndex === '' ? undefined : forCodec[Number(presetIndex)];
  const showBitrate = codec !== 'flac' && codec !== 'pcm' && !(codec === 'mp3' && settings.rate_control === 'vbr');
  const showQuality = range && !(codec === 'mp3' && settings.rate_control === 'cbr');

  function numeric(field: keyof AudioSettings, value: string) {
    const next = { ...settings, [field]: value === '' ? null : Number(value) };
    if (value !== '' && field === 'quality') next.bitrate_kbps = null;
    if (value !== '' && field === 'bitrate_kbps') next.quality = null;
    onChange(next);
  }

  function save() {
    const label = name.trim();
    if (!label) return;
    const next = [...presets.filter(preset => preset.name !== label || preset.codec !== codec), { name: label, codec, settings }];
    localStorage.setItem(preferenceKey, JSON.stringify(next));
    setPresets(next);
    setName('');
    setPresetIndex('');
  }

  return <fieldset className="audio-controls">
    <legend>Encoder settings</legend>
    {showBitrate && <label className="field">Bitrate (kb/s)
      <input type="number" min={16} max={1536} value={settings.bitrate_kbps ?? ''} onChange={event => numeric('bitrate_kbps', event.target.value)} />
    </label>}
    {showQuality && <label className="field">{codec === 'flac' ? 'Compression level' : 'Encoder quality'}
      <input type="number" min={range[0]} max={range[1]} step={codec === 'flac' ? 1 : 0.1} value={settings.quality ?? ''}
        onChange={event => numeric('quality', event.target.value)} />
    </label>}
    {(codec === 'opus' || codec === 'mp3') && <label className="field">Rate control
      <select value={settings.rate_control ?? ''} onChange={event => onChange({ ...settings,
        rate_control: (event.target.value || null) as AudioSettings['rate_control'],
        bitrate_kbps: codec === 'mp3' && event.target.value === 'vbr' ? null : settings.bitrate_kbps,
        quality: codec === 'mp3' && event.target.value === 'cbr' ? null : settings.quality })}>
        <option value="">Encoder default</option><option value="cbr">CBR</option><option value="vbr">VBR</option>
        {codec === 'opus' && <option value="constrained">Constrained VBR</option>}
      </select>
    </label>}
    <label className="field">Channels (downmix)
      <input type="number" min={1} max={codec === 'mp3' ? 2 : codec === 'ac3' || codec === 'eac3' ? 6 : 8}
        value={settings.channels ?? ''} onChange={event => numeric('channels', event.target.value)} />
    </label>
    <label className="field">Sample rate (Hz)
      <input type="number" min={8000} max={192000} value={settings.sample_rate ?? ''} onChange={event => numeric('sample_rate', event.target.value)} />
    </label>
    <label className="field">Gain (dB)
      <input type="number" min={-60} max={30} step={0.1} value={settings.gain_db ?? ''} onChange={event => numeric('gain_db', event.target.value)} />
    </label>
    <details><summary>Filters and advanced options</summary>
      <label className="field">High-pass cutoff (Hz)
        <input type="number" min={10} max={24000} value={settings.highpass_hz ?? ''} onChange={event => numeric('highpass_hz', event.target.value)} />
      </label>
      <label className="field">Low-pass cutoff (Hz)
        <input type="number" min={10} max={24000} value={settings.lowpass_hz ?? ''} onChange={event => numeric('lowpass_hz', event.target.value)} />
      </label>
      {codec === 'opus' && <>
        <label className="field">Opus application<select value={settings.opus_application ?? ''}
          onChange={event => onChange({ ...settings, opus_application: (event.target.value || null) as AudioSettings['opus_application'] })}>
          <option value="">Encoder default</option><option value="audio">Audio</option><option value="voip">Speech</option><option value="lowdelay">Low delay</option>
        </select></label>
        <label className="field">Opus frame duration (ms)<select value={settings.opus_frame_ms ?? ''} onChange={event => numeric('opus_frame_ms', event.target.value)}>
          <option value="">Encoder default</option>{[2.5, 5, 10, 20, 40, 60].map(value => <option key={value} value={value}>{value}</option>)}
        </select></label>
      </>}
    </details>
    <details><summary>Encoder presets</summary>
      <label className="field">Saved preset<select value={presetIndex} onChange={event => setPresetIndex(event.target.value)}>
        <option value="">Choose a preset</option>{forCodec.map((preset, index) => <option key={preset.name} value={index}>{preset.name}</option>)}
      </select></label>
      <button type="button" disabled={!chosenPreset} onClick={() => {
        if (chosenPreset) onChange(chosenPreset.settings);
      }}>Apply preset</button>
      <label className="field">Preset name<input value={name} onChange={event => setName(event.target.value)} /></label>
      <button type="button" disabled={!name.trim()} onClick={save}>Save preset</button>
    </details>
  </fieldset>;
}
