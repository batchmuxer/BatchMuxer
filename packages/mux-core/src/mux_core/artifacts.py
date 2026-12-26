"""Durable non-replacing JSON artifacts for local approval and execution reports."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

from .models import Contract


def write_new_json(path: str | Path, value: Contract) -> Path:
    path = Path(path).expanduser().absolute()
    if not path.parent.is_dir():
        raise ValueError("artifact parent directory must exist")
    fd, name = tempfile.mkstemp(prefix=".batchmuxer-artifact-", dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(value.model_dump_json(indent=2) + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.link(temp, path)
        return path
    finally:
        temp.unlink(missing_ok=True)
