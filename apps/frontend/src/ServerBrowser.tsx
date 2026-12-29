import { useEffect, useRef, useState } from 'react';
import type { Api } from './api';
import { basename } from './types';

type Entry = { path: string; kind: 'directory' | 'file' };
type Listing = { path: string | null; parent: string | null; entries: Entry[]; next_offset: number | null };

export function ServerBrowser({ api, foldersOnly, filesOnly = false, single = false, onSelect, onClose }: {
  api: Api;
  foldersOnly: boolean;
  filesOnly?: boolean;
  single?: boolean;
  onSelect: (paths: string[]) => void;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [location, setLocation] = useState({ path: null as string | null, offset: 0 });
  const [listing, setListing] = useState<Listing | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [error, setError] = useState('');

  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => element?.close();
  }, []);

  useEffect(() => {
    let active = true;
    const query = new URLSearchParams({ directories_only: String(foldersOnly), offset: String(location.offset) });
    if (location.path !== null) query.set('path', location.path);
    api.request<Listing>(`/api/files?${query}`).then(value => {
      if (active) setListing(value);
    }).catch(reason => {
      if (active) setError(reason instanceof Error ? reason.message : String(reason));
    });
    return () => { active = false; };
  }, [api, foldersOnly, location]);

  function browse(path: string | null, offset = 0) {
    setListing(null);
    setError('');
    setLocation({ path, offset });
  }

  function toggle(path: string) {
    setSelected(previous => {
      const next = new Set(single ? [] : previous);
      if (previous.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });
  }

  const current = listing?.path;
  return <dialog className="server-browser" ref={dialog} onCancel={onClose} aria-labelledby="server-browser-title">
    <div className="panel-head">
      <h2 id="server-browser-title">{foldersOnly ? 'Choose a server directory' : 'Browse server media'}</h2>
      <button type="button" onClick={onClose} aria-label="Close browser">×</button>
    </div>
    <div className="browser-toolbar">
      <button type="button" onClick={() => browse(null)} disabled={location.path === null}>Media roots</button>
      <button type="button" onClick={() => browse(listing?.parent ?? null)} disabled={location.path === null}>Up</button>
      <span title={location.path ?? undefined}>{location.path ?? 'Authorized locations'}</span>
    </div>
    {error && <p className="error" role="alert">{error}</p>}
    {!listing && !error && <p role="status">Listing directory…</p>}
    {listing && <div className="server-browser-list table-wrap">
      <table>
        <thead><tr>{!foldersOnly && <th scope="col">Use</th>}<th scope="col">Name</th><th scope="col">Type</th></tr></thead>
        <tbody>{listing.entries.map(entry => <tr key={entry.path}>
          {!foldersOnly && <td>{(!filesOnly || entry.kind === 'file') && <input type="checkbox" checked={selected.has(entry.path)}
            onChange={() => toggle(entry.path)} aria-label={`Use ${basename(entry.path) || entry.path}`} />}</td>}
          <td>{entry.kind === 'directory'
            ? <button className="link-button" type="button" title={entry.path} onClick={() => browse(entry.path)}>{basename(entry.path) || entry.path}</button>
            : <span title={entry.path}>{basename(entry.path)}</span>}</td>
          <td>{entry.kind === 'directory' ? 'Directory' : 'File'}</td>
        </tr>)}</tbody>
      </table>
      {listing.entries.length === 0 && <p className="empty">This directory has no matching entries.</p>}
    </div>}
    <div className="browser-toolbar">
      {location.offset > 0 && <button type="button" onClick={() => browse(location.path, location.offset - 100)}>Previous page</button>}
      {listing?.next_offset != null && <button type="button" onClick={() => browse(location.path, listing.next_offset!)}>Next page</button>}
      <div className="spacer" />
      {!foldersOnly && !filesOnly && <button type="button" onClick={() => current && onSelect([current])} disabled={!current}>Use current directory</button>}
      <button type="button" className="primary" disabled={foldersOnly ? !current : !selected.size}
        onClick={() => onSelect(foldersOnly && current ? [current] : [...selected])}>
        {foldersOnly ? 'Use this directory' : `Add selected (${selected.size})`}
      </button>
    </div>
  </dialog>;
}
