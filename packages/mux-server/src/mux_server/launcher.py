"""Single-process local backend launcher for CLI and Tauri."""
import argparse
import os
from pathlib import Path
from socket import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time

import uvicorn

from .app import app, create_app
from .config import Settings, desktop_settings


class LocalServer(uvicorn.Server):
    async def startup(self, sockets=None):
        await super().startup(sockets=sockets)
        ready = os.environ.pop("BATCHMUXER_DAEMON_READY", None)
        if ready and self.started:
            path = Path(ready)
            temporary = path.with_suffix(".tmp")
            port = self.servers[0].sockets[0].getsockname()[1]
            temporary.write_text(f"{port}\n", encoding="utf-8")
            temporary.replace(path)

    async def shutdown(self, sockets=None):
        events = getattr(self.config.app.state, "queue_events", None)
        if events is not None:
            events.close()
        await super().shutdown(sockets=sockets)


def serve(application, *, host: str, port: int, sock: socket | None = None,
          parent_stdin: bool = False) -> None:
    server = LocalServer(uvicorn.Config(application, host=host, port=port, workers=1))
    if parent_stdin:
        def follow_parent():
            while os.read(sys.stdin.fileno(), 1):
                pass
            server.should_exit = True
        threading.Thread(target=follow_parent, daemon=True).start()
    try:
        server.run(sockets=[sock] if sock is not None else None)
    except KeyboardInterrupt:
        # Uvicorn can replay SIGINT after completing its graceful shutdown.
        pass


def start_daemon(command: list[str], state: Path) -> tuple[int, int]:
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    log = state / "daemon.log"
    options = {"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    with TemporaryDirectory(prefix=".daemon-", dir=state) as directory:
        marker = Path(directory).resolve() / "ready"
        env = {**os.environ, "BATCHMUXER_DAEMON_READY": str(marker)}
        with log.open("ab") as output:
            child = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=output,
                                     stderr=subprocess.STDOUT, **options)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if child.poll() is not None:
                raise RuntimeError(f"BatchMuxer exited during startup. See {log}")
            if marker.is_file():
                return child.pid, int(marker.read_text(encoding="utf-8"))
            time.sleep(0.1)
        child.terminate()
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
        raise RuntimeError(f"BatchMuxer did not become ready. See {log}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Start BatchMuxer local service")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8000, type=int)
    parser.add_argument("--desktop", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--parent-stdin", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--daemon", action="store_true", help="Start the service in the background.")
    args = parser.parse_args()
    if args.desktop and args.host != "127.0.0.1":
        parser.error("the desktop backend requires 127.0.0.1")
    settings = Settings.from_env()
    if args.daemon:
        command = [sys.executable, "-m", "mux_server.launcher", "--host", args.host, "--port", str(args.port)]
        if args.desktop:
            command.append("--desktop")
        try:
            pid, port = start_daemon(command, settings.data_dir)
        except (OSError, RuntimeError) as error:
            parser.exit(1, f"{error}\n")
        print(f"BatchMuxer is running at http://{args.host}:{port} (PID {pid}).")
        return
    application = create_app(desktop_settings(settings)) if args.desktop else app
    serve(application, host=args.host, port=args.port, parent_stdin=args.parent_stdin)


if __name__ == "__main__":
    main()
