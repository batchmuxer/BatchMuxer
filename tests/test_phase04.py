from __future__ import annotations

import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile
from unittest.mock import patch

import httpx
from alembic import command
from alembic.config import Config
from sqlalchemy import URL, create_engine

from mux_core import migrations
from mux_core.drafts import DraftSettings
from mux_core.errors import DraftConflict, StoreError
from mux_core.execution import JobResult, Progress
from mux_core.models import MediaAsset, MuxPlan, OutputJob, SourceSnapshot, Stream, TrackChoice
from mux_core.scheduler import Scheduler
from mux_core.storage import Store
from mux_server.app import create_app
from mux_server.config import Settings


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.dbpath = self.root / "db.sqlite"
        self.store = Store(self.dbpath)
        self.addCleanup(self.store.close)
        source = self.root / "input.mkv"
        source.write_bytes(b"fixture")
        self.asset = MediaAsset(source=SourceSnapshot.from_path(source), streams=(Stream(index=0,kind="video",codec="ffv1"),))
        self.plan = MuxPlan(session_id=uuid4(),assets=(self.asset,),jobs=(
            OutputJob(output_path=self.root/"out.mkv",tracks=(TrackChoice(source_path=source,stream_index=0,kind="video"),)),))

    def approved(self):
        stored = self.store.save_plan(self.plan)
        return self.store.approve(self.plan.id,digest=stored.digest,approved_by="operator",confirm=True)

    def test_queue_notifications_only_follow_committed_queue_mutations(self):
        notifications = []
        store = Store(self.root / "notifying.sqlite", on_queue_change=lambda: notifications.append(True))
        self.addCleanup(store.close)
        self.assertIsNone(store.claim())
        stored = store.save_plan(self.plan)
        store.approve(self.plan.id, digest=stored.digest, approved_by="test", confirm=True)
        self.assertEqual(notifications, [])
        job, = store.enqueue(self.plan.id)
        self.assertEqual(len(notifications), 1)
        self.assertEqual(store.claim().id, job.id)
        self.assertEqual(len(notifications), 2)
        store.progress(job.id, Progress(stage="mux", percent=75, message="Writing"))
        self.assertEqual(len(notifications), 3)
        self.assertEqual(store.get_job(job.id).progress, 75)
        store.finish(job.id, None, error="Test failure")
        self.assertEqual(len(notifications), 4)

    def test_persist_roundtrip_and_migration(self):
        saved = self.approved()
        other = Store(self.dbpath)
        try:
            self.assertEqual(other.get_plan(self.plan.id),saved)
            with other.engine.connect() as conn:
                self.assertEqual(conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar(),"0006")
        finally:
            other.close()

    def test_upgrade_existing_revision_one_queue(self):
        path = self.root / "old.sqlite"
        engine = create_engine(URL.create("sqlite", database=str(path)))
        config = Config()
        config.set_main_option("script_location", str(Path(migrations.__file__).parent))
        timestamp = datetime.now(UTC).isoformat()
        run_id = uuid4()
        job = self.plan.jobs[0]
        try:
            with engine.begin() as conn:
                config.attributes["connection"] = conn
                command.upgrade(config, "0001")
                stored = self.approved()
                conn.exec_driver_sql("INSERT INTO plans VALUES (?, ?, ?, ?, ?, ?)",
                    (str(self.plan.id), str(self.plan.session_id), stored.digest, self.plan.model_dump_json(),
                     stored.approval.model_dump_json(), timestamp))
                conn.exec_driver_sql("INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (str(run_id), str(self.plan.id), str(job.id), str(job.output_path), "queued", "queued", 0,
                     "Waiting", False, timestamp, timestamp, None, None))
        finally:
            engine.dispose()

        reopened = Store(path)
        try:
            self.assertEqual(reopened.get_plan(self.plan.id).approval, stored.approval)
            claimed = reopened.claim()
            self.assertEqual(claimed.id, run_id)
            self.assertEqual(claimed.state, "running")
            with reopened.engine.connect() as conn:
                self.assertEqual(conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar(), "0006")
                self.assertIn("uq_active_output", {
                    row.name for row in conn.exec_driver_sql("PRAGMA index_list('jobs')")
                })
        finally:
            reopened.close()

    def test_draft_edits_cannot_enqueue_old_approval_but_leave_queued_jobs(self):
        draft = self.store.create_draft(DraftSettings(name="Draft", kind="movie"))
        plan = self.store.save_plan(self.plan, draft=draft)
        self.store.approve(self.plan.id, digest=plan.digest, approved_by="operator", confirm=True)
        same = self.store.update_draft(draft.id, 1, draft.settings)
        self.assertEqual(same, draft)

        edited = draft.settings.model_copy(update={"destination": self.root / "second"})
        updated = self.store.update_draft(draft.id, 1, edited)
        self.assertEqual(updated.revision, 2)
        with self.assertRaises(DraftConflict):
            self.store.enqueue(self.plan.id)
        with self.assertRaises(DraftConflict):
            self.store.approve(self.plan.id, digest=plan.digest, approved_by="operator", confirm=True)
        with self.assertRaises(DraftConflict):
            self.store.update_draft(draft.id, 1, draft.settings)

        new_plan = self.plan.model_copy(update={"id": uuid4()})
        saved = self.store.save_plan(new_plan, draft=updated)
        self.store.approve(new_plan.id, digest=saved.digest, approved_by="operator", confirm=True)
        queued = self.store.enqueue(new_plan.id)
        self.store.update_draft(draft.id, 2, draft.settings)
        self.assertEqual(self.store.enqueue(new_plan.id), queued)
        self.assertEqual(self.store.claim().id, queued[0].id)

    def test_unapproved_and_wrong_digest_reject(self):
        self.store.save_plan(self.plan)
        with self.assertRaises(StoreError):
            self.store.enqueue(self.plan.id)
        with self.assertRaises(StoreError):
            self.store.approve(self.plan.id,digest="0"*64,approved_by="user",confirm=True)

    def test_queue_idempotence_cancel_and_recovery(self):
        self.approved()
        queued = self.store.enqueue(self.plan.id)
        self.assertEqual(self.store.enqueue(self.plan.id),queued)
        job = self.store.claim()
        self.assertEqual(job.state,"running")
        self.store.progress(job.id,Progress(stage="mux",percent=65,message="Working"))
        self.assertEqual(self.store.get_job(job.id).progress,65)
        self.assertTrue(self.store.cancel(job.id).cancel_requested)
        self.assertEqual(self.store.recover_interrupted(),1)
        self.assertEqual(self.store.get_job(job.id).state,"failed")

    def test_cancel_queued(self):
        self.approved()
        job = self.store.enqueue(self.plan.id)[0]
        self.assertEqual(self.store.cancel(job.id).state,"cancelled")
        self.assertIsNone(self.store.claim())

    def test_output_reservation(self):
        self.approved()
        self.store.enqueue(self.plan.id)
        duplicate = MuxPlan(session_id=uuid4(),assets=self.plan.assets,jobs=self.plan.jobs)
        saved = self.store.save_plan(duplicate)
        self.store.approve(duplicate.id,digest=saved.digest,approved_by="operator",confirm=True)
        with self.assertRaises(StoreError):
            self.store.enqueue(duplicate.id)

    def test_scheduler_persists_result_and_blocks_second_instance(self):
        self.approved()
        job = self.store.enqueue(self.plan.id)[0]
        def executor(plan, approval, job_id, *, run_id, artifact_root, on_progress, **kwargs):
            self.assertIsNotNone(approval)
            on_progress(Progress(stage="mux",percent=60,message="test double"))
            now = datetime.now(UTC)
            return JobResult(run_id=run_id,plan_id=plan.id,job_id=job_id,state="failed",
                             output_path=plan.jobs[0].output_path,artifact_dir=Path(artifact_root)/str(run_id),
                             started_at=now,finished_at=now,error="simulated tool failure")
        scheduler = Scheduler(self.store,self.root/"artifacts",executor=executor)
        scheduler.start()
        try:
            conflicting = Scheduler(self.store,self.root/"artifacts",executor=executor)
            with self.assertRaises(StoreError):
                conflicting.start()
            deadline = time.monotonic()+5
            while self.store.get_job(job.id).state in ("queued","running") and time.monotonic()<deadline:
                time.sleep(.05)
            result = self.store.get_job(job.id)
            self.assertEqual(result.state,"failed")
            self.assertEqual(result.error,"simulated tool failure")
        finally:
            scheduler.stop()


