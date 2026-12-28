import { useRef, useState } from 'react';
import type { EditableMetadata, Tag } from './types';
import { FormatTokens, insertToken } from './FormatTokens';

export function MatroskaMetadata({ scope, value, onChange, series = false, defaultTitle = 'Use movie title', inherited = [] }: {
  scope: string;
  value: EditableMetadata;
  onChange: (value: EditableMetadata) => void;
  series?: boolean;
  defaultTitle?: string;
  inherited?: Tag[];
}) {
  const [xmlError, setXmlError] = useState('');
  const [tagName, setTagName] = useState('');
  const [tagValue, setTagValue] = useState('');
  const [editing, setEditing] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState(false);
  const [tokenField, setTokenField] = useState<'title' | 'tag'>('tag');
  const titleInput = useRef<HTMLInputElement>(null);
  const tagInput = useRef<HTMLTextAreaElement>(null);

  const tags = value.extra_tags ?? [];
  const removed = value.remove_tags ?? [];
  const name = tagName.trim().toUpperCase();
  const valid = /^[A-Z][A-Z0-9_]{0,79}$/.test(name);
  const titleMode = value.container_title == null ? 'inherit' : value.container_title === '' ? 'clear' : 'custom';
  const showTitle = editingTitle || titleMode === 'custom';

  function omitTag(tag: string) {
    onChange({ ...value, extra_tags: tags.filter(item => item.name !== tag),
      remove_tags: [...removed.filter(item => item !== tag), tag] });
  }

  function applyTag(omit: boolean) {
    if (!valid) return;
    if (omit) omitTag(name);
    else onChange({
      ...value,
      extra_tags: [...tags.filter(tag => tag.name !== name && tag.name !== editing), { name, value: tagValue }],
      remove_tags: removed.filter(tag => tag !== name),
    });
    setTagName('');
    setTagValue('');
    setEditing(null);
  }

  function editTag(tag: Tag) {
    setTagName(tag.name);
    setTagValue(tag.value);
    setEditing(tag.name);
    setTokenField('tag');
    tagInput.current?.focus();
  }

  function insert(token: string) {
    if (showTitle && tokenField === 'title')
      insertToken(value.container_title ?? '', token, titleInput.current, container_title => onChange({ ...value, container_title }));
    else insertToken(tagValue, token, tagInput.current, setTagValue);
  }

  const inheritedRows = inherited.filter(tag => !removed.includes(tag.name) && !tags.some(item => item.name === tag.name));

  async function loadXml(file: File) {
    try {
      if (file.size > 262144) throw new Error('Choose a tag XML file smaller than 256 KiB.');
      onChange({ ...value, global_tags_xml: await file.text() });
      setXmlError('');
    } catch (reason) {
      setXmlError(reason instanceof Error ? reason.message : String(reason));
    }
  }

  return <div className="matroska-metadata">
    <div className="inline-form">
      <label className="field">{scope} container title mode
        <select aria-label={`${scope} container title mode`} value={editingTitle ? 'custom' : titleMode} onChange={event => {
          const mode = event.target.value;
          setEditingTitle(mode === 'custom');
          if (mode === 'custom') setTokenField('title');
          const container_title = mode === 'inherit' ? null : mode === 'clear' ? '' : (value.container_title ?? '');
          onChange({ ...value, container_title });
        }}>
          <option value="inherit">{defaultTitle}</option>
          <option value="custom">Set title</option>
          <option value="clear">Clear title</option>
        </select>
      </label>
      {showTitle && <label className="field">{scope} container title
        <input ref={titleInput} maxLength={500} value={value.container_title ?? ''} onFocus={() => setTokenField('title')}
          onChange={event => onChange({ ...value, container_title: event.target.value })} />
      </label>}
      <label className="check-row"><input type="checkbox" checked={value.format_tokens ?? false}
        onChange={event => onChange({ ...value, format_tokens: event.target.checked })} /> Format title and tag values</label>
    </div>
    {value.format_tokens && <div className="form token-editor">
      <small>Insert into {showTitle && tokenField === 'title' ? 'the container title' : 'the tag value'}. Use {'{{ and }}'} for literal braces.</small>
      <FormatTokens series={series} onInsert={insert} />
    </div>}
    {!!(tags.length || removed.length || inheritedRows.length) && <div className="table-wrap"><table aria-label={`${scope} MKV tags`}>
      <thead><tr><th scope="col">MKV tag</th><th scope="col">Value</th><th scope="col">Action</th></tr></thead>
      <tbody>{tags.map(tag => <tr key={tag.name}>
        <th scope="row">{tag.name}</th><td className="tag-value">{tag.value}</td>
        <td><div className="row-actions">
          <button type="button" onClick={() => editTag(tag)}>Edit {tag.name}</button>
          <button type="button" onClick={() => onChange({ ...value, extra_tags: tags.filter(item => item.name !== tag.name) })}>Reset {tag.name}</button>
        </div></td>
      </tr>)}
      {inheritedRows.map(tag => <tr key={tag.name}>
        <th scope="row">{tag.name}<small>From batch</small></th><td className="tag-value">{tag.value}</td>
        <td><div className="row-actions">
          <button type="button" onClick={() => editTag(tag)}>Override {tag.name}</button>
          <button type="button" onClick={() => omitTag(tag.name)}>Omit {tag.name}</button>
        </div></td>
      </tr>)}
      {removed.filter(name => !tags.some(tag => tag.name === name)).map(tag => <tr key={tag}>
        <th scope="row">{tag}</th><td>Omitted</td>
        <td><button type="button" onClick={() => onChange({ ...value, remove_tags: removed.filter(item => item !== tag) })}>Restore {tag}</button></td>
      </tr>)}</tbody>
    </table></div>}
    <details className="global-tags-editor" open={value.global_tags_xml ? true : undefined}>
      <summary>Global tags XML</summary>
      <label className="field">Load {scope} global tags XML
        <input type="file" accept=".xml,text/xml,application/xml" onChange={event => {
          const file = event.currentTarget.files?.[0];
          event.currentTarget.value = '';
          if (file) void loadXml(file);
        }} />
      </label>
      <label className="field">{scope} global tags XML
        <textarea rows={7} spellCheck={false} placeholder="<Tags>…</Tags>" value={value.global_tags_xml ?? ''}
          onChange={event => onChange({ ...value, global_tags_xml: event.target.value })} />
      </label>
      <div className="row-actions">
        {inherited.length > 0 || /^S\d+E\d+$/.test(scope) ? <button type="button"
          onClick={() => onChange({ ...value, global_tags_xml: null })}>Inherit batch XML</button> : null}
        <button type="button" onClick={() => onChange({ ...value, global_tags_xml: '' })}>Clear XML</button>
      </div>
      <small>MKVToolNix XML supports nested tags, languages, target levels and inline binary values.</small>
      {xmlError && <p className="error" role="alert">{xmlError}</p>}
    </details>
    <div className="inline-form">
      <label className="field">{scope} tag name <input maxLength={80} value={tagName} placeholder="DESCRIPTION"
        onChange={event => setTagName(event.target.value)} /></label>
      <label className="field">{scope} tag value <textarea ref={tagInput} rows={1} maxLength={16000}
        value={tagValue} onFocus={() => setTokenField('tag')} onChange={event => setTagValue(event.target.value)} /></label>
      <button type="button" disabled={!valid} onClick={() => applyTag(false)}>Set tag</button>
      <button type="button" disabled={!valid} onClick={() => applyTag(true)}>Omit tag</button>
    </div>
  </div>;
}
