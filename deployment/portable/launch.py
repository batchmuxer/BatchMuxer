"""Loopback-only launcher included with the Ubuntu portable bundle."""
from __future__ import annotations

import argparse
import errno
import os
import secrets
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

from mux_server.app import create_app
from mux_server.config import RootGuard, Settings
from mux_server.launcher import serve

HOST = "127.0.0.1"
DEFAULT_PORT = 8000


def configure_tool_path(bundle: Path) -> None:
    directories = []
    tool_roots = [bundle / "tools"]
    if (bundle.parent / "PORTABLE").is_file():
        tool_roots.insert(0, bundle.parent / "tools")
        directories.append(bundle.parent)
    for root in tool_roots:
        if root.is_dir():
            directories.append(root)
            if os.name == "nt":
                directories.extend(sorted(path for path in root.iterdir() if path.is_dir()))
    if directories:
        search = [*(str(path) for path in directories), *os.environ.get("PATH", os.defpath).split(os.pathsep)]
        os.environ["PATH"] = os.pathsep.join(dict.fromkeys(search))


def listen(port: int | None) -> socket.socket:
    if port is not None:
        return socket.create_server((HOST, port))
    try:
        return socket.create_server((HOST, DEFAULT_PORT))
    except OSError as error:
        if error.errno != errno.EADDRINUSE:
            raise
    return socket.create_server((HOST, 0))


def token_for(data: Path) -> str:
    supplied = os.environ.get("BATCHMUXER_TOKEN")
    if supplied:
        return supplied
    token_file = data / "access-token"
    if not token_file.exists():
        # Publish the complete private token before any concurrent launcher can read it.
        temporary = data / f".token-{secrets.token_hex(8)}"
        descriptor = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(secrets.token_urlsafe(32) + "\n")
            try:
                os.link(temporary, token_file)
            except FileExistsError:
                pass
        finally:
            temporary.unlink(missing_ok=True)
    return token_file.read_text(encoding="utf-8").strip()


def open_browser(url: str) -> None:
    opener = shutil.which("xdg-open")
    if not opener or not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")):
        return
    local = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(40):
        try:
            with local.open(url + "/health", timeout=0.25):
                break
        except OSError:
            time.sleep(0.25)
    else:
        return
    environment = {key: value for key, value in os.environ.items() if key not in ("PYTHONHOME", "PYTHONPATH", "SSL_CERT_FILE")}
    subprocess.Popen([opener, url], env=environment, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main() -> None:
    bundle = Path(__file__).resolve().parent
    release = (bundle / "VERSION").read_text(encoding="utf-8").strip()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"BatchMuxer portable {release}")
    parser.add_argument("--media-dir", type=Path, action="append", help="Authorize a media directory. Repeat for multiple roots.")
    parser.add_argument("--state-dir", type=Path, help="Store state outside the portable folder.")
    parser.add_argument("--port", type=int, help="Listen on this port. Defaults to 8000 or a free port if 8000 is busy.")
    parser.add_argument("--no-open", action="store_true", help="Print the URL without opening a browser.")
    parser.add_argument("--quiet", action="store_true", help="Suppress the startup URL and access token.")
    arguments = parser.parse_args()
    if arguments.port is not None and not 1 <= arguments.port <= 65535:
        parser.error("port must be between 1 and 65535")
    configure_tool_path(bundle)
    configured = Settings.from_env()
    roots = arguments.media_dir or configured.roots
    if not roots:
        roots = (bundle / "media",)
        roots[0].mkdir(exist_ok=True)
    data = arguments.state_dir or Path(os.environ.get("BATCHMUXER_DATA_DIR", bundle / "state")).expanduser().absolute()
    preview = Settings(roots=tuple(roots), data_dir=data, workers=configured.workers,
                       allow_network=configured.allow_network, allow_tvmaze=configured.allow_tvmaze, frontend=bundle / "web")
    RootGuard(preview)
    try:
        listener = listen(arguments.port)
    except OSError as error:
        parser.exit(1, f"BatchMuxer could not listen on {HOST}:{arguments.port or DEFAULT_PORT}: {error.strerror}\n")

    with listener:
        data.mkdir(mode=0o700, parents=True, exist_ok=True)
        token = token_for(data)
        settings = Settings(token=token, roots=preview.roots, data_dir=data, workers=preview.workers,
                            allow_network=preview.allow_network, allow_tvmaze=preview.allow_tvmaze, frontend=preview.frontend)
        port = listener.getsockname()[1]
        url = f"http://{HOST}:{port}"
        if not arguments.quiet:
            print(f"BatchMuxer portable {release}: {url}", flush=True)
            print(f"Access token: {token}", flush=True)
        if not arguments.no_open:
            threading.Thread(target=open_browser, args=(url,), daemon=True).start()
        serve(create_app(settings), host=HOST, port=port, sock=listener)


if __name__ == "__main__":
    main()
