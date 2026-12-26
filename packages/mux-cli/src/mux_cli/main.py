"""Local inspection and explicit acquisition command-line entry points."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

from pydantic import TypeAdapter, ValidationError

import typer
from rich.console import Console
from rich.table import Table

from mux_core import __version__
from mux_core.backends import discover_tools
from mux_core.acquisition import AcquisitionLimits, acquire_archive, acquire_local, acquire_url
from mux_core.documents import read_document, render_document
from mux_core.inspection import Inspection, inspect_session
from mux_core.matching import EpisodeKey, MatchOptions
from mux_core.models import SessionKind, TrackChoice
from mux_core.selection import EpisodeOverride, SelectionTemplate, derive_template, preview_selection
from mux_core.discovery import scan as scan_paths
from mux_core.errors import BatchMuxerError
from mux_core.probing import probe as probe_file

app = typer.Typer(no_args_is_help=True, help="BatchMuxer — acquisition and selection preview")
error_console = Console(stderr=True)


@app.command()
def version() -> None:
    """Show the engine version."""
    typer.echo(__version__)


@app.command()
def doctor() -> None:
    """Check required and optional external tools."""
    table = Table("Tool", "Available", "Executable")
    for tool in discover_tools():
        table.add_row(tool.name, "yes" if tool.available else "no", tool.executable or "not on PATH")
    Console().print(table)


@app.command()
def scan(
    paths: Annotated[list[Path], typer.Argument(help="Local files or directories")],
    recursive: Annotated[bool, typer.Option("--recursive/--no-recursive")] = True,
) -> None:
    """Inventory supported local media without modifying inputs."""
    typer.echo(scan_paths(paths, recursive=recursive).model_dump_json(indent=2))


@app.command()
def probe(
    path: Path,
    timeout: Annotated[float, typer.Option(min=0.1, max=600)] = 30,
) -> None:
    """Read FFprobe stream metadata as JSON."""
    try:
        typer.echo(probe_file(path, timeout=timeout).model_dump_json(indent=2))
    except BatchMuxerError as exc:
        error_console.print(f"Error: {exc}", markup=False)
        raise typer.Exit(1) from exc


def _report_error(exc: Exception) -> None:
    error_console.print(f"Error: {exc}", markup=False)
    raise typer.Exit(1) from exc


@app.command("acquire-local")
def local(
    paths: Annotated[list[Path], typer.Argument(help="Local files or directories")],
    recursive: Annotated[bool, typer.Option("--recursive/--no-recursive")] = True,
) -> None:
    """Register local media read-only."""
    typer.echo(acquire_local(paths, recursive=recursive).model_dump_json(indent=2))


@app.command("acquire-archive")
def archive(
    path: Path,
    workspace: Annotated[Path, typer.Option(help="Existing staging workspace")],
    backend: Annotated[str, typer.Option(help="auto, 7zip or zip")] = "auto",
    max_bytes: Annotated[int, typer.Option(min=1)] = 100 * 1024**3,
    max_file_bytes: Annotated[int, typer.Option(min=1)] = 50 * 1024**3,
    max_members: Annotated[int, typer.Option(min=1, max=1_000_000)] = 10_000,
    timeout: Annotated[float, typer.Option(min=0.1, max=86_400)] = 1800,
) -> None:
    """Extract a validated archive to a new isolated staging directory."""
    try:
        limits = AcquisitionLimits(max_bytes=max_bytes, max_file_bytes=max_file_bytes,
                                   max_members=max_members, timeout=timeout)
        typer.echo(acquire_archive(path, workspace=workspace, backend=backend, limits=limits).model_dump_json(indent=2))
    except (BatchMuxerError, ValidationError) as exc:
        _report_error(exc)


@app.command("acquire-url")
def download(
    url: str,
    filename: Annotated[str, typer.Option(help="Explicit destination basename")],
    workspace: Annotated[Path, typer.Option(help="Existing staging workspace")],
    allow_network: Annotated[bool, typer.Option("--allow-network")] = False,
    backend: Annotated[str, typer.Option(help="auto, aria2 or http")] = "auto",
    max_bytes: Annotated[int, typer.Option(min=1)] = 50 * 1024**3,
    timeout: Annotated[float, typer.Option(min=0.1, max=86_400)] = 1800,
) -> None:
    """Acquire an explicit HTTP(S) URL; no automatic extraction."""
    try:
        limits = AcquisitionLimits(max_bytes=max_bytes, max_file_bytes=max_bytes, timeout=timeout)
        result = acquire_url(url, filename=filename, workspace=workspace, allow_network=allow_network,
                             backend=backend, limits=limits)
        typer.echo(result.model_dump_json(indent=2))
    except (BatchMuxerError, ValidationError) as exc:
        _report_error(exc)


@app.command("match")
def match(
    paths: Annotated[list[Path], typer.Argument(help="Media paths in this session")],
    kind: Annotated[SessionKind, typer.Option()],
    name: Annotated[str, typer.Option()],
    options: Annotated[Path | None, typer.Option(help="JSON/YAML MatchOptions document")] = None,
    timeout: Annotated[float, typer.Option(min=0.1, max=600)] = 30,
) -> None:
    """Scan, probe and match media in one assigned movie/series session."""
    try:
        match_options = MatchOptions.model_validate(read_document(options)) if options else None
        result = inspect_session(paths, name=name, kind=kind, options=match_options, timeout=timeout)
        typer.echo(result.model_dump_json(indent=2))
    except (BatchMuxerError, ValidationError, ValueError) as exc:
        _report_error(exc)


@app.command("template-create")
def template_create(
    report: Path,
    choices: Annotated[Path, typer.Option(help="JSON/YAML array of explicit TrackChoice objects")],
    name: Annotated[str, typer.Option()],
    reference: Annotated[str | None, typer.Option(help="Series reference, e.g. S01E01")] = None,
    format: Annotated[str, typer.Option(help="json or yaml")] = "yaml",
) -> None:
    """Derive semantic track rules from concrete reference-group choices."""
    try:
        inspection = Inspection.model_validate(read_document(report))
        selected = TypeAdapter(tuple[TrackChoice, ...]).validate_python(read_document(choices))
        key = EpisodeKey.parse(reference) if reference else None
        template = derive_template(inspection.matches, name=name, reference=key, choices=selected)
        typer.echo(render_document(template, format=format))
    except (BatchMuxerError, ValidationError, ValueError) as exc:
        _report_error(exc)


@app.command("preview")
def preview(
    report: Path,
    template: Path,
    overrides: Annotated[Path | None, typer.Option(help="JSON/YAML array of EpisodeOverride objects")] = None,
) -> None:
    """Resolve portable rules into concrete per-group tracks; never mux."""
    try:
        inspection = Inspection.model_validate(read_document(report))
        rules = SelectionTemplate.model_validate(read_document(template))
        edits = TypeAdapter(tuple[EpisodeOverride, ...]).validate_python(read_document(overrides)) if overrides else ()
        result = preview_selection(inspection.matches, rules, edits, inspection_warnings=inspection.warnings)
        typer.echo(result.model_dump_json(indent=2))
        if not result.ready:
            raise typer.Exit(2)
    except (BatchMuxerError, ValidationError, ValueError) as exc:
        _report_error(exc)


if __name__ == "__main__":
    app()
