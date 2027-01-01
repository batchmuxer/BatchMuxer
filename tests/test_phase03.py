"""Approved planning/execution tests including real audio encoding and mocked final mux."""
from __future__ import annotations

import shutil
import subprocess
import threading
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError

from mux_core.artifacts import write_new_json
from mux_core.discovery import scan
from mux_core.encoding import audio_command
from mux_core.errors import MetadataError, PlanSafetyError, ExecutionError
from mux_core.execution import execute_job, _process
from mux_core.inspection import Inspection, inspect_session
from mux_core.matching import EpisodeKey, match_session
from mux_core.models import Session
from mux_core.metadata import MetadataBundle, TitleMetadata, EpisodeMetadata, TVmazeImportOptions, apply_tvmaze_metadata, tvmaze_metadata, search_tvmaze
from mux_core.models import AudioSettings, ExternalAttachment, MuxPlan, OutputJob, SourceSnapshot, MediaAsset, Stream, Tag, TrackChoice
from mux_core.muxing import Identification, IdentifiedTrack, MuxTrack, translate_stream, build_mux_command, identify
from mux_core.output import OutputNaming, materialize_plan, preview_outputs, render_filename
from mux_core.planning import approve_plan, plan_digest
from mux_core.probing import probe
from mux_core.selection import GroupSelection, SelectionPreview, derive_template, preview_selection
from mux_core.validation import validate_output
from mux_core.tag_xml import parse_tags


