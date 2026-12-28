import { useEffect, useState } from 'react';
import type { MouseEvent, ReactNode } from 'react';

export const workspaces = [
  ['sources', 'Sources'], ['matching', 'Matching'],
  ['tracks', 'Multiplexer'], ['metadata', 'Metadata'], ['output', 'Output'],
  ['review', 'Review'], ['queue', 'Queue'],
] as const;
export type View = typeof workspaces[number][0];

export function WorkspaceFrame({ view, onNavigate, onRefresh, onDisconnect, onBrowse, onNew, onImport, onExport, busy, batchName, destination,
  onDestination, onReview, onBrowseDestination, readiness, warnings, episodeCount, sourceCount, activeJobs, children }: {
    view: View;
    onNavigate: (view: View) => void;
    onRefresh: () => void;
    onDisconnect: () => void;
    onBrowse: () => void;
    onNew: () => void;
    onImport: () => void;
    onExport: () => void;
    busy: boolean;
    batchName?: string;
    destination: string;
    onDestination: (path: string) => void;
    onReview: () => void;
    onBrowseDestination: () => void;
    readiness: string;
    warnings: number;
    episodeCount: number | null;
    sourceCount: number;
    activeJobs: number;
    children: ReactNode;
  }) {
  const [theme, setTheme] = useState<'light' | 'dark'>(() => window.localStorage.getItem('batchmuxer-theme') === 'dark' ? 'dark' : 'light');

  useEffect(() => {
    window.localStorage.setItem('batchmuxer-theme', theme);
  }, [theme]);

  useEffect(() => {
    function shortcut(event: KeyboardEvent) {
      if (!(event.ctrlKey || event.metaKey) || busy) return;
      const key = event.key.toLowerCase();
      if (key === 's') {
        event.preventDefault();
        onExport();
      } else if (key === 'o') {
        event.preventDefault();
        onImport();
      }
    }
    window.addEventListener('keydown', shortcut);
    return () => window.removeEventListener('keydown', shortcut);
  }, [onExport, onImport, busy]);

  function fromMenu(event: MouseEvent<HTMLButtonElement>, action: () => void) {
    event.currentTarget.closest('details')?.removeAttribute('open');
    action();
  }

  return <div className="workspace-frame" data-theme={theme}>
    <header className="workspace-chrome">
      <div className="menu-bar">
        <strong className="utility-brand">BatchMuxer</strong>
        <details className="workspace-menu"><summary>File</summary><div className="menu-items">
          <button type="button" disabled={busy} onClick={event => fromMenu(event, onNew)}>New</button>
          <button type="button" disabled={busy} onClick={event => fromMenu(event, onImport)}>Import settings…</button>
          <button type="button" disabled={busy} onClick={event => fromMenu(event, onExport)}>Export settings…</button>
          <button type="button" disabled={busy} onClick={event => fromMenu(event, onRefresh)}>Refresh from service</button>
          <button type="button" disabled={busy} onClick={event => fromMenu(event, onDisconnect)}>Disconnect</button>
        </div></details>
        <details className="workspace-menu"><summary>Sources</summary><div className="menu-items">
          <button type="button" onClick={event => fromMenu(event, onBrowse)}>Add files or directories</button>
          <button type="button" onClick={event => fromMenu(event, () => onNavigate('sources'))}>Manage sources</button>
        </div></details>
        <div className="spacer" />
        <button type="button" onClick={() => setTheme(theme === 'light' ? 'dark' : 'light')}>{theme === 'light' ? 'Dark theme' : 'Light theme'}</button>
      </div>
      <nav className="workspace-nav" aria-label="Workspaces">
        {workspaces.map(([key, label]) => <button key={key} type="button" aria-current={view === key ? 'page' : undefined}
          onClick={() => onNavigate(key)}>{label}</button>)}
      </nav>
      <div className="batch-toolbar">
        <strong title={batchName}>{batchName || 'BatchMuxer'}</strong>
        <label htmlFor="workspace-destination">Destination</label>
        <input id="workspace-destination" value={destination} onChange={event => onDestination(event.target.value)} />
        <button type="button" onClick={onBrowseDestination}>Choose directory</button>
        <button className="primary" type="button" onClick={onReview}>Review batch</button>
      </div>
    </header>
    <main className="workspace-main">
      <h1 className="workspace-title">{workspaces.find(([key]) => key === view)?.[1]}</h1>
      {children}
    </main>
    <footer className="status-bar" aria-label="Workspace status">
      <span role="status">{readiness}</span>
      <button type="button" onClick={() => onNavigate('matching')}>{warnings} warnings</button>
      {episodeCount !== null && <button type="button" onClick={() => onNavigate('matching')}>{episodeCount} episodes</button>}
      <button type="button" onClick={() => onNavigate('sources')}>{sourceCount} {sourceCount === 1 ? 'source' : 'sources'}</button>
      <button type="button" onClick={() => onNavigate('queue')}>{activeJobs} active jobs</button>
    </footer>
  </div>;
}
