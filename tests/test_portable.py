import errno
import socket
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import patch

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
