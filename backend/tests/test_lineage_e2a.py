"""D-10 HTTP regressions. All registrations and control records are disposable."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import subprocess
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event

from app.api import routes_analysis, routes_analysis_modules
from app.schemas.analysis import AnalysisJobCreate
from app.models.capture_take import CaptureTake
from app.models.capture_track import CaptureTrack
from app.models.field_session import FieldSession
from app.services import job_artifact_location as locations, mock_analysis
from app.services.job_orchestration import JobStore, canonical_to_display_status
from app.services.storage_service import StorageService
from test_analysis_projection import URL, checked, submit, web, runtime, metadata, request  # noqa: F401


def body(**fields):
    return dict({"metadata": metadata().model_dump(), "recording_session_id": "one",
                 "videoId": "recorded", "useRallyContext": False}, **fields)


@pytest.fixture
def take(web, isolated_database, tmp_path, monkeypatch):
    _, jobs, sessions = web
    with isolated_database() as db:
        monkeypatch.setattr(jobs.storage.settings, "database_path", Path(db.bind.url.database))
        db.add(FieldSession(id="f", title="test", capture_mode="match", match_format="doubles", status="completed"))
        db.flush()
        root = tmp_path / "take"
        (root / "metadata").mkdir(parents=True)
        row = CaptureTake(id="t", field_session_id="f", capture_mode="single", source_session_type="recording",
                          source_session_id="one", status="completed", session_dir=str(root), storage_root=str(tmp_path))
        db.add(row)
        db.flush()
        track = CaptureTrack(id="tr", capture_take_id="t", role="primary", camera_id="a")
        db.add(track)
        db.commit()
        data = dict(session_id="one", session_dir=str(sessions.parent), registered_video_ids={"cam_2": "recorded"})
        (sessions / "one.json").write_text(json.dumps(data))
        (root / "metadata/recording_session.json").write_text(json.dumps(data))
        yield db, row, track


def reject(web, data, status):
    client, jobs, _ = web
    count = len(jobs.list())
    response = client.post(URL, json=data)
    assert response.status_code == status, response.text
    if status != 422:
        assert response.json()["code"] == {400: "recording_source_required", 404: "recording_source_not_found",
            409: "source_ownership_mismatch", 503: "recording_source_unavailable"}[status]
    assert len(jobs.list()) == count


def test_declarations(web, take):
    client, jobs, _ = web
    db, row, track = take
    for fields, status in [
        (dict(capture_take_id="t", videoId=None), 400), (dict(recording_session_id="absent"), 404),
        (dict(videoId="absent"), 404), (dict(videoId="upload-a"), 409),
        (dict(capture_take_id="t", recording_session_id="two"), 409),
        (dict(camera_slot="cam_1"), 409), (dict(camera_slot="bad"), 422),
    ]:
        reject(web, body(**fields), status)
    for key, value in [("recording_session_id", "two"), ("camera_slot", "cam_1")]:
        data = body(camera_slot="cam_2")
        data["metadata"][key] = value
        reject(web, data, 409)
    for values in ({}, {"camera_slot": "cam_2"}):
        job = jobs.get(checked(client.post(URL, json=body(**values)))["id"])
        assert job.recordingSourceSnapshot.captureTakeId == "t"
        assert job.recordingSourceSnapshot.cameraSlot == "cam_2"
        assert job.metadata.camera_slot == values.get("camera_slot")
    track.video_id = "upload-a"
    db.commit()
    reject(web, body(), 409)
    track.video_id = row.session_dir = None
    db.commit()
    job = jobs.get(submit(client, "recorded", "one")["id"])
    assert job.trustedArtifactLocation.storageId == "session:recording:one"
    upload = jobs.get(checked(client.post(URL, json=body(
        recording_session_id=None, camera_slot="cam_1", videoId="upload-a")))["id"])
    assert upload.recordingSourceSnapshot.kind == "upload" and upload.recordingSourceSnapshot.cameraSlot is None


@pytest.mark.parametrize("engine", ["legacy", "module", "bound"])
def test_explicit_take(web, take, engine):
    db = take[0]
    data = body()
    if engine != "legacy":
        data.update(videoId=None, analysisEngine="modular_v1", modularRequest=request(source_ids=["recorded"]).model_dump(mode="json"),
                    expectedPlanHash="stale")
    for tid in ("absent", "t"):
        data["metadata"]["capture_take_id"] = tid
        if engine == "bound":
            data["modularRequest"]["source_binding"] = dict(take_id=tid, sync_revision=1, provenance_fingerprint="fp")
            data["metadata"]["capture_take_id"] = "other"
            reject(web, data, 409)
            data["metadata"]["capture_take_id"] = None
        if tid == "absent":
            reject(web, data, 404)

    def offline(conn, cursor, statement, *args):
        if "FROM capture_takes" in statement:
            raise TimeoutError("unavailable")
    event.listen(db.bind, "before_cursor_execute", offline)
    try:
        reject(web, data, 503)
    finally:
        event.remove(db.bind, "before_cursor_execute", offline)


def test_ambiguous_lookup(web, take):
    # Simulate historical non-unique results without altering any schema.
    engine = take[0].bind
    limits = []

    def duplicate(conn, cursor, statement, params, *args):
        if "FROM capture_takes" in statement and "LIMIT" in statement:
            limits.append(params[-2])
            statement = statement.replace("SELECT capture_takes.id ", "SELECT capture_takes.id || ordinal ")
            statement = statement.replace("FROM capture_takes", "FROM capture_takes CROSS JOIN (SELECT 1 AS ordinal UNION ALL SELECT 2)")
        return statement, params
    event.listen(engine, "before_cursor_execute", duplicate, retval=True)
    try:
        reject(web, body(), 409)
        assert limits == [2]
    finally:
        event.remove(engine, "before_cursor_execute", duplicate)


def restart(jobs, monkeypatch):
    fresh = JobStore(StorageService(jobs.storage.settings.model_copy()))
    for key, value in dict(_JOB_STORE=fresh, _STORAGE=fresh.storage, JOBS={}, RESULTS={}, REPORTS={},
                           _COORDINATOR=None, _WORKER=MagicMock()).items():
        monkeypatch.setattr(mock_analysis, key, value)
    monkeypatch.setattr(routes_analysis, "_STORAGE", fresh.storage)
    monkeypatch.setattr(locations, "_jobs", {})
    locations._registered_root.cache_clear()
    app = FastAPI()
    app.include_router(routes_analysis.router)
    app.include_router(routes_analysis_modules.router)
    return TestClient(app), fresh


@pytest.mark.parametrize("modular", [False, True])
def test_restart_versions(web, take, monkeypatch, modular):
    client, jobs, _ = web
    first = submit(client, "recorded", "one", modular=modular)
    assert submit(client, "recorded", "one", modular=modular)["id"] == first["id"]
    foreign = submit(client, "recorded", "two", modular=modular, new=True)
    assert foreign["previousJobId"] is None and foreign["analysisVersion"] == 1
    if modular:
        assert first["planHash"] == foreign["planHash"]
    second = submit(client, "recorded", "one", modular=modular, new=True)
    assert second["previousJobId"] == first["id"] and second["analysisVersion"] == 2
    for item in (first, second, foreign):
        key = item["id"]
        before = jobs.control_plane.get(key)
        jobs.save(jobs.get(key))
        jobs.update(key, progress=2)
        jobs._persist_payload(jobs.control_plane.get(key))
        assert key in {job.id for job in jobs.list()}
        for field in ("recordingSourceSnapshot", "trustedArtifactLocation"):
            assert before[field] == jobs.control_plane.get(key)[field]
    new, store = restart(jobs, monkeypatch)
    for item in (first, second, foreign):
        key = item["id"]
        read = checked(new.get(URL + "/" + key))
        for field in ("sourceAssetRef", "sourceStatus", "previousJobId", "analysisVersion"):
            assert read[field] == item[field]
        record = store.get(key)
        assert record.trustedArtifactLocation.sourceFingerprint == record.recordingSourceSnapshot.fingerprint
        if item != foreign:
            assert record.trustedArtifactLocation.storageId == "take:t"
            root = Path(take[1].session_dir) / "analysis" / key
            assert store.storage.output_json_path(key) == root / "result.json"
            store.storage.write_json(root / "probe.json", {"id": key})
            assert store.storage.read_json(store.storage.trusted_job_root(key) / "probe.json") == {"id": key}
    assert submit(new, "recorded", "one", modular=modular)["id"] == second["id"]


@pytest.mark.parametrize("status", ["failed", "succeeded", "canceled", "interrupted"])
def test_terminal(web, status):
    client, jobs, sessions = web
    (sessions / "one.json").write_text(json.dumps(dict(session_id="one", video_id="recorded")))
    key = submit(client, "recorded", "one")["id"]
    original = jobs.control_plane.get(key)
    assert original["trustedArtifactLocation"]["storageId"] == "outputs"
    running = jobs.claim(key, "test")
    assert jobs.heartbeat(key, running.workerRunId)
    if status == "failed":
        jobs.mark_failed(running, stages=running.stages, message="test")
    elif status == "succeeded":
        jobs.mark_succeeded(running, running.stages)
    elif status == "interrupted":
        jobs.heartbeat(key, running.workerRunId, heartbeat_at="2020-01-01T00:00:00+00:00")
        assert jobs.recover_stale_running(30) == 1
    else:
        jobs.mark_canceled(running)
    fresh = JobStore(StorageService(jobs.storage.settings))
    for field in ("recordingSourceSnapshot", "trustedArtifactLocation"):
        assert fresh.control_plane.get(key)[field] == original[field]
    assert fresh.storage.trusted_job_root(key) == jobs.storage.outputs_dir / key
    assert checked(client.get(URL + "/" + key))["canonicalStatus"] == status


def test_offline(web, take, monkeypatch):
    client, jobs, _ = web
    key = submit(client, "recorded", "one")["id"]
    monkeypatch.setattr(locations, "volume_identity", lambda root: "replacement")
    for suffix in ("/result", "/report"):
        response = client.get(URL + "/" + key + suffix)
        assert response.status_code == 503 and response.json()["code"] == "location_unavailable"
    assert not (jobs.storage.outputs_dir / key).exists()


def test_atomic_requests(web, monkeypatch):
    client, jobs, _ = web
    plane = jobs.control_plane
    original = plane._upsert_in_connection

    def fail(conn, payload):
        original(conn, payload)
        raise RuntimeError("injected")
    with monkeypatch.context() as patch:
        patch.setattr(plane, "_upsert_in_connection", fail)
        with pytest.raises(RuntimeError, match="injected"):
            submit(client, "upload-a", modular=True)
    assert not jobs.list()
    with plane._connect() as db:
        assert db.execute("SELECT count(*) FROM analysis_plans").fetchone()[0] == 0
    with ThreadPoolExecutor(4) as pool:
        a, b, c, d = pool.map(lambda v: submit(client, v, modular=True), ["upload-a", "upload-b"] * 2)
    assert a["id"] == c["id"] != b["id"] == d["id"]
    assert a["planHash"] == b["planHash"] and len(jobs.list()) == 2


def test_history_and_order(web, monkeypatch):
    client, jobs, sessions = web
    plane = jobs.control_plane
    seed = submit(client, "recorded", "one")
    template = plane.get(seed["id"])
    assert template["recordingSourceSnapshot"]["cameraSlot"] is None
    assert template["recordingSourceSnapshot"]["captureTakeId"] is None
    assert template["trustedArtifactLocation"]["storageId"] == "session:recording:one"
    plane.delete(seed["id"])
    template.pop("trustedArtifactLocation")
    snapshot = template.pop("recordingSourceSnapshot")
    for key, state, day in [
        ("a", "running", 2), ("b", "succeeded", 2), ("c", "queued", 1), ("d", "failed", 4),
        ("e", "interrupted", 4), ("f", "canceled", 4), ("foreign", "queued", 6),
        ("conflict", "queued", 7), ("missing", "queued", 8), ("bad", "queued", 9),
    ]:
        data = dict(template, id=key, canonicalStatus=state, status=canonical_to_display_status(state),
                    createdAt=f"2026-01-0{day}T00:00:00Z", metadata=dict(template["metadata"]))
        if key in ("foreign", "conflict"):
            data["recordingSessionId"] = "two"
        if key == "foreign":
            data["metadata"]["recording_session_id"] = "two"
        if key == "missing":
            data["recordingSessionId"] = data["metadata"]["recording_session_id"] = None
        if key == "bad":
            data["recordingSourceSnapshot"] = dict(snapshot, fingerprint="bad")
        plane.upsert(data)
    before = plane.list()
    for key in ("conflict", "missing", "bad"):
        assert checked(client.get(URL + "/" + key))["sourceStatus"] == "unknown"
    assert checked(client.get(URL + "/b"))["sourceStatus"] == "verified_recording"
    assert checked(client.get(URL + "/foreign"))["sourceAssetRef"]["sourceId"] == "two"
    assert submit(client, "recorded", "one")["id"] == "b"
    assert plane.list() == before
    jobs.update("a", progress=40)
    client, jobs = restart(jobs, monkeypatch)
    assert submit(client, "recorded", "one")["id"] == "b"
    version = submit(client, "recorded", "one", new=True)
    assert version["previousJobId"] == "b" and version["analysisVersion"] == 2
    old = plane.get("b")
    (sessions / "one.json").write_text("{")
    assert checked(client.get(URL + "/b"))["sourceStatus"] == "unknown"
    assert not checked(client.get(URL + "?recording_session_id=one"))
    assert plane.get("b") == old
    (sessions / "one.json").write_text(json.dumps(dict(session_id="one", video_id="recorded",
                                                        session_dir=str(sessions.parent))))
    for key in ("a", "b", "c", "d", "e", "f", version["id"]):
        plane.delete(key)
    independent = submit(client, "recorded", "one", new=True)
    assert independent["previousJobId"] is None and independent["analysisVersion"] == 1


def test_worker_relocation(web, take, tmp_path, monkeypatch):
    from app.services.job_orchestration import AnalysisWorkerRuntime
    client, jobs, _ = web
    db, row, _ = take
    key = submit(client, "recorded", "one")["id"]
    _, fresh = restart(jobs, monkeypatch)
    assert fresh.storage.trusted_job_root(key) == Path(row.session_dir) / "analysis" / key
    row.session_dir = str(tmp_path)
    db.commit()
    worker = AnalysisWorkerRuntime(fresh, pipeline_factory=None, on_completed=None)
    assert worker.run_job(key).errorCode == "location_unavailable"
    assert not (jobs.storage.outputs_dir / key).exists()


def test_dual_parent(web, take, monkeypatch):
    from app.services import multiview_coordinator as mc
    from test_multiview_orchestration import make_multiview_payload
    client, jobs, sessions = web
    db, row, _ = take
    row.source_session_type = "sync_recording"
    db.commit()
    (sessions / "one.json").unlink()
    sync = sessions.parent.parent / "sync-recordings/sessions"
    sync.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(mock_analysis, "_COORDINATOR", mc.MultiViewAnalysisCoordinator(jobs, jobs.storage))
    monkeypatch.setattr(mc, "preflight_multiview", lambda *a, **kw: mc.PreflightResult(ok=True, issues=[]))
    monkeypatch.setattr(mc.SyncAnchorAssetService, "status", lambda *a, **kw: MagicMock(analysis_allowed=True, revision=1))
    data = make_multiview_payload("t").model_dump(mode="json")
    data["useRallyContext"] = False
    left, right = data["multiview"]["views"]
    left.update(cameraId="a", videoId="recorded")
    right.update(cameraId="b", videoId="upload-a")

    def register():
        raw = json.dumps(dict(session_id="one", registered_video_ids={"cam_1": "recorded", "cam_2": right["videoId"]},
                              camera_slots={"cam_1": {"camera_id": "a"}, "cam_2": {"camera_id": "b"}}))
        (sync / "one.json").write_text(raw)
        (Path(row.session_dir) / "metadata/recording_session.json").write_text(raw)
    register()
    parent = jobs.get(checked(client.post(URL, json=data))["id"])
    assert len(parent.sourceJobs) == 2
    assert parent.recordingSourceSnapshot.viewBindings == (("recorded", "cam_1", "a"), ("upload-a", "cam_2", "b"))
    assert all(jobs.get(ref.jobId).visibility == "internal" for ref in parent.sourceJobs)
    right["videoId"] = "upload-b"
    reject(web, data, 409)
    register()
    monkeypatch.setattr(jobs, "find_all_by_signature", lambda *_: [parent])
    next_job = checked(client.post(URL, json=data))
    assert next_job["id"] != parent.id and next_job["previousJobId"] is None


def test_stop_route(web, tmp_path, monkeypatch):
    from app.camera import session_service as service
    from app.camera.models import RecordingSession
    from app.api import routes_recording
    from app.core import config
    from datetime import UTC, datetime

    if shutil.which("ffmpeg") is None:
        pytest.skip("requires ffmpeg")  # CI 装不上 ffmpeg 时与其他依赖它的用例一样跳过
    client, jobs, sessions = web
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(config.get_settings(), "rally_context_enabled", False)
    monkeypatch.setattr(service, "SESSIONS", {})
    recorder = MagicMock()
    svc = service.SessionService(storage=jobs.storage, recorder_factory=lambda: recorder)
    monkeypatch.setattr(routes_recording, "session_service", svc)
    session = RecordingSession(session_id="stop", camera_id="synthetic", court_name="court", match_format="doubles",
                               camera_angle="baseline", fps=30, resolution="HD", auto_analyze_after_stop=True,
                               started_at=datetime.now(UTC), status="recording", session_dir=str(tmp_path))
    svc._persist(session)
    path = tmp_path / "media/stop.mp4"
    path.parent.mkdir()
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=size=64x64:duration=1", str(path)], check=True)
    response = client.post("/api/recordings/stop/stop")
    assert response.status_code == 200, response.text
    recorder.stop.assert_called_once()
    saved = json.loads((sessions / "stop.json").read_text())
    job = jobs.get(saved["auto_analysis_job_id"])
    assert job.metadata.recording_session_id == "stop"
    assert job.recordingSourceSnapshot.declaredBy == "session_stop"
    assert job.recordingSourceSnapshot.provenance == "verified_internal"
    assert checked(client.get(URL + "/" + job.id))["recordingSessionId"] == "stop"


def test_frontend_transport(web, tmp_path, monkeypatch):
    from app.camera import session_service
    from app.services import video_service

    repo = Path(__file__).resolve().parents[2]
    esbuild = repo / "node_modules/.bin/esbuild"
    if not esbuild.exists():
        pytest.skip("requires the frontend toolchain")
    bundle = tmp_path / "client.mjs"
    subprocess.run([str(esbuild), str(Path(__file__).with_name("lineage_client.mjs")), "--bundle",
                    "--platform=node", "--format=esm", "--define:import.meta.env={}", "--outfile=" + str(bundle)], check=True)
    client, jobs, sessions = web
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(session_service, "SESSIONS", {})
    monkeypatch.setattr(video_service, "VIDEOS", {})
    for sid in ("one", "two"):
        path = sessions / (sid + ".json")
        path.write_text(json.dumps(dict(json.loads(path.read_text()), camera_id="cam", court_name=sid,
            match_format="doubles", camera_angle="baseline", fps=30, resolution="HD", auto_analyze_after_stop=False,
            status="completed", started_at="2026-01-01T00:00:00Z")))
    with subprocess.Popen(["node", str(bundle)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
        for line in proc.stdout:
            msg = json.loads(line)
            response = client.request(msg["method"], msg["path"], content=msg.get("body"),
                                      headers={"Content-Type": "application/json"})
            if msg["method"] == "POST" and not jobs.get("old"):
                data = json.loads(msg["body"])
                assert data["recording_session_id"] == "one" and data["frameStride"] == 2
                key = checked(response)["id"]
                done = jobs.update(key, canonicalStatus="succeeded", status="completed", displayStatus="completed", progress=100)
                old = jobs.control_plane.get(key)
                old.pop("recordingSourceSnapshot")
                old.pop("trustedArtifactLocation")
                old.update(id="old", recordingSessionId="two")
                jobs.control_plane.upsert(old)
                report = mock_analysis.build_demo_report(done, done.metadata, "report", done.createdAt)
                jobs.storage.write_json(jobs.storage.report_json_path("old"), report.model_dump(mode="json"))
                jobs.storage.write_json(jobs.storage.output_json_path("old"), dict(
                    job_id="old", status="completed", generated_at=done.createdAt, stages=[], message="fixture",
                    metrics=dict(distances=[], speeds=[], kitchen_dwell=[], doubles_spacing=[],
                                 heatmap=dict(rows=1, cols=1, cells=[])), artifacts=dict(result_json_path="result.json")))
            print(json.dumps(dict(status=response.status_code, text=response.text)), file=proc.stdin, flush=True)
        assert proc.wait(timeout=10) == 0


def test_cli_roundtrip(web, monkeypatch, capsys, tmp_path):
    import importlib.util
    client, jobs, _ = web
    spec = importlib.util.spec_from_file_location("lineage_cli", Path(__file__).parents[1] / "scripts/analysis_dev.py")
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    monkeypatch.setattr(cli, "get_settings", lambda: jobs.storage.settings)
    path = tmp_path / "request.json"
    ids = set()
    for new in (False, False, True):
        path.write_text(request(new_version=new).model_dump_json())
        assert cli.main(["run", "--request", str(path)]) == 0
        key = json.loads(capsys.readouterr().out)["id"]
        item = checked(client.get(URL + "/" + key))
        assert item["sourceAssetRef"] is item["previousJobId"] is None and item["analysisVersion"] == 1
        ids.add(key)
    assert len(ids) == 3


def test_rollback_reader(web, tmp_path):
    import hashlib
    import importlib.util

    client, jobs, _ = web
    source = subprocess.run(["git", "show", "d1b74f0c3ef46fc61fb0d0295dbc18f9ecfb8c08:backend/app/services/storage_service.py"],
                            cwd=Path(__file__).parent, capture_output=True)
    if source.returncode:
        pytest.skip("rollback reader requires the fixed baseline Git object")
    assert hashlib.sha256(source.stdout).hexdigest() == "ee76f0c5ad72fd05ce7c268eebf38a13cabf73460bfd364d2cd9350339c41624"
    path = tmp_path / "old_reader.py"
    path.write_bytes(source.stdout)
    spec = importlib.util.spec_from_file_location("old_reader", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    old = jobs.create_job(AnalysisJobCreate(**body()), job_id="legacy")
    report = mock_analysis.build_demo_report(old, old.metadata, "report", old.createdAt)
    storage = jobs.storage
    file = storage.report_json_path(old.id)
    storage.write_json(file, report.model_dump(mode="json"))
    original = file.read_bytes()
    key = submit(client, "recorded", "one")["id"]
    before = jobs.control_plane.get(key)
    storage.write_json(storage.report_json_path(key), report.model_dump(mode="json"))
    reader = module.StorageService(storage.settings)
    assert reader.read_json(reader.report_json_path(old.id)) == json.loads(original)
    assert reader.report_json_path(key) != storage.report_json_path(key)
    for name in ("legacy", key):
        assert checked(client.get(URL + "/" + name + "/report"))["metadata"]["fileName"] == "fixture"
    assert file.read_bytes() == original and jobs.control_plane.get(key) == before


def test_plan_boundary(web, runtime):
    from app.analysis_runtime.planner import cache_key
    client, jobs, _ = web
    store, _, planner, _ = runtime
    expected = planner.plan(request(source_ids=["recorded"]))
    for sid in ("one", "two"):
        job = submit(client, "recorded", sid, modular=True)
        plan = store.plan(job["planId"])
        assert plan.plan_hash == expected.plan_hash == job["planHash"]
        assert [cache_key(plan, node, {}) for node in plan.nodes] == [
            cache_key(expected, node, {}) for node in expected.nodes]
        assert jobs.control_plane.get(job["id"])["recordingSourceSnapshot"]["sessionId"] == sid


def test_bound_submission(web, take, runtime, monkeypatch):
    from app.analysis_runtime import web_sources
    from app.services.video_service import VIDEOS
    from test_sync_anchor_service import _confirm, _service

    client, jobs, sessions = web
    db, row, _ = take
    tmp = sessions.parent / "anchor"
    anchor, service = _service(tmp)
    service.confirm(anchor.id, _confirm())
    monkeypatch.setattr(web_sources, "SyncAnchorAssetService", lambda db: service)
    _, status, sync = web_sources.take_context(db, anchor.id)
    row.source_session_type = "sync_recording"
    row.source_session_id = anchor.source_session_id
    row.session_dir = anchor.session_dir
    db.commit()
    store, _, _, source = runtime
    for p in status.provenance:
        video = service.video_service.get_video(p.registered_video_id)
        monkeypatch.setitem(VIDEOS, video.id, video)
        store.register_source(source.model_copy(update=dict(source_id=video.id, video_id=video.id, view_id=p.slot,
            camera_id=p.camera_id, media_path=video.path, timing_authority="source_pts")))
    binding = dict(take_id="t", sync_revision=status.revision, provenance_fingerprint=status.provenance_fingerprint)
    spec = request(source_ids=["video-a", "video-b"], source_binding=binding, sync=sync, reference_view_id="cam_1")
    data = dict(analysisEngine="modular_v1", metadata=metadata().model_dump(), modularRequest=spec.model_dump(mode="json"))
    result = checked(client.post(URL, json=data))
    assert len(jobs.get(result["id"]).recordingSourceSnapshot.viewBindings) == 2
    data["modularRequest"]["source_binding"]["sync_revision"] += 1
    assert client.post(URL, json=data).json()["code"] == "source_binding_stale"


@pytest.mark.parametrize("field,value", [("relativeKey", "../escape"), ("sourceFingerprint", "other"),
                                          ("jobId", "wrong"), ("storageId", "missing")])
def test_reject_bad_location(web, field, value):
    import sqlite3
    client, jobs, _ = web
    key = submit(client, "recorded", "one")["id"]
    # Inject damage in a disposable database. Normal control-plane writes protect these fields.
    payload = jobs.control_plane.get(key)
    payload["trustedArtifactLocation"][field] = value
    with sqlite3.connect(jobs.control_plane.path) as db:
        db.execute("UPDATE analysis_jobs SET payload_json=? WHERE job_id=?", (json.dumps(payload), key))
    response = client.get(URL + "/" + key + "/report")
    assert response.status_code == 503 and response.json()["code"] == "location_unavailable"
