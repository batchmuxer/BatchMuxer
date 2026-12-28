# Release qualification — BatchMuxer 0.1.0 MVP

This is a source release checkpoint, not a signed production release or self-contained native application. The 25-hour plan is a scope schedule, not a time sheet.

| Area | Status | Evidence or next action |
|---|---|---|
| Python engine / CLI | Verified in Linux | Latest run passed 149 tests and 71 subtests. Three media-writing cases were excluded and passed in an earlier approved run. |
| Source acquisition | Verified on local fixtures | Native ZIP/HTTP and 7-Zip/Aria2 tests |
| Real MKV production | Verified in Linux | FFmpeg audio conversion and MKVMerge assembly; FFprobe checked output |
| Movie / multi-episode planning | Verified | Synthetic fixtures cover reordered streams and attachments. The 13-episode owner-provided season verified matching and review, with two approved outputs verified separately. |
| Approvals and safeguards | Verified | Stale/tampered plans, missing approval, output collision, immutable sources, cancellation |
| SQLite / scheduling / API | Verified | Migrations, job claiming and locks, persistent plans and approvals, authenticated endpoints |
| React build | Verified | TypeScript + production Vite build |
| React interaction + real API | Verified | Seven DOM tests passed. The opt-in live mux test was skipped. |
| Graphical browser / responsive layout | Verified | Headed Chrome verified two competing S04E01 sources, Season 6 ambiguity policies, Matroska and standalone output review, metadata overrides, settings file round-trip and a 390 px viewport. |
| Settings import and export | Verified on Ubuntu | Chrome exported settings for two episodes, cleared the workspace, reopened the JSON and reproduced the selected subtitle paths. The CLI reviewed the exported file. No media job was started. |
| Linux Tauri package | Built | The updated amd64 `.deb` built offline. The Ubuntu WSLg WebView signed in and requested the shared UI and queue event stream. The Windows package remains open. |
| Docker image and Compose runtime | Verified in Ubuntu WSL2 | Rootless Compose built the image, served the UI, authenticated requests, inspected a bind-mounted fixture and restored a draft after restart. The service ran as UID/GID 10001. |
| Native extraction and track-only Matroska | Verified through review | FFprobe inspected authorized source files, and CLI and Chrome verified exact stream choices, output formats, paths and the approval boundary. Actual export is pending user execution. |
| Episode metadata and progress | Verified in Linux | Two owner-approved subtitle-only MKVs were validated with FFprobe and MKVToolNix. The first has no container title or episode tags. The second has the exact formatted title and COMMENT tag. The source and fixture hashes matched. |
| Ubuntu portable bundle | Verified on 26.04.1 x86-64 | Release `0.1.0-r2` has a distinct archive and extraction folder. Verified its checksum, relocated launch, CLI and bundled media tools, and compared served HTML, JS and CSS against the production build. Headed Chrome exercised the Multiplexer, TVmaze controls, output review and live archive queue directly from the extracted release. |
| TVmaze lookup and tag ordering | Verified offline | Default-visible lookup supports direct ID and name search. Fixture responses exercised ratings, descriptions, dates, episode ordering and selected tag ordering. |
| Advanced reference and global tags | Verified on approved local media | MKVMerge produced a copied HEVC track with explicit display dimensions, a subtitle tag and nested global tag XML. The source digest matched. |
| Queue transport | Verified in headed Chrome | One authenticated event stream delivered a real archive acquisition to completion. The browser made no GET polls to the job or acquisition list endpoints. |

The portable launcher reserves its loopback port before requesting a browser. With a separate test service already listening on port 8000, the browser request targeted the fresh release on a free port. An explicit `--port 8000` returned a bind error without requesting a browser. The test left the older archive and extracted folder in place.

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

- The default ambiguity policy asks for review. Season policies allow a named source, the first available match, or omission. Episode overrides remain available for individual choices.
- Eight audio encoders are implemented; the end-to-end fixtures exercise Opus. Exotic codecs, every container and actual Windows path behavior are not exhaustively tested.
- Global tags, track metadata and attachments are supported with conservative FFprobe/MKVMerge normalization. Chapter authoring, exhaustive cover-art edge cases and bit-for-bit video payload validation are not promised. The command always copies video and validation checks structural/media metadata.
- Source change detection uses path, size, modification timestamp and fresh probes. Changes to an approved plan require fresh approval. Version 3 preserves the canonical digests of previously approved plans.
- Atomic no-replacement publication requires a filesystem capable of hard links; unsupported filesystems fail rather than overwrite. There is no destructive input-cleanup mode.
- Model and CLI approvals are integrity bindings, not signatures; the API stores trusted approvals and uses token authorization. This is a local single-operator service, not a hostile multi-tenant internet application. Filesystem permissions and trusted root configuration are still required; do not expose the service directly on the internet.
- Desktop requires the separately installed Python engine, media tools and built web assets. The verified Docker image includes those dependencies.
- No live TVmaze response was fetched as part of final testing. Explicit network enablement is required, and downloaded fixtures were generated for tests on a local HTTP server.
- The exact original hour-by-hour plan was not recoverable at the start; the five-block inferred schedule is documented in IMPLEMENTATION_PLAN.md.
