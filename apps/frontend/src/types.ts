export type Kind = 'movie' | 'series';
export function isArchivePath(path: string) {
  return /\.(?:zip|7z|rar|tar|gz|bz2|xz|tgz|tbz2?|txz|(?:zip|7z)\.\d{3,6})$/i.test(path);
}
export type StreamKind = 'video' | 'audio' | 'subtitle' | 'attachment' | 'data' | 'unknown';
export type Episode = {season: number; episode: number};
export type Snapshot = {path: string; size: number; mtime_ns: number};
export type Stream = {index: number; kind: StreamKind; codec: string|null; language: string|null; title: string|null; channels: number|null; width: number|null; height: number|null; disposition: {default: boolean; forced: boolean; attached_pic: boolean; hearing_impaired?: boolean; visual_impaired?: boolean; original?: boolean; commentary?: boolean}; attachment_name?: string|null};
export type Asset = {source: Snapshot; streams: Stream[]; container: string|null; duration_seconds: number|null; title?: string|null; format_tags?: [string,string][]};
export type Group = {episode: Episode|null; assets: Asset[]; primary_path: string|null};
export type Issue = {code?: string; message: string; source_path?: string|null; episode?: Episode|null; rule_id?: string|null; path?: string};
export type Inspection = {session: {id: string; name: string; kind: Kind; sources: Snapshot[]}; matches: {groups: Group[]; issues: Issue[]}; warnings: Issue[]};
export type AudioSettings = {
  bitrate_kbps?: number | null;
  quality?: number | null;
  rate_control?: 'cbr' | 'vbr' | 'constrained' | null;
  channels?: number | null;
  sample_rate?: number | null;
  gain_db?: number | null;
  highpass_hz?: number | null;
  lowpass_hz?: number | null;
  opus_application?: 'audio' | 'voip' | 'lowdelay' | null;
  opus_frame_ms?: number | null;
};
export const trackFlagLabels = {
  default: 'Default track', forced: 'Forced display', commentary: 'Commentary',
  hearing_impaired: 'Hearing impaired', visual_impaired: 'Visual impaired', original: 'Original language',
  enabled: 'Track enabled',
};
export type TrackFlag = keyof typeof trackFlagLabels;
export type Choice = {source_path: string; stream_index: number; kind: StreamKind; action: 'copy'|'encode'; audio_codec: string|null; language: string|null; title: string|null; title_format?: string|null; default: boolean|null; forced: boolean|null; audio_settings?: AudioSettings|null; commentary?: boolean|null; hearing_impaired?: boolean|null; visual_impaired?: boolean|null; original?: boolean|null; enabled?: boolean|null; delay_ms?: number|null; mux_options?: Record<string, string>};
export function baseChoice(path: string, stream: Stream): Choice {
  return { source_path: path, stream_index: stream.index, kind: stream.kind, action: 'copy',
    audio_codec: null, language: null, title: null, default: null, forced: null };
}
export type TrackOptionCatalog = Record<string, { label: string; group: string; kinds: StreamKind[];
  choices: string[]; editor: 'text' | 'xml' | 'timestamps'; codecs: string[] }>;
