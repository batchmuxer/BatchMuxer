"""MKVMerge identification, conservative track translation and argv assembly."""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .backends import run_tool
from .errors import ExecutionError
from .models import MediaAsset, OutputJob, Stream, StreamKind, TrackChoice
from .selection import _language


@dataclass(frozen=True)
class IdentifiedTrack:
    id: int
    kind: StreamKind
    codec_id: str
    codec: str
    properties: dict[str, Any]


@dataclass(frozen=True)
class Identification:
    tracks: tuple[IdentifiedTrack, ...]
    attachments: tuple[dict[str, Any], ...]
    title: str | None = None
    container_type: str | None = None


_TYPES = {"video": StreamKind.VIDEO, "audio": StreamKind.AUDIO, "subtitles": StreamKind.SUBTITLE}
_CODEC_ALIASES = {
    "h264": ("v_mpeg4/iso/avc", "avc1", "avc/h.264", "h.264"),
    "hevc": ("v_mpegh/iso/hevc", "hvc1", "hev1", "hevc/h.265", "h.265"),
    "av1": ("v_av1", "av01", "av1"), "vp8": ("v_vp8", "vp8"), "vp9": ("v_vp9", "vp9"),
    "ffv1": ("v_ffv1", "ffv1"), "mpeg4": ("v_mpeg4/iso/asp", "mp4v", "mpeg-4p2", "mpeg-4 part 2"),
    "mpeg2video": ("v_mpeg2", "mpeg-1/2", "mpeg-2"), "mpeg1video": ("v_mpeg1", "mpeg-1"),
    "vc1": ("v_ms/vfw/fourcc", "vc-1"), "prores": ("v_prores", "prores"),
    "aac": ("a_aac", "mp4a", "aac"), "opus": ("a_opus", "opus"),
    "ac3": ("a_ac3", "ac-3", "ac3"), "eac3": ("a_eac3", "e-ac-3", "eac3"),
    "flac": ("a_flac", "flac"), "vorbis": ("a_vorbis", "vorbis"),
    "mp3": ("a_mpeg/l3", "mp3", "mpeg-1 layer iii"), "mp2": ("a_mpeg/l2", "mp2", "mpeg-1 layer ii"),
    "dts": ("a_dts", "dts"), "truehd": ("a_truehd", "truehd"),
    "alac": ("a_alac", "alac"), "mlp": ("a_mlp", "mlp"),
    "subrip": ("s_text/utf8", "subrip", "srt", "subrip/srt", "textst"),
    "ass": ("s_text/ass", "ass", "substationalpha (ass)"),
    "ssa": ("s_text/ssa", "ssa", "substationalpha (ssa)"),
    "hdmv_pgs_subtitle": ("s_hdmv/pgs", "pgs"), "dvd_subtitle": ("s_vobsub", "vobsub"),
    "webvtt": ("s_text/webvtt", "webvtt"), "mov_text": ("s_text/utf8", "timed text"),
}


def identify(path: Path, *, executable: str, timeout: float = 30) -> Identification:
    try:
        raw = json.loads(run_tool([executable, "-J", str(path)], timeout=timeout))
        if not isinstance(raw, dict) or not raw.get("container", {}).get("recognized") or not raw.get("container", {}).get("supported"):
            raise ValueError("container not supported")
        tracks = []
        for entry in raw.get("tracks", []):
            kind = _TYPES.get(entry.get("type"))
            props = entry.get("properties", {})
            if kind is None or type(entry["id"]) is not int or entry["id"] < 0 or not isinstance(props, dict):
                raise ValueError("unsupported or malformed track identification")
            tracks.append(IdentifiedTrack(entry["id"], kind, str(props.get("codec_id", "")), str(entry.get("codec", "")), props))
        if len({t.id for t in tracks}) != len(tracks):
            raise ValueError("duplicate MKVMerge track ID")
        attachments = tuple(raw.get("attachments", []))
        if any(not isinstance(a, dict) or type(a.get("id")) is not int or a["id"] < 0 for a in attachments):
            raise ValueError("invalid MKVMerge attachment ID")
        if len({a["id"] for a in attachments}) != len(attachments):
            raise ValueError("duplicate MKVMerge attachment ID")
        title = raw["container"].get("properties", {}).get("title")
        if title is not None and not isinstance(title, str):
            raise ValueError("invalid Matroska container title")
        return Identification(tuple(tracks), attachments, title, raw["container"].get("type"))
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise ExecutionError(f"invalid MKVMerge identification for {path.name}: {exc}") from exc


def read_tag_tree(path: Path, *, executable: str, timeout: float, include_tracks: bool = False) -> ET.Element:
    args = [executable, str(path), "tags"]
    if not include_tracks:
        args.append("--no-track-tags")
    try:
        document = run_tool([*args, "-"], timeout=timeout)
        return ET.fromstring(document) if document.strip("\ufeff \r\n\t") else ET.Element("Tags")
    except ET.ParseError as exc:
        raise ExecutionError(f"invalid Matroska tag XML: {exc}") from exc


