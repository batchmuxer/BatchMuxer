"""Deterministic, safe output filename rendering and plan materialization."""
from __future__ import annotations

import os
import re
import string
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Literal
from uuid import uuid5

from pydantic import Field

from .errors import MetadataError, PlanSafetyError
from .inspection import Inspection
from .matching import EpisodeKey, blocking_issues
from .metadata import EditableTags, EpisodeMetadata, MetadataBundle, TitleMetadata
from .models import (TRACK_FLAGS, Contract, ExternalAttachment, MediaAsset, MuxPlan,
                     OutputJob, SessionKind, Tag, TrackChoice, native_track_format)
from .track_options import validate_options
from .planning import plan_digest, validate_plan_files
from .selection import SelectionPreview

_NUMBER_FIELDS = {"season", "episode", "season_number", "episode_number", "year"}
_FIELDS = _NUMBER_FIELDS | {"title", "series", "year_suffix", "episode_label", "episode_title", "release_date",
                           "resolution", "videoCodec", "audioCodec", "rating", "track_title", "track_language", "track_codec"}
_ALIASES = {"show": "series", "epsode_title": "episode_title", "episeode_number": "episode_number"}
_RESERVED = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", re.I)
_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')


def _clean(value: str) -> str:
    return _INVALID.sub("_", value).strip(" .")


class OutputNaming(Contract):
    directory_pattern: str | None = Field(default=None, min_length=1, max_length=500)
    separator: Literal[".", "_", "-", " "] | None = None
    mode: Literal["matroska", "standalone"] = "matroska"
    standalone_tracks: Literal["both", "audio", "subtitle"] = "both"


class OutputPreview(Contract):
    episode: EpisodeKey | None
    title: str | None
    path: Path
    tags: tuple[Tag, ...] = ()
    global_xml: bool = False
    issues: tuple[str, ...] = ()


def _render_fields(pattern: str, values: dict[str, str | int]) -> str:
    resolved = dict(values)
    for alias, field in _ALIASES.items():
        if field in values:
            resolved[alias] = values[field]
    try:
        for _, field, spec, conversion in string.Formatter().parse(pattern):
            if field is None:
                continue
            canonical = _ALIASES.get(field, field)
            if canonical not in _FIELDS or field not in resolved or conversion or (spec and (
                canonical not in _NUMBER_FIELDS or not re.fullmatch(r"(?:d|0?[1-4]d?)", spec)
            )):
                raise MetadataError(f"unknown or unsupported formatting token {{{field}}}")
        return pattern.format_map(resolved)
    except (ValueError, KeyError, TypeError) as exc:
        raise MetadataError("invalid format or missing value for a token") from exc


def _render_component(pattern: str, values: dict[str, str | int], *, filename: bool) -> str:
    if not pattern or len(pattern) > 500 or "/" in pattern or "\\" in pattern:
        raise MetadataError("output template component must be a single name")
    component = _render_fields(pattern, values)
    if filename and not component.lower().endswith(".mkv"):
        component += ".mkv"
    if (not component or _INVALID.search(component) or component != component.strip(" .") or _RESERVED.match(component)
            or (filename and component.lower() == ".mkv") or len(component.encode("utf-8")) > 240):
        raise MetadataError("rendered output name is unsafe, empty or too long")
    return component


def render_filename(pattern: str, values: dict) -> str:
    return _render_component(pattern, values, filename=True)


def _metadata_value(value: str, scope: EditableTags, values: dict[str, str | int]) -> str:
    return _render_fields(value, values) if scope.format_tokens else value


def _formatted_title(pattern: str, values: dict[str, str | int], label: str) -> str:
    rendered = _render_fields(pattern, values)
    if len(rendered) > 500 or "\x00" in rendered:
        raise MetadataError(f"formatted {label} must be at most 500 characters and contain no NUL")
    return rendered


