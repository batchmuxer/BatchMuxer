import { useEffect, useId, useRef, useState } from 'react';
import type { CSSProperties, ReactNode } from 'react';
import logo from './assets/batchmuxer-logo.png';
import { applyTheme, readTheme, themeLabels } from './theme';
import type { Theme } from './theme';

export const workspaces = [
  ['sources', 'Sources'], ['matching', 'Matching'],
  ['tracks', 'Multiplexer'], ['metadata', 'Metadata'], ['output', 'Output'],
  ['review', 'Review'], ['queue', 'Queue'], ['history', 'History'],
] as const;
export type View = typeof workspaces[number][0];
type MenuName = 'File' | 'View' | 'Multiplexer' | 'Theme';

function WorkspaceMenu({ name, open, activeMenu, onOpen, children }: {
  name: MenuName; open: boolean; activeMenu: boolean; onOpen: (menu: MenuName | null) => void; children: ReactNode;
}) {
  const id = useId();
  return <div className={`workspace-menu${name === 'Theme' ? ' theme-menu' : ''}`}
    onPointerEnter={event => { if (activeMenu && event.pointerType !== 'touch') onOpen(name); }}>
    <button type="button" aria-expanded={open} aria-controls={id}
      onClick={() => onOpen(open ? null : name)}
      onKeyDown={event => {
        if (event.key === 'ArrowDown') {
          event.preventDefault();
          onOpen(name);
          const menu = event.currentTarget.parentElement;
          requestAnimationFrame(() => menu?.querySelector<HTMLElement>('.menu-items button:not(:disabled), .menu-items select')?.focus());
        }
      }}>{name}</button>
    {open && <div id={id} className={`menu-items${name === 'View' ? ' view-options' : ''}`}
      role="group" aria-label={name === 'Theme' ? 'Color theme' : `${name} options`}>{children}</div>}
  </div>;
}

