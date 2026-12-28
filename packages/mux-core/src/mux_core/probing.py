"""Normalize FFprobe JSON without depending on FFmpeg's internal schema."""

from __future__ import annotations

import json
import math
import shutil
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from .backends import run_tool
from .errors import BackendError
from .models import Disposition, MediaAsset, SourceSnapshot, Stream, StreamKind


def _number(value: Any, *, integral: bool = False, positive: bool = False) -> int | float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(parsed) or parsed < 0 or (positive and parsed == 0):
        return None
    if integral:
        return int(parsed) if parsed.is_integer() else None
    return parsed


def _string(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _tags(value: Any) -> dict[str, Any]:
    return {str(k).lower(): v for k, v in value.items()} if isinstance(value, dict) else {}


def _flag(value: Any) -> bool:
    return value is True or value == 1 or value == "1"


def parse_probe_json(source: SourceSnapshot, payload: str) -> MediaAsset:
    try:
        doc = json.loads(payload)
        if not isinstance(doc, dict):
            raise ValueError("probe must be an object")
        raw_streams = doc.get("streams")
        if not isinstance(raw_streams, list):
            raise ValueError("probe missing stream list")
        streams: list[Stream] = []
        for raw in raw_streams:
            if not isinstance(raw, dict):
                raise ValueError("stream must be an object")
            index = raw.get("index")
            if type(index) is not int or index < 0:
                raise ValueError("stream index must be a nonnegative integer")
            kind = raw.get("codec_type")
            stream_kind = StreamKind(kind) if isinstance(kind, str) and kind in StreamKind._value2member_map_ else StreamKind.UNKNOWN
            tags = _tags(raw.get("tags"))
            raw_disp = raw.get("disposition")
            raw_disp = raw_disp if isinstance(raw_disp, dict) else {}
            streams.append(Stream(
                index=index, kind=stream_kind, codec=_string(raw.get("codec_name")),
                language=_string(tags.get("language")), title=_string(tags.get("title")),
                channels=_number(raw.get("channels"), integral=True, positive=True),
                sample_rate=_number(raw.get("sample_rate"), integral=True, positive=True),
                width=_number(raw.get("width"), integral=True, positive=True),
                height=_number(raw.get("height"), integral=True, positive=True),
                duration_seconds=_number(raw.get("duration")),
                disposition=Disposition(**{key: _flag(raw_disp.get(key, raw_disp.get("comment") if key == "commentary" else None))
                                           for key in Disposition.model_fields}),
                attachment_name=_string(tags.get("filename")) if stream_kind == StreamKind.ATTACHMENT or _flag(raw_disp.get("attached_pic")) else None,
                attachment_mime=_string(tags.get("mimetype")) if stream_kind == StreamKind.ATTACHMENT or _flag(raw_disp.get("attached_pic")) else None,
                attachment_size=_number(raw.get("extradata_size"), integral=True) if stream_kind == StreamKind.ATTACHMENT or _flag(raw_disp.get("attached_pic")) else None,
            ))
        fmt = doc.get("format", {})
        if not isinstance(fmt, dict):
            raise ValueError("format must be an object")
        return MediaAsset(
            source=source, container=_string(fmt.get("format_name")),
            duration_seconds=_number(fmt.get("duration")), title=_string(_tags(fmt.get("tags")).get("title")),
            streams=tuple(sorted(streams, key=lambda s: s.index)),
            format_tags=tuple(sorted((k.upper(), v) for k, v in _tags(fmt.get("tags")).items() if isinstance(v, str))),
        )
    except (ValueError, TypeError, ValidationError) as exc:
        raise BackendError(f"invalid FFprobe response: {exc}") from exc


def probe(path: str | Path, *, executable: str | None = None, timeout: float = 30) -> MediaAsset:
    """Probe a local regular file; fail if it changes during inspection."""
    try:
        snapshot = SourceSnapshot.from_path(path)
    except (OSError, ValueError) as exc:
        raise BackendError(f"cannot inspect source: {exc}") from exc
    executable = executable or shutil.which("ffprobe")
    if not executable:
        raise BackendError("ffprobe not found on PATH; install FFmpeg")
    args = [
        executable, "-v", "error", "-protocol_whitelist", "file,pipe",
        "-show_format", "-show_streams", "-of", "json", str(snapshot.path),
    ]
    payload = run_tool(args, timeout=timeout)
    try:
        current = SourceSnapshot.from_path(snapshot.path)
    except (OSError, ValueError) as exc:
        raise BackendError(f"source disappeared during probe: {exc}") from exc
    if current != snapshot:
        raise BackendError(f"source changed during probe: {snapshot.path}")
    return parse_probe_json(snapshot, payload)
