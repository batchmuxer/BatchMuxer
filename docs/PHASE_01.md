# Checkpoint 01 — Foundation (first five-hour work package)

Status: implemented and verified on the available Linux environment. This is a scope-based checkpoint, not five elapsed hours.

## Delivered

| Item | Status |
|---|---|
| Architecture, requirements, contributor instructions, 25-hour MVP roadmap | Documented before implementation in a dedicated Git commit |
| uv workspace | Three installable Python packages; generated lockfile |
| Domain contracts | Immutable movie/series sessions, source snapshots, media/stream metadata, track choices, MKV job plans, approvals |
| Local discovery | Recursive and non-recursive scanning, deterministic paths, duplicate suppression, skipped symlinks/junctions, structured warnings |
| FFprobe | Real local probing, normalized stream metadata/dispositions, failures and timeout handling, source freshness check |
| Tool diagnostics | FFprobe, FFmpeg, MKVMerge, Aria2, 7-Zip detection |
| Plan safety | Audio-only encode validation; input/output collision and stale-source checks; explicit approval and SHA-256 integrity binding |
| CLI | version, doctor, scan, probe |
| API | FastAPI health endpoint; no filesystem or execution endpoints |
| Examples | Read-only media inspection and interactive plan review |
| Tests | Unit, CLI, ASGI API and real synthetic media probing |

## Verification

Executed successfully using Python 3.12.16:

```sh
uv sync --all-packages
uv run pytest -q
uv lock --check
uv run batchmuxer version
uv run batchmuxer doctor
```

Test result: **45 passed, 6 subtests passed; no skips or failures.** The real-media fixture is generated locally from a black frame source and silent audio. It verifies FFprobe inspection, not BatchMuxer encoding or muxing.

External tools in this environment:

| Tool | Availability |
|---|---|
| FFprobe | Available |
| FFmpeg | Available |
| MKVMerge | Missing |
| Aria2 | Missing |
| 7-Zip | Missing |

If optional media tools are absent, their integration tests may be skipped. The unit suite uses test doubles for failure pathways. In environments that already have Pydantic, FastAPI, httpx and the workspace source paths but cannot install pytest, foundation tests also support `python -m unittest discover -s tests`; CLI tests require Typer and Rich.

## Known limitations and design decisions

- The original exact 25-hour schedule was not recoverable. The compressed phase allocation in the implementation plan is provisional; architecture and major constraints are retained.
- This checkpoint is a read-only foundation, not a usable end-to-end muxer. There is no acquisition, matching, reference template resolver, real audio encoding, final MKVMerge execution, database, scheduler, web UI, desktop or Docker build yet.
- Source freshness uses path, size and mtime, not a content hash. Safety checks must be repeated immediately before execution. A future executor must guard against time-of-check/time-of-use races and publish atomically without replacement.
- Approval is a digest binding to an exact validated plan. Do not treat a caller-provided approval object as authentication. The future execution service must use a trusted approval store and authorized identity.
- No MKVMerge track IDs or encoding command mapping are implemented. FFprobe stream indices are not equivalent to MKVMerge track IDs.
- Plan requires at least one non-attached video track per MKV output; source inputs may include audio/subtitle-only companions. This is an implementation assumption based on video-focused authoring.
- Windows path and tool behaviors are designed for but not executed on Windows yet. No cross-platform packaging or production security claims.
- No remote repository configured or pushed. A local Git history records documentation and implementation commits.

## Next block (hours 5–10, provisional)

1. Add explicit movie/episode identifiers and grouping with ambiguous-match review.
2. Implement acquisition contracts and local adapter, then isolated archive and URL adapters.
3. Implement versioned reference-episode selection templates and overrides.
4. Preview matched inputs and selections; test missing/duplicate episodes and selection resolution.
5. Recheck missing external tools before integration testing. Report exact acceptance results in the next checkpoint.