class NamingMetadataTests(unittest.TestCase):
    def test_portable_filename(self):
        self.assertEqual(render_filename("{series} - S{season:02d}E{episode:02d}",
                                        {"series": "Demo", "season": 1, "episode": 2}), "Demo - S01E02.mkv")
        self.assertEqual(render_filename("{show} {{show}}", {"series": "Demo"}), "Demo {show}.mkv")
        for pattern in ("../x", "CON", "{title.__class__}", "{title!r}", "{season:999999d}", "{unknown}", "bad:filename"):
            with self.subTest(pattern=pattern), self.assertRaises(MetadataError):
                render_filename(pattern, {"title": "Demo", "season": 1})

    def test_tvmaze_explicit_opt_in(self):
        with self.assertRaises(MetadataError):
            search_tvmaze("Demo")

    def test_mocked_tvmaze_metadata(self):
        from mux_core.matching import EpisodeKey
        show = {"id": 7, "name": "Demo", "premiered": "2020-01-01", "summary": "<p>A &amp; B</p>"}
        episode = {"season": 1, "number": 2, "name": "Second", "summary": "<b>Synopsis</b>", "airdate": "2020-01-02"}
        with patch("mux_core.metadata._fetch", side_effect=[show, [episode]]) as fetch:
            result = tvmaze_metadata(7, (EpisodeKey(season=1, episode=2), EpisodeKey(season=1, episode=3)), allow_network=True)
        self.assertEqual([call.args[0] for call in fetch.call_args_list], ["/shows/7", "/shows/7/episodes?specials=1"])
        self.assertEqual(len(result.episodes), 1)
        self.assertEqual(result.title.synopsis, "A & B")
        self.assertEqual(result.episodes[0].title, "Second")

    def test_tvmaze_preserves_optional_fields_and_selected_tag_order(self):
        episode = EpisodeKey.parse("S03E02")
        retrieved = MetadataBundle(title=TitleMetadata(title="Fetched", tvmaze_id=4), episodes=(
            EpisodeMetadata(episode=episode, title="New", synopsis="Description", rating=8.4, airdate="2020-05-01"),
        ))
        current = MetadataBundle(title=TitleMetadata(title="Manual"), episodes=(EpisodeMetadata(episode=episode, title="Keep"),))
        options = TVmazeImportOptions(episodes=(episode,), reference_fields=("airdate",), tags=("RATING", "SUMMARY"))
        result = apply_tvmaze_metadata(current, retrieved, options).episodes[0]
        self.assertEqual(result.title, "Keep")
        self.assertEqual(result.airdate, "2020-05-01")
        self.assertIsNone(result.rating)
        self.assertEqual([(tag.name, tag.value) for tag in result.extra_tags],
                         [("RATING", "8.4"), ("SUMMARY", "Description")])

    def test_tvmaze_uses_custom_tag_names_and_rejects_collisions(self):
        key = EpisodeKey.parse("S01E02")
        current = MetadataBundle(title=TitleMetadata(title="Manual"))
        retrieved = MetadataBundle(title=TitleMetadata(title="Series"), episodes=(
            EpisodeMetadata(episode=key, title="An episode", synopsis="Description"),
        ))
        options = TVmazeImportOptions(episodes=(key,), tags=("EPISODE_TITLE", "SUMMARY"),
                                      tag_names={"EPISODE_TITLE": "Title", "SUMMARY": "Plot summary"})
        episode, = apply_tvmaze_metadata(current, retrieved, options).episodes
        self.assertEqual([(tag.name, tag.value) for tag in episode.extra_tags],
                         [("TITLE", "An episode"), ("PLOT_SUMMARY", "Description")])
        with self.assertRaisesRegex(ValueError, "different tag name"):
            TVmazeImportOptions(tags=("EPISODE_TITLE", "SUMMARY"), tag_names={"EPISODE_TITLE": "summary"})

    def test_tag_xml_supports_inline_binary_and_rejects_file_reads(self):
        xml = '<Tags><Tag><Simple><Name>BINARY_TEST</Name><Binary>aGk=</Binary></Simple></Tag></Tags>'
        self.assertEqual(parse_tags(xml).findtext(".//Binary"), "aGk=")
        with self.assertRaisesRegex(ValueError, "inline base64"):
            parse_tags(xml.replace("aGk=", "@/etc/passwd"))
        with self.assertRaisesRegex(ValueError, "self-contained"):
            parse_tags('<!DOCTYPE Tags [<!ENTITY test "expanded">]>' + xml)
        with self.assertRaisesRegex(ValueError, "UID targets"):
            parse_tags(xml.replace("<Tag>", "<Tag><Targets><TrackUID>8</TrackUID></Targets>"))

    def test_tvmaze_applies_only_selected_tags_to_selected_episodes(self):
        first, second = EpisodeKey.parse("S04E08"), EpisodeKey.parse("S04E09")
        retrieved = MetadataBundle(title=TitleMetadata(title="Fetched Series", tvmaze_id=10), episodes=(
            EpisodeMetadata(episode=first, title="Fetched {title}", synopsis="First description", tvmaze_id=15),
            EpisodeMetadata(episode=second, title="Other title"),
        ))
        original = MetadataBundle(title=TitleMetadata(title="My Batch"), episodes=(
            EpisodeMetadata(episode=first, title="My reference", container_title="Manual title",
                            format_tokens=True, extra_tags=(Tag(name="COMMENT", value="Keep this"),)),
        ))
        result = apply_tvmaze_metadata(original, retrieved, TVmazeImportOptions(
            episodes=(first,), reference_titles=False, tags=("EPISODE_TITLE", "TVMAZE_ID")))
        self.assertEqual(result.title, original.title)
        episode, = result.episodes
        self.assertEqual(episode.title, "My reference")
        self.assertEqual(episode.container_title, "Manual title")
        self.assertEqual({tag.name: tag.value for tag in episode.extra_tags},
                         {"COMMENT": "Keep this", "EPISODE_TITLE": "Fetched {{title}}", "TVMAZE_ID": "15"})



class Fixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()

    def asset(self):
        source = self.root / "input.mkv"
        source.write_bytes(b"sample")
        return MediaAsset(source=SourceSnapshot.from_path(source), streams=(
            Stream(index=8, kind="video", codec="h264", width=64, height=48),
            Stream(index=3, kind="audio", codec="aac", language="eng", channels=2),
        ))

    def make_plan(self, asset, *, audio_action="copy", audio_codec=None):
        from uuid import uuid4
        job = OutputJob(output_path=self.root / "output.mkv", tracks=(
            TrackChoice(source_path=asset.source.path, stream_index=next(s.index for s in asset.streams if s.kind=="video"), kind="video"),
            TrackChoice(source_path=asset.source.path, stream_index=next(s.index for s in asset.streams if s.kind=="audio"), kind="audio",
                        action=audio_action, audio_codec=audio_codec),
        ))
        return MuxPlan(session_id=uuid4(), assets=(asset,), jobs=(job,))


