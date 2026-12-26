"""Run the React DOM tests against an isolated real BatchMuxer service.

Requires uv sync, a built UI, npm dependencies, FFmpeg/FFprobe and MKVMerge.
No real user media or state are touched.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path


def main() -> None:
    repo = Path(__file__).resolve().parents[1]
    frontend = repo / "apps/frontend"
    if not (frontend / "dist/index.html").is_file():
        raise RuntimeError("Run npm run build --prefix apps/frontend first")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise RuntimeError("npm is required")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        media = root / "media"
        media.mkdir()
        source = media / "Demo.mkv"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error",
                        "-f", "lavfi", "-i", "color=c=black:s=64x48:r=5",
                        "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono",
                        "-t", "0.8", "-c:v", "ffv1", "-c:a", "pcm_s16le",
                        "-metadata:s:a:0", "language=eng", str(source)],
                       check=True, timeout=30)
        original = source.read_bytes()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        token = "isolated-ui-test-token-123456"
        env = {**os.environ, "BATCHMUXER_TOKEN": token, "BATCHMUXER_ROOTS": str(media),
               "BATCHMUXER_DATA_DIR": str(root / "state"), "BATCHMUXER_FRONTEND": str(frontend / "dist"),
               "BATCHMUXER_TEST_URL": url, "BATCHMUXER_TEST_TOKEN": token,
               "BATCHMUXER_TEST_SOURCE": str(source)}
        with (root / "service.log").open("wb") as log:
            server = subprocess.Popen([sys.executable, "-m", "mux_server.launcher", "--port", str(port)],
                                      env=env, stdout=log, stderr=subprocess.STDOUT)
            try:
                for _ in range(80):
                    try:
                        urllib.request.urlopen(url + "/health", timeout=.5).close()
                        break
                    except OSError:
                        if server.poll() is not None:
                            raise RuntimeError("Service exited during startup")
                        time.sleep(.2)
                else:
                    raise RuntimeError("Service did not start")
                subprocess.run([npm, "test"], cwd=frontend, env=env, check=True, timeout=100)
                out = media / "outputs/Demo.mkv"
                raw = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams",
                                                          "-show_format", "-of", "json", str(out)], timeout=20))
                assert [s["codec_name"] for s in raw["streams"]] == ["ffv1", "opus"], raw
                assert source.read_bytes() == original
                print("Real service UI integration: verified published FFV1/Opus MKV and unchanged input.")
            except BaseException:
                print((root / "service.log").read_text(errors="replace"))
                raise
            finally:
                server.terminate()
                try:
                    server.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


if __name__ == "__main__":
    main()
