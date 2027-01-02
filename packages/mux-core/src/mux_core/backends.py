"""External tool detection and safe process adapter."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Sequence

from .errors import BackendError
from .models import Contract

TOOLS: dict[str, tuple[str, ...]] = {
    "ffprobe": ("ffprobe",),
    "ffmpeg": ("ffmpeg",),
    "mkvmerge": ("mkvmerge",),
    "mkvpropedit": ("mkvpropedit",),
    "aria2": ("aria2c",),
    "7zip": ("7z", "7zz", "7za"),
}


class ToolStatus(Contract):
    name: str
    executable: str | None
    available: bool


def discover_tools() -> tuple[ToolStatus, ...]:
    statuses = []
    for name, aliases in TOOLS.items():
        executable = next((p for alias in aliases if (p := shutil.which(alias))), None)
        statuses.append(ToolStatus(name=name, executable=executable, available=executable is not None))
    return tuple(statuses)


def run_tool(args: Sequence[str], *, timeout: float = 30, stdin_text: str | None = None) -> str:
    if not args:
        raise ValueError("external tool requires an executable")
    try:
        result = subprocess.run(
            list(args), shell=False, capture_output=True,
            **({"input": stdin_text} if stdin_text is not None else {"stdin": subprocess.DEVNULL}),
            text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise BackendError(f"{args[0]} timed out after {timeout:g}s") from exc
    except OSError as exc:
        raise BackendError(f"cannot launch {args[0]}: {exc}") from exc
    if result.returncode:
        raise BackendError(f"{args[0]} failed (exit {result.returncode}): {result.stderr[-2000:].strip()}")
    return result.stdout
