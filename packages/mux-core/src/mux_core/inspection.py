"""Compose discovery, probing and matching for local CLI/library workflows."""
from __future__ import annotations

from pathlib import Path

from pydantic import model_validator

from .discovery import ScanResult, ScanWarning, scan
from .errors import BackendError
from .matching import MatchOptions, MatchResult, match_session
from .models import Contract, MediaAsset, Session, SessionKind
from .probing import probe


class Inspection(Contract):
    session: Session
    matches: MatchResult
    warnings: tuple[ScanWarning, ...] = ()

    @model_validator(mode="after")
    def consistent(self) -> Inspection:
        if self.session.id != self.matches.session_id or self.session.kind != self.matches.kind:
            raise ValueError("match report does not belong to session")
        source_map = {s.path: s for s in self.session.sources}
        grouped = {a.source.path: a.source for g in self.matches.groups for a in g.assets}
        unresolved = {i.source_path for i in self.matches.issues if i.source_path is not None}
        if any(source_map.get(p) != s for p, s in grouped.items()) or unresolved - set(source_map) or unresolved.intersection(grouped):
            raise ValueError("matched assets/issues do not belong to session sources")
        if set(source_map) - set(grouped) - unresolved:
            raise ValueError("session sources missing from matching report")
        return self


def inspect_session(paths: list[str | Path] | tuple[str | Path, ...], *, name: str, kind: SessionKind,
                    options: MatchOptions | None = None, timeout: float = 30, recursive: bool = True) -> Inspection:
    return inspect_inventory(scan(paths, recursive=recursive, include_ancillary=False), name=name, kind=kind,
                             options=options, timeout=timeout)


def inspect_inventory(inventory: ScanResult, *, name: str, kind: SessionKind, options: MatchOptions | None = None,
                      timeout: float = 30) -> Inspection:
    session = Session(name=name, kind=kind, sources=inventory.files)
    warnings = list(inventory.warnings)
    assets: list[MediaAsset] = []
    for snapshot in session.sources:
        try:
            asset = probe(snapshot.path, timeout=timeout)
            if asset.source != snapshot:
                raise BackendError("source changed since discovery")
            assets.append(asset)
        except BackendError as exc:
            warnings.append(ScanWarning(path=snapshot.path, message=str(exc)))
    return Inspection(session=session, matches=match_session(session, assets, options), warnings=tuple(warnings))
