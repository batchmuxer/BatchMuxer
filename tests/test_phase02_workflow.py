"""End-to-end read-only Phase 2 workflow using real synthetic video and silent audio."""
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from mux_core.inspection import Inspection
from mux_core.selection import SelectionPreview


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe") and
                     importlib.util.find_spec("typer") and importlib.util.find_spec("rich"),
                     "media tools or CLI dependencies unavailable")
class Phase2Workflow(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.media = self.root / "media"
        self.media.mkdir()
        self.workspace = self.root / "staging"
        self.workspace.mkdir()
        from typer.testing import CliRunner
        self.runner = CliRunner()

    def invoke(self, args, code=0):
        from mux_cli.main import app
        result = self.runner.invoke(app, [str(x) for x in args])
        self.assertEqual(result.exit_code, code, f"{args}: {result.output}\n{result.exception}")
        return result.output

    def episode(self, name, *, reverse=False):
        path = self.media / name
        maps = ["-map", "1:a", "-map", "0:v"] if reverse else ["-map", "0:v", "-map", "1:a"]
        subprocess.run([
            "ffmpeg", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=black:s=64x48:r=5",
            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono",
            *maps, "-t", "0.6", "-c:v", "ffv1", "-c:a", "pcm_s16le",
            "-metadata:s:a:0", "language=eng", "-metadata:s:a:0", "title=Main", str(path),
        ], check=True, timeout=15)
        return path

    def test_archive_match_template_and_preview(self):
        first = self.episode("Sample.S01E01.mkv")
        second = self.episode("Sample.S01E02.mkv", reverse=True)
        sub = self.media / "Sample.S01E02.srt"
        sub.write_text("1\n00:00:00,000 --> 00:00:00,500\nSynthetic test caption\n", encoding="utf-8")
        original = [x.read_bytes() for x in (first, second, sub)]
        archive = self.root / "bundle.zip"
        with zipfile.ZipFile(archive, "w") as z:
            for p in (first, second, sub):
                z.write(p, p.name)
        acquired = json.loads(self.invoke(["acquire-archive", archive, "--workspace", self.workspace, "--backend", "zip"]))
        self.assertEqual(len(acquired["files"]), 3)
        staging = Path(acquired["staging_path"])
        report_path = self.root / "report.json"
        report_path.write_text(self.invoke(["match", staging, "--kind", "series", "--name", "Demo"]), encoding="utf-8")
        report = Inspection.model_validate_json(report_path.read_text())
        self.assertFalse(report.matches.issues)
        self.assertFalse(report.warnings)
        self.assertEqual(len(report.matches.groups), 2)
        reference = report.matches.groups[0]
        source = reference.assets[0]
        choices = self.root / "choices.json"
        choices.write_text(json.dumps([
            {"source_path": str(source.source.path), "stream_index": s.index, "kind": s.kind,
             **({"action": "encode", "audio_codec": "opus", "default": True} if s.kind == "audio" else {})}
            for s in source.streams
        ]))
        template = self.root / "template.yaml"
        template.write_text(self.invoke(["template-create", report_path, "--choices", choices, "--name", "Batch",
                                         "--reference", "S01E01"]), encoding="utf-8")
        preview = SelectionPreview.model_validate_json(self.invoke(["preview", report_path, template]))
        self.assertTrue(preview.ready)
        self.assertEqual([t.stream_index for t in preview.selections[0].tracks], [0, 1])
        self.assertEqual([t.stream_index for t in preview.selections[1].tracks], [1, 0])
        self.assertEqual(preview.selections[1].tracks[1].audio_codec, "opus")
        # Add a subtitle only for episode two without changing the template.
        ep2 = report.matches.groups[1]
        subs = next(a for a in ep2.assets if a.source.path.suffix == ".srt")
        override = self.root / "override.json"
        override.write_text(json.dumps([{"episode": {"season": 1, "episode": 2},
                                         "additional_tracks": [{"source_path": str(subs.source.path),
                                                                "stream_index": subs.streams[0].index,
                                                                "kind": "subtitle", "forced": True}]}]))
        fixed = SelectionPreview.model_validate_json(self.invoke(["preview", report_path, template, "--overrides", override]))
        self.assertTrue(fixed.ready)
        self.assertEqual(len(fixed.selections[1].tracks), 3)
        self.assertTrue(fixed.selections[1].tracks[-1].forced)
        # Preview with a missing expected episode returns structured blocking report and exit 2.
        options = self.root / "options.json"
        options.write_text('{"expected_episodes":[{"season":1,"episode":3}]}')
        report_path.write_text(self.invoke(["match", staging, "--kind", "series", "--name", "Demo", "--options", options]))
        blocked = SelectionPreview.model_validate_json(self.invoke(["preview", report_path, template], code=2))
        self.assertFalse(blocked.ready)
        self.assertEqual(blocked.match_issues[0].code, "missing_episode")
        self.assertEqual([x.read_bytes() for x in (first, second, sub)], original)
        self.assertEqual(len(list(staging.iterdir())), 3)

    def test_local_acquisition_and_url_confirmation_cli(self):
        path = self.episode("Movie.mkv")
        result = json.loads(self.invoke(["acquire-local", path]))
        self.assertEqual(result["method"], "local")
        self.assertEqual(result["files"][0]["path"], str(path))
        output = self.invoke(["acquire-url", "https://example.invalid/test", "--filename", "test.srt",
                              "--workspace", self.workspace], code=1)
        self.assertIn("opt-in", output)
        self.assertEqual(list(self.workspace.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
