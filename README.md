# BatchMuxer

Local-first batch Matroska authoring for movies and series. One shared Python core powers a CLI, headless API, React web workspace and Tauri desktop wrapper. Video is copy-only; only audio may be encoded.

**Status: 0.1.0 MVP source checkpoint — all five planned implementation blocks.** Real media-tool and web-to-API integration tests pass on Linux. Native desktop installers, visual browser testing and Docker runtime verification still need their target environments. See [release checklist](docs/RELEASE_CHECKLIST.md).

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

Open **http://127.0.0.1:8000/** and enter your local token. Use paths inside the configured media directory. The token is held in UI memory, not permanent browser storage. Keep the service loopback-only and your token private. Network acquisition and TVmaze requests are off by default.

1. Add files, directories, archives, or URLs in **Sources**, choose Movie or Series, then inspect and match.
2. Select tracks in **Multiplexer** and edit audio, flags, and episode overrides. Batch selection updates automatically.
3. Use **File → Export settings** to save your work and **File → Import settings** to reopen it.
4. Configure your destination and format in **Output**, then click **Review outputs**.
5. Approve the exact tracks and output paths, then enqueue. Monitor jobs and view logs in **Queue**.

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
