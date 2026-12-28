# BatchMuxer operator guide

## Media and state

Use your own or authorized media. Keep sources in a dedicated existing directory and choose a new destination subdirectory for output. The API allows only configured roots. The SQLite database, acquired-file staging records and artifacts are service state; keep the service data directory separate from every authorized media root. Back up state while the service is stopped.

Local inventory includes standalone font, XML, and chapter files. Folder-based session inspection probes playable media and subtitle streams. Add standalone files such as fonts explicitly in the plan's attachments. Chapter authoring is pending.

An existing output is never silently replaced. Choose a different name or destination, then regenerate and approve. If an input changes after inspection, inspect again and create a fresh plan. Plans made by earlier checkpoints are not guaranteed execution-compatible with the final probe schema.

## Web workspace

Follow README startup. Multiple roots are separated by the OS path separator (colon on Linux, semicolon on Windows). Specify absolute source paths (one per line); these are paths on the service machine, not browser uploads. The source screen also accepts archive extraction and explicit online URL acquisition. Enable network operations at service launch using `BATCHMUXER_ALLOW_NETWORK=1` only if wanted; acquisition also requires per-request consent.

Use **Home / Sessions** to reopen a saved draft, or **Session → Save session** or `Ctrl+S` to save edits. **Sources** accepts file and directory paths directly, with a server-side picker and a subdirectory scan option. Files that already exist on the server are read in place. Archives and direct URLs are separate acquisition actions. Generating a plan saves the active session revision. Editing and saving that draft invalidates approval and first enqueue for plans tied to earlier revisions. Already queued jobs retain their frozen plans.

Use **Extract archive** for a local archive path, or **Direct URL** to stage a media file or archive. For an archive URL, select **Extract after download** to run both stages in one job. **Acquisition tasks** appears in Sources and Queue with progress and cancel controls. Use **Add staged sources** to add a completed acquisition to the active session.

In **Multiplexer**, filter the reference episode’s tracks by kind, language, title or codec. Select a track to edit its settings. After saving a reference template, resolve the batch selection. If an optional track is absent in some episodes, use **Omit where missing** alongside its template rule, then resolve again. Use **Output** to preview each path before building the approval plan. For a nested series layout, select **Show and season folders** or enter a relative directory template such as `{show}/Season {season:02}`.

- **Sources:** assign a movie or series, inspect files/folders and review match warnings. Use match-options JSON for explicit manual corrections (see Phase 2 workflow).
- **Track selection:** choose one reference group, select desired video/audio/subtitles/attachment tracks and configure titles, languages and flags. The audio action is copy or one of eight encoders. Video is never encoded. Save a reference template. Choose an existing template or import JSON and review the resolved preview. Per-episode override JSON is described in the Phase 2 workflow guide.
- **Plan:** configure manual metadata, optional TVmaze series details, filename tokens and external attachment JSON. Defaults are movie title + optional year, or series name + episode label. Review the exact digest, paths, tracks, flags and metadata. Check the confirmation box and approve the exact plan. Enqueue is a separate action.
- **Queue:** observe persisted states and progress, cancel a pending/running job, view the job log. Closing the browser does not interrupt the service.

## CLI

The CLI works without a browser or server. The [Phase 2 guide](PHASE_02_WORKFLOW.md) includes reference choices and override formats.

```sh
uv run batchmuxer doctor
uv run batchmuxer scan /path/to/media
uv run batchmuxer probe /path/to/media/Movie.mkv
uv run batchmuxer match /path/to/media --kind series --name "Sample Series" > matches.json
uv run batchmuxer template-create matches.json --choices choices.json --name "My tracks" --reference S01E01 > template.yaml
uv run batchmuxer preview matches.json template.yaml > preview.json
uv run batchmuxer plan matches.json preview.json --output-dir /path/to/new-outputs > plan.json
```

Review the entire plan JSON before running the next two commands. Approval is bound to the canonical plan digest, not just its filename.

```sh
uv run batchmuxer approve plan.json --approved-by "Local operator" --confirm --out approval.json
uv run batchmuxer execute plan.json approval.json --artifacts /path/to/job-logs
```

For the persistent-queue alternative rather than immediate execution, inspect `batchmuxer queue-submit --help`, `batchmuxer worker --help`, `batchmuxer jobs --help`, and `batchmuxer cancel-job --help`. Do not run two worker processes against one DB. An immediate CLI executor and a service should not independently target the same output directories simultaneously.

Manual metadata, attachments, naming format and TVmaze arguments are described by `batchmuxer plan --help` and the Phase 3 design. The core library is importable as `mux_core`; the examples demonstrate discovery and approval contract construction.

## Deployment

### Desktop (Tauri 2, Windows/Linux)

Install the Python backend and native media tools first as in the README, then install Rust/Cargo and the Tauri platform build prerequisites (Windows C++ toolchain/WebView2 or Linux WebKitGTK and system development libraries). With the README environment configuration set:

```sh
npm ci --prefix apps/frontend
npm ci --prefix apps/desktop
npm run build --prefix apps/frontend
npm run dev --prefix apps/desktop
# To build platform packages on a configured machine:
npm run build --prefix apps/desktop
```

The wrapper expects the service on 127.0.0.1:8000 and will try to start `batchmuxer-server` from PATH if not already present. You may point `BATCHMUXER_SERVER_EXECUTABLE` to the actual launcher in your Python environment. Alternatively start the service explicitly first. It needs the built UI set via `BATCHMUXER_FRONTEND` if not in the source-tree default directory. The desktop window does not stop the service when closed, so queued jobs can continue. Stop the backend explicitly. No self-contained embedded Python/media-tools installer is included.

Desktop build configurations and icons are provided; a native compiler and WebKitGTK were not available in the implementation environment, so no binary installer was produced.

### Docker

From `deployment/`, copy `.env.example` to `.env`, create a new random token, and configure `BATCHMUXER_MEDIA_DIR` to an existing host directory. Ensure the container UID/GID 10001 can read sources and write new output in the bind mount (adjust host directory ownership/ACLs as appropriate).

```sh
docker compose config
docker compose up --build -d
docker compose logs -f
```

Use http://127.0.0.1:8000 and the configured token. Paths inside the UI start with `/media`, not host paths. The service runs as a non-root user, uses the named state volume, and binds its host port to loopback. Do not publish it directly to the internet. Stop with `docker compose down` (without `-v` to retain state). The Docker runtime was unavailable in the implementation environment.