def test_media_browser_lists_only_authorized_regular_entries(tmp_path):
    media = tmp_path / "media"
    media.mkdir()
    subdir = media / "Series"
    subdir.mkdir()
    source = media / "Movie.mkv"
    source.write_bytes(b"fixture")
    (media / "link").symlink_to(tmp_path, target_is_directory=True)
    token = "test-token-long-enough"
    headers = {"Authorization": f"Bearer {token}"}
    async def verify():
        app = create_app(Settings(token=token, roots=(media,), data_dir=tmp_path / "state"))
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                assert (await client.get("/api/files")).status_code == 401
                assert (await client.get("/api/files", headers=headers)).json()["entries"] == [{"path": str(media), "kind": "directory"}]
                first = (await client.get("/api/files", params={"path": str(media), "limit": 1}, headers=headers)).json()
                assert first["entries"] == [{"path": str(subdir), "kind": "directory"}]
                assert first["parent"] is None and first["next_offset"] == 1
                second = (await client.get("/api/files", params={"path": str(media), "offset": 1}, headers=headers)).json()
                assert second["entries"] == [{"path": str(source), "kind": "file"}]
                assert second["next_offset"] is None
                folders = await client.get("/api/files", params={"path": str(media), "directories_only": True}, headers=headers)
                assert folders.json()["entries"] == first["entries"]
                assert (await client.get("/api/files", params={"path": str(subdir)}, headers=headers)).json()["parent"] == str(media)
                for path in (tmp_path, media / "link", source):
                    assert (await client.get("/api/files", params={"path": str(path)}, headers=headers)).status_code == 400

    asyncio.run(verify())


