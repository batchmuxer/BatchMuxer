"""Explicit local-service settings and filesystem authorization."""
from __future__ import annotations

import json
import os
import secrets
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from threading import Lock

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
    desktop_key: str = ""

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


def private_token(data: Path, filename: str) -> str:
    path = data / filename
    if not path.exists():
        descriptor, temporary = tempfile.mkstemp(prefix=".token-", dir=data)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(secrets.token_urlsafe(32) + "\n")
            try:
                os.link(temporary, path)
            except FileExistsError:
                pass
        finally:
            Path(temporary).unlink(missing_ok=True)
    return path.read_text(encoding="utf-8").strip()


def desktop_settings(settings: Settings) -> Settings:
    guard = RootGuard(settings)
    guard.data.mkdir(parents=True, exist_ok=True, mode=0o700)
    return replace(settings, token=settings.token or private_token(guard.data, "access-token"),
                   desktop_key=private_token(guard.data, "desktop-key"))


class DesktopPaths:
    def __init__(self, data: Path):
        self.file = data / "desktop-paths.json"
        self.lock = Lock()
        self.directories: frozenset[Path] = frozenset()
        self.files: frozenset[Path] = frozenset()
        if self.file.exists():
            saved = json.loads(self.file.read_text(encoding="utf-8"))
            self.directories = frozenset(Path(path) for path in saved["directories"])
            self.files = frozenset(Path(path) for path in saved["files"])

    def add(self, paths: tuple[Path, ...], *, directories: bool) -> None:
        with self.lock:
            new_dirs = self.directories.union(paths) if directories else self.directories
            new_files = self.files if directories else self.files.union(paths)
            descriptor, temporary = tempfile.mkstemp(prefix=".desktop-paths-", dir=self.file.parent)
            try:
                with os.fdopen(descriptor, "w", encoding="utf-8") as out:
                    json.dump({"directories": sorted(map(str, new_dirs)), "files": sorted(map(str, new_files))}, out)
                os.replace(temporary, self.file)
            finally:
                Path(temporary).unlink(missing_ok=True)
            self.directories, self.files = new_dirs, new_files


class RootGuard:
    def __init__(self, settings: Settings):
        self.data = canonical(settings.data_dir)
        self.roots = tuple(canonical(p) for p in settings.roots)
        if not self.roots or any(not p.is_dir() for p in self.roots):
            raise StoreError("configure existing authorized media roots")
        if any(self.data.is_relative_to(p) or p.is_relative_to(self.data) for p in self.roots):
            raise StoreError("service data directory must be separate from media roots")
        self._desktop = DesktopPaths(self.data) if settings.desktop_key else None

    def add_desktop_paths(self, paths: tuple[Path, ...], *, directories: bool) -> tuple[Path, ...]:
        if self._desktop is None:
            raise StoreError("native selections are available only in the desktop service")
        selected = []
        for path in paths:
            if not path.is_absolute() or any(char in str(path) for char in "\x00\n\r"):
                raise StoreError("choose a valid absolute path")
            try:
                resolved = canonical(path.resolve(strict=True))
            except (OSError, ValueError, RuntimeError) as exc:
                raise StoreError("the chosen path is unavailable") from exc
            if self.data.is_relative_to(resolved) or resolved.is_relative_to(self.data):
                raise StoreError("choose media outside the BatchMuxer state directory")
            if not (resolved.is_dir() if directories else resolved.is_file()):
                raise StoreError("the chosen path has the wrong type")
            selected.append(resolved)
        result = tuple(dict.fromkeys(selected))
        self._desktop.add(result, directories=directories)
        return result

    def path(self, path: str | Path) -> Path:
        result = canonical(path)
        if any(result.is_relative_to(root) for root in self.roots):
            return result
        if self._desktop and not result.is_relative_to(self.data):
            if result in self._desktop.files and result.is_file():
                return result
            if any(result.is_relative_to(root) for root in self._desktop.directories):
                return result
        raise StoreError("path is outside configured media roots" if not self._desktop else "select this location in the desktop app first")

    def plan(self, plan: MuxPlan) -> None:
        for asset in plan.assets:
            self.path(asset.source.path)
        for job in plan.jobs:
            self.path(job.output_path)
            for attachment in job.attachments:
                self.path(attachment.source.path)
