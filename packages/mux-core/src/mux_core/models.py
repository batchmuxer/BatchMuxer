"""Immutable contracts used by the engine and all clients."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_serializer, model_validator


from .tag_xml import parse_tags
from .track_options import validate_options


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
    original: bool = False

    @model_serializer(mode="wrap")
    def serialize_disposition(self, handler):
        fields = handler(self)
        if not self.original:
            fields.pop("original", None)
        return fields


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


TRACK_FLAGS = ("hearing_impaired", "visual_impaired", "original", "enabled")
ADVANCED_TRACK_FIELDS = ("audio_settings", "commentary", "delay_ms", *TRACK_FLAGS)


class TrackChoice(Contract):
    source_path: Path
    stream_index: int = Field(ge=0)
    kind: StreamKind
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

    _absolute_path = field_validator("source_path")(absolute_path)

    @model_serializer(mode="wrap")
    def serialize_choice(self, handler):
        fields = handler(self)
        for name in (*ADVANCED_TRACK_FIELDS, "title_format"):
            if fields.get(name) is None:
                fields.pop(name, None)
        if not self.mux_options:
            fields.pop("mux_options", None)
        return fields

    @model_validator(mode="after")
    def validate_action(self) -> TrackChoice:
        validate_options(self.kind, self.mux_options)
        if self.action == TrackAction.ENCODE and "keep_track_tags" in self.mux_options:
            raise ValueError("copying source track tags requires stream copy")
        if self.kind in (StreamKind.DATA, StreamKind.UNKNOWN):
            raise ValueError("unsupported selected stream kind")
        if self.action == TrackAction.ENCODE:
            if self.kind != StreamKind.AUDIO or self.audio_codec is None:
                raise ValueError("only audio may be encoded, with an explicit audio codec")
            if self.audio_settings is not None:
                self.audio_settings.validate_codec(self.audio_codec)
        elif self.audio_codec is not None or self.audio_settings is not None:
            raise ValueError("audio codec and settings apply only to encoding")
        if self.kind == StreamKind.ATTACHMENT and any(getattr(self, field) is not None for field in
                ("language", "title", "title_format", "default", "forced", "commentary", "delay_ms", *TRACK_FLAGS)):
            raise ValueError("embedded attachments do not support track property overrides")
        return self


# Format names are FFmpeg muxers and their matching filename extensions.
_NATIVE_FORMATS = {
    "aac": ("adts", ".aac"), "ac3": ("ac3", ".ac3"), "alac": ("ipod", ".m4a"),
    "ass": ("ass", ".ass"), "dts": ("dts", ".dts"), "eac3": ("eac3", ".eac3"),
    "flac": ("flac", ".flac"), "hdmv_pgs_subtitle": ("sup", ".sup"), "mlp": ("mlp", ".mlp"),
    "mp2": ("mp2", ".mp2"), "mp3": ("mp3", ".mp3"), "opus": ("opus", ".opus"),
    "subrip": ("srt", ".srt"), "truehd": ("truehd", ".thd"), "vorbis": ("ogg", ".ogg"),
    "webvtt": ("webvtt", ".vtt"),
}
_WAV_PCM = frozenset({"pcm", "pcm_s16le", "pcm_s24le", "pcm_s32le", "pcm_u8", "pcm_f32le", "pcm_f64le",
                      "pcm_alaw", "pcm_mulaw"})


def native_track_format(codec: str | None) -> tuple[str, str] | None:
    if codec in _WAV_PCM:
        return "wav", ".wav"
    return _NATIVE_FORMATS.get(codec or "")


class Tag(Contract):
    name: str = Field(pattern=r"^[A-Z][A-Z0-9_]{0,79}$")
    value: str = Field(max_length=16000)

    @field_validator("value")
    @classmethod
    def xml_text(cls, value: str) -> str:
        if any(char not in "\t\n\r" and (ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF
                                               or ord(char) in (0xFFFE, 0xFFFF)) for char in value):
            raise ValueError("Matroska tag values must be valid XML text")
        return value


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


class MetadataTrackEdit(Contract):
    number: int = Field(gt=0)
    name: str | None = Field(default=None, max_length=1000)
    language: str | None = Field(default=None, pattern=r"^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8}){0,7}$")
    default: bool | None = None
    forced: bool | None = None

    @model_validator(mode="after")
    def has_changes(self) -> MetadataTrackEdit:
        if all(value is None for property_name, value in self if property_name != "number"):
            raise ValueError("choose at least one track property to edit")
        if self.name and "\x00" in self.name:
            raise ValueError("track name cannot contain NUL")
        return self


class MetadataEdit(Contract):
    source_path: Path
    tags_mode: Literal["preserve", "merge", "replace", "remove"] = "preserve"
    tracks: tuple[MetadataTrackEdit, ...] = ()

    _absolute_path = field_validator("source_path")(absolute_path)

    @model_validator(mode="after")
    def unique_tracks(self) -> MetadataEdit:
        if len({track.number for track in self.tracks}) != len(self.tracks):
            raise ValueError("duplicate metadata track edit")
        return self


class OutputJob(Contract):
    id: UUID = Field(default_factory=uuid4)
    output_path: Path
    tracks: tuple[TrackChoice, ...]
    title: str | None = None
    tags: tuple[Tag, ...] = ()
    attachments: tuple[ExternalAttachment, ...] = ()
    extract: bool = False
    selection_notes: tuple[str, ...] = ()
    global_tags_xml: str | None = None
    metadata_edit: MetadataEdit | None = None

    @model_serializer(mode="wrap")
    def serialize_job(self, handler):
        fields = handler(self)
        if not self.extract:
            fields.pop("extract", None)
        if not self.selection_notes:
            fields.pop("selection_notes", None)
        if self.global_tags_xml is None:
            fields.pop("global_tags_xml", None)
        if self.metadata_edit is None:
            fields.pop("metadata_edit", None)
        return fields

    _absolute_path = field_validator("output_path")(absolute_path)

    @property
    def required_schema_version(self) -> int:
        if self.metadata_edit:
            return 5
        if self.global_tags_xml or any(track.mux_options for track in self.tracks):
            return 4
        if (self.extract or self.selection_notes or not any(track.kind == StreamKind.VIDEO for track in self.tracks)
                or any(getattr(track, flag) is not None for track in self.tracks for flag in TRACK_FLAGS)):
            return 3
        if any(getattr(track, field) is not None for track in self.tracks for field in ADVANCED_TRACK_FIELDS):
            return 2
        return 1

    @model_validator(mode="after")
    def validate_job(self) -> OutputJob:
        if any(track.title_format is not None for track in self.tracks):
            raise ValueError("output jobs require resolved track names")
        if self.global_tags_xml is not None:
            parse_tags(self.global_tags_xml)
        if len({t.name for t in self.tags}) != len(self.tags):
            raise ValueError("duplicate global tag")
        if self.metadata_edit:
            edit = self.metadata_edit
            if self.tracks or self.extract or self.attachments or self.global_tags_xml:
                raise ValueError("metadata edits cannot contain mux or extraction operations")
            if self.output_path.suffix.lower() != ".mkv":
                raise ValueError("metadata output must end in .mkv")
            if (edit.tags_mode in ("merge", "replace")) != bool(self.tags):
                raise ValueError("global tags are required in merge or replace mode")
            if self.title is not None and ("\x00" in self.title or len(self.title) > 1000):
                raise ValueError("container title is too long or contains NUL")
            if self.title is None and not edit.tracks and edit.tags_mode == "preserve":
                raise ValueError("choose metadata to edit before reviewing outputs")
            return self
        if self.extract:
            if len(self.tracks) != 1 or self.tracks[0].kind not in (StreamKind.AUDIO, StreamKind.SUBTITLE):
                raise ValueError("standalone extraction requires exactly one audio or subtitle track")
            track = self.tracks[0]
            if self.title is not None or self.tags or self.attachments or self.global_tags_xml or track.mux_options or any(
                getattr(track, field) is not None for field in
                ("language", "title", "default", "forced", "commentary", "delay_ms", *TRACK_FLAGS)
            ):
                raise ValueError("standalone files do not support Matroska metadata, attachments, flags or delay")
        elif self.output_path.suffix.lower() != ".mkv":
            raise ValueError("Matroska output must end in .mkv")
        ids = {(t.source_path, t.stream_index) for t in self.tracks}
        if len(ids) != len(self.tracks):
            raise ValueError("duplicate track selection")
        if len({a.name.casefold() for a in self.attachments}) != len(self.attachments):
            raise ValueError("duplicate external attachment name")
        if not any(t.kind != StreamKind.ATTACHMENT for t in self.tracks):
            raise ValueError("an output job requires video, audio or subtitles")
        return self


class MuxPlan(Contract):
    schema_version: Literal[1, 2, 3, 4, 5] = 1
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
            if self.schema_version < job.required_schema_version:
                raise ValueError(f"output options require mux plan schema version {job.required_schema_version}")
            if job.metadata_edit and job.metadata_edit.source_path not in assets:
                raise ValueError("metadata edit must refer to a probed source")
            for choice in job.tracks:
                asset = assets.get(choice.source_path)
                stream = next((s for s in asset.streams if s.index == choice.stream_index), None) if asset else None
                if stream is None or stream.kind != choice.kind:
                    raise ValueError(f"track does not match probed source: {choice.source_path}#{choice.stream_index}")
                if choice.mux_options:
                    codec = choice.audio_codec if choice.action == TrackAction.ENCODE else stream.codec
                    validate_options(choice.kind, choice.mux_options, codec=codec, check_codec=True)
                if job.extract:
                    native = native_track_format(choice.audio_codec if choice.action == TrackAction.ENCODE else stream.codec)
                    if native is None or native[1] != job.output_path.suffix.lower():
                        raise ValueError("standalone output extension must match its approved audio or subtitle codec")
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
