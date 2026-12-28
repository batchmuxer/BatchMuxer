"""Local inspection and explicit acquisition command-line entry points."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from pydantic import TypeAdapter, ValidationError

import typer
from rich.console import Console
from rich.table import Table

from mux_core import __version__
from mux_core.backends import discover_tools
from mux_core.acquisition import AcquisitionLimits, acquire_archive, acquire_local, acquire_url
from mux_core.documents import read_document, render_document
from mux_core.drafts import WorkspaceDocument, draft_inventory
from mux_core.inspection import Inspection, inspect_inventory, inspect_session
from mux_core.matching import EpisodeKey, MatchOptions
from mux_core.models import ExternalAttachment, MuxPlan, PlanApproval, SessionKind, SourceSnapshot, TrackChoice
from mux_core.artifacts import write_new_json
from mux_core.execution import execute_job
from mux_core.metadata import MetadataBundle, search_tvmaze, tvmaze_metadata
from mux_core.output import OutputNaming, materialize_plan
from mux_core.planning import approve_plan, plan_digest
from mux_core.storage import Store
from mux_core.scheduler import Scheduler
from mux_core.selection import EpisodeOverride, SeasonAmbiguityPolicy, SelectionPreview, SelectionTemplate, derive_template, preview_selection, resolve_choices
from mux_core.discovery import scan as scan_paths
from mux_core.errors import BatchMuxerError
from mux_core.probing import probe as probe_file

app = typer.Typer(no_args_is_help=True, help="BatchMuxer — approved batch Matroska authoring")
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
    recursive: Annotated[bool, typer.Option("--recursive/--no-recursive")] = True,
) -> None:
    """Scan, probe and match media in one assigned movie/series session."""
    try:
        match_options = MatchOptions.model_validate(read_document(options)) if options else None
        result = inspect_session(paths, name=name, kind=kind, options=match_options, timeout=timeout, recursive=recursive)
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
    season_policies: Annotated[Path | None, typer.Option(help="JSON/YAML array of season ambiguity policies")] = None,
) -> None:
    """Resolve portable rules into concrete per-group tracks; never mux."""
    try:
        inspection = Inspection.model_validate(read_document(report))
        rules = SelectionTemplate.model_validate(read_document(template))
        edits = TypeAdapter(tuple[EpisodeOverride, ...]).validate_python(read_document(overrides)) if overrides else ()
        policies = TypeAdapter(tuple[SeasonAmbiguityPolicy, ...]).validate_python(
            read_document(season_policies)) if season_policies else ()
        result = preview_selection(inspection.matches, rules, edits, inspection_warnings=inspection.warnings,
                                   season_policies=policies)
        typer.echo(result.model_dump_json(indent=2))
        if not result.ready:
            raise typer.Exit(2)
    except (BatchMuxerError, ValidationError, ValueError) as exc:
        _report_error(exc)


@app.command("metadata-search")
def metadata_search(query: str, allow_network: Annotated[bool, typer.Option("--allow-network")] = False) -> None:
    """Search TVmaze series; explicit network opt-in required."""
    import json
    try:
        typer.echo(json.dumps([x.model_dump(mode="json") for x in search_tvmaze(query, allow_network=allow_network)], indent=2))
    except (BatchMuxerError, ValidationError, ValueError) as exc:
        _report_error(exc)


@app.command("metadata-resolve")
def metadata_resolve(show_id: int, report: Path,
                     allow_network: Annotated[bool, typer.Option("--allow-network")] = False) -> None:
    """Resolve TVmaze series and episode titles for a matched session."""
    try:
        inspection = Inspection.model_validate(read_document(report))
        episodes = tuple(g.episode for g in inspection.matches.groups if g.episode)
        result = tvmaze_metadata(show_id, episodes, allow_network=allow_network)
        typer.echo(result.model_dump_json(indent=2))
    except (BatchMuxerError, ValidationError, ValueError) as exc:
        _report_error(exc)


@app.command("plan")
def plan_command(
    report: Path, preview_file: Path,
    output_dir: Annotated[Path, typer.Option()],
    metadata: Annotated[Path | None, typer.Option()] = None,
    pattern: Annotated[str | None, typer.Option()] = None,
    directory_pattern: Annotated[str | None, typer.Option(help="Relative directory template")] = None,
    filename_separator: Annotated[str | None, typer.Option(help="Replace spaces in title tokens with a separator")] = None,
    attachments: Annotated[Path | None, typer.Option(help="JSON/YAML ExternalAttachment array")] = None,
    standalone: Annotated[bool, typer.Option(help="Write one native file per selected audio or subtitle stream")] = False,
    standalone_tracks: Annotated[Literal["both", "audio", "subtitle"], typer.Option(help="Track types for standalone output")] = "both",
) -> None:
    """Materialize an immutable reviewable plan without creating media."""
    try:
        inspection = Inspection.model_validate(read_document(report))
        selected = SelectionPreview.model_validate(read_document(preview_file))
        info = MetadataBundle.model_validate(read_document(metadata)) if metadata else None
        extra = TypeAdapter(tuple[ExternalAttachment, ...]).validate_python(read_document(attachments)) if attachments and not standalone else ()
        naming = None
        if standalone or directory_pattern or filename_separator:
            naming = OutputNaming(directory_pattern=directory_pattern, separator=filename_separator,
                                  mode="standalone" if standalone else "matroska", standalone_tracks=standalone_tracks)
        plan = materialize_plan(inspection, selected, output_dir=output_dir, metadata=info,
                                pattern=pattern, naming=naming, attachments=extra)
        typer.echo(plan.model_dump_json(indent=2))
    except (BatchMuxerError, ValidationError, ValueError, OSError) as exc:
        _report_error(exc)


@app.command("review-settings")
def review_settings(settings_file: Path) -> None:
    """Read exported settings, inspect sources and print a reviewable output plan."""
    try:
        settings = WorkspaceDocument.model_validate(read_document(settings_file)).settings
        if not settings.sources or not settings.choices or settings.destination is None:
            raise ValueError("settings need sources, selected tracks and a destination")
        report = inspect_inventory(draft_inventory(settings), name=settings.name, kind=settings.kind,
                                   options=settings.match_options)
        selected, _ = resolve_choices(report.matches, name=settings.name, reference=settings.reference,
                                      choices=settings.choices, overrides=settings.overrides,
                                      season_policies=settings.season_policies, inspection_warnings=report.warnings)
        attachments = () if settings.naming and settings.naming.mode == "standalone" else tuple(
            ExternalAttachment(source=SourceSnapshot.from_path(item.path), name=item.name,
                               mime_type=item.mime_type, description=item.description) for item in settings.attachments)
        plan = materialize_plan(report, selected, output_dir=settings.destination, metadata=settings.metadata,
                                pattern=settings.pattern, naming=settings.naming, attachments=attachments)
        typer.echo(plan.model_dump_json(indent=2))
    except (BatchMuxerError, ValidationError, ValueError, OSError) as exc:
        _report_error(exc)


@app.command("approve")
def approve_command(plan_file: Path, approved_by: Annotated[str, typer.Option()],
                    out: Annotated[Path, typer.Option(help="New approval JSON file")],
                    confirm: Annotated[bool, typer.Option("--confirm")] = False) -> None:
    """Record explicit approval of this exact immutable plan."""
    try:
        plan = MuxPlan.model_validate(read_document(plan_file))
        approval = approve_plan(plan, approved_by=approved_by, confirm=confirm)
        write_new_json(out, approval)
        typer.echo(approval.model_dump_json(indent=2))
    except (BatchMuxerError, ValidationError, ValueError, OSError) as exc:
        _report_error(exc)


@app.command("execute")
def execute_command(plan_file: Path, approval_file: Path,
                    artifacts: Annotated[Path, typer.Option()],
                    job_id: Annotated[UUID | None, typer.Option()] = None,
                    timeout: Annotated[float, typer.Option(min=1, max=86400)] = 7200) -> None:
    """Execute approved jobs sequentially; never replace an existing output."""
    import json
    try:
        plan = MuxPlan.model_validate(read_document(plan_file))
        approval = PlanApproval.model_validate(read_document(approval_file))
        chosen = [job_id] if job_id else [j.id for j in plan.jobs]
        results = []
        for identifier in chosen:
            result = execute_job(plan, approval, identifier, artifact_root=artifacts, timeout=timeout,
                                 on_progress=lambda p: error_console.print(f"{p.percent}% {p.message}", markup=False))
            results.append(result)
            if result.state != "succeeded":
                break
        typer.echo(json.dumps([r.model_dump(mode="json") for r in results], indent=2))
        if any(r.state != "succeeded" for r in results):
            raise typer.Exit(2)
    except (BatchMuxerError, ValidationError, ValueError, OSError) as exc:
        _report_error(exc)


@app.command("queue-submit")
def queue_submit(plan_file: Path, database: Annotated[Path, typer.Option()],
                 approved_by: Annotated[str, typer.Option()], confirm: Annotated[bool, typer.Option("--confirm")] = False) -> None:
    """Explicitly approve and enqueue a local plan in SQLite."""
    import json
    db = None
    try:
        if not confirm:
            raise BatchMuxerError("explicit confirmation is required")
        plan = MuxPlan.model_validate(read_document(plan_file))
        db = Store(database)
        stored = db.save_plan(plan)
        db.approve(plan.id, digest=stored.digest, approved_by=approved_by, confirm=confirm)
        typer.echo(json.dumps([x.model_dump(mode="json") for x in db.enqueue(plan.id)], indent=2))
    except (BatchMuxerError, ValidationError, ValueError, OSError) as exc:
        _report_error(exc)
    finally:
        if db:
            db.close()


@app.command("jobs")
def jobs_command(database: Annotated[Path, typer.Option()]) -> None:
    """List persisted jobs and states."""
    import json
    db = Store(database)
    try:
        typer.echo(json.dumps([x.model_dump(mode="json") for x in db.jobs()], indent=2))
    finally:
        db.close()


@app.command("cancel-job")
def cancel_job(identifier: UUID, database: Annotated[Path, typer.Option()]) -> None:
    """Request cancellation of a queued/running job."""
    db = Store(database)
    try:
        typer.echo(db.cancel(identifier).model_dump_json(indent=2))
    except BatchMuxerError as exc:
        _report_error(exc)
    finally:
        db.close()


@app.command("worker")
def worker(database: Annotated[Path, typer.Option()], artifacts: Annotated[Path, typer.Option()],
           workers: Annotated[int, typer.Option(min=1, max=4)] = 1) -> None:
    """Run one local scheduler instance (Ctrl+C stops it)."""
    import time
    db = Store(database)
    scheduler = Scheduler(db, artifacts, workers=workers)
    try:
        scheduler.start()
        error_console.print("Worker running. Ctrl+C to stop.")
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        scheduler.stop()
        db.close()


if __name__ == "__main__":
    app()
