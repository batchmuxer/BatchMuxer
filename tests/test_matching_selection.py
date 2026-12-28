from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError

from mux_core.discovery import ScanWarning
from mux_core.documents import read_document, render_document
from mux_core.errors import MatchingError, SelectionError
from mux_core.inspection import inspect_session, Inspection
from mux_core.matching import (
    EpisodeKey, ManualAssignment, MatchOptions, PrimaryOverride, infer_episode, match_session,
)
from mux_core.models import MediaAsset, Session, SourceSnapshot, Stream, TrackChoice
from mux_core.selection import (
    EpisodeOverride, RuleOverride, SelectionTemplate, TrackRule, TrackSelector,
    GroupSelection, SeasonAmbiguityPolicy, derive_template, preview_selection,
)


def ep(season, episode):
    return EpisodeKey(season=season, episode=episode)


class MatchFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()

    def asset(self, name, *streams):
        path = self.root / name
        path.write_bytes(b"fixture")
        return MediaAsset(source=SourceSnapshot.from_path(path), streams=streams)

    def movie(self, *assets):
        return Session(name="Movie", kind="movie", sources=tuple(a.source for a in assets))

    def series(self, *assets):
        return Session(name="Series", kind="series", sources=tuple(a.source for a in assets))

    def video(self, index=0):
        return Stream(index=index, kind="video", codec="h264")

    def audio(self, index=1, language="eng", title="Main", channels=2):
        return Stream(index=index, kind="audio", codec="aac", language=language, title=title, channels=channels)

    def sub(self, index=0, language="eng"):
        return Stream(index=index, kind="subtitle", codec="subrip", language=language)

    def choice(self, asset, index, **kwargs):
        stream = next(s for s in asset.streams if s.index == index)
        return TrackChoice(source_path=asset.source.path, stream_index=index, kind=stream.kind, **kwargs)

    def series_fixture(self, *, second_audio=True, ambiguous=False):
        a = self.asset("Show.S01E01.mkv", self.video(0), self.audio(3))
        bstreams = [self.video(7)]
        if second_audio:
            bstreams.append(self.audio(1, language="en"))
        if ambiguous:
            bstreams.append(self.audio(2, language="eng"))
        b = self.asset("Show.1x02.mkv", *bstreams)
        subtitle = self.asset("Show.S01E02.en.srt", self.sub())
        result = match_session(self.series(a, b, subtitle), [subtitle, b, a])
        choices = [self.choice(a, 0), self.choice(a, 3, action="encode", audio_codec="opus", default=True, title="English")]
        template = derive_template(result, name="main", reference=ep(1, 1), choices=choices)
        return a, b, subtitle, result, template


class InferenceTests(unittest.TestCase):
    def test_explicit_episode_formats(self):
        for name, expected in [("Show.S01E02", ep(1, 2)), ("Show s02 e003", ep(2, 3)),
                               ("Show-3x07", ep(3, 7)), ("show.S00E04", ep(0, 4))]:
            with self.subTest(name=name):
                self.assertEqual(infer_episode(name).episode, expected)

    def test_repeated_same_marker_allowed(self):
        self.assertEqual(infer_episode("Show.S01E02.1x02").episode, ep(1, 2))

    def test_unmatched_and_multi_episode(self):
        for name in ("Show 01", "1080p", "Show.1920x1080", "Show.720x480", "Show.16x9", "Show.S01E01+E02", "Show.S01E01E02", "Show.S01E01-E02",
                     "Show.1x01-02", "Show.S01E01.S01E02", "Show.S01E00", "prefixS01E02", "S01E02foo"):
            with self.subTest(name=name):
                result = infer_episode(name)
                self.assertIsNone(result.episode)
                self.assertTrue(result.reason)

    def test_parse_label(self):
        self.assertEqual(EpisodeKey.parse("s01e03").label, "S01E03")
        with self.assertRaises(ValueError):
            EpisodeKey.parse("episode 1")


