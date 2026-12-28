# BatchMuxer operator guide

## Media and state

Use your own or authorized media. Keep sources in a dedicated existing directory and choose a new destination subdirectory for output. The API allows only configured roots. The SQLite database, acquired-file staging records and artifacts are service state; keep the service data directory separate from every authorized media root. Back up state while the service is stopped.

Local inventory includes standalone font, XML, and chapter files. Folder inspection probes playable media and subtitle streams. Add standalone files such as fonts explicitly in the plan's attachments. Chapter authoring is pending.

An existing output is never silently replaced. Choose a different name or destination, then regenerate and approve. If an input changes after inspection, inspect again and create a fresh plan. Plans made by earlier checkpoints are not guaranteed execution-compatible with the final probe schema.

## Web workspace

Follow README startup. Multiple roots are separated by the OS path separator (colon on Linux, semicolon on Windows). Specify absolute source paths (one per line); these are paths on the service machine, not browser uploads. The source screen also accepts archive extraction and explicit online URL acquisition. Enable network operations at service launch using `BATCHMUXER_ALLOW_NETWORK=1` only if wanted; acquisition also requires per-request consent.

Start in **Sources**, add media and choose Movie or Series. Select **Inspect & match** to open the track list or review matching issues. **File → New** clears the current workspace. **File → Export settings** (`Ctrl+S`) downloads a BatchMuxer JSON file. **File → Import settings** (`Ctrl+O`) reopens it and probes the referenced sources again. The file includes source paths, matching rules, selected tracks, season policies, metadata and output settings. Paths are absolute on the service machine and must be inside its configured media roots. Settings files carry no approvals and importing starts no jobs.

Use **Extract archive** for a local archive path, or **Direct URL** to stage a media file or archive. For an archive URL, select **Extract after download** to run both stages in one job. **Acquisition tasks** appears in Sources and Queue with progress and cancel controls. Use **Add staged sources** to add a completed acquisition to the current workspace.

In **Multiplexer**, use **Clear output tracks** to start from an empty selection or **Use highlighted only** to keep just the highlighted rows. Each source has its own track group. The reference selection can contain only audio, only subtitles, video, or a combination. Select any episode as the reference and use the properties panel to edit names, language, flags, sync delay, and audio processing. Use **Omit where missing** for an optional track, to update the batch automatically.

**Ambiguous tracks by season** offers **Ask me**, **Prefer a named source**, **Take the first match**, or **Omit the ambiguous track**. First match uses source path and then FFprobe stream index, in ascending order. Preferred-source ties still need an episode override. An explicit episode override takes priority. Review shows automatic choices and omissions. An episode needs at least one output media track.

Use **Bulk reference titles** to fill `{episode_title}`. Blank reference titles use the episode label in filenames. For example, `{series} S{season_number:02}E{episode_number:02} - {episode_title}` produces `Example S04E08 - Beyond the Edge of the Sea.mkv`. `{title}` is the batch or movie title. Other tokens are listed in Output.

Series outputs start with an empty MKV container title and no generated episode tags. In **Embedded episode metadata**, choose an episode to set or clear its title, copy metadata from a source, or add, override, or omit tags. Batch titles and tags are inherited when configured. Enable **Format title and tag values** to expand tokens in those fields. Put double braces around literal braces when formatting is enabled.

In **Metadata → TVmaze episode lookup**, enter a show ID or search by name. Fetch matched episode details and sort them by episode, name, rating, or release date. Select each reference field separately and arrange embedded tags in the desired order. The preview includes descriptions and identifies missing episodes. Set `BATCHMUXER_ALLOW_TVMAZE=0` to disable lookups. These controls are separate from direct URL acquisition. [TVmaze API](https://www.tvmaze.com/api)

In **Output**, choose **Matroska file** for one MKV per movie or episode, including audio-only or subtitle-only MKVs. Choose **Standalone audio and subtitle files** to extract selected audio, subtitles, or both as individual files. The codec determines each extension. The same track selection works with either output type. Choose Matroska to carry MKV tags, flags, attachments, and sync offsets. Some codecs, including VobSub, currently require Matroska output. A nested layout can use `{series}/Season {season:02}`. The `{series}` token reads the series title from Metadata.

The **Tracks** tab has grouped MKVToolNix properties for the selected reference track. Options include timestamp files, duration and stretch, cues, track XML tags, display, stereo and color settings, audio options, and subtitle controls. The **Attachments** tab manages external files and content types. Use the global tags XML editor for structured targets, languages, nested tags, or binary values encoded inline. The exact settings appear in Review. [MKVToolNix reference](https://mkvtoolnix.download/doc/mkvmerge.html)

Click **Review outputs** to inspect paths, exact stream IDs, properties, metadata, and season decisions. Approve the exact plan and enqueue it as separate actions. **Queue** shows measured FFmpeg and MKVMerge progress, publication, logs, and cancellation. The batch bar counts terminal jobs as finished and shows published, failed, and cancelled totals separately. The WebUI opens one authenticated event stream for progress and history. Closing the browser leaves the service running.

## CLI

The CLI can open the same settings file without a browser or server. It probes the sources and prints an exact output review.

```sh
uv run batchmuxer doctor
uv run batchmuxer review-settings batchmuxer-settings.json > plan.json
```

Existing scripts can continue to use the discovery, matching, track rule, and planning commands documented in the [Phase 2 guide](PHASE_02_WORKFLOW.md).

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
