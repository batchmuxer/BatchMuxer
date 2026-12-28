"""Reference-based, versioned semantic track selection; never executes media tools."""
from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, field_validator, model_serializer, model_validator

from .discovery import ScanWarning
from .errors import MatchingError, SelectionError
from .matching import EpisodeKey, MatchIssue, MatchedGroup, MatchResult, blocking_issues, source_family, video_bearing
from .track_options import validate_options
from .models import (ADVANCED_TRACK_FIELDS, TRACK_FLAGS, AudioCodec, AudioSettings, Contract, SessionKind,
                     Stream, StreamKind, TrackAction, TrackChoice, absolute_path)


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
    source_name: str | None = None
    source_parent: str | None = None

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
    title_format: str | None = Field(default=None, min_length=1, max_length=500)
    default: bool | None = None
    forced: bool | None = None
    audio_settings: AudioSettings | None = None
    commentary: bool | None = None
    hearing_impaired: bool | None = None
    visual_impaired: bool | None = None
    original: bool | None = None
    enabled: bool | None = None
    delay_ms: int | None = Field(default=None, ge=-3_600_000, le=3_600_000)
    mux_options: dict[str, str] = Field(default_factory=dict)

    @model_serializer(mode="wrap")
    def serialize_rule(self, handler):
        fields = handler(self)
        for name in (*ADVANCED_TRACK_FIELDS, "title_format"):
            if fields.get(name) is None:
                fields.pop(name, None)
        if not self.mux_options:
            fields.pop("mux_options", None)
        return fields

    @model_validator(mode="after")
    def validate_action(self) -> TrackRule:
        validate_options(self.selector.kind, self.mux_options)
        if self.action == TrackAction.ENCODE:
            if self.selector.kind != StreamKind.AUDIO or self.audio_codec is None:
                raise ValueError("only audio may be encoded, with an explicit audio codec")
            if self.audio_settings is not None:
                self.audio_settings.validate_codec(self.audio_codec)
        elif self.audio_codec is not None or self.audio_settings is not None:
            raise ValueError("copy rule cannot specify an audio codec or settings")
        if self.selector.kind == StreamKind.ATTACHMENT and any(getattr(self, field) is not None for field in
                ("language", "title", "title_format", "default", "forced", "commentary", "delay_ms", *TRACK_FLAGS)):
            raise ValueError("embedded attachments do not support track property overrides")
        return self

    def choice(self, path: Path, stream: Stream) -> TrackChoice:
        return TrackChoice(source_path=path, stream_index=stream.index, kind=stream.kind,
                           action=self.action, audio_codec=self.audio_codec, language=self.language,
                           title=self.title, title_format=self.title_format,
                           default=self.default, forced=self.forced, audio_settings=self.audio_settings,
                           commentary=self.commentary, delay_ms=self.delay_ms, mux_options=self.mux_options,
                           **{field: getattr(self, field) for field in TRACK_FLAGS})


class ReferenceTrack(Contract):
    rule_id: str
    choice: TrackChoice


def _template_schema(rules: tuple[TrackRule, ...], reference_tracks: tuple[ReferenceTrack, ...]) -> int:
    if any(rule.mux_options or rule.title_format for rule in rules):
        return 4
    if (reference_tracks or not any(rule.selector.kind == StreamKind.VIDEO for rule in rules)
            or any(rule.selector.source_name is not None or rule.selector.source_parent is not None for rule in rules)
            or any(getattr(rule, flag) is not None for rule in rules for flag in TRACK_FLAGS)):
        return 3
    if any(getattr(rule, field) is not None for rule in rules for field in ADVANCED_TRACK_FIELDS):
        return 2
    return 1


class SelectionTemplate(Contract):
    schema_version: Literal[1, 2, 3, 4] = 1
    name: str = Field(min_length=1, max_length=250)
    kind: SessionKind
    reference_episode: EpisodeKey | None = None
    rules: Annotated[tuple[TrackRule, ...], Field(min_length=1)]
    reference_tracks: tuple[ReferenceTrack, ...] = ()

    @model_serializer(mode="wrap")
    def serialize_template(self, handler):
        fields = handler(self)
        if not self.reference_tracks:
            fields.pop("reference_tracks", None)
        return fields

    @model_validator(mode="after")
    def validate_template(self) -> SelectionTemplate:
        if not self.name.strip():
            raise ValueError("template name cannot be blank")
        if (self.kind == SessionKind.SERIES) != (self.reference_episode is not None):
            raise ValueError("series template requires reference episode; movie template does not")
        if len({r.id for r in self.rules}) != len(self.rules):
            raise ValueError("duplicate rule ID")
        if not any(r.selector.kind != StreamKind.ATTACHMENT for r in self.rules):
            raise ValueError("template must select at least one video, audio or subtitle track")
        rules_by_id = {rule.id: rule for rule in self.rules}
        if len({entry.rule_id for entry in self.reference_tracks}) != len(self.reference_tracks) or any(
            entry.rule_id not in rules_by_id or entry.choice.kind != rules_by_id[entry.rule_id].selector.kind
            for entry in self.reference_tracks
        ):
            raise ValueError("exact reference tracks must match existing rules")
        minimum_version = _template_schema(self.rules, self.reference_tracks)
        if self.schema_version < minimum_version:
            raise ValueError(f"reference options require template schema version {minimum_version}")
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


