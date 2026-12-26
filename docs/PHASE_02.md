# Checkpoint 02 — Acquisition, matching and reference selection (5–10 hour work package)

Status: implemented and tested on the available Linux environment. This milestone represents work scope rather than elapsed hours. External-tool integrations have test doubles and conditional real tests; the real Aria2 and 7-Zip tests could not run because the binaries are absent.

## Delivered

| Item | Status |
|---|---|
| Acquisition limits and provenance | Validated immutable result and limits contracts; source snapshots and explicit method/staging root |
| Local acquisition | Read-only inventory, warnings and deterministic file identities |
| Archive acquisition | Safe bounded native ZIP; 7-Zip adapter using validated technical listing and bounded per-member stdout; fresh staging, failure cleanup |
| URL acquisition | Explicit HTTP(S) network consent; native HTTP and Aria2 adapter; no implicit extraction; byte limits and fresh staging |
| Movie/series grouping | Explicit session, SxxExx and NxNN inference, missing/ambiguous reports, manual exact-path assignments |
| Primary selection | Video-bearing primary detection, manual resolution of multiple video sources; companions remain available |
| Reference templates | Versioned, portable semantic track rules; independent of FFprobe index and source path; copy-only video preserved |
| Episode overrides | Replace/omit individual rules, add exact tracks, carry audio encoding intent and flags |
| Preview | Concrete deterministic per-group track choices; no-ready output for missing, ambiguous, invalid or duplicate selections |
| JSON/YAML documents | Strict loading, duplicate key and alias rejection, version validation |
| CLI | acquire-local, acquire-archive, acquire-url, match, template-create, preview |
| Documentation | Phase 2 design and step-by-step workflow with example JSON/YAML |

## Verification

Executed successfully:

```sh
uv sync --all-packages --locked --offline
uv lock --check
uv run pytest -q
uv run batchmuxer doctor
```

**100 passed, 2 skipped, 58 subtests passed.** Phase 1's 45 tests remain green. New tests cover ZIP path traversal, symlink/special files, collisions, limits, malformed archives, staging cleanup, local HTTP redirect/truncated/oversize responses, shell-free tool contracts, binary process bounds, episode inference, missing and duplicate candidates, manual corrections, portable templates, per-episode overrides, movie template and embedded attachment selection, and CLI behavior.

The real integration workflow generated two tiny MKV fixtures containing a black frame sequence and silent audio with reversed stream order, packed them with a synthetic subtitle into a ZIP, acquired them, then matched/probed both episodes and derived a reference template. The inherited selection found the correct track indices; an explicit per-episode subtitle override worked. Missing expected episodes blocked preview with exit status 2. Original files were unchanged and no mux/encode output was created by BatchMuxer.

| External tool | Verification |
|---|---|
| FFprobe | Real synthetic media |
| FFmpeg | Available; fixture generation only |
| 7-Zip | Missing; command/listing/stream tests passed, real integration skipped |
| Aria2 | Missing; command/monitoring tests passed, real local HTTP integration skipped |
| MKVMerge | Missing; scheduled for Phase 3 |

## Limitations and decisions

- Implemented the provisional 5–10 hour block from Phase 1 rather than assuming the unrecovered original exact 25-hour schedule.
- Auto acquisition prefers external tools, falls back to native ZIP/HTTP when applicable, and reports the actual backend. Non-ZIP formats depend on the 7-Zip adapter. External binaries, Windows behavior, archive-format coverage and split/password-protected archives remain unverified or unsupported.
- Network adapters are explicit local tools, not an untrusted remote URL-processing service. Native HTTP counts bytes; Aria2 checks size periodically with a rate cap and can transiently exceed the configured limit. Time limits/resource checks are operational safeguards, not a sandbox. No external media was downloaded during tests.
- Matching is within a user-assigned session and only auto-identifies explicit season/episode markers. Multi-episode releases, fuzzy/absolute anime numbering and parent-path inference require manual handling. Expected episodes check minimum completeness, not exclusions.
- Templates use exact normalized semantic fields and a limited common language alias table. They do not infer track meaning from untagged or indistinguishable sources. Explicit occurrence selectors are order-dependent. Rules and per-episode overrides are reviewable.
- Standalone fonts/chapters are not yet represented in the executable mux model. Embedded attachment track selection is supported, while standalone attachment handling remains for later planning/muxing work.
- Selection previews are not executable or approved MuxPlans. No encoding, MKVMerge execution, persistence, scheduler, web UI, desktop or Docker build yet. No server filesystem/network endpoints introduced.
- Source freshness/protection and explicit approval rules from Phase 1 remain in effect. Final plan generation must revalidate the session, source snapshots and selected tracks; an execution service must not trust a caller's arbitrary preview or approval.
- No remote Git push.

## Next block (hours 10–15, provisional)

1. Implement manual/TVmaze metadata resolution and validated output naming templates.
2. Convert a resolved preview and current source snapshots into immutable, deterministically reviewable MuxPlan jobs.
3. Implement durable approval artifacts and approval-bound command construction.
4. Implement FFmpeg audio-only encoding and MKVMerge input/track identification, muxing and atomic output publication.
5. Verify approved execution, failure cleanup, stream mapping, metadata and original-input safety using synthetic fixtures. Report external-tool availability and any skipped integration coverage.
