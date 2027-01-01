import { useEffect, useRef, useState } from 'react';
import type { CSSProperties, MouseEvent, ReactNode } from 'react';
import logo from './assets/batchmuxer-logo.png';
import { applyTheme, readTheme } from './theme';

export const workspaces = [
  ['sources', 'Sources'], ['matching', 'Matching'],
  ['tracks', 'Multiplexer'], ['metadata', 'Metadata'], ['output', 'Output'],
  ['review', 'Review'], ['queue', 'Queue'],
] as const;
export type View = typeof workspaces[number][0];

const tabLabels: Record<View, string> = {
  sources: 'Input', matching: 'Matching', tracks: 'Tracks', metadata: 'Metadata',
  output: 'Output', review: 'Review', queue: 'Queue',
};

const layoutKey = 'batchmuxer-view-layout';
const fontSizes = [11, 12, 13, 14, 16, 18];
const uiSizes = [85, 100, 115, 130];
const tabWidths = [0, 96, 128, 160];
const defaultLayout = {
  order: workspaces.map(([view]) => view),
  labels: {} as Partial<Record<View, string>>,
  fontSize: 13,
  uiSize: 100,
  tabWidth: 0,
};

function readLayout(): typeof defaultLayout {
  try {
    const raw = JSON.parse(localStorage.getItem(layoutKey) ?? 'null');
    if (!raw) return defaultLayout;
    const order = defaultLayout.order;
    return {
      order: Array.isArray(raw.order) && raw.order.length === order.length
        && order.every(view => raw.order.includes(view)) ? raw.order : order,
      labels: Object.fromEntries(order.flatMap(view => typeof raw.labels?.[view] === 'string'
        ? [[view, raw.labels[view].slice(0, 32)]] : [])),
      fontSize: fontSizes.includes(raw.fontSize) ? raw.fontSize : defaultLayout.fontSize,
      uiSize: uiSizes.includes(raw.uiSize) ? raw.uiSize : defaultLayout.uiSize,
      tabWidth: tabWidths.includes(raw.tabWidth) ? raw.tabWidth : defaultLayout.tabWidth,
    };
  } catch {
    return defaultLayout;
  }
}

const tabIcons: Record<View, string> = {
  sources: 'M2 6h5l2 2h13v12H2z',
  matching: 'M3 5h5m8 0h5M3 12h5m8 0h5M3 19h5m8 0h5M8 5l8 7m-8 7 8-7',
  tracks: 'M3 6h18M3 12h18M3 18h18M8 3v6m9 0v6m-7 0v6',
  metadata: 'M4 5h9l7 7-7 7-9-9V5zm4 3h.01',
  output: 'M12 3v12m-4-4 4 4 4-4M4 16v4h16v-4',
  review: 'M5 3h10l4 4v14H5zm3 10 3 3 5-6',
  queue: 'M5 5h14v14H5zm3 4h8m-8 3h8m-8 3h8',
};

function WorkspaceIcon({ view }: { view: View }) {
  return <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor"
    strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={tabIcons[view]} /></svg>;
}

