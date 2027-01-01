from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError

from mux_core.backends import discover_tools, run_tool
from mux_core.discovery import scan
from mux_core.errors import BackendError, PlanSafetyError
from mux_core.models import (
    Disposition, MediaAsset, MuxPlan, OutputJob, PlanApproval, Session,
    SourceSnapshot, Stream, TrackChoice,
)
from mux_core.planning import approve_plan, plan_digest, require_approved_plan
from mux_core.probing import parse_probe_json, probe


class FixtureCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()

    def file(self, name, content=b"example"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def plan(self):
        source = SourceSnapshot.from_path(self.file("input.mkv"))
        asset = MediaAsset(source=source, streams=(
            Stream(index=0, kind="video", codec="h264"),
            Stream(index=2, kind="audio", codec="aac"),
            Stream(index=3, kind="subtitle", codec="ass"),
        ))
        session = Session(name="Demo Movie", kind="movie", sources=(source,))
        job = OutputJob(output_path=self.root / "output.mkv", tracks=(
            TrackChoice(source_path=source.path, stream_index=0, kind="video"),
            TrackChoice(source_path=source.path, stream_index=2, kind="audio", action="encode", audio_codec="opus"),
            TrackChoice(source_path=source.path, stream_index=3, kind="subtitle", forced=True),
        ))
        return MuxPlan(session_id=session.id, assets=(asset,), jobs=(job,))


class ModelTests(FixtureCase):
    def test_session_movie_and_series(self):
        for kind in ("movie", "series"):
            self.assertEqual(Session(name=" Test ", kind=kind).name, "Test")

    def test_blank_session_rejected(self):
        with self.assertRaises(ValidationError):
            Session(name="  ", kind="movie")

    def test_relative_path_rejected(self):
        with self.assertRaises(ValidationError):
            SourceSnapshot(path=Path("relative.mkv"), size=1, mtime_ns=1)

    def test_video_encoding_rejected(self):
        with self.assertRaises(ValidationError):
            TrackChoice(source_path=self.root / "a.mkv", stream_index=0, kind="video", action="encode", audio_codec="opus")

    def test_audio_encode_requires_codec(self):
        with self.assertRaises(ValidationError):
            TrackChoice(source_path=self.root / "a.mkv", stream_index=0, kind="audio", action="encode")

    def test_copy_cannot_set_encoding_codec(self):
        with self.assertRaises(ValidationError):
            TrackChoice(source_path=self.root / "a.mkv", stream_index=0, kind="audio", audio_codec="aac")

    def test_supported_audio_encoder_contracts(self):
        for codec in ("opus", "aac", "ac3", "eac3", "flac", "vorbis", "mp3", "pcm"):
            TrackChoice(source_path=self.root / "a.mkv", stream_index=1, kind="audio", action="encode", audio_codec=codec)

    def test_unknown_stream_cannot_select(self):
        with self.assertRaises(ValidationError):
            TrackChoice(source_path=self.root / "a.mkv", stream_index=0, kind="unknown")

    def test_matroska_output_accepts_audio_and_requires_mkv_suffix(self):
        t = TrackChoice(source_path=self.root / "a.mkv", stream_index=0, kind="audio")
        self.assertEqual(OutputJob(output_path=self.root / "out.mkv", tracks=(t,)).tracks, (t,))
        video = TrackChoice(source_path=self.root / "a.mkv", stream_index=1, kind="video")
        with self.assertRaises(ValidationError):
            OutputJob(output_path=self.root / "out.mp4", tracks=(video,))

    def test_output_duplicate_tracks(self):
        t = TrackChoice(source_path=self.root / "a.mkv", stream_index=0, kind="video")
        with self.assertRaises(ValidationError):
            OutputJob(output_path=self.root / "out.mkv", tracks=(t, t))

    def test_duplicate_stream_indices_rejected(self):
        source = SourceSnapshot.from_path(self.file("a.mkv"))
        stream = Stream(index=0, kind="video")
        with self.assertRaises(ValidationError):
            MediaAsset(source=source, streams=(stream, stream))

    def test_plan_track_mismatch_rejected(self):
        plan = self.plan()
        data = plan.model_dump(mode="json")
        data["jobs"][0]["tracks"][0]["stream_index"] = 99
        with self.assertRaises(ValidationError):
            MuxPlan.model_validate(data)

    def test_input_overwrite_rejected(self):
        plan = self.plan()
        data = plan.model_dump(mode="json")
        data["jobs"][0]["output_path"] = str(plan.assets[0].source.path)
        with self.assertRaises(ValidationError):
            MuxPlan.model_validate(data)

    def test_attached_picture_not_valid_video(self):
        plan = self.plan()
        data = plan.model_dump(mode="json")
        data["assets"][0]["streams"][0]["disposition"]["attached_pic"] = True
        with self.assertRaises(ValidationError):
            MuxPlan.model_validate(data)

    def test_immutability(self):
        plan = self.plan()
        with self.assertRaises(ValidationError):
            plan.jobs[0].tracks[0].kind = "audio"
        self.assertIsInstance(plan.jobs, tuple)


class DiscoveryTests(FixtureCase):
    def test_recursive_sorted_deduplicated_supported_only(self):
        b = self.file("nested/b.ASS")
        audio = self.file("nested/audio.mka")
        a = self.file("a.MKV")
        subtitles = self.file("subtitles.mks")
        self.file("notes.txt")
        result = scan([self.root, a])
        self.assertEqual([x.path for x in result.files], [a, audio, b, subtitles])
        self.assertEqual(result.warnings, ())
        self.assertEqual(a.read_bytes(), b"example")

    def test_non_recursive(self):
        immediate = self.file("one.mp4")
        self.file("nested/two.mkv")
        self.assertEqual([x.path for x in scan([self.root], recursive=False).files], [immediate])

    def test_missing_and_unsupported_reported(self):
        missing = self.root / "absent"
        unsupported = self.file("notes.txt")
        result = scan([missing, unsupported])
        self.assertEqual(len(result.warnings), 2)
        self.assertFalse(result.files)

    def test_symlinks_not_followed(self):
        original = self.file("one.mp4")
        target = self.root / "nested"
        self.file("nested/two.mkv")
        alias = self.root / "alias"
        file_alias = self.root / "one-alias.mp4"
        try:
            alias.symlink_to(target, target_is_directory=True)
            file_alias.symlink_to(original)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        result = scan([self.root, alias])
        self.assertEqual(len(result.files), 2)
        self.assertTrue(any("symlink" in w.message for w in result.warnings))
        aliased_child = scan([alias / "two.mkv"])
        self.assertFalse(aliased_child.files)
        self.assertTrue(aliased_child.warnings)


class ProbeTests(FixtureCase):
    def test_normalize_and_sort(self):
        snapshot = SourceSnapshot.from_path(self.file("test.mkv"))
        payload = {
            "streams": [
                {"index": 3, "codec_type": "audio", "codec_name": "aac", "channels": 2, "sample_rate": "48000",
                 "tags": {"LANGUAGE": "jpn", "TITLE": "Japanese"}, "disposition": {"default": 1}},
                {"index": 0, "codec_type": "video", "codec_name": "h264", "width": 1920, "height": 1080},
                {"index": 4, "codec_type": "subtitle", "codec_name": "ass", "disposition": {"forced": "1"}},
                {"index": 5, "codec_type": "future", "duration": "N/A"},
            ],
            "format": {"format_name": "matroska,webm", "duration": "12.25", "tags": {"title": "demo"}},
        }
        result = parse_probe_json(snapshot, json.dumps(payload))
        self.assertEqual(result.duration_seconds, 12.25)
        self.assertEqual([s.index for s in result.streams], [0, 3, 4, 5])
        self.assertEqual(result.streams[1].sample_rate, 48000)
        self.assertEqual(result.streams[1].language, "jpn")
        self.assertTrue(result.streams[1].disposition.default)
        self.assertTrue(result.streams[2].disposition.forced)
        self.assertEqual(result.streams[3].kind, "unknown")

    def test_bad_payloads(self):
        snapshot = SourceSnapshot.from_path(self.file("test.mkv"))
        for payload in ("bad", "[]", "{}", '{"streams": [1]}', '{"streams": [{"index": true}]}',
                        '{"streams": [{"index": 0},{"index": 0}]}'):
            with self.subTest(payload=payload), self.assertRaises(BackendError):
                parse_probe_json(snapshot, payload)

    def test_bad_optional_fields_are_ignored(self):
        snapshot = SourceSnapshot.from_path(self.file("test.mkv"))
        result = parse_probe_json(snapshot, '{"streams":[{"index":0,"codec_type":"audio","channels":0,"sample_rate":"NaN","duration":"-1"}]}')
        self.assertIsNone(result.streams[0].channels)
        self.assertIsNone(result.streams[0].sample_rate)
        self.assertIsNone(result.streams[0].duration_seconds)

    def test_probe_missing_tool(self):
        path = self.file("test.mkv")
        with patch("mux_core.probing.shutil.which", return_value=None), self.assertRaises(BackendError):
            probe(path)

    def test_probe_detects_changed_source(self):
        path = self.file("test.mkv")
        def change(*args, **kwargs):
            path.write_bytes(b"changed media")
            return '{"streams":[]}'
        with patch("mux_core.probing.run_tool", side_effect=change), self.assertRaisesRegex(BackendError, "changed"):
            probe(path, executable="ffprobe")

    def test_probe_argv_not_shell(self):
        path = self.file("media ; weird $(name).mkv")
        with patch("mux_core.probing.run_tool", return_value='{"streams":[]}') as run:
            result = probe(path, executable="ffprobe")
        self.assertEqual(result.source.path, path)
        argv = run.call_args.args[0]
        self.assertEqual(argv[-1], str(path))
        self.assertIn("-protocol_whitelist", argv)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "media tools unavailable")
    def test_real_probe_synthetic_media(self):
        path = self.root / "synthetic.mkv"
        subprocess.run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
            "-i", "color=c=black:s=64x48:r=5", "-f", "lavfi",
            "-i", "anullsrc=r=48000:cl=mono", "-t", "0.6", "-c:v", "ffv1",
            "-c:a", "pcm_s16le", "-metadata:s:a:0", "language=eng", str(path),
        ], check=True, timeout=15)
        snapshot = SourceSnapshot.from_path(path)
        media = probe(path)
        self.assertEqual(media.source, snapshot)
        self.assertEqual([(s.kind, s.codec) for s in media.streams], [("video", "ffv1"), ("audio", "pcm_s16le")])
        self.assertEqual(media.streams[0].width, 64)
        self.assertEqual(media.streams[1].language, "eng")
        self.assertEqual(SourceSnapshot.from_path(path), snapshot)


