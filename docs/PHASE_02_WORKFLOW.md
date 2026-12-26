# Phase 2 workflow guide

All examples use your own authorized media and explicitly assigned session paths. Run from the repository root after `uv sync --all-packages --locked`.

## 1. Acquire and inspect

Local files/folders remain in place:

```sh
uv run batchmuxer acquire-local /path/to/media
```

For an archive, create an existing staging directory first. A unique child is created per successful acquisition.

```sh
uv run batchmuxer acquire-archive /path/to/archive.zip --workspace /path/to/staging
```

`--backend auto` prefers installed 7-Zip; `--backend zip` selects the bounded native ZIP extractor explicitly. `--backend 7zip` requires the executable. Available archive extensions: ZIP, 7z, RAR, TAR and supported compressed formats (7-Zip backend); the native backend supports ZIP only. Password-protected and split archives are outside the MVP. The result lists staged regular files and the backend used.

For an authorized HTTP(S) URL, a destination basename and explicit network opt-in are required:

```sh
uv run batchmuxer acquire-url "https://example.invalid/media.zip" --filename media.zip --workspace /path/to/staging --allow-network
```

Replace the placeholder URL with your own authorized source. Auto prefers Aria2; `--backend http` explicitly uses native HTTP(S), `--backend aria2` requires Aria2. URLs with credentials/fragments and non-HTTP(S) schemes are rejected. Archive extraction is a separate explicit step. Avoid passing confidential signed URLs in shared shell history or process environments.

Byte limits/timeouts are configurable via CLI options. Failed acquisitions remove their private staging location. This is local trusted-user tooling, not a hosted download service.

## 2. Assign and match the session

```sh
uv run batchmuxer match /path/to/media --kind series --name "Sample Series" > matches.json
```

For a movie, use `--kind movie`; all assigned assets belong to one group. For a series, filenames such as `Sample.S01E02.mkv`, `Sample.1x02.srt` are grouped; ambiguous files remain unresolved. Expected episodes are a minimum completeness check, not an automatic exclusion of other assigned episodes.

Inspect `matches.json`. Each `matches.groups` entry contains the group episode, assets, streams and primary path. `matches.issues` and `warnings` identify blocking problems.

Use an optional JSON/YAML `--options` document to fix matching. Example (replace paths):

```yaml
assignments:
  - source_path: /absolute/path/to/english-dialogue.srt
    episode:
      season: 1
      episode: 2
primaries:
  - episode:
      season: 1
      episode: 2
    source_path: /absolute/path/to/Sample.S01E02.mkv
expected_episodes:
  - season: 1
    episode: 1
  - season: 1
    episode: 2
```

For a movie primary override use `episode: null`. Re-run match with corrected options. Only source paths and snapshots from the assigned session may be matched.

## 3. Create reference template

Inspect the reference group's actual FFprobe stream indices. Write `choices.json` with the exact source path, stream index, kind, and any action or metadata adjustments:

```json
[
  {
    "source_path": "/absolute/path/to/Sample.S01E01.mkv",
    "stream_index": 0,
    "kind": "video"
  },
  {
    "source_path": "/absolute/path/to/Sample.S01E01.mkv",
    "stream_index": 2,
    "kind": "audio",
    "action": "encode",
    "audio_codec": "opus",
    "language": "eng",
    "title": "Main audio",
    "default": true
  }
]
```

```sh
uv run batchmuxer template-create matches.json --choices choices.json --name "Batch rules" --reference S01E01 > template.yaml
```

Movie templates omit `--reference`. The generated schema-v1 template stores semantic rules, not reference file paths/stream indices. Use `--format json` for JSON output. A rule automatically matches its source role, kind, normalized language/title and audio channels; codec differences and index changes alone do not prevent matching. Null override metadata means preserve original track metadata during later planning. If a semantic match is ambiguous, author an explicit selector or resolve the affected episode. You may intentionally relax matching using `match_language: false`, `match_title: false` or `match_channels: false`; `occurrence` is a zero-based position in stable candidate order, and is risky if indistinguishable tracks reorder.

## 4. Preview and edit per-episode choices

```sh
uv run batchmuxer preview matches.json template.yaml > preview.json
```

A successful preview has `ready: true`. Status 2 means at least one unresolved problem, with a structured preview still emitted. Status 1 denotes invalid input or command failure.

Example override document (use actual paths/indices from report):

```yaml
- episode:
    season: 1
    episode: 2
  rules:
    - rule_id: track-02
      replacement:
        source_path: /absolute/path/to/Sample.S01E02.mkv
        stream_index: 4
        kind: audio
        action: copy
        default: false
  additional_tracks:
    - source_path: /absolute/path/to/Sample.S01E02.srt
      stream_index: 0
      kind: subtitle
      forced: true
```

Set a rule's `replacement: null` to intentionally omit it for that episode; at least one video must remain. For a movie override set `episode: null`.

```sh
uv run batchmuxer preview matches.json template.yaml --overrides overrides.yaml > preview.json
```

Even when ready, this file is not an approved MuxPlan and does not authorize encoding or muxing. Phase 3 will convert verified selections into concrete, reviewable output plans.
