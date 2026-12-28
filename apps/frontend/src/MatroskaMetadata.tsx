import { useState } from 'react';
import type { EditableMetadata } from './types';

export function MatroskaMetadata({ scope, value, onChange }: {
  scope: string;
  value: EditableMetadata;
  onChange: (value: EditableMetadata) => void;
}) {
  const [tagName, setTagName] = useState('');
  const [tagValue, setTagValue] = useState('');
  const [editing, setEditing] = useState<string | null>(null);

  const tags = value.extra_tags ?? [];
  const removed = value.remove_tags ?? [];
  const name = tagName.trim().toUpperCase();
  const valid = /^[A-Z][A-Z0-9_]{0,79}$/.test(name);
  const titleMode = value.container_title == null ? 'inherit' : value.container_title === '' ? 'clear' : 'custom';
  // An empty text field remains editable after choosing Custom or clearing its value.
  const [editingTitle, setEditingTitle] = useState(false);

  function applyTag(omit: boolean) {
    if (!valid) return;
    onChange({
      ...value,
      extra_tags: [...tags.filter(tag => tag.name !== name && (omit || tag.name !== editing)),
        ...(omit ? [] : [{ name, value: tagValue }])],
      remove_tags: [...removed.filter(tag => tag !== name), ...(omit ? [name] : [])],
    });
    setTagName('');
    setTagValue('');
    setEditing(null);
  }

  return <div className="matroska-metadata">
    <div className="inline-form">
      <label className="field">{scope} container title mode
        <select aria-label={`${scope} container title mode`} value={editingTitle ? 'custom' : titleMode} onChange={event => {
          const mode = event.target.value;
          setEditingTitle(mode === 'custom');
          const containerTitle = mode === 'inherit' ? null : mode === 'clear' ? '' : (value.container_title ?? '');
          onChange({ ...value, container_title: containerTitle });
        }}>
          <option value="inherit">Use default title</option>
          <option value="custom">Set title</option>
          <option value="clear">Clear title</option>
        </select>
      </label>
      {(editingTitle || titleMode === 'custom') && <label className="field">{scope} container title
        <input maxLength={500} value={value.container_title ?? ''}
          onChange={event => onChange({ ...value, container_title: event.target.value })} />
      </label>}
    </div>
    <div className="table-wrap"><table aria-label={`${scope} MKV tags`}>
      <thead><tr><th scope="col">MKV tag</th><th scope="col">Value</th><th scope="col">Action</th></tr></thead>
      <tbody>{tags.map(tag => <tr key={tag.name}>
        <th scope="row">{tag.name}</th><td className="tag-value">{tag.value}</td>
        <td className="row-actions">
          <button type="button" onClick={() => { setTagName(tag.name); setTagValue(tag.value); setEditing(tag.name); }}>Edit {tag.name}</button>
          <button type="button" onClick={() => onChange({ ...value, extra_tags: tags.filter(item => item.name !== tag.name) })}>Reset {tag.name}</button>
        </td>
      </tr>)}
      {removed.filter(name => !tags.some(tag => tag.name === name)).map(tag => <tr key={tag}>
        <th scope="row">{tag}</th><td>Omitted</td>
        <td><button type="button" onClick={() => onChange({ ...value, remove_tags: removed.filter(item => item !== tag) })}>Restore {tag}</button></td>
      </tr>)}</tbody>
    </table></div>
    <div className="inline-form">
      <label className="field">{scope} tag name <input maxLength={80} value={tagName} placeholder="DESCRIPTION"
        onChange={event => setTagName(event.target.value)} /></label>
      <label className="field">{scope} tag value <textarea rows={1} maxLength={16000} value={tagValue}
        onChange={event => setTagValue(event.target.value)} /></label>
      <button type="button" disabled={!valid} onClick={() => applyTag(false)}>Set tag</button>
      <button type="button" disabled={!valid} onClick={() => applyTag(true)}>Omit tag</button>
    </div>
  </div>;
}
