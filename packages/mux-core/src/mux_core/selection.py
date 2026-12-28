"""Reference-based, versioned semantic track selection; never executes media tools."""
from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, model_serializer, model_validator

from .discovery import ScanWarning
from .errors import MatchingError, SelectionError
from .matching import EpisodeKey, MatchIssue, MatchedGroup, MatchResult
from .models import AudioCodec, AudioSettings, Contract, SessionKind, Stream, StreamKind, TrackAction, TrackChoice


Role = Literal["primary", "companion", "any"]
_SELECTABLE = frozenset({StreamKind.VIDEO, StreamKind.AUDIO, StreamKind.SUBTITLE, StreamKind.ATTACHMENT})
_LANGUAGE_ALIASES = {
    "en": "eng", "ja": "jpn", "ta": "tam", "hi": "hin", "te": "tel", "ml": "mal",
    "es": "spa", "fr": "fra", "fre": "fra", "de": "deu", "ger": "deu",
    "zh": "zho", "chi": "zho", "ko": "kor", "pt": "por", "ru": "rus",
    "ar": "ara", "it": "ita", "und": None,
}


def _normalize(value: str | None) -> str | None:
    return (" ".join(value.casefold().split()) or None) if value is not None else None


def _language(value: str | None) -> str | None:
    value = _normalize(value)
    return _LANGUAGE_ALIASES.get(value, value)


def selectable(stream: Stream) -> bool:
    return stream.kind in _SELECTABLE and not stream.disposition.attached_pic


class TrackSelector(Contract):
    role: Role = "any"
    kind: StreamKind
    language: str | None = None
    title: str | None = None
    channels: int | None = Field(default=None, ge=1)
    match_language: bool = True
    match_title: bool = True
    match_channels: bool = True
    occurrence: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_kind(self) -> TrackSelector:
        if self.kind not in _SELECTABLE:
            raise ValueError("unsupported selector kind")
        if self.kind != StreamKind.AUDIO and self.channels is not None:
            raise ValueError("channels apply to audio only")
        return self


class TrackRule(Contract):
    id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_.-]+$")
    selector: TrackSelector
    action: TrackAction = TrackAction.COPY
    audio_codec: AudioCodec | None = None
    language: str | None = None
    title: str | None = None
    default: bool | None = None
    forced: bool | None = None
    audio_settings: AudioSettings | None = None
    commentary: bool | None = None
    delay_ms: int | None = Field(default=None, ge=-3_600_000, le=3_600_000)

    @model_serializer(mode="wrap")
    def serialize_rule(self, handler):
        fields = handler(self)
        for name in ("audio_settings", "commentary", "delay_ms"):
            if fields.get(name) is None:
                fields.pop(name, None)
        return fields

    @model_validator(mode="after")
    def validate_action(self) -> TrackRule:
        if self.action == TrackAction.ENCODE:
            if self.selector.kind != StreamKind.AUDIO or self.audio_codec is None:
                raise ValueError("only audio may be encoded, with an explicit audio codec")
            if self.audio_settings is not None:
                self.audio_settings.validate_codec(self.audio_codec)
        elif self.audio_codec is not None or self.audio_settings is not None:
            raise ValueError("copy rule cannot specify an audio codec or settings")
        if self.selector.kind == StreamKind.ATTACHMENT and (self.commentary is not None or self.delay_ms is not None):
            raise ValueError("attachments do not support commentary or synchronization")
        return self

    def choice(self, path: Path, stream: Stream) -> TrackChoice:
        return TrackChoice(source_path=path, stream_index=stream.index, kind=stream.kind,
                           action=self.action, audio_codec=self.audio_codec, language=self.language,
                           title=self.title, default=self.default, forced=self.forced, audio_settings=self.audio_settings,
                           commentary=self.commentary, delay_ms=self.delay_ms)


