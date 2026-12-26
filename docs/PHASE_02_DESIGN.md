# Phase 2 design — matching, acquisition, selection

## Acceptance criteria

1. Local files and folders can be acquired read-only, and archives/URLs can be staged explicitly without modifying originals. ZIP extraction has portable path, type, member count and byte checks. 7-Zip and Aria2 remain preferred external backends, with explicitly named built-in fallbacks for ZIP and HTTP(S). Unsafe entries and partial failures must not publish successful acquisitions.
2. Movie sessions group their assigned assets together. Series sessions recognize unambiguous SxxExx or NxNN filename markers, report unmatched/ambiguous assets and missing expected episodes, and accept exact-path manual assignments. Multi-episode releases are not automatically split.
3. A group with one video-bearing source selects that primary automatically; multiple candidates require explicit review and override. Companion inputs remain available for selection.
4. Reference episode track selections produce versioned, portable semantic templates independent of file paths and FFprobe indices. Ambiguous/missing candidates block preview unless explicitly resolved. Copy-only video is preserved.
5. JSON/YAML import/export, rule overrides and additional explicit tracks per episode. Preview contains concrete track choices and blocking issues, not execution authorization.
6. CLI connects acquisition, inspection/matching, template creation and preview. Test real synthetic media, safe ZIP fixtures and local HTTP, and mock missing external tools.

## Scope details

- Matching is limited to assets explicitly assigned to one session; it is not cross-series title recognition. No automatic handling of absolute anime numbering, combined episodes, parent-directory naming or fuzzy matches. Explicit manual correction is supported.
- A primary role identifies a media asset, not just a stream. Other video-bearing assets can contribute audio/subtitles after the primary is selected.
- Templates match exact normalized role, stream kind, language and title; audio channels can distinguish tracks. Optional wildcard title/channels and explicit occurrence are available for manually authored rules. An occurrence is zero-based in deterministic candidate order and should be used only when the operator understands the risk of reordered tracks. Ambiguity must not silently pick the first candidate.
- Track metadata overrides are explicit. Null means preserve source metadata in later plan generation. No container/mux execution is added here.
- External 7-Zip extracts individual members through standard output into engine-chosen safe paths. Native ZIP directly streams members; neither backend uses archive-controlled extraction paths. Aria2 runs only after explicit network opt-in and stages in a fresh private subdirectory; native HTTP enforces byte caps while reading. These are local CLI/library tools, not an untrusted remote server or hardened sandbox. External tool timeouts and byte limits are operational safeguards, not OS-level resource isolation.
- ZIP/7-Zip and URL results are separate acquisition stages; archives obtained over HTTP can then be passed explicitly to the archive stage. No automatic extraction or recursive downloads. Only regular files, no links. Password-protected and split archives are not supported by the MVP.
