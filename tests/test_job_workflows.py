import hashlib
import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from mux_core.acquisition_jobs import ArchiveJobSpec
from mux_core.metadata import EpisodeMetadata, MetadataBundle, TitleMetadata
from mux_core.muxing import read_global_tags
from mux_core.models import MediaAsset, MuxPlan, OutputJob, SourceSnapshot, Stream, TrackChoice
from mux_core.planning import plan_digest
from mux_core.storage import Store
from mux_server.app import create_app
from mux_server.config import Settings


def packet_hashes(path: Path) -> list[dict]:
    result = subprocess.check_output(["ffprobe", "-v", "error", "-show_packets", "-show_entries",
        "packet=stream_index,data_hash", "-show_data_hash", "sha256", "-of", "json", str(path)])
    return json.loads(result)["packets"]


@pytest.fixture
def local_series(tmp_path):
    if not all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe", "mkvmerge")):
        pytest.skip("FFmpeg and MKVMerge are needed for the Matroska fixture")
    media = tmp_path / "media"
    media.mkdir()
    first, second = [media / f"Demo S01E0{i}.mkv" for i in (1, 2)]
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-n", "-f", "lavfi", "-i", "color=size=32x32:rate=2",
        "-t", "1", "-c:v", "ffv1", "-metadata", "title=Original", "-metadata", "comment=Keep this tag", str(first)], check=True)
    shutil.copyfile(first, second)
    (media / "outputs").mkdir()
    settings = Settings(token="local-fixture-token", roots=(media,), data_dir=tmp_path / "state")
    with TestClient(create_app(settings), headers={"Authorization": f"Bearer {settings.token}"}) as client:
        yield client, media, first, second


def test_single_series_preview_and_plan_only_contain_the_selected_episode(local_series):
    client, media, _, second = local_series
    settings = {"name": "Demo", "kind": "series", "single": True, "destination": str(media / "outputs"),
                "sources": [{"label": "Episodes", "paths": [str(media)]}]}
    draft = client.post("/api/drafts", json=settings).json()
    url = f"/api/drafts/{draft['id']}"
    inspected = client.post(f"{url}/inspect", json={"revision": draft["revision"]}).json()
    episode = {"season": 1, "episode": 2}
    choices = [{"source_path": str(second), "stream_index": 0, "kind": "video"}]
    request = {"inspection_id": inspected["inspection"]["session"]["id"], "reference": episode,
               "single": True, "choices": choices}
    preview = client.post("/api/workspace/selection", json=request)
    assert preview.status_code == 200, preview.text
    assert [group["episode"] for group in preview.json()["preview"]["selections"]] == [episode]
    assert preview.json()["preview"]["ready"]
    saved = client.post(f"{url}/revise", json={"revision": inspected["draft"]["revision"],
        "settings": {**inspected["draft"]["settings"], **request}}).json()
    reviewed = client.post(f"{url}/plan", json={"revision": saved["revision"]})
    assert reviewed.status_code == 200, reviewed.text
    plan = reviewed.json()["plan"]
    assert len(plan["jobs"]) == 1
    assert plan["jobs"][0]["tracks"][0]["source_path"] == str(second)
    assert not list((media / "outputs").iterdir())


def test_metadata_jobs_use_exact_approval_keep_packets_and_clear_history(local_series):
    if not all(shutil.which(tool) for tool in ("mkvpropedit", "mkvextract")):
        pytest.skip("MKVPropEdit and MKVExtract are required")
    client, media, first, second = local_series
    sources = [first, second]
    originals = [hashlib.sha256(path.read_bytes()).digest() for path in sources]
    inventory = client.post("/api/metadata/inspect-files", json={"paths": [str(media)]})
    assert inventory.status_code == 200, inventory.text
    assert inventory.json()["files"][0]["source"]["mtime_ns"] == str(first.stat().st_mtime_ns)
    changes = [{"source": file["source"], "filename": f"edited-{i}.mkv", "title": f"Edited {i}",
                "tags_mode": "replace" if i == 1 else "remove",
                "tags": [{"name": "DESCRIPTION", "value": "Local metadata fixture"}] if i == 1 else [],
                "tracks": [{"number": 1, "name": f"Header {i}", "language": "en-US", "default": False, "forced": True}]}
               for i, file in enumerate(inventory.json()["files"], start=1)]
    request = {"destination": str(media / "outputs"), "changes": changes}
    response = client.post("/api/metadata/edit-plan", json=request)
    assert response.status_code == 200, response.text
    reviewed = response.json()
    plan_url = f"/api/plans/{reviewed['plan']['id']}"
    assert client.post(plan_url + "/enqueue", json={}).status_code == 400
    assert client.post(plan_url + "/approve", json={"digest": "0" * 64, "approved_by": "Fixture", "confirm": True}).status_code == 400
    approved = client.post(plan_url + "/approve", json={"digest": reviewed["digest"], "approved_by": "Fixture", "confirm": True})
    assert approved.status_code == 200, approved.text
    queued = client.post(plan_url + "/enqueue", json={})
    assert queued.status_code == 200, queued.text
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        jobs = client.get("/api/jobs").json()
        if len(jobs) == 2 and all(item["state"] not in ("queued", "running") for item in jobs):
            break
        time.sleep(0.05)
    assert [(job["state"], job["operation"]) for job in jobs] == [("succeeded", "metadata")] * 2, jobs
    outputs = [media / "outputs" / change["filename"] for change in changes]
    for i, (original, output) in enumerate(zip(sources, outputs, strict=True), start=1):
        assert packet_hashes(original) == packet_hashes(output)
        info = json.loads(subprocess.check_output(["mkvmerge", "-J", str(output)]))
        assert info["container"]["properties"]["title"] == f"Edited {i}"
        assert info["tracks"][0]["properties"]["track_name"] == f"Header {i}"
    assert [hashlib.sha256(path.read_bytes()).digest() for path in sources] == originals
    assert client.post("/api/metadata/edit-plan", json=request).status_code == 400
    assert client.post("/api/history/clear", json={}).json() == {"cleared": 2}
    assert client.get("/api/jobs").json() == []
    assert {job["id"] for job in client.post(plan_url + "/enqueue", json={}).json()} == {job["id"] for job in jobs}
    assert all(path.is_file() for path in outputs)


