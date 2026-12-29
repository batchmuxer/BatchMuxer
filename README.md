# BatchMuxer

<img src="logo.png" alt="BatchMuxer logo" width="80" height="80">

Local-first batch Matroska authoring for movies and series. One shared Python core powers a CLI, headless API, React web workspace and Tauri desktop wrapper. Video is copy-only; only audio may be encoded.

**Status: 0.1.0.** The portable bundle, WebUI and selected media workflows have been verified on x86-64 Ubuntu. See the [release checklist](docs/RELEASE_CHECKLIST.md) for details.

## Desktop releases

Desktop release `0.1.2` uses a native Linux portable `.tar.xz` or `.deb`, or a native Windows portable `.zip` or NSIS `-setup.exe`. The desktop release bundles its local backend and launches the same workspace as the WebUI. The **Desktop builds** GitHub Actions workflow produces the four artifacts and their SHA-256 checksums. See the [desktop guide](apps/desktop/README.md).

## Portable Ubuntu browser version

The browser launcher also ships separately. From the repository root, verify and extract release `0.1.0-r4`:

```sh
cd dist
sha256sum -c BatchMuxer-0.1.0-r4-ubuntu-x86_64.tar.xz.sha256
tar -xJf BatchMuxer-0.1.0-r4-ubuntu-x86_64.tar.xz
cd BatchMuxer-0.1.0-r4-ubuntu-x86_64
./BatchMuxer --version
./BatchMuxer --media-dir "/absolute/path/to/media"
```

Open the local URL and enter the access token printed by the launcher. If port 8000 is busy, the launcher chooses a free port and prints its URL. The bundle includes Python, the WebUI, FFmpeg, FFprobe, MKVToolNix, Aria2, and 7-Zip. It uses your existing browser. Each extracted folder has its own database and token in `state/`. To reuse an older bundle's state, shut down its launcher first and pass `--state-dir /absolute/path/to/old/state` to the new one. Run `./BatchMuxer --help` for all options. Tested on Ubuntu 26.04.1 x86-64.

To build the archive offline from this checkout using already installed development dependencies:

```sh
npm run build --prefix apps/frontend
uv run --offline --no-sync python deployment/portable/build.py
```

If the 7-Zip executable is already extracted outside the system tool directories, pass its existing path as `--sevenzip /path/to/7z`. The archive and its SHA-256 checksum are written to `dist/`.

## Quick start

Install Python 3.12+, uv, Node.js 20.19+/22.12+ (Node 24 recommended), FFmpeg (including FFprobe), MKVToolNix (MKVMerge), and optionally Aria2 and 7-Zip. Make their executables available on PATH. From the repository root:

```sh
uv sync --all-packages --locked
uv run batchmuxer doctor
npm ci --prefix apps/frontend
npm run build --prefix apps/frontend
```

**Linux (Bash):** replace the media directory with a real existing directory.

```sh
mkdir -p "$HOME/BatchMuxer-media"
export BATCHMUXER_ROOTS="$HOME/BatchMuxer-media"
export BATCHMUXER_DATA_DIR="$HOME/.batchmuxer"
export BATCHMUXER_TOKEN="$(uv run python -c 'import secrets; print(secrets.token_urlsafe(32))')"
printf 'Local access token: %s\n' "$BATCHMUXER_TOKEN"
uv run batchmuxer-server
```

**Windows (PowerShell):**

```powershell
New-Item -ItemType Directory -Force "$HOME\BatchMuxer-media" | Out-Null
$env:BATCHMUXER_ROOTS = "$HOME\BatchMuxer-media"
$env:BATCHMUXER_DATA_DIR = "$HOME\.batchmuxer"
$env:BATCHMUXER_TOKEN = (uv run python -c "import secrets; print(secrets.token_urlsafe(32))").Trim()
Write-Host "Local access token: $env:BATCHMUXER_TOKEN"
uv run batchmuxer-server
```

Open **http://127.0.0.1:8000/** and enter your local token. Use paths inside the configured media directory. The token is held in UI memory, not permanent browser storage. Keep the service loopback-only and your token private. Direct URL acquisition is off by default. TVmaze sends a request when you choose Search or Fetch episode details.

1. Add files, directories, archives, or URLs in **Sources**, choose Movie or Series, then inspect and match.
2. Select tracks in **Multiplexer** and edit audio, flags, and episode overrides. Batch selection updates automatically.
3. Use **File → Export settings** to save your work and **File → Import settings** to reopen it.
4. Configure your destination and format in **Output**, then click **Review outputs**.
5. Approve the exact tracks and output paths, then enqueue. The **Queue** shows per-file progress, batch completion, and published, failed, and cancelled counts over one event stream.

### Episode titles and TVmaze

In **Metadata**, paste bulk reference titles for the `{episode_title}` filename token. Use `{season_number:02}` and `{episode_number:02}` for zero-padded numbers. Series MKVs start with an empty container title and no episode tags. Set a batch default or edit individual episodes under **Embedded episode metadata**. Enable **Format title and tag values** to use the same tokens explicitly in those fields.

In **Metadata → TVmaze episode lookup**, enter a TVmaze show ID directly or search by name and select a result. **Fetch episode details** previews the name, description, rating, and release date. Sort the episodes, choose which reference fields and embedded tags to apply, and reorder the selected tags. All embed tag choices start unchecked. Set `BATCHMUXER_ALLOW_TVMAZE=0` to disable lookups on the service. [TVmaze API](https://www.tvmaze.com/api)

The WebUI and Tauri window share the **Tracks** tab. Check tracks to include them, drag the numbered rows to set output order, and add or edit attachments below the track table. Select a reference track to set its **Track name format**. For example, `{episode_title} — {track_codec}` names a track independently for each episode. In **Metadata**, a **Reference title format** such as `{episode_label} — {episode_title}` can be applied before other fields use `{episode_title}`. Set container titles and metadata tags separately. Review the resolved track names and order before approval. The global tags editor accepts MKVToolNix XML. [MKVToolNix option reference](https://mkvtoolnix.download/doc/mkvmerge.html)

The service never overwrites an existing output. It requires a separate state directory and a destination filesystem supporting hard links.

## Other interfaces

- [CLI and Python workflow](docs/USAGE.md) — from acquisition through approval, execution and queue.
- [Docker and desktop setup](docs/USAGE.md#deployment) — source configurations with target prerequisites.
- [OpenAPI interactive documentation](http://127.0.0.1:8000/docs) while the service is running. API routes use Bearer authentication.
- [Architecture](ARCHITECTURE.md), [requirements](REQUIREMENTS.md), [implementation plan](IMPLEMENTATION_PLAN.md), [contributor instructions](AGENTS.md).
- Checkpoints: [01](docs/PHASE_01.md), [02](docs/PHASE_02.md), [03](docs/PHASE_03.md), [04](docs/PHASE_04.md), [05](docs/PHASE_05.md).

## Verification

```sh
uv run pytest -q
npm test --prefix apps/frontend
npm run build --prefix apps/frontend
```

Some integrations skip when external binaries or a test service are unavailable. See the [release checklist](docs/RELEASE_CHECKLIST.md) for the complete verification inventory and remaining limitations. This source archive excludes dependencies, build outputs, media fixtures, credentials and local databases.
