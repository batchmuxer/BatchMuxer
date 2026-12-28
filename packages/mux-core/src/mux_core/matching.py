"""Conservative matching within a user-assigned movie or series session."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from .errors import MatchingError
from .models import Contract, MediaAsset, Session, SessionKind, StreamKind, absolute_path


class EpisodeKey(Contract):
    season: int = Field(ge=0, le=999)
    episode: int = Field(ge=1, le=9999)

    @property
    def label(self) -> str:
        return f"S{self.season:02d}E{self.episode:02d}"

    @property
    def sort_key(self) -> tuple[int, int]:
        return self.season, self.episode

    @classmethod
    def parse(cls, value: str) -> EpisodeKey:
        match = re.fullmatch(r"S(\d{1,3})E(\d{1,4})", value.strip(), flags=re.I)
        if not match:
            raise ValueError("episode must look like S01E02")
        return cls(season=int(match[1]), episode=int(match[2]))


# Restrict to explicit boundaries and recognize multi-episode suffixes before choosing.
_SE = re.compile(r"(?<![A-Za-z0-9])s(\d{1,3})[ ._-]*e(\d{1,4})(?!\d)", re.I)
_X = re.compile(r"(?<![A-Za-z0-9])(\d{1,2})x(\d{2,4})(?![A-Za-z0-9])", re.I)
_SE_TAIL = re.compile(r"^(?:[ ._+&-]*e\d{1,4}(?!\d)|[ ]*[-–][ ]*\d{1,4}(?![A-Za-z0-9]))", re.I)
_X_TAIL = re.compile(r"^[ ]*[-–][ ]*\d{1,4}(?![A-Za-z0-9])")


def source_family(name: str) -> str:
    """Keep release identifiers while making episode markers portable."""
    return _X.sub("{episode}", _SE.sub("{episode}", name.casefold()))


class EpisodeInference(Contract):
    episode: EpisodeKey | None = None
    reason: str | None = None


def infer_episode(filename: str) -> EpisodeInference:
    found: set[tuple[int, int]] = set()
    for pattern, tail in ((_SE, _SE_TAIL), (_X, _X_TAIL)):
        for match in pattern.finditer(filename):
            # S01E02foo is not a standalone marker; S01E02E03 is multi-episode.
            after = filename[match.end():]
            if tail.match(after):
                return EpisodeInference(reason="multi-episode marker; assign manually")
            if after and after[0].isalnum():
                continue
            found.add((int(match[1]), int(match[2])))
    if len(found) > 1:
        return EpisodeInference(reason="conflicting episode markers; assign manually")
    if not found:
        return EpisodeInference(reason="no explicit episode marker")
    season, episode = next(iter(found))
    if episode < 1:
        return EpisodeInference(reason="episode zero is not supported")
    return EpisodeInference(episode=EpisodeKey(season=season, episode=episode))


class ManualAssignment(Contract):
    source_path: Path
    episode: EpisodeKey

    _absolute = field_validator("source_path")(absolute_path)


class PrimaryOverride(Contract):
    episode: EpisodeKey | None = None
    source_path: Path

    _absolute = field_validator("source_path")(absolute_path)


class MatchOptions(Contract):
    assignments: tuple[ManualAssignment, ...] = ()
    primaries: tuple[PrimaryOverride, ...] = ()
    expected_episodes: tuple[EpisodeKey, ...] = ()

    @model_validator(mode="after")
    def unique_options(self) -> MatchOptions:
        if len({a.source_path for a in self.assignments}) != len(self.assignments):
            raise ValueError("duplicate manual assignment")
        if len({p.episode.sort_key if p.episode else None for p in self.primaries}) != len(self.primaries):
            raise ValueError("duplicate primary override")
        if len({e.sort_key for e in self.expected_episodes}) != len(self.expected_episodes):
            raise ValueError("duplicate expected episode")
        return self


class MatchIssue(Contract):
    code: Literal["unprobed", "unmatched", "ambiguous_primary", "missing_video", "missing_episode"]
    message: str
    source_path: Path | None = None
    episode: EpisodeKey | None = None


def blocking_issues(issues: tuple[MatchIssue, ...]) -> tuple[MatchIssue, ...]:
    # Old saved inspections can still carry these former requirements.
    return tuple(issue for issue in issues if issue.code not in ("ambiguous_primary", "missing_video"))


def video_bearing(asset: MediaAsset) -> bool:
    return any(s.kind == StreamKind.VIDEO and not s.disposition.attached_pic for s in asset.streams)


class MatchedGroup(Contract):
    episode: EpisodeKey | None = None
    assets: tuple[MediaAsset, ...] = ()
    primary_path: Path | None = None

    @property
    def label(self) -> str:
        return self.episode.label if self.episode else "movie"

    @model_validator(mode="after")
    def validate_primary(self) -> MatchedGroup:
        if len({a.source.path for a in self.assets}) != len(self.assets):
            raise ValueError("duplicate asset in group")
        if self.primary_path is not None and not any(
            a.source.path == self.primary_path and video_bearing(a) for a in self.assets
        ):
            raise ValueError("primary must be a video-bearing group asset")
        return self


class MatchResult(Contract):
    session_id: UUID
    kind: SessionKind
    groups: tuple[MatchedGroup, ...]
    issues: tuple[MatchIssue, ...] = ()

    @model_validator(mode="after")
    def consistent(self) -> MatchResult:
        keys = [g.episode.sort_key if g.episode else None for g in self.groups]
        paths = [a.source.path for g in self.groups for a in g.assets]
        if len(set(keys)) != len(keys) or len(set(paths)) != len(paths):
            raise ValueError("duplicate group or asset")
        if self.kind == SessionKind.MOVIE and keys != [None]:
            raise ValueError("a movie session has exactly one movie group")
        if self.kind == SessionKind.SERIES and None in keys:
            raise ValueError("series groups require episode identifiers")
        return self

    def group(self, episode: EpisodeKey | None) -> MatchedGroup:
        result = next((g for g in self.groups if g.episode == episode), None)
        if result is None:
            raise MatchingError(f"group not found: {episode.label if episode else 'movie'}")
        return result


def match_session(session: Session, assets: tuple[MediaAsset, ...] | list[MediaAsset],
                  options: MatchOptions | None = None) -> MatchResult:
    options = options or MatchOptions()
    if session.kind == SessionKind.MOVIE and (options.assignments or options.expected_episodes):
        raise MatchingError("episode assignments and expectations require a series session")
    given = {a.source.path: a for a in assets}
    if len(given) != len(assets):
        raise MatchingError("duplicate probed assets")
    snapshots = {s.path: s for s in session.sources}
    for path, asset in given.items():
        if snapshots.get(path) != asset.source:
            raise MatchingError(f"asset does not match an assigned source snapshot: {path}")
    assignments = {a.source_path: a.episode for a in options.assignments}
    if set(assignments) - set(given):
        raise MatchingError("manual assignments must reference successfully probed session assets")
    primaries = {p.episode.sort_key if p.episode else None: p.source_path for p in options.primaries}
    issues: list[MatchIssue] = []
    groups: dict[tuple[int, int] | None, list[MediaAsset]] = {}
    if session.kind == SessionKind.MOVIE:
        groups[None] = []
    for source in sorted(session.sources, key=lambda s: (str(s.path).casefold(), str(s.path))):
        asset = given.get(source.path)
        if asset is None:
            issues.append(MatchIssue(code="unprobed", source_path=source.path, message="assigned source was not probed"))
            continue
        if session.kind == SessionKind.MOVIE:
            groups[None].append(asset)
            continue
        inferred = EpisodeInference(episode=assignments[source.path]) if source.path in assignments else infer_episode(source.path.stem)
        if inferred.episode is None:
            issues.append(MatchIssue(code="unmatched", source_path=source.path, message=inferred.reason or "unmatched"))
            continue
        groups.setdefault(inferred.episode.sort_key, []).append(asset)
    for episode in sorted(options.expected_episodes, key=lambda e: e.sort_key):
        if episode.sort_key not in groups:
            issues.append(MatchIssue(code="missing_episode", episode=episode, message=f"{episode.label} has no matched assets"))
            groups[episode.sort_key] = []
    if set(primaries) - set(groups):
        raise MatchingError("primary override references a nonexistent group")
    output: list[MatchedGroup] = []
    for key in sorted(groups, key=lambda k: k or (-1, -1)):
        group_assets = groups[key]
        episode = EpisodeKey(season=key[0], episode=key[1]) if key is not None else None
        video_paths = [a.source.path for a in group_assets if video_bearing(a)]
        primary = primaries.get(key)
        if primary is not None:
            if primary not in video_paths:
                raise MatchingError(f"primary override is not a video-bearing asset in its group: {primary}")
        elif len(video_paths) == 1:
            primary = video_paths[0]
        output.append(MatchedGroup(episode=episode, assets=tuple(group_assets), primary_path=primary))
    if not output and not issues:
        raise MatchingError("series session has no assigned assets or expected episodes")
    return MatchResult(session_id=session.id, kind=session.kind, groups=tuple(output), issues=tuple(issues))
