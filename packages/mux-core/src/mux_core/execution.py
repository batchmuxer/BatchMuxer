"""Approved, cancellable audio encoding and MKVMerge execution."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from pydantic import Field

from .artifacts import write_new_json
from .encoding import audio_command
from .errors import BatchMuxerError, ExecutionCancelled, ExecutionError
from .models import Contract, MediaAsset, MuxPlan, OutputJob, PlanApproval, StreamKind, TrackAction
from .muxing import MuxTrack, build_mux_command, identify, translate_stream
from .planning import require_approved_plan
from .probing import probe
from .validation import validate_output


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


def _process(args: list[str], log: Path, *, cancel: threading.Event, deadline: float,
             allowed: tuple[int, ...] = (0,)) -> int:
    with log.open("ab") as f:
        with subprocess.Popen(args, shell=False, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT) as proc:
            try:
                while proc.poll() is None:
                    _check(cancel, deadline)
                    time.sleep(0.1)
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


def _tags_xml(job: OutputJob, target: Path) -> Path | None:
    if not job.tags:
        return None
    root = ET.Element("Tags")
    tag = ET.SubElement(root, "Tag")
    ET.SubElement(tag, "Targets")
    for item in job.tags:
        simple = ET.SubElement(tag, "Simple")
        ET.SubElement(simple, "Name").text = item.name
        ET.SubElement(simple, "String").text = item.value
    ET.ElementTree(root).write(target, encoding="utf-8", xml_declaration=True)
    return target


def _source_matches(approved: MediaAsset, probed: MediaAsset, version: int) -> bool:
    if version != 1 or len(approved.streams) != len(probed.streams):
        return approved == probed
    # Version 1 source snapshots predate recognition of FFprobe's comment flag.
    streams = []
    for expected, actual in zip(approved.streams, probed.streams, strict=True):
        disposition = actual.disposition.model_copy(update={"commentary": expected.disposition.commentary})
        streams.append(actual.model_copy(update={"disposition": disposition}))
    return approved == probed.model_copy(update={"streams": tuple(streams)})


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

    def progress(stage: str, percent: int, message: str) -> None:
        callback(Progress(stage=stage, percent=percent, message=message))

    try:
        _check(cancel, deadline)
        executable = mkvmerge or shutil.which("mkvmerge")
        if not executable:
            raise ExecutionError("mkvmerge not found on PATH; install MKVToolNix")
        encoder = ffmpeg or shutil.which("ffmpeg")
        if any(t.action == TrackAction.ENCODE for t in job.tracks) and not encoder:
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
        ids = {}
        mux_tracks = []
        for index, choice in enumerate(job.tracks):
            _check(cancel, deadline)
            path = choice.source_path
            asset = assets[path]
            stream_index = choice.stream_index
            if choice.action == TrackAction.ENCODE:
                assert encoder is not None
                progress("encode", 10 + int(45 * index / len(job.tracks)), f"Encoding audio track {stream_index}")
                path = temp / f"audio-{index}.mka"
                _process(audio_command(encoder, choice, path), log, cancel=cancel, deadline=deadline)
                asset = probe(path, timeout=min(30, _check(cancel, deadline)))
                audio = [s for s in asset.streams if s.kind == StreamKind.AUDIO]
                if len(audio) != 1 or len(asset.streams) != 1:
                    raise ExecutionError("audio intermediate contains unexpected streams")
                stream_index = audio[0].index
            if path not in ids:
                ids[path] = identify(path, executable=executable, timeout=min(30, _check(cancel, deadline)))
            mkv_id = translate_stream(asset, stream_index, ids[path])
            mux_tracks.append(MuxTrack(path, mkv_id, choice))
        progress("mux", 60, "Assembling Matroska with MKVMerge")
        output = temp / "output.mkv"
        tags = _tags_xml(job, temp / "tags.xml")
        args = build_mux_command(executable, job, tuple(mux_tracks), output, tags)
        exit_code = _process(args, log, cancel=cancel, deadline=deadline, allowed=(0, 1))
        if exit_code == 1:
            warning = "MKVMerge reported warnings; temporary output passed validation"
        progress("validate", 85, "Validating temporary output")
        if not output.is_file() or output.is_symlink():
            raise ExecutionError("muxer did not produce a regular output file")
        result = probe(output, timeout=min(30, _check(cancel, deadline)))
        validate_output(plan, job, result)
        size = result.source.size
        require_approved_plan(plan, approval, job_id=job_id)
        _check(cancel, deadline)
        progress("publish", 95, "Publishing without replacement")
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
