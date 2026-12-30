"""Verify a Desktop and WebUI release without running a mux."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

MEDIA_EXECUTABLES = {"ffmpeg", "ffprobe", "mkvmerge", "mkvextract", "aria2c", "7z", "7za", "7zz"}
LINUX_EXECUTABLE = "batchmuxer-desktop"


def check_runtime(runtime: Path) -> str:
    assert not (runtime / "tools").exists(), "Release runtime contains a media-tool directory"
    for path in runtime.rglob("*"):
        if path.is_file():
            assert path.stem.lower() not in MEDIA_EXECUTABLES, f"Unexpected media-tool payload: {path}"
    version = (runtime / "VERSION").read_text(encoding="utf-8").strip()
    if os.name == "nt":
        command = [str(runtime / "python/python.exe"), "-I"]
    else:
        command = [str(runtime / "bin/python")]
    output = subprocess.check_output([*command, str(runtime / "launch.py"), "--version"], text=True, timeout=15)
    assert output.strip() == f"BatchMuxer {version}", output
    return version


def check_server(runtime: Path, state: Path, media: Path, port: int) -> None:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    url = f"http://127.0.0.1:{port}"

    def get(path: str, token: str | None = None, status: int = 200) -> bytes:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            reply = opener.open(urllib.request.Request(url + path, headers=headers), timeout=4)
        except urllib.error.HTTPError as error:
            if error.code != status:
                raise
            error.close()
            return b""
        with reply:
            assert reply.status == status
            return reply.read()

    assert json.loads(get("/health"))["status"] == "ok"
    get("/api/config", status=401)
    token = (state / "access-token").read_text(encoding="utf-8").strip()
    desktop_key = (state / "desktop-key").read_text(encoding="utf-8").strip()
    assert desktop_key and desktop_key != token
    config = json.loads(get("/api/config", token))
    assert [Path(root).resolve(strict=True) for root in config["roots"]] == [media]
    assert json.loads(get("/api/jobs", token)) == []
    tools = {tool["name"]: tool["executable"] for tool in json.loads(get("/api/tools", token))}
    expected = {"ffmpeg", "ffprobe", "mkvmerge", "aria2", "7zip"}
    assert expected <= tools.keys()
    for name, executable in tools.items():
        if executable:
            assert not Path(executable).resolve(strict=True).is_relative_to(runtime), f"Unexpected bundled {name}: {executable}"

    index = get("/")
    assert index == (runtime / "web/index.html").read_bytes()
    script = re.search(rb"assets/[\w.-]+\.js", index)
    assert script and b"Track name format" in get("/" + script[0].decode())
    icon = re.search(rb'<link rel="icon"[^>]*href="([^"]+)"', index)
    assert icon, "Missing favicon in the packaged frontend"
    asset = icon[1].decode()
    assert get(asset) == (runtime / "web" / asset.lstrip("/")).read_bytes()


def stop_backend(state: Path) -> None:
    service = state / "desktop-service"
    if not service.is_file():
        return
    port, _, pid = service.read_text(encoding="utf-8").splitlines()
    if os.name == "nt":
        subprocess.run(["taskkill", "/f", "/t", "/pid", pid], capture_output=True, check=False)
    else:
        try:
            os.kill(int(pid), signal.SIGTERM)
        except ProcessLookupError:
            return
        for _ in range(100):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=0.1):
                    pass
            except OSError:
                break
            time.sleep(0.05)
        else:
            os.kill(int(pid), signal.SIGKILL)


def check_linux_browser(executable: Path, root: Path, env: dict[str, str], port: int) -> None:
    bin_dir = root / "browser-launchers"
    bin_dir.mkdir()
    called = root / "browser-arguments"
    isolated = {**env, "PATH": str(bin_dir), "BROWSER_ARGUMENTS": str(called)}
    command = [str(executable), "--web"]
    url = f"http://127.0.0.1:{port}"

    manual = subprocess.run(command, env=isolated, capture_output=True, text=True, check=True, timeout=10)
    assert "WebUI is running" in manual.stderr and url in manual.stderr

    gio = bin_dir / "gio"
    gio.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$BROWSER_ARGUMENTS"\n', encoding="utf-8")
    gio.chmod(0o755)
    result = subprocess.run(command, env=isolated, capture_output=True, text=True, check=True, timeout=10)
    assert url in result.stdout and not result.stderr
    assert called.read_text(encoding="utf-8").splitlines() == ["open", url]

    called.unlink()
    xdg_open = bin_dir / "xdg-open"
    xdg_open.write_text("#!/bin/sh\nexit 3\n", encoding="utf-8")
    xdg_open.chmod(0o755)
    subprocess.run(command, env=isolated, capture_output=True, check=True, timeout=10)
    assert called.read_text(encoding="utf-8").splitlines() == ["open", url]


def smoke(executable: Path, runtime: Path) -> None:
    # Windows can report different aliases for a relocated temporary directory.
    executable = executable.resolve(strict=True)
    runtime = runtime.resolve(strict=True)
    version = check_runtime(runtime)
    with tempfile.TemporaryDirectory(prefix="BatchMuxer relocated state ") as scratch:
        root = Path(scratch).resolve(strict=True)
        media, state = root / "media", root / "state"
        media.mkdir()
        env = {key: value for key, value in os.environ.items() if not key.startswith("BATCHMUXER_")}
        env.update(BATCHMUXER_ROOTS=str(media), BATCHMUXER_DATA_DIR=str(state), NO_PROXY="127.0.0.1")
        command = [str(executable), "--web", "--no-open"]
        def start() -> subprocess.CompletedProcess[str]:
            return subprocess.run(command, env=env, capture_output=True, text=True, timeout=30)

        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                parallel = pool.submit(start)
                first = start()
                second = parallel.result()
            assert first.returncode == second.returncode == 0, first.stderr + second.stderr
            service = state / "desktop-service"
            port, running_version, pid = service.read_text(encoding="utf-8").splitlines()
            assert running_version == version
            if os.name != "nt":
                assert first.stdout == second.stdout and f"127.0.0.1:{port}" in first.stdout
                check_linux_browser(executable, root, env, int(port))
            start().check_returncode()
            assert service.read_text(encoding="utf-8").splitlines() == [port, version, pid]
            check_server(runtime, state, media, int(port))
        except Exception:
            for log in sorted(state.glob("launcher-*.log")):
                print(log.read_text(encoding="utf-8", errors="replace"))
            raise
        finally:
            stop_backend(state)
    print(f"BatchMuxer {version}: relocated release, shared WebUI service and external tools verified.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="Release archive, Debian installer, or installed Windows executable")
    args = parser.parse_args()
    path = args.path.resolve(strict=True)
    if os.name == "nt" and path.suffix.lower() == ".exe":
        smoke(path, path.parent / "batchmuxer-runtime")
        return
    with tempfile.TemporaryDirectory(prefix="BatchMuxer relocated release ") as unpacked:
        directory = Path(unpacked).resolve(strict=True)
        if path.suffix == ".deb":
            subprocess.run(["dpkg-deb", "-x", str(path), str(directory)], check=True)
            smoke(directory / "usr/bin" / LINUX_EXECUTABLE, directory / "usr/lib/BatchMuxer/batchmuxer-runtime")
        else:
            shutil.unpack_archive(path, directory)
            (release,) = directory.iterdir()
            assert (release / "PORTABLE").is_file()
            smoke(release / ("BatchMuxer.exe" if os.name == "nt" else "BatchMuxer"), release / "batchmuxer-runtime")


if __name__ == "__main__":
    main()
