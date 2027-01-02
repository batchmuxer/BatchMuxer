"""Editable session settings, separate from immutable inspections and mux plans."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from pydantic import Field, field_validator, model_validator

from .discovery import ScanResult, scan
from .matching import EpisodeKey, MatchOptions
from .metadata import MetadataBundle
from .models import Contract, SessionKind, TrackChoice, absolute_path
from .output import OutputNaming
from .selection import EpisodeOverride, SeasonAmbiguityPolicy


class SourceGroup(Contract):
    id: UUID = Field(default_factory=uuid4)
    label: str = Field(min_length=1, max_length=250)
    origin: Literal["local", "archive", "url"] = "local"
    paths: tuple[Path, ...] = Field(min_length=1)
    recursive: bool = True
    excluded: tuple[Path, ...] = ()

    @field_validator("paths", "excluded")
    @classmethod
    def distinct_absolute_paths(cls, paths: tuple[Path, ...]) -> tuple[Path, ...]:
        if len(set(paths)) != len(paths):
            raise ValueError("source paths must be unique")
        return tuple(absolute_path(path) for path in paths)

    @field_validator("label")
    @classmethod
    def nonblank_label(cls, label: str) -> str:
        if not label.strip():
            raise ValueError("source label must not be blank")
        return label.strip()


class DraftAttachment(Contract):
    path: Path
    name: str
    mime_type: str
    description: str | None = None

    _absolute_path = field_validator("path")(absolute_path)


class WorkspaceSettings(Contract):
    schema_version: Literal[1] = 1
    name: str = Field(min_length=1, max_length=250)
    kind: SessionKind
    single: bool = False
    sources: tuple[SourceGroup, ...] = ()
    match_options: MatchOptions = Field(default_factory=MatchOptions)
    reference: EpisodeKey | None = None
    choices: tuple[TrackChoice, ...] = ()
    overrides: tuple[EpisodeOverride, ...] = ()
    season_policies: tuple[SeasonAmbiguityPolicy, ...] = ()
    metadata: MetadataBundle | None = None
    destination: Path | None = None
    pattern: str | None = None
    naming: OutputNaming | None = None
    attachments: tuple[DraftAttachment, ...] = ()

    @field_validator("destination")
    @classmethod
    def absolute_destination(cls, path: Path | None) -> Path | None:
        return absolute_path(path) if path is not None else None

    @model_validator(mode="after")
    def valid_settings(self) -> WorkspaceSettings:
        if not self.name.strip():
            raise ValueError("batch name must not be blank")
        if len({group.id for group in self.sources}) != len(self.sources):
            raise ValueError("source group IDs must be unique")
        if self.kind == SessionKind.MOVIE and self.reference is not None:
            raise ValueError("movie settings do not have a reference episode")
        return self


class WorkspaceDocument(Contract):
    format: Literal["batchmuxer-settings"] = "batchmuxer-settings"
    settings: WorkspaceSettings


class DraftSettings(WorkspaceSettings):
    inspection_id: UUID | None = None
    template_id: UUID | None = None


class SessionDraft(Contract):
    id: UUID
    revision: int = Field(ge=1)
    settings: DraftSettings
    updated_at: datetime


def draft_inventory(settings: WorkspaceSettings) -> ScanResult:
    files = {}
    warnings = []
    for group in settings.sources:
        inventory = scan(group.paths, recursive=group.recursive, include_ancillary=False)
        for snapshot in inventory.files:
            if not any(snapshot.path.is_relative_to(path) for path in group.excluded):
                files[snapshot.path] = snapshot
        warnings.extend(inventory.warnings)
    return ScanResult(files=tuple(files[key] for key in sorted(files, key=lambda path: (str(path).casefold(), str(path)))),
                      warnings=tuple(warnings))
