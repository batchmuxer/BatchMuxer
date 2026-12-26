# Phase 3 design — approved execution

- Resolve manual metadata and (explicit opt-in) TVmaze series/episode metadata; validate output filename tokens and portable names.
- Materialize deterministic reviewable plans from a consistent inspection and ready selection preview; include resolved track metadata, tags and explicit external attachment snapshots.
- Persist exact-plan approval artifacts; approval is digest binding, not a cryptographic signature or substitute for authenticated service storage.
- Execute one approved job at a time: revalidate sources and selected destination, FFmpeg audio-only intermediates, MKVMerge JSON identification and per-kind mapping, no video encoder or fallback final muxer, validate temporary output using FFprobe, publish by same-filesystem hard link without replacing an existing path. Fail closed if the filesystem does not support that operation.
- Record private job logs and result/failure manifests, progress and cancellation callbacks; later scheduler uses these.
- Real MKVMerge coverage is conditional on the executable; no claim of real mux verification if unavailable. Unsupported or ambiguous codecs/track mappings fail rather than guessing. Embedded and explicit standalone font/image attachments supported, chapters not authored in this MVP.
