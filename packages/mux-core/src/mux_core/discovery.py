"""Read-only, deterministic local inventory. Acquisition is a later layer."""

from __future__ import annotations

import os
from pathlib import Path

from .models import Contract, SourceSnapshot

ANCILLARY_EXTENSIONS = frozenset({".ttf", ".otf", ".ttc", ".xml", ".chapters"})
MEDIA_EXTENSIONS = frozenset({
    ".mkv", ".mka", ".mks", ".mp4", ".m4v", ".mov", ".avi", ".webm", ".ts", ".m2ts", ".mpg",
    ".mpeg", ".flv", ".wmv", ".m4a", ".aac", ".ac3", ".eac3", ".dts", ".dtshd",
    ".flac", ".wav", ".mp3", ".ogg", ".opus", ".wma", ".srt", ".ass", ".ssa",
    ".vtt", ".sup", ".sub", ".idx",
}) | ANCILLARY_EXTENSIONS


class ScanWarning(Contract):
    path: Path
    message: str


class ScanResult(Contract):
    files: tuple[SourceSnapshot, ...]
    warnings: tuple[ScanWarning, ...] = ()


def _is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def scan(paths: list[str | Path] | tuple[str | Path, ...], *, recursive: bool = True,
         include_ancillary: bool = True) -> ScanResult:
    """Scan files/folders without following symlinks or mutating inputs."""
    found: dict[Path, SourceSnapshot] = {}
    warnings: list[ScanWarning] = []
    extensions = MEDIA_EXTENSIONS if include_ancillary else MEDIA_EXTENSIONS - ANCILLARY_EXTENSIONS

    def warn(path: Path, message: str) -> None:
        warnings.append(ScanWarning(path=path, message=message))

    def add(path: Path) -> None:
        if _is_link(path) or path.suffix.lower() not in extensions:
            return
        try:
            snapshot = SourceSnapshot.from_path(path)
            found[snapshot.path] = snapshot
        except (OSError, ValueError) as exc:
            warn(path, str(exc))

    for raw in paths:
        root = Path(raw).expanduser().absolute()
        try:
            if any(_is_link(part) for part in (root, *root.parents)):
                warn(root, "symlink or junction skipped")
            elif root.is_file():
                if not include_ancillary and root.suffix.lower() in ANCILLARY_EXTENSIONS:
                    warn(root, "standalone ancillary file must be configured separately from playable sources")
                elif root.suffix.lower() not in extensions:
                    warn(root, "unsupported extension")
                else:
                    add(root)
            elif root.is_dir():
                if recursive:
                    def onerror(exc: OSError) -> None:
                        warn(Path(exc.filename or root), str(exc))
                    for folder, dirs, files in os.walk(root, followlinks=False, onerror=onerror):
                        dirs[:] = sorted(d for d in dirs if not _is_link(Path(folder) / d))
                        for filename in sorted(files):
                            add(Path(folder) / filename)
                else:
                    for child in sorted(root.iterdir()):
                        if child.is_file():
                            add(child)
            else:
                warn(root, "not found or not a regular file/directory")
        except OSError as exc:
            warn(root, str(exc))

    return ScanResult(
        files=tuple(found[p] for p in sorted(found, key=lambda p: (str(p).casefold(), str(p)))),
        warnings=tuple(sorted(warnings, key=lambda w: (str(w.path), w.message))),
    )
