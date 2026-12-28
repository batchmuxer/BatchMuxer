"""Post-mux validation of the selected stream contract before publication."""
from __future__ import annotations

from .errors import ExecutionError
from .models import MediaAsset, MuxPlan, OutputJob, Stream, StreamKind, TrackAction
from .selection import _language


def _attachments_match(expected: list[tuple[str | None, str | None, int | None, bool]], actual: list[Stream]) -> bool:
    candidates = [
        [i for i, stream in enumerate(actual) if stream.attachment_name == name
         and (mime is None or stream.attachment_mime == mime)
         and (size is None or stream.attachment_size == size or (allow_unknown_size and stream.attachment_size is None))]
        for name, mime, size, allow_unknown_size in expected
    ]
    by_actual: dict[int, int] = {}
    by_expected: dict[int, int] = {}
    for index, choices in enumerate(candidates):
        # Reassign an overlapping match if another actual attachment also fits it.
        pending = [(choice, index) for choice in choices]
        visited: dict[int, int] = {}
        while pending:
            choice, owner = pending.pop()
            if choice in visited:
                continue
            visited[choice] = owner
            previous_owner = by_actual.get(choice)
            if previous_owner is not None:
                pending.extend((other, previous_owner) for other in candidates[previous_owner])
                continue
            while True:
                owner = visited[choice]
                previous_choice = by_expected.get(owner)
                by_actual[choice] = owner
                by_expected[owner] = choice
                if previous_choice is None:
                    break
                choice = previous_choice
            break
        else:
            return False
    return True


def validate_output(plan: MuxPlan, job: OutputJob, result: MediaAsset) -> None:
    if "matroska" not in (result.container or "").split(",") or result.source.size <= 0:
        raise ExecutionError("temporary output is not a nonempty Matroska file")
    streams = {(a.source.path, s.index): s for a in plan.assets for s in a.streams}
    expected = [t for t in job.tracks if t.kind != StreamKind.ATTACHMENT]
    actual = [s for s in result.streams if s.kind != StreamKind.ATTACHMENT and not s.disposition.attached_pic]
    if len(expected) != len(actual):
        raise ExecutionError("output track count differs from approved selection")
    for i, (choice, out) in enumerate(zip(expected, actual, strict=True)):
        src = streams[(choice.source_path, choice.stream_index)]
        codec = src.codec if choice.action == TrackAction.COPY else (
            "pcm_s16le" if choice.audio_codec == "pcm" else str(choice.audio_codec))
        if out.kind != choice.kind or (codec and out.codec != codec):
            raise ExecutionError(f"output track {i} kind/codec differs from approved selection")
        if choice.kind == StreamKind.VIDEO and (src.width, src.height) != (out.width, out.height):
            raise ExecutionError("output video dimensions changed")
        if choice.kind == StreamKind.AUDIO:
            settings = choice.audio_settings
            channels = settings.channels if settings and settings.channels is not None else src.channels
            if channels and out.channels != channels:
                raise ExecutionError("output audio channel count differs from the approved selection")
            if settings and settings.sample_rate is not None:
                expected_rate = 48000 if choice.audio_codec == "opus" else settings.sample_rate
                if out.sample_rate != expected_rate:
                    raise ExecutionError("output sample rate differs from the approved selection")
        if choice.language is not None and _language(choice.language) != _language(out.language):
            raise ExecutionError(f"output track {i} language mismatch")
        if choice.title is not None and (out.title or "") != choice.title:
            raise ExecutionError(f"output track {i} title mismatch")
        if choice.default is not None and choice.default != out.disposition.default:
            raise ExecutionError(f"output track {i} default flag mismatch")
        if choice.forced is not None and choice.forced != out.disposition.forced:
            raise ExecutionError(f"output track {i} forced flag mismatch")
        if choice.commentary is not None and choice.commentary != out.disposition.commentary:
            raise ExecutionError(f"output track {i} commentary flag mismatch")
    attachments = [(a.name, a.mime_type, a.source.size, True) for a in job.attachments]
    for choice in (t for t in job.tracks if t.kind == StreamKind.ATTACHMENT):
        source = streams[(choice.source_path, choice.stream_index)]
        attachments.append((source.attachment_name, source.attachment_mime, source.attachment_size, False))
    actual_attachments = [s for s in result.streams if s.kind == StreamKind.ATTACHMENT or s.disposition.attached_pic]
    if len(attachments) != len(actual_attachments):
        raise ExecutionError("output attachment count differs from approved selection")
    if not _attachments_match(attachments, actual_attachments):
        raise ExecutionError("output attachment metadata differs from approved selection")
    metadata = dict(result.format_tags)
    aliases = {"PART_NUMBER": "TRACK", "TOTAL_PARTS": "TRACKTOTAL"}
    for item in job.tags:
        if metadata.get(item.name, metadata.get(aliases.get(item.name, ""))) != item.value:
            raise ExecutionError(f"output global tag {item.name} mismatch")
    if job.title is not None and result.title != job.title:
        raise ExecutionError("output container title mismatch")