class MatchingTests(MatchFixture):
    def test_movie_group(self):
        video = self.asset("Movie.mkv", self.video())
        sub = self.asset("Sub.srt", self.sub())
        result = match_session(self.movie(video, sub), [sub, video])
        self.assertEqual(result.groups[0].primary_path, video.source.path)
        self.assertEqual(len(result.groups[0].assets), 2)
        self.assertFalse(result.issues)

    def test_series_sorted_and_companions(self):
        _, b, subtitle, matches, _ = self.series_fixture()
        self.assertEqual([g.label for g in matches.groups], ["S01E01", "S01E02"])
        self.assertEqual(matches.groups[1].primary_path, b.source.path)
        self.assertIn(subtitle, matches.groups[1].assets)
        self.assertFalse(matches.issues)

    def test_manual_assignment(self):
        video = self.asset("Show.S01E01.mkv", self.video())
        unlabelled = self.asset("english.srt", self.sub())
        session = self.series(video, unlabelled)
        unresolved = match_session(session, [video, unlabelled])
        self.assertEqual(unresolved.issues[0].code, "unmatched")
        fixed = match_session(session, [video, unlabelled], MatchOptions(
            assignments=(ManualAssignment(source_path=unlabelled.source.path, episode=ep(1, 1)),)))
        self.assertFalse(fixed.issues)
        self.assertEqual(len(fixed.groups[0].assets), 2)

    def test_multiple_videos_are_sources_with_optional_primary_override(self):
        a = self.asset("A.S01E01.mkv", self.video())
        b = self.asset("B.S01E01.mkv", self.video(), self.audio())
        session = self.series(a, b)
        unresolved = match_session(session, [a, b])
        self.assertIsNone(unresolved.groups[0].primary_path)
        self.assertFalse(unresolved.issues)
        self.assertEqual(set(unresolved.groups[0].assets), {a, b})
        resolved = match_session(session, [a, b], MatchOptions(
            primaries=(PrimaryOverride(episode=ep(1, 1), source_path=a.source.path),)))
        self.assertEqual(resolved.groups[0].primary_path, a.source.path)
        self.assertFalse(resolved.issues)

    def test_records_missing_episode_but_accepts_subtitle_only_group(self):
        sub = self.asset("S01E01.srt", self.sub())
        matched = match_session(self.series(sub), [sub], MatchOptions(expected_episodes=(ep(1, 1), ep(1, 2))))
        self.assertEqual({i.code for i in matched.issues}, {"missing_episode"})
        self.assertEqual(len(matched.groups), 2)

    def test_cover_is_not_video_primary(self):
        a = self.asset("S01E01.m4a", Stream(index=0, kind="video", disposition={"attached_pic": True}), self.audio())
        result = match_session(self.series(a), [a])
        self.assertFalse(result.issues)
        self.assertIsNone(result.groups[0].primary_path)

    def test_unprobed_source(self):
        a = self.asset("S01E01.mkv", self.video())
        result = match_session(self.series(a), [])
        self.assertEqual(result.issues[0].code, "unprobed")

    def test_outside_session_rejected(self):
        a = self.asset("Show.S01E01.mkv", self.video())
        b = self.asset("Show.S01E02.mkv", self.video())
        with self.assertRaises(MatchingError):
            match_session(self.series(a), [a, b])

    def test_stale_snapshot_rejected(self):
        a = self.asset("Show.S01E01.mkv", self.video())
        session = self.series(a)
        a.source.path.write_bytes(b"changed size")
        b = MediaAsset(source=SourceSnapshot.from_path(a.source.path), streams=a.streams)
        with self.assertRaises(MatchingError):
            match_session(session, [b])

    def test_invalid_manual_options_rejected(self):
        a = self.asset("Show.S01E01.mkv", self.video())
        with self.assertRaises(MatchingError):
            match_session(self.movie(a), [a], MatchOptions(expected_episodes=(ep(1, 1),)))
        with self.assertRaises(MatchingError):
            match_session(self.series(a), [a], MatchOptions(
                primaries=(PrimaryOverride(episode=ep(1, 2), source_path=a.source.path),)))


