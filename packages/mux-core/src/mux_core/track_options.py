"""Validated MKVMerge controls shared by the reference editor, plans and executor."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .tag_xml import parse_tags


@dataclass(frozen=True)
class Option:
    label: str
    group: str
    kinds: tuple[str, ...] = ("video", "audio", "subtitle")
    pattern: str | None = None
    choices: tuple[str, ...] = ()
    editor: str = "text"
    codecs: tuple[str, ...] = ()


_VIDEO = ("video",)
_AUDIO = ("audio",)
_SUBTITLE = ("subtitle",)
_NUMBER = r"\d{1,9}"
_DECIMAL = r"-?\d{1,8}(?:\.\d{1,9})?"
_RATIO = r"\d{1,8}(?:\.\d{1,9})?(?:/\d{1,8}(?:\.\d{1,9})?)?"
_PAIR = rf"{_NUMBER},{_NUMBER}"
_TEXT_SUBTITLES = ("subrip", "ass", "ssa", "webvtt", "mov_text", "text")

OPTIONS: dict[str, Option] = {
    "text_descriptions_flag": Option("Text descriptions flag", "General", choices=("yes", "no")),
    "cues": Option("Cues", "Timing and muxing", choices=("none", "iframes", "all")),
    "sync_factor": Option("Timestamp stretch factor", "Timing and muxing", pattern=_RATIO),
    "default_duration": Option("Default duration or frame rate", "Timing and muxing", pattern=rf"{_RATIO}(?:ns|us|ms|s|fps|p|i)"),
    "timestamps": Option("External timestamps", "Timing and muxing", editor="timestamps"),
    "keep_track_tags": Option("Copy source track tags", "Tags", choices=("yes",)),
    "track_tags": Option("Track tags XML", "Tags", editor="xml"),
    "aac_is_sbr": Option("AAC is SBR", "Audio", _AUDIO, choices=("yes", "no"), codecs=("aac",)),
    "audio_emphasis": Option("Audio emphasis", "Audio", _AUDIO, choices=(
        "none", "cd_audio", "ccit_j_17", "fm_50", "fm_75", "phono_riaa", "phono_iec_n78", "phono_teldec",
        "phono_emi", "phono_columbia_lp", "phono_london", "phono_nartb")),
    "reduce_to_core": Option("Reduce HD audio to its core", "Audio", _AUDIO, choices=("yes",), codecs=("dts",)),
    "remove_dialog_normalization_gain": Option("Remove dialog normalization gain", "Audio", _AUDIO, choices=("yes",),
                                                codecs=("ac3", "dts", "truehd")),
    "sub_charset": Option("Subtitle character set", "Subtitles", _SUBTITLE, pattern=r"[A-Za-z0-9_.-]{1,64}", codecs=_TEXT_SUBTITLES),
    "compression": Option("Subtitle compression", "Subtitles", _SUBTITLE, choices=("none", "zlib"), codecs=("dvd_subtitle",)),
    "fourcc": Option("FourCC override", "Video", _VIDEO, pattern=r"(?:[A-Za-z0-9 ]{4}|0x[A-Fa-f0-9]{8})"),
    "aspect_ratio": Option("Display aspect ratio", "Video", _VIDEO, pattern=_RATIO),
    "aspect_ratio_factor": Option("Aspect ratio factor", "Video", _VIDEO, pattern=_RATIO),
    "display_dimensions": Option("Display dimensions", "Video", _VIDEO, pattern=r"[1-9]\d{0,5}x[1-9]\d{0,5}"),
    "cropping": Option("Crop left, top, right, bottom", "Video", _VIDEO, pattern=rf"{_PAIR},{_PAIR}"),
    "field_order": Option("Field order", "Video", _VIDEO, choices=("0", "1", "2", "6", "9", "14")),
    "stereo_mode": Option("Stereoscopy", "Video", _VIDEO, choices=(
        "mono", "side_by_side_left_first", "top_bottom_right_first", "top_bottom_left_first",
        "checkerboard_right_first", "checkerboard_left_first", "row_interleaved_right_first", "row_interleaved_left_first",
        "column_interleaved_right_first", "column_interleaved_left_first", "anaglyph_cyan_red", "side_by_side_right_first",
        "anaglyph_green_magenta", "both_eyes_laced_left_first", "both_eyes_laced_right_first")),
    "color_matrix_coefficients": Option("Matrix coefficients", "Color and HDR", _VIDEO, pattern=_NUMBER),
    "color_bits_per_channel": Option("Bits per color channel", "Color and HDR", _VIDEO, pattern=_NUMBER),
    "chroma_subsample": Option("Chroma subsampling", "Color and HDR", _VIDEO, pattern=_PAIR),
    "cb_subsample": Option("Cb subsampling", "Color and HDR", _VIDEO, pattern=_PAIR),
    "chroma_siting": Option("Chroma siting", "Color and HDR", _VIDEO, pattern=_PAIR),
    "color_range": Option("Color range", "Color and HDR", _VIDEO, choices=("0", "1", "2", "3")),
    "color_transfer_characteristics": Option("Transfer characteristics", "Color and HDR", _VIDEO, pattern=_NUMBER),
    "color_primaries": Option("Color primaries", "Color and HDR", _VIDEO, pattern=_NUMBER),
    "max_content_light": Option("Maximum content light", "Color and HDR", _VIDEO, pattern=_NUMBER),
    "max_frame_light": Option("Maximum frame average light", "Color and HDR", _VIDEO, pattern=_NUMBER),
    "chromaticity_coordinates": Option("Red, green and blue coordinates (six values)", "Color and HDR", _VIDEO,
                                        pattern=rf"{_DECIMAL}(?:,{_DECIMAL}){{5}}"),
    "white_color_coordinates": Option("White color coordinates", "Color and HDR", _VIDEO, pattern=rf"{_DECIMAL},{_DECIMAL}"),
    "max_luminance": Option("Maximum luminance", "Color and HDR", _VIDEO, pattern=_DECIMAL),
    "min_luminance": Option("Minimum luminance", "Color and HDR", _VIDEO, pattern=_DECIMAL),
    "projection_type": Option("Projection type", "Projection", _VIDEO, choices=("0", "1", "2", "3")),
    "projection_private": Option("Projection private data (hex)", "Projection", _VIDEO, pattern=r"(?:[A-Fa-f0-9]{2}){1,4096}"),
    "projection_pose_yaw": Option("Pose yaw", "Projection", _VIDEO, pattern=_DECIMAL),
    "projection_pose_pitch": Option("Pose pitch", "Projection", _VIDEO, pattern=_DECIMAL),
    "projection_pose_roll": Option("Pose roll", "Projection", _VIDEO, pattern=_DECIMAL),
}

def validate_options(kind: str, options: dict[str, str], *, codec: str | None = None, check_codec: bool = False) -> None:
    if len({"aspect_ratio", "aspect_ratio_factor", "display_dimensions"} & options.keys()) > 1:
        raise ValueError("choose one display dimensions or aspect ratio control")
    if "track_tags" in options and "keep_track_tags" in options:
        raise ValueError("choose copy source track tags or provide track tags XML")
    for name, value in options.items():
        spec = OPTIONS.get(name)
        if spec is None or kind not in spec.kinds:
            raise ValueError(f"{name} is not a supported option for {kind} tracks")
        if check_codec and spec.codecs and codec not in spec.codecs:
            raise ValueError(f"{spec.label} does not apply to {codec or 'the selected codec'}")
        if spec.choices and value not in spec.choices:
            raise ValueError(f"invalid {spec.label} choice")
        if spec.pattern and (len(value) > 8192 or not re.fullmatch(spec.pattern, value)):
            raise ValueError(f"invalid format for {spec.label}")
        if name in ("sync_factor", "aspect_ratio", "aspect_ratio_factor") and not all(
            float(part) > 0 for part in value.split("/")
        ):
            raise ValueError(f"{spec.label} must be positive")
        if spec.editor == "xml":
            parse_tags(value, for_track=True)
        if spec.editor == "timestamps" and (len(value) > 262_144 or "\x00" in value or not re.match(
            r"\s*#\s*(?:timestamp|timecode) format v[1-4]\b", value, re.I
        )):
            raise ValueError("external timestamps require a MKVToolNix timestamp document")
