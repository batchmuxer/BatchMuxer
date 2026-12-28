import { basename } from './types';
import type { AttachmentSetting } from './types';

export function AttachmentsWorkspace({ attachments, onChange, onBrowse }: {
  attachments: AttachmentSetting[];
  onChange: (value: AttachmentSetting[]) => void;
  onBrowse: () => void;
}) {
  function change(index: number, update: Partial<AttachmentSetting>) {
    onChange(attachments.map((attachment, position) => index === position ? { ...attachment, ...update } : attachment));
  }

  return <section className="panel" aria-labelledby="external-attachments-heading">
    <div className="panel-head"><h2 id="external-attachments-heading">Attachments to add</h2>
      <button type="button" onClick={onBrowse}>Add attachments</button>
    </div>
    {attachments.length ? <div className="table-wrap"><table aria-label="Output attachments">
      <thead><tr><th>File</th><th>Attachment name</th><th>MIME type</th><th>Description</th><th>Action</th></tr></thead>
      <tbody>{attachments.map((item, index) => <tr key={item.path}>
        <td title={item.path}>{basename(item.path)}</td>
        <td><input aria-label={`Attachment ${index + 1} name`} value={item.name}
          onChange={event => change(index, { name: event.target.value })} /></td>
        <td><input aria-label={`Attachment ${index + 1} MIME type`} value={item.mime_type}
          onChange={event => change(index, { mime_type: event.target.value })} /></td>
        <td><input aria-label={`Attachment ${index + 1} description`} value={item.description ?? ''}
          onChange={event => change(index, { description: event.target.value || null })} /></td>
        <td><button type="button" onClick={() => onChange(attachments.filter(value => value.path !== item.path))}>Remove</button></td>
      </tr>)}</tbody>
    </table></div> : <p className="empty">No external attachments selected.</p>}
    <p className="empty">Select source-embedded attachments in the Tracks tab.</p>
  </section>;
}
