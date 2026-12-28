# BatchMuxer operator guide

## Media and state

Use your own or authorized media. Keep sources in a dedicated existing directory and choose a new destination subdirectory for output. The API allows only configured roots. The SQLite database, acquired-file staging records and artifacts are service state; keep the service data directory separate from every authorized media root. Back up state while the service is stopped.

Local inventory includes standalone font, XML, and chapter files. Folder-based session inspection probes playable media and subtitle streams. Add standalone files such as fonts explicitly in the plan's attachments. Chapter authoring is pending.

An existing output is never silently replaced. Choose a different name or destination, then regenerate and approve. If an input changes after inspection, inspect again and create a fresh plan. Plans made by earlier checkpoints are not guaranteed execution-compatible with the final probe schema.

## Web workspace

Follow README startup. Multiple roots are separated by the OS path separator (colon on Linux, semicolon on Windows). Specify absolute source paths (one per line); these are paths on the service machine, not browser uploads. The source screen also accepts archive extraction and explicit online URL acquisition. Enable network operations at service launch using `BATCHMUXER_ALLOW_NETWORK=1` only if wanted; acquisition also requires per-request consent.

Use **Home / Sessions** to reopen a saved draft, or **Session → Save session** or `Ctrl+S` to save edits. **Sources** accepts file and directory paths directly, with a server-side picker and a subdirectory scan option. Files that already exist on the server are read in place. Archives and direct URLs are separate acquisition actions. Generating a plan saves the active session revision. Editing and saving that draft invalidates approval and first enqueue for plans tied to earlier revisions. Already queued jobs retain their frozen plans.

Use **Extract archive** for a local archive path, or **Direct URL** to stage a media file or archive. For an archive URL, select **Extract after download** to run both stages in one job. **Acquisition tasks** appears in Sources and Queue with progress and cancel controls. Use **Add staged sources** to add a completed acquisition to the active session.

In **Multiplexer**, use **Clear output tracks** to start from an empty selection or **Use highlighted only** to keep just the highlighted rows. Each source has its own track group. A reference template can contain only audio, only subtitles, video, or a combination. Select any episode as the reference and use the properties panel to edit names, language, flags, sync delay, and audio processing. Use **Omit where missing** for an optional track, then resolve the batch again.

**Ambiguous tracks by season** offers **Ask me**, **Prefer a named source**, **Take the first match**, or **Omit the ambiguous track**. First match uses source path and then FFprobe stream index, in ascending order. Preferred-source ties still need an episode override. An explicit episode override takes priority. Review shows automatic choices and omissions. An episode needs at least one output media track.

In **Metadata**, set the Matroska container title independently of the naming title. Add, replace, omit, or restore global MKV tags. In series mode, select an episode to override its title, description, or tags. In movie mode, select a source to import its metadata and edit it before review.

In **Output**, choose **Matroska file** for one MKV per movie or episode, including audio-only or subtitle-only MKVs. Choose **Standalone audio and subtitle files** to extract selected audio, subtitles, or both as individual files. The codec determines each extension. A single saved template can be used with either output type. Choose Matroska to carry MKV tags, flags, attachments, and sync offsets. Some codecs, including VobSub, currently require Matroska output. A nested layout can use `{series}/Season {season:02}`. The `{series}` token reads the series title from Metadata.

Click **Review outputs** to inspect paths, exact stream IDs, properties, metadata, and season decisions. Approve the exact plan and enqueue it as separate actions. **Queue** shows persisted progress, logs, and cancellation. Closing the browser leaves the service running.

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

Add `--standalone` to the plan command to write individual files. Use `--standalone-tracks audio` or `--standalone-tracks subtitle` to extract only that kind. Supply season policies with `batchmuxer preview --season-policies policies.json`. Each entry has a `season` and an `action` of `ask`, `prefer_source`, `first`, or `omit`. The preferred source action also takes a `source_label`, absolute `preferred_paths`, and optional `excluded_paths`.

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
