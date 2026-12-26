"""Read-only command-line entry points."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from mux_core import __version__
from mux_core.backends import discover_tools
from mux_core.discovery import scan as scan_paths
from mux_core.errors import BatchMuxerError
from mux_core.probing import probe as probe_file

app = typer.Typer(no_args_is_help=True, help="BatchMuxer — read-only foundation")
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


if __name__ == "__main__":
    app()
