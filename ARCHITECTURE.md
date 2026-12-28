# BatchMuxer architecture

Status: 0.1.0 MVP source implementation (all five planned work packages). Product name: BatchMuxer; distribution and CLI name: `batchmuxer`.

## Product and invariants

BatchMuxer is a local-first, batch Matroska authoring tool. A user opens the Sources workspace, acquires or discovers media, chooses Movie or Series, matches companion inputs, selects tracks, reviews a concrete output plan, explicitly approves it, and then executes jobs. Video is always stream-copied; only audio can optionally be encoded. Original inputs are not modified by default. No mux execution may occur without a validated, explicitly approved immutable plan.

## Technology decisions

| Layer | Choice |
|---|---|
| Shared engine | Python 3.12+, Pydantic 2 |
| CLI | Typer, Rich |
| Server | FastAPI, Uvicorn |
| Persistence | SQLite, SQLAlchemy, Alembic |
| Settings files | Versioned JSON, shared by WebUI and CLI |
| Web | React, TypeScript, Vite |
| Desktop (Windows/Linux) | Tauri; reuse web UI |
| Tooling | uv workspace, Pytest |
| Acquisition | Local files/folders, Aria2 for URLs, 7-Zip for archives |
| Media | FFprobe for stream metadata, FFmpeg for audio encoding and exact-stream extraction, MKVMerge for final Matroska assembly |
| Distribution | Python library/CLI, headless server, Docker, Windows/Linux desktop |

Desktop, web and CLI must share the engine; do not implement separate mux logic in clients.

## Logical flow

```mermaid
flowchart TD
 UI[Desktop / Web UI] --> API[FastAPI]
 CLI[CLI] --> CORE
 API --> CORE[Shared mux_core]
 PY[Python library] --> CORE
 CORE --> SES[Sources / acquisition / discovery]
 SES --> PROBE[Probe and match]
 PROBE --> SEL[Track selection / reference inheritance]
 SEL --> PLAN[Resolve metadata / output / validate plan]
 PLAN --> APPROVAL[Explicit approval]
 APPROVAL --> QUEUE[Execution / scheduler]
 QUEUE --> ENCODE[Optional audio encode]
 ENCODE --> MUX[MKVMerge]
 QUEUE --> MUX
 QUEUE --> EXTRACT[Standalone audio or subtitle output]
 EXTRACT --> VERIFY
 MUX --> VERIFY[Validate temporary output]
 VERIFY --> COMMIT[Atomic output commit / artifacts]
 CORE --> STORE[SQLite persistence]
```

## Module boundaries

`packages/mux-core/src/mux_core/` is dependency-light and UI-free. Public DTOs are validated, versioned where persisted, and JSON serializable. The client holds the current editable settings. The core and service validate them and persist authoritative inspections, plan revisions, approvals, and jobs.

| Boundary | Responsibility |
|---|---|
| models | Session, source, media asset, stream, selection, job plan and approval contracts |
| acquisition | Download or extract into a dedicated workspace; never alter sources |
| discovery | Deterministic local file inventory, with explicit warnings |
| matching | Associate episode/movie sources with audio, subtitles and other companions |
| probing | Tool adapter and normalized FFprobe metadata; preserve input stream identity |
| selection | Reference-episode rules, per-episode override and track flags |
| encoding | Audio-only conversion, cacheable intermediates |
| muxing | MKVMerge track identity translation and assembly |
| metadata | TVmaze/manual metadata, titles and tags |
| output | Validated custom naming, collision checks and atomic publication |
| execution / scheduler | Approved plans, job lifecycle, cancellation and concurrency |
| artifacts / validation | Logs, reports, manifests, post-mux checks |
| storage | SQLite models, migrations, repositories |
| backends | Shell-free subprocess adapters and capability discovery |

All boundaries above are implemented at MVP level. The checkpoints document actual tests, conservative exclusions and target-runtime limitations. Audio intermediates are per-job temporary files, not a reusable persistent encoding cache.

## Repository

- `packages/mux-core`: shared Python library (`mux_core`).
- `packages/mux-cli`: Typer/Rich client (`mux_cli`), `batchmuxer` command.
- `packages/mux-server`: FastAPI server (`mux_server`).
- `apps/frontend`: React/Vite UI.
- `apps/desktop`: Tauri wrapper for the local Python service.
- `deployment`: Docker and Compose definitions.
- `tests`: unit, integration and end-to-end tests.
- `docs`: decisions and implementation checkpoints.

## Safety decisions (foundation and acquisition)

- Local discovery skips symlink/junction traversal. Network acquisition requires explicit opt-in; external archives/downloads stage in fresh directories without altering originals. ZIP and HTTP(S) have native fallbacks, and 7-Zip writes individual member data through bounded stdout.
- Identify a source with its resolved absolute path, size and nanosecond modification timestamp. This is a change-detection fingerprint, not a cryptographic file-content hash.
- Track identities pair a source path with an FFprobe stream index. MKVMerge track IDs resolve independently. If several MKVMerge IDs match one selected stream, FFmpeg can isolate that stream by index with stream copy before assembly.
- An approved plan carries a SHA-256 digest of canonical plan JSON. Any changed plan must be reapproved; approval is an integrity binding, not user authentication or a signature.
- Validate output paths, duplicate output/track identities, and stale source snapshots. The executor repeats checks before running, uses temporary output and publishes with an atomic no-replacement hard link.
- No shell interpolation; external tool calls pass argument vectors, have timeouts, and collect errors.
- The headless API requires a bearer token, authorized media roots, separate service state and explicit online-operation consent. Jobs are submitted only from stored approved plans; there is no raw command execution endpoint. Use a trusted local single-operator deployment, not a public multi-tenant server.

## Further implementation details and limits

Conservative matching and templates are described in `docs/PHASE_02_DESIGN.md`, media execution and output planning in `docs/PHASE_03_DESIGN.md`, and persistent approvals and scheduling in `docs/PHASE_04_DESIGN.md`. The UI presents server data and never constructs mux commands. Packaged desktop builds launch the bundled Python service on loopback and share its engine and workspace with the WebUI. Development desktop builds can connect to the separately configured local service. A single Uvicorn process holds the scheduler lock and supports one to four concurrent jobs.

Ubuntu verification covers the Linux Tauri packages, rootless Docker Compose runtime, headed Chrome and selected real-media muxes. The Windows build is configured in GitHub Actions. Windows runtime, live TVmaze and broader media compatibility still need qualification. See `docs/RELEASE_CHECKLIST.md`.
