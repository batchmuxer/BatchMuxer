"""Persistent acquisition request and result contracts for the shared scheduler."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, TypeAdapter, field_validator

from .acquisition import AcquisitionLimits, AcquisitionResult, ArchiveBackend, AriaOptions, DownloadSource, URLBackend
from .models import Contract, SourceSnapshot, absolute_path


class ArchiveJobSpec(Contract):
    kind: Literal["archive"]
    archive: SourceSnapshot
    volumes: tuple[SourceSnapshot, ...] = Field(default=(), max_length=99)
    password_required: bool = False
    workspace: Path
    backend: ArchiveBackend = "auto"
    limits: AcquisitionLimits = Field(default_factory=AcquisitionLimits)

    _workspace = field_validator("workspace")(absolute_path)


class URLJobSpec(Contract):
    kind: Literal["url"]
    url: str = Field(min_length=1, max_length=16000)
    filename: str = Field(min_length=1, max_length=240)
    workspace: Path
    backend: URLBackend = "auto"
    extract: bool = False
    parts: tuple[DownloadSource, ...] = Field(default=(), max_length=99)
    options: AriaOptions | None = None
    password_required: bool = False
    allow_network: bool = False
    limits: AcquisitionLimits = Field(default_factory=AcquisitionLimits)

    _workspace = field_validator("workspace")(absolute_path)


AcquisitionSpec = Annotated[ArchiveJobSpec | URLJobSpec, Field(discriminator="kind")]
ACQUISITION_SPEC = TypeAdapter(AcquisitionSpec)


class AcquisitionJob(Contract):
    id: UUID
    kind: Literal["archive", "url"]
    label: str
    workspace: Path
    state: Literal["queued", "running", "succeeded", "failed", "cancelled"]
    stage: str
    completed_bytes: int = Field(ge=0)
    total_bytes: int | None = Field(default=None, ge=0)
    bytes_per_second: int | None = Field(default=None, ge=0)
    cancel_requested: bool = False
    result: AcquisitionResult | None = None
    download: AcquisitionResult | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime
