# BatchMuxer

Local-first batch Matroska authoring for movie and series sessions. Shared Python engine, CLI, headless API, and planned web/desktop clients. Video is always copied; only audio may be encoded.

**Status:** foundation / first implementation block; this release does not mux files.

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

The CLI uses JSON for machine-readable scan/probe responses. `GET /health` exposes the foundation server's status only. External tools (FFprobe, FFmpeg, MKVMerge, Aria2, 7-Zip) must be installed separately; `doctor` reports availability.

See [the foundation checkpoint](docs/PHASE_01.md) for exact test results, limitations and next steps.

## Python library example

```sh
uv run python examples/inspect_media.py /path/to/media
uv run python examples/review_plan.py /path/to/movie.mkv /path/to/new-output.mkv
```

The second example prints a draft plan and prompts for explicit approval. It never muxes or creates output.
