# Release qualification — BatchMuxer 0.1.0 MVP

This is a source release checkpoint, not a signed production release or self-contained native application. The 25-hour plan is a scope schedule, not a time sheet.

| Area | Status | Evidence or next action |
|---|---|---|
| Python engine / CLI | Verified in Linux | 124 tests, 65 subtests; all pass with optional external tools available |
| Source acquisition | Verified on local fixtures | Native ZIP/HTTP and 7-Zip/Aria2 tests |
| Real MKV production | Verified in Linux | FFmpeg audio conversion and MKVMerge assembly; FFprobe checked output |
| Movie / multi-episode planning | Verified | Two episodes with reordered streams, subtitle override, forced flag, tagging and external attachment |
| Approvals and safeguards | Verified | Stale/tampered plans, missing approval, output collision, immutable sources, cancellation |
| SQLite / scheduling / API | Verified | Migrations, job claiming and locks, persistent plans and approvals, authenticated endpoints |
| React build | Verified | TypeScript + production Vite build |
| React interaction + real API | Verified | Three DOM tests; real published FFV1/Opus MKV plus retrieved log |
| Actual graphical browser / responsive layout | Not verified | Chromium launch failed due to environment socket restrictions; run browser smoke test on another host |
| Windows/Linux Tauri install package | Not built | Rust/Cargo and Linux WebKit unavailable; build on respective targets and test service startup |
| Docker image and Compose runtime | Not built | Docker unavailable; run target build and inspect volume permissions |
| TVmaze live service | Not verified | Mocked metadata adapter tests; enable only with explicit user consent |

## Reproduce

```sh
uv sync --all-packages --locked
uv run batchmuxer doctor
uv run pytest -q
npm ci --prefix apps/frontend
npm run build --prefix apps/frontend
npm test --prefix apps/frontend
uv run python tests/ui_integration.py
```

The DOM integration driver creates temporary synthetic media and a fresh state directory, starts an isolated backend, runs the optional real-service React test and probes the resulting MKV. The standard frontend command skips that test unless its test endpoint is configured.

On a normal desktop host with Playwright and Chromium installed, run the optional `tests/browser_smoke.py` using the project's Python environment with Playwright available. It checks actual browser interaction, log dialog and mobile overflow in addition to the real mux. Use `--chromium /path/to/chromium` to choose a browser, or `--screenshots /path/to/new/folder` to collect visual evidence. See the operator guide for target deployment commands.

## Known limits and decisions

- Matching/track mapping deliberately rejects ambiguous or unsupported identities instead of guessing. Review and correct matching and preview warnings. Per-episode overrides are JSON in the MVP UI.
- Eight audio encoders are implemented; the end-to-end fixtures exercise Opus. Exotic codecs, every container and actual Windows path behavior are not exhaustively tested.
- Global tags, track metadata and attachments are supported with conservative FFprobe/MKVMerge normalization. Chapter authoring, exhaustive cover-art edge cases and bit-for-bit video payload validation are not promised. The command always copies video and validation checks structural/media metadata.
- Source change detection is path, size and modification timestamp plus fresh probes, not a cryptographic content fingerprint. Schema changes since Phase 2 require a fresh inspection/plan/approval. Never reuse a changed plan.
- Atomic no-replacement publication requires a filesystem capable of hard links; unsupported filesystems fail rather than overwrite. There is no destructive input-cleanup mode.
- Model and CLI approvals are integrity bindings, not signatures; the API stores trusted approvals and uses token authorization. This is a local single-operator service, not a hostile multi-tenant internet application. Filesystem permissions and trusted root configuration are still required; do not expose the service directly on the internet.
- Native installers do not bundle a Python interpreter or media-tool binaries in this checkpoint. Desktop needs the separately installed engine and its built web assets. Container definition is intended to package them but has not been built here.
- No live TVmaze response was fetched as part of final testing. Explicit network enablement is required, and downloaded fixtures were generated for tests on a local HTTP server.
- The exact original hour-by-hour plan was not recoverable at the start; the five-block inferred schedule is documented in IMPLEMENTATION_PLAN.md.
