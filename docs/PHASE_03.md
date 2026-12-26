# Checkpoint 03 — Metadata, planning and mux engine

Implemented manual/TVmaze metadata, safe filename tokens, deterministic plan generation, resolved source track flags, explicit standalone attachment snapshots/global tags, durable non-replacing approval JSON, audio-only FFmpeg command construction, MKVMerge JSON identification and conservative track translation, approved per-job execution, cancellation, logs, output validation and atomic no-replacement publication.

Verification: 12 Phase 3 tests passed, 7 subtests passed, 1 real-MKVMerge integration skipped (binary absent). Real FFmpeg Opus audio encoding, FFprobe output validation, no-overwrite and source preservation were exercised using a **test double** for final mux assembly. Production code always invokes MKVMerge; no fallback muxer was introduced. Native MKVMerge assembly, actual TVmaze networking and Windows behavior remain unverified. Earlier Phase 1/2 tests still pass (100 passed, 2 optional external-tool skips).

Conservative translation rejects indistinguishable tracks rather than assuming FFprobe stream index equals MKVMerge ID. Codec mapping covers common formats; unsupported or ambiguous formats require later fixtures/refinement. Output validation verifies track structure, metadata, codec/channel/dimensions and attachments, not a bit-for-bit video hash. Tags are passed in approved XML. Chapter authoring and standalone image-as-video edge cases are not supported. Atomic hard links require a filesystem that supports them. Explicit approval remains integrity binding; Phase 4 adds trusted SQLite approval storage and job management.

CLI: `metadata-search`, `metadata-resolve`, `plan`, `approve`, `execute`.

Final checkpoint follow-up: MKVMerge was later made available and the real movie and two-episode end-to-end tests passed. Global tag verification and attached-picture metadata handling were strengthened in Phase 5. See the release checklist for the remaining caveats.
