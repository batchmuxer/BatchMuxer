import { sizeLabel } from './types';
import type { AcquisitionJob } from './types';

export function AcquisitionJobs({ jobs, onUse, onExtract, onCancel }: {
  jobs: AcquisitionJob[];
  onUse: (job: AcquisitionJob) => void;
  onExtract: (path: string) => void;
  onCancel: (job: AcquisitionJob) => void;
}) {
  return <section aria-labelledby="acquisition-jobs-title" className="panel">
    <div className="panel-head"><h2 id="acquisition-jobs-title">Acquisition tasks</h2></div>
    <div className="table-wrap"><table>
      <thead><tr><th>Source</th><th>Stage</th><th>Progress</th><th>Result</th><th>Actions</th></tr></thead>
      <tbody>{jobs.map(job => {
        const file = job.download?.files[0] ?? (job.result?.files.length === 1 ? job.result.files[0] : null);
        const archive = file && /\.(zip|7z|rar|tar|gz|bz2|xz)$/i.test(file.path) ? file.path : null;
        const running = job.state === 'running' || job.state === 'queued';
        return <tr key={job.id}>
          <td>{job.label}</td>
          <td>{job.stage}</td>
          <td>{sizeLabel(job.completed_bytes)}{job.total_bytes !== null && ` / ${sizeLabel(job.total_bytes)}`}</td>
          <td>{job.error || (job.result ? `${job.result.files.length} staged via ${job.result.method}` : '—')}</td>
          <td><div className="row-actions">
            {job.result && <button type="button" onClick={() => onUse(job)}>Add staged sources</button>}
            {archive && !job.download && <button type="button" onClick={() => onExtract(archive)}>Use downloaded archive</button>}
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