export function WorkspaceFrame({ desktop, version, view, onNavigate, onRefresh, onDisconnect, onBrowse, onAddFolder, onNew, onImport, onExport, onOpenWeb, busy, batchName, batchKind, destination,
  onDestination, onReview, onBrowseDestination, readiness, warnings, episodeCount, sourceCount, activeJobs, children }: {
    desktop: boolean;
    version?: string;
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
    batchKind: 'movie' | 'series';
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
  const [theme, setTheme] = useState(readTheme);
  const [layout, setLayout] = useState(readLayout);
  const workspace = useRef<HTMLDivElement>(null);

  useEffect(() => {
    localStorage.setItem(layoutKey, JSON.stringify(layout));
  }, [layout]);

  useEffect(() => {
    if (workspace.current) workspace.current.scrollTop = 0;
  }, [view]);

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

  function moveTab(index: number, direction: number) {
    const order = [...layout.order];
    const destination = index + direction;
    [order[index], order[destination]] = [order[destination], order[index]];
    setLayout({ ...layout, order });
  }

  const style = {
    '--workspace-font-size': `${layout.fontSize}px`,
    '--workspace-scale': layout.uiSize / 100,
    '--workspace-tab-width': layout.tabWidth ? `${layout.tabWidth}px` : 'auto',
  } as CSSProperties;

  return <div className={`workspace-frame${desktop ? ' desktop-workspace' : ''}`} data-theme={theme} style={style}>
    <header className="workspace-chrome">
      <div className="menu-bar">
        <strong className="utility-brand"><img src={logo} alt="" width="18" height="18" />BatchMuxer</strong>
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
        <details className="workspace-menu"><summary>View</summary><div className="menu-items view-options">
          <div className="view-scale">
            <label className="field">UI size<select value={layout.uiSize}
              onChange={event => setLayout({ ...layout, uiSize: Number(event.target.value) })}>
              {uiSizes.map(size => <option key={size} value={size}>{size}%</option>)}
            </select></label>
            <label className="field">Font size<select value={layout.fontSize}
              onChange={event => setLayout({ ...layout, fontSize: Number(event.target.value) })}>
              {fontSizes.map(size => <option key={size} value={size}>{size} px</option>)}
            </select></label>
            <label className="field">Tab width<select value={layout.tabWidth}
              onChange={event => setLayout({ ...layout, tabWidth: Number(event.target.value) })}>
              {tabWidths.map(width => <option key={width} value={width}>{width ? `${width} px` : 'Fit label'}</option>)}
            </select></label>
          </div>
          <fieldset className="view-tabs"><legend>Workspace tabs</legend>
            {layout.order.map((tab, index) => <div className="view-tab-row" key={tab}>
              <input aria-label={`Rename ${tabLabels[tab]} tab`} value={layout.labels[tab] ?? ''} placeholder={tabLabels[tab]}
                maxLength={32} onChange={event => setLayout({ ...layout, labels: { ...layout.labels, [tab]: event.target.value } })} />
              <button type="button" aria-label={`Move ${tabLabels[tab]} tab left`} disabled={!index} onClick={() => moveTab(index, -1)}>←</button>
              <button type="button" aria-label={`Move ${tabLabels[tab]} tab right`} disabled={index === layout.order.length - 1}
                onClick={() => moveTab(index, 1)}>→</button>
            </div>)}
          </fieldset>
          <button type="button" onClick={() => setLayout(defaultLayout)}>Reset view</button>
        </div></details>
        {!desktop && <details className="workspace-menu"><summary>Multiplexer</summary><div className="menu-items">
          <button type="button" onClick={event => fromMenu(event, onBrowse)}>Add files or directories</button>
          <button type="button" onClick={event => fromMenu(event, () => onNavigate('sources'))}>Manage sources</button>
        </div></details>}
        <div className="spacer" />
        <button type="button" onClick={() => setTheme(theme === 'light' ? 'dark' : 'light')}>{theme === 'light' ? 'Dark theme' : 'Light theme'}</button>
      </div>
      <nav className="workspace-nav" aria-label="Batch workspaces">
        {layout.order.map(key => <button key={key} type="button"
          aria-current={view === key ? 'page' : undefined} onClick={() => onNavigate(key)}>
          <WorkspaceIcon view={key} /><span>{layout.labels[key]?.trim() || tabLabels[key]}</span>
        </button>)}
      </nav>
    </header>
    <div className="workspace-body" ref={workspace}>
      <main className="workspace-main">
        <div className="workspace-heading">
          <span className="workspace-heading-icon"><WorkspaceIcon view={view} /></span>
          <h1 className="workspace-title">{workspaces.find(([key]) => key === view)?.[1]}</h1>
          {batchName && <span className="batch-identity"><small>{batchKind === 'movie' ? 'Movie' : 'Series'}</small>
            <span title={batchName}>{batchName}</span></span>}
        </div>
        {children}
      </main>
    </div>
    <footer className="workspace-footer">
      <div className="batch-toolbar">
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
      {version && <small className="workspace-version">v{version}</small>}
      </div>
    </footer>
  </div>;
}
