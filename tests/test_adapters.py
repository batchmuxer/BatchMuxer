import importlib.util
import tempfile
import unittest
from pathlib import Path

import httpx

from mux_server.app import app


class ServerTests(unittest.IsolatedAsyncioTestCase):
    async def test_health(self):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as client:
            response = await client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "version": "0.1.0", "phase": "foundation"})

    async def test_no_execution_route(self):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as client:
            response = await client.post("/execute", json={})
        self.assertEqual(response.status_code, 404)


@unittest.skipUnless(importlib.util.find_spec("typer") and importlib.util.find_spec("rich"),
                     "Typer/Rich not installed")
class CLITests(unittest.TestCase):
    def invoke(self, args):
        from typer.testing import CliRunner
        from mux_cli.main import app as cli
        return CliRunner().invoke(cli, args)

    def test_version(self):
        result = self.invoke(["version"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(result.output.strip(), "0.1.0")

    def test_scan(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / "episode.mkv").touch()
            result = self.invoke(["scan", root])
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertIn("episode.mkv", result.output)

    def test_missing_probe(self):
        with tempfile.TemporaryDirectory() as root:
            result = self.invoke(["probe", str(Path(root) / "missing.mkv")])
            self.assertEqual(result.exit_code, 1, result.output)

    def test_doctor(self):
        result = self.invoke(["doctor"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("ffprobe", result.output)
