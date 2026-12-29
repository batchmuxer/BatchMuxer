"""Single-process local backend launcher for CLI and Tauri."""
import argparse
from socket import socket

import uvicorn

from .app import app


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
    args = parser.parse_args()
    serve(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
