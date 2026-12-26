"""Immutable contracts used by the engine and all clients."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False, revalidate_instances="always")


class SessionKind(StrEnum):
    MOVIE = "movie"
    SERIES = "series"


class StreamKind(StrEnum):
    VIDEO = "video"
    AUDIO = "audio"
    SUBTITLE = "subtitle"
    ATTACHMENT = "attachment"
    DATA = "data"
    UNKNOWN = "unknown"


class AudioCodec(StrEnum):
    OPUS = "opus"
    AAC = "aac"
    AC3 = "ac3"
    EAC3 = "eac3"
    FLAC = "flac"
    VORBIS = "vorbis"
    MP3 = "mp3"
    PCM = "pcm"


class TrackAction(StrEnum):
    COPY = "copy"
    ENCODE = "encode"


def absolute_path(value: Path) -> Path:
    if not value.is_absolute():
        raise ValueError("path must be absolute")
    if ".." in value.parts:
        raise ValueError("path must not contain parent traversal")
    return value


class SourceSnapshot(Contract):
    path: Path
    size: int = Field(ge=0)
    mtime_ns: int

    _absolute_path = field_validator("path")(absolute_path)

    @classmethod
    def from_path(cls, path: str | Path) -> SourceSnapshot:
        resolved = Path(path).resolve(strict=True)
        if not resolved.is_file():
            raise ValueError(f"not a regular file: {resolved}")
        stat = resolved.stat()
        return cls(path=resolved, size=stat.st_size, mtime_ns=stat.st_mtime_ns)


class Session(Contract):
    id: UUID = Field(default_factory=uuid4)
    name: str = Field(min_length=1, max_length=250)
    kind: SessionKind
    sources: tuple[SourceSnapshot, ...] = ()

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("session name must not be blank")
        return value

    @model_validator(mode="after")
    def unique_sources(self) -> Session:
        if len({s.path for s in self.sources}) != len(self.sources):
            raise ValueError("duplicate source paths")
        return self


class Disposition(Contract):
    default: bool = False
    forced: bool = False
    hearing_impaired: bool = False
    visual_impaired: bool = False
    commentary: bool = False
    attached_pic: bool = False


class Stream(Contract):
    index: int = Field(ge=0)
    kind: StreamKind
    codec: str | None = None
    language: str | None = None
    title: str | None = None
    channels: int | None = Field(default=None, ge=1)
    sample_rate: int | None = Field(default=None, ge=1)
    width: int | None = Field(default=None, ge=1)
    height: int | None = Field(default=None, ge=1)
    duration_seconds: float | None = Field(default=None, ge=0)
    disposition: Disposition = Field(default_factory=Disposition)
    attachment_name: str | None = None
    attachment_mime: str | None = None
    attachment_size: int | None = Field(default=None, ge=0)


class MediaAsset(Contract):
    source: SourceSnapshot
    container: str | None = None
    duration_seconds: float | None = Field(default=None, ge=0)
    title: str | None = None
    streams: tuple[Stream, ...] = ()
    format_tags: tuple[tuple[str, str], ...] = ()

    @model_validator(mode="after")
    def unique_streams(self) -> MediaAsset:
        if len({s.index for s in self.streams}) != len(self.streams):
            raise ValueError("duplicate stream indices")
        return self


class TrackChoice(Contract):
    source_path: Path
    stream_index: int = Field(ge=0)
    kind: StreamKind
    action: TrackAction = TrackAction.COPY
    audio_codec: AudioCodec | None = None
    language: str | None = None
    title: str | None = None
    default: bool | None = None
    forced: bool | None = None

    _absolute_path = field_validator("source_path")(absolute_path)

    @model_validator(mode="after")
    def validate_action(self) -> TrackChoice:
        if self.kind in (StreamKind.DATA, StreamKind.UNKNOWN):
            raise ValueError("unsupported selected stream kind")
        if self.action == TrackAction.ENCODE:
            if self.kind != StreamKind.AUDIO or self.audio_codec is None:
                raise ValueError("only audio may be encoded, with an explicit audio codec")
        elif self.audio_codec is not None:
            raise ValueError("audio_codec is only valid for encode")
        return self


class Tag(Contract):
    name: str = Field(pattern=r"^[A-Z][A-Z0-9_]{0,79}$")
    value: str = Field(max_length=16000)


class ExternalAttachment(Contract):
    source: SourceSnapshot
    name: str = Field(min_length=1, max_length=240)
    mime_type: str = Field(pattern=r"^[a-zA-Z0-9.+-]+/[a-zA-Z0-9.+-]+$")
    description: str | None = Field(default=None, max_length=1000)

    @field_validator("name")
    @classmethod
    def safe_name(cls, value: str) -> str:
        if value in (".", "..") or any(c in value for c in "/\\") or any(ord(c) < 32 for c in value):
            raise ValueError("attachment name must be a safe basename")
        return value


class OutputJob(Contract):
    id: UUID = Field(default_factory=uuid4)
    output_path: Path
    tracks: Annotated[tuple[TrackChoice, ...], Field(min_length=1)]
    title: str | None = None
    tags: tuple[Tag, ...] = ()
    attachments: tuple[ExternalAttachment, ...] = ()

    _absolute_path = field_validator("output_path")(absolute_path)

    @model_validator(mode="after")
    def validate_job(self) -> OutputJob:
        if self.output_path.suffix.lower() != ".mkv":
            raise ValueError("output must be an MKV file")
        ids = {(t.source_path, t.stream_index) for t in self.tracks}
        if len(ids) != len(self.tracks):
            raise ValueError("duplicate track selection")
        if len({t.name for t in self.tags}) != len(self.tags):
            raise ValueError("duplicate global tag")
        if len({a.name.casefold() for a in self.attachments}) != len(self.attachments):
            raise ValueError("duplicate external attachment name")
        if not any(t.kind == StreamKind.VIDEO for t in self.tracks):
            raise ValueError("an output job requires a video track")
        return self


class MuxPlan(Contract):
    schema_version: Literal[1] = 1
    id: UUID = Field(default_factory=uuid4)
    session_id: UUID
    assets: Annotated[tuple[MediaAsset, ...], Field(min_length=1)]
    jobs: Annotated[tuple[OutputJob, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def validate_references(self) -> MuxPlan:
        assets = {a.source.path: a for a in self.assets}
        if len(assets) != len(self.assets):
            raise ValueError("duplicate plan assets")
        outputs = {j.output_path for j in self.jobs}
        if len(outputs) != len(self.jobs):
            raise ValueError("duplicate output paths")
        if len({j.id for j in self.jobs}) != len(self.jobs):
            raise ValueError("duplicate job IDs")
        if outputs.intersection(set(assets) | {a.source.path for j in self.jobs for a in j.attachments}):
            raise ValueError("output cannot replace an input")
        for job in self.jobs:
            for choice in job.tracks:
                asset = assets.get(choice.source_path)
                stream = next((s for s in asset.streams if s.index == choice.stream_index), None) if asset else None
                if stream is None or stream.kind != choice.kind:
                    raise ValueError(f"track does not match probed source: {choice.source_path}#{choice.stream_index}")
                if stream.disposition.attached_pic and choice.kind == StreamKind.VIDEO:
                    raise ValueError("attached picture cannot be selected as video")
        return self


class PlanApproval(Contract):
    plan_id: UUID
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    approved_by: str = Field(min_length=1, max_length=250)
    approved_at: datetime

    @field_validator("approved_by")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("approver must not be blank")
        return value.strip()

    @field_validator("approved_at")
    @classmethod
    def timezone_required(cls, value: datetime) -> datetime:
        if value.utcoffset() is None:
            raise ValueError("approval timestamp must include timezone")
        return value
