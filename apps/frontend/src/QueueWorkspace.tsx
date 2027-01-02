import { useState } from 'react';
import { basename } from './types';
import type { Job } from './types';

const stages: Record<string, string> = {
  queued: 'Queued', starting: 'Starting', identify: 'Checking sources', isolate: 'Isolating track',
  encode: 'Encoding audio', mux: 'Assembling MKV', extract: 'Extracting track',
  copy_source: 'Copying source', edit_metadata: 'Editing metadata',
  validate: 'Validating output', publish: 'Publishing', complete: 'Published',
  succeeded: 'Published', failed: 'Failed', cancelled: 'Cancelled',
};
export const isActive = (job: { state: Job['state'] }) => job.state === 'queued' || job.state === 'running';
const tone = (state: Job['state']) => state === 'succeeded' ? 'green' : state === 'failed' ? 'red' : state === 'cancelled' ? 'amber' : 'neutral';

export function QueueWorkspace({ jobs, busy, history = false, onCancel, onLog }: {
  jobs: Job[];
  busy: boolean;
  history?: boolean;
  onCancel: (job: Job) => void;
  onLog: (job: Job) => void;
}) {
  const [batchId, setBatchId] = useState('');
  if (!jobs.length) return <p className="empty">{history ? 'No completed output jobs' : 'No queued jobs'}</p>;

  const groups = new Map<string, Job[]>();
  for (const job of jobs) {
    const group = groups.get(job.plan_id);
    if (group) group.push(job);
    else groups.set(job.plan_id, [job]);
  }
  const currentId = groups.has(batchId) ? batchId : (jobs.find(isActive) ?? jobs[0]).plan_id;
  const batch = groups.get(currentId) ?? [];
  const finished = batch.filter(job => !isActive(job));
  const failed = finished.filter(job => job.state === 'failed').length;
  const cancelled = finished.filter(job => job.state === 'cancelled').length;
  const published = finished.length - failed - cancelled;
  const percent = Math.floor(batch.reduce((total, job) => total + (isActive(job) ? job.progress : 100), 0) / batch.length);
  const complete = finished.length === batch.length;
  const batchState = complete ? (failed ? 'failed' : cancelled ? 'cancelled' : 'succeeded') : 'running';

  return <>
    <section className="panel queue-summary" aria-labelledby="queue-progress-heading">
      <div className="panel-head">
        <h2 id="queue-progress-heading">Batch progress</h2>
        {groups.size > 1 && <select aria-label="Batch to show" value={currentId} onChange={event => setBatchId(event.target.value)}>
          {[...groups.entries()].map(([id, items]) => <option value={id} key={id}>
            {basename(items[0].output_path)} · {items.length} {items.length === 1 ? 'job' : 'jobs'}
          </option>)}
        </select>}
      </div>
      <div className="queue-summary-body">
        <div className="queue-summary-counts" aria-live="polite">
          <strong>{finished.length} of {batch.length} finished</strong>
          <span>{published} published</span>
          {!!failed && <span className="badge red">{failed} failed</span>}
          {!!cancelled && <span className="badge amber">{cancelled} cancelled</span>}
        </div>
        <div className="queue-meter" data-state={batchState}>
          <progress aria-label="Batch completion" value={percent} max={100} /><strong>{percent}%</strong>
        </div>
      </div>
    </section>
    <div className="table-wrap"><table className="queue-table">
      <thead><tr><th>Output</th><th>Operation</th><th>State</th><th>Stage</th><th>Progress</th>{history && <th>Finished</th>}<th>Message</th><th>Actions</th></tr></thead>
      <tbody>{jobs.map(job => <tr key={job.id}>
        <td title={job.output_path}>{basename(job.output_path)}</td>
        <td>{job.operation === 'metadata' ? 'Metadata edit' : job.operation === 'extract' ? 'Extraction' : 'Mux'}</td>
        <td><span className={`badge ${tone(job.state)}`}>{job.state}</span></td>
        <td>{stages[job.stage] ?? job.stage}</td>
        <td><div className="queue-meter" data-state={job.state}>
          <progress value={job.progress} max={100} aria-label={`Progress for ${basename(job.output_path)}`} />
          <span>{job.progress}%</span>
        </div></td>
        {history && <td><time dateTime={job.updated_at}>{new Date(job.updated_at).toLocaleString()}</time></td>}
        <td>{job.error || job.result?.warning || job.message}</td>
        <td><div className="row-actions">
          <button type="button" onClick={() => onLog(job)}>View log</button>
          {isActive(job) && <button type="button" className="danger" disabled={job.cancel_requested || busy}
            onClick={() => onCancel(job)}>{job.cancel_requested ? 'Cancelling…' : 'Cancel job'}</button>}
        </div></td>
      </tr>)}</tbody>
    </table></div>
  </>;
}