class SelectionTemplate(Contract):
    schema_version: Literal[1, 2] = 1
    name: str = Field(min_length=1, max_length=250)
    kind: SessionKind
    reference_episode: EpisodeKey | None = None
    rules: Annotated[tuple[TrackRule, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def validate_template(self) -> SelectionTemplate:
        if not self.name.strip():
            raise ValueError("template name cannot be blank")
        if (self.kind == SessionKind.SERIES) != (self.reference_episode is not None):
            raise ValueError("series template requires reference episode; movie template does not")
        if len({r.id for r in self.rules}) != len(self.rules):
            raise ValueError("duplicate rule ID")
        if not any(r.selector.kind == StreamKind.VIDEO for r in self.rules):
            raise ValueError("template must contain a video selection")
        if self.schema_version == 1 and any(r.audio_settings is not None or r.commentary is not None or r.delay_ms is not None for r in self.rules):
            raise ValueError("advanced track controls require template schema version 2")
        return self


class RuleOverride(Contract):
    rule_id: str
    # Null replacement intentionally omits this rule from this episode.
    replacement: TrackChoice | None


class EpisodeOverride(Contract):
    episode: EpisodeKey | None = None
    rules: tuple[RuleOverride, ...] = ()
    additional_tracks: tuple[TrackChoice, ...] = ()

    @model_validator(mode="after")
    def unique_rules(self) -> EpisodeOverride:
        if len({r.rule_id for r in self.rules}) != len(self.rules):
            raise ValueError("duplicate rule override")
        return self


class SelectionIssue(Contract):
    code: Literal["no_primary", "missing_track", "ambiguous_track", "invalid_override", "duplicate_track", "missing_video", "no_groups"]
    message: str
    episode: EpisodeKey | None = None
    rule_id: str | None = None


class GroupSelection(Contract):
    episode: EpisodeKey | None = None
    tracks: tuple[TrackChoice, ...] = ()
    issues: tuple[SelectionIssue, ...] = ()

    @model_validator(mode="after")
    def unique_tracks(self) -> GroupSelection:
        keys = {(t.source_path, t.stream_index) for t in self.tracks}
        if len(keys) != len(self.tracks):
            raise ValueError("duplicate concrete selected tracks")
        if not self.issues and not any(t.kind == StreamKind.VIDEO for t in self.tracks):
            raise ValueError("successful group selection requires video")
        return self


class SelectionPreview(Contract):
    schema_version: Literal[1] = 1
    session_id: UUID
    selections: tuple[GroupSelection, ...]
    match_issues: tuple[MatchIssue, ...] = ()
    inspection_warnings: tuple[ScanWarning, ...] = ()
    issues: tuple[SelectionIssue, ...] = ()
    ready: bool

    @model_validator(mode="after")
    def consistent(self) -> SelectionPreview:
        groups = [s.episode.sort_key if s.episode else None for s in self.selections]
        if len(set(groups)) != len(groups) or (None in groups and len(groups) != 1):
            raise ValueError("duplicate or incompatible preview groups")
        actual = bool(self.selections) and not (self.match_issues or self.inspection_warnings or self.issues or any(s.issues for s in self.selections))
        if self.ready != actual:
            raise ValueError("ready must reflect all blocking issues")
        return self


def _streams(group: MatchedGroup) -> list[tuple[Path, Stream]]:
    return [(asset.source.path, stream)
            for asset in sorted(group.assets, key=lambda a: (str(a.source.path).casefold(), str(a.source.path)))
            for stream in sorted(asset.streams, key=lambda s: s.index) if selectable(stream)]


def candidates(group: MatchedGroup, selector: TrackSelector) -> tuple[tuple[Path, Stream], ...]:
    result = []
    for path, stream in _streams(group):
        role = "primary" if path == group.primary_path else "companion"
        if selector.role != "any" and role != selector.role:
            continue
        if stream.kind != selector.kind:
            continue
        if selector.match_language and _language(stream.language) != _language(selector.language):
            continue
        if selector.match_title and _normalize(stream.title) != _normalize(selector.title):
            continue
        if selector.kind == StreamKind.AUDIO and selector.match_channels and stream.channels != selector.channels:
            continue
        result.append((path, stream))
    return tuple(result)


def _exact(group: MatchedGroup, choice: TrackChoice) -> Stream | None:
    return next((s for path, s in _streams(group)
                 if path == choice.source_path and s.index == choice.stream_index and s.kind == choice.kind), None)


def derive_template(matches: MatchResult, *, name: str, reference: EpisodeKey | None,
                    choices: tuple[TrackChoice, ...] | list[TrackChoice]) -> SelectionTemplate:
    try:
        group = matches.group(reference)
    except MatchingError as exc:
        raise SelectionError(str(exc)) from exc
    if group.primary_path is None:
        raise SelectionError("reference group has no resolved primary")
    seen = set()
    rules = []
    for position, choice in enumerate(choices, 1):
        stream = _exact(group, choice)
        key = (choice.source_path, choice.stream_index)
        if stream is None or key in seen:
            raise SelectionError("reference selection contains an invalid or duplicate track")
        seen.add(key)
        selector = TrackSelector(role="primary" if choice.source_path == group.primary_path else "companion",
                                 kind=stream.kind, language=stream.language, title=stream.title,
                                 channels=stream.channels if stream.kind == StreamKind.AUDIO else None)
        if len(candidates(group, selector)) != 1:
            title = f" ({stream.title})" if stream.title else ""
            raise SelectionError(f"ambiguous reference track #{stream.index} {stream.kind.value}{title}; "
                                 "select a distinct track or supply an explicit template occurrence")
        rules.append(TrackRule(id=f"track-{position:02d}", selector=selector, action=choice.action,
                               audio_codec=choice.audio_codec, language=choice.language, title=choice.title,
                               default=choice.default, forced=choice.forced, audio_settings=choice.audio_settings,
                               commentary=choice.commentary, delay_ms=choice.delay_ms))
    if not any(r.selector.kind == StreamKind.VIDEO for r in rules):
        raise SelectionError("reference selection requires a video track")
    version = 2 if any(rule.audio_settings is not None or rule.commentary is not None or rule.delay_ms is not None for rule in rules) else 1
    return SelectionTemplate(schema_version=version, name=name, kind=matches.kind, reference_episode=reference, rules=tuple(rules))


def preview_selection(matches: MatchResult, template: SelectionTemplate,
                      overrides: tuple[EpisodeOverride, ...] | list[EpisodeOverride] = (), *,
                      inspection_warnings: tuple[ScanWarning, ...] = ()) -> SelectionPreview:
    if matches.kind != template.kind:
        raise SelectionError("template kind does not match the session kind")
    groups = {g.episode.sort_key if g.episode else None: g for g in matches.groups}
    override_map = {o.episode.sort_key if o.episode else None: o for o in overrides}
    if len(override_map) != len(overrides) or set(override_map) - set(groups):
        raise SelectionError("overrides must reference unique existing groups")
    known_rules = {r.id for r in template.rules}
    if any(r.rule_id not in known_rules for o in overrides for r in o.rules):
        raise SelectionError("override references unknown template rule")

    selections = []
    for group in matches.groups:
        episode = group.episode
        override = override_map.get(episode.sort_key if episode else None)
        edits = {r.rule_id: r for r in override.rules} if override else {}
        issues: list[SelectionIssue] = []
        tracks: list[TrackChoice] = []
        seen = set()

        def issue(code, message: str, rule_id: str | None = None) -> None:
            issues.append(SelectionIssue(code=code, message=message, episode=episode, rule_id=rule_id))

        def append(choice: TrackChoice, rule_id: str | None = None) -> None:
            if _exact(group, choice) is None:
                issue("invalid_override", "explicit track does not belong to this group or kind", rule_id)
                return
            key = (choice.source_path, choice.stream_index)
            if key in seen:
                issue("duplicate_track", "multiple rules/overrides select the same track", rule_id)
                return
            seen.add(key)
            tracks.append(choice)

        if group.primary_path is None:
            issue("no_primary", "resolve the primary video source before selecting tracks")
            selections.append(GroupSelection(episode=episode, issues=tuple(issues)))
            continue
        for rule in template.rules:
            if rule.id in edits:
                replacement = edits[rule.id].replacement
                if replacement is not None:
                    if replacement.kind != rule.selector.kind:
                        issue("invalid_override", "replacement kind differs from original rule", rule.id)
                    else:
                        append(replacement, rule.id)
                continue
            found = candidates(group, rule.selector)
            occurrence = rule.selector.occurrence
            if not found or (occurrence is not None and occurrence >= len(found)):
                issue("missing_track", f"no matching candidate for {rule.id}", rule.id)
            elif occurrence is None and len(found) != 1:
                issue("ambiguous_track", f"{len(found)} candidates for {rule.id}; choose an explicit override", rule.id)
            else:
                path, stream = found[occurrence or 0]
                append(rule.choice(path, stream), rule.id)
        for choice in override.additional_tracks if override else ():
            append(choice)
        if not any(t.kind == StreamKind.VIDEO for t in tracks):
            issue("missing_video", "selection has no video track")
        selections.append(GroupSelection(episode=episode, tracks=tuple(tracks), issues=tuple(issues)))
    global_issues = () if selections else (SelectionIssue(code="no_groups", message="no matched groups"),)
    return SelectionPreview(session_id=matches.session_id, selections=tuple(selections),
                            match_issues=matches.issues, inspection_warnings=inspection_warnings, issues=global_issues,
                            ready=bool(selections) and not (matches.issues or inspection_warnings or any(s.issues for s in selections)))
