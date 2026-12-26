# BatchMuxer contributor instructions

Read `ARCHITECTURE.md`, `REQUIREMENTS.md`, `IMPLEMENTATION_PLAN.md` and the latest checkpoint in `docs/` before modifying the project.

- Use Python 3.12+ and a shared, UI-independent Pydantic core. CLI and server are thin adapters; React and Tauri must not reimplement muxing.
- Preserve video copy-only, immutable approved plans, and read-only input defaults. Never execute mux or encode commands without an appropriately validated approved plan.
- Use argument-vector subprocesses with timeouts, explicit tool paths and structured error handling. Never assemble shell commands from filenames.
- Distinguish FFprobe stream indices from MKVMerge track IDs.
- Keep tests deterministic; use temporary directories, mocked tool responses and small synthetic media fixtures. Never download protected media.
- Use uv and pytest for normal development; the documented standard-library test runner can exercise foundation tests in limited environments.
- Write tests and update checkpoint documentation with each implementation block. Do not claim unsupported features are complete.
- Keep credentials, downloaded media, output media, databases, caches and virtual environments out of Git. No remote push without user-provided destination and authorization.
