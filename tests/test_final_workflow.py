"""Full batch pipeline with actual MKVToolNix when installed."""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

from mux_core.errors import ExecutionCancelled
from mux_core.execution import _ffmpeg_percent, _mkvmerge_percent, execute_job, _process
from mux_core.inspection import inspect_session
from mux_core.matching import EpisodeKey
from mux_core.metadata import MetadataBundle, TitleMetadata, EpisodeMetadata
from mux_core.models import Tag, ExternalAttachment, SourceSnapshot, TrackChoice
from mux_core.output import materialize_plan
from mux_core.planning import approve_plan
from mux_core.probing import probe
from mux_core.selection import EpisodeOverride, derive_template, preview_selection


@unittest.skipUnless(all(shutil.which(x) for x in ("ffmpeg","ffprobe","mkvmerge")),"media executables unavailable")
class RealBatchTests(unittest.TestCase):
    def test_series_pipeline_with_metadata_attachment_and_companion(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve()
            source=root/"sources"
            source.mkdir()
            for number in (1,2):
                path=source/f"Demo.S01E0{number}.mkv"
                maps=["-map","0:v","-map","1:a"] if number==1 else ["-map","1:a","-map","0:v"]
                subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-f","lavfi","-i","color=c=black:s=64x48:r=5",
                                "-f","lavfi","-i","anullsrc=r=48000:cl=mono",*maps,"-t","0.7","-c:v","ffv1","-c:a","pcm_s16le",
                                "-metadata:s:a:0","language=eng","-metadata:s:a:0","title=Main",str(path)],check=True,timeout=20)
            subtitle=source/"Demo.S01E02.srt"
            subtitle.write_text("1\n00:00:00,000 --> 00:00:00,500\nSynthetic subtitle\n")
            attachment=root/"notes.txt"
            attachment.write_text("Original synthetic notes")
            before={p:p.read_bytes() for p in (*source.iterdir(),attachment)}
            report=inspect_session([source],name="Demo",kind="series")
            self.assertFalse(report.matches.issues)
            self.assertFalse(report.warnings)
            first,second=report.matches.groups
            primary=first.assets[0]
            choices=tuple(TrackChoice(source_path=primary.source.path,stream_index=s.index,kind=s.kind,
                         action="encode" if s.kind=="audio" else "copy",audio_codec="opus" if s.kind=="audio" else None) for s in primary.streams)
            template=derive_template(report.matches,name="Demo tracks",reference=first.episode,choices=choices)
            companion=next(a for a in second.assets if a.source.path==subtitle)
            extra=TrackChoice(source_path=subtitle,stream_index=companion.streams[0].index,kind="subtitle",language="eng",forced=True)
            preview=preview_selection(report.matches,template,[EpisodeOverride(episode=second.episode,additional_tracks=(extra,))])
            self.assertTrue(preview.ready)
            metadata=MetadataBundle(title=TitleMetadata(title="Demo",year=2021,container_title="{episode_title}",
                    format_tokens=True,extra_tags=(Tag(name="DATE_RELEASED",value="{year}"),)),
                    episodes=(EpisodeMetadata(episode=EpisodeKey(season=1,episode=1),title="One"),
                              EpisodeMetadata(episode=EpisodeKey(season=1,episode=2),title="Two")))
            plan=materialize_plan(report,preview,output_dir=root/"out",metadata=metadata,
                    pattern="{series} - {episode_label} - {episode_title}",
                    attachments=(ExternalAttachment(source=SourceSnapshot.from_path(attachment),name="notes.txt",mime_type="text/plain"),))
            approval=approve_plan(plan,approved_by="test operator",confirm=True)
            for index,job in enumerate(plan.jobs):
                result=execute_job(plan,approval,job.id,artifact_root=root/"artifacts")
                self.assertEqual(result.state,"succeeded",result.error)
                output=probe(job.output_path)
                self.assertEqual([s.codec for s in output.streams if s.kind in ("video","audio")],["ffv1","opus"])
                self.assertEqual(output.title,job.title)
                self.assertTrue(any(s.attachment_name=="notes.txt" for s in output.streams))
                if index==1:
                    sub=next(s for s in output.streams if s.kind=="subtitle")
                    self.assertTrue(sub.disposition.forced)
                raw=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_format","-of","json",str(job.output_path)]))
                self.assertIn("DATE_RELEASED", {k.upper() for k in raw["format"]["tags"]})
            self.assertTrue(all(path.read_bytes()==value for path,value in before.items()))


class ProcessCancellationTests(unittest.TestCase):
    def test_process_reports_progress_and_keeps_tool_log(self):
        import sys
        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / "proc.log"
            updates = []
            script = ("import time; print('#GUI#progress 21%', flush=True); time.sleep(0.35); "
                      "print('#GUI#progress 9%', flush=True); time.sleep(0.35); print('#GUI#progress 100%', flush=True)")
            self.assertEqual(_process([sys.executable, "-c", script], log, cancel=threading.Event(),
                deadline=time.monotonic() + 10, parse_percent=_mkvmerge_percent, on_percent=updates.append), 0)
            self.assertEqual(updates, [21, 100])
            self.assertIn("#GUI#progress 9%", log.read_text())
            self.assertEqual(_ffmpeg_percent(b"out_time_us=500000", 2), 25)
            self.assertIsNone(_ffmpeg_percent(b"out_time_us=N/A", 2))

    def test_running_process_cancelled(self):
        import sys
        with tempfile.TemporaryDirectory() as d:
            event=threading.Event()
            timer=threading.Timer(.2,event.set)
            timer.start()
            try:
                start=time.monotonic()
                with self.assertRaises(ExecutionCancelled):
                    _process([sys.executable,"-c","import time; time.sleep(20)"],Path(d)/"proc.log",
                             cancel=event,deadline=start+10)
                self.assertLess(time.monotonic()-start,5)
            finally:
                timer.cancel()
