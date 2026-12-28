# Backend implementation plan for the confirmed workflow

**Status** The owner approved the contract changes. The existing engine, CLI, and FastAPI service remain the shared processing path.

## Editable sessions and source groups

Add an Alembic migration for versioned session drafts. A draft stores a stable session ID and revision, its movie/series mode, source groups with stable IDs and display labels, original path/URL provenance, include/exclude settings, options for scan and matching, and the operator’s settings for tracks, metadata, and output. Keep immutable inspections, templates, plans, approvals, and job records readable through their existing interfaces. Opening a legacy inspection may initialize a new draft from its stored sources. Its legacy plan and approval remain tied to their existing plan ID and digest.

Draft writes include the revision that was edited. Concurrent clients get a revision conflict and a chance to reload. A plan generated from a draft records its draft revision in the service. A later edit makes a pending approval or enqueue from the old revision unavailable. Already queued jobs continue with their frozen plans. The API and CLI use models and operations exposed by `mux_core`.

Directory and file paths are primary inputs. A source group may also refer to a local ZIP/7-Zip archive, a direct media URL, or a direct archive URL. Persist download/extraction task records and provenance as background operations managed by the existing service. A direct archive URL can be downloaded and then extracted under the same explicit acquisition request. Preserve the network opt-in and archive safety constraints. Rescan updates inventory and leaves manual assignments recorded against stable source identities, with stale assignment diagnostics where needed.

## Matching and track inheritance

Add declarative matching rules per source group and preserve explicit choices separately. Resolve season association and offsets, profile-specific patterns, title/path evidence and sequential mapping to candidates. Return candidate reasons and conflicts. Limit custom regex execution and pattern/input size. Provide corrected/excluded state and choose deterministic ordering without using order to silently resolve ambiguous matches.

Introduce a versioned selection schema for semantic matching and sparse overrides. Store source-group identity, media kind, language, title, codec, channel layout, existing flags, and optional relative-position evidence. Resolve field overrides on top of the reference and expose field provenance. A required missing track blocks, optional omits, fallback requires an explicitly selected alternative, and skip produces no output job for that episode. Preserve v1 template parsing. Keep FFprobe indices and MKVMerge IDs separate.

## Resolved media plan and output

Version the plan schema when new settings change execution. Capture approved audio settings, filter parameters, flags, sync, chapters, attachment selection, exact paths, order, and effective metadata. Keep v1 plans readable with their existing fingerprints and digest. Bind execution to typed, validated options. Structured audio parameters map to codec-specific argument builders without arbitrary FFmpeg options or shell interpolation. Copy-only video and MKVMerge final assembly remain enforced centrally.

Use the same core renderer for previews, approval, and execution path validation. Support safe component templates below an authorized destination, documented token aliases/formatting, presets, and per-output collision diagnostics. Preview sanitization and reject traversal and existing destinations. Add configurable source or TVmaze metadata, editing, and bulk validation.

## Queue and release evidence

Use persistent queue states for acquisition and mux jobs and report meaningful tool progress. Define a validated publish checkpoint with enough information to reconcile a completed file with a job after interruption, then test power-loss and cancellation boundaries. Retry can create a new attempt only when the destination is still free and the exact plan and sources remain valid. Any repackaged application uses this same backend and approved UI.

Test upgrades from populated legacy databases and preserve v1 plan digests. For synthetic integration, compare video packets, verify audio/metadata/subtitles/chapters with installed tools, and exercise file, directory, archive, and URL acquisition. Use graphical browser evidence and separate native Tauri and Docker build/runtime evidence.

## Revisioned draft checkpoint

Database revision `0003` persists session drafts and associates generated plans with the draft ID and revision. A stale edit, approval, or initial enqueue returns `409`. Existing queued jobs continue with their approved plans. Legacy inspections, templates, plan documents, and approval digests remain available. Draft inspection uses persisted directory or file paths, source labels, recursion, and exclusions. The browser can save and reopen drafts with the original directory choice, metadata, and output fields.

Verified with populated SQLite migration tests, real-tool draft/API tests, and headed Chrome against the local service. After a browser reload and reconnect, the saved draft restored its directory path, metadata year, destination, and theme. The draft’s UI-generated plan was reviewed without enqueueing it.

## Background acquisition checkpoint

Database revision `0004` adds persistent acquisition jobs. The existing scheduler runs a background acquisition worker for archives, direct media URLs, and direct archive URLs with an explicit extract option. Sources and Queue both show stage, transferred bytes, results and cancellation. Successful staged data can be added as a labeled draft source group. The API hides the URL from job history and clears terminal request details from the active job record. The service still requires explicit online consent and authorized staging directories.

Verified real Aria2 download followed by real 7-Zip extraction, byte progress, cancellation during a slow local download, staging cleanup, and persisted task history. Headed Chrome exercised a local ZIP, a direct URL, direct archive download-and-extract, and adding staged sources while moving between workspaces. The non-mux Python run reported **130 passed, 3 deselected, 65 subtests passed**. The three exact mux-writing tests passed separately in the earlier backend checkpoint. The React/Vite build passed, with **2 DOM tests passed and 1 opt-in live mux test skipped**.

