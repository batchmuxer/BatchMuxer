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


def audio_command(executable: str, choice: TrackChoice, target: Path, *, muxer: str = "matroska") -> list[str]:
    if choice.kind != StreamKind.AUDIO or choice.action != TrackAction.ENCODE or choice.audio_codec not in _ENCODERS:
        raise ExecutionError("audio encoder requires an approved audio encode choice")
    codec = choice.audio_codec
    encoder, *options = _ENCODERS[codec]
    settings = choice.audio_settings
    if settings is not None:
        if settings.bitrate_kbps is not None:
            options = ["-b:a", f"{settings.bitrate_kbps}k"]
        elif settings.quality is not None:
            if codec == AudioCodec.FLAC:
                options = ["-compression_level", str(int(settings.quality))]
            else:
                options = ["-q:a", f"{settings.quality:g}"]
        if settings.rate_control is not None:
            if codec == AudioCodec.OPUS:
                options += ["-vbr", {"cbr": "off", "vbr": "on", "constrained": "constrained"}[settings.rate_control]]
            elif settings.rate_control == "cbr" and settings.bitrate_kbps is None:
                options = ["-b:a", "192k"]
        if settings.channels is not None:
            options += ["-ac", str(settings.channels)]
        if settings.sample_rate is not None:
            options += ["-ar", str(settings.sample_rate)]
        if settings.opus_application is not None:
            options += ["-application", settings.opus_application]
        if settings.opus_frame_ms is not None:
            options += ["-frame_duration", f"{settings.opus_frame_ms:g}"]
        filters = []
        if settings.highpass_hz is not None:
            filters.append(f"highpass=f={settings.highpass_hz}")
        if settings.lowpass_hz is not None:
            filters.append(f"lowpass=f={settings.lowpass_hz}")
        if settings.gain_db is not None:
            filters.append(f"volume={settings.gain_db:g}dB")
        if filters:
            options += ["-af", ",".join(filters)]
    return [executable, "-hide_banner", "-nostdin", "-loglevel", "error", "-n",
            "-protocol_whitelist", "file,pipe", "-i", str(choice.source_path), "-map", f"0:{choice.stream_index}",
            "-vn", "-sn", "-dn", "-map_metadata", "-1", "-map_chapters", "-1",
            "-c:a", encoder, *options, "-f", muxer, str(target)]


def copy_track_command(executable: str, choice: TrackChoice, target: Path, *, muxer: str,
                       keep_track_metadata: bool = False) -> list[str]:
    if choice.kind not in (StreamKind.VIDEO, StreamKind.AUDIO, StreamKind.SUBTITLE) or choice.action != TrackAction.COPY:
        raise ExecutionError("stream copy requires an approved media track")
    metadata = [] if keep_track_metadata else ["-map_metadata:s:0", "-1"]
    return [executable, "-hide_banner", "-nostdin", "-loglevel", "error", "-n",
            "-protocol_whitelist", "file,pipe", "-i", str(choice.source_path), "-map", f"0:{choice.stream_index}",
            "-map_metadata", "-1", *metadata, "-map_chapters", "-1", "-c", "copy", "-f", muxer, str(target)]