class MappingTests(Fixture):
    def test_reference_mux_options_are_validated_and_bound_to_translated_track_ids(self):
        asset = self.asset()
        path = asset.source.path
        video = TrackChoice(source_path=path, stream_index=8, kind="video",
                            mux_options={"display_dimensions": "1280x650", "cues": "all", "sync_factor": "1000/1001"})
        job = OutputJob(output_path=self.root / "out.mkv", tracks=(video,))
        self.assertEqual(job.required_schema_version, 4)
        args = build_mux_command("mkvmerge", job, (MuxTrack(path, 37, video),), self.root / "temporary.mkv")
        self.assertEqual(args[args.index("--display-dimensions") + 1], "37:1280x650")
        self.assertEqual(args[args.index("--cues") + 1], "37:all")
        self.assertEqual(args[args.index("--sync") + 1], "37:0,1000/1001")
        with self.assertRaises(ValidationError):
            TrackChoice(source_path=path, stream_index=8, kind="video",
                        mux_options={"fix_bitstream_timing_information": "yes"})
        with self.assertRaises(ValidationError):
            TrackChoice(source_path=path, stream_index=8, kind="video", mux_options={"audio_emphasis": "none"})

    def test_non_equivalent_ids(self):
        asset = self.asset()
        info = Identification((IdentifiedTrack(42, "video", "V_MPEG4/ISO/AVC", "AVC/H.264", {"pixel_dimensions":"64x48"}),
                               IdentifiedTrack(19, "audio", "A_AAC", "AAC", {"language":"eng", "audio_channels":2})), ())
        self.assertEqual(translate_stream(asset, 8, info), 42)
        self.assertEqual(translate_stream(asset, 3, info), 19)
        plan = self.make_plan(asset)
        job = plan.jobs[0]
        command = build_mux_command("mkvmerge", job, (MuxTrack(asset.source.path,42,job.tracks[0]),
                                    MuxTrack(asset.source.path,19,job.tracks[1])), self.root/"temp.mkv")
        self.assertIn("0:42,0:19", command)
        self.assertIn("--no-attachments", command)
        self.assertIn("42", command)
        self.assertIn("19", command)

    def test_ambiguous_mapping_blocks(self):
        asset = self.asset()
        duplicate = IdentifiedTrack(5,"audio","A_AAC","AAC",{"audio_channels":2})
        second = IdentifiedTrack(6,"audio","A_AAC","AAC",{"audio_channels":2})
        with self.assertRaises(ExecutionError):
            translate_stream(asset,3,Identification((duplicate,second),()))

    def test_audio_argv_never_video(self):
        asset = self.asset()
        job = self.make_plan(asset,audio_action="encode",audio_codec="opus").jobs[0]
        argv = audio_command("ffmpeg",job.tracks[1],self.root/"audio.mka")
        self.assertIn("-vn",argv)
        self.assertIn("0:3",argv)
        self.assertIn("libopus",argv)
        with self.assertRaises(ExecutionError):
            audio_command("ffmpeg",job.tracks[0],self.root/"video.mkv")

    def test_advanced_audio_options_and_sync_are_bounded_to_the_plan(self):
        asset = self.asset()
        legacy = self.make_plan(asset, audio_action="encode", audio_codec="opus")
        job = legacy.jobs[0]
        video, audio = job.tracks
        legacy_audio = audio.model_dump(mode="json")
        self.assertTrue({"audio_settings", "commentary", "delay_ms"}.isdisjoint(legacy_audio))
        settings = AudioSettings(bitrate_kbps=128, channels=1, sample_rate=48000,
                                 rate_control="vbr", gain_db=-2, highpass_hz=80)
        advanced = TrackChoice(**legacy_audio, audio_settings=settings, commentary=True, delay_ms=-125)
        argv = audio_command("ffmpeg", advanced, self.root / "audio.mka")
        for flag, expected in {"-map": "0:3", "-vbr": "on", "-b:a": "128k", "-ac": "1",
                               "-ar": "48000", "-af": "highpass=f=80,volume=-2dB"}.items():
            self.assertEqual(argv[argv.index(flag) + 1], expected)
        self.assertIn("-vn", argv)

        updated = job.model_copy(update={"tracks": (video, advanced)})
        with self.assertRaisesRegex(ValidationError, "schema version 2"):
            MuxPlan(session_id=legacy.session_id, assets=legacy.assets, jobs=(updated,))
        versioned = MuxPlan(schema_version=2, session_id=legacy.session_id, assets=legacy.assets, jobs=(updated,))
        self.assertEqual(MuxPlan.model_validate_json(versioned.model_dump_json()), versioned)
        mux = build_mux_command("mkvmerge", updated, (MuxTrack(asset.source.path, 42, video),
                                MuxTrack(self.root / "audio.mka", 19, advanced)), self.root / "temp.mkv")
        self.assertEqual(mux[mux.index("--sync") + 1], "19:-125")
        self.assertEqual(mux[mux.index("--commentary-flag") + 1], "19:yes")

        with self.assertRaisesRegex(ValidationError, "sample rate"):
            TrackChoice(**legacy_audio, audio_settings=AudioSettings(sample_rate=44100))

    def test_approval_required_before_artifacts(self):
        plan = self.make_plan(self.asset())
        with self.assertRaises(PlanSafetyError):
            execute_job(plan,None,plan.jobs[0].id,artifact_root=self.root/"artifacts")
        self.assertFalse((self.root/"artifacts").exists())

    def test_approval_artifact_never_overwrites(self):
        plan = self.make_plan(self.asset())
        approval = approve_plan(plan,approved_by="operator",confirm=True)
        path = write_new_json(self.root/"approval.json",approval)
        with self.assertRaises(FileExistsError):
            write_new_json(path,approval)

    def test_missing_mkvmerge_reports_failure(self):
        plan = self.make_plan(self.asset())
        approval = approve_plan(plan,approved_by="tester",confirm=True)
        with patch("mux_core.execution.shutil.which", return_value=None):
            result = execute_job(plan,approval,plan.jobs[0].id,artifact_root=self.root/"artifacts")
        self.assertEqual(result.state,"failed")
        self.assertIn("mkvmerge",result.error)
        self.assertFalse(plan.jobs[0].output_path.exists())
        self.assertTrue((result.artifact_dir/"result.json").is_file())

    def test_precancelled_job(self):
        plan = self.make_plan(self.asset())
        approval = approve_plan(plan,approved_by="tester",confirm=True)
        event = threading.Event()
        event.set()
        result = execute_job(plan,approval,plan.jobs[0].id,artifact_root=self.root/"artifacts",cancel=event)
        self.assertEqual(result.state,"cancelled")
        self.assertFalse(plan.jobs[0].output_path.exists())

    def test_output_attachment_matches_are_unique(self):
        asset = self.asset()
        base = self.make_plan(asset)
        attachment = Stream(index=12, kind="attachment", attachment_name="notes.txt")
        asset = MediaAsset(source=asset.source, streams=(*asset.streams, attachment))
        external = ExternalAttachment(source=asset.source, name="notes.txt", mime_type="text/plain")
        original = base.jobs[0]
        job = OutputJob(output_path=original.output_path,
                        tracks=(*original.tracks, TrackChoice(source_path=asset.source.path, stream_index=12, kind="attachment")),
                        attachments=(external,))
        plan = MuxPlan(session_id=base.session_id, assets=(asset,), jobs=(job,))
        notes = Stream(index=7, kind="attachment", attachment_name="notes.txt", attachment_mime="text/plain")

        def output(other):
            return MediaAsset(source=asset.source, container="matroska,webm", streams=(*asset.streams[:2], notes, other))

        validate_output(plan, job, output(Stream(index=9, kind="attachment", attachment_name="notes.txt")))
        with self.assertRaisesRegex(ExecutionError, "attachment metadata"):
            validate_output(plan, job, output(Stream(index=9, kind="attachment", attachment_name="wrong.txt")))


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"media executables unavailable")
class RealMediaTests(Fixture):
    def synthetic(self):
        source = self.root/"media.mkv"
        subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-f","lavfi","-i","color=c=black:s=64x48:r=5",
                        "-f","lavfi","-i","anullsrc=r=48000:cl=mono","-t","0.6","-c:v","ffv1","-c:a","pcm_s16le",
                        str(source)],check=True,timeout=20)
        return source

    def test_materialize_resolved_plan_deterministically(self):
        source = self.synthetic()
        report = inspect_session([source],name="Demo",kind="movie")
        group = report.matches.groups[0]
        asset = group.assets[0]
        choices = tuple(TrackChoice(source_path=source,stream_index=s.index,kind=s.kind) for s in asset.streams)
        preview = SelectionPreview(session_id=report.session.id,selections=(GroupSelection(tracks=choices),),ready=True)
        metadata = MetadataBundle(title=TitleMetadata(title="Demo: film",year=2020))
        plan = materialize_plan(report,preview,output_dir=self.root/"outputs",metadata=metadata)
        same = materialize_plan(report,preview,output_dir=self.root/"outputs",metadata=metadata)
        self.assertEqual(plan_digest(plan),plan_digest(same))
        self.assertEqual(plan.jobs[0].output_path.name,"Demo_ film (2020).mkv")
        self.assertFalse(plan.jobs[0].output_path.exists())
        self.assertEqual(plan.jobs[0].tracks[0].default, asset.streams[0].disposition.default)

    def test_series_output_template_and_collision_report(self):
        source = self.synthetic().rename(self.root / "Demo.S01E02.mkv")
        report = inspect_session([source], name="Demo", kind="series")
        group, = report.matches.groups
        asset, = group.assets
        choices = tuple(TrackChoice(source_path=source, stream_index=stream.index, kind=stream.kind) for stream in asset.streams)
        preview = SelectionPreview(session_id=report.session.id, selections=(GroupSelection(episode=group.episode, tracks=choices),), ready=True)
        info = MetadataBundle(title=TitleMetadata(title="Breaking Bad"),
                              episodes=(EpisodeMetadata(episode=group.episode, title="Example / Title"),))
        output_dir = self.root / "new"
        options = {"output_dir": output_dir, "metadata": info,
                   "pattern": "{show} S{season:02}E{episode:02} {episode_title} {resolution} {videoCodec} {audioCodec}.mkv",
                   "naming": OutputNaming(directory_pattern="{show}/Season {season:02}", separator=".")}
        row, = preview_outputs(report, preview, **options)
        expected = output_dir / "Breaking.Bad" / "Season 01" / "Breaking.Bad S01E02 Example._.Title 64x48 ffv1 pcm_s16le.mkv"
        self.assertEqual(row.path, expected)
        self.assertFalse(row.issues)
        self.assertFalse(output_dir.exists())
        self.assertEqual(materialize_plan(report, preview, **options).jobs[0].output_path, row.path)

        expected.parent.mkdir(parents=True)
        expected.write_bytes(b"preexisting")
        row, = preview_outputs(report, preview, **options)
        self.assertIn("output already exists", row.issues)
        with self.assertRaisesRegex(PlanSafetyError, "output already exists"):
            materialize_plan(report, preview, **options)
        self.assertEqual(expected.read_bytes(), b"preexisting")
        with self.assertRaises(MetadataError):
            preview_outputs(report, preview, **{**options, "naming": OutputNaming(directory_pattern="../outside")})

    def test_folder_with_standalone_ancillary_files_can_plan(self):
        source = self.synthetic()
        chapters = self.root / "chapters.xml"
        chapters.write_text("<Chapters/>", encoding="utf-8")
        self.assertIn(chapters, {file.path for file in scan([self.root]).files})

        report = inspect_session([self.root], name="Demo", kind="movie")
        self.assertEqual(tuple(asset.path for asset in report.session.sources), (source,))
        self.assertFalse(report.warnings)
        self.assertFalse(report.matches.issues)

        explicit = inspect_session([source, chapters], name="Demo", kind="movie")
        self.assertEqual(explicit.warnings[0].path, chapters)
        self.assertIn("configured separately", explicit.warnings[0].message)

    @unittest.skipUnless(shutil.which("mkvmerge"), "MKVMerge executable unavailable")
    def test_distinguish_ac3_from_eac3_using_installed_tools(self):
        path = self.root / "dolby.mka"
        subprocess.run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "sine=sample_rate=48000",
            "-map", "0:a", "-map", "0:a", "-t", "0.2", "-c:a:0", "ac3", "-c:a:1", "eac3",
            "-disposition:a:0", "0", "-disposition:a:1", "0", str(path),
        ], check=True, timeout=20)
        asset = probe(path)
        info = identify(path, executable=shutil.which("mkvmerge"))
        ids = {track.codec_id: track.id for track in info.tracks}
        for stream, codec_id in zip(asset.streams, ("A_AC3", "A_EAC3"), strict=True):
            self.assertEqual(translate_stream(asset, stream.index, info), ids[codec_id])

    @unittest.skipUnless(shutil.which("mkvmerge"), "MKVMerge executable unavailable")
    def test_identify_standalone_subrip_without_matroska_codec_id(self):
        path = self.root / "captions.srt"
        path.write_text("1\n00:00:00,000 --> 00:00:00,500\nSynthetic subtitle\n", encoding="utf-8")
        stream, = probe(path).streams
        info = identify(path, executable=shutil.which("mkvmerge"))
        track, = info.tracks
        self.assertEqual(translate_stream(probe(path), stream.index, info), track.id)

    def test_real_audio_encode_and_mock_final_mux(self):
        source = self.synthetic()
        asset = probe(source)
        plan = self.make_plan(asset,audio_action="encode",audio_codec="opus")
        approval = approve_plan(plan,approved_by="tester",confirm=True)
        before = source.read_bytes()
        seen = []
        def identify_fake(path, **kwargs):
            actual = probe(path)
            return Identification(tuple(IdentifiedTrack(100+s.index,s.kind,
                                "V_FFV1" if s.kind=="video" else ("A_OPUS" if s.codec=="opus" else "A_PCM/INT/LIT"),
                                s.codec or "",{}) for s in actual.streams),())
        def process_fake(args, log, **kwargs):
            if args[0] == "fake-mkvmerge":
                seen.append(args)
                dest = Path(args[args.index("--output")+1])
                intermediate = next(Path(arg) for arg in args if arg.endswith(".mka"))
                # Test double only: exercise real output validation and publication;
                # production implementation never uses FFmpeg as final muxer.
                subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-i",str(source),"-i",str(intermediate),
                                "-map","0:v:0","-map","1:a:0","-c","copy",str(dest)],check=True,timeout=20)
                return 0
            return _process(args,log,**kwargs)
        with patch("mux_core.execution.identify",side_effect=identify_fake), patch("mux_core.execution._process",side_effect=process_fake):
            result = execute_job(plan,approval,plan.jobs[0].id,artifact_root=self.root/"artifacts",mkvmerge="fake-mkvmerge")
        self.assertEqual(result.state,"succeeded",result.error)
        output = probe(result.output_path)
        self.assertEqual([s.codec for s in output.streams],["ffv1","opus"])
        self.assertEqual(source.read_bytes(),before)
        self.assertTrue(seen)
        with self.assertRaises(PlanSafetyError):
            execute_job(plan,approval,plan.jobs[0].id,artifact_root=self.root/"artifacts",mkvmerge="fake-mkvmerge")

    @unittest.skipUnless(shutil.which("mkvmerge"),"MKVMerge executable unavailable")
    def test_real_mkvmerge_pipeline(self):
        source = self.synthetic()
        asset = probe(source)
        plan = self.make_plan(asset,audio_action="encode",audio_codec="opus")
        approval = approve_plan(plan,approved_by="tester",confirm=True)
        result = execute_job(plan,approval,plan.jobs[0].id,artifact_root=self.root/"artifacts")
        self.assertEqual(result.state,"succeeded",result.error)
        self.assertEqual([s.codec for s in probe(result.output_path).streams],["ffv1","opus"])


