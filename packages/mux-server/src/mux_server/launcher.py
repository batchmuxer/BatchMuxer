"""Single-process local backend launcher for CLI and Tauri."""
import argparse
import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="Start BatchMuxer local service")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8000, type=int)
    args = parser.parse_args()
    uvicorn.run("mux_server.app:app", host=args.host, port=args.port, workers=1)


if __name__ == "__main__":
    main()
