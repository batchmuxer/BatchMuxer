import { exportJson } from './api';
import { basename, trackFlagLabels, trackKey } from './types';
import type { AudioSettings, Choice, StoredPlan, TrackFlag } from './types';

const audioLabels: Record<keyof AudioSettings, string> = {
  bitrate_kbps: 'Bitrate (kb/s)', quality: 'Quality or compression level', rate_control: 'Rate control',
  channels: 'Channels', sample_rate: 'Sample rate (Hz)', gain_db: 'Gain (dB)', highpass_hz: 'High-pass (Hz)',
  lowpass_hz: 'Low-pass (Hz)', opus_application: 'Opus application', opus_frame_ms: 'Opus frame (ms)',
};

function trackSettings(track: Choice) {
  const metadata = [track.language, track.title === '' ? 'Clear track name' : track.title,
    ...(Object.keys(trackFlagLabels) as TrackFlag[]).flatMap(flag => {
      const value = track[flag];
      return value == null ? [] : [`${trackFlagLabels[flag]} ${value ? 'yes' : 'no'}`];
    }),
    track.delay_ms == null ? null : `Delay ${track.delay_ms} ms`,
  ].filter(Boolean);
  const options = (Object.keys(audioLabels) as (keyof AudioSettings)[]).flatMap(key => {
    const value = track.audio_settings?.[key];
    return value == null ? [] : [`${audioLabels[key]} ${value}`];
  });
  return <>{metadata.length ? metadata.join(' · ') : 'Preserve'}
    {options.length > 0 && <small>{options.join(' · ')}</small>}
  </>;
}

export function ReviewPlan({ stored, busy, approver, confirmed, onApprover, onConfirm, onApprove, onEnqueue }: {
  stored: StoredPlan;
  busy: boolean;
  approver: string;
  confirmed: boolean;
  onApprover: (name: string) => void;
  onConfirm: (choice: boolean) => void;
  onApprove: () => void;
  onEnqueue: () => void;
}) {
  const { plan, approval, digest } = stored;
  const metadataOnly = plan.jobs.every(job => job.metadata_edit);
  const encodeCount = plan.jobs.reduce((sum, job) => sum + job.tracks.filter(track => track.action === 'encode').length, 0);
  return <section className="panel" aria-labelledby="review-plan-heading">
    <div className="panel-head">
      <div><h2 id="review-plan-heading">Review exact plan</h2><p>{plan.jobs.length} {plan.jobs.length === 1 ? 'output' : 'outputs'} · {metadataOnly ? 'Metadata edits' : `${encodeCount} audio ${encodeCount === 1 ? 'encode' : 'encodes'}`}</p></div>
      <span className={`badge ${approval ? 'green' : 'amber'}`}>{approval ? 'Approved' : 'Awaiting approval'}</span>
    </div>
    <div className="digest"><span>SHA-256 digest</span><code>{digest}</code></div>
    {plan.jobs.map(job => <details className="plan-job" key={job.id} open={plan.jobs.length === 1 || undefined}>
      <summary>
        <strong>{basename(job.output_path)}</strong>
        <span>{job.metadata_edit ? 'Edit metadata on a copy' : <>{job.extract ? 'Standalone' : 'Matroska'} · {job.tracks.length} {job.tracks.length === 1 ? 'track' : 'tracks'} · {job.tracks.filter(track => track.action === 'encode').length} encode</>}</span>
      </summary>
      <p className="plan-meta" title={job.output_path}>{job.output_path}</p>
      {job.metadata_edit ? <div className="plan-meta">
        <div><strong>Source</strong> {job.metadata_edit.source_path}</div>
        <div><strong>Global tags</strong> {job.metadata_edit.tags_mode}</div>
        {job.metadata_edit.tracks.map(track => <div key={track.number}>
          <strong>Track #{track.number}</strong> {[
            track.name === '' ? 'Clear name' : track.name, track.language,
            track.default == null ? null : `Default ${track.default ? 'yes' : 'no'}`,
            track.forced == null ? null : `Forced ${track.forced ? 'yes' : 'no'}`,
          ].filter(Boolean).join(' · ')}
        </div>)}
      </div> : <div className="table-wrap"><table aria-label={`Tracks for ${basename(job.output_path)}`}>
        <thead><tr><th scope="col">Order</th><th scope="col">Input / stream</th><th scope="col">Kind</th><th scope="col">Action</th><th scope="col">Settings</th></tr></thead>
        <tbody>{job.tracks.map((track, index) => <tr key={trackKey(track.source_path, track.stream_index)}>
          <td>{index + 1}</td><td title={track.source_path}>{basename(track.source_path)} #{track.stream_index}</td><td>{track.kind}</td>
          <td>{track.action === 'copy' ? 'Copy' : `Encode ${track.audio_codec?.toUpperCase()}`}</td><td>{job.extract && !track.audio_settings ? 'Native file' : <>
              {trackSettings(track)}
              {Object.entries(track.mux_options ?? {}).map(([key, value]) => <small key={key}>
                {key.replaceAll('_', ' ')} · {['timestamps', 'track_tags'].includes(key) ? `${value.length} characters` : value}
              </small>)}
            </>}</td>
        </tr>)}</tbody>
      </table></div>}
      {job.title !== null && <p className="plan-meta"><strong>Container title</strong> {job.title || 'Empty'}</p>}
      {job.tags.length > 0 && <div className="plan-meta">{job.tags.map(tag => <div key={tag.name}><strong>{tag.name}</strong> {tag.value}</div>)}</div>}
      {job.global_tags_xml && <details className="plan-meta"><summary>Global tags XML</summary>
        <pre>{job.global_tags_xml}</pre></details>}
      {!!job.selection_notes?.length && <ul className="plan-meta">{job.selection_notes.map(note => <li key={note}>{note}</li>)}</ul>}
      {job.attachments.length > 0 && <div className="plan-meta"><strong>External attachments</strong>
        {job.attachments.map(item => <div key={item.name}>{item.name} · {item.mime_type} · {item.source.path}</div>)}
      </div>}
    </details>)}
    <div className="row-actions plan-meta"><button type="button" onClick={() => exportJson(plan, metadataOnly ? 'metadata-review.json' : 'mux-plan.json')}>Download output review</button></div>
    {approval ? <div className="approval-box">
      <span className="badge green">Approved by {approval.approved_by}</span>
      <button type="button" className="primary" disabled={busy} onClick={onEnqueue}>Enqueue approved jobs</button>
    </div> : <div className="approval-box">
      <label className="field">Approved by<input value={approver} onChange={event => onApprover(event.target.value)} /></label>
      <label className="check-row"><input type="checkbox" checked={confirmed} onChange={event => onConfirm(event.target.checked)} />
        {metadataOnly ? 'I reviewed the exact destination files and metadata changes.' : 'I reviewed the exact output paths and track choices in this plan.'}
      </label>
      <button type="button" className="primary" disabled={busy || !confirmed || !approver.trim()} onClick={onApprove}>Approve exact plan</button>
    </div>}
  </section>;
}
