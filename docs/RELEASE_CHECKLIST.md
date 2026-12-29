# Release qualification — BatchMuxer 0.1.0 MVP

This checkpoint records the MVP and unsigned release artifacts. The 25-hour plan documents the planned scope.

| Area | Status | Evidence or next action |
|---|---|---|
| Python engine / CLI | Verified in Linux | Latest run passed 151 tests and 71 subtests. Three media-writing cases were excluded and passed in an earlier approved run. |
| Source acquisition | Verified on local fixtures | Native ZIP/HTTP and 7-Zip/Aria2 tests |
| Real MKV production | Verified in Linux | FFmpeg audio conversion and MKVMerge assembly; FFprobe checked output |
| Movie / multi-episode planning | Verified | Synthetic fixtures cover reordered streams and attachments. The 13-episode owner-provided season verified matching and review, with two approved outputs verified separately. |
| Approvals and safeguards | Verified | Stale/tampered plans, missing approval, output collision, immutable sources, cancellation |
| SQLite / scheduling / API | Verified | Migrations, job claiming and locks, persistent plans and approvals, authenticated endpoints |
| React build | Verified | TypeScript + production Vite build |
| React interaction + real API | Verified | Eight DOM tests passed. The opt-in live mux test was skipped. |
| Graphical browser / responsive layout | Verified | Headed Chrome verified two competing S04E01 sources, Season 6 ambiguity policies, Matroska and standalone output review, metadata overrides, settings file round-trip and a 390 px viewport. |
| Settings import and export | Verified on Ubuntu | Chrome exported settings for two episodes, cleared the workspace, reopened the JSON and reproduced the selected subtitle paths. The CLI reviewed the exported file. No media job was started. |
| Linux Tauri packages | Verified on Ubuntu 26.04.1 x86-64 | Built desktop `0.1.2` offline. Verified the `.deb` version, launcher icon and three installed icon sizes, native WebView sign-in, and continued service availability after closing the window. |
| Windows Tauri packages | CI configured | The Windows x86-64 job stages the bundled runtime, builds the NSIS installer and portable `.zip`, and uploads both with checksums. Hosted execution and Windows GUI behavior are unverified. |
| Docker image and Compose runtime | Verified in Ubuntu WSL2 | Rootless Compose built the image, served the UI, authenticated requests, inspected a bind-mounted fixture and restored a draft after restart. The service ran as UID/GID 10001. |
| Native extraction and track-only Matroska | Verified through review | FFprobe inspected authorized source files, and CLI and Chrome verified exact stream choices, output formats, paths and the approval boundary. Actual export is pending user execution. |
| Episode metadata and progress | Verified in Linux | Two owner-approved subtitle-only MKVs were validated with FFprobe and MKVToolNix. The first has no container title or episode tags. The second has the exact formatted title and COMMENT tag. The source and fixture hashes matched. |
| Ubuntu browser bundle | Verified on 26.04.1 x86-64 | Release `0.1.0-r4` passed checksum, relocated launch, bundled media-tool diagnostics, and the shared frontend and favicon smoke test. |
| TVmaze lookup and tag ordering | Verified offline | Default-visible lookup supports direct ID and name search. Fixture responses exercised ratings, descriptions, dates, episode ordering and selected tag ordering. |
| Advanced reference and global tags | Verified on approved local media | MKVMerge produced a copied HEVC track with explicit display dimensions, a subtitle tag and nested global tag XML. The source digest matched. |
| Queue transport | Verified in headed Chrome | One authenticated event stream delivered a real archive acquisition to completion. The browser made no GET polls to the job or acquisition list endpoints. |
| Unified Tracks and name formats | Verified in headed Chrome | Dragged a track into first position, moved it using both buttons, selected an embedded attachment, and added an external file. Two episodes showed independently formatted track names in review, with empty container titles. No mux was started. |
| App branding | Verified on Ubuntu | The sign-in and workspace share a PNG generated from `logo.png`. Headed Chrome loaded the same asset as the favicon and displayed the logo in both themes. The Windows installer and uninstaller reference the regenerated `.ico`; Windows package execution remains pending. |

The portable launcher reserves its loopback port before requesting a browser. With a separate test service already listening on port 8000, the browser request targeted the fresh release on a free port. An explicit `--port 8000` returned a bind error without requesting a browser. The test left the older archive and extracted folder in place.

The shared launcher handles the `KeyboardInterrupt` Uvicorn can raise after a graceful Ctrl+C shutdown. A regression test opened an authenticated queue stream and verified its closure, a successful exit, and clean shutdown logs. The patched extracted Linux `0.1.2` runtime passed the same check twice with one isolated state directory. The existing archive checksum still matches.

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
- Native release builds include the Python engine, media tools and built web assets. They use the host's WebKitGTK or WebView2. The verified Docker image continues to package the headless engine and web assets.
- No live TVmaze response was fetched as part of final testing. Explicit network enablement is required, and downloaded fixtures were generated for tests on a local HTTP server.
- The exact original hour-by-hour plan was not recoverable at the start; the five-block inferred schedule is documented in IMPLEMENTATION_PLAN.md.