def test_native_selections_require_a_separate_key_and_keep_file_grants_exact(tmp_path):
    media = tmp_path / "default"
    external = tmp_path / "outside"
    destination = tmp_path / "dest"
    for directory in (media, external, destination):
        directory.mkdir()
    selected, sibling = external / "selected.mkv", external / "sibling.mkv"
    selected.touch()
    sibling.touch()
    state = tmp_path / "state"
    token = "test-token-long-enough"
    key = "desktop-grant-key-for-test"
    auth = {"Authorization": f"Bearer {token}"}
    native = {**auth, "X-BatchMuxer-Desktop-Key": key}

    async def verify():
        settings = Settings(token=token, roots=(media,), data_dir=state, desktop_key=key)
        app = create_app(settings)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                origin = {"Origin": "tauri://localhost", "Access-Control-Request-Method": "GET",
                          "Access-Control-Request-Headers": "authorization"}
                preflight = await client.options("/api/config", headers=origin)
                assert preflight.headers["access-control-allow-origin"] == "tauri://localhost"
                denied = await client.options("/api/config", headers={**origin, "Origin": "https://example.invalid"})
                assert "access-control-allow-origin" not in denied.headers

                def inspect(path):
                    return client.post("/api/acquire/local", headers=auth, json={"paths": [str(path)]})

                assert (await inspect(selected)).status_code == 400
                route = "/api/desktop/selection"
                payload = {"paths": [str(selected)]}
                assert (await client.post(route, headers=auth, json=payload)).status_code == 403
                assert (await client.post(route, headers=native, json=payload)).json() == [str(selected)]
                assert (await inspect(selected)).status_code == 200
                assert (await inspect(sibling)).status_code == 400
                forbidden = await client.post(route, headers=native, json={"paths": [str(tmp_path)], "directories": True})
                assert forbidden.status_code == 400
                approved = await client.post(route, headers=native, json={"paths": [str(destination)], "directories": True})
                assert approved.json() == [str(destination)]

        restarted = create_app(settings)
        async with restarted.router.lifespan_context(restarted):
            guard = restarted.state.guard
            assert guard.path(selected) == selected
            assert guard.path(destination / "new-output.mkv") == destination / "new-output.mkv"
        web = create_app(Settings(token=token, roots=(media,), data_dir=state))
        async with web.router.lifespan_context(web):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=web), base_url="http://test") as client:
                assert (await client.post("/api/desktop/selection", headers=native, json=payload)).status_code in (404, 405)
                assert (await client.post("/api/acquire/local", headers=auth, json=payload)).status_code == 400

    asyncio.run(verify())


