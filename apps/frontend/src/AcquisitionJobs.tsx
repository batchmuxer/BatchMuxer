import { isArchivePath, sizeLabel } from './types';
import type { AcquisitionJob } from './types';

export function AcquisitionJobs({ jobs, onUse, onExtract, onCancel }: {
  jobs: AcquisitionJob[];
  onUse: (job: AcquisitionJob) => void;
  onExtract: (path: string) => void;
  onCancel: (job: AcquisitionJob) => void;
}) {
  return <section aria-labelledby="acquisition-jobs-title" className="panel">
    <div className="panel-head"><h2 id="acquisition-jobs-title">Acquisition tasks</h2></div>
    <div className="table-wrap"><table className="acquisition-table">
      <thead><tr><th>Source</th><th>Status</th><th>Progress</th><th>Result</th><th>Actions</th></tr></thead>
      <tbody>{jobs.map(job => {
        const file = job.download?.files[0] ?? (job.result?.files.length === 1 ? job.result.files[0] : null);
        const archive = file && isArchivePath(file.path) ? file.path : null;
        const running = job.state === 'running' || job.state === 'queued';
        const extracted = !!job.result && job.result.files.some(entry => !isArchivePath(entry.path));
        const complete = job.state === 'succeeded';
        const total = job.total_bytes;
        return <tr key={job.id}>
          <td>{job.label}</td>
          <td><span className="task-state" data-state={job.state}>{job.stage}</span></td>
          <td><div className="acquisition-meter" data-state={job.state}>
            {(running || complete || job.completed_bytes > 0) && <progress
              aria-label={`Progress for ${job.label}`}
              max={total || 1} value={total ? Math.min(job.completed_bytes, total) : complete ? 1 : undefined} />}
            <small>{sizeLabel(job.completed_bytes)}{total !== null && ` / ${sizeLabel(total)}`}</small>
          </div></td>
          <td>{job.error ? <span className="task-error">{job.error}</span>
            : job.result ? `${job.result.files.length} staged via ${job.result.method}` : '—'}</td>
          <td><div className="row-actions">
            {extracted && <button type="button" onClick={() => onUse(job)}>Add staged sources</button>}
            {archive && !running && !extracted && <button type="button" onClick={() => onExtract(archive)}>
              {job.download ? 'Retry extraction' : 'Extract staged archive'}
            </button>}
            {running && <button type="button" disabled={job.cancel_requested} onClick={() => onCancel(job)}>
              {job.cancel_requested ? 'Cancelling…' : 'Cancel acquisition'}
            </button>}
          </div></td>
        </tr>;
      })}</tbody>
    </table></div>
    {!jobs.length && <p className="empty">No acquisition tasks</p>}
  </section>;
}