class TrackOnlyOutputTests(Fixture):
    def fixture_selection(self):
        path = self.root / "Source.S04E01.mkv"
        path.write_bytes(b"protected fixture bytes")
        asset = MediaAsset(source=SourceSnapshot.from_path(path), streams=(
            Stream(index=2, kind="audio", codec="eac3", language="eng", channels=6),
            Stream(index=7, kind="subtitle", codec="subrip", language="eng", title="Original"),
        ))
        session = Session(name="Fixture", kind="series", sources=(asset.source,))
        matches = match_session(session, [asset])
        inspection = Inspection(session=session, matches=matches)
        choices = tuple(TrackChoice(source_path=path, stream_index=stream.index, kind=stream.kind) for stream in asset.streams)
        template = derive_template(matches, name="Tracks", reference=EpisodeKey.parse("S04E01"), choices=choices)
        return asset, inspection, preview_selection(matches, template)

    def test_native_names_approval_and_collision(self):
        asset, inspection, preview = self.fixture_selection()
        target = self.root / "downloads"
        naming = OutputNaming(mode="standalone")
        plan = materialize_plan(inspection, preview, naming=naming, output_dir=target)
        self.assertEqual([job.output_path.name for job in plan.jobs],
                         ["Fixture - S04E01 - 01 audio.eac3", "Fixture - S04E01 - 02 subtitle.srt"])
        self.assertFalse(target.exists())
        self.assertTrue(all(job.extract and job.title is None and not job.tags for job in plan.jobs))
        mkv = materialize_plan(inspection, preview, output_dir=target)
        approval = approve_plan(mkv, approved_by="test", confirm=True)
        with self.assertRaisesRegex(PlanSafetyError, "differs"):
            execute_job(plan, approval, plan.jobs[0].id, artifact_root=self.root / "logs")
        self.assertFalse((self.root / "logs").exists())
        with self.assertRaisesRegex(ValidationError, "extension must match"):
            modified = plan.jobs[0].model_copy(update={"output_path": target / "incorrect.wav"})
            MuxPlan(schema_version=3, session_id=plan.session_id, assets=(asset,), jobs=(modified,))
        target.mkdir()
        plan.jobs[0].output_path.write_bytes(b"existing")
        rows = preview_outputs(inspection, preview, naming=naming, output_dir=target)
        self.assertEqual(rows[0].issues, ("output already exists",))
        with self.assertRaisesRegex(PlanSafetyError, "already exists"):
            materialize_plan(inspection, preview, naming=naming, output_dir=target)
        self.assertEqual(plan.jobs[0].output_path.read_bytes(), b"existing")

    def test_standalone_type_filter_preserves_the_template_selection(self):
        asset, inspection, preview = self.fixture_selection()
        bonus = self.root / "Show.S04E01.mkv"
        bonus.write_bytes(b"original video fixture")
        video = MediaAsset(source=SourceSnapshot.from_path(bonus), streams=(Stream(index=8, kind="video", codec="h264"),))
        session = Session(name=inspection.session.name, kind="series", sources=(asset.source, video.source))
        matches = match_session(session, [asset, video])
        inspection = Inspection(session=session, matches=matches)
        choices = (*preview.selections[0].tracks, TrackChoice(source_path=bonus, stream_index=8, kind="video"))
        template = derive_template(matches, name="All tracks", reference=EpisodeKey.parse("S04E01"), choices=choices)
        resolved = preview_selection(matches, template)
        for selected in ("audio", "subtitle"):
            with self.subTest(selected=selected):
                plan = materialize_plan(inspection, resolved, output_dir=self.root,
                                        naming=OutputNaming(mode="standalone", standalone_tracks=selected))
                self.assertEqual(len(plan.jobs), 1)
                self.assertEqual(plan.jobs[0].tracks[0].kind, selected)
        mkv = materialize_plan(inspection, resolved, output_dir=self.root)
        self.assertEqual([track.kind for track in mkv.jobs[0].tracks], ["audio", "subtitle", "video"])

    def test_segment_title_and_tags_override_or_remove_batch_values(self):
        _, inspection, preview = self.fixture_selection()
        metadata = MetadataBundle(
            title=TitleMetadata(title="Fixture", year=2025, container_title="Season title",
                                extra_tags=(Tag(name="SUMMARY", value="Session description"), Tag(name="SERIES_TITLE", value="Explicit series"))),
            episodes=(EpisodeMetadata(episode=EpisodeKey.parse("S04E01"), title="An episode",
                container_title="", remove_tags=("SERIES_TITLE", "DATE_RELEASED"),
                extra_tags=(Tag(name="SUMMARY", value="Episode description"),)),),
        )
        plan = materialize_plan(inspection, preview, metadata=metadata, output_dir=self.root)
        job = plan.jobs[0]
        self.assertEqual(job.title, "")
        tags = {tag.name: tag.value for tag in job.tags}
        self.assertEqual(tags["SUMMARY"], "Episode description")
        self.assertNotIn("DATE_RELEASED", tags)
        self.assertNotIn("SERIES_TITLE", tags)

    def test_reference_title_only_changes_episode_title_token_and_preserves_source(self):
        _, inspection, preview = self.fixture_selection()
        episode = EpisodeKey.parse("S04E01")
        reference = EpisodeMetadata(episode=episode, title="Coast / sea", synopsis="Reference description",
                                    airdate="2026-01-15")
        metadata = MetadataBundle(title=TitleMetadata(title="Fixture", year=2026, tvmaze_id=77), episodes=(reference,))
        plan = materialize_plan(inspection, preview, output_dir=self.root, metadata=metadata,
                                pattern="{title} {season_number:02}x{episode_number:02} {episode_title}")
        job = plan.jobs[0]
        self.assertEqual(job.output_path.name, "Fixture 04x01 Coast _ sea.mkv")
        self.assertEqual(job.title, "")
        self.assertEqual(job.tags, ())

        embedded = reference.model_copy(update={"format_tokens": True, "container_title": "{episode_label}: {epsode_title}",
            "extra_tags": (Tag(name="COMMENT", value="Part {episeode_number:02}, {release_date}"),)})
        plan = materialize_plan(inspection, preview, output_dir=self.root,
                                metadata=metadata.model_copy(update={"episodes": (embedded,)}))
        job = plan.jobs[0]
        self.assertEqual(job.title, "S04E01: Coast / sea")
        self.assertEqual(job.tags, (Tag(name="COMMENT", value="Part 01, 2026-01-15"),))

    def test_reference_and_track_title_formats_inherit_and_resolve_before_approval(self):
        asset, inspection, original = self.fixture_selection()
        second_path = self.root / asset.source.path.name.replace("S04E01", "S04E02")
        second_path.write_bytes(b"companion episode")
        second = asset.model_copy(update={"source": SourceSnapshot.from_path(second_path)})
        session = Session(name=inspection.session.name, kind="series", sources=(asset.source, second.source))
        matches = match_session(session, [asset, second])
        inspection = Inspection(session=session, matches=matches)
        first, second_episode = EpisodeKey.parse("S04E01"), EpisodeKey.parse("S04E02")
        audio, subtitle = original.selections[0].tracks
        subtitle = subtitle.model_copy(update={"title_format": "{episode_title} / {track_codec}"})
        template = derive_template(matches, name="Reference", reference=first, choices=(subtitle, audio))
        selection = preview_selection(matches, template)
        self.assertEqual(selection.selections[1].tracks[0].title_format, subtitle.title_format)
        metadata = MetadataBundle(title=TitleMetadata(title="Fixture"), reference_title_format="{episode_number:02} {episode_title}",
                                  episodes=(EpisodeMetadata(episode=first, title="Coast"),
                                            EpisodeMetadata(episode=second_episode, title="Sea {literal}")))
        plan = materialize_plan(inspection, selection, output_dir=self.root, metadata=metadata)
        self.assertEqual([job.tracks[0].title for job in plan.jobs], ["01 Coast / subrip", "02 Sea {literal} / subrip"])
        self.assertTrue(all([track.kind for track in job.tracks] == ["subtitle", "audio"] for job in plan.jobs))
        self.assertTrue(all(job.title == "" and not job.tags for job in plan.jobs))
        self.assertNotIn("title_format", plan.model_dump_json())
        with self.assertRaisesRegex(ValidationError, "resolved track names"):
            OutputJob(output_path=plan.jobs[0].output_path, tracks=(subtitle, audio))
        with self.assertRaisesRegex(MetadataError, "unsupported formatting token"):
            materialize_plan(inspection, selection, output_dir=self.root,
                             metadata=metadata.model_copy(update={"reference_title_format": "{episode_title.attr}"}))

    def test_native_execution_copies_exact_ffprobe_index_and_validates_container(self):
        asset, inspection, preview = self.fixture_selection()
        plan = materialize_plan(inspection, preview, naming=OutputNaming(mode="standalone"), output_dir=self.root)
        job = plan.jobs[1]
        with self.assertRaisesRegex(PlanSafetyError, "not been approved"):
            execute_job(plan, None, job.id, artifact_root=self.root / "logs")
        self.assertFalse((self.root / "logs").exists())
        approval = approve_plan(plan, approved_by="test", confirm=True)
        def stub_process(args, *_args, **_kwargs):
            self.assertEqual(args[args.index("-map") + 1], "0:7")
            self.assertEqual(args[args.index("-c") + 1], "copy")
            self.assertEqual(args[args.index("-f") + 1], "srt")
            Path(args[-1]).write_bytes(b"stub subtitle")
            return 0

        def stub_probe(path, **_kwargs):
            if path == asset.source.path:
                return asset
            return MediaAsset(source=SourceSnapshot.from_path(path), container="srt", streams=(
                Stream(index=0, kind="subtitle", codec="subrip"),
            ))

        with patch("mux_core.execution._process", side_effect=stub_process) as process, \
             patch("mux_core.execution.probe", side_effect=stub_probe), \
             patch("mux_core.execution.identify") as identify_media:
            result = execute_job(plan, approval, job.id, artifact_root=self.root / "logs", ffmpeg="stub-ffmpeg")
        self.assertEqual(result.state, "succeeded", result.error)
        self.assertEqual(process.call_count, 1)
        identify_media.assert_not_called()
        rendered = stub_probe(job.output_path).model_copy(update={"container": "matroska"})
        with self.assertRaisesRegex(ExecutionError, "output format differs"):
            validate_output(plan, job, rendered)
        self.assertEqual(asset.source.path.read_bytes(), b"protected fixture bytes")
