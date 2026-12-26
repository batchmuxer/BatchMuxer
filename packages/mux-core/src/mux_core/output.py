"""Deterministic, safe output filename rendering and plan materialization."""
from __future__ import annotations

import re
import string
from pathlib import Path
from uuid import uuid5

from .errors import MetadataError, PlanSafetyError
from .inspection import Inspection
from .metadata import MetadataBundle, TitleMetadata
from .models import ExternalAttachment, MuxPlan, OutputJob, SessionKind, Tag, TrackChoice
from .planning import plan_digest, validate_plan_files
from .selection import SelectionPreview

_FIELDS = {"title", "series", "year", "year_suffix", "season", "episode", "episode_label", "episode_title"}
_RESERVED = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", re.I)
_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')


def _clean(value: str) -> str:
    return _INVALID.sub("_", value).strip(" .")


def render_filename(pattern: str, values: dict) -> str:
    if not pattern or len(pattern) > 500 or "/" in pattern or "\\" in pattern:
        raise MetadataError("output pattern must be a filename, not a path")
    try:
        for _, field, spec, conversion in string.Formatter().parse(pattern):
            if field is None:
                continue
            if field not in _FIELDS or field not in values or conversion or (spec and (field not in ("season", "episode", "year") or not re.fullmatch(r"0?[1-4]?d", spec))):
                raise MetadataError("unknown or unsupported output naming token")
        filename = pattern.format_map(values)
    except (ValueError, KeyError, TypeError) as exc:
        raise MetadataError("invalid output filename pattern") from exc
    if not filename.lower().endswith(".mkv"):
        filename += ".mkv"
    if (_INVALID.search(filename) or filename != filename.strip(" .") or _RESERVED.match(filename)
        or filename in (".mkv", "..mkv") or len(filename.encode("utf-8")) > 240):
        raise MetadataError("rendered filename is unsafe, empty or too long")
    return filename


def _tags(metadata: MetadataBundle, episode) -> tuple[Tag, ...]:
    title = metadata.title
    tags = {t.name: t.value for t in title.extra_tags}
    if title.year:
        tags["DATE_RELEASED"] = str(title.year)
    if title.synopsis:
        tags["SUMMARY"] = title.synopsis
    if title.tvmaze_id:
        tags["TVMAZE_ID"] = str(title.tvmaze_id)
    if episode is not None:
        tags["PART_NUMBER"] = str(episode.episode)
        tags["SEASON_NUMBER"] = str(episode.season)
        tags["SERIES_TITLE"] = title.title
        details = next((e for e in metadata.episodes if e.episode == episode), None)
        if details:
            tags["EPISODE_TITLE"] = details.title
            if details.synopsis:
                tags["SUMMARY"] = details.synopsis
            if details.airdate:
                tags["DATE_RELEASED"] = details.airdate
    return tuple(Tag(name=k, value=v) for k, v in sorted(tags.items()))


def materialize_plan(inspection: Inspection, preview: SelectionPreview, *, output_dir: str | Path,
                     metadata: MetadataBundle | None = None, pattern: str | None = None,
                     attachments: tuple[ExternalAttachment, ...] = ()) -> MuxPlan:
    inspection = Inspection.model_validate_json(inspection.model_dump_json())
    preview = SelectionPreview.model_validate_json(preview.model_dump_json())
    if (preview.session_id != inspection.session.id or not preview.ready or inspection.matches.issues
            or inspection.warnings):
        raise PlanSafetyError("a consistent, fully resolved inspection and preview are required")
    groups = {g.episode.sort_key if g.episode else None: g for g in inspection.matches.groups}
    selected = {s.episode.sort_key if s.episode else None: s for s in preview.selections}
    if set(groups) != set(selected):
        raise PlanSafetyError("preview does not cover exactly the matched groups")
    if any(g.primary_path is None for g in groups.values()):
        raise PlanSafetyError("all groups must have resolved primary sources")
    raw_root = Path(output_dir).expanduser().absolute()
    root = raw_root.resolve()
    if raw_root != root:
        raise PlanSafetyError("output directory must be canonical without symlink aliases")
    metadata = metadata or MetadataBundle(title=TitleMetadata(title=inspection.session.name))
    if inspection.session.kind == SessionKind.MOVIE and metadata.episodes:
        raise MetadataError("episode metadata requires a series session")
    if any(e.episode.sort_key not in groups for e in metadata.episodes):
        raise MetadataError("episode metadata refers to a group outside this session")
    jobs = []
    assets = tuple(a for group in inspection.matches.groups for a in group.assets)
    for key, group in groups.items():
        entry = selected[key]
        available = {(a.source.path, s.index): s for a in group.assets for s in a.streams}
        choices = []
        for track in entry.tracks:
            stream = available.get((track.source_path, track.stream_index))
            if stream is None or stream.kind != track.kind or stream.disposition.attached_pic:
                raise PlanSafetyError("selected track does not belong to its matched group")
            data = track.model_dump()
            if track.kind != "attachment":
                for field in ("language", "title"):
                    if data[field] is None:
                        data[field] = getattr(stream, field)
                for field in ("default", "forced"):
                    if data[field] is None:
                        data[field] = getattr(stream.disposition, field)
            choices.append(TrackChoice.model_validate(data))
        details = next((e for e in metadata.episodes if e.episode == group.episode), None)
        title = metadata.title.title
        values = {"title": _clean(title), "series": _clean(title), "year": metadata.title.year or "",
                  "year_suffix": f" ({metadata.title.year})" if metadata.title.year else ""}
        if group.episode:
            values.update(season=group.episode.season, episode=group.episode.episode,
                          episode_label=group.episode.label, episode_title=_clean(details.title) if details else group.episode.label)
        filename = render_filename(pattern or ("{series} - {episode_label}" if group.episode else "{title}{year_suffix}"), values)
        job_title = f"{title} - {group.episode.label}" if group.episode else title
        if details:
            job_title += f" - {details.title}"
        job = OutputJob(id=uuid5(inspection.session.id, group.label + ":" + filename),
                        output_path=root / filename, tracks=tuple(choices), title=job_title,
                        tags=_tags(metadata, group.episode), attachments=attachments)
        jobs.append(job)
    first = MuxPlan(id=inspection.session.id, session_id=inspection.session.id, assets=assets, jobs=tuple(jobs))
    plan = MuxPlan(id=uuid5(inspection.session.id, plan_digest(first)), session_id=first.session_id,
                   assets=first.assets, jobs=first.jobs)
    validate_plan_files(plan)
    return plan
