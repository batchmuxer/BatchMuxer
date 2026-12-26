# BatchMuxer

Local-first batch Matroska authoring for movie and series sessions. Shared Python engine, CLI, headless API, and planned web/desktop clients. Video is always copied; only audio may be encoded.

**Status:** Phase 2 — acquisition, matching and reference-template selection. This checkpoint does not mux or encode files.

Start with [architecture](ARCHITECTURE.md), [requirements](REQUIREMENTS.md), [implementation plan](IMPLEMENTATION_PLAN.md), and [contributor instructions](AGENTS.md).

## Development

Python 3.12+ and uv are required for the standard development setup.

```sh
uv sync --all-packages --locked
uv run pytest
uv run batchmuxer doctor
uv run batchmuxer scan /path/to/media
uv run batchmuxer probe /path/to/media.mkv
uv run uvicorn mux_server.app:app --host 127.0.0.1 --port 8000
```

The CLI uses JSON for machine-readable scan/probe responses. `GET /health` exposes the foundation server's status only. External tools (FFprobe, FFmpeg, MKVMerge, Aria2, 7-Zip) must be installed separately; `doctor` reports availability. Native ZIP and HTTP(S) acquisition are available as fallbacks.

See the [Phase 2 checkpoint](docs/PHASE_02.md), [workflow guide](docs/PHASE_02_WORKFLOW.md) and earlier [foundation checkpoint](docs/PHASE_01.md) for test results, limitations and next steps.

## Python library example

```sh
uv run python examples/inspect_media.py /path/to/media
uv run python examples/review_plan.py /path/to/movie.mkv /path/to/new-output.mkv
```

The second example prints a draft plan and prompts for explicit approval. It never muxes or creates output.

## Phase 2 CLI workflow

```sh
uv run batchmuxer acquire-local /path/to/media
uv run batchmuxer acquire-archive /path/to/bundle.zip --workspace /path/to/staging --backend zip
uv run batchmuxer match /path/to/media --kind series --name "Sample Series" > matches.json
uv run batchmuxer template-create matches.json --choices choices.json --name "My tracks" --reference S01E01 > template.yaml
uv run batchmuxer preview matches.json template.yaml --overrides overrides.yaml > preview.json
```

The explicit choices and overrides files are described in the [workflow guide](docs/PHASE_02_WORKFLOW.md). A preview with unresolved issues exits with status 2, while still returning its structured JSON report. No media is encoded or muxed.
