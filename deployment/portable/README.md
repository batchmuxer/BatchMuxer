# BatchMuxer for Ubuntu

Extract the archive to a writable folder and run `./BatchMuxer`. Open the printed
local URL and paste the access token from the terminal. The launcher opens your
browser automatically when a desktop opener is available. If port 8000 is busy,
the launcher chooses a free port. An explicitly requested port must be free.

```sh
./BatchMuxer --version
./BatchMuxer --media-dir "/absolute/path/to/media"
./BatchMuxer --media-dir "/absolute/path/to/media" --port 8001 --no-open
./batchmuxer doctor
```

Multiple `--media-dir` arguments authorize multiple folders. By default, media
goes in the `media/` directory beside the launcher. The launcher stores its
token, SQLite database, and job logs in `state/`. Use `--state-dir` to place
that data elsewhere, outside all media roots. Keep the terminal running while
jobs are active. Press Ctrl+C to stop the service.

This bundle includes the Python runtime, program files, and media tools. It
uses your existing browser and supports offline local media. Keep the extracted
files together when moving the bundle. It was built and tested on x86-64 Ubuntu
26.04.1. License notices for bundled components are under `licenses/`.
