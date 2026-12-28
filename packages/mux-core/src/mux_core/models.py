"""Immutable contracts used by the engine and all clients."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_serializer, model_validator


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


class AudioSettings(Contract):
    bitrate_kbps: int | None = Field(default=None, ge=16, le=1536)
    quality: float | None = Field(default=None, ge=-1, le=12)
    rate_control: Literal["cbr", "vbr", "constrained"] | None = None
    channels: int | None = Field(default=None, ge=1, le=8)
    sample_rate: int | None = Field(default=None, ge=8000, le=192000)
    gain_db: float | None = Field(default=None, ge=-60, le=30)
    highpass_hz: int | None = Field(default=None, ge=10, le=24000)
    lowpass_hz: int | None = Field(default=None, ge=10, le=24000)
    opus_application: Literal["audio", "voip", "lowdelay"] | None = None
    opus_frame_ms: Literal[2.5, 5, 10, 20, 40, 60] | None = None

    def validate_codec(self, codec: AudioCodec) -> None:
        lossless = codec in (AudioCodec.FLAC, AudioCodec.PCM)
        if self.bitrate_kbps is not None and lossless:
            raise ValueError("bitrate applies to lossy codecs")
        if self.bitrate_kbps is not None and self.quality is not None:
            raise ValueError("specify bitrate or quality, not both")
        if self.quality is not None:
            ranges = {AudioCodec.AAC: (0.1, 5), AudioCodec.FLAC: (0, 12), AudioCodec.VORBIS: (-1, 10), AudioCodec.MP3: (0, 9)}
            bounds = ranges.get(codec)
            if bounds is None or not bounds[0] <= self.quality <= bounds[1]:
                raise ValueError("quality is outside this codec's supported range")
            if codec == AudioCodec.FLAC and self.quality % 1:
                raise ValueError("FLAC compression level must be a whole number")
        if self.rate_control is not None:
            if codec not in (AudioCodec.OPUS, AudioCodec.MP3) or (codec == AudioCodec.MP3 and self.rate_control == "constrained"):
                raise ValueError("selected rate control is unavailable for this codec")
            if codec == AudioCodec.MP3 and ((self.rate_control == "vbr" and self.bitrate_kbps is not None)
                                            or (self.rate_control == "cbr" and self.quality is not None)):
                raise ValueError("MP3 VBR uses quality and CBR uses bitrate")
        if codec != AudioCodec.OPUS and (self.opus_application is not None or self.opus_frame_ms is not None):
            raise ValueError("Opus application and frame duration require Opus")
        if self.channels is not None and ((codec == AudioCodec.MP3 and self.channels > 2)
                                           or (codec in (AudioCodec.AC3, AudioCodec.EAC3) and self.channels > 6)):
            raise ValueError("channel count exceeds this encoder's supported layout")
        rates = {AudioCodec.OPUS: (8000, 12000, 16000, 24000, 48000),
                 AudioCodec.AC3: (32000, 44100, 48000), AudioCodec.EAC3: (32000, 44100, 48000)}
        if self.sample_rate is not None and codec in rates and self.sample_rate not in rates[codec]:
            raise ValueError("sample rate is unavailable for this codec")
        if self.highpass_hz is not None and self.lowpass_hz is not None and self.highpass_hz >= self.lowpass_hz:
            raise ValueError("high-pass cutoff must be below the low-pass cutoff")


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
    audio_settings: AudioSettings | None = None
    commentary: bool | None = None
    delay_ms: int | None = Field(default=None, ge=-3_600_000, le=3_600_000)

    _absolute_path = field_validator("source_path")(absolute_path)

    @model_serializer(mode="wrap")
    def serialize_choice(self, handler):
        fields = handler(self)
        for name in ("audio_settings", "commentary", "delay_ms"):
            if fields.get(name) is None:
                fields.pop(name, None)
        return fields

    @model_validator(mode="after")
    def validate_action(self) -> TrackChoice:
        if self.kind in (StreamKind.DATA, StreamKind.UNKNOWN):
            raise ValueError("unsupported selected stream kind")
        if self.action == TrackAction.ENCODE:
            if self.kind != StreamKind.AUDIO or self.audio_codec is None:
                raise ValueError("only audio may be encoded, with an explicit audio codec")
            if self.audio_settings is not None:
                self.audio_settings.validate_codec(self.audio_codec)
        elif self.audio_codec is not None or self.audio_settings is not None:
            raise ValueError("audio codec and settings apply only to encoding")
        if self.kind == StreamKind.ATTACHMENT and (self.commentary is not None or self.delay_ms is not None):
            raise ValueError("attachments do not support commentary or synchronization")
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
    schema_version: Literal[1, 2] = 1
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
                if self.schema_version == 1 and (choice.audio_settings is not None or choice.commentary is not None or choice.delay_ms is not None):
                    raise ValueError("advanced track controls require mux plan schema version 2")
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