const tabLabels: Record<View, string> = {
  sources: 'Input', matching: 'Matching', tracks: 'Tracks', metadata: 'Metadata',
  output: 'Output', review: 'Review', queue: 'Queue', history: 'History',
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
    const savedOrder = Array.isArray(raw.order) ? raw.order.filter((view: View) => order.includes(view)) : [];
    return {
      order: [...new Set<View>([...savedOrder, ...order])],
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
  history: 'M4 5v5h5M4 10a8 8 0 1 1 1 8m7-11v5l3 2',
};

function WorkspaceIcon({ view }: { view: View }) {
  return <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor"
    strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={tabIcons[view]} /></svg>;
}

export function WorkspaceFrame({ desktop, version, view, onNavigate, onRefresh, onDisconnect, onBrowse, onAddFolder, onNew, onImport, onExport, onOpenWeb, busy, batchName, batchKind, destination,
  onDestination, onReview, onBrowseDestination, readiness, warnings, episodeCount, sourceCount, activeJobs, children,
  jobTabs, active = true, metadataOnly = false, workflowLabel }: {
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
    jobTabs?: ReactNode;
    active?: boolean;
    metadataOnly?: boolean;
    workflowLabel: string;
  }) {
  const [theme, setTheme] = useState(readTheme);
  const [layout, setLayout] = useState(readLayout);
  const workspace = useRef<HTMLDivElement>(null);
  const menuBar = useRef<HTMLDivElement>(null);
  const [menu, setMenu] = useState<MenuName | null>(null);
  const destinationId = useId();

  useEffect(() => {
    localStorage.setItem(layoutKey, JSON.stringify(layout));
  }, [layout]);

  useEffect(() => {
    if (workspace.current) workspace.current.scrollTop = 0;
  }, [view]);

  useEffect(() => {
    if (active) {
      setTheme(readTheme());
      applyTheme(readTheme());
    }
  }, [active]);

  useEffect(() => {
    if (!menu) return;
    const outside = (event: PointerEvent) => {
      if (!(event.target instanceof Element) || !menuBar.current?.contains(event.target.closest('.workspace-menu'))) setMenu(null);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      const opener = menuBar.current?.querySelector<HTMLButtonElement>('.workspace-menu > button[aria-expanded="true"]');
      setMenu(null);
      if (menuBar.current?.contains(document.activeElement)) opener?.focus();
    };
    document.addEventListener('pointerdown', outside);
    window.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('pointerdown', outside);
      window.removeEventListener('keydown', escape);
    };
  }, [menu]);

  useEffect(() => {
    function shortcut(event: KeyboardEvent) {
      if (!active || !(event.ctrlKey || event.metaKey) || busy) return;
      const key = event.key.toLowerCase();
      if (key === 's') {
        event.preventDefault();
        if (!metadataOnly) onExport();
      } else if (key === 'o') {
        event.preventDefault();
        if (!metadataOnly) onImport();
      }
    }
    window.addEventListener('keydown', shortcut);
    return () => window.removeEventListener('keydown', shortcut);
  }, [onExport, onImport, busy, active, metadataOnly]);

  function fromMenu(action: () => void) {
    setMenu(null);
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
  const menuProps = { activeMenu: menu !== null, onOpen: setMenu };

  return <div className={`workspace-frame${desktop ? ' desktop-workspace' : ''}`} data-theme={theme} style={style}>
    <header className="workspace-chrome">
      <div className="menu-bar" ref={menuBar}>
        <strong className="utility-brand"><img src={logo} alt="" width="18" height="18" />BatchMuxer</strong>
        <WorkspaceMenu name="File" open={menu === 'File'} {...menuProps}>
          <button type="button" disabled={busy} onClick={() => fromMenu(onNew)}>New</button>
          {desktop && <>
            <button type="button" disabled={busy} onClick={() => fromMenu(onBrowse)}>Add files…</button>
            <button type="button" disabled={busy} onClick={() => fromMenu(onAddFolder)}>Add folder…</button>
          </>}
          {!metadataOnly && <><button type="button" disabled={busy} onClick={() => fromMenu(onImport)}>Import settings…</button>
          <button type="button" disabled={busy} onClick={() => fromMenu(onExport)}>Export settings…</button></>}
          {onOpenWeb && <button type="button" disabled={busy} onClick={() => fromMenu(onOpenWeb)}>Open WebUI…</button>}
          <button type="button" disabled={busy} onClick={() => fromMenu(onRefresh)}>{desktop ? 'Refresh tools and queue' : 'Refresh from service'}</button>
          {!desktop && <button type="button" disabled={busy} onClick={() => fromMenu(onDisconnect)}>Disconnect</button>}
        </WorkspaceMenu>
        <WorkspaceMenu name="View" open={menu === 'View'} {...menuProps}>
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
        </WorkspaceMenu>
        {!desktop && <WorkspaceMenu name="Multiplexer" open={menu === 'Multiplexer'} {...menuProps}>
          <button type="button" onClick={() => fromMenu(onBrowse)}>Add files or directories</button>
          <button type="button" onClick={() => fromMenu(() => onNavigate('sources'))}>Manage sources</button>
        </WorkspaceMenu>}
        <div className="spacer" />
        <WorkspaceMenu name="Theme" open={menu === 'Theme'} {...menuProps}>
          {(Object.keys(themeLabels) as Theme[]).map(option => <button key={option} type="button" aria-pressed={theme === option}
            onClick={() => fromMenu(() => { applyTheme(option); setTheme(option); })}>{themeLabels[option]}</button>)}
        </WorkspaceMenu>
      </div>
      {jobTabs}
      <nav className="workspace-nav" aria-label="Batch workspaces">
        {layout.order.filter(key => !metadataOnly || !['matching', 'tracks', 'output'].includes(key)).map(key => <button key={key} type="button"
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
          <span className="batch-identity"><small>{workflowLabel} · {batchKind === 'movie' ? 'Movie' : 'Series'}</small>
            {batchName && <span title={batchName}>{batchName}</span>}</span>
        </div>
        {children}
      </main>
    </div>
    <footer className="workspace-footer">
      <div className="batch-toolbar">
        <label htmlFor={destinationId}>Destination</label>
        <input id={destinationId} value={destination} onChange={event => onDestination(event.target.value)} />
        <button type="button" onClick={onBrowseDestination}>Choose directory</button>
        <button className="primary" type="button" onClick={onReview}>{metadataOnly ? 'Open metadata editor' : workflowLabel === 'Single Mux' ? 'Review output' : 'Review batch'}</button>
      </div>
      <div className="status-bar" aria-label="Workspace status">
      <span role="status">{readiness}</span>
      <button type="button" onClick={() => onNavigate(metadataOnly ? 'metadata' : 'matching')}>{warnings} warnings</button>
      {episodeCount !== null && <button type="button" onClick={() => onNavigate('matching')}>{episodeCount} episodes</button>}
      <button type="button" onClick={() => onNavigate('sources')}>{sourceCount} {sourceCount === 1 ? 'source' : 'sources'}</button>
      <button type="button" onClick={() => onNavigate('queue')}>{activeJobs} active jobs</button>
      {version && <small className="workspace-version">v{version}</small>}
      </div>
    </footer>
  </div>;
}
