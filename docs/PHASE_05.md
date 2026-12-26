# Checkpoint 05 — Web, desktop, deployment and final verification

Implemented the React/TypeScript/Vite web workspace as a thin authenticated client of the Phase 4 API. The workspace covers local/archive/URL acquisition, saved sessions and match warnings, reference-group choices, track flags and audio codec selection, JSON template import/export and episode overrides, metadata and output configuration, exact-plan approval, queue submission, persisted progress, cancellation and job logs.

Added the production static frontend route, service launcher, Tauri 2 desktop source and icons, multi-stage Dockerfile and local-only Compose deployment with environment configuration. The desktop wrapper starts or connects to a separately installed BatchMuxer service, does not expose arbitrary IPC commands, and leaves running jobs alone when the window closes. The Docker definition uses a non-root runtime user and includes media-tool dependencies.

Verification in this Linux environment:
- Python: **124 tests passed, 65 subtests passed** with FFmpeg/FFprobe, MKVMerge, Aria2 and 7-Zip present. No skipped integration tests.
- Real movie and two-episode series fixtures: video copy, audio conversion to Opus, per-episode subtitle override, forced flag, output metadata/tags, attachment, validation and source preservation. Real external archive and URL tests use synthetic local fixtures only.
- React production bundle and TypeScript compilation passed.
- React DOM suite: 3 passed, including the complete real service inspect → reference → preview → plan → approve → enqueue → validated output → log sequence. FFprobe confirmed FFV1 video and Opus audio.
- Real browser execution was attempted; Chromium could not launch because the environment disallowed its socket creation. A portable optional browser smoke test is included. DOM test results are not visual browser verification.
- Tauri CLI parsed the configuration; Rust/Cargo and Linux WebKit prerequisites were unavailable. No native installer was built or verified.
- Docker/Compose runtime unavailable; deployment definitions are source-only and need an actual target build and run.

The MVP source is complete across the five planned blocks. See [release checklist](RELEASE_CHECKLIST.md) for platform and scope limitations.
