"""Verify the packaged backend, bundled tools and frontend without running a mux."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path


def smoke(runtime: Path, *, system_tools: bool = False) -> None:
    # Temporary ZIP extraction and PATH discovery can report different aliases on Windows.
    runtime = runtime.resolve(strict=True)
    if system_tools:
        assert not (runtime / "tools").exists(), "Installer runtime contains a portable tool payload"
    if os.name == "nt":
        launcher = [str(runtime / "python/python.exe"), "-I", str(runtime / "launch.py")]
    else:
        launcher = [str(runtime / "bin/python"), str(runtime / "launch.py")]
    version = (runtime / "VERSION").read_text(encoding="utf-8").strip()
    assert subprocess.check_output([*launcher, "--version"], text=True, timeout=15).strip() == f"BatchMuxer portable {version}"
    with tempfile.TemporaryDirectory(prefix="BatchMuxer relocated state ") as scratch:
        root = Path(scratch).resolve()
        media, state = root / "media", root / "state"
        media.mkdir()
        with socket.create_server(("127.0.0.1", 0)) as listener:
            port = listener.getsockname()[1]
        env = {key: value for key, value in os.environ.items() if not key.startswith("BATCHMUXER_")}
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        url = f"http://127.0.0.1:{port}"

        def get(path: str, token: str | None = None) -> bytes:
            headers = {"Authorization": f"Bearer {token}"} if token else {}
            with opener.open(urllib.request.Request(url + path, headers=headers), timeout=4) as reply:
                return reply.read()

        with (root / "server.log").open("w+", encoding="utf-8") as log:
            with subprocess.Popen([*launcher, "--desktop", "--no-open", "--quiet", "--media-dir", str(media), "--state-dir", str(state),
                                   "--port", str(port)], env=env, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=log) as service:
                try:
                    for _ in range(100):
                        if service.poll() is not None:
                            raise RuntimeError("Packaged backend exited during startup.")
                        try:
                            health = json.loads(get("/health"))
                            if health["status"] == "ok":
                                break
                        except OSError:
                            time.sleep(0.1)
                    else:
                        raise RuntimeError("Packaged backend did not become ready.")
                    token = (state / "access-token").read_text(encoding="utf-8").strip()
                    desktop_key = (state / "desktop-key").read_text(encoding="utf-8").strip()
                    assert desktop_key and desktop_key != token
                    roots = json.loads(get("/api/config", token))["roots"]
                    assert [Path(root).resolve(strict=True) for root in roots] == [media]
                    tools = {tool["name"]: tool["executable"] for tool in json.loads(get("/api/tools", token))}
                    names = {"ffmpeg": ["-version"], "ffprobe": ["-version"], "mkvmerge": ["--version"],
                             "aria2": ["--version"], "7zip": ["i"]}
                    for name, flags in names.items():
                        executable = tools[name]
                        if system_tools and executable is None:
                            continue
                        assert executable, f"Missing bundled {name}"
                        path = Path(executable).resolve(strict=True)
                        if system_tools:
                            assert not path.is_relative_to(runtime), f"Unexpected bundled {name}: {path}"
                        else:
                            assert path.is_relative_to(runtime / "tools"), f"Unexpected location for {name}: {path}"
                        assert subprocess.check_output([path, *flags], timeout=15)
                    if not system_tools:
                        mkvextract = Path(tools["mkvmerge"]).with_name("mkvextract.exe" if os.name == "nt" else "mkvextract")
                        mkvextract = mkvextract.resolve(strict=True)
                        assert mkvextract.is_relative_to(runtime / "tools"), str(mkvextract)
                        assert subprocess.check_output([mkvextract, "--version"], timeout=15)
                    index = get("/")
                    assert index == (runtime / "web/index.html").read_bytes()
                    script = re.search(rb'assets/[\w.-]+\.js', index)
                    assert script and b"Track name format" in get("/" + script[0].decode())
                    icon = re.search(rb'<link rel="icon"[^>]*href="([^"]+)"', index)
                    assert icon, "Missing favicon in the packaged frontend"
                    asset = icon[1].decode()
                    logo = get(asset)
                    assert logo.startswith(b"\x89PNG\r\n\x1a\n") and logo == (runtime / "web" / asset.lstrip("/")).read_bytes()
                except Exception:
                    log.seek(0)
                    print(log.read())
                    raise
                finally:
                    if service.poll() is None:
                        service.terminate()
                        service.wait(timeout=15)
    mode = "system tools" if system_tools else "bundled tools"
    print(f"Packaged backend {version}, {mode}, and shared frontend verified.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="Staged runtime directory or generated desktop archive")
    parser.add_argument("--system-tools", action="store_true", help="Verify the installer runtime with tools exposed by PATH")
    args = parser.parse_args()
    path = args.path.resolve()
    if path.is_dir():
        smoke(path, system_tools=args.system_tools)
    else:
        if args.system_tools:
            parser.error("--system-tools expects a staged runtime directory")
        with tempfile.TemporaryDirectory(prefix="BatchMuxer relocated release ") as unpacked:
            shutil.unpack_archive(path, unpacked)
            (release,) = Path(unpacked).resolve(strict=True).iterdir()
            assert (release / ("BatchMuxer.exe" if os.name == "nt" else "BatchMuxer")).is_file()
            smoke(release / "batchmuxer-runtime")