def _container_metadata(metadata: MetadataBundle, episode: EpisodeKey | None, details: EpisodeMetadata | None,
                        values: dict[str, str | int]) -> tuple[str, tuple[Tag, ...], str | None]:
    title = metadata.title
    embedded_title = "" if episode is not None else title.title
    tags = {}
    if episode is None:
        if title.year:
            tags["DATE_RELEASED"] = str(title.year)
        if title.synopsis:
            tags["SUMMARY"] = title.synopsis
        if title.tvmaze_id:
            tags["TVMAZE_ID"] = str(title.tvmaze_id)
    for scope in (title, details):
        if scope is None:
            continue
        if scope.container_title is not None:
            embedded_title = _metadata_value(scope.container_title, scope, values)
        for name in scope.remove_tags:
            tags.pop(name, None)
        tags.update((tag.name, _metadata_value(tag.value, scope, values)) for tag in scope.extra_tags)
    if len(embedded_title) > 500 or "\x00" in embedded_title:
        raise MetadataError("formatted container title must be at most 500 characters and contain no NUL")
    xml = details.global_tags_xml if details and details.global_tags_xml is not None else title.global_tags_xml
    return embedded_title, tuple(Tag(name=key, value=value) for key, value in tags.items()), xml or None


def _resolve_outputs(inspection: Inspection, preview: SelectionPreview, *, output_dir: str | Path,
                     metadata: MetadataBundle | None, pattern: str | None, naming: OutputNaming | None,
                     attachments: tuple[ExternalAttachment, ...]) -> tuple[tuple[MediaAsset, ...], list[tuple[EpisodeKey | None, OutputJob]]]:
    inspection = Inspection.model_validate_json(inspection.model_dump_json())
    preview = SelectionPreview.model_validate_json(preview.model_dump_json())
    if (preview.session_id != inspection.session.id or not preview.ready or blocking_issues(inspection.matches.issues)
            or inspection.warnings):
        raise PlanSafetyError("a consistent, fully resolved inspection and preview are required")
    groups = {g.episode.sort_key if g.episode else None: g for g in inspection.matches.groups}
    selected = {s.episode.sort_key if s.episode else None: s for s in preview.selections}
    if set(groups) != set(selected):
        raise PlanSafetyError("preview does not cover exactly the matched groups")
    raw_root = Path(output_dir).expanduser().absolute()
    root = raw_root.resolve()
    if raw_root != root:
        raise PlanSafetyError("output directory must be canonical without symlink aliases")
    metadata = metadata or MetadataBundle(title=TitleMetadata(title=inspection.session.name))
    if inspection.session.kind == SessionKind.MOVIE and metadata.episodes:
        raise MetadataError("episode metadata requires a series session")
    if any(e.episode.sort_key not in groups for e in metadata.episodes):
        raise MetadataError("episode metadata refers to a group outside this session")
    extract = naming is not None and naming.mode == "standalone"
    standalone_kinds = {"audio", "subtitle"}
    if extract and naming.standalone_tracks != "both":
        standalone_kinds = {naming.standalone_tracks}
    jobs = []
    episode_metadata = {entry.episode.sort_key: entry for entry in metadata.episodes}
    assets = tuple(a for group in inspection.matches.groups for a in group.assets)
    for key, group in groups.items():
        entry = selected[key]
        available = {(a.source.path, s.index): s for a in group.assets for s in a.streams}
        choices = []
        track_formats = {}
        for track in entry.tracks:
            stream = available.get((track.source_path, track.stream_index))
            if stream is None or stream.kind != track.kind or stream.disposition.attached_pic:
                raise PlanSafetyError("selected track does not belong to its matched group")
            data = track.model_dump()
            data.pop("title_format", None)
            if extract:
                if track.kind not in standalone_kinds:
                    continue
                if track.mux_options:
                    raise MetadataError(f"{group.label}: these track controls require Matroska output")
                if track.delay_ms not in (None, 0):
                    raise MetadataError(f"{group.label}: synchronization delay requires Matroska output")
                for field in ("language", "title", "default", "forced", "commentary", "delay_ms", *TRACK_FLAGS):
                    data.pop(field, None)
            elif track.kind != "attachment":
                if track.title_format is not None:
                    track_formats[len(choices)] = track.title_format
                for field in ("language", "title"):
                    if data[field] is None:
                        data[field] = getattr(stream, field)
                for field in ("default", "forced"):
                    if data[field] is None:
                        data[field] = getattr(stream.disposition, field)
            if track.mux_options:
                codec = track.audio_codec or stream.codec
                try:
                    validate_options(track.kind, track.mux_options, codec=codec, check_codec=True)
                except ValueError as exc:
                    raise MetadataError(f"{group.label}: {exc}") from exc
            choices.append(TrackChoice.model_validate(data))
        fourcc_by_source: dict[Path, set[str | None]] = {}
        for choice in choices:
            if choice.kind == "video":
                fourcc_by_source.setdefault(choice.source_path, set()).add(choice.mux_options.get("fourcc"))
        if any(len(values) > 1 for values in fourcc_by_source.values()):
            raise MetadataError(f"{group.label}: all selected video tracks from one input must share a FourCC override")
        if extract and not choices:
            kinds = " or ".join(sorted(standalone_kinds))
            raise MetadataError(f"{group.label}: select at least one {kinds} track for standalone output")
        details = episode_metadata.get(key) if key is not None else None
        title = metadata.title.title
        values: dict[str, str | int] = {
            "title": title, "series": title, "year": metadata.title.year or "",
            "year_suffix": f" ({metadata.title.year})" if metadata.title.year else "",
            "release_date": details.airdate if details and details.airdate else "",
            "rating": f"{details.rating:g}" if details and details.rating is not None else "",
            "resolution": "", "videoCodec": "", "audioCodec": "",
        }
        if group.episode:
            values.update(season=group.episode.season, season_number=group.episode.season,
                          episode=group.episode.episode, episode_number=group.episode.episode,
                          episode_label=group.episode.label, episode_title=(details.title if details else None) or group.episode.label)
        video = next((choice for choice in choices if choice.kind == "video"), None)
        audio = next((choice for choice in choices if choice.kind == "audio"), None)
        if video:
            stream = available[video.source_path, video.stream_index]
            values["resolution"] = f"{stream.width}x{stream.height}" if stream.width and stream.height else ""
            values["videoCodec"] = _clean(stream.codec or "")
        if audio:
            values["audioCodec"] = audio.audio_codec or available[audio.source_path, audio.stream_index].codec or ""
        if group.episode and metadata.reference_title_format:
            values["episode_title"] = _formatted_title(metadata.reference_title_format, values, "episode reference title")
        for index, template in track_formats.items():
            choice = choices[index]
            stream = available[choice.source_path, choice.stream_index]
            track_values = {**values, "track_title": stream.title or "", "track_language": choice.language or "",
                            "track_codec": choice.audio_codec or stream.codec or ""}
            choices[index] = choice.model_copy(update={"title": _formatted_title(template, track_values, "track name")})
        # Naming sanitizes token values. Explicit MKV metadata uses the original text.
        filename_values = {key: _clean(value) if isinstance(value, str) and key != "year_suffix" else value
                           for key, value in values.items()}
        if naming and naming.separator:
            for field in ("title", "series", "episode_title"):
                if field in filename_values:
                    filename_values[field] = re.sub(r"\s+", naming.separator, str(filename_values[field]))
        directory = ()
        if naming and naming.directory_pattern:
            parts = naming.directory_pattern.split("/")
            if len(parts) > 16:
                raise MetadataError("output directory template has too many components")
            directory = tuple(_render_component(part, filename_values, filename=False) for part in parts)
        default_pattern = "{series} - {episode_label}" if group.episode else "{title}{year_suffix}"
        filename = render_filename(pattern or default_pattern, filename_values)
        if extract:
            for index, choice in enumerate(choices, 1):
                stream = available[choice.source_path, choice.stream_index]
                codec = choice.audio_codec or stream.codec
                native = native_track_format(codec)
                if native is None:
                    raise MetadataError(f"{group.label}: {codec or 'unknown codec'} has no supported standalone format; choose Matroska")
                suffix = f" - {index:02d} {choice.kind}{native[1]}"
                stem = filename[:-4]
                while len((stem + suffix).encode("utf-8")) > 240:
                    stem = stem[:-1]
                track_name = stem.rstrip(" .") + suffix
                relative = "/".join((*directory, track_name))
                jobs.append((group.episode, OutputJob(id=uuid5(inspection.session.id, group.label + ":" + relative),
                    output_path=root.joinpath(*directory, track_name), tracks=(choice,), extract=True, selection_notes=entry.notes)))
            continue
        job_title, tags, xml = _container_metadata(metadata, group.episode, details, values)
        relative = "/".join((*directory, filename))
        job = OutputJob(id=uuid5(inspection.session.id, group.label + ":" + relative),
                        output_path=root.joinpath(*directory, filename), tracks=tuple(choices), title=job_title,
                        tags=tags, attachments=attachments, selection_notes=entry.notes, global_tags_xml=xml)
        jobs.append((group.episode, job))
    return assets, jobs