## Plan settings and output validation checkpoint

Version 2 binds typed audio encoding settings, commentary flags and per-track delay to the exact approved plan. Version 1 plans remain readable with their canonical digests. The shared renderer resolves nested output names and blocks existing paths, portable duplicates and unsafe directory components. A read-only preview uses that same renderer.

On the owner-provided Better Call Saul season, all 13 sources matched without scan warnings. Every episode had two English CC tracks with indistinguishable identification metadata and five episodes were missing the separate forced-English track. Selection stayed conservative for the CC pair. The browser verified explicit omission for the five missing instances.

Two separately approved episodes completed. S06E01 preserved 80,309 AV1 packets, 104,677 E-AC-3 packets and both selected subtitle packet signatures. S06E13 preserved 99,715 AV1 packets and the selected Spanish subtitle packet signature, with a verified stereo 48 kHz Opus encode. Both original file hashes were unchanged. The Python run reported **132 passed, 3 deselected, 65 subtests passed**. The deselected tests write additional outputs and were exercised separately in an earlier approved run.

## Track extraction and ambiguity checkpoint

Schema version 3 binds track-only Matroska and native extraction outputs, the new disposition flags, and recorded season resolutions to the immutable approval document. Previous plan versions retain their original digests. Selection accepts audio and subtitle tracks without video and supports an exact reference choice even when its source has multiple video files or indistinguishable stream descriptions. Later episodes can use a named source, first available match, explicit omission, or manual review. Episode overrides have priority.

Standalone jobs bind one FFprobe stream, the approved copy or audio encode operation, and a codec-matched suffix. Matroska assembly still uses MKVMerge. When MKVMerge has multiple equally compatible IDs, execution can isolate the approved stream by FFprobe index with a stream copy before assembly. Session and episode metadata provide distinct container titles and editable global tags.

The CLI and authenticated browser produced review documents for both output types with FFprobe 8.0.1 and MKVToolNix 97.0. All five fixture and authorized source hashes matched, including the two Better Call Saul episodes. The earlier approved Season 6 plan kept its original digest. The focused Python run passed 138 tests and 71 subtests. Three earlier mux-writing cases were excluded from this run. The revised workflows were verified through review and the approval boundary. Media execution remains a separate user action.

## File settings checkpoint

The WebUI and `batchmuxer review-settings` accept version 1 BatchMuxer JSON settings. The file describes the movie or series, source grouping and matching, concrete reference track choices, episode overrides, metadata and output options. Loading it probes current sources inside authorized roots. Unavailable local media paths can be corrected in Sources. Selection and output preview use the shared Python core directly. The service keeps internal revision records for exact-plan approval, along with previously stored records and compatible API routes.

Verified a real FFprobe subtitle fixture in the authenticated API, browser export and import against two owner-provided Season 6 episodes, and CLI review of the exact file Chrome exported. Chrome reproduced output names, selected streams and season settings after clearing the workspace. The two workflow modes also verified that importing and reviewing settings creates no media jobs. Five source hashes and the previously approved Season 6 plan digest matched.

## Episode metadata and portable Ubuntu checkpoint

Reference episode titles drive the episode filename token. Series plans write an empty container title and no implicit episode tags by default. Explicit batch and episode metadata can use formatting tokens, and Review shows the resolved values. TVmaze fetches a show and its episode list, then applies only the chosen fields to selected episodes. Title and tag values are validated before materializing a review. The TVmaze runtime flow was tested offline with controlled fixtures.

Progress reads machine-readable FFmpeg timing and MKVMerge percentages. The Queue distinguishes validation and publication from media processing, and shows successful, failed and cancelled totals. Two approved subtitle-only outputs were checked with FFprobe and MKVToolNix and preserved every source hash. The Ubuntu portable build used the already installed packages, media tools and frontend dependencies. It was inspected and run from a separate extracted folder with a minimal environment.

## Multiplexer controls, TVmaze, and live queue

The shared browser and desktop shell follows the MKVToolNix Multiplexer layout with a tool rail, source file list, track list, option groups, output tabs, and a bottom destination bar. Schema version 4 binds allowlisted track options and validated global tag XML to the approved plan. Track and global XML accept inline values. Track UIDs are assigned by the muxer, and video bitstream rewriting remains outside the copy-only workflow.

The TVmaze control is available independently of direct URL acquisition. It supports a typed show ID and title search. Episode name, description, rating, and release date can be selected as reference fields or mapped to explicit tags. The episode preview and tag application expose ordering controls. A fixture-backed browser run verified the interaction without external lookups.

The service emits queue snapshots over an authenticated event stream when its worker changes jobs. The browser no longer polls the two list endpoints. One real archive acquisition verified publication of a terminal state on the same stream. The exact owner-approved MKV check also verified display dimensions, copied HEVC, track XML and nested global tags with the source digest preserved.