def global_tag_values(root: ET.Element, expected: tuple = ()) -> dict[str, str]:
    values: dict[str, str] = {}
    wanted = {tag.name: tag.value for tag in expected}
    for tag in root.findall("Tag"):
        if any(target.tag.endswith("UID") and target.text != "0" for target in tag.findall("Targets/*")):
            continue
        for simple in tag.findall("Simple"):
            name = simple.findtext("Name")
            value = simple.findtext("String", default="")
            if name is not None and (name not in values or values[name] != wanted.get(name)):
                values[name] = value
    return values


def read_global_tags(path: Path, *, executable: str, timeout: float) -> dict[str, str]:
    return global_tag_values(read_tag_tree(path, executable=executable, timeout=timeout))


def verify_global_xml(expected: ET.Element, actual: ET.Element) -> None:
    def contains(wanted: ET.Element, candidate: ET.Element) -> bool:
        for key in ("Name", "String", "Binary", "TagLanguage", "TagLanguageIETF", "DefaultLanguage",
                    "TargetType", "TargetTypeValue"):
            value = wanted.findtext(key)
            if value is None:
                continue
            found = candidate.findtext(key)
            if key == "Binary":
                found = "".join((found or "").split())
            if key == "DefaultLanguage" and found is None:
                found = "1"
            if key == "TagLanguage" and found is None:
                found = "und"
            if key == "TargetTypeValue" and found is None:
                found = "50"
            if found != value:
                return False
        return all(any(contains(child, existing) for existing in candidate.findall("Simple"))
                   for child in wanted.findall("Simple"))

    for group in expected.findall("Tag"):
        wanted_targets = group.find("Targets")
        found = False
        for tag in actual.findall("Tag"):
            actual_targets = tag.find("Targets")
            if wanted_targets is not None and not contains(wanted_targets, actual_targets if actual_targets is not None else ET.Element("Targets")):
                continue
            if contains(group, tag):
                found = True
                break
        if not found:
            raise ExecutionError("output global tag XML did not match the approved values")


def _codec_matches(stream: Stream, track: IdentifiedTrack) -> bool:
    codec = (stream.codec or "").lower()
    codec_id, display_name = track.codec_id.lower(), track.codec.lower()
    if codec.startswith("pcm_"):
        return codec_id.startswith("a_pcm/") or display_name == "pcm"
    aliases = _CODEC_ALIASES.get(codec, (codec,) if codec else ())
    return display_name in aliases or any(codec_id == alias or codec_id.startswith(alias + "/") for alias in aliases)


def _compatible(stream: Stream, track: IdentifiedTrack) -> bool:
    if stream.kind != track.kind or not _codec_matches(stream, track):
        return False
    props = track.properties
    if stream.channels is not None and props.get("audio_channels") is not None and stream.channels != props["audio_channels"]:
        return False
    dimensions = props.get("pixel_dimensions")
    if stream.width and stream.height and dimensions and dimensions != f"{stream.width}x{stream.height}":
        return False
    title = props.get("track_name")
    if stream.title is not None and title is not None and stream.title != title:
        return False
    source_lang, mkv_lang = _language(stream.language), _language(props.get("language"))
    if source_lang is not None and mkv_lang is not None and source_lang != mkv_lang:
        return False
    return True


class AmbiguousTrackIdentity(ExecutionError):
    """More than one MKVMerge ID is compatible with the approved stream."""


def translate_stream(asset: MediaAsset, stream_index: int, info: Identification) -> int:
    """Translate a selected stream by unique compatible identity, not equal indices."""
    stream = next((s for s in asset.streams if s.index == stream_index), None)
    if stream is None:
        raise ExecutionError("selected stream is missing from probed asset")
    if stream.kind == StreamKind.ATTACHMENT:
        candidates = [a["id"] for a in info.attachments if stream.attachment_name
                      and a.get("file_name") == stream.attachment_name
                      and (not stream.attachment_mime or a.get("content_type") == stream.attachment_mime)
                      and (stream.attachment_size is None or a.get("size") == stream.attachment_size)]
    else:
        candidates = [t.id for t in info.tracks if _compatible(stream, t)]
        # Default/forced flags and metadata are useful for disambiguation only
        # when every candidate actually reports the corresponding property.
        for name, wanted in (("default_track", stream.disposition.default),
                             ("forced_track", stream.disposition.forced)):
            if len(candidates) > 1:
                subset = [t for t in info.tracks if t.id in candidates]
                if all(isinstance(t.properties.get(name), bool) for t in subset):
                    matching = [t.id for t in subset if t.properties[name] == wanted]
                    if matching:
                        candidates = matching
    if len(candidates) != 1:
        error = AmbiguousTrackIdentity if len(candidates) > 1 else ExecutionError
        raise error(f"cannot uniquely translate FFprobe stream {stream_index} in {asset.source.path.name}; "
                             f"{len(candidates)} compatible MKVMerge IDs")
    return candidates[0]