def test_clear_history_keeps_active_jobs_and_persists(tmp_path):
    path = tmp_path / "content.mkv"
    path.touch()
    source = SourceSnapshot.from_path(path)
    plan = MuxPlan(session_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        assets=(MediaAsset(source=source, streams=(Stream(index=0, kind="video"),)),),
        jobs=(OutputJob(output_path=tmp_path / "output.mkv", tracks=(TrackChoice(source_path=path, stream_index=0, kind="video"),)),))
    store = Store(tmp_path / "queue.sqlite")
    store.save_plan(plan)
    store.approve(plan.id, digest=plan_digest(plan), approved_by="Fixture", confirm=True)
    running, = store.enqueue(plan.id)
    assert store.claim().id == running.id
    archive = store.enqueue_acquisition(ArchiveJobSpec(kind="archive", workspace=tmp_path, archive=source))
    store.cancel_acquisition(archive.id)
    assert store.clear_history((running.id,), (archive.id,)) == 1
    store.close()
    store = Store(tmp_path / "queue.sqlite")
    try:
        assert store.acquisitions() == ()
        running_record, = store.jobs()
        assert running_record.id == running.id and running_record.state == "running"
    finally:
        store.close()


def test_tvmaze_file_selection_only_updates_selected_global_tags(local_series, monkeypatch):
    if not all(shutil.which(tool) for tool in ("mkvpropedit", "mkvextract")):
        pytest.skip("MKVPropEdit and MKVExtract are required")
    client, media, first, _ = local_series
    assert client.get("/api/config").json()["allow_network"] is True
    episode = {"season": 1, "episode": 1}

    def tvmaze(show_id, keys, *, allow_network):
        assert show_id == 77 and allow_network
        assert len(keys) == 1 and keys[0].model_dump() == episode
        return MetadataBundle(title=TitleMetadata(title="Test Series", tvmaze_id=show_id),
            episodes=(EpisodeMetadata(episode=keys[0], title="Test episode", synopsis="Test description", rating=8.2),))

    monkeypatch.setattr("mux_server.app.tvmaze_metadata", tvmaze)
    request = {"show_id": 77, "episodes": [episode, episode]}
    assert client.post("/api/metadata/resolve-files", json=request).status_code == 400
    resolved = client.post("/api/metadata/resolve-files", json={**request, "allow_network": True})
    assert resolved.status_code == 200, resolved.text
    imported = client.post("/api/metadata/apply-tvmaze", json={"current": {"title": {"title": "Local"}},
        "retrieved": resolved.json(), "options": {"episodes": [episode], "reference_titles": False,
        "tags": ["SUMMARY"], "tag_names": {"SUMMARY": "DESCRIPTION"}}})
    assert imported.status_code == 200, imported.text
    tags = imported.json()["episodes"][0]["extra_tags"]
    assert tags == [{"name": "DESCRIPTION", "value": "Test description"}]
    inventory = client.post("/api/metadata/inspect-files", json={"paths": [str(first)]}).json()
    assert inventory["files"][0]["episode"] == episode
    planned = client.post("/api/metadata/edit-plan", json={"destination": str(media / "outputs"), "changes": [
        {"source": inventory["files"][0]["source"], "filename": "edited.mkv", "tags_mode": "merge", "tags": tags}]})
    assert planned.status_code == 200, planned.text
    reviewed = planned.json()
    route = f"/api/plans/{reviewed['plan']['id']}"
    approved = client.post(route + "/approve", json={"digest": reviewed["digest"], "approved_by": "Fixture", "confirm": True})
    assert approved.status_code == 200, approved.text
    queued = client.post(route + "/enqueue", json={})
    assert queued.status_code == 200, queued.text
    job_id = queued.json()[0]["id"]
    for _ in range(100):
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["state"] not in ("queued", "running"):
            break
        time.sleep(0.05)
    assert job["state"] == "succeeded", job
    output = Path(job["output_path"])
    edited = read_global_tags(output, executable=shutil.which("mkvextract"), timeout=5)
    assert edited["COMMENT"] == "Keep this tag"
    assert edited["DESCRIPTION"] == "Test description"
    assert "RATING" not in edited
    assert packet_hashes(first) == packet_hashes(output)
