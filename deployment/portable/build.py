"""Stage the shared Desktop and WebUI runtime for both release formats.

Run with the workspace virtualenv Python. All inputs come from disk.
"""
from __future__ import annotations

import argparse
import json
import platform
import re
import shutil
import subprocess
import sys
import sysconfig
from importlib.metadata import distribution
from pathlib import Path

from packaging.requirements import Requirement

REPO = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
LOADER = "ld-linux-x86-64.so.2"
PYTHON_EXCLUDE = shutil.ignore_patterns(
    "__pycache__", "*.pyc", "*.pdb", "site-packages", "dist-packages",
    "test", "tests", "ensurepip", "idlelib", "tkinter", "turtledemo",
    "Scripts", "include", "libs", "tcl", "config-*",
)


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
            if ".." in record.parts or record.is_absolute() or record.suffix in (".pyc", ".pdb"):
                continue
            source = installed.locate_file(record)
            if not source.is_file():
                raise SystemExit(f"Missing installed file for {requirement.name}: {record}")
            target = site / record
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            if record.suffix == ".so":
                extensions.append(target)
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


def notices(bundle: Path, binaries: list[Path], libraries: set[Path]) -> None:
    folder = bundle / "licenses" / "ubuntu"
    folder.mkdir(parents=True)
    paths = sorted(str(path) for path in {*binaries, *libraries})
    query = subprocess.run(["dpkg-query", "-S", *paths], capture_output=True, text=True, check=False)
    packages = {line.split(": ", 1)[0].split(":", 1)[0] for line in query.stdout.splitlines() if ": " in line}
    known = {"python3", "libc6"}
    for name in sorted(packages | known):
        copyright_file = Path("/usr/share/doc") / name / "copyright"
        if copyright_file.is_file():
            shutil.copyfile(copyright_file, folder / name)
    manifest = subprocess.run(["dpkg-query", "-W", "-f=${binary:Package}\t${Version}\t${source:Package}\n", *sorted(packages)],
                              capture_output=True, text=True, check=False)
    (folder / "packages.tsv").write_text(
        "Binary package\tVersion\tSource package\n" + manifest.stdout, encoding="utf-8")


def build_linux(bundle: Path) -> None:
    libexec, libraries, scripts = bundle / "libexec", bundle / "lib", bundle / "bin"
    for directory in (libexec, libraries, scripts):
        directory.mkdir(parents=True, exist_ok=True)

    base_python = Path(sys._base_executable).resolve(strict=True)
    stdlib = Path(sysconfig.get_path("stdlib"))
    python_home = bundle / "python"
    target_stdlib = python_home / "lib" / stdlib.name
    shutil.copytree(stdlib, target_stdlib, ignore=PYTHON_EXCLUDE)
    site = target_stdlib / "site-packages"
    site.mkdir()
    shutil.copy2(base_python, libexec / "python")
    extensions = copy_python_packages(site)
    dependencies = collect_libraries([base_python, *stdlib.glob("lib-dynload/*.so"), *extensions], libraries)
    if extensions:
        subprocess.run(["strip", "--strip-debug", *extensions], check=True)

    script_root = 'root=$(CDPATH= cd -P -- "$(dirname -- "$0")/.." && pwd)\n'
    write_script(scripts / "python", script_root +
                 f'export PYTHONHOME="$root/python" PYTHONPATH="$root/python/lib/{stdlib.name}/site-packages"\n'
                 'export PYTHONNOUSERSITE=1 PYTHONSAFEPATH=1 PYTHONDONTWRITEBYTECODE=1\n'
                 'export SSL_CERT_FILE="${SSL_CERT_FILE:-$root/licenses/ca-certificates.crt}"\n'
                 f'exec "$root/lib/{LOADER}" --inhibit-cache --library-path "$root/lib" '
                 '--argv0 "$root/libexec/python" "$root/libexec/python" "$@"\n')
    write_script(bundle / "batchmuxer",
                 'root=$(CDPATH= cd -P -- "$(dirname -- "$0")" && pwd)\n'
                 'exec "$root/bin/python" -m mux_cli.main "$@"\n')
    notices(bundle, [base_python], dependencies)
    shutil.copyfile("/etc/ssl/certs/ca-certificates.crt", bundle / "licenses" / "ca-certificates.crt")


def build_windows(bundle: Path) -> None:
    python = bundle / "python"
    shutil.copytree(sys.base_prefix, python, ignore=PYTHON_EXCLUDE)
    if not (python / "python.exe").is_file() or not (python / "Lib").is_dir():
        raise SystemExit("Expected a complete relocatable Windows Python distribution. Use uv-managed Python.")
    copy_python_packages(python / "Lib" / "site-packages")


def finish_runtime(bundle: Path, release: str) -> None:
    shutil.copy2(HERE / "launch.py", bundle / "launch.py")
    shutil.copytree(REPO / "apps/frontend/dist", bundle / "web")
    (bundle / "VERSION").write_text(f"{release}\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, required=True, help="Stage the shared runtime in a new directory")
    args = parser.parse_args()
    if platform.machine().lower() not in ("x86_64", "amd64"):
        parser.error("this build supports x86-64 hosts")
    if not (REPO / "apps/frontend/dist/index.html").is_file():
        parser.error("build the frontend with the installed Node dependencies first")
    if args.stage.exists():
        parser.error("the runtime staging directory must be new")
    if sys.platform == "win32":
        build_windows(args.stage)
    elif sys.platform == "linux" and platform.freedesktop_os_release().get("ID") == "ubuntu":
        build_linux(args.stage)
    else:
        parser.error("this build supports Ubuntu and Windows")
    release = json.loads((REPO / "apps/desktop/src-tauri/tauri.release.conf.json").read_text(encoding="utf-8"))["version"]
    finish_runtime(args.stage, release)


if __name__ == "__main__":
    main()
