"""Single-process local backend launcher for CLI and Tauri."""
import argparse
from socket import socket

import uvicorn

from .app import app, create_app
from .config import Settings, desktop_settings


class LocalServer(uvicorn.Server):
    async def shutdown(self, sockets=None):
        events = getattr(self.config.app.state, "queue_events", None)
        if events is not None:
            events.close()
        await super().shutdown(sockets=sockets)


def serve(application, *, host: str, port: int, sock: socket | None = None) -> None:
    server = LocalServer(uvicorn.Config(application, host=host, port=port, workers=1))
    try:
        server.run(sockets=[sock] if sock is not None else None)
    except KeyboardInterrupt:
        # Uvicorn can replay SIGINT after completing its graceful shutdown.
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description="Start BatchMuxer local service")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8000, type=int)
    parser.add_argument("--desktop", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.desktop and args.host != "127.0.0.1":
        parser.error("the desktop backend requires 127.0.0.1")
    application = create_app(desktop_settings(Settings.from_env())) if args.desktop else app
    serve(application, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
