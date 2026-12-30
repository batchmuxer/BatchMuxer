import { useEffect, useState } from 'react';
import type { MouseEvent, ReactNode } from 'react';
import logo from './assets/batchmuxer-logo.png';
import { applyTheme, readTheme } from './theme';

export const workspaces = [
  ['sources', 'Sources'], ['matching', 'Matching'],
  ['tracks', 'Multiplexer'], ['metadata', 'Metadata'], ['output', 'Output'],
  ['review', 'Review'], ['queue', 'Queue'],
] as const;
export type View = typeof workspaces[number][0];

const multiplexerTabs = [
  ['sources', 'Input'], ['matching', 'Matching'], ['tracks', 'Tracks'],
  ['output', 'Output'],
] as const;
const tools = [
  ['tracks', 'Multiplexer', 'tracks'], ['metadata', 'Metadata', 'metadata'],
  ['review', 'Review', 'review'], ['queue', 'Queue', 'queue'],
] as const;

function ToolIcon({ icon }: { icon: typeof tools[number][2] }) {
  const paths = {
    tracks: 'M3 6h18M3 12h18M3 18h18M8 3v6m9 0v6m-7 0v6',
    metadata: 'M4 5h9l7 7-7 7-9-9V5zm4 3h.01',
    review: 'M5 3h10l4 4v14H5zm3 10 3 3 5-6',
    queue: 'M5 5h14v14H5zm3 4h8m-8 3h8m-8 3h8',
  };
  return <svg viewBox="0 0 24 24" width="23" height="23" fill="none" stroke="currentColor"
    strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[icon]} /></svg>;
}

export function WorkspaceFrame({ desktop, view, onNavigate, onRefresh, onDisconnect, onBrowse, onAddFolder, onNew, onImport, onExport, onOpenWeb, busy, batchName, destination,
  onDestination, onReview, onBrowseDestination, readiness, warnings, episodeCount, sourceCount, activeJobs, children }: {
    desktop: boolean;
    view: View;
    onNavigate: (view: View) => void;
    onRefresh: () => void;
    onDisconnect: () => void;
    onBrowse: () => void;
    onAddFolder: () => void;
    onNew: () => void;
    onImport: () => void;
    onExport: () => void;
    onOpenWeb?: () => void;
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
  const inMultiplexer = multiplexerTabs.some(([key]) => key === view);
  const [lastMultiplexer, setLastMultiplexer] = useState<View>('sources');
  useEffect(() => {
    if (inMultiplexer) setLastMultiplexer(view);
  }, [view, inMultiplexer]);

  const [theme, setTheme] = useState(readTheme);

  useEffect(() => {
    applyTheme(theme);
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

  return <div className={`workspace-frame${desktop ? ' desktop-workspace' : ''}`} data-theme={theme}>
    <header className="workspace-chrome">
      <div className="menu-bar">
        <strong className="utility-brand"><img src={logo} alt="" width="24" height="24" />BatchMuxer</strong>
        <details className="workspace-menu"><summary>File</summary><div className="menu-items">
          <button type="button" disabled={busy} onClick={event => fromMenu(event, onNew)}>New</button>
          {desktop && <>
            <button type="button" disabled={busy} onClick={event => fromMenu(event, onBrowse)}>Add files…</button>
            <button type="button" disabled={busy} onClick={event => fromMenu(event, onAddFolder)}>Add folder…</button>
          </>}
          <button type="button" disabled={busy} onClick={event => fromMenu(event, onImport)}>Import settings…</button>
          <button type="button" disabled={busy} onClick={event => fromMenu(event, onExport)}>Export settings…</button>
          {onOpenWeb && <button type="button" disabled={busy} onClick={event => fromMenu(event, onOpenWeb)}>Open WebUI…</button>}
          <button type="button" disabled={busy} onClick={event => fromMenu(event, onRefresh)}>{desktop ? 'Refresh tools and queue' : 'Refresh from service'}</button>
          {!desktop && <button type="button" disabled={busy} onClick={event => fromMenu(event, onDisconnect)}>Disconnect</button>}
        </div></details>
        {!desktop && <details className="workspace-menu"><summary>Multiplexer</summary><div className="menu-items">
          <button type="button" onClick={event => fromMenu(event, onBrowse)}>Add files or directories</button>
          <button type="button" onClick={event => fromMenu(event, () => onNavigate('sources'))}>Manage sources</button>
        </div></details>}
        <div className="spacer" />
        <button type="button" onClick={() => setTheme(theme === 'light' ? 'dark' : 'light')}>{theme === 'light' ? 'Dark theme' : 'Light theme'}</button>
      </div>
    </header>
    <div className="workspace-body">
      {!desktop && <nav className="tool-rail" aria-label="Workspaces">
        {tools.map(([key, label, icon]) => <button key={key} type="button"
          aria-current={(key === 'tracks' ? inMultiplexer : view === key) ? 'page' : undefined}
          onClick={() => onNavigate(key === 'tracks' ? lastMultiplexer : key)}>
          <ToolIcon icon={icon} /><span>{label}</span>
        </button>)}
      </nav>}
      <main className="workspace-main">
        {desktop && <nav className="workspace-nav" aria-label="Batch workspaces">
          {workspaces.map(([key, label]) => <button key={key} type="button" aria-current={view === key ? 'page' : undefined}
            onClick={() => onNavigate(key)}>{key === 'sources' ? 'Input' : key === 'tracks' ? 'Tracks' : label}</button>)}
        </nav>}
        {!desktop && inMultiplexer && <nav className="workspace-nav" aria-label="Multiplexer tabs">
          {multiplexerTabs.map(([key, label]) => <button key={key} type="button" aria-current={view === key ? 'page' : undefined}
            onClick={() => onNavigate(key)}>{label}</button>)}
        </nav>}
        <h1 className="workspace-title">{workspaces.find(([key]) => key === view)?.[1]}</h1>
        {children}
      </main>
    </div>
    <footer className="workspace-footer">
      <div className="batch-toolbar">
        <strong title={batchName}>{batchName || 'BatchMuxer'}</strong>
        <label htmlFor="workspace-destination">Destination</label>
        <input id="workspace-destination" value={destination} onChange={event => onDestination(event.target.value)} />
        <button type="button" onClick={onBrowseDestination}>Choose directory</button>
        <button className="primary" type="button" onClick={onReview}>Review batch</button>
      </div>
      <div className="status-bar" aria-label="Workspace status">
      <span role="status">{readiness}</span>
      <button type="button" onClick={() => onNavigate('matching')}>{warnings} warnings</button>
      {episodeCount !== null && <button type="button" onClick={() => onNavigate('matching')}>{episodeCount} episodes</button>}
      <button type="button" onClick={() => onNavigate('sources')}>{sourceCount} {sourceCount === 1 ? 'source' : 'sources'}</button>
      <button type="button" onClick={() => onNavigate('queue')}>{activeJobs} active jobs</button>
      </div>
    </footer>
  </div>;
}
