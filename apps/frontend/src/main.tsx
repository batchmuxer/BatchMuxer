import { StrictMode, useEffect, useMemo, useState } from 'react';
import { createRoot } from 'react-dom/client';
import type { FormEvent, ReactNode } from 'react';
import { Api, exportJson } from './api';
import { basename, episodeLabel, trackKey } from './types';
import type { AcquisitionJob, Choice, Config, DraftSettings, EpisodeOverride, Group, Inspection, Issue, Job, Kind, Metadata, OutputNaming, Preview, SeasonPolicy, SessionDraft, SourceGroup, StoredPlan, Stream, Template, Tool } from './types';
import { AcquisitionJobs } from './AcquisitionJobs';
import { OutputWorkspace } from './OutputWorkspace';
import { MetadataWorkspace } from './MetadataWorkspace';
import { EpisodeOverrides } from './EpisodeOverrides';
import { ReviewPlan } from './ReviewPlan';
import { SeasonPolicies } from './SeasonPolicies';
import { ServerBrowser } from './ServerBrowser';
import { TrackWorkspace } from './TrackWorkspace';
import { WorkspaceFrame } from './WorkspaceFrame';
import type { View } from './WorkspaceFrame';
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
function linePaths(text:string) {return text.split('\n').map(x=>x.trim()).filter(Boolean);}
function baseChoice(path:string, stream:Stream):Choice {return {source_path:path,stream_index:stream.index,kind:stream.kind,action:'copy',audio_codec:null,language:null,title:null,default:null,forced:null};}

