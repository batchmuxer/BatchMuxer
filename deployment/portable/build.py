"""Stage a relocatable runtime or build the Ubuntu browser bundle.

Run with the workspace virtualenv Python. All inputs come from disk.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import time
import tomllib
from importlib.metadata import distribution
from pathlib import Path

from packaging.requirements import Requirement

REPO = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
LOADER = "ld-linux-x86-64.so.2"
PORTABLE_REVISION = 6
PYTHON_EXCLUDE = shutil.ignore_patterns("__pycache__", "*.pyc", "site-packages", "dist-packages",
                                        "test", "tests", "ensurepip", "idlelib", "tkinter", "turtledemo",
                                        "Scripts", "include", "libs", "tcl")
WINDOWS_TOOLS = {"ffmpeg": ("ffmpeg", "ffprobe"), "mkvtoolnix": ("mkvmerge", "mkvextract"),
                 "aria2": ("aria2c",), "7zip": ("7z",)}


def command(*args: str, cwd: Path = REPO) -> str:
    return subprocess.check_output(args, cwd=cwd, text=True)


def copy_python_packages(site: Path) -> list[Path]:
    requirements = command("uv", "export", "--offline", "--locked", "--no-dev", "--all-packages",
                           "--no-emit-workspace", "--no-hashes", "--format", "requirements-txt")
    extensions = []
    for line in requirements.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        requirement = Requirement(line)
        if requirement.marker and not requirement.marker.evaluate():
            continue
        installed = distribution(requirement.name)
        if installed.version not in requirement.specifier:
            raise SystemExit(f"Installed {requirement.name} {installed.version} differs from the lockfile.")
        for record in installed.files or ():
            if ".." in record.parts or record.is_absolute() or record.suffix == ".pyc":
                continue
            source = installed.locate_file(record)
            if not source.is_file():
                raise SystemExit(f"Missing installed file for {requirement.name}: {record}")
            target = site / record
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            if record.suffix == ".so":
                extensions.append(source)
    for package in ("core", "cli", "server"):
        source = REPO / "packages" / f"mux-{package}" / "src" / f"mux_{package}"
        shutil.copytree(source, site / source.name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    return extensions


def collect_libraries(inputs: list[Path], destination: Path) -> set[Path]:
    paths: dict[str, Path] = {}
    for binary in inputs:
        output = command("ldd", str(binary))
        for line in output.splitlines():
            if "=> not found" in line:
                raise SystemExit(f"Missing library for {binary}: {line.strip()}")
            match = re.match(r"\s*(?:(\S+)\s+=>\s+)?(/\S+)\s+\(", line)
            if not match:
                continue
            name, location = match.groups()
            source = Path(location).resolve(strict=True)
            name = name or Path(location).name
            if name in paths and paths[name] != source:
                raise SystemExit(f"Incompatible libraries named {name}: {paths[name]} and {source}")
            paths[name] = source
    for name, source in paths.items():
        shutil.copy2(source, destination / name)
    if LOADER not in paths:
        raise SystemExit("The Ubuntu dynamic loader could not be located.")
    return set(paths.values())


def write_script(path: Path, program: str) -> None:
    path.write_text("#!/bin/sh\nset -eu\n" + program, encoding="utf-8")
    path.chmod(0o755)


def notices(bundle: Path, binaries: list[Path], libraries: set[Path], sevenzip: Path | None) -> None:
    folder = bundle / "licenses" / "ubuntu"
    folder.mkdir(parents=True)
    paths = sorted(str(path) for path in {*binaries, *libraries})
    query = subprocess.run(["dpkg-query", "-S", *paths], capture_output=True, text=True, check=False)
    packages = {line.split(": ", 1)[0].split(":", 1)[0] for line in query.stdout.splitlines() if ": " in line}
    known = {"python3", "libc6"}
    if sevenzip is not None:
        known.update(("ffmpeg", "mkvtoolnix", "aria2", "7zip"))
    for name in sorted(packages | known):
        copyright_file = Path("/usr/share/doc") / name / "copyright"
        if name == "7zip" and sevenzip is not None and not copyright_file.is_file():
            copyright_file = sevenzip.parent.parent.parent / "share" / "doc" / "7zip" / "copyright"
        if copyright_file.is_file():
            shutil.copyfile(copyright_file, folder / name)
    manifest = subprocess.run(["dpkg-query", "-W", "-f=${binary:Package}\t${Version}\t${source:Package}\n", *sorted(packages)],
                              capture_output=True, text=True, check=False)
    (folder / "packages.tsv").write_text(
        "Binary package\tVersion\tSource package\n" + manifest.stdout, encoding="utf-8")


def build_linux(bundle: Path, sevenzip: Path | None) -> None:
    tools = {}
    if sevenzip is not None:
        for name in ("ffmpeg", "ffprobe", "mkvmerge", "mkvextract", "aria2c"):
            executable = shutil.which(name)
            if not executable:
                raise SystemExit(f"Install {name} to build the portable bundle.")
            tools[name] = Path(executable).resolve(strict=True)
        tools["7z"] = sevenzip
    libexec, libraries = bundle / "libexec", bundle / "lib"
    scripts, tool_scripts = bundle / "bin", bundle / "tools"
    for directory in (libexec, libraries, scripts):
        directory.mkdir(parents=True, exist_ok=True)
    if tools:
        tool_scripts.mkdir()

    base_python = Path(sys._base_executable).resolve(strict=True)
    stdlib = Path(sysconfig.get_path("stdlib"))
    python_home = bundle / "python"
    target_stdlib = python_home / "lib" / stdlib.name
    shutil.copytree(stdlib, target_stdlib, ignore=PYTHON_EXCLUDE)
    site = target_stdlib / "site-packages"
    site.mkdir()
    binaries = [base_python, *tools.values()]
    shutil.copy2(base_python, libexec / "python")
    for name, source in tools.items():
        shutil.copy2(source, libexec / name)
    plugin = sevenzip.with_name("7z.so") if sevenzip is not None else None
    if plugin is not None and plugin.is_file():
        shutil.copy2(plugin, libexec / "7z.so")
        binaries.append(plugin)
    extensions = copy_python_packages(site)
    dependencies = collect_libraries([*binaries, *stdlib.glob("lib-dynload/*.so"), *extensions], libraries)

    script_root = 'root=$(CDPATH= cd -P -- "$(dirname -- "$0")/.." && pwd)\n'
    for name in tools:
        write_script(tool_scripts / name, script_root +
                     f'exec "$root/lib/{LOADER}" --inhibit-cache --library-path "$root/lib" '
                     f'--argv0 "$root/libexec/{name}" "$root/libexec/{name}" "$@"\n')
    write_script(scripts / "python", script_root +
                 f'export PYTHONHOME="$root/python" PYTHONPATH="$root/python/lib/{stdlib.name}/site-packages"\n'
                 'export PYTHONNOUSERSITE=1 PYTHONSAFEPATH=1 PYTHONDONTWRITEBYTECODE=1\n'
                 'if [ -d "$root/tools" ]; then export PATH="$root/tools:$PATH"; fi\n'
                 'export SSL_CERT_FILE="${SSL_CERT_FILE:-$root/licenses/ca-certificates.crt}"\n'
                 f'exec "$root/lib/{LOADER}" --inhibit-cache --library-path "$root/lib" '
                 '--argv0 "$root/libexec/python" "$root/libexec/python" "$@"\n')
    write_script(bundle / "BatchMuxer",
                 'root=$(CDPATH= cd -P -- "$(dirname -- "$0")" && pwd)\n'
                 'exec "$root/bin/python" "$root/launch.py" "$@"\n')
    write_script(bundle / "batchmuxer",
                 'root=$(CDPATH= cd -P -- "$(dirname -- "$0")" && pwd)\n'
                 'exec "$root/bin/python" -m mux_cli.main "$@"\n')
    notices(bundle, binaries, dependencies, sevenzip)
    shutil.copyfile("/etc/ssl/certs/ca-certificates.crt", bundle / "licenses" / "ca-certificates.crt")


def build_windows(bundle: Path, tool_dirs: dict[str, Path]) -> None:
    python = bundle / "python"
    shutil.copytree(sys.base_prefix, python, ignore=PYTHON_EXCLUDE)
    if not (python / "python.exe").is_file() or not (python / "Lib").is_dir():
        raise SystemExit("Expected a complete relocatable Windows Python distribution. Use uv-managed Python.")
    copy_python_packages(python / "Lib" / "site-packages")

    for name, source in tool_dirs.items():
        target = bundle / "tools" / name
        target.mkdir(parents=True)
        for tool in WINDOWS_TOOLS[name]:
            candidates = [source / f"{tool}.exe"]
            if tool == "7z":
                candidates.extend((source / "7za.exe", source / "7zz.exe"))
            executable = next((path for path in candidates if path.is_file()), None)
            if executable is None:
                raise SystemExit(f"Missing {tool}.exe in {source}")
            shutil.copy2(executable, target / f"{tool}.exe")
        for library in source.glob("*.dll"):
            shutil.copy2(library, target)
        for directory in (source, source.parent):
            for notice in directory.iterdir():
                if notice.is_file() and notice.name.lower().startswith(("license", "copying", "readme", "copyright")):
                    destination = bundle / "licenses" / name / notice.name
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(notice, destination)


def finish_runtime(bundle: Path, release: str) -> None:
    shutil.copy2(HERE / "launch.py", bundle / "launch.py")
    shutil.copytree(REPO / "apps/frontend/dist", bundle / "web")
    (bundle / "VERSION").write_text(f"{release}\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sevenzip", type=Path, help="Path to the installed 7-Zip ELF binary")
    parser.add_argument("--out", type=Path, default=REPO / "dist")
    parser.add_argument("--stage", type=Path, help="Stage a runtime in a new directory for the native desktop bundle")
    parser.add_argument("--without-tools", action="store_true", help="Stage a lightweight installer runtime that uses tools on PATH")
    for name in WINDOWS_TOOLS:
        parser.add_argument(f"--{name}-dir", type=Path, help=f"Directory containing the Windows {name} executables")
    args = parser.parse_args()
    if platform.machine().lower() not in ("x86_64", "amd64"):
        parser.error("this build supports x86-64 hosts")
    if not (REPO / "apps/frontend/dist/index.html").is_file():
        parser.error("build the frontend with the installed Node dependencies first")
    version = tomllib.loads((REPO / "pyproject.toml").read_text())["project"]["version"]
    release = f"{version}-r{PORTABLE_REVISION}"

    if args.stage and args.stage.exists():
        parser.error("the runtime staging directory must be new")
    if args.without_tools and not args.stage:
        parser.error("--without-tools requires --stage")
    if sys.platform == "win32":
        tool_dirs = {} if args.without_tools else {name: getattr(args, f"{name}_dir") for name in WINDOWS_TOOLS}
        if not args.stage or any(path is None or not path.is_dir() for path in tool_dirs.values()):
            parser.error("Windows staging requires --stage and the four Windows tool directories")
        args.stage.parent.mkdir(parents=True, exist_ok=True)
        build_windows(args.stage, tool_dirs)
        finish_runtime(args.stage, release)
        return
    if sys.platform != "linux" or platform.freedesktop_os_release().get("ID") != "ubuntu":
        parser.error("this build supports Ubuntu and Windows")
    sevenzip = None
    if not args.without_tools:
        sevenzip = args.sevenzip or next((path for path in (Path("/usr/lib/7zip/7z"), Path("/usr/bin/7zz")) if path.is_file()), None)
        if sevenzip is None or not sevenzip.is_file():
            parser.error("give the path to an existing 7-Zip ELF binary with --sevenzip")
        sevenzip = sevenzip.resolve(strict=True)
    if args.stage:
        build_linux(args.stage, sevenzip)
        finish_runtime(args.stage, release)
        return

    name = f"BatchMuxer-{release}-ubuntu-x86_64"
    destination = args.out.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    archive = destination / (name + ".tar.xz")
    with tempfile.TemporaryDirectory(prefix="batchmuxer-portable-", dir=destination) as work:
        stage = Path(work)
        bundle = stage / name
        build_linux(bundle, sevenzip)
        finish_runtime(bundle, release)
        shutil.copy2(REPO / "README.md", bundle / "README.md")
        shutil.copy2(REPO / "apps/frontend/src/assets/batchmuxer-logo.png", bundle / "logo.png")
        draft = stage / archive.name
        archive_time = int(os.environ.get("SOURCE_DATE_EPOCH", str(int(time.time()))))
        subprocess.run(["tar", "--use-compress-program=xz -T2 -3", "--clamp-mtime",
                        f"--mtime=@{archive_time}", "-cf", str(draft), "-C", work, name], check=True)
        os.replace(draft, archive)
    with archive.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    archive.with_suffix(archive.suffix + ".sha256").write_text(f"{digest}  {archive.name}\n")
    print(archive)


if __name__ == "__main__":
    main()
