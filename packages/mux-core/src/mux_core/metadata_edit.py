"""Inspect and prepare approved, copy-based Matroska metadata edits."""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import Field, field_serializer

from .discovery import ScanWarning, scan
from .errors import MetadataError
from .matching import EpisodeKey, infer_episode
from .models import Contract, MetadataEdit, MetadataTrackEdit, MuxPlan, OutputJob, SourceSnapshot, StreamKind, Tag
from .muxing import Identification, identify
from .output import render_filename
from .planning import validate_plan_files
from .probing import probe

MATROSKA = {".mkv", ".mka", ".mks"}


class EditableTrack(Contract):
    number: int
    kind: StreamKind
    codec: str
    name: str | None
    language: str | None
    default: bool
    forced: bool


class MetadataSource(Contract):
    source: SourceSnapshot
    episode: EpisodeKey | None = None
    title: str | None
    tracks: tuple[EditableTrack, ...]

    @field_serializer("source")
    def serialize_source(self, source: SourceSnapshot) -> dict[str, str | int]:
        # JavaScript numbers cannot round-trip nanosecond timestamps.
        return {"path": str(source.path), "size": source.size, "mtime_ns": str(source.mtime_ns)}


class MetadataInventory(Contract):
    files: tuple[MetadataSource, ...]
    warnings: tuple[ScanWarning, ...] = ()


class FileMetadataChanges(Contract):
    source: SourceSnapshot
    filename: str = Field(min_length=1, max_length=240)
    title: str | None = None
    tags_mode: Literal["preserve", "merge", "replace", "remove"] = "preserve"
    tags: tuple[Tag, ...] = ()
    tracks: tuple[MetadataTrackEdit, ...] = ()


def _mkvmerge() -> str:
    if executable := shutil.which("mkvmerge"):
        return executable
    raise MetadataError("MKVToolNix mkvmerge is required to inspect Matroska files")


def _matroska(source: SourceSnapshot, executable: str) -> Identification:
    if source.path.suffix.lower() not in MATROSKA:
        raise MetadataError(f"choose a Matroska source: {source.path.name}")
    info = identify(source.path, executable=executable)
    if info.container_type != "Matroska":
        raise MetadataError(f"unsupported Matroska container: {source.path.name}")
    if SourceSnapshot.from_path(source.path) != source:
        raise MetadataError(f"source changed while inspecting: {source.path.name}")
    return info


def inspect_metadata(paths: tuple[Path, ...], *, recursive: bool) -> MetadataInventory:
    inventory = scan(paths, recursive=recursive)
    sources = [source for source in inventory.files if source.path.suffix.lower() in MATROSKA]
    if not sources:
        raise MetadataError("choose at least one Matroska (.mkv, .mka or .mks) file")
    executable = _mkvmerge()
    files = []
    for source in sources:
        info = _matroska(source, executable)
        tracks = tuple(EditableTrack(number=t.properties["number"], kind=t.kind, codec=t.codec,
            name=t.properties.get("track_name"), language=t.properties.get("language_ietf") or t.properties.get("language"),
            default=t.properties.get("default_track", True), forced=t.properties.get("forced_track", False))
            for t in info.tracks if type(t.properties.get("number")) is int and t.properties["number"] > 0)
        files.append(MetadataSource(source=source, title=info.title, tracks=tracks,
                                    episode=infer_episode(source.path.stem).episode))
    return MetadataInventory(files=tuple(files), warnings=inventory.warnings)


def prepare_metadata_plan(changes: tuple[FileMetadataChanges, ...], destination: Path) -> MuxPlan:
    if not shutil.which("mkvpropedit"):
        raise MetadataError("MKVToolNix mkvpropedit is required to edit Matroska metadata")
    if any(change.tags_mode != "preserve" for change in changes) and not shutil.which("mkvextract"):
        raise MetadataError("MKVToolNix mkvextract is required to verify global tag edits")
    executable = _mkvmerge()
    assets = []
    jobs = []
    for change in changes:
        info = _matroska(change.source, executable)
        if {track.number for track in change.tracks} - {track.properties.get("number") for track in info.tracks}:
            raise MetadataError(f"edited track is unavailable: {change.source.path.name}")
        asset = probe(change.source.path)
        if asset.source != change.source:
            raise MetadataError(f"source changed after inspection: {change.source.path.name}")
        assets.append(asset)
        # Treat filenames as literal text even when they contain braces.
        name = render_filename(change.filename.replace("{", "{{").replace("}", "}}"), {})
        jobs.append(OutputJob(output_path=destination / name, tracks=(), title=change.title, tags=change.tags,
                               metadata_edit=MetadataEdit(source_path=change.source.path, tags_mode=change.tags_mode,
                                                          tracks=change.tracks)))
    plan = MuxPlan(schema_version=5, session_id=uuid4(), assets=tuple(assets), jobs=tuple(jobs))
    validate_plan_files(plan)
    return plan
