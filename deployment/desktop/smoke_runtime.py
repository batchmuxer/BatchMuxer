"""Smoke-test packaged WebUI and Desktop launchers without approving or running a mux."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

MEDIA_EXECUTABLES = {"ffmpeg", "ffprobe", "mkvmerge", "mkvextract", "mkvpropedit", "aria2c", "7z", "7za", "7zz"}
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def check_runtime(runtime: Path) -> str:
    assert not (runtime / "tools").exists(), "Release runtime contains a media-tool directory"
    for path in runtime.rglob("*"):
        if path.is_file():
            assert path.stem.lower() not in MEDIA_EXECUTABLES, f"Unexpected media-tool payload: {path}"
    return (runtime / "VERSION").read_text(encoding="utf-8").strip()


def request(port: int, path: str, token: str = "", status: int = 200) -> bytes:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        reply = OPENER.open(urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers=headers), timeout=3)
    except urllib.error.HTTPError as error:
        if error.code != status:
            raise
        error.close()
        return b""
    with reply:
        assert reply.status == status
        return reply.read()


def wait_ready(port: int, process: subprocess.Popen) -> None:
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"WebUI exited during startup with status {process.returncode}")
        try:
            if json.loads(request(port, "/health"))["status"] == "ok":
                return
        except OSError:
            time.sleep(0.15)
    raise RuntimeError("WebUI did not start within 90 seconds")


def check_server(runtime: Path, state: Path, media: Path, port: int, *, desktop: bool) -> None:
    assert json.loads(request(port, "/health"))["status"] == "ok"
    request(port, "/api/config", status=401)
    token = (state / "access-token").read_text(encoding="utf-8").strip()
    if desktop:
        desktop_key = (state / "desktop-key").read_text(encoding="utf-8").strip()
        assert desktop_key and desktop_key != token
    else:
        assert not (state / "desktop-key").exists(), "Standalone WebUI granted desktop privileges"
    config = json.loads(request(port, "/api/config", token))
    assert config["version"] == (runtime / "VERSION").read_text(encoding="utf-8").strip()
    assert [Path(root).resolve(strict=True) for root in config["roots"]] == [media]
    assert json.loads(request(port, "/api/jobs", token)) == []
    tools = {tool["name"]: tool["executable"] for tool in json.loads(request(port, "/api/tools", token))}
    for name in ("ffmpeg", "ffprobe", "mkvmerge", "mkvpropedit", "aria2", "7zip"):
        executable = tools[name]
        if executable:
            assert not Path(executable).resolve(strict=True).is_relative_to(runtime), f"Bundled {name}: {executable}"
    index = request(port, "/")
    assert index == (runtime / "web/index.html").read_bytes()
    script = re.search(rb"assets/[\w.-]+\.js", index)
    assert script and b"Track name format" in request(port, "/" + script[0].decode())
    icon = re.search(rb'<link rel="icon"[^>]*href="([^"]+)"', index)
    assert icon, "Missing favicon in the packaged frontend"
    asset = icon[1].decode()
    assert request(port, asset) == (runtime / "web" / asset.lstrip("/")).read_bytes()


def terminate(pid: int) -> None:
    if os.name == "nt":
        # Use regular files for output everywhere in the smoke test. Descendants can otherwise
        # keep Windows capture pipes open after a timed-out launcher has been killed.
        subprocess.run(["taskkill", "/f", "/t", "/pid", str(pid)], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=10, check=False)
    else:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass


def wait_exit(process: subprocess.Popen, seconds: int = 90) -> None:
    try:
        status = process.wait(timeout=seconds)
    except subprocess.TimeoutExpired:
        terminate(process.pid)
        process.wait(timeout=10)
        raise
    if status:
        raise RuntimeError(f"Launcher exited with status {status}")


def launch(command: list[str], env: dict[str, str], log: Path) -> subprocess.Popen:
    with log.open("wb") as stream:
        return subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL,
                                stdout=stream, stderr=subprocess.STDOUT)


def cached_runtime(root: Path, desktop: bool) -> Path:
    if os.name == "nt":
        cache = root / "BatchMuxer/c" / ("d" if desktop else "w")
    else:
        cache = root / "batchmuxer" / ("desktop" if desktop else "web")
    (runtime,) = cache.glob("*/batchmuxer-runtime")
    return runtime.resolve(strict=True)


def check_linux_browser(executable: Path, root: Path, env: dict[str, str], port: int) -> None:
    bin_dir = root / "browser-launchers"
    bin_dir.mkdir()
    called = root / "browser-arguments"
    isolated = {**env, "PATH": str(bin_dir), "BROWSER_ARGUMENTS": str(called)}
    command = [str(executable), "--web"]
    url = f"http://127.0.0.1:{port}"
    log = root / "browser.log"
    wait_exit(launch(command, isolated, log), seconds=10)
    assert f"WebUI is running. Open {url}" in log.read_text(encoding="utf-8")

    gio = bin_dir / "gio"
    gio.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$BROWSER_ARGUMENTS"\n', encoding="utf-8")
    gio.chmod(0o755)
    wait_exit(launch(command, isolated, log), seconds=10)
    assert called.read_text(encoding="utf-8").splitlines() == ["open", url]

    called.unlink()
    xdg_open = bin_dir / "xdg-open"
    xdg_open.write_text("#!/bin/sh\nexit 3\n", encoding="utf-8")
    xdg_open.chmod(0o755)
    wait_exit(launch(command, isolated, log), seconds=10)
    assert called.read_text(encoding="utf-8").splitlines() == ["open", url]


def check_web_daemon(executable: Path, root: Path, env: dict[str, str]) -> None:
    state = root / "web-daemon"
    log = root / "web-daemon-launcher.log"
    with socket.create_server(("127.0.0.1", 0)) as reservation:
        port = reservation.getsockname()[1]
    process = launch([str(executable), "--daemon", "--port", str(port)],
                     {**env, "BATCHMUXER_DATA_DIR": str(state)}, log)
    wait_exit(process, seconds=45)
    result = re.search(r"\(PID (\d+)\)", log.read_text(encoding="utf-8"))
    assert result, "The WebUI daemon launcher must report its PID."
    try:
        assert json.loads(request(port, "/health"))["status"] == "ok"
    finally:
        terminate(int(result[1]))
        for _ in range(50):
            try:
                request(port, "/health")
            except OSError:
                break
            time.sleep(0.1)


def smoke(executable: Path, runtime: Path | None, *, desktop: bool) -> None:
    executable = executable.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="BatchMuxer smoke state ") as scratch:
        root = Path(scratch).resolve(strict=True)
        media, state, cache = root / "media", root / "state", root / "cache"
        media.mkdir()
        env = {key: value for key, value in os.environ.items() if not key.startswith("BATCHMUXER_")}
        env.update(BATCHMUXER_ROOTS=str(media), BATCHMUXER_DATA_DIR=str(state), NO_PROXY="127.0.0.1",
                   XDG_CACHE_HOME=str(cache), LOCALAPPDATA=str(cache))
        log = root / "launcher.log"
        web_process = None
        record = state / "desktop-service"
        port = None
        try:
            if desktop:
                command = [str(executable), "--web", "--no-open", "--daemon"]
                first = launch(command, env, log)
                second = launch(command, env, root / "parallel-launcher.log")
                try:
                    wait_exit(first)
                    wait_exit(second)
                finally:
                    for process in (first, second):
                        if process.poll() is None:
                            terminate(process.pid)
                            process.wait(timeout=10)
                port_text, running_version, _, mode = record.read_text(encoding="utf-8").splitlines()
                assert mode == "daemon"
                port = int(port_text)
                if os.name != "nt":
                    check_linux_browser(executable, root, env, port)
                assert record.read_text(encoding="utf-8").splitlines()[:2] == [port_text, running_version]
            else:
                with socket.create_server(("127.0.0.1", 0)) as reservation:
                    port = reservation.getsockname()[1]
                web_process = launch([str(executable), "--quiet", "--no-open", "--port", str(port)], env, log)
                wait_ready(port, web_process)

            runtime = runtime.resolve(strict=True) if runtime else cached_runtime(cache, desktop)
            version = check_runtime(runtime)
            if os.name == "nt":
                # LoadLibrary has a separate path budget from Python's filesystem calls.
                extensions = list(runtime.glob("python/**/*.pyd"))
                assert extensions, "No Python native extensions found in the Windows runtime."
                longest = max(extensions, key=lambda path: len(str(path).encode("utf-16-le")))
                assert len(str(longest).encode("utf-16-le")) < 520, f"Native extension path is too long: {longest}"
            if desktop:
                assert version == running_version
            check_server(runtime, state, media, port, desktop=desktop)
            if not desktop:
                check_web_daemon(executable, root, env)
        except Exception:
            logs = [log, root / "parallel-launcher.log", root / "web-daemon-launcher.log",
                    root / "web-daemon/daemon.log", *sorted(state.glob("launcher-*.log"))]
            for path in logs:
                if path.is_file():
                    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                        if not line.startswith("Access token:"):
                            print(line)
            raise
        finally:
            if web_process and web_process.poll() is None:
                terminate(web_process.pid)
                web_process.wait(timeout=10)
            if record.is_file():
                pid = record.read_text(encoding="utf-8").splitlines()[2]
                terminate(int(pid))
            if port is not None:
                for _ in range(50):
                    try:
                        request(port, "/health")
                    except OSError:
                        break
                    time.sleep(0.1)
    print(f"BatchMuxer {version} {'Desktop' if desktop else 'WebUI'} package passed.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edition", choices=("desktop", "webui"), required=True)
    parser.add_argument("--portable", action="store_true")
    parser.add_argument("path", type=Path, help="Single-file portable launcher, Debian package, or installed Windows executable")
    args = parser.parse_args()
    path = args.path.resolve(strict=True)
    desktop = args.edition == "desktop"
    if args.portable:
        with tempfile.TemporaryDirectory(prefix="BatchMuxer relocated release ") as directory:
            target = Path(directory) / path.name
            shutil.copy2(path, target)
            smoke(target, None, desktop=desktop)
    elif path.suffix == ".deb":
        with tempfile.TemporaryDirectory(prefix="BatchMuxer installed release ") as directory:
            root = Path(directory)
            subprocess.run(["dpkg-deb", "-x", str(path), str(root)], check=True, timeout=60)
            binary, resources = ("batchmuxer-desktop", "BatchMuxer") if desktop else ("batchmuxer-web", "batchmuxer-web")
            smoke(root / "usr/bin" / binary, root / "usr/lib" / resources / "batchmuxer-runtime", desktop=desktop)
    else:
        smoke(path, path.parent / "batchmuxer-runtime", desktop=desktop)


if __name__ == "__main__":
    main()
