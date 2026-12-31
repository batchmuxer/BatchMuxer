"""Build separate Desktop and WebUI releases using one staged BatchMuxer runtime."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import tarfile
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TAURI = REPO / "apps/desktop/src-tauri"
WINDOWS = os.name == "nt"
EXE = ".exe" if WINDOWS else ""
PLATFORM = "windows" if WINDOWS else "linux"


def build_launcher(output: Path, *, desktop: bool) -> None:
    command = ["rustc", "--edition=2021", "-C", "opt-level=s", "-C", "strip=symbols",
               str(REPO / "deployment/portable/launcher.rs"), "-o", str(output)]
    if not WINDOWS and (linker := os.environ.get("CC")):
        command.extend(["-C", f"linker={linker}"])
    if desktop:
        command.extend(["--cfg", "desktop"])
    subprocess.run(command, check=True)


def portable(stub: Path, output: Path, runtime: Path, *, native: Path | None = None) -> None:
    with tempfile.TemporaryDirectory(prefix="portable-", dir=output.parent) as work:
        payload = Path(work) / "runtime.tar.xz"
        with tarfile.open(payload, "w:xz", preset=6, dereference=True) as archive:
            archive.add(runtime, arcname="batchmuxer-runtime")
            if native:
                archive.add(native, arcname="BatchMuxer" + EXE)
        with payload.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").digest()
            source.seek(0)
            draft = Path(work) / output.name
            with draft.open("wb") as bundle, stub.open("rb") as launcher:
                shutil.copyfileobj(launcher, bundle)
                shutil.copyfileobj(source, bundle)
                bundle.write(struct.pack("<8sQ32s", b"BMUXAR01", payload.stat().st_size, digest))
            shutil.copymode(stub, draft)
            os.replace(draft, output)


def linux_web_installer(root: Path, stub: Path, runtime: Path, output: Path, version: str) -> None:
    binary = root / "usr/bin/batchmuxer-web"
    binary.parent.mkdir(parents=True)
    shutil.copy2(stub, binary)
    shutil.copytree(runtime, root / "usr/lib/batchmuxer-web/batchmuxer-runtime")
    icon = root / "usr/share/icons/hicolor/128x128/apps/batchmuxer-web.png"
    icon.parent.mkdir(parents=True)
    shutil.copy2(TAURI / "icons/128x128.png", icon)

    entry = root / "usr/share/applications/batchmuxer-web.desktop"
    entry.parent.mkdir(parents=True)
    entry.write_text(
        "[Desktop Entry]\nType=Application\nName=BatchMuxer WebUI\nExec=batchmuxer-web\n"
        "Icon=batchmuxer-web\nTerminal=true\nCategories=AudioVideo;\n", encoding="utf-8",
    )
    control = root / "DEBIAN/control"
    control.parent.mkdir()
    control.write_text(
        f"Package: batchmuxer-web\nVersion: {version}\nArchitecture: amd64\n"
        "Maintainer: BatchMuxer contributors\nSection: video\nPriority: optional\n"
        "Description: Local browser interface for BatchMuxer\n",
        encoding="utf-8",
    )
    subprocess.run(["dpkg-deb", "--root-owner-group", "-Zxz", "-z6", "-b", str(root), str(output)], check=True)


def windows_web_installer(root: Path, stub: Path, runtime: Path, output: Path, version: str, nsis: Path) -> None:
    root.mkdir()
    shutil.copy2(stub, root / "BatchMuxer-Web.exe")
    shutil.copy2(TAURI / "icons/icon.ico", root / "BatchMuxer.ico")
    shutil.copytree(runtime, root / "batchmuxer-runtime")
    subprocess.run([str(nsis), f"/DINPUT={root}", f"/DOUTPUT={output}", f"/DVERSION={version}",
                    str(REPO / "deployment/desktop/web-installer.nsi")], check=True)


def collect(target: Path, runtime: Path, output: Path, nsis: Path | None = None) -> tuple[Path, ...]:
    release_config = json.loads((TAURI / "tauri.release.conf.json").read_text(encoding="utf-8"))
    version = release_config["version"]
    if not (runtime / "web/index.html").is_file() or (runtime / "tools").exists():
        raise SystemExit(f"Stage the shared runtime with WebUI and without media tools under {runtime}")
    if (runtime / "VERSION").read_text(encoding="utf-8").strip() != version:
        raise SystemExit(f"The runtime under {runtime} must match release {version}")
    installer_glob = f"nsis/*_{version}_*-setup.exe" if WINDOWS else f"deb/*_{version}_*.deb"
    installers = list((target / "release/bundle").glob(installer_glob))
    if len(installers) != 1:
        raise SystemExit(f"Expected one Desktop installer matching {installer_glob}")
    if WINDOWS and not nsis:
        raise SystemExit("Pass --nsis with the path to makensis.exe for the WebUI installer.")
    output.mkdir(parents=True, exist_ok=True)
    installer_suffix = "-setup.exe" if WINDOWS else ".deb"
    desktop = output / f"BatchMuxer-{version}-{PLATFORM}-x86_64-desktop"
    web = output / f"BatchMuxer-{version}-{PLATFORM}-x86_64-webui"
    desktop_install = desktop.with_name(desktop.name + installer_suffix)
    web_install = web.with_name(web.name + installer_suffix)
    desktop_portable = desktop.with_name(desktop.name + "-portable" + EXE)
    web_portable = web.with_name(web.name + "-portable" + EXE)
    with tempfile.TemporaryDirectory(prefix="batchmuxer-release-", dir=output) as temporary:
        work = Path(temporary)
        desktop_stub, web_stub = work / ("desktop" + EXE), work / ("web" + EXE)
        build_launcher(desktop_stub, desktop=True)
        build_launcher(web_stub, desktop=False)
        portable(desktop_stub, desktop_portable, runtime, native=target / "release" / ("batchmuxer-desktop" + EXE))
        portable(web_stub, web_portable, runtime)
        if WINDOWS:
            assert nsis is not None
            windows_web_installer(work / "installer", web_stub, runtime, web_install, version, nsis)
        else:
            linux_web_installer(work / "installer", web_stub, runtime, web_install, version)
    shutil.copy2(installers[0], desktop_install)

    artifacts = desktop_install, desktop_portable, web_install, web_portable
    for artifact in artifacts:
        with artifact.open("rb") as file:
            checksum = hashlib.file_digest(file, "sha256").hexdigest()
        artifact.with_name(artifact.name + ".sha256").write_text(f"{checksum}  {artifact.name}\n", encoding="ascii")
        print(f"{artifact} ({artifact.stat().st_size / 1024**2:.2f} MiB)", flush=True)
    return artifacts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=TAURI / "release-runtime")
    parser.add_argument("--target", type=Path, default=Path(os.environ.get("CARGO_TARGET_DIR", TAURI / "target")))
    parser.add_argument("--out", type=Path, default=REPO / "dist")
    parser.add_argument("--nsis", type=Path, help="Path to the Windows makensis.exe")
    args = parser.parse_args()
    collect(args.target.resolve(), args.runtime.resolve(), args.out.resolve(), args.nsis)


if __name__ == "__main__":
    main()
