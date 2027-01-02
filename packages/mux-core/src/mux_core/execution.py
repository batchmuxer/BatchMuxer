"""Approved, cancellable audio encoding and MKVMerge execution."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from pydantic import Field

from .artifacts import write_new_json
from .encoding import audio_command, copy_track_command
from .errors import BatchMuxerError, ExecutionCancelled, ExecutionError
from .models import Contract, MediaAsset, MuxPlan, OutputJob, PlanApproval, SourceSnapshot, StreamKind, TrackAction, native_track_format
from .muxing import AmbiguousTrackIdentity, Identification, MuxTrack, build_mux_command, identify, global_tag_values, read_tag_tree, translate_stream, verify_global_xml
from .planning import require_approved_plan
from .probing import probe
from .validation import mismatched_tag, validate_output
from .tag_xml import parse_tags


class Progress(Contract):
    stage: str
    percent: int = Field(ge=0, le=100)
    message: str


class JobResult(Contract):
    run_id: UUID
    plan_id: UUID
    job_id: UUID
    state: Literal["succeeded", "failed", "cancelled"]
    output_path: Path
    artifact_dir: Path
    started_at: datetime
    finished_at: datetime
    size_bytes: int | None = None
    warning: str | None = None
    error: str | None = None


def _check(cancel: threading.Event, deadline: float) -> float:
    if cancel.is_set():
        raise ExecutionCancelled("job cancelled before publication")
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise ExecutionError("job execution timed out")
    return remaining


_MKVMERGE_PROGRESS = re.compile(rb"(?:#GUI#progress |Progress: )(\d{1,3})%")


def _mkvmerge_percent(line: bytes) -> int | None:
    match = _MKVMERGE_PROGRESS.fullmatch(line)
    return min(100, int(match[1])) if match else None


def _ffmpeg_percent(line: bytes, duration: float) -> int | None:
    if duration <= 0:
        return None
    key, _, value = line.partition(b"=")
    if key != b"out_time_us" or not value.isdigit() or len(value) > 18:
        return None
    return min(100, int(100 * int(value) / (duration * 1_000_000)))


def _process(args: list[str], log: Path, *, cancel: threading.Event, deadline: float,
             allowed: tuple[int, ...] = (0,), parse_percent: Callable[[bytes], int | None] | None = None,
             on_percent: Callable[[int], None] | None = None) -> int:
    with log.open("ab") as f, (log.open("rb") if parse_percent and on_percent else nullcontext()) as reader:
        pending = b""
        latest = 0
        if reader is not None:
            reader.seek(0, os.SEEK_END)

        def sample_progress() -> None:
            nonlocal pending, latest
            if reader is None or parse_percent is None or on_percent is None:
                return
            data = reader.read(65536)
            if not data:
                return
            lines = (pending + data).split(b"\n")
            pending = lines.pop()[-8192:]
            value = max((parse_percent(line.rstrip(b"\r")) or 0 for line in lines), default=0)
            if value > latest:
                latest = value
                on_percent(value)

        with subprocess.Popen(args, shell=False, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT) as proc:
            try:
                while proc.poll() is None:
                    _check(cancel, deadline)
                    sample_progress()
                    cancel.wait(0.25)
                sample_progress()
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
            if proc.returncode not in allowed:
                raise ExecutionError(f"{Path(args[0]).name} failed (exit {proc.returncode}); inspect {log.name}")
            return proc.returncode


def _tags_xml(job: OutputJob, target: Path, *, existing: ET.Element | None = None) -> Path | None:
    if not job.tags and not job.global_tags_xml:
        return None
    root = existing if existing is not None else (parse_tags(job.global_tags_xml) if job.global_tags_xml else ET.Element("Tags"))
    if job.tags:
        tag = ET.Element("Tag")
        root.insert(0, tag)
        ET.SubElement(tag, "Targets")
        for item in job.tags:
            simple = ET.SubElement(tag, "Simple")
            ET.SubElement(simple, "Name").text = item.name
            ET.SubElement(simple, "String").text = item.value
    ET.ElementTree(root).write(target, encoding="utf-8", xml_declaration=True)
    return target


def _source_matches(approved: MediaAsset, probed: MediaAsset, version: int) -> bool:
    if len(approved.streams) != len(probed.streams):
        return False
    streams = []
    for expected, actual in zip(approved.streams, probed.streams, strict=True):
        # Older approved descriptors predate FFprobe's comment and original flags.
        legacy = {}
        if version == 1:
            legacy["commentary"] = expected.disposition.commentary
        if version < 3 and "original" not in expected.disposition.model_fields_set:
            legacy["original"] = expected.disposition.original
        disposition = actual.disposition.model_copy(update=legacy)
        streams.append(actual.model_copy(update={"disposition": disposition}))
    return approved == probed.model_copy(update={"streams": tuple(streams)})


def _edit_metadata(job: OutputJob, asset: MediaAsset, output: Path, *, mkvmerge: str,
                   log: Path, cancel: threading.Event, deadline: float,
                   progress: Callable[[str, int, str], None]) -> None:
    edit = job.metadata_edit
    assert edit is not None
    executable = shutil.which("mkvpropedit")
    extractor = shutil.which("mkvextract") if edit.tags_mode != "preserve" else None
    if not executable or (edit.tags_mode != "preserve" and not extractor):
        raise ExecutionError("MKVToolNix mkvpropedit and mkvextract are required for the selected metadata changes")

    def inspect(path: Path) -> Identification:
        return identify(path, executable=mkvmerge, timeout=min(30, _check(cancel, deadline)))

    before = inspect(asset.source.path)
    if before.container_type != "Matroska" or not {track.number for track in edit.tracks}.issubset(
        track.properties.get("number") for track in before.tracks
    ):
        raise ExecutionError("the source must be Matroska and contain all edited tracks")
    progress("copy_source", 5, "Copying source into the output workspace")
    copied = 0
    percent = 5
    with asset.source.path.open("rb") as source, output.open("xb") as target:
        while block := source.read(1024 * 1024):
            _check(cancel, deadline)
            copied += len(block)
            if copied > asset.source.size:
                raise ExecutionError("source size changed during metadata copy")
            target.write(block)
            updated = 5 + 70 * copied // max(1, asset.source.size)
            if updated != percent:
                progress("copy_source", updated, "Copying source into the output workspace")
                percent = updated
    if copied != asset.source.size or SourceSnapshot.from_path(asset.source.path) != asset.source:
        raise ExecutionError("source changed during metadata copy")

    args = [executable, str(output), "--normalize-language-ietf", "off"]
    if job.title is not None:
        args += ["--edit", "info", "--set", f"title={job.title}"] if job.title else ["--edit", "info", "--delete", "title"]
    for track in edit.tracks:
        args += ["--edit", f"track:@{track.number}"]
        if track.name is not None:
            args += ["--set", f"name={track.name}"] if track.name else ["--delete", "name"]
        if track.language is not None:
            args += ["--set", f"language-ietf={track.language}"]
        for name, flag in (("default", track.default), ("forced", track.forced)):
            if flag is not None:
                args += ["--set", f"flag-{name}={int(flag)}"]
    if edit.tags_mode != "preserve":
        retained = None
        if edit.tags_mode == "merge":
            assert extractor is not None
            original = read_tag_tree(output, executable=extractor, timeout=min(30, _check(cancel, deadline)))
            retained = ET.Element("Tags")
            edited_names = {tag.name for tag in job.tags}
            for tag in original.findall("Tag"):
                if any(target.tag.endswith("UID") and target.text != "0" for target in tag.findall("Targets/*")):
                    continue
                for item in tag.findall("Simple"):
                    if item.findtext("Name") in edited_names:
                        tag.remove(item)
                if tag.findall("Simple"):
                    retained.append(tag)
        xml = _tags_xml(job, output.with_name("metadata-tags.xml"), existing=retained)
        args += ["--tags", f"global:{xml or ''}"]
    progress("edit_metadata", 80, "Applying metadata with MKVPropEdit")
    _process(args, log, cancel=cancel, deadline=deadline)
    progress("validate", 92, "Validating edited container and track metadata")
    after = inspect(output)

    def track_identity(info: Identification):
        return [(t.id, t.kind, t.codec_id, t.properties.get("uid"), t.properties.get("number")) for t in info.tracks]

    if track_identity(before) != track_identity(after) or before.attachments != after.attachments:
        raise ExecutionError("metadata edit changed the track or attachment inventory")
    if job.title is not None and (after.title or "") != job.title:
        raise ExecutionError("container title did not match the approved value")
    by_number = {track.properties.get("number"): track.properties for track in after.tracks}
    for track in edit.tracks:
        props = by_number[track.number]
        if ((track.name is not None and (props.get("track_name") or "") != track.name)
            or (track.language is not None and (props.get("language_ietf") or "").lower() != track.language.lower())
            or (track.default is not None and props.get("default_track", True) != track.default)
            or (track.forced is not None and props.get("forced_track", False) != track.forced)):
            raise ExecutionError(f"edited metadata did not match the approved values for track {track.number}")
    if extractor:
        tree = read_tag_tree(output, executable=extractor, timeout=min(30, _check(cancel, deadline)))
        actual = global_tag_values(tree, job.tags)
        if edit.tags_mode == "merge":
            assert xml is not None
            verify_global_xml(ET.parse(xml).getroot(), tree)
            actual = {tag.name: actual.get(tag.name) for tag in job.tags}
        if actual != {tag.name: tag.value for tag in job.tags}:
            raise ExecutionError("global tags did not match the approved values")


def execute_job(plan: MuxPlan, approval: PlanApproval | None, job_id: UUID, *,
                artifact_root: str | Path, cancel: threading.Event | None = None,
                on_progress: Callable[[Progress], None] | None = None, timeout: float = 7200,
                run_id: UUID | None = None, ffmpeg: str | None = None, mkvmerge: str | None = None) -> JobResult:
    # No directories, subprocesses or outputs are touched before checking approval.
    require_approved_plan(plan, approval, job_id=job_id)
    plan = MuxPlan.model_validate_json(plan.model_dump_json())
    job = next(j for j in plan.jobs if j.id == job_id)
    cancel = cancel or threading.Event()
    callback = on_progress or (lambda _: None)
    deadline = time.monotonic() + timeout
    run_id = run_id or uuid4()
    start = datetime.now(UTC)
    root = Path(artifact_root).expanduser().absolute()
    root.mkdir(parents=True, exist_ok=True)
    if root.resolve() != root:
        raise ExecutionError("artifact root must not be a symlink alias")
    artifacts = root / str(run_id)
    artifacts.mkdir(mode=0o700, exist_ok=False)
    temp: Path | None = None
    log = artifacts / "execution.log"
    warning = None
    size = None
    error = None
    state = "failed"

    latest = 0

    def progress(stage: str, percent: int, message: str) -> None:
        nonlocal latest
        current = max(latest, percent)
        latest = current
        callback(Progress(stage=stage, percent=current, message=message))

    def run_stage(args: list[str], stage: str, start: int, end: int, message: str,
                  *, duration: float | None = None, allowed: tuple[int, ...] = (0,)) -> int:
        progress(stage, start, message)
        parser = None
        if stage == "mux":
            args[1:1] = ["--gui-mode"]
            parser = _mkvmerge_percent
        elif duration is not None and duration > 0:
            args[1:1] = ["-nostats", "-stats_period", "0.25", "-progress", "pipe:1"]

            def parser(line: bytes) -> int | None:
                return _ffmpeg_percent(line, duration)

        def update(percent: int) -> None:
            value = start + (end - start) * percent // 100
            if value > latest:
                progress(stage, value, message)

        return _process(args, log, cancel=cancel, deadline=deadline, allowed=allowed,
                        parse_percent=parser, on_percent=update)

    try:
        _check(cancel, deadline)
        executable = mkvmerge or shutil.which("mkvmerge")
        if not job.extract and not executable:
            raise ExecutionError("mkvmerge not found on PATH; install MKVToolNix")
        encoder = ffmpeg or shutil.which("ffmpeg")
        if (job.extract or any(t.action == TrackAction.ENCODE for t in job.tracks)) and not encoder:
            raise ExecutionError("ffmpeg not found on PATH")
        job.output_path.parent.mkdir(parents=True, exist_ok=True)
        require_approved_plan(plan, approval, job_id=job_id)
        temp = Path(tempfile.mkdtemp(prefix=".batchmuxer-", dir=job.output_path.parent))
        assets = {a.source.path: a for a in plan.assets}
        # Fresh probe confirms that the approved stream descriptors still match real inputs.
        used = {t.source_path for t in job.tracks}
        for path in used:
            progress("identify", 5, f"Inspecting {path.name}")
            current = probe(path, timeout=min(30, _check(cancel, deadline)))
            if not _source_matches(assets[path], current, plan.schema_version):
                raise ExecutionError(f"probed source differs from approved descriptors: {path.name}")
        if job.metadata_edit:
            assert executable is not None
            output = temp / "output.mkv"
            _edit_metadata(job, assets[job.metadata_edit.source_path], output, mkvmerge=executable,
                           log=log, cancel=cancel, deadline=deadline, progress=progress)
        elif job.extract:
            assert encoder is not None
            choice = job.tracks[0]
            stream = next(s for s in assets[choice.source_path].streams if s.index == choice.stream_index)
            native = native_track_format(choice.audio_codec or stream.codec)
            assert native is not None
            muxer, suffix = native
            output = temp / ("output" + suffix)
            args = (audio_command(encoder, choice, output, muxer=muxer) if choice.action == TrackAction.ENCODE
                    else copy_track_command(encoder, choice, output, muxer=muxer))
            run_stage(args, "extract", 10, 90, f"Writing standalone {choice.kind.value} stream {choice.stream_index}",
                      duration=assets[choice.source_path].duration_seconds)
        else:
            assert executable is not None
            ids = {}
            mux_tracks = []
            for index, choice in enumerate(job.tracks):
                _check(cancel, deadline)
                path = choice.source_path
                asset = assets[path]
                stream_index = choice.stream_index
                start_percent = 10 + 47 * index // len(job.tracks)
                end_percent = 10 + 47 * (index + 1) // len(job.tracks)
                if choice.action == TrackAction.ENCODE:
                    assert encoder is not None
                    path = temp / f"audio-{index}.mka"
                    run_stage(audio_command(encoder, choice, path), "encode", start_percent, end_percent,
                              f"Encoding audio track {stream_index}", duration=asset.duration_seconds)
                    asset = probe(path, timeout=min(30, _check(cancel, deadline)))
                    audio = [s for s in asset.streams if s.kind == StreamKind.AUDIO]
                    if len(audio) != 1 or len(asset.streams) != 1:
                        raise ExecutionError("audio intermediate contains unexpected streams")
                    stream_index = audio[0].index
                if path not in ids:
                    ids[path] = identify(path, executable=executable, timeout=min(30, _check(cancel, deadline)))
                try:
                    mkv_id = translate_stream(asset, stream_index, ids[path])
                    if any(track.path == path and track.mkv_id == mkv_id and track.choice.kind == choice.kind for track in mux_tracks):
                        raise AmbiguousTrackIdentity("multiple selected streams map to the same MKVMerge track")
                except AmbiguousTrackIdentity:
                    if (not encoder or choice.kind == StreamKind.ATTACHMENT or choice.action != TrackAction.COPY
                            or "keep_track_tags" in choice.mux_options):
                        raise
                    path = temp / f"track-{index}.mkv"
                    args = copy_track_command(encoder, choice, path, muxer="matroska", keep_track_metadata=True)
                    run_stage(args, "isolate", start_percent, end_percent,
                              f"Isolating stream {stream_index} by FFprobe index", duration=asset.duration_seconds)
                    isolated = probe(path, timeout=min(30, _check(cancel, deadline)))
                    source = next(s for s in asset.streams if s.index == stream_index)
                    if len(isolated.streams) != 1 or (isolated.streams[0].kind, isolated.streams[0].codec) != (source.kind, source.codec):
                        raise ExecutionError("isolated track differs from approved stream kind or codec")
                    info = identify(path, executable=executable, timeout=min(30, _check(cancel, deadline)))
                    mkv_id = translate_stream(isolated, isolated.streams[0].index, info)
                track_tags_path = timestamps_path = None
                if "track_tags" in choice.mux_options:
                    track_tags_path = temp / f"track-{index}-tags.xml"
                    doc = parse_tags(choice.mux_options["track_tags"], for_track=True)
                    ET.ElementTree(doc).write(track_tags_path, encoding="utf-8", xml_declaration=True)
                if "timestamps" in choice.mux_options:
                    timestamps_path = temp / f"track-{index}-timestamps.txt"
                    timestamps_path.write_text(choice.mux_options["timestamps"], encoding="utf-8")
                mux_tracks.append(MuxTrack(path, mkv_id, choice, track_tags_path, timestamps_path))
            output = temp / "output.mkv"
            tags = _tags_xml(job, temp / "tags.xml")
            args = build_mux_command(executable, job, tuple(mux_tracks), output, tags)
            exit_code = run_stage(args, "mux", 58, 90, "Assembling Matroska with MKVMerge", allowed=(0, 1))
            if exit_code == 1:
                warning = "MKVMerge reported warnings; temporary output passed validation"
        if not job.metadata_edit:
            progress("validate", 92, "Validating temporary output")
        if not output.is_file() or output.is_symlink():
            raise ExecutionError("muxer did not produce a regular output file")
        if not job.metadata_edit:
            size = _validate_mux_output(plan, job, output, executable, cancel, deadline)
        else:
            size = output.stat().st_size
        require_approved_plan(plan, approval, job_id=job_id)
        _check(cancel, deadline)
        progress("publish", 97, "Publishing without replacement")
        _check(cancel, deadline)
        # Same filesystem, no replacement. No unsafe rename fallback.
        os.link(output, job.output_path)
        state = "succeeded"
        try:
            progress("complete", 100, "Output published")
        except Exception:
            pass
    except ExecutionCancelled as exc:
        state, error = "cancelled", str(exc)
    except (BatchMuxerError, OSError, ValueError, RuntimeError) as exc:
        state, error = "failed", str(exc)
    finally:
        if temp is not None:
            shutil.rmtree(temp, ignore_errors=True)
    report = JobResult(run_id=run_id, plan_id=plan.id, job_id=job.id, state=state, output_path=job.output_path,
                       artifact_dir=artifacts, started_at=start, finished_at=datetime.now(UTC),
                       size_bytes=size if state == "succeeded" else None, warning=warning, error=error)
    write_new_json(artifacts / "result.json", report)
    return report


def _validate_mux_output(plan: MuxPlan, job: OutputJob, output: Path, executable: str | None,
                         cancel: threading.Event, deadline: float) -> int:
    result = probe(output, timeout=min(30, _check(cancel, deadline)))
    title_tag = any(tag.name == "TITLE" for tag in job.tags)
    global_tags = None
    if title_tag or job.global_tags_xml or mismatched_tag(job.tags, dict(result.format_tags)) is not None:
        extractor = shutil.which("mkvextract")
        if extractor:
            actual_xml = read_tag_tree(output, executable=extractor, timeout=min(30, _check(cancel, deadline)))
            global_tags = global_tag_values(actual_xml, job.tags)
            if job.global_tags_xml:
                verify_global_xml(parse_tags(job.global_tags_xml), actual_xml)
        elif title_tag or job.global_tags_xml:
            raise ExecutionError("mkvextract is required to verify the approved global tags")
    verify_title = job.title is not None and (title_tag or (result.title or "") != job.title)
    verify_enabled = any(choice.enabled is not None for choice in job.tracks)
    if verify_title or verify_enabled:
        assert executable is not None
        info = identify(output, executable=executable, timeout=min(30, _check(cancel, deadline)))
        if verify_title:
            result = result.model_copy(update={"title": info.title})
        if verify_enabled:
            choices = [choice for choice in job.tracks if choice.kind != StreamKind.ATTACHMENT]
            if len(info.tracks) != len(choices) or any(
                choice.enabled is not None and track.properties.get("enabled_track", True) != choice.enabled
                for choice, track in zip(choices, info.tracks, strict=True)
            ):
                raise ExecutionError("output track enabled flag mismatch")
    validate_output(plan, job, result, global_tags=global_tags)
    return result.source.size