class SeasonAmbiguityPolicy(Contract):
    season: int = Field(ge=0, le=999)
    action: Literal["ask", "prefer_source", "first", "omit"] = "ask"
    source_label: str | None = Field(default=None, min_length=1, max_length=250)
    preferred_paths: tuple[Path, ...] = ()
    excluded_paths: tuple[Path, ...] = ()

    @field_validator("preferred_paths", "excluded_paths")
    @classmethod
    def absolute_paths(cls, paths: tuple[Path, ...]) -> tuple[Path, ...]:
        return tuple(absolute_path(path) for path in paths)

    @model_validator(mode="after")
    def validate_source(self) -> SeasonAmbiguityPolicy:
        if self.action == "prefer_source":
            if not self.source_label or not self.preferred_paths:
                raise ValueError("preferred source must have a label and paths")
        elif self.source_label is not None or self.preferred_paths or self.excluded_paths:
            raise ValueError("source preferences apply only to the named source policy")
        return self

    def prefers(self, path: Path) -> bool:
        return (any(path.is_relative_to(root) for root in self.preferred_paths)
                and not any(path.is_relative_to(root) for root in self.excluded_paths))


class SelectionIssue(Contract):
    code: Literal["no_primary", "missing_track", "ambiguous_track", "invalid_override", "duplicate_track", "missing_video", "no_tracks", "no_groups"]
    message: str
    episode: EpisodeKey | None = None
    rule_id: str | None = None


class GroupSelection(Contract):
    episode: EpisodeKey | None = None
    tracks: tuple[TrackChoice, ...] = ()
    notes: tuple[str, ...] = ()
    issues: tuple[SelectionIssue, ...] = ()

    @model_validator(mode="after")
    def unique_tracks(self) -> GroupSelection:
        keys = {(t.source_path, t.stream_index) for t in self.tracks}
        if len(keys) != len(self.tracks):
            raise ValueError("duplicate concrete selected tracks")
        if not self.issues and not any(t.kind != StreamKind.ATTACHMENT for t in self.tracks):
            raise ValueError("successful group selection requires video, audio or subtitles")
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
    potential_primaries = {group.primary_path} if group.primary_path else {
        asset.source.path for asset in group.assets if video_bearing(asset)
    }
    for path, stream in _streams(group):
        role = "primary" if path in potential_primaries else "companion"
        if selector.role != "any" and role != selector.role:
            continue
        if selector.source_name is not None and source_family(path.name) != selector.source_name:
            continue
        if selector.source_parent is not None and source_family(path.parent.name) != selector.source_parent:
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
    seen = set()
    rules = []
    reference_tracks = []
    for position, choice in enumerate(choices, 1):
        stream = _exact(group, choice)
        key = (choice.source_path, choice.stream_index)
        if stream is None or key in seen:
            raise SelectionError("reference selection contains an invalid or duplicate track")
        seen.add(key)
        role: Role = "any"
        if group.primary_path is not None:
            role = "primary" if choice.source_path == group.primary_path else "companion"
        selector = TrackSelector(role=role,
                                 kind=stream.kind, language=stream.language, title=stream.title,
                                 channels=stream.channels if stream.kind == StreamKind.AUDIO else None)
        if len({path for path, _ in candidates(group, selector)}) > 1:
            selector = selector.model_copy(update={"source_name": source_family(choice.source_path.name)})
            if len({path for path, _ in candidates(group, selector)}) > 1:
                selector = selector.model_copy(update={"source_parent": source_family(choice.source_path.parent.name)})
        rule_id = f"track-{position:02d}"
        if len(candidates(group, selector)) != 1:
            reference_tracks.append(ReferenceTrack(rule_id=rule_id, choice=choice))
        rules.append(TrackRule(id=rule_id, selector=selector, action=choice.action,
                               audio_codec=choice.audio_codec, language=choice.language, title=choice.title,
                               title_format=choice.title_format,
                               default=choice.default, forced=choice.forced, audio_settings=choice.audio_settings,
                               commentary=choice.commentary, delay_ms=choice.delay_ms, mux_options=choice.mux_options,
                               **{field: getattr(choice, field) for field in TRACK_FLAGS}))
    if not any(r.selector.kind != StreamKind.ATTACHMENT for r in rules):
        raise SelectionError("reference selection requires video, audio or subtitles")
    rule_tuple, reference_tuple = tuple(rules), tuple(reference_tracks)
    return SelectionTemplate(schema_version=_template_schema(rule_tuple, reference_tuple), name=name, kind=matches.kind,
                             reference_episode=reference, rules=rule_tuple, reference_tracks=reference_tuple)