class ApprovalTests(FixtureCase):
    def test_roundtrip_digest_and_approval(self):
        plan = self.plan()
        restored = MuxPlan.model_validate_json(plan.model_dump_json())
        self.assertEqual(plan_digest(restored), plan_digest(plan))
        approval = approve_plan(plan, approved_by="reviewer", confirm=True)
        require_approved_plan(restored, PlanApproval.model_validate_json(approval.model_dump_json()))
        self.assertFalse(plan.jobs[0].output_path.exists())

    def test_confirmation_required(self):
        with self.assertRaises(PlanSafetyError):
            approve_plan(self.plan(), approved_by="reviewer")

    def test_unapproved_plan_rejected(self):
        with self.assertRaisesRegex(PlanSafetyError, "not been approved"):
            require_approved_plan(self.plan(), None)

    def test_changed_plan_rejected(self):
        plan = self.plan()
        approval = approve_plan(plan, approved_by="reviewer", confirm=True)
        data = plan.model_dump(mode="json")
        data["jobs"][0]["title"] = "Different title"
        with self.assertRaisesRegex(PlanSafetyError, "differs"):
            require_approved_plan(MuxPlan.model_validate(data), approval)

    def test_stale_source_rejected(self):
        plan = self.plan()
        approval = approve_plan(plan, approved_by="reviewer", confirm=True)
        plan.assets[0].source.path.write_bytes(b"changed")
        with self.assertRaisesRegex(PlanSafetyError, "source changed"):
            require_approved_plan(plan, approval)

    def test_existing_output_rejected(self):
        plan = self.plan()
        plan.jobs[0].output_path.write_bytes(b"existing")
        with self.assertRaisesRegex(PlanSafetyError, "already exists"):
            approve_plan(plan, approved_by="reviewer", confirm=True)
        self.assertEqual(plan.jobs[0].output_path.read_bytes(), b"existing")

    def test_symlink_output_parent_rejected(self):
        plan = self.plan()
        target = self.root / "actual"
        target.mkdir()
        alias = self.root / "alias"
        try:
            alias.symlink_to(target, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        data = plan.model_dump(mode="json")
        data["jobs"][0]["output_path"] = str(alias / "out.mkv")
        with self.assertRaisesRegex(PlanSafetyError, "canonical"):
            approve_plan(MuxPlan.model_validate(data), approved_by="reviewer", confirm=True)

    def test_bypassed_validation_rejected_on_approval(self):
        plan = self.plan()
        output = plan.jobs[0].model_copy(update={"tracks": ()})
        changed = plan.model_copy(update={"jobs": (output,)})
        with self.assertRaisesRegex(PlanSafetyError, "invalid plan"):
            approve_plan(changed, approved_by="reviewer", confirm=True)

    def test_output_cannot_be_parent_of_another_output(self):
        plan = self.plan()
        first = plan.jobs[0]
        second = OutputJob(output_path=first.output_path / "nested.mkv", tracks=first.tracks)
        changed = MuxPlan(session_id=plan.session_id, assets=plan.assets, jobs=(first, second))
        with self.assertRaisesRegex(PlanSafetyError, "another output"):
            approve_plan(changed, approved_by="reviewer", confirm=True)

    def test_approval_requires_aware_timestamp(self):
        plan = self.plan()
        with self.assertRaises(ValidationError):
            PlanApproval(plan_id=plan.id, digest=plan_digest(plan), approved_by="reviewer", approved_at=datetime.now())


class BackendTests(unittest.TestCase):
    def test_tool_availability(self):
        with patch("mux_core.backends.shutil.which", side_effect=lambda name: "/bin/7zz" if name == "7zz" else None):
            statuses = {t.name: t for t in discover_tools()}
        self.assertFalse(statuses["ffprobe"].available)
        self.assertEqual(statuses["7zip"].executable, "/bin/7zz")

    def test_safe_process_failed_exit(self):
        with patch("mux_core.backends.subprocess.run", return_value=subprocess.CompletedProcess(["tool"], 2, "", "bad")) as run:
            with self.assertRaisesRegex(BackendError, "exit 2"):
                run_tool(["tool", "a;b"])
        self.assertEqual(run.call_args.args[0], ["tool", "a;b"])
        self.assertFalse(run.call_args.kwargs["shell"])

    def test_backend_timeout(self):
        with patch("mux_core.backends.subprocess.run", side_effect=subprocess.TimeoutExpired("tool", 1)):
            with self.assertRaisesRegex(BackendError, "timed out"):
                run_tool(["tool"], timeout=1)


if __name__ == "__main__":
    unittest.main()
