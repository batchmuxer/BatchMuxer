"""Audio-only FFmpeg argument builders; execution lives behind approval gate."""
from __future__ import annotations

from pathlib import Path

from .errors import ExecutionError
from .models import AudioCodec, StreamKind, TrackAction, TrackChoice

_ENCODERS = {
    AudioCodec.OPUS: ("libopus", "-b:a", "160k"),
    AudioCodec.AAC: ("aac", "-b:a", "192k"),
    AudioCodec.AC3: ("ac3", "-b:a", "448k"),
    AudioCodec.EAC3: ("eac3", "-b:a", "448k"),
    AudioCodec.FLAC: ("flac",),
    AudioCodec.VORBIS: ("libvorbis", "-q:a", "5"),
    AudioCodec.MP3: ("libmp3lame", "-q:a", "2"),
    AudioCodec.PCM: ("pcm_s16le",),
}


def audio_command(executable: str, choice: TrackChoice, target: Path) -> list[str]:
    if choice.kind != StreamKind.AUDIO or choice.action != TrackAction.ENCODE or choice.audio_codec not in _ENCODERS:
        raise ExecutionError("audio encoder requires an approved audio encode choice")
    return [executable, "-hide_banner", "-nostdin", "-loglevel", "error", "-n",
            "-protocol_whitelist", "file,pipe", "-i", str(choice.source_path), "-map", f"0:{choice.stream_index}",
            "-vn", "-sn", "-dn", "-map_metadata", "-1", "-map_chapters", "-1",
            "-c:a", *_ENCODERS[choice.audio_codec], "-f", "matroska", str(target)]