@unittest.skipUnless(shutil.which("aria2c") and any(shutil.which(tool) for tool in ("7z", "7zz", "7za")),
                     "Aria2 and 7-Zip required")
def test_background_download_extract_and_running_cancellation(tmp_path):
    media = tmp_path / "media"
    media.mkdir()
    archive = tmp_path / "fixture.zip"
    with ZipFile(archive, "w") as bundle:
        bundle.writestr("notes.srt", "Synthetic companion")
    payload = archive.read_bytes()
    started = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            if self.path.startswith("/slow"):
                chunk = b"a" * 65536
                self.send_response(200)
                self.send_header("Content-Length", str(len(chunk) * 40))
                self.end_headers()
                try:
                    for _ in range(40):
                        self.wfile.write(chunk)
                        self.wfile.flush()
                        started.set()
                        time.sleep(0.1)
                except (BrokenPipeError, ConnectionResetError):
                    pass
            else:
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}"
    token = "test-token-long-enough"
    settings = Settings(token=token, roots=(media,), data_dir=tmp_path / "state", allow_network=True)

    async def verify():
        app = create_app(settings)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                         headers={"Authorization": f"Bearer {token}"}) as client:
                async def status(identifier, wanted):
                    for _ in range(120):
                        job = (await client.get(f"/api/acquisition-jobs/{identifier}")).json()
                        if wanted(job):
                            return job
                        await asyncio.sleep(0.05)
                    raise AssertionError(job)

                download = {"url": url + "/fixture.zip?secret=test-parameter", "filename": "fixture.zip",
                            "workspace": str(media), "backend": "aria2", "extract": True}
                endpoint = "/api/acquisition-jobs/url"
                assert (await client.post(endpoint, json=download)).status_code == 400
                download["allow_network"] = True
                response = await client.post(endpoint, json=download)
                assert response.status_code == 202
                assert "test-parameter" not in response.text
                successful_id = response.json()["id"]
                success = await status(successful_id, lambda job: job["state"] not in ("queued", "running"))
                assert success["state"] == "succeeded", success
                assert success["download"]["method"] == "aria2" and success["result"]["method"] == "7zip"
                assert Path(success["result"]["files"][0]["path"]).read_text() == "Synthetic companion"

                response = await client.post(endpoint, json={**download, "url": url + "/slow", "filename": "slow.mkv", "extract": False})
                running_id = response.json()["id"]
                await status(running_id, lambda job: started.is_set() and (job["bytes_per_second"] or 0) > 0)
                cancelled = await client.post(f"/api/acquisition-jobs/{running_id}/cancel")
                assert cancelled.json()["cancel_requested"]
                cancelled = await status(running_id, lambda job: job["state"] == "cancelled")
                assert cancelled["result"] is None
                assert not list(media.rglob("slow.mkv"))
        store = Store(settings.data_dir / "batchmuxer.sqlite")
        try:
            assert {job.state for job in store.acquisitions()} == {"succeeded", "cancelled"}
            with store.engine.connect() as conn:
                assert conn.exec_driver_sql("SELECT specification FROM acquisition_jobs WHERE id = ?", (successful_id,)).scalar() is None
        finally:
            store.close()

    try:
        asyncio.run(verify())
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"media tools unavailable")
class ApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_draft_source_groups_and_plan_revision(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            media = root / "media"
            media.mkdir()
            nested = media / "subdirectory"
            nested.mkdir()
            source = media / "movie.mkv"
            subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                            "color=black:s=64x48:r=5", "-t", "0.6", "-c:v", "ffv1", str(source)], check=True, timeout=15)
            (nested / "unused.mkv").hardlink_to(source)
            token = "test-token-long-enough"
            settings = Settings(token=token, roots=(media,), data_dir=root / "state")
            app = create_app(settings)
            async with app.router.lifespan_context(app):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                             headers={"Authorization": f"Bearer {token}"}) as client:
                    draft = (await client.post("/api/drafts", json={"name": "Draft", "kind": "movie", "sources": [
                        {"label": "Main video", "paths": [str(media)], "recursive": False}],
                        "destination": str(media / "output")})).json()
                    url = f"/api/drafts/{draft['id']}"
                    inspected = (await client.post(url + "/inspect", json={"revision": 1})).json()
                    report = inspected["inspection"]
                    self.assertEqual([entry["path"] for entry in report["session"]["sources"]], [str(source)])
                    self.assertEqual(inspected["draft"]["settings"]["sources"][0]["id"], draft["settings"]["sources"][0]["id"])
                    template = (await client.post("/api/templates", json={"name": "Video", "session_id": report["session"]["id"],
                        "choices": [{"source_path": str(source), "stream_index": 0, "kind": "video"}]})).json()
                    selection = inspected["draft"]["settings"]
                    selection["template_id"] = template["id"]
                    revised = await client.post(url + "/revise", json={"revision": 2, "settings": selection})
                    self.assertEqual(revised.status_code, 200, revised.text)
                    stored = await client.post(url + "/plan", json={"revision": 3})
                    self.assertEqual(stored.status_code, 200, stored.text)
                    plan = stored.json()
                    endpoint = f"/api/plans/{plan['plan']['id']}"
                    approve = {"digest": plan["digest"], "confirm": True, "approved_by": "operator"}
                    self.assertEqual((await client.post(endpoint + "/approve", json=approve)).status_code, 200)
                    selection["pattern"] = "Revised"
                    self.assertEqual((await client.post(url + "/revise", json={"revision": 3,"settings": selection})).status_code, 200)
                    self.assertEqual((await client.post(endpoint + "/enqueue")).status_code, 409)
                    self.assertEqual((await client.post(url + "/plan", json={"revision": 3})).status_code, 409)
                    self.assertFalse((media / "output").exists())
            reopened = Store(settings.data_dir / "batchmuxer.sqlite")
            try:
                self.assertEqual(reopened.drafts()[0].revision, 4)
                self.assertEqual(reopened.drafts()[0].settings.pattern, "Revised")
            finally:
                reopened.close()

    async def test_tvmaze_has_separate_explicit_network_permission(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            media = base / "media"
            media.mkdir()
            token = "test-token-long-enough"
            app = create_app(Settings(token=token, roots=(media,), data_dir=base / "state", allow_network=False))
            async with app.router.lifespan_context(app):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                             headers={"Authorization": f"Bearer {token}"}) as client:
                    config = (await client.get("/api/config")).json()
                    self.assertFalse(config["allow_network"])
                    self.assertTrue(config["allow_tvmaze"])
                    with patch("mux_core.metadata._fetch", return_value=[{"show": {"id": 7, "name": "Example"}}]) as fetch:
                        self.assertEqual((await client.get("/api/metadata/search?q=Example")).status_code, 400)
                        fetch.assert_not_called()
                        result = await client.get("/api/metadata/search?q=Example&allow_network=true")
                        self.assertEqual(result.status_code, 200, result.text)
                        self.assertEqual(result.json()[0]["tvmaze_id"], 7)
                        fetch.assert_called_once()

    async def test_settings_file_roundtrip_reviews_without_a_saved_template(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            media = base / "media"
            media.mkdir()
            subtitle = media / "Demo.srt"
            text = "1\n00:00:00,000 --> 00:00:01,500\nFixture text\n"
            subtitle.write_text(text, encoding="utf-8")
            token = "test-token-long-enough"
            app = create_app(Settings(token=token, roots=(media,), data_dir=base / "state"))
            config = {"name": "Captions", "kind": "movie", "schema_version": 1,
                      "sources": [{"label": "Caption file", "paths": [str(subtitle)]}],
                      "choices": [{"source_path": str(subtitle), "stream_index": 0, "kind": "subtitle"}],
                      "destination": str(media / "output"), "naming": {"mode": "standalone"},
                      "metadata": {"title": {"title": "Captions", "container_title": "Chosen title"}}}
            document = {"format": "batchmuxer-settings", "settings": config}
            async with app.router.lifespan_context(app):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                             headers={"Authorization": f"Bearer {token}"}) as client:
                    restored = await client.post("/api/workspace/import", json=document)
                    self.assertEqual(restored.status_code, 200, restored.text)
                    value = restored.json()
                    revision = value["draft"]
                    self.assertEqual(revision["settings"]["metadata"]["title"]["container_title"], "Chosen title")
                    selection = {"inspection_id": value["inspection"]["session"]["id"], "choices": config["choices"]}
                    response = await client.post("/api/workspace/selection", json=selection)
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertTrue(response.json()["preview"]["ready"])
                    self.assertEqual(len(response.json()["rules"]), 1)
                    rows = await client.post("/api/workspace/output-preview", json={
                        **selection, "output_dir": config["destination"], "naming": config["naming"]})
                    self.assertEqual(rows.status_code, 200, rows.text)
                    stored = await client.post(f"/api/drafts/{revision['id']}/plan", json={"revision": revision["revision"]})
                    self.assertEqual(stored.status_code, 200, stored.text)
                    plan = stored.json()
                    self.assertIsNone(plan["approval"])
                    self.assertEqual(plan["plan"]["jobs"][0]["output_path"], rows.json()[0]["path"])
                    self.assertTrue(plan["plan"]["jobs"][0]["output_path"].endswith(".srt"))
                    self.assertEqual((await client.get("/api/templates")).json(), [])
                    self.assertEqual((await client.get("/api/jobs")).json(), [])
                    self.assertFalse((media / "output").exists())
                    self.assertEqual(subtitle.read_text(encoding="utf-8"), text)
                    rejected = await client.post("/api/workspace/import", json={
                        **document, "settings": {**config, "inspection_id": selection["inspection_id"]}})
                    self.assertEqual(rejected.status_code, 422, rejected.text)
                    rejected = await client.post("/api/workspace/import", json={
                        **document, "settings": {**config, "destination": str(base / "outside")}})
                    self.assertEqual(rejected.status_code, 400, rejected.text)
                    missing = await client.post("/api/workspace/import", json={
                        **document, "settings": {**config, "sources": [{"label": "Offline", "paths": [str(media / "pending.srt")]}]}})
                    self.assertEqual(missing.status_code, 200, missing.text)
                    self.assertIsNone(missing.json()["inspection"])

    async def test_authenticated_pipeline_and_cancellation(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d).resolve()
            media = base/"media"
            media.mkdir()
            source = media/"movie.mkv"
            subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-f","lavfi","-i","color=c=black:s=64x48:r=5",
                            "-t","0.6","-c:v","ffv1",str(source)],check=True,timeout=15)
            token = "test-token-long-enough"
            headers = {"Authorization":"Bearer "+token}
            started = threading.Event()
            def mock_executor(plan,approval,job_id,*,run_id,artifact_root,cancel,on_progress,**kwargs):
                assert approval
                started.set()
                on_progress(Progress(stage="mux",percent=60,message="test worker"))
                cancel.wait(5)
                now = datetime.now(UTC)
                return JobResult(run_id=run_id,plan_id=plan.id,job_id=job_id,state="cancelled" if cancel.is_set() else "failed",
                    output_path=plan.jobs[0].output_path,artifact_dir=Path(artifact_root)/str(run_id),started_at=now,finished_at=now,error="test worker stopped")
            app = create_app(Settings(token=token,roots=(media,),data_dir=base/"state"),worker_executor=mock_executor)
            async with app.router.lifespan_context(app):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as client:
                    self.assertEqual((await client.get("/api/jobs")).status_code,401)
                    invalid_token = await client.get("/api/jobs", headers=[(b"Authorization", b"Bearer invalid-\xe9")])
                    self.assertEqual(invalid_token.status_code, 401)
                    self.assertEqual((await client.post("/api/sessions",headers=headers,json={"name":"bad","kind":"movie","paths":[str(base)]})).status_code,400)
                    self.assertEqual((await client.post("/api/acquire/url",headers=headers,json={"url":"https://example.invalid","filename":"x","workspace":str(media),"allow_network":True})).status_code,400)
                    resp = await client.post("/api/sessions",headers=headers,json={"name":"Demo","kind":"movie","paths":[str(source)]})
                    self.assertEqual(resp.status_code,200,resp.text)
                    report = resp.json()
                    sid = report["session"]["id"]
                    track = report["matches"]["groups"][0]["assets"][0]["streams"][0]
                    resp = await client.post("/api/templates",headers=headers,json={"session_id":sid,"name":"Video",
                        "choices":[{"source_path":str(source),"stream_index":track["index"],"kind":"video"}]})
                    self.assertEqual(resp.status_code,200,resp.text)
                    tid = resp.json()["id"]
                    payload = {"session_id":sid,"template_id":tid}
                    preview = await client.post("/api/preview",headers=headers,json=payload)
                    self.assertTrue(preview.json()["ready"])
                    resp = await client.post("/api/plans",headers=headers,json={**payload,"output_dir":str(media/"out")})
                    self.assertEqual(resp.status_code,200,resp.text)
                    stored = resp.json()
                    pid = stored["plan"]["id"]
                    url = "/api/plans/"+pid
                    self.assertEqual((await client.post(url+"/enqueue",headers=headers)).status_code,400)
                    self.assertEqual((await client.post(url+"/approve",headers=headers,json={"digest":stored["digest"],"approved_by":"tester","confirm":False})).status_code,400)
                    approved = await client.post(url+"/approve",headers=headers,json={"digest":stored["digest"],"approved_by":"tester","confirm":True})
                    self.assertEqual(approved.status_code,200,approved.text)
                    self.assertIsNotNone(approved.json()["approval"])
                    queued = await client.post(url+"/enqueue",headers=headers)
                    self.assertEqual(queued.status_code,200,queued.text)
                    jid = queued.json()[0]["id"]
                    for _ in range(50):
                        if started.is_set():
                            break
                        await asyncio.sleep(.05)
                    self.assertTrue(started.is_set())
                    self.assertEqual((await client.post("/api/jobs/"+jid+"/cancel",headers=headers)).status_code,200)
                    for _ in range(50):
                        result = (await client.get("/api/jobs/"+jid,headers=headers)).json()
                        if result["state"] == "cancelled":
                            break
                        await asyncio.sleep(.05)
                    self.assertEqual(result["state"],"cancelled")
                    self.assertFalse((media/"out"/"Demo.mkv").exists())
                    self.assertEqual((await client.get("/api/sessions",headers=headers)).json()[0]["session"]["id"],sid)