def _output_previews(jobs: list[tuple[EpisodeKey | None, OutputJob]]) -> tuple[OutputPreview, ...]:
    keys = [unicodedata.normalize("NFC", str(job.output_path)).casefold() for _, job in jobs]
    collisions = {key for key, count in Counter(keys).items() if count > 1}
    previews = []
    for key, (episode, job) in zip(keys, jobs, strict=True):
        path = job.output_path
        issues = []
        if key in collisions:
            issues.append("another job resolves to the same portable output path")
        if os.path.lexists(path):
            issues.append("output already exists")
        if path.resolve() != path:
            issues.append("output path contains a symlink alias")
        if any(parent.exists() and not parent.is_dir() for parent in path.parents):
            issues.append("an output parent path is not a directory")
        previews.append(OutputPreview(episode=episode, title=job.title, path=path, tags=job.tags, global_xml=bool(job.global_tags_xml), issues=tuple(issues)))
    return tuple(previews)


def preview_outputs(inspection: Inspection, preview: SelectionPreview, *, output_dir: str | Path,
                    metadata: MetadataBundle | None = None, pattern: str | None = None,
                    naming: OutputNaming | None = None, attachments: tuple[ExternalAttachment, ...] = ()) -> tuple[OutputPreview, ...]:
    _, jobs = _resolve_outputs(inspection, preview, output_dir=output_dir, metadata=metadata, pattern=pattern,
                               naming=naming, attachments=attachments)
    return _output_previews(jobs)


def materialize_plan(inspection: Inspection, preview: SelectionPreview, *, output_dir: str | Path,
                     metadata: MetadataBundle | None = None, pattern: str | None = None,
                     naming: OutputNaming | None = None, attachments: tuple[ExternalAttachment, ...] = ()) -> MuxPlan:
    assets, resolved = _resolve_outputs(inspection, preview, output_dir=output_dir, metadata=metadata, pattern=pattern,
                                       naming=naming, attachments=attachments)
    for row in _output_previews(resolved):
        if row.issues:
            raise PlanSafetyError(f"{row.path}: {', '.join(row.issues)}")
    jobs = tuple(job for _, job in resolved)
    version = max(job.required_schema_version for job in jobs)
    first = MuxPlan(schema_version=version, id=inspection.session.id, session_id=inspection.session.id, assets=assets, jobs=jobs)
    plan = MuxPlan(schema_version=version, id=uuid5(inspection.session.id, plan_digest(first)), session_id=first.session_id,
                   assets=first.assets, jobs=first.jobs)
    validate_plan_files(plan)
    return plan
