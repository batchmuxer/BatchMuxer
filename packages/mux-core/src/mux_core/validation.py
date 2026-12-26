"""Post-mux validation of the selected stream contract before publication."""
from __future__ import annotations

from .errors import ExecutionError
from .models import MediaAsset, MuxPlan, OutputJob, StreamKind, TrackAction
from .selection import _language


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
        if choice.kind == StreamKind.AUDIO and src.channels and out.channels != src.channels:
            raise ExecutionError("output audio channel count changed")
        if choice.language is not None and _language(choice.language) != _language(out.language):
            raise ExecutionError(f"output track {i} language mismatch")
        if choice.title is not None and (out.title or "") != choice.title:
            raise ExecutionError(f"output track {i} title mismatch")
        if choice.default is not None and choice.default != out.disposition.default:
            raise ExecutionError(f"output track {i} default flag mismatch")
        if choice.forced is not None and choice.forced != out.disposition.forced:
            raise ExecutionError(f"output track {i} forced flag mismatch")
    count = sum(t.kind == StreamKind.ATTACHMENT for t in job.tracks) + len(job.attachments)
    actual_attachments = [s for s in result.streams if s.kind == StreamKind.ATTACHMENT or s.disposition.attached_pic]
    if count != len(actual_attachments):
        raise ExecutionError("output attachment count differs from approved selection")
    for attachment in job.attachments:
        if not any(s.attachment_name == attachment.name and s.attachment_mime == attachment.mime_type
                   and (s.attachment_size is None or s.attachment_size == attachment.source.size) for s in actual_attachments):
            raise ExecutionError("external attachment metadata mismatch")
    for choice in (t for t in job.tracks if t.kind == StreamKind.ATTACHMENT):
        source = streams[(choice.source_path, choice.stream_index)]
        if not any(s.attachment_name == source.attachment_name
                   and (source.attachment_mime is None or s.attachment_mime == source.attachment_mime)
                   and (source.attachment_size is None or s.attachment_size == source.attachment_size)
                   for s in actual_attachments):
            raise ExecutionError("embedded attachment metadata mismatch")
    metadata = dict(result.format_tags)
    aliases = {"PART_NUMBER": "TRACK", "TOTAL_PARTS": "TRACKTOTAL"}
    for item in job.tags:
        if metadata.get(item.name, metadata.get(aliases.get(item.name, ""))) != item.value:
            raise ExecutionError(f"output global tag {item.name} mismatch")
    if job.title is not None and result.title != job.title:
        raise ExecutionError("output container title mismatch")