@dataclass(frozen=True)
class MuxTrack:
    path: Path
    mkv_id: int
    choice: TrackChoice
    tags_path: Path | None = None
    timestamps_path: Path | None = None


def build_mux_command(executable: str, job: OutputJob, tracks: tuple[MuxTrack, ...], output: Path,
                      tags_path: Path | None = None) -> list[str]:
    if len(tracks) != len(job.tracks) or any(t.choice != c for t, c in zip(tracks, job.tracks, strict=True)):
        raise ExecutionError("mux inputs do not match approved track order")
    if not output.is_absolute():
        raise ExecutionError("temporary mux output must be absolute")
    groups: dict[Path, list[MuxTrack]] = defaultdict(list)
    for track in tracks:
        groups[track.path].append(track)
    input_indices = {p: i for i, p in enumerate(groups)}
    order = [f"{input_indices[t.path]}:{t.mkv_id}" for t in tracks if t.choice.kind != StreamKind.ATTACHMENT]
    args = [executable, "--output", str(output), "--track-order", ",".join(order)]
    if job.title is not None:
        args += ["--title", job.title]
    if tags_path:
        args += ["--global-tags", str(tags_path)]
    for path, group in groups.items():
        keys = [(t.choice.kind, t.mkv_id) for t in group]
        if len(set(keys)) != len(keys):
            raise ExecutionError("multiple selected streams translated to the same MKVMerge track")
        codes = {track.choice.mux_options.get("fourcc") for track in group if track.choice.kind == StreamKind.VIDEO}
        if any(codes):
            if len(codes) != 1:
                raise ExecutionError("FourCC must use the same setting for all selected video tracks from one input")
            args += ["--fourcc", next(code for code in codes if code)]
        keep_tags = [str(track.mkv_id) for track in group if track.choice.mux_options.get("keep_track_tags") == "yes"]
        args += ["--no-chapters", "--no-global-tags", *(
            ["--track-tags", ",".join(keep_tags)] if keep_tags else ["--no-track-tags"]
        )]
        for kind, selection, none in (
            (StreamKind.VIDEO, "--video-tracks", "--no-video"),
            (StreamKind.AUDIO, "--audio-tracks", "--no-audio"),
            (StreamKind.SUBTITLE, "--subtitle-tracks", "--no-subtitles"),
            (StreamKind.ATTACHMENT, "--attachments", "--no-attachments"),
        ):
            ids = [str(t.mkv_id) for t in group if t.choice.kind == kind]
            args += [selection, ",".join(ids)] if ids else [none]
        for track in group:
            choice, tid = track.choice, track.mkv_id
            if choice.kind == StreamKind.ATTACHMENT:
                if any(v is not None for v in (choice.language, choice.title, choice.default, choice.forced)):
                    raise ExecutionError("embedded attachments do not support track metadata overrides")
                continue
            for option, value in (("--language", choice.language), ("--track-name", choice.title),
                                  ("--default-track-flag", choice.default), ("--forced-display-flag", choice.forced),
                                  ("--commentary-flag", choice.commentary), ("--hearing-impaired-flag", choice.hearing_impaired),
                                  ("--visual-impaired-flag", choice.visual_impaired), ("--original-flag", choice.original),
                                  ("--track-enabled-flag", choice.enabled)):
                if value is not None:
                    rendered = ("yes" if value else "no") if isinstance(value, bool) else value
                    args += [option, f"{tid}:{rendered}"]
            options = choice.mux_options
            factor = options.get("sync_factor")
            if choice.delay_ms is not None or factor is not None:
                sync = str(choice.delay_ms or 0) + (f",{factor}" if factor else "")
                args += ["--sync", f"{tid}:{sync}"]
            files = {"track_tags": ("--tags", track.tags_path), "timestamps": ("--timestamps", track.timestamps_path)}
            for name, value in options.items():
                if name in ("sync_factor", "keep_track_tags", "fourcc"):
                    continue
                if name in files:
                    switch, sidecar = files[name]
                    if sidecar is None:
                        raise ExecutionError(f"missing approved {name} payload")
                    args += [switch, f"{tid}:{sidecar}"]
                elif name in ("reduce_to_core", "remove_dialog_normalization_gain"):
                    args += ["--" + name.replace("_", "-"), str(tid)]
                else:
                    if name == "aac_is_sbr":
                        value = "1" if value == "yes" else "0"
                    args += ["--" + name.replace("_", "-"), f"{tid}:{value}"]
        args.append(str(path))
    for attachment in job.attachments:
        args += ["--attachment-name", attachment.name, "--attachment-mime-type", attachment.mime_type]
        if attachment.description:
            args += ["--attachment-description", attachment.description]
        args += ["--attach-file", str(attachment.source.path)]
    return args
