# Release qualification — BatchMuxer 0.1.0 MVP

This is a source release checkpoint, not a signed production release or self-contained native application. The 25-hour plan is a scope schedule, not a time sheet.

| Area | Status | Evidence or next action |
|---|---|---|
| Python engine / CLI | Verified in Linux | Latest run passed 132 tests and 65 subtests. Three mux-writing cases were deselected and had passed in an earlier approved run. |
| Source acquisition | Verified on local fixtures | Native ZIP/HTTP and 7-Zip/Aria2 tests |
| Real MKV production | Verified in Linux | FFmpeg audio conversion and MKVMerge assembly; FFprobe checked output |
| Movie / multi-episode planning | Verified | Synthetic fixtures cover reordered streams and attachments. The 13-episode owner-provided season verified matching and review, with two approved outputs verified separately. |
| Approvals and safeguards | Verified | Stale/tampered plans, missing approval, output collision, immutable sources, cancellation |
| SQLite / scheduling / API | Verified | Migrations, job claiming and locks, persistent plans and approvals, authenticated endpoints |
| React build | Verified | TypeScript + production Vite build |
| React interaction + real API | Verified | Three DOM tests passed and the opt-in live mux test was skipped in the latest run. |
| Graphical browser / responsive layout | Verified | Headed Chrome tested a 13-episode draft, including track filters, five explicit omissions, metadata, naming, draft restoration and approval gating at desktop and 390 px widths. |
| Linux Tauri package | Built | Tauri produced an amd64 `.deb`. The native window and backend startup were checked in Ubuntu WSLg. Native sign-in and the Windows package remain open. |
| Docker image and Compose runtime | Verified in Ubuntu WSL2 | Rootless Compose built the image, served the UI, authenticated requests, inspected a bind-mounted fixture and restored a draft after restart. The service ran as UID/GID 10001. |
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

- Matching and track mapping reject ambiguous or unsupported identities. The UI supports exact replacement, omission, additional tracks and resetting an episode to inheritance.
- Eight audio encoders are implemented; the end-to-end fixtures exercise Opus. Exotic codecs, every container and actual Windows path behavior are not exhaustively tested.
- Global tags, track metadata and attachments are supported with conservative FFprobe/MKVMerge normalization. Chapter authoring, exhaustive cover-art edge cases and bit-for-bit video payload validation are not promised. The command always copies video and validation checks structural/media metadata.
- Source change detection uses path, size, modification timestamp and fresh probes. Changes to an approved plan require fresh approval. The version 2 rollout preserves the canonical digest of compatible version 1 plans.
- Atomic no-replacement publication requires a filesystem capable of hard links; unsupported filesystems fail rather than overwrite. There is no destructive input-cleanup mode.
- Model and CLI approvals are integrity bindings, not signatures; the API stores trusted approvals and uses token authorization. This is a local single-operator service, not a hostile multi-tenant internet application. Filesystem permissions and trusted root configuration are still required; do not expose the service directly on the internet.
- Desktop requires the separately installed Python engine, media tools and built web assets. The verified Docker image includes those dependencies.
- No live TVmaze response was fetched as part of final testing. Explicit network enablement is required, and downloaded fixtures were generated for tests on a local HTTP server.
- The exact original hour-by-hour plan was not recoverable at the start; the five-block inferred schedule is documented in IMPLEMENTATION_PLAN.md.
