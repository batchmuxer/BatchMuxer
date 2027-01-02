import { StrictMode, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import type { FormEvent, ReactNode } from 'react';
import { Api, exportJson } from './api';
import { baseChoice, basename, episodeLabel, isArchivePath, trackKey } from './types';
import type { AcquisitionJob, AttachmentSetting, Choice, Config, EpisodeOverride, Group, Inspection, Issue, Job, Kind, Metadata, MetadataSource, OutputNaming, SeasonPolicy, SourceGroup, StoredPlan, Stream, Tool, TrackOptionCatalog, WorkspaceDocument, WorkspaceRevision, WorkspaceSelection, WorkspaceSettings } from './types';
import { AcquisitionJobs } from './AcquisitionJobs';
import { AttachmentsWorkspace } from './AttachmentsWorkspace';
import { OutputWorkspace } from './OutputWorkspace';
import { MetadataWorkspace } from './MetadataWorkspace';
import { MetadataEditWorkspace } from './MetadataEditWorkspace';
import type { MetadataDraft } from './MetadataEditWorkspace';
import { EpisodeOverrides } from './EpisodeOverrides';
import { isActive, QueueWorkspace } from './QueueWorkspace';
import { ReviewPlan } from './ReviewPlan';
import { SeasonPolicies } from './SeasonPolicies';
import { ServerBrowser } from './ServerBrowser';
import { TrackWorkspace } from './TrackWorkspace';
import { WorkspaceFrame } from './WorkspaceFrame';
import type { View } from './WorkspaceFrame';
import logo from './assets/batchmuxer-logo.png';
import { desktopBridge } from './desktop';
import type { DesktopBridge, NativePicker } from './desktop';
import { applyTheme, readTheme } from './theme';
import './styles.css';

function Icon({name, size=20}: {name:string;size?:number}) {
  const paths: Record<string, ReactNode> = {
    folder:<><path d="M3 7h7l2 2h9v11H3z"/><path d="M3 7V4h7l2 3"/></>,
    tracks:<><path d="M4 5h16M4 12h16M4 19h16"/><circle cx="9" cy="5" r="2"/><circle cx="15" cy="12" r="2"/><circle cx="8" cy="19" r="2"/></>,
    check:<><rect x="5" y="3" width="14" height="18" rx="2"/><path d="m8 12 3 3 5-6M9 7h6"/></>,
    queue:<><rect x="4" y="4" width="16" height="5" rx="1"/><rect x="4" y="11" width="16" height="5" rx="1"/><path d="M4 20h16"/></>,
    arrow:<path d="m10 6 6 6-6 6"/>,
    refresh:<><path d="M20 11a8 8 0 1 0-2.4 6M20 4v7h-7"/></>,
    plus:<path d="M12 5v14M5 12h14"/>,
    download:<><path d="M12 3v12m-5-5 5 5 5-5M4 17v4h16v-4"/></>,
    logout:<><path d="M9 3H4v18h5m5-14 5 5-5 5M8 12h11"/></>,
  };
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name] ?? paths.arrow}</svg>;
}
function Badge({children, tone='neutral'}: {children:ReactNode;tone?:string}) { return <span className={`badge ${tone}`}>{children}</span>; }
function Field({label, children, hint}: {label:string;children:ReactNode;hint?:string}) {return <label className="field"><span>{label}</span>{children}{hint&&<small>{hint}</small>}</label>;}
function Panel({title, description, action, children}: {title:string;description?:string;action?:ReactNode;children:ReactNode}) {return <section className="panel"><div className="panel-head"><div><h2>{title}</h2>{description&&<p>{description}</p>}</div>{action}</div>{children}</section>;}
function Empty({title, body}: {title:string;body:string}) {return <div className="empty"><div className="empty-icon"><Icon name="folder" size={25}/></div><h3>{title}</h3><p>{body}</p></div>;}
function Issues({issues}: {issues:Issue[]}) {return issues.length ? <div className="issues" role="status">{issues.map((i,n)=><div key={n}><strong>{i.episode ? episodeLabel(i.episode)+' · ' : ''}{i.code?.replaceAll('_',' ') || 'Warning'}</strong><span>{i.message}{(i.source_path||i.path)&&` — ${basename(i.source_path||i.path||'')}`}</span></div>)}</div> : null;}
function parseJson(text:string, fallback:unknown) {return text.trim() ? JSON.parse(text) : fallback;}
function currentFilenameTokens(pattern: string) { return pattern.replace(/(?<!\{)\{show\}(?!\})/g, '{series}'); }
function linePaths(text: string, trim = true) {
  const lines = text.split('\n');
  return (trim ? lines.map(line => line.trim()) : lines).filter(Boolean);
}
function filenameFromUrl(value: string) {
  try {
    const url = new URL(value.trim());
    if (url.protocol !== 'http:' && url.protocol !== 'https:') return '';
    const segment = url.pathname.split('/').at(-1) ?? '';
    const name = decodeURIComponent(segment);
    return name && !/[\\/:*?"<>|]/.test(name) ? name : '';
  } catch {
    return '';
  }
}

type LocationTarget = 'sources' | 'archive-parts' | NativePicker;
const defaultAriaOptions = { connections: 1, max_tries: 1, speed_kib: 8192, timeout_seconds: 30 };

type Connection = { api: Api; config: Config };

function defaultRoot(config?: Config) { return config?.roots.length === 1 ? config.roots[0] : ''; }
function defaultDestination(root: string) {
  return root ? root.replace(/[\\/]$/, '') + (root.includes('\\') ? '\\' : '/') + 'outputs' : '';
}

export function App({ desktop = desktopBridge, initialConnection, onConnected, onDisconnected, jobTabs, active = true, jobId, onLabel }: {
  desktop?: DesktopBridge | null; initialConnection?: Connection; onConnected?: (value: Connection) => void;
  onDisconnected?: () => void; jobTabs?: ReactNode; active?: boolean; jobId?: number;
  onLabel?: (id: number, label: string, dirty: boolean, workflow: string) => void;
} = {}) {
  const [api,setApi]=useState<Api|null>(initialConnection?.api ?? null), [token,setToken]=useState(''), [config,setConfig]=useState<Config|null>(initialConnection?.config ?? null);
  const [queueConnection, setQueueConnection] = useState(false);
  const [queueReconnect, setQueueReconnect] = useState(0);
  const [tools, setTools] = useState<Tool[]>([]), [jobs, setJobs] = useState<Job[]>([]);
  const [view,setView]=useState<View>('sources'), [busy,setBusy]=useState(''), [error,setError]=useState(''), [notice,setNotice]=useState('');
  const [inspection, setInspection] = useState<Inspection | null>(null);
  const [plan, setPlan] = useState<StoredPlan | null>(null);
  const [sourcesChanged, setSourcesChanged] = useState(false);
  const [selection, setSelection] = useState<{ key: string; referenceKey: string; result: WorkspaceSelection | null; error?: string } | null>(null);
  const settingsFile = useRef<HTMLInputElement>(null);
  const archiveInput = useRef<HTMLInputElement>(null);
  const editVersion = useRef(0);
  const [name,setName]=useState(''), [kind,setKind]=useState<Kind>('series'), [paths,setPaths]=useState(''), [matchOptions,setMatchOptions]=useState('');
  const [operation, setOperation] = useState<'mux' | 'metadata'>('mux');
  const [single, setSingle] = useState(false);
  const [metadataFiles, setMetadataFiles] = useState<MetadataDraft[]>([]);
  const [metadataWarnings, setMetadataWarnings] = useState<Issue[]>([]);
  const [confirmClear, setConfirmClear] = useState(false);
  const [acqMode,setAcqMode]=useState<'archive'|'url'>('archive'), [acqSource,setAcqSource]=useState(''), [workspace,setWorkspace]=useState(defaultRoot(initialConnection?.config)), [filename,setFilename]=useState(''), [networkConsent,setNetworkConsent]=useState(false);
  const [extractDownload, setExtractDownload] = useState(false);
  const [acquisitionParts, setAcquisitionParts] = useState('');
  const [splitArchive, setSplitArchive] = useState(false);
  const [archivePassword, setArchivePassword] = useState('');
  const [customAria, setCustomAria] = useState(false);
  const [ariaOptions, setAriaOptions] = useState(defaultAriaOptions);
  const [acquisitionJobs, setAcquisitionJobs] = useState<AcquisitionJob[]>([]);
  const [stagedSources, setStagedSources] = useState<SourceGroup[]>([]);
  const [naming, setNaming] = useState<OutputNaming | null>(null);
  const [groupIndex,setGroupIndex]=useState(0), [choices,setChoices]=useState<Record<string,Choice>>({});
  const [draftTracks, setDraftTracks] = useState<Record<string, Choice>>({});
  const [overrides, setOverrides] = useState<EpisodeOverride[]>([]);
  const [seasonPolicies, setSeasonPolicies] = useState<SeasonPolicy[]>([]);
  const [outputDir,setOutputDir]=useState(desktop ? '' : defaultDestination(defaultRoot(initialConnection?.config))), [pattern,setPattern]=useState(''), [metaTitle,setMetaTitle]=useState(''), [year,setYear]=useState(''), [metadata,setMetadata]=useState<Metadata|null>(null), [attachments,setAttachments]=useState('');
  const [approver,setApprover]=useState('Local operator'), [confirmed,setConfirmed]=useState(false), [log,setLog]=useState<{title:string;text:string}|null>(null);
  const [browser, setBrowser] = useState<LocationTarget | null>(null);
  const [catalog, setCatalog] = useState<TrackOptionCatalog>({});
  const [recursive, setRecursive] = useState(true);
  const [sourceLabel, setSourceLabel] = useState('Local media');
  const [revision, setRevision] = useState<WorkspaceRevision | null>(null);
  const group:Group|undefined=inspection?.matches.groups[groupIndex];
  const activeJobs = [...jobs, ...acquisitionJobs].filter(isActive).length;
  const completedJobs = jobs.filter(job => !isActive(job));
  const completedAcquisitions = acquisitionJobs.filter(job => !isActive(job));
  const activePlans = new Set(jobs.filter(isActive).map(job => job.plan_id));
  const queueJobs = jobs.filter(job => activePlans.size ? activePlans.has(job.plan_id) : job.plan_id === jobs[0]?.plan_id);
  const matchIssues = inspection?.matches.issues.filter(issue => !['ambiguous_primary', 'missing_video'].includes(issue.code ?? '')) ?? [];
  const issues = inspection ? [...matchIssues, ...inspection.warnings] : [];
  const attachmentInput = useMemo(() => {
    try {
      return { value: parseJson(attachments, []), error: '' };
    } catch {
      return { value: [], error: 'Enter valid JSON for the external attachments.' };
    }
  }, [attachments]);
  const externalAttachments = Array.isArray(attachmentInput.value) ? attachmentInput.value as AttachmentSetting[] : [];
  const selectedChoices = useMemo(() => Object.values(choices), [choices]);
  const inputPaths = linePaths(paths, !desktop);
  const mediaPaths = inputPaths.filter(path => !isArchivePath(path));
  const inferredDownload = filenameFromUrl(acqSource);
  const downloadName = filename.trim() || inferredDownload;
  const invalidExtraction = acqMode === 'url' && extractDownload && !!downloadName && !isArchivePath(downloadName);
  const defaultName = basename((mediaPaths[0] ?? stagedSources[0]?.label ?? '').replace(/[\\/]+$/, ''))
    .replace(/(?:\.tar\.(?:gz|bz2|xz)|\.(?:mkv|mka|mks|mp4|avi|mov|webm|srt|ass|aac|flac|mp3|zip|7z|rar|tar|gz|bz2|xz|tgz|tbz2?|txz))$/i, '');
  const batchName = name.trim() || defaultName || 'Untitled batch';
  const workflowLabel = operation === 'metadata' ? 'Edit Metadata' : single ? 'Single Mux' : 'Batch Mux';
  const hasSources = !!(inputPaths.length || name.trim() || stagedSources.length);
  const referenceInput = operation === 'mux' && inspection && !sourcesChanged && group && selectedChoices.some(choice => choice.kind !== 'attachment')
    ? { inspection_id: inspection.session.id, reference: group.episode, single, choices: selectedChoices } : null;
  const referenceKey = referenceInput ? JSON.stringify(referenceInput) : '';
  const selectionInput = referenceInput ? { ...referenceInput, overrides: single ? [] : overrides, season_policies: single ? [] : seasonPolicies } : null;
  const selectionKey = selectionInput ? JSON.stringify(selectionInput) : '';
  const preview = selection?.key === selectionKey ? selection.result?.preview : null;
  const rules = selection?.referenceKey === referenceKey ? selection.result?.rules : null;
  const selectionError = selection?.key === selectionKey ? selection.error : null;

  useEffect(() => {
    if (jobId !== undefined) onLabel?.(jobId, hasSources ? batchName : workflowLabel, hasSources, workflowLabel);
  }, [jobId, onLabel, hasSources, batchName, workflowLabel]);

  useEffect(() => {
    if (!active || !api || !selectionKey) return;
    let pending = true;
    const timer = window.setTimeout(() => {
      api.request<WorkspaceSelection>('/api/workspace/selection', JSON.parse(selectionKey)).then(result => {
        if (pending) setSelection({ key: selectionKey, referenceKey, result });
      }, reason => {
        if (pending) setSelection({ key: selectionKey, referenceKey, result: null,
          error: reason instanceof Error ? reason.message : String(reason) });
      });
    }, 150);
    return () => { pending = false; window.clearTimeout(timer); };
  }, [active, api, selectionKey, referenceKey]);

  async function action(label:string, fn:()=>Promise<void>) {
    setBusy(label);setError('');setNotice('');
    try {await fn();} catch(e) {setError(e instanceof Error?e.message:String(e));} finally{setBusy('');}
  }
  async function refresh(client: Api) {
    const [toolStatuses, options] = await Promise.all([
      client.request<Tool[]>('/api/tools'), client.request<TrackOptionCatalog>('/api/track-options'),
    ]);
    setTools(toolStatuses);
    setCatalog(options);
  }
  useEffect(() => {
    if (!active || !api) return;
    const controller = new AbortController();
    let timer = 0;
    let retry = 500;
    const open = () => {
      api.events<{ jobs: Job[]; acquisitions: AcquisitionJob[] }>('/api/queue/events', controller.signal, snapshot => {
        retry = 500;
        setQueueConnection(true);
        setJobs(snapshot.jobs);
        setAcquisitionJobs(snapshot.acquisitions);
      }).catch(() => {}).finally(() => {
        if (controller.signal.aborted) return;
        setQueueConnection(false);
        timer = window.setTimeout(open, retry);
        retry = Math.min(retry * 2, 15000);
      });
    };
    open();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [active, api, queueReconnect]);
  function resetSelection() {
    setSelection(null);
    setOverrides([]);
    clearPlan();
  }
  function initGroup(report: Inspection, index: number, preserveMovieChoices = false) {
    setGroupIndex(index);
    const g = report.matches.groups[index];
    const init: Record<string, Choice> = {};
    if (!g) {
      setChoices(init);
      return;
    }
    const movie = report.session.kind === 'movie';
    const audioOrSubtitles = !g.assets.some(asset => asset.streams.some(stream => stream.kind === 'video' && !stream.disposition.attached_pic));
    for (const asset of g.assets) {
      const primary = asset.source.path === g.primary_path;
      const companion = movie && !asset.streams.some(track => track.kind === 'video' && !track.disposition.attached_pic);
      for (const stream of asset.streams) {
        if (stream.disposition.attached_pic) continue;
        const include = (primary && (stream.kind === 'video' || stream.kind === 'audio'))
          || (movie && (audioOrSubtitles || primary || (g.primary_path && companion))
            && (stream.kind === 'audio' || stream.kind === 'subtitle'));
        if (include) init[trackKey(asset.source.path, stream.index)] = baseChoice(asset.source.path, stream);
      }
    }
    if (preserveMovieChoices && movie && inspection?.session.kind === 'movie') {
      const oldSources = new Map(inspection.session.sources.map(source => [source.path, source]));
      const unchanged = new Set(g.assets.flatMap(({ source }) => {
        const previous = oldSources.get(source.path);
        return previous && previous.size === source.size && previous.mtime_ns === source.mtime_ns ? [source.path] : [];
      }));
      const retained = Object.entries(choices).filter(([, choice]) => unchanged.has(choice.source_path));
      const added = Object.entries(init).filter(([, choice]) => !unchanged.has(choice.source_path));
      setChoices(Object.fromEntries([...retained, ...added]));
      setDraftTracks(previous => Object.fromEntries(Object.entries(previous).filter(([, choice]) => unchanged.has(choice.source_path))));
      return;
    }
    setDraftTracks({});
    setChoices(init);
  }
  function clearPlan() {
    editVersion.current += 1;
    setPlan(null);
    setConfirmed(false);
  }

  function changeSources() {
    setSourcesChanged(true);
    setMetadataFiles([]);
    setMetadataWarnings([]);
    clearPlan();
  }

  function changeScope(value: boolean) {
    setSingle(value);
    if (value) {
      const selected = metadataFiles.find(file => file.selected) ?? metadataFiles[0];
      setMetadataFiles(metadataFiles.map(file => ({ ...file, selected: file === selected })));
    }
    clearPlan();
  }

  function navigate(workspace: View) {
    setView(workspace);
    setError('');
    setNotice('');
  }

  function addPaths(selected: string[]) {
    setPaths(previous => [...new Set([...linePaths(previous, !desktop), ...selected])].join('\n'));
    changeSources();
  }

  function updateAttachments(entries: AttachmentSetting[]) {
    setAttachments(JSON.stringify(entries));
    clearPlan();
  }

  function addAttachments(paths: string[]) {
    const selected = [...externalAttachments];
    for (const path of paths) {
      if (selected.some(item => item.path === path)) continue;
      const name = basename(path);
      const ext = name.split('.').at(-1)?.toLowerCase() ?? '';
      const known: Record<string, string> = {
        ttf: 'font/ttf', otf: 'font/otf', jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png',
        webp: 'image/webp', xml: 'application/xml', txt: 'text/plain',
      };
      selected.push({ path, name, mime_type: known[ext] ?? 'application/octet-stream' });
    }
    updateAttachments(selected);
  }

  function setDestination(path: string) {
    setOutputDir(path);
    clearPlan();
  }

  function applyLocations(target: LocationTarget, selected: string[]) {
    if (!selected.length) return;
    if (target === 'destination') setDestination(selected[0]);
    else if (target === 'staging') setWorkspace(selected[0]);
    else if (target === 'archive') setAcqSource(selected[0]);
    else if (target === 'archive-parts') setAcquisitionParts(previous => [...new Set([...linePaths(previous), ...selected])].join('\n'));
    else if (target === 'attachments') addAttachments(selected);
    else addPaths(selected);
  }

  function chooseLocation(target: LocationTarget) {
    if (!desktop) {
      setBrowser(target);
      return;
    }
    const start = target === 'destination' ? outputDir : target === 'staging' ? workspace : target === 'archive' ? acqSource : inputPaths.at(-1);
    void action('Selecting local paths', async () => {
      const selected = await desktop.pick(target === 'sources' || target === 'archive-parts' ? 'files' : target, start);
      applyLocations(target, selected);
    });
  }

  function newSettings() {
    setRevision(null);
    setInspection(null);
    setSourcesChanged(false);
    resetSelection();
    setChoices({});
    setDraftTracks({});
    setGroupIndex(0);
    setSeasonPolicies([]);
    setPaths('');
    setName('');
    setKind('series');
    setOperation('mux');
    setSingle(false);
    setMetadataFiles([]);
    setMetadataWarnings([]);
    setMatchOptions('');
    setMetaTitle('');
    setMetadata(null);
    setYear('');
    setOutputDir('');
    setPattern('');
    setNaming(null);
    setAttachments('');
    setSourceLabel('Local media');
    setRecursive(true);
    setStagedSources([]);
    setBrowser(null);
    setAcqMode('archive');
    setAcqSource('');
    setFilename('');
    setNetworkConsent(false);
    setExtractDownload(false);
    setAcquisitionParts('');
    setSplitArchive(false);
    setArchivePassword('');
    setCustomAria(false);
    setAriaOptions(defaultAriaOptions);
    navigate('sources');
  }

  function disconnect() {
    if (onDisconnected) {
      onDisconnected();
      return;
    }
    newSettings();
    setApi(null);
    setConfig(null);
    setQueueConnection(false);
    setJobs([]);
    setAcquisitionJobs([]);
  }

  function currentMetadata(): Metadata | null {
    if (!metaTitle.trim() && !metadata && !year) return null;
    return { ...metadata, title: { ...metadata?.title, title: metaTitle.trim() || batchName, year: year ? Number(year) : null } };
  }

  function currentSettings(): WorkspaceSettings {
    if (attachmentInput.error && naming?.mode !== 'standalone') throw new Error(attachmentInput.error);
    const savedAttachments = attachmentInput.error ? revision?.settings.attachments ?? [] : attachmentInput.value;
    const local = revision?.settings.sources.find(source => source.origin === 'local');
    const sources = mediaPaths.length ? [{ ...local, label: sourceLabel, paths: mediaPaths,
      recursive, origin: 'local' as const, excluded: local?.excluded ?? [] }, ...stagedSources] : stagedSources;
    return {
      name: batchName, kind, single, sources,
      reference: !sourcesChanged && kind === 'series' ? group?.episode ?? null : null,
      choices: !sourcesChanged ? selectedChoices : [],
      match_options: parseJson(matchOptions, {}), overrides: !sourcesChanged && !single ? overrides : [],
      season_policies: single ? [] : seasonPolicies,
      metadata: currentMetadata(), naming, destination: outputDir.trim() || null, pattern: pattern || null,
      attachments: savedAttachments,
    };
  }

  async function saveRevision(client: Api) {
    const settings = { ...currentSettings(), inspection_id: sourcesChanged ? null : inspection?.session.id ?? null };
    const saved = revision
      ? await client.request<WorkspaceRevision>(`/api/drafts/${revision.id}/revise`, { revision: revision.revision, settings })
      : await client.request<WorkspaceRevision>('/api/drafts', settings);
    setRevision(saved);
    setStagedSources(otherSources(saved.settings.sources));
    return saved;
  }

  function otherSources(sources: SourceGroup[]) {
    const local = sources.find(source => source.origin === 'local');
    return sources.filter(source => source !== local);
  }

  function exportSettings() {
    setError('');
    try {
      const document: WorkspaceDocument = {
        format: 'batchmuxer-settings',
        settings: { ...currentSettings(), schema_version: 1 },
      };
      exportJson(document, 'batchmuxer-settings.json');
      setNotice('Settings exported.');
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    }
  }

  async function importSettings(file: File) {
    if (!api) return;
    await action('Importing settings', async () => {
      let document: unknown;
      try { document = JSON.parse(await file.text()); }
      catch { throw new Error('Choose a BatchMuxer settings JSON file.'); }
      const restored = await api.request<{ draft: WorkspaceRevision; inspection: Inspection | null }>(
        '/api/workspace/import', document);
      const settings = restored.draft.settings;
      const local = settings.sources.find(source => source.origin === 'local');
      const report = restored.inspection;
      resetSelection();
      setRevision(restored.draft);
      setInspection(report);
      setSourcesChanged(false);
      const referenceIndex = report?.matches.groups.findIndex(item => episodeLabel(item.episode) === episodeLabel(settings.reference)) ?? -1;
      setGroupIndex(Math.max(0, referenceIndex));
      setChoices(Object.fromEntries(settings.choices.map(choice => [trackKey(choice.source_path, choice.stream_index), choice])));
      setDraftTracks({});
      setName(settings.name);
      setKind(settings.kind);
      setSingle(settings.kind === 'movie' || !!settings.single);
      setOperation('mux');
      setMetadataFiles([]);
      setPaths(local?.paths.join('\n') ?? '');
      setRecursive(local?.recursive ?? true);
      setSourceLabel(local?.label ?? 'Local media');
      setStagedSources(otherSources(settings.sources));
      setMatchOptions(JSON.stringify(settings.match_options));
      setOverrides(settings.overrides);
      setSeasonPolicies(settings.season_policies ?? []);
      setMetadata(settings.metadata);
      setMetaTitle(settings.metadata?.title.title ?? '');
      setYear(settings.metadata?.title.year?.toString() ?? '');
      setOutputDir(settings.destination ?? '');
      setPattern(currentFilenameTokens(settings.pattern ?? ''));
      setNaming(settings.naming ? { ...settings.naming,
        directory_pattern: settings.naming.directory_pattern ? currentFilenameTokens(settings.naming.directory_pattern) : null,
      } : null);
      setAttachments(JSON.stringify(settings.attachments));
      setView(report ? (report.matches.issues.length || report.warnings.length ? 'matching' : 'tracks') : 'sources');
      setNotice(!report && settings.sources.length ? 'Settings imported. Check the source paths and inspect again.' : 'Settings imported.');
    });
  }
  async function connectClient(client: Api) {
    const cfg = await client.request<Config>('/api/config');
    await refresh(client);
    setConfig(cfg);
    setApi(client);
    setToken('');
    const root = defaultRoot(cfg);
    setWorkspace(root);
    if (!desktop) {
      setOutputDir(defaultDestination(root));
      setNotice('Connected to local service');
    }
    onConnected?.({ api: client, config: cfg });
  }
  function connectDesktop() {
    if (!desktop) return;
    void action('Starting BatchMuxer', async () => {
      const connection = await desktop.connect();
      await connectClient(new Api(connection.token, `http://127.0.0.1:${connection.port}`));
    });
  }
  const desktopStarted = useRef(!!initialConnection);
  const inheritedConnection = useRef(initialConnection);
  useEffect(() => {
    const connection = inheritedConnection.current;
    if (connection) void action('Loading media tools', () => refresh(connection.api));
  }, []);
  useEffect(() => {
    if (desktop && !desktopStarted.current) {
      desktopStarted.current = true;
      connectDesktop();
    }
  }, [desktop]);
  function connect(event: FormEvent) {
    event.preventDefault();
    void action('Connecting', () => connectClient(new Api(token.trim())));
  }
  async function match(event: FormEvent) {
    event.preventDefault();
    if (!api) return;
    await action('Inspecting media', async () => {
      const saved = await saveRevision(api);
      const { draft: inspected, inspection: report } = await api.request<{ draft: WorkspaceRevision; inspection: Inspection }>(
        `/api/drafts/${saved.id}/inspect`, { revision: saved.revision });
      setRevision(inspected);
      setInspection(report);
      setSourcesChanged(false);
      resetSelection();
      initGroup(report, 0, true);
      const seasons = new Set(report.matches.groups.map(item => item.episode?.season));
      setSeasonPolicies((inspected.settings.season_policies ?? []).filter(policy => seasons.has(policy.season)));
      const needsReview = report.matches.issues.length || report.warnings.length;
      setView(needsReview ? 'matching' : 'tracks');
      setNotice(needsReview ? 'Review the matching issues before selecting tracks.' : 'Sources matched.');
    });
  }

  async function inspectForMetadata(event: FormEvent) {
    event.preventDefault();
    if (!api) return;
    const version = editVersion.current;
    await action('Inspecting Matroska metadata', async () => {
      const result = await api.request<{ files: MetadataSource[]; warnings: Issue[] }>('/api/metadata/inspect-files', {
        paths: [...new Set([...mediaPaths, ...stagedSources.flatMap(source => source.paths)])], recursive,
      });
      if (editVersion.current !== version) return;
      const previous = new Map(metadataFiles.map(file => [file.source.path, file]));
      const selected = result.files.find(file => previous.get(file.source.path)?.selected) ?? result.files[0];
      setMetadataFiles(result.files.map(media => {
        const old = previous.get(media.source.path);
        const draft = old?.source.mtime_ns === media.source.mtime_ns && old?.source.size === media.source.size ? old : null;
        return {
          source: media.source, media, selected: single ? media === selected : (draft?.selected ?? true),
          episode: draft?.episode ?? (media.episode ? episodeLabel(media.episode) : ''),
          filename: draft?.filename ?? basename(media.source.path).replace(/\.(?:mkv|mka|mks)$/i, '.mkv'),
          title: draft?.title ?? null, tags_mode: draft?.tags_mode ?? 'preserve', tags: draft?.tags ?? [], tracks: draft?.tracks ?? [],
        };
      }));
      setMetadataWarnings(result.warnings);
      setView('metadata');
    });
  }

  async function buildMetadataPlan() {
    if (!api) return;
    const version = editVersion.current;
    const changes = metadataFiles.filter(file => file.selected && (file.title !== null || file.tags_mode !== 'preserve' || file.tracks.length))
      .map(({ source, filename, title, tags_mode, tags, tracks }) => ({
        source, filename: filename.trim(), title, tags_mode, tags: tags_mode === 'replace' || tags_mode === 'merge' ? tags : [], tracks,
      }));
    await action('Preparing metadata review', async () => {
      if (!changes.length || (single && changes.length !== 1)) throw new Error('Select the files to edit and choose their metadata changes.');
      const result = await api.request<StoredPlan>('/api/metadata/edit-plan', { destination: outputDir.trim(), changes });
      if (editVersion.current !== version) return;
      setPlan(result);
      setConfirmed(false);
      setView('review');
    });
  }
  async function acquire(event: FormEvent) {
    event.preventDefault();
    if (!api) return;
    await action('Queueing acquisition', async () => {
      if (!workspace.trim()) throw new Error('Choose a writable staging directory.');
      if (acqMode === 'url' && !downloadName) throw new Error('Enter a destination filename for this URL.');
      if (invalidExtraction) throw new Error('Use an archive extension for the destination filename or turn off extraction.');
      const more = linePaths(acquisitionParts);
      if (splitArchive && !more.length) throw new Error('Add the companion volumes for this split archive.');
      const staging = workspace.trim();
      const password = archivePassword || null;
      const payload = acqMode === 'archive'
        ? { archives: splitArchive ? [{ path: acqSource.trim(), volumes: more, workspace: staging, password }]
          : [acqSource.trim(), ...more].map(path => ({ path, workspace: staging, password })) }
        : (() => {
            const first = { url: acqSource.trim(), filename: downloadName };
            const extra = more.map(line => {
              const [url, name] = line.split('\t', 2);
              return { url: url.trim(), filename: name?.trim() || filenameFromUrl(url) };
            });
            if (extra.some(item => !item.filename)) throw new Error('Add a filename after a tab for URLs without a filename.');
            const common = { workspace: staging, allow_network: networkConsent, extract: extractDownload,
              password: extractDownload ? password : null, options: customAria ? ariaOptions : null };
            return { downloads: splitArchive ? [{ ...first, ...common, parts: extra }]
              : [first, ...extra].map(item => ({ ...item, ...common })) };
          })();
      const queued = await api.request<AcquisitionJob[]>('/api/acquisition-jobs/batch', payload);
      const submitted = new Set(queued.map(job => job.id));
      setAcquisitionJobs(previous => [...queued.map(job => previous.find(item => item.id === job.id) ?? job),
        ...previous.filter(item => !submitted.has(item.id))]);
      setArchivePassword('');
      setNotice(`${queued.length} acquisition ${queued.length === 1 ? 'job' : 'jobs'} added to the queue.`);
    });
  }

  function useAcquisition(job: AcquisitionJob) {
    if (!job.result) return;
    const imported = job.result.staging_path ? [job.result.staging_path] : job.result.files.map(file => file.path);
    setStagedSources(previous => previous.some(group => group.paths[0] === imported[0]) ? previous : [
      ...previous, { label: job.label, origin: job.kind, paths: imported, recursive: true, excluded: [] },
    ]);
    changeSources();
    setView('sources');
  }

  function extractArchive(path: string, volumes: string[] = []) {
    setAcqMode('archive');
    setAcqSource(path);
    setAcquisitionParts(volumes.join('\n'));
    setSplitArchive(!!volumes.length);
    setArchivePassword('');
    setView('sources');
    window.requestAnimationFrame(() => archiveInput.current?.focus());
  }

  function changeAcquisitionMode(mode: 'archive' | 'url', source = '') {
    if (acqMode !== mode) {
      setAcquisitionParts('');
      setSplitArchive(false);
      setArchivePassword('');
      setNetworkConsent(false);
    }
    setAcqMode(mode);
    setAcqSource(source);
  }

  async function cancelAcquisition(job: AcquisitionJob) {
    if (!api) return;
    await action('Cancelling acquisition', async () => {
      const cancelled = await api.request<AcquisitionJob>(`/api/acquisition-jobs/${job.id}/cancel`, {});
      setAcquisitionJobs(previous => previous.map(item => item.id === job.id ? cancelled : item));
    });
  }
  async function removeAcquisition(job: AcquisitionJob) {
    if (!api) return;
    await action('Removing acquisition', async () => {
      await api.request(`/api/acquisition-jobs/${job.id}/remove`, {});
      setAcquisitionJobs(previous => previous.filter(item => item.id !== job.id));
    });
  }
  function updateChoices(keys: string[], patch: Partial<Choice>) {
    if (keys.some(key => choices[key])) {
      setChoices(previous => Object.fromEntries(Object.entries(previous).map(([key, choice]) => [
        key, keys.includes(key) ? { ...choice, ...patch } : choice,
      ])));
      clearPlan();
    }
    const unchecked = new Set(keys.filter(key => !choices[key]));
    if (unchecked.size) {
      const tracks = group?.assets.flatMap(asset => asset.streams.flatMap(stream => {
        const key = trackKey(asset.source.path, stream.index);
        return unchecked.has(key) ? [[key, baseChoice(asset.source.path, stream)] as const] : [];
      })) ?? [];
      setDraftTracks(previous => ({
        ...previous, ...Object.fromEntries(tracks.map(([key, choice]) => [key, { ...(previous[key] ?? choice), ...patch }])),
      }));
    }
  }

  function reorderChoice(from: string, to: string) {
    const entries = Object.entries(choices);
    const previousPositions = new Map(entries.map(([key], index) => [key, index]));
    const fromIndex = previousPositions.get(from);
    const toIndex = previousPositions.get(to);
    if (fromIndex === undefined || toIndex === undefined || fromIndex === toIndex) return;
    const [entry] = entries.splice(fromIndex, 1);
    entries.splice(toIndex, 0, entry);
    const ruleId = (index: number) => `track-${String(index + 1).padStart(2, '0')}`;
    const ruleMap = new Map(entries.map(([key], index) => [ruleId(previousPositions.get(key)!), ruleId(index)]));
    setChoices(Object.fromEntries(entries));
    setOverrides(previous => previous.map(episode => ({ ...episode,
      rules: episode.rules.map(rule => ({ ...rule, rule_id: ruleMap.get(rule.rule_id) ?? rule.rule_id })),
    })));
    setSelection(null);
    clearPlan();
  }
  function toggleChoice(path: string, stream: Stream) {
    const key = trackKey(path, stream.index);
    if (choices[key]) setDraftTracks(previous => ({ ...previous, [key]: choices[key] }));
    setChoices(previous => {
      const next = { ...previous };
      if (next[key]) delete next[key];
      else next[key] = draftTracks[key] ?? baseChoice(path, stream);
      return next;
    });
    resetSelection();
  }
  async function buildPlan(event: FormEvent) {
    event.preventDefault();
    if (!api || !preview?.ready) return;
    const version = editVersion.current;
    await action('Preparing output review', async () => {
      const saved = await saveRevision(api);
      if (editVersion.current !== version) return;
      const result = await api.request<StoredPlan>(`/api/drafts/${saved.id}/plan`, { revision: saved.revision });
      if (editVersion.current !== version) return;
      setPlan(result);
      setConfirmed(false);
      setView('review');
    });
  }

  async function approve() {
    if (!api || !plan) return;
    const version = editVersion.current;
    await action('Approving output review', async () => {
      const result = await api.request<StoredPlan>(`/api/plans/${plan.plan.id}/approve`, {
        digest: plan.digest, approved_by: approver, confirm: confirmed,
      });
      if (editVersion.current !== version) return;
      setPlan(result);
      setNotice('Exact plan approved.');
    });
  }
  async function enqueue() {
    if (!api || !plan) return;
    await action('Queueing jobs', async () => {
      await api.request<Job[]>(`/api/plans/${plan.plan.id}/enqueue`, {});
      setView(currentView => currentView === 'review' ? 'queue' : currentView);
      setNotice('Approved jobs submitted to queue.');
    });
  }
  async function cancelJob(id:string) {if(!api)return;await action('Requesting cancellation',async()=>{const changed = await api.request<Job>(`/api/jobs/${id}/cancel`, {});
    setJobs(previous => previous.map(job => job.id === id ? changed : job));});}
  async function showLog(job:Job) {if(!api)return;await action('Loading log',async()=>{const result=await api.request<{text:string}>(`/api/jobs/${job.id}/log`);setLog({title:basename(job.output_path),text:result.text||'(No process log is available for this job.)'});});}
  async function clearHistory() {
    if (!api) return;
    await action('Clearing history', async () => {
      const result = await api.request<{ cleared: number }>('/api/history/clear', {});
      setConfirmClear(false);
      setNotice(`Cleared ${result.cleared} completed ${result.cleared === 1 ? 'job' : 'jobs'} from history.`);
    });
  }

  if ((!api || !config) && desktop) return <main className="desktop-startup">
    <img src={logo} alt="" width="64" height="64" />
    <h1>{error ? 'BatchMuxer could not start' : 'Starting BatchMuxer'}</h1>
    {error && <><p role="alert">{error}</p><p>Reopen BatchMuxer to retry.</p></>}
  </main>;

  if (!api || !config) return <main className="connect-page">
    <div className="connect-brand"><img src={logo} alt="" width="48" height="48" /><strong>BatchMuxer</strong></div>
    <div className="connect-card">
      <h1>Connect to your workspace</h1>
      <p>Enter the access token configured for your local BatchMuxer service.</p>
      <form onSubmit={connect}>
        <Field label="Access token"><input type="password" value={token} onChange={e => setToken(e.target.value)}
          autoComplete="off" required autoFocus placeholder="BATCHMUXER_TOKEN" /></Field>
        {error && <div className="error" role="alert">{error}</div>}
        <button className="primary wide" disabled={!!busy || !token}>{busy || 'Connect'} <Icon name="arrow" /></button>
      </form>
      <small>Media stays on your authorized filesystem. No account or cloud upload is required.</small>
    </div>
  </main>;

  const seasonControls = !single && inspection?.session.kind === 'series' && !sourcesChanged
    ? <SeasonPolicies inspection={inspection} policies={seasonPolicies} sources={revision?.settings.sources ?? stagedSources}
        onChange={value => { setSeasonPolicies(value); clearPlan(); }} />
    : null;

  return <WorkspaceFrame
    desktop={!!desktop} version={config.version} view={view} onNavigate={navigate} onRefresh={() => { setQueueReconnect(value => value + 1); void action('Refreshing', () => refresh(api)); }}
    active={active} jobTabs={jobTabs} metadataOnly={operation === 'metadata'} workflowLabel={workflowLabel}
    onDisconnect={disconnect} onNew={newSettings} onImport={() => settingsFile.current?.click()}
    onExport={exportSettings}
    onOpenWeb={desktop ? () => void action('Opening WebUI', async () => {
      const url = await desktop.openWeb();
      setNotice(`WebUI opened at ${url}. Sign in using the access-token file in the BatchMuxer state directory.`);
    }) : undefined}
    busy={!!busy} batchName={hasSources ? batchName : undefined} batchKind={kind} destination={outputDir}
    onDestination={setDestination} onReview={() => navigate(plan ? 'review' : operation === 'metadata' ? 'metadata' : 'output')}
    onBrowse={() => { navigate('sources'); chooseLocation('sources'); }}
    onAddFolder={() => { navigate('sources'); chooseLocation('folder'); }} onBrowseDestination={() => chooseLocation('destination')}
    readiness={plan?.approval ? 'Plan approved' : plan ? 'Ready for approval' : operation === 'metadata'
      ? metadataFiles.length ? 'Metadata ready to edit' : 'Add Matroska files'
      : issues.length && !single ? 'Matching needs review' : sourcesChanged ? 'Sources need inspection' : inspection ? 'Sources inspected' : 'Add sources'}
    warnings={operation === 'metadata' ? metadataWarnings.length : issues.length}
    episodeCount={operation === 'mux' && inspection?.session.kind === 'series' ? inspection.matches.groups.length : null}
    sourceCount={operation === 'metadata' ? metadataFiles.length : inspection?.session.sources.length ?? 0} activeJobs={activeJobs}
  >
      {busy && <div className="loading" role="status">{busy}…</div>}
      {error && <div className="error" role="alert">{error}<button onClick={() => setError('')} aria-label="Dismiss error">×</button></div>}
      {notice && <div className="notice" role="status">{notice}<button onClick={() => setNotice('')} aria-label="Dismiss notification">×</button></div>}
      <input hidden type="file" accept=".json,application/json" ref={settingsFile} aria-label="Settings file"
        onChange={event => {
          const file = event.currentTarget.files?.[0];
          event.currentTarget.value = '';
          if (file) void importSettings(file);
        }} />
      {view === 'sources' && <><div className="columns source-workspace">
        <Panel title="Source files" description={desktop ? 'Add media using the system picker.' : 'Browse authorized server directories or enter media paths.'}>
          <form className="form" onSubmit={operation === 'metadata' ? inspectForMetadata : match}>
            <div className="workflow-choices">
              <fieldset><legend>Operation</legend><div className="segments">
                <button type="button" aria-pressed={operation === 'mux'} onClick={() => {
                  setOperation('mux');
                  if (kind === 'movie') changeScope(true);
                  clearPlan();
                }}>Mux</button>
                <button type="button" aria-pressed={operation === 'metadata'} onClick={() => { setOperation('metadata'); clearPlan(); }}>Edit Metadata</button>
              </div></fieldset>
              <fieldset><legend>Media type</legend><div className="segments">
                {(['movie', 'series'] as Kind[]).map(mode => <button key={mode} type="button" aria-pressed={kind === mode} onClick={() => {
                  if (mode === kind) return;
                  setKind(mode);
                  if (mode === 'movie' && operation === 'mux') changeScope(true);
                  setMatchOptions('');
                  setSeasonPolicies([]);
                  setMetadata(previous => previous ? { ...previous, episodes: [], reference_title_format: null } : null);
                  changeSources();
                }}>{mode === 'movie' ? 'Movie' : 'Series'}</button>)}
              </div></fieldset>
              <fieldset><legend>Scope</legend><div className="segments">
                <button type="button" aria-pressed={single} onClick={() => changeScope(true)}>{operation === 'mux' ? 'Single Mux' : 'Single file'}</button>
                <button type="button" aria-pressed={!single} disabled={kind === 'movie' && operation === 'mux'}
                  onClick={() => changeScope(false)}>{operation === 'mux' ? 'Batch Mux' : 'Multiple files'}</button>
              </div></fieldset>
            </div>
            {operation === 'mux' && (kind === 'movie' || single) && <p className="muted">{kind === 'movie'
              ? 'Group related sources into one movie. Open another job tab for a different movie.'
              : 'Choose the episode to mux in Tracks after inspecting the sources.'}</p>}
            <div className="columns source-fields">
              <Field label="Batch title"><input value={name} placeholder={defaultName || 'Use source name'}
                onChange={event => { setName(event.target.value); changeSources(); }} /></Field>
              <Field label="Source label"><input value={sourceLabel} onChange={event => { setSourceLabel(event.target.value); changeSources(); }} required /></Field>
            </div>
            {(desktop || inputPaths.length > 0) && <div className="table-wrap native-inputs"><table aria-label="Selected media">
              <thead><tr><th>Input</th><th>Location</th><th>Actions</th></tr></thead>
              <tbody>{inputPaths.map(path => <tr key={path}>
                <td className="input-name">{basename(path.replace(/[\\/]+$/, '')) || path}</td><td title={path}>{path}</td>
                <td><div className="row-actions">
                  {isArchivePath(path) && <button type="button" onClick={() => extractArchive(path)}>Stage</button>}
                  <button type="button" aria-label={`Remove ${path}`} onClick={() => {
                  setPaths(inputPaths.filter(input => input !== path).join('\n'));
                  changeSources();
                }}>Remove</button></div></td>
              </tr>)}</tbody>
            </table>{!inputPaths.length && <p className="empty">Choose files or a folder to start the batch.</p>}</div>}
            {!desktop && <Field label="Media paths" hint="Enter one server-side file or directory path per line.">
              <textarea rows={2} value={paths} onChange={event => { setPaths(event.target.value); changeSources(); }} />
            </Field>}
            {inputPaths.length > mediaPaths.length && <p className="muted">Stage the archives before adding their extracted media to the batch.</p>}
            <label className="check-row"><input type="checkbox" checked={recursive} onChange={event => { setRecursive(event.target.checked); changeSources(); }} /> Scan subdirectories</label>
            <div className="row-actions">
              <button type="button" disabled={!!busy} onClick={() => chooseLocation('sources')}>{desktop ? 'Add files…' : 'Browse server files or directories'}</button>
              {desktop && <button type="button" disabled={!!busy} onClick={() => chooseLocation('folder')}>Add folder…</button>}
              <button className="primary" disabled={!!busy || (!mediaPaths.length && !stagedSources.length)}><Icon name="tracks" size={15} /> {operation === 'metadata' ? 'Inspect Matroska files' : 'Inspect & match'}</button>
            </div>
          </form>
          {stagedSources.length > 0 && <div className="table-wrap">
            <table><thead><tr><th>Staged label</th><th>Origin</th><th>Paths</th><th>Action</th></tr></thead>
              <tbody>{stagedSources.map((group, index) => <tr key={group.id ?? group.paths[0]}>
                <td><input aria-label={`Label for ${group.label}`} value={group.label} onChange={event => {
                  setStagedSources(previous => previous.map((item, position) => position === index ? { ...item, label: event.target.value } : item));
                  changeSources();
                }} /></td>
                <td>{group.origin}</td><td title={group.paths.join('\n')}>{group.paths.length}</td>
                <td><button type="button" onClick={() => { setStagedSources(previous => previous.filter((_, position) => position !== index)); changeSources(); }}>Remove source group</button></td>
              </tr>)}</tbody>
            </table>
          </div>}
        </Panel>
        <Panel title="Archives and URLs" description="Download or extract into a separate staging directory.">
          <form className="form" onSubmit={acquire} onDragOver={event => {
            if (event.dataTransfer.types.includes('text/uri-list')) event.preventDefault();
          }} onDrop={event => {
            const url = event.dataTransfer.getData('text/uri-list').split(/\r?\n/).find(value => /^https?:\/\//i.test(value));
            if (!url) return;
            event.preventDefault();
            changeAcquisitionMode('url', url);
          }}>
            <div className="segments" role="group" aria-label="Acquisition method">
              <button type="button" aria-pressed={acqMode === 'archive'} onClick={() => { if (acqMode !== 'archive') changeAcquisitionMode('archive'); }}>Archive</button>
              <button type="button" aria-pressed={acqMode === 'url'} onClick={() => { if (acqMode !== 'url') changeAcquisitionMode('url'); }}>Direct URL</button>
            </div>
            <Field label={acqMode === 'archive' ? 'Archive path' : 'Direct media or archive URL'}>
              <input ref={archiveInput} value={acqSource} onChange={event => setAcqSource(event.target.value)} required />
            </Field>
            {acqMode === 'archive' && <button type="button" disabled={!!busy} onClick={() => chooseLocation('archive')}>{desktop ? 'Open archive…' : 'Browse server archives'}</button>}
            {acqMode === 'url' && <>
              <Field label="Destination filename"><input value={filename} onChange={event => setFilename(event.target.value)}
                placeholder={inferredDownload || 'Enter a filename with an extension'} required={!inferredDownload} /></Field>
              <label className="check-row"><input type="checkbox" checked={networkConsent} onChange={event => setNetworkConsent(event.target.checked)} /> Authorize download</label>
              <label className="check-row"><input type="checkbox" checked={extractDownload} onChange={event => setExtractDownload(event.target.checked)} /> Extract after download</label>
              {!config.allow_network && <p className="muted">Network acquisition is disabled in the service configuration.</p>}
              {invalidExtraction && <p className="error" role="alert">Enter an archive filename or turn off extraction.</p>}
            </>}
            <details className="acquisition-options" open={acquisitionParts ? true : undefined}>
              <summary>Multiple files and advanced options</summary>
              <div className="form">
                <Field label={acqMode === 'archive' ? 'Additional archive paths' : 'Additional URLs'}
                  hint={acqMode === 'archive' ? 'Enter one absolute path per line.' : 'Enter one URL per line. Add a filename after a tab if needed.'}>
                  <textarea rows={3} value={acquisitionParts} onChange={event => setAcquisitionParts(event.target.value)} />
                </Field>
                {acqMode === 'archive' && <button type="button" onClick={() => chooseLocation('archive-parts')}>Choose additional archives…</button>}
                <label className="check-row"><input type="checkbox" checked={splitArchive} onChange={event => setSplitArchive(event.target.checked)} />
                  Files are volumes of one archive</label>
                {splitArchive && <p className="muted">Use .001 or .part1.rar in the first field and supply every companion volume below it.</p>}
                {(acqMode === 'archive' || extractDownload) && <Field label="Archive password" hint="Used for this submission. Enter it again if you retry.">
                  <input type="password" autoComplete="off" maxLength={256} value={archivePassword}
                    onChange={event => setArchivePassword(event.target.value)} />
                </Field>}
                {acqMode === 'url' && <>
                  <label className="check-row"><input type="checkbox" checked={customAria} onChange={event => setCustomAria(event.target.checked)} />
                    Customize Aria2</label>
                  {customAria && <div className="columns">
                    {([
                      ['connections', 'Connections per file', 1, 8],
                      ['max_tries', 'Attempts per file', 1, 5],
                      ['speed_kib', 'Speed limit (KiB/s)', 16, 8192],
                      ['timeout_seconds', 'Read timeout (seconds)', 5, 120],
                    ] as const).map(([key, label, min, max]) => <Field key={key} label={label}>
                      <input type="number" required min={min} max={max} value={ariaOptions[key] || ''}
                        onChange={event => setAriaOptions(options => ({ ...options, [key]: Number(event.target.value) }))} />
                    </Field>)}
                  </div>}
                </>}
              </div>
            </details>
            <Field label="Staging directory"><input value={workspace} onChange={event => setWorkspace(event.target.value)} required /></Field>
            <div className="row-actions"><button type="button" disabled={!!busy} onClick={() => chooseLocation('staging')}>{desktop ? 'Choose staging folder…' : 'Browse server staging folders'}</button><button className="primary" disabled={!!busy || invalidExtraction || (acqMode === 'url' && (!config.allow_network || !networkConsent))}>
              <Icon name="download" size={15} /> {acqMode === 'archive' ? 'Extract archive' : extractDownload ? 'Download and extract' : 'Download'}
            </button></div>
          </form>
        </Panel>
      </div>
        <details className="tool-details"><summary>Media tools</summary>
          <ul>{tools.map(tool => <li key={tool.name}>{tool.name} · {tool.available ? 'Available' : 'Missing'}</li>)}</ul>
        </details>
        <AcquisitionJobs jobs={acquisitionJobs} onUse={useAcquisition} onExtract={extractArchive} onCancel={cancelAcquisition} onRemove={removeAcquisition} /></>}
      {view === 'matching' && (inspection ? <>
        <div className="row-actions">
          <button type="button" onClick={() => navigate('sources')}>Edit sources</button>
          <button type="button" className="primary" onClick={() => navigate('tracks')}>Select tracks</button>
        </div>
        <Issues issues={issues} />
        {seasonControls}
        <div className="table-wrap"><table>
          <thead><tr><th>{inspection.session.kind === 'series' ? 'Episode' : 'Movie'}</th><th>Source files</th><th>Assets</th><th>Status</th></tr></thead>
          <tbody>{inspection.matches.groups.map(group => <tr key={episodeLabel(group.episode)}>
            <td>{group.episode ? episodeLabel(group.episode) : inspection.session.name}</td>
            <td>{group.assets.map(asset => <div key={asset.source.path} title={asset.source.path}>{basename(asset.source.path)}</div>)}</td>
            <td>{group.assets.length}</td><td>{group.assets.length ? 'Matched' : 'Review'}</td>
          </tr>)}</tbody>
        </table></div>
        <details className="tool-details">
          <summary>Advanced match options</summary>
          <form className="form" onSubmit={match}>
            <Field label="Import match options (JSON)"><textarea rows={4} value={matchOptions} onChange={event => { setMatchOptions(event.target.value); changeSources(); }} /></Field>
            <button disabled={!!busy}>Reinspect sources</button>
          </form>
        </details>
      </> : <p className="empty">Add files or directories in Sources to begin matching.</p>)}
      {view === 'tracks' && (!inspection || sourcesChanged ? <Panel title="Inspect sources">
        <Empty title="Track list unavailable" body="Inspect the current sources to select tracks." />
        <button className="primary" onClick={() => setView('sources')}>Go to sources</button>
      </Panel> : <>
        <Issues issues={single ? issues.filter(issue => issue.episode && episodeLabel(issue.episode) === episodeLabel(group?.episode ?? null)) : issues}/>
        {seasonControls}
        <TrackWorkspace key={inspection.session.id} inspection={inspection} reference={groupIndex} single={single} choices={choices} draftTracks={draftTracks} preview={preview ?? null}
          attachments={<AttachmentsWorkspace attachments={externalAttachments} onChange={updateAttachments} onBrowse={() => chooseLocation('attachments')} />}
          catalog={catalog} onAddSources={() => { navigate('sources'); chooseLocation('sources'); }}
          onReference={index => { initGroup(inspection, index); resetSelection(); }} onToggle={toggleChoice}
          onEdit={updateChoices} onReorder={reorderChoice} onUseOnly={tracks => {
            setChoices(previous => Object.fromEntries(tracks.map(({ path, track }) => {
              const key = trackKey(path, track.index);
              return [key, previous[key] ?? draftTracks[key] ?? baseChoice(path, track)];
            })));
            resetSelection();
          }} />
        {inspection.session.kind === 'series' && rules && !single && <Panel title="Batch track matching">
          <div className="form">
            <EpisodeOverrides inspection={inspection} rules={rules} overrides={overrides}
              preview={preview ?? null} onChange={value => { setOverrides(value); clearPlan(); }} />
          </div>
        </Panel>}
        {selectionError && <p className="error" role="alert">{selectionError}</p>}
        {preview && <Panel title="Selection preview"
          action={<Badge tone={preview.ready ? 'green' : 'amber'}>{preview.ready ? 'Ready to plan' : 'Review required'}</Badge>}>
          <Issues issues={[...preview.match_issues, ...preview.inspection_warnings, ...preview.issues,
            ...preview.selections.flatMap(selection => selection.issues)]} />
          <div className="table-wrap"><table>
            <thead><tr><th>Group</th><th>Tracks</th><th>Audio encodes</th><th>Status</th></tr></thead>
            <tbody>{preview.selections.map(selection => <tr key={episodeLabel(selection.episode)}>
              <td>{episodeLabel(selection.episode)}</td>
              <td>{selection.tracks.length}{selection.notes?.map(note => <div key={note}><small>{note}</small></div>)}</td>
              <td>{selection.tracks.filter(track => track.action === 'encode').length}</td>
              <td><Badge tone={selection.issues.length ? 'amber' : 'green'}>
                {selection.issues.length ? 'Review' : 'Resolved'}
              </Badge></td>
            </tr>)}</tbody>
          </table></div>
          <div className="row-actions">
            <button className="secondary" onClick={() => exportJson(preview, 'preview.json')}>
              <Icon name="download" size={16}/> Export preview
            </button>
            <button className="primary" disabled={!preview.ready} onClick={() => setView('output')}>
              Configure outputs <Icon name="arrow" size={16}/>
            </button>
          </div>
        </Panel>}
      </>)}
      {view === 'metadata' && (operation === 'metadata' ? <>
        <Issues issues={metadataWarnings} />
        <MetadataEditWorkspace api={api} files={metadataFiles} single={single} series={kind === 'series'}
          network={config.allow_tvmaze !== false} destination={outputDir} busy={!!busy}
          onChange={files => { setMetadataFiles(files); clearPlan(); }} onReview={() => void buildMetadataPlan()} onSources={() => navigate('sources')} />
      </> : inspection ? <MetadataWorkspace api={api} inspection={inspection} metadata={metadata}
        title={metaTitle || batchName} year={year} network={config.allow_tvmaze !== false}
        onTitle={value => { setMetaTitle(value); clearPlan(); }} onYear={value => { setYear(value); clearPlan(); }}
        onMetadata={value => { setMetadata(value); clearPlan(); }} /> : <Panel title="Metadata and TVmaze">
          <p className="empty">Add and inspect sources to edit Matroska metadata. Series mode matches TVmaze episodes to your files.</p>
          <div className="form"><button type="button" onClick={() => navigate('sources')}>Add sources</button></div>
        </Panel>)}
      {view === 'output' && (inspection && !sourcesChanged ? <OutputWorkspace api={api}
        request={preview?.ready && outputDir.trim() && (naming?.mode === 'standalone' || !attachmentInput.error) ? JSON.stringify({ ...selectionInput, output_dir: outputDir.trim(),
          pattern: pattern || null, metadata: currentMetadata(), naming, attachments: naming?.mode === 'standalone' ? [] : attachmentInput.value }) : null}
        series={inspection.session.kind === 'series'} pattern={pattern} naming={naming ?? { directory_pattern: null, separator: null }}
        busy={!!busy} onChange={(value, options) => { setPattern(value); setNaming(options); clearPlan(); }}
        onReview={buildPlan} onMetadata={() => navigate('metadata')}>
        {attachmentInput.error && <p className="error" role="alert">{attachmentInput.error}</p>}
        <button type="button" onClick={() => navigate('tracks')}>Manage attachments</button>
      </OutputWorkspace> : <p className="empty">Inspect the current sources before configuring output.</p>)}
      {view === 'review' && <>
        {!plan && <p className="empty">{operation === 'metadata'
          ? 'Choose Review metadata changes in Metadata to inspect the exact changes before processing.'
          : 'Choose Review outputs in Output to inspect the exact files before processing.'}</p>}
        {plan && <ReviewPlan stored={plan} busy={!!busy} approver={approver} confirmed={confirmed}
          onApprover={setApprover} onConfirm={setConfirmed} onApprove={approve} onEnqueue={enqueue} />}
      </>}
      {view === 'queue' && <>
        {!queueConnection && <p className="muted" role="status">Connecting to live queue updates…</p>}
        <QueueWorkspace jobs={queueJobs} busy={!!busy} onCancel={job => void cancelJob(job.id)} onLog={job => void showLog(job)} />
        <AcquisitionJobs jobs={acquisitionJobs.filter(isActive)} onUse={useAcquisition} onExtract={extractArchive} onCancel={cancelAcquisition} onRemove={removeAcquisition} />
        {!!(completedJobs.length || completedAcquisitions.length) && <div className="row-actions plan-meta">
          <button type="button" onClick={() => navigate('history')}>View completed jobs</button>
        </div>}
      </>}
      {view === 'history' && <>
        {!queueConnection && <p className="muted" role="status">Connecting to live history…</p>}
        <Panel title="Completed jobs" description="Finished muxes, metadata edits and acquisitions."
          action={<button type="button" disabled={!!busy || (!completedJobs.length && !completedAcquisitions.length)} onClick={() => setConfirmClear(true)}>Clear history</button>}>
          {confirmClear && <div className="row-actions plan-meta" role="group" aria-label="Confirm clear history">
            <span>Remove completed entries from this list? Media and staged files are kept.</span>
            <button type="button" disabled={!!busy} onClick={() => setConfirmClear(false)}>Keep history</button>
            <button type="button" className="danger" disabled={!!busy} onClick={() => void clearHistory()}>Clear completed entries</button>
          </div>}
        </Panel>
        <QueueWorkspace jobs={completedJobs} busy={!!busy} history onCancel={() => {}} onLog={job => void showLog(job)} />
        <AcquisitionJobs jobs={completedAcquisitions} onUse={useAcquisition} onExtract={extractArchive} onCancel={cancelAcquisition} onRemove={removeAcquisition} />
      </>}
      {browser && <ServerBrowser api={api} foldersOnly={browser === 'destination' || browser === 'staging'}
        filesOnly={browser === 'attachments' || browser === 'archive' || browser === 'archive-parts'} single={browser === 'archive'} onClose={() => setBrowser(null)}
        onSelect={selected => {
          applyLocations(browser, selected);
          setBrowser(null);
        }} />}
    {log&&<div className="modal-backdrop" onClick={()=>setLog(null)}><section className="modal" role="dialog" aria-modal="true" aria-label="Job log" onClick={e=>e.stopPropagation()}><div className="panel-head"><h2>{log.title} · Log</h2><button className="icon-button" aria-label="Close log" onClick={()=>setLog(null)}>×</button></div><pre>{log.text}</pre></section></div>}
  </WorkspaceFrame>;
}

export function BatchMuxer({ desktop = desktopBridge }: { desktop?: DesktopBridge | null } = {}) {
  const nextId = useRef(2);
  const [connection, setConnection] = useState<Connection>();
  const [tabs, setTabs] = useState([{ id: 1, label: 'Batch Mux', dirty: false, workflow: 'Batch Mux' }]);
  const [current, setCurrent] = useState(1);
  const labelTab = useCallback((id: number, label: string, dirty: boolean, workflow: string) => {
    setTabs(previous => previous.map(tab => tab.id === id && (tab.label !== label || tab.dirty !== dirty || tab.workflow !== workflow)
      ? { ...tab, label, dirty, workflow } : tab));
  }, []);

  function addTab() {
    const id = nextId.current++;
    setTabs(previous => [...previous, { id, label: 'Batch Mux', dirty: false, workflow: 'Batch Mux' }]);
    setCurrent(id);
  }

  function closeTab(index: number) {
    const tab = tabs[index];
    if (tabs.length === 1 || (tab.dirty && !window.confirm(`Close the job tab “${tab.label}” and discard its current settings?`))) return;
    if (tab.id === current) setCurrent((tabs[index + 1] ?? tabs[index - 1]).id);
    setTabs(previous => previous.filter(item => item.id !== tab.id));
  }

  function disconnectAll() {
    const id = nextId.current++;
    setConnection(undefined);
    setTabs([{ id, label: 'Batch Mux', dirty: false, workflow: 'Batch Mux' }]);
    setCurrent(id);
  }

  const jobTabs = connection && <nav className="job-tabs" aria-label="Open job tabs">
    {tabs.map((tab, index) => <div key={tab.id} className="job-tab" data-active={tab.id === current}>
      <button type="button" aria-current={tab.id === current ? 'true' : undefined}
        title={tab.dirty ? `${tab.workflow} · ${tab.label}` : tab.label}
        aria-label={`Job ${index + 1}: ${tab.label}`} onClick={() => setCurrent(tab.id)}>
        {tab.dirty && <small>{tab.workflow} · </small>}{tab.label}
      </button>
      {tabs.length > 1 && <button type="button" className="close-job-tab" aria-label={`Close job tab ${index + 1}`}
        onClick={() => closeTab(index)}>×</button>}
    </div>)}
    <button type="button" className="new-job-tab" aria-label="New job tab" title="New job tab" onClick={addTab}>+</button>
  </nav>;

  return <>{tabs.map(tab => <div key={tab.id} className="job-tab-panel" hidden={tab.id !== current}>
    <App desktop={desktop} initialConnection={connection} onConnected={setConnection} onDisconnected={disconnectAll}
      active={tab.id === current} jobTabs={tab.id === current ? jobTabs : undefined} jobId={tab.id} onLabel={labelTab} />
  </div>)}</>;
}
const rootElement=document.getElementById('root');
if (rootElement) {
  applyTheme(readTheme());
  createRoot(rootElement).render(<StrictMode><BatchMuxer/></StrictMode>);
}
