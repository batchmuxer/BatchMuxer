import errno
import json
import os
import signal
import socket
import subprocess
import sys
import time
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import patch
from urllib.request import ProxyHandler, Request, build_opener

import pytest

script = Path(__file__).resolve().parents[1] / "deployment/portable/launch.py"
spec = spec_from_file_location("portable_launch", script)
assert spec is not None and spec.loader is not None
launch = module_from_spec(spec)
spec.loader.exec_module(launch)


def test_default_port_in_use_allocates_separate_listener():
    with socket.create_server((launch.HOST, 0)) as existing:
        existing_port = existing.getsockname()[1]
        with patch.object(launch, "DEFAULT_PORT", existing_port), launch.listen(None) as listener:
            host, port = listener.getsockname()
            assert host == launch.HOST
            assert port != existing_port
            assert listener.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN)


def test_explicit_port_in_use_fails():
    with socket.create_server((launch.HOST, 0)) as existing:
        with pytest.raises(OSError) as error:
            launch.listen(existing.getsockname()[1])
        assert error.value.errno == errno.EADDRINUSE


def test_portable_launcher_searches_tools_beside_the_application(tmp_path, monkeypatch):
    runtime = tmp_path / "batchmuxer-runtime"
    (runtime / "tools").mkdir(parents=True)
    adjacent = tmp_path / "tools"
    adjacent.mkdir()
    (tmp_path / "PORTABLE").touch()
    system_path = str(tmp_path / "system-bin")
    monkeypatch.setenv("PATH", system_path)
    launch.configure_tool_path(runtime)
    assert os.environ["PATH"].split(os.pathsep) == [str(tmp_path), str(adjacent), system_path]


def test_installer_launcher_keeps_system_tool_search(tmp_path, monkeypatch):
    runtime = tmp_path / "batchmuxer-runtime"
    runtime.mkdir()
    (tmp_path / "tools").mkdir()
    system_path = str(tmp_path / "system-bin")
    monkeypatch.setenv("PATH", system_path)
    launch.configure_tool_path(runtime)
    assert os.environ["PATH"] == system_path


def test_single_file_portable_uses_tools_beside_the_original_launcher(tmp_path, monkeypatch):
    home = tmp_path / "download"
    tools = home / "tools"
    tools.mkdir(parents=True)
    runtime = tmp_path / "cache" / "batchmuxer-runtime"
    runtime.mkdir(parents=True)
    system_path = str(tmp_path / "system-bin")
    monkeypatch.setenv("BATCHMUXER_PORTABLE_HOME", str(home))
    monkeypatch.setenv("PATH", system_path)
    launch.configure_tool_path(runtime)
    assert os.environ["PATH"].split(os.pathsep) == [str(home), str(tools), system_path]


@pytest.mark.skipif(os.name != "posix", reason="exercises POSIX process shutdown")
@pytest.mark.parametrize("shutdown", ["interrupt", "parent_exit"])
def test_shutdown_closes_queue_stream_and_exits_without_traceback(tmp_path, shutdown):
    media = tmp_path / "media"
    media.mkdir()
    token = "test-local-shutdown-token"
    env = {**os.environ, "BATCHMUXER_ROOTS": str(media), "BATCHMUXER_DATA_DIR": str(tmp_path / "state"),
           "BATCHMUXER_TOKEN": token}
    with socket.create_server((launch.HOST, 0)) as reservation:
        port = reservation.getsockname()[1]
    request = Request(f"http://{launch.HOST}:{port}/api/queue/events", headers={"Authorization": f"Bearer {token}"})
    opener = build_opener(ProxyHandler({}))
    command = [sys.executable, "-m", "mux_server.launcher", "--port", str(port)]
    if shutdown == "parent_exit":
        command.append("--parent-stdin")
    with subprocess.Popen(command, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True) as server:
        try:
            deadline = time.monotonic() + 10
            while True:
                try:
                    stream = opener.open(request, timeout=5)
                    break
                except OSError:
                    if server.poll() is not None or time.monotonic() >= deadline:
                        raise
                    time.sleep(0.05)
            with stream:
                assert stream.readline().startswith(b"data:")
                assert stream.readline() == b"\n"
                if shutdown == "interrupt":
                    server.send_signal(signal.SIGINT)
                else:
                    server.stdin.close()
                    server.stdin = None
                assert stream.read() == b""
                output, _ = server.communicate(timeout=10)
            assert "Application shutdown complete." in output, output
            assert "Traceback" not in output, output
            assert server.returncode == 0, output
        finally:
            if server.poll() is None:
                server.kill()


@pytest.mark.skipif(os.name != "posix", reason="uses POSIX signals to terminate the test daemon")
def test_daemon_returns_after_readiness_and_keeps_serving(tmp_path, monkeypatch):
    media = tmp_path / "media"
    media.mkdir()
    monkeypatch.setenv("BATCHMUXER_ROOTS", str(media))
    monkeypatch.setenv("BATCHMUXER_DATA_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("BATCHMUXER_TOKEN", "daemon-test-token")
    command = [sys.executable, "-m", "mux_server.launcher", "--port", "0"]
    pid, port = launch.start_daemon(command, tmp_path / "state")
    try:
        assert os.getsid(pid) == pid
        opener = build_opener(ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{port}/health", timeout=5) as response:
            assert json.load(response)["version"] == "1.0.0"
    finally:
        os.kill(pid, signal.SIGTERM)
        os.waitpid(pid, 0)
