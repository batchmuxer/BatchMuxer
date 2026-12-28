"""Explicit local-service settings and filesystem authorization."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from mux_core.errors import StoreError
from mux_core.models import MuxPlan


def canonical(path: str | Path) -> Path:
    raw = Path(path).expanduser().absolute()
    try:
        if raw.resolve() != raw or any(p.is_symlink() or p.is_junction() for p in (raw, *raw.parents)):
            raise StoreError("symlink/junction aliases are not authorized")
    except (OSError, RuntimeError) as exc:
        raise StoreError("invalid filesystem path") from exc
    return raw


@dataclass(frozen=True)
class Settings:
    token: str = ""
    roots: tuple[Path, ...] = ()
    data_dir: Path = Path.home() / ".batchmuxer"
    workers: int = 1
    allow_network: bool = False
    allow_tvmaze: bool = True
    frontend: Path | None = None

    @classmethod
    def from_env(cls) -> Settings:
        default_frontend = Path(__file__).resolve().parents[4] / "apps/frontend/dist"
        frontend = os.getenv("BATCHMUXER_FRONTEND")
        return cls(token=os.getenv("BATCHMUXER_TOKEN", ""),
                   roots=tuple(Path(p) for p in os.getenv("BATCHMUXER_ROOTS", "").split(os.pathsep) if p),
                   data_dir=Path(os.getenv("BATCHMUXER_DATA_DIR", str(Path.home() / ".batchmuxer"))),
                   workers=int(os.getenv("BATCHMUXER_WORKERS", "1")),
                   allow_network=os.getenv("BATCHMUXER_ALLOW_NETWORK", "0") == "1",
                   allow_tvmaze=os.getenv("BATCHMUXER_ALLOW_TVMAZE", "1") == "1",
                   frontend=Path(frontend) if frontend else default_frontend if default_frontend.is_dir() else None)


class RootGuard:
    def __init__(self, settings: Settings):
        self.data = canonical(settings.data_dir)
        self.roots = tuple(canonical(p) for p in settings.roots)
        if not self.roots or any(not p.is_dir() for p in self.roots):
            raise StoreError("configure existing authorized media roots")
        if any(self.data.is_relative_to(p) or p.is_relative_to(self.data) for p in self.roots):
            raise StoreError("service data directory must be separate from media roots")

    def path(self, path: str | Path) -> Path:
        result = canonical(path)
        if not any(result.is_relative_to(root) for root in self.roots):
            raise StoreError("path is outside configured media roots")
        return result

    def plan(self, plan: MuxPlan) -> None:
        for asset in plan.assets:
            self.path(asset.source.path)
        for job in plan.jobs:
            self.path(job.output_path)
            for attachment in job.attachments:
                self.path(attachment.source.path)
