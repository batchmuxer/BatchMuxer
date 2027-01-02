import { isArchivePath, sizeLabel } from './types';
import type { AcquisitionJob } from './types';

export function AcquisitionJobs({ jobs, onUse, onExtract, onCancel, onRemove }: {
  jobs: AcquisitionJob[];
  onUse: (job: AcquisitionJob) => void;
  onExtract: (path: string, volumes?: string[]) => void;
  onCancel: (job: AcquisitionJob) => void;
  onRemove: (job: AcquisitionJob) => void;
}) {
  return <section aria-labelledby="acquisition-jobs-title" className="panel">
    <div className="panel-head"><h2 id="acquisition-jobs-title">Acquisition tasks</h2></div>
    <div className="table-wrap"><table className="acquisition-table">
      <thead><tr><th>Source</th><th>Status</th><th>Progress</th><th>Result</th><th>Actions</th></tr></thead>
      <tbody>{jobs.map(job => {
        const downloaded = job.download?.files ?? job.result?.files ?? [];
        const archive = downloaded.find(file => isArchivePath(file.path) && file.path.split(/[\\/]/).at(-1) === job.label)
          ?? downloaded.find(file => isArchivePath(file.path));
        const volumes = archive && downloaded.every(file => isArchivePath(file.path))
          ? downloaded.filter(file => file !== archive).map(file => file.path) : [];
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
            <small>{sizeLabel(job.completed_bytes)}{total !== null && ` / ${sizeLabel(total)}`}
              {job.bytes_per_second != null && ` · ${job.bytes_per_second < 1024
                ? `${job.bytes_per_second} B` : sizeLabel(job.bytes_per_second)}/s`}</small>
          </div></td>
          <td>{job.error ? <span className="task-error">{job.error}</span>
            : job.result ? `${job.result.files.length} staged via ${job.result.method}` : '—'}</td>
          <td><div className="row-actions">
            {extracted && <button type="button" onClick={() => onUse(job)}>Add staged sources</button>}
            {archive && !running && !extracted && <button type="button" onClick={() => onExtract(archive.path, volumes)}>
              {job.download ? 'Retry extraction' : 'Extract staged archive'}
            </button>}
            {running && <button type="button" disabled={job.cancel_requested} onClick={() => onCancel(job)}>
              {job.cancel_requested ? 'Cancelling…' : 'Cancel acquisition'}
            </button>}
            {!running && <button type="button" title="Remove this entry and keep staged files" onClick={() => onRemove(job)}>Remove</button>}
          </div></td>
        </tr>;
      })}</tbody>
    </table></div>
    {!jobs.length && <p className="empty">No acquisition tasks</p>}
  </section>;
}
