"""Collect the installer and portable archive with the same Desktop and WebUI payload."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TAURI = REPO / "apps/desktop/src-tauri"


def collect(target: Path, runtime: Path, output: Path) -> tuple[Path, Path]:
    release_config = json.loads((TAURI / "tauri.release.conf.json").read_text(encoding="utf-8"))
    version = release_config["version"]
    if not (runtime / "web/index.html").is_file() or (runtime / "tools").exists():
        raise SystemExit(f"Stage the shared runtime with WebUI and without media tools under {runtime}")
    if (runtime / "VERSION").read_text(encoding="utf-8").strip() != version:
        raise SystemExit(f"The runtime under {runtime} must match release {version}")
    windows = os.name == "nt"
    system = "windows" if windows else "linux"
    executable = "BatchMuxer.exe" if windows else "BatchMuxer"
    bundle = f"BatchMuxer-{version}-{system}-x86_64"
    installer_glob = f"nsis/*_{version}_*-setup.exe" if windows else f"deb/*_{version}_*.deb"
    installers = list((target / "release/bundle").glob(installer_glob))
    if len(installers) != 1:
        raise SystemExit(f"Expected one installer matching {installer_glob} in {target / 'release/bundle'}")
    output.mkdir(parents=True, exist_ok=True)
    installer = output / (bundle + ("-setup.exe" if windows else ".deb"))
    archive = output / (bundle + ("-portable.zip" if windows else "-portable.tar.xz"))
    with tempfile.TemporaryDirectory(prefix="batchmuxer-desktop-", dir=output) as temporary:
        parent = Path(temporary)
        portable = parent / (bundle + "-portable")
        portable.mkdir()
        shutil.copy2(target / "release" / ("batchmuxer-desktop.exe" if windows else "batchmuxer-desktop"),
                     portable / executable)
        shutil.copytree(runtime, portable / "batchmuxer-runtime")
        (portable / "PORTABLE").write_text("Store BatchMuxer state beside this launcher.\n", encoding="utf-8")
        shutil.copy2(REPO / "README.md", portable / "README.md")
        shutil.copy2(REPO / "apps/frontend/src/assets/batchmuxer-logo.png", portable / "logo.png")

        draft = parent / archive.name
        if windows:
            with zipfile.ZipFile(draft, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive_file:
                for path in sorted(portable.rglob("*")):
                    if path.is_file():
                        archive_file.write(path, path.relative_to(parent).as_posix())
        else:
            subprocess.run(["tar", "--use-compress-program=xz -T2 -6", "-cf", str(draft), "-C", str(parent),
                            portable.name], check=True)
        os.replace(draft, archive)
    shutil.copy2(installers[0], installer)
    for artifact in (installer, archive):
        with artifact.open("rb") as file:
            checksum = hashlib.file_digest(file, "sha256").hexdigest()
        artifact.with_name(artifact.name + ".sha256").write_text(f"{checksum}  {artifact.name}\n", encoding="ascii")
        print(artifact)
    return installer, archive


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=TAURI / "release-runtime")
    parser.add_argument("--target", type=Path, default=Path(os.environ.get("CARGO_TARGET_DIR", TAURI / "target")))
    parser.add_argument("--out", type=Path, default=REPO / "dist")
    args = parser.parse_args()
    collect(args.target.resolve(), args.runtime.resolve(), args.out.resolve())


if __name__ == "__main__":
    main()
