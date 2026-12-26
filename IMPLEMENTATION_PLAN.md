# Implementation plan — 25-hour initial delivery

The finalized architecture and requirements were recovered from prior project context. The exact 25-hour task breakdown was not available in the current workspace or recovered context (an earlier broader estimate was 49–86 hours). This is a provisional, compressed 25-hour schedule for a working MVP, not a claim of full production readiness or elapsed engineering time. Adjust with the project owner when the exact earlier breakdown becomes available.

| Block | Planned scope | Exit criterion |
|---|---|---|
| 0–5 h | Documentation, monorepo/foundation, typed models, local discovery, FFprobe, tool diagnostics, approval contracts, CLI/API bootstrap, unit/integration tests | Read-only discovery/probe works; contract rejects unapproved/invalid plans; tests pass in available environment |
| 5–10 h | Movie/series grouping and matching, local acquisitions, archive/URL adapters, reference-episode templates, track selection and overrides | A session can be matched and selections previewed reproducibly |
| 10–15 h | Metadata, output naming, resolved plan generation, approval persistence, FFmpeg audio encode and MKVMerge command construction | Approved plan can produce a validated MKV on representative fixtures |
| 15–20 h | SQLite migrations, scheduler, job progress/cancel, artifacts, server endpoints and CLI workflow | Persisted jobs can be controlled and inspected; failures are recorded |
| 20–25 h | React/Vite MVP, Tauri packaging, Docker, documentation, end-to-end verification and fixes | Demonstrable workflow across available targets; explicit packaging/testing gaps recorded |

## Phase management

- Each block begins with feature acceptance criteria and ends with tests, a status report, and a reproducible checkpoint.
- Keep user-visible workflows intact while replacing internal scaffolding.
- Prioritize the core safety and end-to-end path over speculative UI polish.
- No task is marked done solely because a module or folder exists.
- Report blocked dependencies, unverified platforms and any deviations.
- Production hardening, comprehensive packaging on all targets and exhaustive codecs/fixtures may require time beyond the initial MVP schedule.