export type AttachmentSetting = { path: string; name: string; mime_type: string; description?: string | null };
export type TrackRule = Omit<Choice, 'kind' | 'source_path' | 'stream_index'> & {
  id: string;
  selector: {kind: StreamKind; language: string | null; title: string | null};
};
export type EpisodeOverride = {
  episode: Episode | null;
  rules: {rule_id: string; replacement: Choice | null}[];
  additional_tracks: Choice[];
};
export type SeasonPolicy = {
  season: number;
  action: 'ask' | 'prefer_source' | 'first' | 'omit';
  source_label?: string;
  preferred_paths?: string[];
  excluded_paths?: string[];
};
export type Preview = {ready: boolean; selections: {episode: Episode|null; tracks: Choice[]; notes?: string[]; issues: Issue[]}[]; issues: Issue[]; match_issues: Issue[]; inspection_warnings: Issue[]};
export type MetadataTrackChange = { number: number; name?: string | null; language?: string | null; default?: boolean | null; forced?: boolean | null };
export type MetadataTagMode = 'preserve' | 'merge' | 'replace' | 'remove';
type MetadataSnapshot = Omit<Snapshot, 'mtime_ns'> & { mtime_ns: string };
export type MetadataSource = { source: MetadataSnapshot; episode?: Episode | null; title: string | null; tracks: {
  number: number; kind: StreamKind; codec: string; name: string | null; language: string | null; default: boolean; forced: boolean;
}[] };
export type FileMetadataChanges = {
  source: MetadataSnapshot; filename: string; title: string | null; tags_mode: MetadataTagMode; tags: Tag[]; tracks: MetadataTrackChange[];
};
export type PlanJob = {id: string; output_path: string; title: string|null; tracks: Choice[]; extract?: boolean; selection_notes?: string[]; global_tags_xml?: string | null; tags: Tag[]; attachments: {name: string; mime_type: string; source: Snapshot; description: string|null}[]; metadata_edit?: {source_path: string; tags_mode: MetadataTagMode; tracks: MetadataTrackChange[]}};
export type StoredPlan = {plan: {id: string; session_id: string; jobs: PlanJob[]; assets: Asset[]}; digest: string; approval: {approved_by: string; approved_at: string}|null; created_at: string};
export type Job = {id: string; plan_id: string; output_job_id: string; output_path: string; state: 'queued'|'running'|'succeeded'|'failed'|'cancelled'; stage: string; progress: number; message: string; error: string|null; cancel_requested: boolean; updated_at: string; operation?: 'mux'|'extract'|'metadata'; result: {size_bytes: number|null; artifact_dir: string; warning: string|null}|null};
export type Tool = {name: string; executable: string|null; available: boolean};
export type Config = {roots: string[]; workers: number; allow_network: boolean; allow_tvmaze?: boolean; version?: string};
export type Acquisition = {method: string; files: Snapshot[]; staging_path: string|null; warnings: Issue[]};
export type AcquisitionJob = {
  id: string;
  kind: 'archive' | 'url';
  label: string;
  workspace: string;
  state: Job['state'];
  stage: string;
  completed_bytes: number;
  total_bytes: number | null;
  bytes_per_second?: number | null;
  cancel_requested: boolean;
  result: Acquisition | null;
  download: Acquisition | null;
  error: string | null;
};
export type Tag = { name: string; value: string };
export type EditableMetadata = { container_title?: string | null; global_tags_xml?: string | null; format_tokens?: boolean; extra_tags?: Tag[]; remove_tags?: string[] };
export type Metadata = {
  title: EditableMetadata & {title: string; year?: number|null; synopsis?: string|null; tvmaze_id?: number|null};
  reference_title_format?: string | null;
  episodes?: (EditableMetadata & {episode: Episode; title?: string|null; synopsis?: string|null; airdate?: string|null; rating?: number|null; tvmaze_id?: number|null})[];
};
export type SourceGroup = {
  id?: string;
  label: string;
  origin: 'local' | 'archive' | 'url';
  paths: string[];
  recursive: boolean;
  excluded: string[];
};
export type WorkspaceSettings = {
  name: string;
  kind: Kind;
  single?: boolean;
  sources: SourceGroup[];
  reference: Episode | null;
  choices: Choice[];
  match_options: unknown;
  overrides: EpisodeOverride[];
  season_policies?: SeasonPolicy[];
  metadata: Metadata | null;
  destination: string | null;
  pattern: string | null;
  naming: OutputNaming | null;
  attachments: unknown;
};
export type WorkspaceDocument = { format: 'batchmuxer-settings'; settings: WorkspaceSettings & { schema_version: 1 } };
export type WorkspaceSelection = { preview: Preview; rules: TrackRule[] };
export type WorkspaceRevision = {
  id: string;
  revision: number;
  settings: WorkspaceSettings & { inspection_id: string | null };
};
export type OutputNaming = { directory_pattern: string | null; separator: '.' | '_' | '-' | ' ' | null; mode?: 'matroska' | 'standalone'; standalone_tracks?: 'both' | 'audio' | 'subtitle' };
export const episodeLabel = (ep: Episode|null) => ep ? `S${String(ep.season).padStart(2,'0')}E${String(ep.episode).padStart(2,'0')}` : 'Movie';
export const episodeKey = (episode: Episode | null) => episode ? `${episode.season}:${episode.episode}` : 'movie';
export const trackKey = (path: string, index: number) => JSON.stringify([path, index]);
export const basename = (path: string) => path.split(/[\\/]/).at(-1) || path;
export const sizeLabel = (bytes: number) => bytes >= 1024**3 ? `${(bytes/1024**3).toFixed(2)} GB` : bytes >= 1024**2 ? `${(bytes/1024**2).toFixed(1)} MB` : `${Math.round(bytes/1024)} KB`;
