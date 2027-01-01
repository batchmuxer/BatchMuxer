"""Loopback-only backend launcher included in BatchMuxer releases."""
from __future__ import annotations

import argparse
import errno
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from mux_server.app import create_app
from mux_server.config import RootGuard, Settings, desktop_settings, private_token
from mux_server.launcher import serve, start_daemon

HOST = "127.0.0.1"
DEFAULT_PORT = 8000


def configure_tool_path(bundle: Path) -> None:
    portable = os.getenv("BATCHMUXER_PORTABLE_HOME")
    if portable:
        home = Path(portable)
    elif (bundle.parent / "PORTABLE").is_file():
        home = bundle.parent
    else:
        return
    tools = home / "tools"
    directories = [home]
    if tools.is_dir():
        directories.append(tools)
        if os.name == "nt":
            directories.extend(sorted(path for path in tools.iterdir() if path.is_dir()))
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


def open_browser(url: str) -> None:
    if os.name != "nt" and not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")):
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
    if os.name == "nt":
        try:
            os.startfile(url)
        except OSError:
            pass
        return

    for program, args in (("xdg-open", [url]), ("gio", ["open", url])):
        try:
            browser = subprocess.Popen([program, *args], env=environment, stdin=subprocess.DEVNULL,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            continue
        try:
            if browser.wait(timeout=0.4) == 0:
                return
        except subprocess.TimeoutExpired:
            browser.wait()
            return


def main() -> None:
    bundle = Path(__file__).resolve().parent
    release = (bundle / "VERSION").read_text(encoding="utf-8").strip()
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--version", action="version", version=f"BatchMuxer {release}")
    parser.add_argument("--media-dir", type=Path, action="append", help="Authorize a media directory. Repeat for multiple roots.")
    parser.add_argument("--state-dir", type=Path, help="Store state outside the portable folder.")
    parser.add_argument("--port", type=int, help="Listen on this port. Defaults to 8000 or a free port if 8000 is busy.")
    parser.add_argument("--no-open", action="store_true", help="Print the URL without opening a browser.")
    parser.add_argument("--quiet", action="store_true", help="Suppress the startup URL and access token.")
    parser.add_argument("--desktop", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--parent-stdin", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--daemon", action="store_true", help="Start the WebUI service in the background.")
    arguments = parser.parse_args()
    if arguments.port is not None and not 1 <= arguments.port <= 65535:
        parser.error("port must be between 1 and 65535")
    configure_tool_path(bundle)
    configured = Settings.from_env()
    roots = arguments.media_dir or configured.roots
    if not roots:
        roots = (Path(os.environ.get("BATCHMUXER_DEFAULT_MEDIA", bundle / "media")),)
        roots[0].mkdir(parents=True, exist_ok=True)
    data = arguments.state_dir or Path(os.environ.get("BATCHMUXER_DATA_DIR", bundle / "state")).expanduser().absolute()
    preview = Settings(roots=tuple(roots), data_dir=data, workers=configured.workers,
                       allow_network=configured.allow_network, allow_tvmaze=configured.allow_tvmaze, frontend=bundle / "web")
    RootGuard(preview)
    if arguments.daemon:
        interpreter = [sys.executable, "-I"] if os.name == "nt" else [str(bundle / "bin/python")]
        command = [*interpreter, str(Path(__file__).resolve()), "--quiet", "--no-open"]
        for root in roots:
            command.extend(["--media-dir", str(root)])
        command.extend(["--state-dir", str(data)])
        if arguments.port is not None:
            command.extend(["--port", str(arguments.port)])
        try:
            pid, port = start_daemon(command, data)
        except (OSError, RuntimeError) as error:
            parser.exit(1, f"{error}\n")
        if not arguments.quiet:
            print(f"BatchMuxer {release}: http://{HOST}:{port} (PID {pid})", flush=True)
            print(f"Access token: {configured.token or private_token(data, 'access-token')}", flush=True)
        return
    try:
        listener = listen(arguments.port)
    except OSError as error:
        parser.exit(1, f"BatchMuxer could not listen on {HOST}:{arguments.port or DEFAULT_PORT}: {error.strerror}\n")

    with listener:
        data.mkdir(mode=0o700, parents=True, exist_ok=True)
        token = configured.token or private_token(data, "access-token")
        settings = Settings(token=token, roots=preview.roots, data_dir=data, workers=preview.workers,
                            allow_network=preview.allow_network, allow_tvmaze=preview.allow_tvmaze, frontend=preview.frontend)
        if arguments.desktop:
            settings = desktop_settings(settings)
        port = listener.getsockname()[1]
        url = f"http://{HOST}:{port}"
        if not arguments.quiet:
            print(f"BatchMuxer {release}: {url}", flush=True)
            print(f"Access token: {token}", flush=True)
        if not arguments.no_open:
            threading.Thread(target=open_browser, args=(url,), daemon=True).start()
        serve(create_app(settings), host=HOST, port=port, sock=listener, parent_stdin=arguments.parent_stdin)


if __name__ == "__main__":
    main()