class SelectionTests(MatchFixture):
    def test_movie_template_and_embedded_attachment(self):
        a = self.asset("Movie.mkv", self.video(), self.audio(), Stream(index=3, kind="attachment", codec="ttf"))
        matches = match_session(self.movie(a), [a])
        template = derive_template(matches, name="movie", reference=None, choices=[
            self.choice(a, 0), self.choice(a, 3)])
        report = preview_selection(matches, template)
        self.assertTrue(report.ready)
        self.assertIsNone(template.reference_episode)
        self.assertEqual([t.kind for t in report.selections[0].tracks], ["video", "attachment"])

    def test_successful_empty_group_rejected(self):
        with self.assertRaises(ValidationError):
            GroupSelection(episode=ep(1, 1))

    def test_reference_inheritance_different_indices(self):
        a, b, _, matches, template = self.series_fixture()
        report = preview_selection(matches, template)
        self.assertTrue(report.ready)
        self.assertEqual([t.stream_index for t in report.selections[1].tracks], [7, 1])
        self.assertEqual(report.selections[1].tracks[1].source_path, b.source.path)
        self.assertEqual(report.selections[1].tracks[1].audio_codec, "opus")
        self.assertTrue(report.selections[1].tracks[1].default)
        self.assertEqual(report.selections[1].tracks[1].title, "English")
        self.assertNotIn(str(a.source.path), template.model_dump_json())
        self.assertEqual(preview_selection(matches, template), report)

    def test_missing_audio_blocks_and_explicit_skip_resolves(self):
        _, _, _, matches, template = self.series_fixture(second_audio=False)
        report = preview_selection(matches, template)
        self.assertFalse(report.ready)
        self.assertEqual(report.selections[1].issues[0].code, "missing_track")
        fixed = preview_selection(matches, template, [EpisodeOverride(episode=ep(1, 2), rules=(
            RuleOverride(rule_id="track-02", replacement=None),))])
        self.assertTrue(fixed.ready)
        self.assertEqual(len(fixed.selections[1].tracks), 1)

    def test_ambiguity_requires_override(self):
        _, b, subtitle, matches, template = self.series_fixture(ambiguous=True)
        report = preview_selection(matches, template)
        self.assertFalse(report.ready)
        self.assertEqual(report.selections[1].issues[0].code, "ambiguous_track")
        fixed = preview_selection(matches, template, [EpisodeOverride(episode=ep(1, 2), rules=(
            RuleOverride(rule_id="track-02", replacement=self.choice(b, 2, default=False)),),
            additional_tracks=(self.choice(subtitle, 0, forced=True),))])
        self.assertTrue(fixed.ready)
        self.assertEqual([t.kind for t in fixed.selections[1].tracks], ["video", "audio", "subtitle"])
        self.assertEqual(fixed.selections[1].tracks[1].stream_index, 2)
        self.assertTrue(fixed.selections[1].tracks[2].forced)

    def test_wrong_group_override_rejected_in_preview(self):
        a, _, _, matches, template = self.series_fixture()
        report = preview_selection(matches, template, [EpisodeOverride(episode=ep(1, 2), rules=(
            RuleOverride(rule_id="track-02", replacement=self.choice(a, 3)),))])
        self.assertFalse(report.ready)
        self.assertEqual(report.selections[1].issues[0].code, "invalid_override")

    def test_duplicate_selected_tracks_block(self):
        _, b, _, matches, template = self.series_fixture()
        report = preview_selection(matches, template, [
            EpisodeOverride(episode=ep(1, 2), additional_tracks=(self.choice(b, 1),))])
        self.assertFalse(report.ready)
        self.assertEqual(report.selections[1].issues[0].code, "duplicate_track")

    def test_can_omit_video_but_must_keep_some_media(self):
        _, _, _, matches, template = self.series_fixture()
        omit_video = RuleOverride(rule_id="track-01", replacement=None)
        report = preview_selection(matches, template, [EpisodeOverride(episode=ep(1, 2), rules=(omit_video,))])
        self.assertTrue(report.ready)
        self.assertEqual(report.selections[1].tracks[0].kind, "audio")
        report = preview_selection(matches, template, [EpisodeOverride(episode=ep(1, 2), rules=(
            omit_video, RuleOverride(rule_id="track-02", replacement=None)))])
        self.assertFalse(report.ready)
        self.assertEqual(report.selections[1].issues[0].code, "no_tracks")

    def test_unresolved_expected_episode_blocks(self):
        a, b, subtitle, _, template = self.series_fixture()
        matches = match_session(self.series(a, b, subtitle), [a, b, subtitle], MatchOptions(
            expected_episodes=(ep(1, 3),)))
        report = preview_selection(matches, template)
        self.assertFalse(report.ready)
        self.assertEqual(report.match_issues[0].code, "missing_episode")

    def test_inspection_warning_blocks(self):
        _, _, _, matches, template = self.series_fixture()
        report = preview_selection(matches, template, inspection_warnings=(
            ScanWarning(path=self.root / "missing", message="missing"),))
        self.assertFalse(report.ready)

    def test_invalid_override_rule_raises(self):
        _, _, _, matches, template = self.series_fixture()
        with self.assertRaises(SelectionError):
            preview_selection(matches, template, [EpisodeOverride(episode=ep(1, 2), rules=(
                RuleOverride(rule_id="unknown", replacement=None),))])

    def test_explicit_reference_stream_among_semantic_duplicates(self):
        a = self.asset("S01E01.mkv", self.video(), self.audio(1), self.audio(2))
        b = self.asset("S01E02.mkv", self.video(), self.audio(3), self.audio(4))
        matches = match_session(self.series(a, b), [a, b])
        template = derive_template(matches, name="x", reference=ep(1, 1), choices=[self.choice(a, 2)])
        report = preview_selection(matches, SelectionTemplate.model_validate_json(template.model_dump_json()))
        self.assertEqual(report.selections[0].tracks[0].stream_index, 2)
        self.assertEqual(report.selections[1].issues[0].code, "ambiguous_track")

    def test_reference_tracks_link_to_release_across_multiple_video_sources(self):
        sources = [
            self.asset("Show.S04E01.720p.mkv", self.video(0), self.audio(1)),
            self.asset("Show.S04E01.1080p.mkv", self.video(0), self.audio(1)),
            self.asset("Show.S04E02.720p.mkv", self.video(6), self.audio(7)),
            self.asset("Show.S04E02.1080p.mkv", self.video(1), self.audio(2)),
        ]
        matches = match_session(self.series(*sources), sources)
        self.assertTrue(all(group.primary_path is None for group in matches.groups))
        template = derive_template(matches, name="video and audio from different releases", reference=ep(4, 1),
                                   choices=[self.choice(sources[0], 0), self.choice(sources[1], 1)])
        report = preview_selection(matches, template)
        self.assertTrue(report.ready)
        self.assertEqual([(track.source_path, track.stream_index) for track in report.selections[1].tracks],
                         [(sources[2].source.path, 6), (sources[3].source.path, 2)])

    def test_season_policies_select_source_order_or_omit(self):
        a = self.asset("Main.S04E01.mkv", self.video(), self.audio(1))
        b = self.asset("Main.S04E02.mkv", self.video(), self.audio(4))
        c = self.asset("Dub.S04E02.mkv", self.video(), self.audio(7))
        d = self.asset("Main.S05E01.mkv", self.video(), self.audio(5), self.audio(6))
        matches = match_session(self.series(a, b, c, d), [d, c, b, a])
        template = derive_template(matches, name="audio", reference=ep(4, 1), choices=[self.choice(a, 1)])
        for action, extra, expected in [
            ("ask", {}, None),
            ("prefer_source", {"source_label": "Main", "preferred_paths": (b.source.path,)}, 4),
            ("first", {}, 7),
            ("omit", {}, None),
        ]:
            with self.subTest(action=action):
                policy = SeasonAmbiguityPolicy(season=4, action=action, **extra)
                result = preview_selection(matches, template, season_policies=(policy,))
                target = result.selections[1]
                self.assertEqual([track.stream_index for track in target.tracks], [] if expected is None else [expected])
                self.assertEqual(bool(target.notes), action != "ask")
                self.assertEqual(bool(target.issues), expected is None)
                self.assertEqual(result.selections[2].issues[0].code, "ambiguous_track")

        explicit = EpisodeOverride(episode=ep(4, 2), rules=(RuleOverride(rule_id="track-01", replacement=self.choice(b, 4)),))
        result = preview_selection(matches, template, [explicit],
                                   season_policies=(SeasonAmbiguityPolicy(season=4, action="omit"),))
        self.assertEqual(result.selections[1].tracks[0].stream_index, 4)
        self.assertFalse(result.selections[1].notes)

    def test_explicit_occurrence(self):
        _, _, _, matches, template = self.series_fixture(ambiguous=True)
        data = template.model_dump(mode="json")
        data["rules"][1]["selector"]["occurrence"] = 0
        preview = preview_selection(matches, SelectionTemplate.model_validate(data))
        self.assertTrue(preview.ready)

    def test_video_encoding_cannot_be_rule(self):
        with self.assertRaises(ValidationError):
            TrackRule(id="v", selector=TrackSelector(kind="video"), action="encode", audio_codec="opus")

    def test_json_yaml_roundtrip_and_unknown_version(self):
        _, _, _, _, template = self.series_fixture()
        for fmt in ("json", "yaml"):
            path = self.root / f"template.{fmt}"
            path.write_text(render_document(template, format=fmt), encoding="utf-8")
            self.assertEqual(SelectionTemplate.model_validate(read_document(path)), template)
        data = template.model_dump(mode="json")
        data["schema_version"] = 99
        with self.assertRaises(ValidationError):
            SelectionTemplate.model_validate(data)

    def test_duplicate_keys_and_unsafe_yaml_rejected(self):
        for filename, text in [
            ("bad.json", '{"foo":1,"foo":2}'), ("bad.yaml", "foo: 1\nfoo: 2\n"),
            ("alias.yaml", "x: &a [1]\ny: *a"), ("unsafe.yaml", "!!python/object:os.system {}")
        ]:
            p = self.root / filename
            p.write_text(text)
            with self.assertRaises(SelectionError):
                read_document(p)


if __name__ == "__main__":
    unittest.main()