export function App() {
  const [api,setApi]=useState<Api|null>(null), [token,setToken]=useState(''), [config,setConfig]=useState<Config|null>(null);
  const [tools,setTools]=useState<Tool[]>([]), [sessions,setSessions]=useState<Inspection[]>([]), [templates,setTemplates]=useState<Template[]>([]), [plans,setPlans]=useState<StoredPlan[]>([]), [jobs,setJobs]=useState<Job[]>([]);
  const [view,setView]=useState<View>('home'), [busy,setBusy]=useState(''), [error,setError]=useState(''), [notice,setNotice]=useState('');
  const [session,setSession]=useState<Inspection|null>(null), [template,setTemplate]=useState<Template|null>(null), [preview,setPreview]=useState<Preview|null>(null), [plan,setPlan]=useState<StoredPlan|null>(null);
  const [name,setName]=useState(''), [kind,setKind]=useState<Kind>('series'), [paths,setPaths]=useState(''), [matchOptions,setMatchOptions]=useState('');
  const [acqMode,setAcqMode]=useState<'archive'|'url'>('archive'), [acqSource,setAcqSource]=useState(''), [workspace,setWorkspace]=useState(''), [filename,setFilename]=useState(''), [networkConsent,setNetworkConsent]=useState(false);
  const [extractDownload, setExtractDownload] = useState(false);
  const [acquisitionJobs, setAcquisitionJobs] = useState<AcquisitionJob[]>([]);
  const [stagedSources, setStagedSources] = useState<SourceGroup[]>([]);
  const [naming, setNaming] = useState<OutputNaming | null>(null);
  const [groupIndex,setGroupIndex]=useState(0), [choices,setChoices]=useState<Record<string,Choice>>({}), [templateName,setTemplateName]=useState('Reference tracks'), [importTemplate,setImportTemplate]=useState('');
  const [overrides, setOverrides] = useState<EpisodeOverride[]>([]);
  const [seasonPolicies, setSeasonPolicies] = useState<SeasonPolicy[]>([]);
  const [outputDir,setOutputDir]=useState(''), [pattern,setPattern]=useState(''), [metaTitle,setMetaTitle]=useState(''), [year,setYear]=useState(''), [metadata,setMetadata]=useState<Metadata|null>(null), [attachments,setAttachments]=useState('');
  const [approver,setApprover]=useState('Local operator'), [confirmed,setConfirmed]=useState(false), [log,setLog]=useState<{title:string;text:string}|null>(null);
  const [browser, setBrowser] = useState<'sources' | 'destination' | null>(null);
  const [recursive, setRecursive] = useState(true);
  const [sourceLabel, setSourceLabel] = useState('Local media');
  const [draft, setDraft] = useState<SessionDraft | null>(null);
  const [drafts, setDrafts] = useState<SessionDraft[]>([]);
  const group:Group|undefined=session?.matches.groups[groupIndex];
  const activeJobs = [...jobs, ...acquisitionJobs].filter(job => job.state === 'queued' || job.state === 'running').length;
  const matchIssues = session?.matches.issues.filter(issue => !['ambiguous_primary', 'missing_video'].includes(issue.code ?? '')) ?? [];
  const issues = session ? [...matchIssues, ...session.warnings] : [];
  const attachmentInput = useMemo(() => {
    try {
      return { value: parseJson(attachments, []), error: '' };
    } catch {
      return { value: [], error: 'Enter valid JSON for the external attachments.' };
    }
  }, [attachments]);
  const selectedChoices=useMemo(()=>Object.values(choices),[choices]);

  async function action(label:string, fn:()=>Promise<void>) {
    setBusy(label);setError('');setNotice('');
    try {await fn();} catch(e) {setError(e instanceof Error?e.message:String(e));} finally{setBusy('');}
  }
  async function refresh(client:Api) {
    const [a,b,c,d,e,f,g]=await Promise.all([client.request<Inspection[]>('/api/sessions'),client.request<Template[]>('/api/templates'),client.request<StoredPlan[]>('/api/plans'),client.request<Job[]>('/api/jobs'),client.request<Tool[]>('/api/tools'),client.request<SessionDraft[]>('/api/drafts'),client.request<AcquisitionJob[]>('/api/acquisition-jobs')]);
    setSessions(a);setTemplates(b);setPlans(c);setJobs(d);setTools(e);setDrafts(f);setAcquisitionJobs(g);
  }
  useEffect(()=>{if(!api)return;let cancelled=false;
    const interval = setInterval(() => {
      api.request<Job[]>('/api/jobs').then(value => { if (!cancelled) setJobs(value); }).catch(() => {});
      api.request<AcquisitionJob[]>('/api/acquisition-jobs').then(value => { if (!cancelled) setAcquisitionJobs(value); }).catch(() => {});
    }, 1600);
    return()=>{cancelled=true;clearInterval(interval);};
  },[api]);
  function resetSelection() {setTemplate(null);setPreview(null);setPlan(null);setConfirmed(false);setOverrides([]);}
  function initGroup(report:Inspection,index:number) {
    setGroupIndex(index);
    const g=report.matches.groups[index];const init:Record<string,Choice>={};
    if(g?.primary_path) for(const a of g.assets) if(a.source.path===g.primary_path) for(const s of a.streams)
      if(!s.disposition.attached_pic&&(s.kind==='video'||s.kind==='audio'))init[trackKey(a.source.path,s.index)]=baseChoice(a.source.path,s);
    setChoices(init);
  }
  function selectSession(report:Inspection, inputPaths = report.session.sources.map(source => source.path)) {
    setSession(report);resetSelection();setSeasonPolicies([]);initGroup(report,0);setName(report.session.name);setKind(report.session.kind);
    setPaths(inputPaths.join('\n'));setMetaTitle(report.session.name);setMetadata(null);setYear('');
    setTemplateName(report.session.name+' tracks');
  }
  const clearPlan=()=>{setPlan(null);setConfirmed(false);};

  function navigate(workspace: View) {
    setView(workspace);
    setError('');
    setNotice('');
  }

  function addPaths(selected: string[]) {
    setPaths(previous => [...new Set([...linePaths(previous), ...selected])].join('\n'));
    clearPlan();
  }

  function setDestination(path: string) {
    setOutputDir(path);
    clearPlan();
  }

  function disconnect() {
    setApi(null);
    setConfig(null);
    setSession(null);
    setJobs([]);
    setSessions([]);
    setTemplates([]);
    setPlans([]);
    setDraft(null);
    setDrafts([]);
    setAcquisitionJobs([]);
    setStagedSources([]);
    setView('home');
    resetSelection();
    setError('');
  }

  function sessionMetadata(): Metadata | null {
    return !metaTitle.trim() && !name.trim() ? null : {
      ...metadata, title: { ...metadata?.title, title: metaTitle || name, year: year ? Number(year) : null },
    };
  }

  function draftSettings(): DraftSettings {
    if (attachmentInput.error && naming?.mode !== 'standalone') throw new Error(attachmentInput.error);
    const savedAttachments = attachmentInput.error ? draft?.settings.attachments ?? [] : attachmentInput.value;
    const inputPaths = linePaths(paths);
    const primary = draft?.settings.sources.find(source => source.origin === 'local');
    const sources = inputPaths.length ? [{ ...primary, label: sourceLabel, paths: inputPaths,
      recursive, origin: 'local' as const, excluded: primary?.excluded ?? [] }, ...stagedSources] : stagedSources;
    return {
      name, kind, sources, inspection_id: session?.session.id ?? null, template_id: template?.id ?? null,
      reference: kind === 'series' ? group?.episode ?? null : null, choices: selectedChoices,
      match_options: parseJson(matchOptions, {}), overrides, season_policies: seasonPolicies,
      metadata: sessionMetadata(), naming, destination: outputDir.trim() || null, pattern: pattern || null,
      attachments: savedAttachments,
    };
  }

  async function persistDraft(client: Api) {
    const settings = draftSettings();
    const saved = draft
      ? await client.request<SessionDraft>(`/api/drafts/${draft.id}/revise`, { revision: draft.revision, settings })
      : await client.request<SessionDraft>('/api/drafts', settings);
    if (!saved.settings.inspection_id && session) {
      setSession(null);
      resetSelection();
      setChoices({});
    }
    setDraft(saved);
    setStagedSources(saved.settings.sources.filter(source => source.origin !== 'local'));
    return saved;
  }

  async function saveDraft() {
    if (!api || !name.trim()) return;
    await action('Saving session', async () => {
      await persistDraft(api);
      await refresh(api);
      setNotice('Session saved.');
    });
  }

  async function openDraft(identifier: string) {
    if (!api) return;
    await action('Opening session', async () => {
      const current = await api.request<SessionDraft>(`/api/drafts/${identifier}`);
      const settings = current.settings;
      const source = settings.sources.find(group => group.origin === 'local');
      if (settings.inspection_id) {
        const inspection = await api.request<Inspection>(`/api/sessions/${settings.inspection_id}`);
        selectSession(inspection, source?.paths ?? []);
        const index = inspection.matches.groups.findIndex(item => episodeLabel(item.episode) === episodeLabel(settings.reference));
        if (index >= 0) initGroup(inspection, index);
        setChoices(Object.fromEntries(settings.choices.map(choice => [trackKey(choice.source_path, choice.stream_index), choice])));
      } else {
        setSession(null);
        resetSelection();
        setChoices({});
      }
      setDraft(current);
      setName(settings.name);
      setKind(settings.kind);
      setPaths(source?.paths.join('\n') ?? '');
      setRecursive(source?.recursive ?? true);
      setSourceLabel(source?.label ?? 'Local media');
      setStagedSources(settings.sources.filter(group => group.origin !== 'local'));
      setMatchOptions(JSON.stringify(settings.match_options));
      const savedTemplate = templates.find(item => item.id === settings.template_id) ?? null;
      setTemplate(savedTemplate);
      setOverrides(settings.overrides);
      setSeasonPolicies(settings.season_policies ?? []);
      setMetadata(settings.metadata);
      setMetaTitle(settings.metadata?.title.title ?? settings.name);
      setYear(settings.metadata?.title.year?.toString() ?? '');
      setOutputDir(settings.destination ?? '');
      setPattern(currentFilenameTokens(settings.pattern ?? ''));
      setNaming(settings.naming ? { ...settings.naming,
        directory_pattern: settings.naming.directory_pattern ? currentFilenameTokens(settings.naming.directory_pattern) : null,
      } : null);
      setAttachments(JSON.stringify(settings.attachments));
      setView(settings.inspection_id ? 'matching' : 'sources');
      if (settings.inspection_id && savedTemplate) {
        setPreview(await api.request<Preview>('/api/preview', {
          session_id: settings.inspection_id, template_id: savedTemplate.id, overrides: settings.overrides, season_policies: settings.season_policies ?? [],
        }));
      }
    });
  }
  async function connect(e:FormEvent) {
    e.preventDefault();
    await action('Connecting',async()=>{const client=new Api(token.trim());const cfg=await client.request<Config>('/api/config');await refresh(client);setConfig(cfg);setApi(client);setToken('');setWorkspace(cfg.roots[0]||'');setOutputDir(cfg.roots[0]?cfg.roots[0].replace(/[\\/]$/,'')+(cfg.roots[0].includes('\\')?'\\':'/')+'outputs':'');setNotice('Connected to local service');});
  }
  async function match(e:FormEvent) {e.preventDefault();if(!api)return;await action('Inspecting media',async()=>{
    const saved = await persistDraft(api);
    const { draft: inspected, inspection: result } = await api.request<{ draft: SessionDraft; inspection: Inspection }>(
      `/api/drafts/${saved.id}/inspect`, { revision: saved.revision });
    selectSession(result, linePaths(paths));
    setDraft(inspected);
    const seasons = new Set(result.matches.groups.map(group => group.episode?.season));
    setSeasonPolicies((inspected.settings.season_policies ?? []).filter(policy => seasons.has(policy.season)));
    setMetadata(inspected.settings.metadata);
    setMetaTitle(inspected.settings.metadata?.title.title ?? result.session.name);
    setYear(inspected.settings.metadata?.title.year?.toString() ?? '');
    await refresh(api);
    setView('matching');
    setNotice(result.matches.issues.filter(issue => !['ambiguous_primary', 'missing_video'].includes(issue.code ?? '')).length || result.warnings.length?'Review the matching issues before selecting tracks.':'Sources matched. Review reference tracks next.');
  });}
  async function acquire(event: FormEvent) {
    event.preventDefault();
    if (!api) return;
    await action('Queueing acquisition', async () => {
      const job = await api.request<AcquisitionJob>(`/api/acquisition-jobs/${acqMode}`, acqMode === 'archive'
        ? { path: acqSource, workspace }
        : { url: acqSource, filename, workspace, allow_network: networkConsent, extract: extractDownload });
      setAcquisitionJobs(previous => [job, ...previous.filter(item => item.id !== job.id)]);
      setNotice('Acquisition added to the queue.');
    });
  }

  function useAcquisition(job: AcquisitionJob) {
    if (!job.result) return;
    const imported = job.result.staging_path ? [job.result.staging_path] : job.result.files.map(file => file.path);
    setStagedSources(previous => previous.some(group => group.paths[0] === imported[0]) ? previous : [
      ...previous, { label: job.label, origin: job.kind, paths: imported, recursive: true, excluded: [] },
    ]);
    clearPlan();
    setView('sources');
  }

  function extractArchive(path: string) {
    setAcqMode('archive');
    setAcqSource(path);
    setView('sources');
  }

  async function cancelAcquisition(job: AcquisitionJob) {
    if (!api) return;
    await action('Cancelling acquisition', async () => {
      const cancelled = await api.request<AcquisitionJob>(`/api/acquisition-jobs/${job.id}/cancel`, {});
      setAcquisitionJobs(previous => previous.map(item => item.id === job.id ? cancelled : item));
    });
  }
  function updateChoices(keys: string[], patch: Partial<Choice>) {
    setChoices(previous => Object.fromEntries(Object.entries(previous).map(([key, choice]) => [
      key, keys.includes(key) ? { ...choice, ...patch } : choice,
    ])));
    resetSelection();
  }

  function reorderChoice(from: string, to: string) {
    setChoices(previous => {
      const entries = Object.entries(previous);
      const fromIndex = entries.findIndex(([key]) => key === from);
      const toIndex = entries.findIndex(([key]) => key === to);
      if (fromIndex < 0 || toIndex < 0 || fromIndex === toIndex) return previous;
      const [entry] = entries.splice(fromIndex, 1);
      entries.splice(toIndex, 0, entry);
      return Object.fromEntries(entries);
    });
    resetSelection();
  }
  function toggleChoice(path:string,s:Stream) {const key=trackKey(path,s.index);setChoices(prev=>{const next={...prev};if(next[key])delete next[key];else next[key]=baseChoice(path,s);return next;});resetSelection();}
  async function createTemplate() {if(!api||!session||!group)return;await action('Creating template',async()=>{
    const value=await api.request<Template>('/api/templates',{session_id:session.session.id,name:templateName,reference:group.episode,choices:selectedChoices});setTemplate(value);setPreview(null);clearPlan();await refresh(api);setNotice('Reference template saved.');
  });}
  function useTemplate(value: Template | null) {
    setTemplate(value);
    setOverrides([]);
    setPreview(null);
    clearPlan();
  }

  async function loadTemplate() {if(!api)return;await action('Importing template',async()=>{const value=await api.request<Template>('/api/templates/import',parseJson(importTemplate,{}));useTemplate(value);await refresh(api);setNotice('Template imported.');});}
  function previewPayload() {if(!session||!template)throw new Error('Select a session and template first');return {session_id:session.session.id,template_id:template.id,overrides,season_policies:seasonPolicies};}
  async function resolvePreview() {if(!api)return;await action('Resolving selection',async()=>{const value=await api.request<Preview>('/api/preview',previewPayload());setPreview(value);clearPlan();setNotice(value.ready?'All groups resolved. Review the output plan next.':'Resolve the reported track or match issues.');});}
  async function buildPlan(e:FormEvent) {e.preventDefault();if(!api)return;await action('Building plan',async()=>{
    const saved = await persistDraft(api);
    const result = await api.request<StoredPlan>(`/api/drafts/${saved.id}/plan`, { revision: saved.revision });
    setPlan(result);setConfirmed(false);await refresh(api);setView('review');setNotice('Immutable plan created. Review it before approval.');
  });}
  async function approve() {if(!api||!plan)return;await action('Approving plan',async()=>{const result=await api.request<StoredPlan>(`/api/plans/${plan.plan.id}/approve`,{digest:plan.digest,approved_by:approver,confirm:confirmed});setPlan(result);await refresh(api);setNotice('Exact plan approved.');});}
  async function enqueue() {if(!api||!plan)return;await action('Queueing jobs',async()=>{await api.request<Job[]>(`/api/plans/${plan.plan.id}/enqueue`,{});await refresh(api);setView('queue');setNotice('Approved jobs submitted to queue.');});}
  async function cancelJob(id:string) {if(!api)return;await action('Requesting cancellation',async()=>{await api.request(`/api/jobs/${id}/cancel`,{});setJobs(await api.request<Job[]>('/api/jobs'));});}
  async function showLog(job:Job) {if(!api)return;await action('Loading log',async()=>{const result=await api.request<{text:string}>(`/api/jobs/${job.id}/log`);setLog({title:basename(job.output_path),text:result.text||'(No process log is available for this job.)'});});}

  if(!api||!config) return <main className="connect-page"><div className="connect-brand"><div className="brand-mark"><span/><span/><span/></div><strong>BatchMuxer</strong></div><div className="connect-card"><div className="connect-orbit"><Icon name="tracks" size={40}/></div><h1>Connect to your workspace</h1><p>Enter the access token configured for your local BatchMuxer service.</p><form onSubmit={connect}><Field label="Access token"><input type="password" value={token} onChange={e=>setToken(e.target.value)} autoComplete="off" required autoFocus placeholder="BATCHMUXER_TOKEN"/></Field>{error&&<div className="error" role="alert">{error}</div>}<button className="primary wide" disabled={!!busy||!token}>{busy||'Connect'} <Icon name="arrow"/></button></form><small>Media stays on your authorized filesystem. No account or cloud upload is required.</small></div></main>;

  return <WorkspaceFrame
    view={view} onNavigate={navigate} onRefresh={() => action('Refreshing', () => refresh(api))}
    onDisconnect={disconnect} onSave={saveDraft} canSave={!!name.trim() && !busy}
    sessionName={draft?.settings.name ?? session?.session.name} destination={outputDir}
    onDestination={setDestination} onReview={() => navigate(plan ? 'review' : 'output')}
    onBrowse={() => { navigate('sources'); setBrowser('sources'); }} onBrowseDestination={() => setBrowser('destination')}
    readiness={issues.length ? 'Matching needs review' : plan?.approval ? 'Plan approved' : plan ? 'Ready for approval' : session ? 'Session open' : 'No session'}
    warnings={issues.length} episodeCount={session?.session.kind === 'series' ? session.matches.groups.length : null}
    sourceCount={session?.session.sources.length ?? 0} activeJobs={activeJobs}
  >
      {busy && <div className="loading" role="status">{busy}…</div>}
      {error && <div className="error" role="alert">{error}<button onClick={() => setError('')} aria-label="Dismiss error">×</button></div>}
      {notice && <div className="notice" role="status">{notice}<button onClick={() => setNotice('')} aria-label="Dismiss notification">×</button></div>}
      {view === 'home' && <>
        <div className="row-actions"><button type="button" className="primary" onClick={() => {
          setSession(null);
          setDraft(null);
          resetSelection();
          setSeasonPolicies([]);
          setPaths('');
          setName('');
          setMatchOptions('');
          setMetaTitle('');
          setMetadata(null);
          setYear('');
          setPattern('');
          setNaming(null);
          setAttachments('');
          setSourceLabel('Local media');
          setRecursive(true);
          setStagedSources([]);
          setView('sources');
        }}>New session</button></div>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Session</th><th>Mode</th><th>Sources</th><th>Output groups</th><th>Status</th></tr></thead>
            <tbody>{drafts.map(item => <tr key={item.id}>
              <td><button className="link-button" type="button" onClick={() => openDraft(item.id)}>{item.settings.name}</button></td>
              <td>{item.settings.kind}</td><td>{item.settings.sources.length} groups</td><td>—</td>
              <td>{item.settings.inspection_id ? 'Inspected' : 'Draft'}</td>
            </tr>)}{sessions.filter(item => !drafts.some(value => value.settings.inspection_id === item.session.id)).map(item => <tr key={item.session.id}>
              <td><button className="link-button" type="button" onClick={() => {
                if (session?.session.id !== item.session.id) {
                  setDraft(null);
                  setStagedSources([]);
                  selectSession(item);
                }
                navigate('matching');
              }}>{item.session.name}</button></td>
              <td>{item.session.kind}</td><td>{item.session.sources.length}</td><td>{item.matches.groups.length}</td>
              <td>{item.matches.issues.length || item.warnings.length ? 'Needs review' : 'Matched'}</td>
            </tr>)}</tbody>
          </table>
          {!sessions.length && !drafts.length && <p className="empty">No sessions yet</p>}
        </div>
        <details className="tool-details"><summary>Media tools</summary>
          <ul>{tools.map(tool => <li key={tool.name}>{tool.name} · {tool.available ? 'Available' : 'Missing'}</li>)}</ul>
        </details>
      </>}
      {view === 'sources' && <><div className="columns source-workspace">
        <Panel title="Local files and directories">
          <form className="form" onSubmit={match}>
            <Field label="Session name"><input value={name} onChange={event => setName(event.target.value)} required /></Field>
            <Field label="Source label"><input value={sourceLabel} onChange={event => setSourceLabel(event.target.value)} required /></Field>
            <div className="segments" role="group" aria-label="Session mode">
              {(['movie', 'series'] as Kind[]).map(mode => <button key={mode} type="button" aria-pressed={kind === mode}
                onClick={() => setKind(mode)}>{mode === 'movie' ? 'Movie' : 'Series'}</button>)}
            </div>
            <Field label="Media paths" hint="Enter one file or directory path per line.">
              <textarea rows={6} value={paths} onChange={event => { setPaths(event.target.value); clearPlan(); }} />
            </Field>
            <label className="check-row"><input type="checkbox" checked={recursive} onChange={event => setRecursive(event.target.checked)} /> Scan subdirectories</label>
            <div className="row-actions">
              <button type="button" onClick={() => setBrowser('sources')}>Browse files or directories</button>
              <button className="primary" disabled={!!busy || (!linePaths(paths).length && !stagedSources.length)}>Inspect &amp; match</button>
            </div>
          </form>
          {stagedSources.length > 0 && <div className="table-wrap">
            <table><thead><tr><th>Staged label</th><th>Origin</th><th>Paths</th><th>Action</th></tr></thead>
              <tbody>{stagedSources.map((group, index) => <tr key={group.id ?? group.paths[0]}>
                <td><input aria-label={`Label for ${group.label}`} value={group.label} onChange={event => {
                  setStagedSources(previous => previous.map((item, position) => position === index ? { ...item, label: event.target.value } : item));
                  clearPlan();
                }} /></td>
                <td>{group.origin}</td><td title={group.paths.join('\n')}>{group.paths.length}</td>
                <td><button type="button" onClick={() => { setStagedSources(previous => previous.filter((_, position) => position !== index)); clearPlan(); }}>Remove source group</button></td>
              </tr>)}</tbody>
            </table>
          </div>}
        </Panel>
        <Panel title="Archives and URLs">
          <form className="form" onSubmit={acquire} onDragOver={event => {
            if (event.dataTransfer.types.includes('text/uri-list')) event.preventDefault();
          }} onDrop={event => {
            const url = event.dataTransfer.getData('text/uri-list').split(/\r?\n/).find(value => /^https?:\/\//i.test(value));
            if (!url) return;
            event.preventDefault();
            setAcqMode('url');
            setAcqSource(url);
          }}>
            <div className="segments" role="group" aria-label="Acquisition method">
              <button type="button" aria-pressed={acqMode === 'archive'} onClick={() => { setAcqMode('archive'); setAcqSource(''); }}>Archive</button>
              <button type="button" aria-pressed={acqMode === 'url'} onClick={() => { setAcqMode('url'); setAcqSource(''); }}>Direct URL</button>
            </div>
            <Field label={acqMode === 'archive' ? 'Archive path' : 'Direct media or archive URL'}>
              <input value={acqSource} onChange={event => setAcqSource(event.target.value)} required />
            </Field>
            {acqMode === 'url' && <>
              <Field label="Destination filename"><input value={filename} onChange={event => setFilename(event.target.value)} required /></Field>
              <label className="check-row"><input type="checkbox" checked={networkConsent} onChange={event => setNetworkConsent(event.target.checked)} /> Authorize download</label>
              <label className="check-row"><input type="checkbox" checked={extractDownload} onChange={event => setExtractDownload(event.target.checked)} /> Extract after download</label>
              {!config.allow_network && <p className="muted">Network acquisition is disabled in the service configuration.</p>}
            </>}
            <Field label="Staging directory"><input value={workspace} onChange={event => setWorkspace(event.target.value)} required /></Field>
            <div className="row-actions"><button disabled={!!busy || (acqMode === 'url' && (!config.allow_network || !networkConsent))}>
              {acqMode === 'archive' ? 'Extract archive' : 'Download'}
            </button></div>
          </form>
        </Panel>
      </div><AcquisitionJobs jobs={acquisitionJobs} onUse={useAcquisition} onExtract={extractArchive} onCancel={cancelAcquisition} /></>}
      {view === 'matching' && (session ? <>
        <div className="row-actions">
          <button type="button" onClick={() => navigate('sources')}>Edit sources</button>
          <button type="button" className="primary" onClick={() => navigate('tracks')}>Select tracks</button>
        </div>
        <Issues issues={issues} />
        <div className="table-wrap"><table>
          <thead><tr><th>{session.session.kind === 'series' ? 'Episode' : 'Movie'}</th><th>Source files</th><th>Assets</th><th>Status</th></tr></thead>
          <tbody>{session.matches.groups.map(group => <tr key={episodeLabel(group.episode)}>
            <td>{group.episode ? episodeLabel(group.episode) : session.session.name}</td>
            <td>{group.assets.map(asset => <div key={asset.source.path} title={asset.source.path}>{basename(asset.source.path)}</div>)}</td>
            <td>{group.assets.length}</td><td>{group.assets.length ? 'Matched' : 'Review'}</td>
          </tr>)}</tbody>
        </table></div>
        <details className="tool-details">
          <summary>Advanced match options</summary>
          <form className="form" onSubmit={match}>
            <Field label="Import match options (JSON)"><textarea rows={4} value={matchOptions} onChange={event => setMatchOptions(event.target.value)} /></Field>
            <button disabled={!!busy}>Reinspect sources</button>
          </form>
        </details>
      </> : <p className="empty">Add files or directories in Sources to begin matching.</p>)}
      {view==='tracks'&&(!session?<Panel title="Choose a session"><Empty title="No active session" body="Create or open a session from Home / Sessions."/><button className="primary" onClick={()=>setView('sources')}>Go to sources</button></Panel>:<>
        <div className="context-bar"><span className="muted">Active session</span><strong>{session.session.name}</strong><Badge>{session.session.kind}</Badge><button className="link-button" onClick={()=>setView('sources')}>Change</button></div>
        <Issues issues={issues}/>
        <TrackWorkspace key={session.session.id} inspection={session} reference={groupIndex} choices={choices} preview={preview}
          onReference={index => { initGroup(session, index); resetSelection(); }} onToggle={toggleChoice}
          onEdit={updateChoices} onReorder={reorderChoice} onUseOnly={tracks => {
            setChoices(previous => Object.fromEntries(tracks.map(({ path, track }) => {
              const key = trackKey(path, track.index);
              return [key, previous[key] ?? baseChoice(path, track)];
            })));
            resetSelection();
          }} />
        <div className="inline-form">
          <Field label="Template name"><input value={templateName} onChange={event => setTemplateName(event.target.value)} /></Field>
          <button className="primary" disabled={!!busy || !group || !selectedChoices.some(choice => choice.kind !== 'attachment') || !templateName.trim()}
            onClick={createTemplate}>Save reference template</button>
        </div>
        <Panel title="Template and episode overrides">
          <div className="form">
            <Field label="Saved template"><select value={template?.id ?? ''}
              onChange={event => useTemplate(templates.find(item => item.id === event.target.value) ?? null)}>
              <option value="">Select a template</option>
              {templates.filter(item => item.template.kind === session.session.kind).map(item =>
                <option key={item.id} value={item.id}>{item.template.name}</option>)}
            </select></Field>
            {template && <div className="row-actions">
              <Badge tone="green">{template.template.rules.length} rules</Badge>
              <button onClick={() => exportJson(template.template, 'template.json')}>Export template</button>
            </div>}
            <details><summary>Import template JSON</summary>
              <Field label="Template JSON"><textarea value={importTemplate} onChange={event => setImportTemplate(event.target.value)} rows={5} /></Field>
              <button disabled={!!busy || !importTemplate.trim()} onClick={loadTemplate}>Import</button>
            </details>
            {session.session.kind === 'series' && <SeasonPolicies inspection={session}
              policies={seasonPolicies} sources={draft?.settings.sources ?? stagedSources}
              onChange={value => { setSeasonPolicies(value); setPreview(null); clearPlan(); }} />}
            {template && <EpisodeOverrides key={template.id} inspection={session} rules={template.template.rules}
              overrides={overrides} preview={preview} onChange={value => {
                setOverrides(value); setPreview(null); clearPlan();
              }} />}
            <button className="primary" disabled={!!busy || !template} onClick={resolvePreview}>Resolve batch selection</button>
          </div>
        </Panel>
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
      {view === 'metadata' && (session ? <MetadataWorkspace api={api} inspection={session} metadata={metadata}
        title={metaTitle} year={year} network={config.allow_network}
        onTitle={value => { setMetaTitle(value); clearPlan(); }} onYear={value => { setYear(value); clearPlan(); }}
        onMetadata={value => { setMetadata(value); clearPlan(); }} /> : <p className="empty">Open a session to edit metadata.</p>)}
      {view === 'output' && (session && template ? <OutputWorkspace api={api}
        request={preview?.ready && outputDir.trim() && (naming?.mode === 'standalone' || !attachmentInput.error) ? JSON.stringify({ ...previewPayload(), output_dir: outputDir,
          pattern: pattern || null, metadata: sessionMetadata(), naming, attachments: naming?.mode === 'standalone' ? [] : attachmentInput.value }) : null}
        series={session.session.kind === 'series'} pattern={pattern} naming={naming ?? { directory_pattern: null, separator: null }}
        busy={!!busy} onChange={(value, options) => { setPattern(value); setNaming(options); clearPlan(); }}
        onReview={buildPlan} onMetadata={() => navigate('metadata')}>
        {attachmentInput.error && <p className="error" role="alert">{attachmentInput.error}</p>}
        <details><summary>Import external attachments (JSON)</summary>
          <Field label="External attachments"><textarea rows={3} value={attachments} onChange={event => { setAttachments(event.target.value); clearPlan(); }} /></Field>
        </details>
      </OutputWorkspace> : <p className="empty">Resolve a session’s track selection before generating an output plan.</p>)}
      {view === 'review' && <>
        {plans.length>0&&<Panel title="Saved plans"><Field label="Select a stored plan"><select value={plan?.plan.id||''} onChange={e=>{setPlan(plans.find(p=>p.plan.id===e.target.value)||null);setConfirmed(false);}}><option value="">Choose plan</option>{plans.map(p=><option value={p.plan.id} key={p.plan.id}>{basename(p.plan.jobs[0].output_path)} · {p.plan.jobs.length} job(s) · {p.approval?'Approved':'Draft'}</option>)}</select></Field></Panel>}
        {!plan && <p className="empty">Generate a plan in Output or select a saved plan to review.</p>}
        {plan && <ReviewPlan stored={plan} busy={!!busy} approver={approver} confirmed={confirmed}
          onApprover={setApprover} onConfirm={setConfirmed} onApprove={approve} onEnqueue={enqueue} />}
      </>}
      {view === 'queue' && <><div className="table-wrap">
        <table className="queue-table">
          <thead><tr><th>Output</th><th>State</th><th>Stage</th><th>Progress</th><th>Message</th><th>Actions</th></tr></thead>
          <tbody>{jobs.map(job => <tr key={job.id}>
            <td title={job.output_path}>{basename(job.output_path)}</td>
            <td><Badge tone={job.state === 'succeeded' ? 'green' : job.state === 'failed' ? 'red' : 'neutral'}>{job.state}</Badge></td>
            <td>{job.stage}</td>
            <td><progress value={job.progress} max={100} aria-label={`Progress for ${basename(job.output_path)}`} /> {job.progress}%</td>
            <td>{job.error || job.result?.warning || job.message}</td>
            <td><div className="row-actions">
              <button type="button" onClick={() => showLog(job)}>View log</button>
              {(job.state === 'queued' || job.state === 'running') && <button type="button" className="danger"
                disabled={job.cancel_requested || !!busy} onClick={() => cancelJob(job.id)}>{job.cancel_requested ? 'Cancelling…' : 'Cancel job'}</button>}
            </div></td>
          </tr>)}</tbody>
        </table>
        {!jobs.length && <p className="empty">No queued jobs</p>}
      </div><AcquisitionJobs jobs={acquisitionJobs} onUse={useAcquisition} onExtract={extractArchive} onCancel={cancelAcquisition} /></>}
      {browser && <ServerBrowser api={api} foldersOnly={browser === 'destination'} onClose={() => setBrowser(null)}
        onSelect={selected => {
          if (browser === 'destination') setDestination(selected[0]);
          else addPaths(selected);
          setBrowser(null);
        }} />}
    {log&&<div className="modal-backdrop" onClick={()=>setLog(null)}><section className="modal" role="dialog" aria-modal="true" aria-label="Job log" onClick={e=>e.stopPropagation()}><div className="panel-head"><h2>{log.title} · Log</h2><button className="icon-button" aria-label="Close log" onClick={()=>setLog(null)}>×</button></div><pre>{log.text}</pre></section></div>}
  </WorkspaceFrame>;
}
const rootElement=document.getElementById('root');
if(rootElement) createRoot(rootElement).render(<StrictMode><App/></StrictMode>);