def preview_selection(matches: MatchResult, template: SelectionTemplate,
                      overrides: tuple[EpisodeOverride, ...] | list[EpisodeOverride] = (), *,
                      inspection_warnings: tuple[ScanWarning, ...] = (),
                      season_policies: tuple[SeasonAmbiguityPolicy, ...] = ()) -> SelectionPreview:
    if matches.kind != template.kind:
        raise SelectionError("template kind does not match the session kind")
    groups = {g.episode.sort_key if g.episode else None: g for g in matches.groups}
    override_map = {o.episode.sort_key if o.episode else None: o for o in overrides}
    if len(override_map) != len(overrides) or set(override_map) - set(groups):
        raise SelectionError("overrides must reference unique existing groups")
    policy_by_season = {policy.season: policy for policy in season_policies}
    seasons = {group.episode.season for group in matches.groups if group.episode is not None}
    if len(policy_by_season) != len(season_policies) or set(policy_by_season) - seasons:
        raise SelectionError("ambiguity policies must refer to unique seasons in this session")
    reference_tracks = {entry.rule_id: entry.choice for entry in template.reference_tracks}
    known_rules = {r.id for r in template.rules}
    if any(r.rule_id not in known_rules for o in overrides for r in o.rules):
        raise SelectionError("override references unknown template rule")

    selections = []
    for group in matches.groups:
        episode = group.episode
        override = override_map.get(episode.sort_key if episode else None)
        edits = {r.rule_id: r for r in override.rules} if override else {}
        policy = policy_by_season.get(episode.season) if episode is not None else None
        notes = []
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

        for rule in template.rules:
            if rule.id in edits:
                replacement = edits[rule.id].replacement
                if replacement is not None:
                    if replacement.kind != rule.selector.kind:
                        issue("invalid_override", "replacement kind differs from original rule", rule.id)
                    else:
                        append(replacement, rule.id)
                continue
            exact = reference_tracks.get(rule.id) if episode == template.reference_episode else None
            if exact is not None and any(asset.source.path == exact.source_path for asset in group.assets):
                stream = _exact(group, exact)
                if stream is None or (exact.source_path, stream) not in candidates(group, rule.selector):
                    issue("missing_track", f"selected reference track for {rule.id} is missing", rule.id)
                else:
                    append(rule.choice(exact.source_path, stream), rule.id)
                continue
            found = candidates(group, rule.selector)
            occurrence = rule.selector.occurrence
            if not found or (occurrence is not None and occurrence >= len(found)):
                issue("missing_track", f"no matching candidate for {rule.id}", rule.id)
            elif occurrence is not None or len(found) == 1:
                path, stream = found[occurrence or 0]
                append(rule.choice(path, stream), rule.id)
            else:
                action = policy.action if policy else "ask"
                if action == "omit":
                    notes.append(f"{rule.id}: omitted {len(found)} ambiguous candidates by season policy")
                    continue
                chosen = tuple(candidate for candidate in found if (candidate[0], candidate[1].index) not in seen)
                if action == "prefer_source" and policy is not None:
                    chosen = tuple(candidate for candidate in chosen if policy.prefers(candidate[0]))
                    if len(chosen) != 1:
                        issue("ambiguous_track", f"{rule.id}: preferred source {policy.source_label} has {len(chosen)} available candidates; choose an episode override", rule.id)
                        continue
                elif action != "first" or not chosen:
                    issue("ambiguous_track", f"{len(found)} candidates for {rule.id}; choose an episode override", rule.id)
                    continue
                path, stream = chosen[0]
                reason = f"preferred source {policy.source_label}" if action == "prefer_source" and policy else "first available match"
                notes.append(f"{rule.id}: selected {path.name} stream #{stream.index} by season policy ({reason})")
                append(rule.choice(path, stream), rule.id)
        for choice in override.additional_tracks if override else ():
            append(choice)
        if not any(t.kind != StreamKind.ATTACHMENT for t in tracks):
            issue("no_tracks", "select at least one video, audio or subtitle track")
        selections.append(GroupSelection(episode=episode, tracks=tuple(tracks), notes=tuple(notes), issues=tuple(issues)))
    global_issues = () if selections else (SelectionIssue(code="no_groups", message="no matched groups"),)
    match_issues = blocking_issues(matches.issues)
    return SelectionPreview(session_id=matches.session_id, selections=tuple(selections),
                            match_issues=match_issues, inspection_warnings=inspection_warnings, issues=global_issues,
                            ready=bool(selections) and not (match_issues or inspection_warnings or any(s.issues for s in selections)))


def resolve_choices(matches: MatchResult, *, name: str, reference: EpisodeKey | None,
                    choices: tuple[TrackChoice, ...], overrides: tuple[EpisodeOverride, ...] = (),
                    season_policies: tuple[SeasonAmbiguityPolicy, ...] = (),
                    inspection_warnings: tuple[ScanWarning, ...] = ()) -> tuple[SelectionPreview, tuple[TrackRule, ...]]:
    """Resolve the current reference tracks without storing a separate template."""
    rules = derive_template(matches, name=name, reference=reference, choices=choices)
    selected = preview_selection(matches, rules, overrides, inspection_warnings=inspection_warnings,
                                 season_policies=season_policies)
    return selected, rules.rules
