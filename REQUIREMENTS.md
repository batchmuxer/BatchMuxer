# BatchMuxer requirements

## Functional requirements

- R01: Support Windows/Linux desktop, web UI, headless server, CLI, Python library and Docker.
- R02: Support local media files/folders, archives and URL acquisition; prefer Aria2 and 7-Zip for the latter two.
- R03: Organize work in explicitly assigned movie or series sessions.
- R04: Discover media, probe streams, match related episode/movie inputs and allow manual corrections.
- R05: Select video, audio, subtitles and relevant attachments; preserve or override track titles, languages, default and forced flags.
- R06: For series, derive batch selections from a reference episode and permit per-episode overrides.
- R07: Video is copy-only. Audio can copy or encode to Opus, AAC, AC-3, E-AC-3, FLAC, Vorbis, MP3 or PCM.
- R08: Resolve metadata via TVmaze or manual entry and allow configurable output formatting.
- R09: Export/import versioned YAML/JSON templates and materialize a reviewable, immutable job plan.
- R10: Require explicit plan approval before any mux execution; detect changes and require reapproval.
- R11: Use FFmpeg for audio encode and MKVMerge for final MKV. Separate planning from execution.
- R12: Support scheduling, progress, cancellation, log/artifact capture and structured failures.
- R13: Validate outputs and publish atomically without overwriting or modifying input files by default.
- R14: Persist sessions, templates, jobs and history through SQLite.
- R15: Provide diagnostic checks for missing external tools and clear validation/error messages.

## Nonfunctional requirements

- Shared core is usable without server, browser or desktop runtime.
- Deterministic discovery, plan serialization and track identity.
- Cross-platform path handling and safe subprocess invocation.
- No video transcoding, automatic input modification, or unapproved execution.
- Tests for validation, malformed media metadata, discovery, approval integrity, failure handling and end-to-end workflow.
- Local-first operations; network access and external downloads are explicit.

## Foundation acceptance

The initial work package delivers a runnable Python workspace structure and:
1. Architecture, requirements, implementation plan and contributor instructions committed before code.
2. Typed contracts with validation for sessions, sources, streams, track choices, plans and approvals.
3. Read-only deterministic local discovery; structured warnings for inaccessible paths.
4. FFprobe adapter with normalized streams, dispositions, metadata, process failures and timeout handling.
5. Backend availability diagnostics; thin CLI and server foundation.
6. Automated tests and a written verification checkpoint; no claim of a finished muxer.


## MVP release qualification

R01 is delivered as source for the desktop and Docker targets, not as verified binary installers or a built container image. R02–R15 have implemented workflows, with conservative limitations in matching, media formats, metadata and filesystem handling. The real integration tests demonstrate representative outputs; they do not establish exhaustive platform or codec compatibility. See `docs/RELEASE_CHECKLIST.md` for the verification matrix.
