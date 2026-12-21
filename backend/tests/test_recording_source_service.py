import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from pathlib import Path
from app.analysis_runtime.hashing import AnalysisRuntimeError
from app.core.config import Settings
from app.services.analysis_job_record import RecordingSourceSnapshot, TrustedArtifactLocation, record_payload
from app.services.job_orchestration import JobStore
from app.services.storage_service import StorageService
from app.schemas.analysis import AnalysisJobCreate, AnalysisUploadMetadata
from app.services import recording_source_service as source


def request(**values):
    metadata = AnalysisUploadMetadata(
        fileName="video.mp4", matchTitle="match", venue="", matchDate="2026-09-01",
        matchFormat="doubles", cameraAngle="baseline", athleteLabel="", level="",
        **values.pop("meta", {}),
    )
    return AnalysisJobCreate(metadata=metadata, **values)


@pytest.fixture
def registered(tmp_path, monkeypatch):
    take = SimpleNamespace(id="t", source_session_id="s", source_session_type="recording",
                           storage_root=str(tmp_path), session_dir=str(tmp_path))
    data = dict(session_id="s", registered_video_ids={"cam_2": "v"}, session_dir=str(tmp_path))
    (tmp_path / "metadata").mkdir()
    (tmp_path / "metadata/recording_session.json").write_text(json.dumps(data))
    monkeypatch.setattr(source, "read_session", lambda sid: ("recording", data) if sid == "s" else None)
    monkeypatch.setattr(source.video_service, "get_video", lambda v:
                        SimpleNamespace(id=v, path=str(tmp_path / v)) if v != "missing" else None)
    db = MagicMock()
    db.get.side_effect = lambda model, key: take if key == "t" else None
    db.query.return_value.filter_by.return_value.limit.return_value.all.return_value = [take]
    return db, take, data


@pytest.mark.parametrize("count,state", [(0, "none"), (1, "unique"), (2, "ambiguous"), (None, "unavailable")])
def test_take_resolution(registered, count, state):
    db, take, _ = registered
    query = db.query.return_value.filter_by.return_value
    if count is None:
        query.limit.return_value.all.side_effect = TimeoutError()
    else:
        query.limit.return_value.all.return_value = [take] * count
    assert source.resolve_recording_take(db, "recording", "s").state == state
    query.limit.assert_called_once_with(2)
    if count != 1:
        if count == 0:
            assert source.registration(db, "s", None, ["v"]).take_id is None
        else:
            with pytest.raises(AnalysisRuntimeError) as error:
                source.registration(db, "s", None, ["v"])
            assert error.value.code == ("recording_source_unavailable" if count is None else "source_ownership_mismatch")


def test_track_and_session_consistency(registered):
    db, take, _ = registered
    track = SimpleNamespace(slot="cam_2", video_id=None)
    db.query.return_value.filter_by.return_value.__iter__.return_value = [track]
    assert source.registration(db, "s", None, ["v"]).take_id == "t"
    for args in [("other", "t", ["v"]), ("s", "t", ["other"]), ("s", None, ["v"], "cam_1")]:
        with pytest.raises(AnalysisRuntimeError, match="不一致"):
            source.registration(db, *args)
    track.video_id = "other"
    with pytest.raises(AnalysisRuntimeError, match="不一致"):
        source.registration(db, "s", None, ["v"])


@pytest.fixture
def jobs(tmp_path):
    return JobStore(StorageService(Settings(
        data_dir=tmp_path, outputs_dir=tmp_path / "out", uploads_dir=tmp_path / "in",
        calibrations_dir=tmp_path / "calibrations", tmp_dir=tmp_path / "tmp",
        recordings_dir=tmp_path / "recordings", match_state_candidate_dir=tmp_path / "match-state",
        cameras_dir=tmp_path / "cameras", static_test_frames_dir=tmp_path / "test-frames",
        database_path=tmp_path / "app.db", analysis_control_database_path=tmp_path / "jobs.db",
    )))


@pytest.mark.parametrize("status", ["failed", "canceled", "succeeded", "interrupted"])
def test_record_lifecycle(jobs, status):
    snapshot = RecordingSourceSnapshot.build(kind="upload", videoId="v", provenance="none", declaredBy="web")
    loc = TrustedArtifactLocation(storageId="outputs", relativeKey="j", jobId="j",
                                  sourceFingerprint=snapshot.fingerprint, rootDigest="root", volumeId="local")
    job = jobs.create_job(request(videoId="v"), job_id="j", source=snapshot, location=loc)
    assert "recordingSourceSnapshot" not in job.model_dump()
    from app.schemas.analysis import AnalysisJobSummary
    jobs.save(AnalysisJobSummary.model_validate(job.model_dump()))
    jobs.update("j", recordingSourceSnapshot=None, trustedArtifactLocation=None)
    running = jobs.claim_next("worker")
    assert running.recordingSourceSnapshot == snapshot
    jobs.heartbeat("j", running.workerRunId)
    if status == "failed":
        jobs.mark_failed(running, stages=running.stages, message="test")
    elif status == "succeeded":
        jobs.mark_succeeded(running, running.stages)
    else:
        getattr(jobs, "mark_" + status)(running)
    restarted = JobStore(jobs.storage)
    assert restarted.get("j").canonicalStatus == status
    assert restarted.list()[0].trustedArtifactLocation == loc
    assert restarted.get("j").recordingSourceSnapshot == snapshot
    assert jobs.storage.read_json(jobs.storage.job_json_path("j")) == record_payload(restarted.get("j"))


def test_legacy_and_corrupt_records(jobs):
    job = jobs.create_job(request(videoId="fixture-legacy-video"), job_id="old")
    before = jobs.control_plane.get("old")
    assert jobs.get("old").recordingSourceSnapshot is None
    assert jobs.control_plane.get("old") == before
    jobs.control_plane.upsert(dict(before, id="broken", recordingSourceSnapshot={"kind": "upload"}))
    assert jobs.get("broken").invalidLineage
    assert jobs.claim("broken", "worker") is None


@pytest.mark.parametrize("origin", ["take", "session", "session_only", "outputs"])
def test_location_priority_and_restart(jobs, registered, tmp_path, monkeypatch, origin):
    from app.services import job_artifact_location as locations
    db, take, data = registered
    session_root = tmp_path / "session"
    session_root.mkdir()
    data["session_dir"] = str(session_root) if origin != "outputs" else None
    if origin != "take":
        take.session_dir = None
    if origin in ("session_only", "outputs"):
        db.query.return_value.filter_by.return_value.limit.return_value.all.return_value = []
    reg = source.registration(db, "s", None, ["v"])
    snapshot = RecordingSourceSnapshot.build(
        kind="recording", videoId="v", sessionType="recording", sessionId="s",
        captureTakeId=reg.take_id, cameraSlot="cam_2", provenance="verified_declared", declaredBy="web",
    )
    monkeypatch.setattr(locations, "_take_path", lambda *_: (take.session_dir, take.storage_root))
    spoof = tmp_path / "spoof"
    job = jobs.create_job(request(videoId="v", meta={"session_dir": str(spoof)}),
                          job_id="j", source=snapshot, registration=reg)
    storage = StorageService(jobs.storage.settings)
    root = storage.outputs_dir / "j" if origin == "outputs" else (
        tmp_path if origin == "take" else session_root) / "analysis/j"
    assert storage.output_json_path("j") == root / "result.json"
    assert storage.report_json_path("j") == root / "report.json"
    assert storage.resolve_run_trace_path("j").parent == root
    assert not root.exists() and not spoof.exists()
    assert str(spoof) not in job.trustedArtifactLocation.model_dump_json()
    storage.write_json_atomic(storage.output_json_path("j"), {"ok": True})
    jobs.cancel("j")
    assert storage.read_json(storage.output_json_path("j")) == {"ok": True}
    monkeypatch.setattr(locations, "volume_identity", lambda root: "replacement")
    for read in [storage.output_json_path, storage.report_json_path, storage.resolve_run_trace_path,
                 storage.tracking_json_path, storage.resolve_capture_job_root]:
        with pytest.raises(locations.LocationUnavailable):
            read("j")
    assert not (storage.outputs_dir / "_degraded").exists()


def test_location_containment_and_legacy_read(jobs, tmp_path, monkeypatch):
    from app.services import job_artifact_location as locations
    from app.schemas.analysis import AnalysisJobSummary
    storage = jobs.storage
    old = jobs.create_job(
        request(videoId="fixture-legacy-video", meta={"session_dir": str(tmp_path / "spoof")}),
        job_id="old",
    )
    storage.write_json_atomic(storage.output_json_path(old.id), {"published": True})
    reader = AnalysisJobSummary.model_validate(storage.read_json(storage.job_json_path("old")))
    assert storage.read_json(storage.output_json_path(reader.id))["published"]
    snapshot = RecordingSourceSnapshot.build(kind="upload", videoId="v", provenance="none", declaredBy="web")
    for key in ("../escape", "/absolute", "x/y"):
        with pytest.raises(locations.LocationUnavailable):
            storage.trusted_location(key, snapshot)
    (storage.outputs_dir / "escape").symlink_to(tmp_path)
    with pytest.raises(locations.LocationUnavailable):
        storage.trusted_location("escape", snapshot)
    job = jobs.create_job(request(videoId="v"), job_id="new", source=snapshot)
    for changes in [dict(storageId="unknown"), dict(relativeKey="/tmp"), dict(relativeKey="../x"),
                    dict(jobId="other"), dict(sourceFingerprint="other")]:
        with pytest.raises(locations.LocationUnavailable):
            locations.namespace(storage, "new", snapshot, frozen=job.trustedArtifactLocation.model_copy(update=changes))
    legacy = AnalysisJobSummary.model_validate(storage.read_json(storage.job_json_path("new")))
    jobs.save(legacy)
    jobs.control_plane.mutate("new", lambda p: legacy.model_dump(mode="json"))
    assert jobs.get("new").trustedArtifactLocation == job.trustedArtifactLocation
    monkeypatch.setattr(StorageService, "outputs_dir", property(lambda _: tmp_path / "absent"))
    with pytest.raises(locations.LocationUnavailable):
        storage.trusted_location("new", snapshot)


@pytest.mark.parametrize("field", ["recording_session_id", "camera_slot", "videoId", "capture_take_id"])
def test_duplicate_declarations(field):
    a, b = ("cam_1", "cam_2") if field == "camera_slot" else ("a", "b")
    with pytest.raises(AnalysisRuntimeError, match="不一致"):
        source.normalize_request(request(**{field: a}, meta={field: b}))


def test_single_declaration_and_missing_take(registered):
    db, _, _ = registered
    for payload in [request(videoId="v", recording_session_id="s"),
                    request(meta=dict(videoId="v", capture_take_id="t"))]:
        normalized, reg = source.verify_single(payload, db)
        assert normalized.recording_session_id == normalized.metadata.recording_session_id == "s"
        assert reg.take_id == normalized.metadata.capture_take_id == "t"
    with pytest.raises(AnalysisRuntimeError) as error:
        source.verify_single(request(videoId="v", recording_session_id="s", capture_take_id="absent"), db)
    assert error.value.code == "recording_source_not_found"

@pytest.fixture
def api(jobs, registered, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.database import get_db
    from app.services import mock_analysis
    monkeypatch.setattr(mock_analysis, "_JOB_STORE", jobs)
    monkeypatch.setattr(mock_analysis, "_STORAGE", jobs.storage)
    monkeypatch.setattr(mock_analysis, "_WORKER", MagicMock())
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: registered[0])
    return TestClient(app)


@pytest.mark.parametrize("engine", ["legacy", "modular", "bound"])
@pytest.mark.parametrize("case,status,code", [
    ("absent", 404, "recording_source_not_found"),
    ("conflict", 409, "source_ownership_mismatch"),
    ("offline", 503, "recording_source_unavailable"),
])
def test_error_before_planner(api, jobs, registered, engine, case, status, code):
    db, _, _ = registered
    take = "absent" if case == "absent" else "t"
    if case == "offline":
        db.get.side_effect = TimeoutError("session_dir=/private/secret")
    payload = request(videoId="v", meta=dict(capture_take_id=take, session_dir="/private/secret")).model_dump()
    if case == "conflict":
        payload["capture_take_id"] = "other"
    if engine != "legacy":
        modular = dict(source_ids=["unused"], targets=["ball.detect"], window=dict(start_ms=0, end_ms=1))
        if engine == "bound":
            modular["source_binding"] = dict(take_id=take, sync_revision=1, provenance_fingerprint="fp")
            if case == "conflict":
                payload["capture_take_id"] = None
                payload["metadata"]["capture_take_id"] = "other"
        payload.update(analysisEngine="modular_v1", modularRequest=modular, expectedPlanHash="stale")
    response = api.post("/api/analysis/jobs", json=payload)
    assert response.status_code == status, response.text
    assert set(response.json()) == {"code", "message", "details"}
    assert response.json()["code"] == code
    assert "session_dir" not in response.text and "/private" not in response.text
    assert not jobs.list()


def test_legacy_creation_and_required(api, registered, jobs):
    db, _, _ = registered
    for values, status in [(dict(capture_take_id="t"), 400), (dict(videoId="missing"), 404),
                           (dict(videoId="other"), 409), (dict(videoId="v"), 200)]:
        response = api.post("/api/analysis/jobs", json=request(recording_session_id="s", useRallyContext=False, **values).model_dump())
        assert response.status_code == status, response.text
        if status == 400:
            assert response.json()["code"] == "recording_source_required"
        if status == 200:
            assert "recordingSourceSnapshot" not in response.text
            created = jobs.get(response.json()["id"])
            assert created.recordingSourceSnapshot.captureTakeId == "t"
            assert created.analysisMode in {"real", "limited"}
    assert len(jobs.list()) == 1


def test_modular_single_no_sync(registered):
    from app.analysis_runtime.web_sources import verified_metadata
    meta = request(meta=dict(recording_session_id="s")).metadata
    checked = verified_metadata(meta, [SimpleNamespace(video_id="v")], None, db=registered[0])
    assert checked.capture_take_id == "t"



def test_existing_sync_error_preserved(api, registered, jobs, monkeypatch):
    from app.analysis_runtime import web_sources
    from app.analysis_runtime.contracts import SourceSnapshot
    from app.analysis_runtime.service import artifact_store

    artifact_store(jobs).register_source(SourceSnapshot(
        source_id="registered", video_id="v", view_id="cam_2", camera_id="physical",
        media_path="fixture", media_sha256="a", timing_path="timing", timing_sha256="b",
        timing_authority="source_pts", frame_count=3, fps=30, duration_ms=100, width=16, height=16,
    ))
    def reject(*args):
        raise AnalysisRuntimeError("authoritative_sync_required", "请先完成两机位同步确认")
    monkeypatch.setattr(web_sources, "take_context", reject)
    payload = request(analysisEngine="modular_v1", modularRequest=dict(
        source_ids=["registered"], targets=["ball.detect"], window=dict(start_ms=0, end_ms=1),
        source_binding=dict(take_id="t", sync_revision=1, provenance_fingerprint="fp"),
    ))
    response = api.post("/api/analysis/jobs", json=payload.model_dump())
    assert response.status_code == 400 and response.json()["code"] == "authoritative_sync_required"
    assert not jobs.list()

def test_signature_scan_all_states(jobs, monkeypatch):
    records = [SimpleNamespace(inputSignature="i", configSignature="c", canonicalStatus=s)
               for s in ["failed"] * 100 + ["running", "interrupted", "succeeded", "queued", "canceled"]]
    scan = MagicMock(return_value=records + [SimpleNamespace(inputSignature="other")])
    monkeypatch.setattr(jobs, "list", scan)
    assert jobs.find_all_by_signature("i", "c") == records
    scan.assert_called_once_with()


def test_stable_selection_and_version(jobs, registered, monkeypatch):
    from app.services import mock_analysis
    from app.services.job_orchestration import canonical_to_display_status

    db, _, _ = registered
    monkeypatch.setattr(mock_analysis, "_STORAGE", jobs.storage)
    monkeypatch.setattr(mock_analysis, "_WORKER", MagicMock())
    monkeypatch.setattr(mock_analysis, "_JOB_STORE", jobs)
    payload = request(videoId="v", recording_session_id="s", useRallyContext=False)
    normalized, _ = source.verify_single(payload, db)
    for name, state, day in [("a", "running", 2), ("b", "succeeded", 2), ("c", "queued", 1),
                             ("d", "failed", 4), ("e", "interrupted", 4), ("f", "canceled", 4),
                             ("g", "queued", 5), ("h", "running", 6), ("z", "queued", 0)]:
        job = jobs.create_job(normalized, job_id=name)
        jobs.update(name, canonicalStatus=state, status=canonical_to_display_status(state),
                    createdAt=f"2026-12-0{day}T00:00:00Z" if day else "invalid",
                    recordingSessionId="other" if name == "g" else "s",
                    videoId="other" if name == "h" else "v")
    jobs.update("g", progress=80)
    before = jobs.control_plane.list()
    assert mock_analysis.create_analysis_job(payload, db=db).id == "b"
    assert jobs.control_plane.list() == before
    jobs.update("a", progress=85)
    monkeypatch.setattr(mock_analysis, "_JOB_STORE", JobStore(jobs.storage))
    assert mock_analysis.create_analysis_job(payload, db=db).id == "b"
    version = mock_analysis.create_analysis_job(payload.model_copy(update={"requestNewVersion": True}), db=db)
    assert version.previousJobId == "b" and version.analysisVersion == 2


def test_upload_unknown_and_signature_change(api, jobs):
    payload = request(videoId="v", camera_slot="cam_1")
    jobs.create_job(payload, job_id="old")
    before = jobs.control_plane.get("old")
    def submit(**changes):
        response = api.post("/api/analysis/jobs", json=payload.model_copy(update=changes).model_dump())
        assert response.status_code == 200, response.text
        return jobs.get(response.json()["id"])
    new = submit(requestNewVersion=True)
    assert new.id != "old" and new.previousJobId is None and new.analysisVersion == 1
    assert new.recordingSourceSnapshot.kind == "upload" and new.recordingSourceSnapshot.cameraSlot is None
    assert submit().id == new.id
    assert submit(frameStride=3).id != new.id
    assert jobs.control_plane.get("old") == before


def test_historical_identity_and_fingerprint(registered, jobs):
    db, take, data = registered
    historical = jobs.create_job(request(videoId="v", recording_session_id="s"))
    omitted = source.resolve_job_source(historical, db)
    explicit = source.resolve_job_source(historical.model_copy(update={"cameraSlot": "cam_2"}), db)
    assert omitted.cameraSlot == "cam_2" and omitted.fingerprint == explicit.fingerprint
    internal = explicit.model_copy(update=dict(provenance="verified_internal", declaredBy="session_stop"))
    assert source.source_identity_equivalent(internal, omitted)
    take.session_dir = None
    data.clear()
    data.update(video_id="v")
    ambiguous = source.resolve_job_source(historical, db)
    assert ambiguous.cameraSlot is None and not source.source_identity_equivalent(ambiguous, omitted)
    assert source.resolve_job_source(historical.model_copy(update={"recordingSessionId": None}), db) is None
    db.query.side_effect = OSError()
    assert source.resolve_job_source(historical, db) is None



def test_sqlite_take_restart_and_relocation(isolated_database, isolated_settings, tmp_path, monkeypatch):
    from app.models.capture_take import CaptureTake
    from app.models.field_session import FieldSession
    from app.services.job_artifact_location import LocationUnavailable
    from app.services import mock_analysis
    from app.services.job_orchestration import AnalysisWorkerRuntime

    with isolated_database() as db:
        settings = isolated_settings.model_copy(update={"database_path": Path(db.get_bind().url.database)})
        store = JobStore(StorageService(settings))
        monkeypatch.setattr(mock_analysis, "_STORAGE", store.storage)
        monkeypatch.setattr(mock_analysis, "_JOB_STORE", store)
        monkeypatch.setattr(mock_analysis, "_WORKER", MagicMock())
        monkeypatch.setattr(source, "get_settings", lambda: settings)
        monkeypatch.setattr(source.video_service, "get_video", lambda key: SimpleNamespace(id=key))
        root = tmp_path / "registered"
        (root / "metadata").mkdir(parents=True)
        data = dict(session_id="session", capture_take_id="take", video_id="video", session_dir=str(root))
        sessions = settings.resolved_recordings_dir / "sessions"
        sessions.mkdir()
        (sessions / "session.json").write_text(json.dumps(data))
        (root / "metadata/recording_session.json").write_text(json.dumps(data))
        db.add(FieldSession(id="field", title="test", capture_mode="match", match_format="doubles", status="completed"))
        take = CaptureTake(id="take", field_session_id="field", capture_mode="single",
                           source_session_type="recording", source_session_id="session",
                           storage_root=str(tmp_path), session_dir=str(root), status="completed")
        db.add(take)
        db.commit()
        payload = request(videoId="video", recording_session_id="session", useRallyContext=False,
                          meta={"session_dir": str(tmp_path / "fake")})
        job = mock_analysis.create_analysis_job(payload, db=db)
        assert mock_analysis.create_analysis_job(payload, db=db).id == job.id
        assert job.recordingSourceSnapshot.captureTakeId == "take"
        restarted = JobStore(StorageService(settings))
        assert restarted.storage.trusted_job_root(job.id) == root / "analysis" / job.id
        take.session_dir = str(tmp_path)
        db.commit()
        with pytest.raises(LocationUnavailable):
            restarted.storage.output_json_path(job.id)
        runtime = AnalysisWorkerRuntime(restarted, pipeline_factory=None, on_completed=None)
        assert runtime.run_job(job.id).errorCode == "location_unavailable"
        assert not (settings.resolved_outputs_dir / job.id).exists()


def test_legacy_take_read_never_creates_directory(jobs, monkeypatch, tmp_path):
    root = tmp_path / "registered"
    root.mkdir()
    storage = jobs.storage
    monkeypatch.setattr(storage, "_read_capture_session_dir", lambda _: root)
    job = jobs.create_job(request(meta={"capture_take_id": "old", "session_dir": str(tmp_path / "fake")}))
    assert storage.resolve_capture_job_root(job.id, "old", read_only=True) is None
    assert not (root / "analysis").exists()
    published = root / "analysis" / job.id
    published.mkdir(parents=True)
    storage.write_json(published / "result.json", {"published": True})
    assert storage.resolve_capture_job_root(job.id, "old", read_only=True) == published
    assert storage.read_json(storage.output_json_path(job.id)) == {"published": True}
    assert not (tmp_path / "fake").exists()


def test_unknown_candidate_creates_independent_job(api, jobs):
    payload = request(videoId="v")
    old = jobs.create_job(payload)
    before = jobs.control_plane.get(old.id)
    response = api.post("/api/analysis/jobs", json=payload.model_dump())
    assert response.status_code == 200 and response.json()["id"] != old.id
    assert jobs.control_plane.get(old.id) == before
    assert response.json()["previousJobId"] is None


def test_reject_invalid_fingerprint_and_time_order(jobs):
    snapshot = source.snapshot_for(None, "v")
    job = jobs.create_job(request(videoId="v"), source=snapshot)
    bad = record_payload(job)
    bad["recordingSourceSnapshot"]["fingerprint"] = "invalid"
    assert source.resolve_job_source(jobs._model(bad)) is None
    a = job.model_copy(update={"id": "a", "createdAt": "2026-01-02T00:00:00Z"})
    b = job.model_copy(update={"id": "b", "createdAt": "2026-01-02T01:00:00+02:00"})
    assert source.select_candidate([b, a], snapshot).id == "a"
    assert source.select_candidate([a, b], snapshot).id == "a"


def test_snapshot_recanonicalization_is_read_only(registered, jobs):
    db, _, _ = registered
    original = RecordingSourceSnapshot.build(
        kind="recording", sessionType="recording", sessionId="s", captureTakeId="t",
        videoId="v", provenance="verified_internal", declaredBy="session_stop",
    )
    reg = source.registration(db, "s", "t", ["v"])
    job = jobs.create_job(request(videoId="v"), source=original, registration=reg)
    resolved = source.resolve_job_source(job, db)
    assert resolved.cameraSlot == "cam_2"
    assert resolved.fingerprint == source.snapshot_for(reg, "v").fingerprint
    assert jobs.get(job.id).recordingSourceSnapshot == original


def test_volume_cache(jobs, monkeypatch):
    import plistlib
    from app.services import job_artifact_location as loc

    mount = jobs.storage.outputs_dir.resolve()
    monkeypatch.setattr(loc, "_volumes", {})
    monkeypatch.setattr(loc, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(Path, "is_mount", lambda p: p == mount)
    original = Path.stat
    device = 1
    now = 0
    monkeypatch.setattr(loc, "time", SimpleNamespace(monotonic=lambda: now))

    def stat(p, **kwargs):
        info = original(p, **kwargs)
        if p == mount:
            return SimpleNamespace(st_dev=device, st_mode=info.st_mode)
        return info

    monkeypatch.setattr(Path, "stat", stat)
    proc = MagicMock(return_value=plistlib.dumps(dict(MountPoint=str(mount), VolumeUUID="one")))
    monkeypatch.setattr(loc.subprocess, "check_output", proc)
    jobs.create_job(request(videoId="v"), job_id="bench", source=source.snapshot_for(None, "v"))
    loc._volumes.clear()
    proc.reset_mock()
    for _ in range(50):
        assert jobs.storage.trusted_job_root("bench") == mount / "bench"
    assert proc.call_count == 1 and proc.call_args.kwargs["timeout"] >= 30
    now = 60
    jobs.storage.trusted_job_root("bench")
    assert proc.call_count == 2
    device = 2
    proc.return_value = plistlib.dumps(dict(MountPoint=str(mount), VolumeUUID="other"))
    for _ in range(2):
        with pytest.raises(loc.LocationUnavailable) as error:
            jobs.storage.trusted_job_root("bench")
        assert error.value.code == "location_unavailable"
    assert proc.call_count == 3
    assert any(k[1] == "bench" for k in loc._jobs)
    assert jobs.control_plane.delete("bench")
    assert not any(k[1] == "bench" for k in loc._jobs)
    assert jobs.storage.trusted_job_root("bench") is None
    device = 3
    proc.return_value = plistlib.dumps({})
    with pytest.raises(loc.LocationUnavailable):
        loc.volume_identity(mount)
    proc.side_effect = TimeoutError()
    with pytest.raises(loc.LocationUnavailable):
        loc.volume_identity(mount)


@pytest.mark.parametrize("case", ["ok", "gate", "error", "track", "take"])
def test_stop_before_final_snapshot(api, registered, jobs, tmp_path, monkeypatch, case):
    from datetime import datetime, UTC
    from contextlib import nullcontext
    from app.camera import session_service as service
    from app.core import config
    from app.services import mock_analysis
    from app.camera.models import RecordingSession

    db, take, data = registered
    data.clear()
    data.update(session_id="s", session_dir=str(tmp_path))
    monkeypatch.setattr(source, "registry", lambda db_arg=None: nullcontext(db))
    monkeypatch.setattr(config, "get_settings", lambda: jobs.storage.settings.model_copy(update={"rally_context_enabled": case == "gate"}))
    monkeypatch.setattr(source.video_service, "register_recording", lambda **kw: "v")
    monkeypatch.setattr(jobs.storage, "settings", jobs.storage.settings.model_copy(update={"recordings_dir": tmp_path}))
    if case == "track":
        db.query.return_value.filter_by.return_value.__iter__.return_value = [SimpleNamespace(slot="cam_1", video_id="wrong")]
    if case == "take":
        take.source_session_id = "other"
    session = RecordingSession(
        session_id="s", camera_id="c", court_name="court", match_format="doubles",
        camera_angle="baseline", fps=30, resolution="HD", auto_analyze_after_stop=True,
        started_at=datetime.now(UTC), status="recording", capture_take_id="t", session_dir=str(tmp_path),
    )
    monkeypatch.setitem(service.SESSIONS, "s", session)
    recorder = MagicMock()
    svc = service.SessionService(storage=jobs.storage, recorder_factory=lambda: recorder)
    monkeypatch.setattr(svc, "_session_path", lambda _: tmp_path / "session.json")
    monkeypatch.setattr(svc, "_output_path", lambda *args: tmp_path / "metadata/recording_session.json")
    monkeypatch.setattr(svc, "_finalize_capture_take_on_stop", MagicMock())
    write = MagicMock()
    monkeypatch.setattr(service, "write_capture_metadata", write)
    svc._persist(session)
    create = mock_analysis.create_analysis_job
    def intercept(*args, **kwargs):
        recorder.stop.assert_called_once()
        assert service.SESSIONS["s"].video_id is None
        assert json.loads(svc._session_path("s").read_text())["status"] == "recording"
        if case == "error":
            raise RuntimeError("test")
        return create(*args, **kwargs)
    spy = MagicMock(side_effect=intercept)
    monkeypatch.setattr(mock_analysis, "create_analysis_job", spy)
    result = svc.stop_session("s")
    assert spy.call_count == int(case != "gate")
    assert result.status == "completed" and result.video_id == "v"
    assert json.loads(svc._session_path("s").read_text()) == result.model_dump(mode="json")
    write.assert_called_once()
    if case == "ok":
        job = jobs.get(result.auto_analysis_job_id)
        assert job.metadata.recording_session_id == "s"
        assert job.recordingSourceSnapshot.provenance == "verified_internal"
        assert job.recordingSourceSnapshot.declaredBy == "session_stop"
        assert job.trustedArtifactLocation.storageId == "take:t"
    else:
        assert result.auto_analysis_job_id is None and not jobs.list()


def test_no_http_trust(api, jobs, monkeypatch):
    import inspect
    from app.services.mock_analysis import create_analysis_job
    assert inspect.signature(create_analysis_job).parameters["trusted_source"].kind == inspect.Parameter.KEYWORD_ONLY
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setenv("PICKLEBALL_LOCAL_DOCS", "1")
    docs = TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)).get("/openapi.json")
    assert docs.status_code == 200
    schema = docs.text
    assert "trusted_source" not in schema and "TrustedRecordingSource" not in schema
    forged = dict(trusted=True, trusted_source={}, recordingSourceSnapshot={"kind": "recording"},
                  trustedArtifactLocation={}, sourceStatus="verified_recording", sourceAssetRef={"sourceId": "s"})
    payload = request(videoId="other", recording_session_id="s", useRallyContext=False, meta={"session_dir": "/private/fake"}).model_dump()
    payload.update(forged)
    payload["metadata"].update(forged)
    response = api.post("/api/analysis/jobs?trusted=true", headers={"trusted": "true"}, json=payload)
    assert response.status_code == 409 and not jobs.list()
    payload["videoId"] = "v"
    response = api.post("/api/analysis/jobs", json=payload)
    assert response.status_code == 200
    job = jobs.get(response.json()["id"])
    assert job.recordingSourceSnapshot.provenance == "verified_declared"
    assert job.trustedArtifactLocation.storageId == "take:t"


def test_slot_contract(api, jobs, registered):
    for slot, status in [(None, 200), ("cam_2", 200), ("cam_1", 409), ("bad", 422)]:
        body = request(videoId="v", recording_session_id="s", useRallyContext=False).model_dump(exclude_none=True)
        if slot:
            body["camera_slot"] = slot
        response = api.post("/api/analysis/jobs", json=body)
        assert response.status_code == status
        if status == 200:
            job = jobs.get(response.json()["id"])
            assert job.metadata.camera_slot == slot
            assert job.recordingSourceSnapshot.cameraSlot == "cam_2"
    take, data = registered[1:]
    take.session_dir = None
    data.clear()
    data.update(video_id="v")
    payload = request(videoId="v", recording_session_id="s", useRallyContext=False, requestNewVersion=True)
    response = api.post("/api/analysis/jobs", json=payload.model_dump())
    assert jobs.get(response.json()["id"]).recordingSourceSnapshot.cameraSlot is None


@pytest.mark.parametrize("change", ["videoId", "cameraId"])
def test_second_view_identity(registered, jobs, monkeypatch, change):
    from contextlib import nullcontext
    from app.services import multiview_coordinator as mc
    from test_multiview_orchestration import make_multiview_payload

    db, take, data = registered
    take.session_dir = None
    data.clear()
    data.update(registered_video_ids={"cam_1": "v1", "cam_2": "v2"},
                camera_slots={"cam_1": {"camera_id": "a"}, "cam_2": {"camera_id": "b"}})
    monkeypatch.setattr(source, "read_session", lambda _: ("sync_recording", data))
    monkeypatch.setattr(source, "registry", lambda: nullcontext(db))
    monkeypatch.setattr(mc, "preflight_multiview", lambda *a, **kw: mc.PreflightResult(ok=True, issues=[]))
    monkeypatch.setattr(mc, "_check_capture_take_dir", lambda _: str(jobs.storage.outputs_dir))
    payload = make_multiview_payload("t")
    a, b = payload.multiview.views
    a.cameraId, b.cameraId = "a", "b"
    with pytest.raises(AnalysisRuntimeError):
        source.verify_parent(payload.model_copy(update={"camera_slot": "cam_2"}), a)
    with pytest.raises(AnalysisRuntimeError):
        source.verify_parent(payload, b)
    coord = mc.MultiViewAnalysisCoordinator(jobs, jobs.storage)
    parent = coord.create_multiview_job(payload)
    assert parent.recordingSourceSnapshot.viewBindings == (("v1", "cam_1", "a"), ("v2", "cam_2", "b"))
    assert coord.create_multiview_job(payload).id == parent.id
    assert source.child_source(parent, b).videoId == "v2"
    setattr(b, change, "changed")
    with pytest.raises(AnalysisRuntimeError):
        source.child_source(parent, b)
    with pytest.raises(AnalysisRuntimeError):
        source.verify_parent(payload, a)
    data["registered_video_ids"]["cam_2"] = b.videoId
    data["camera_slots"]["cam_2"]["camera_id"] = b.cameraId
    # 强制同签名候选，确保计算签名差异不会掩盖业务身份错误。
    monkeypatch.setattr(jobs, "find_all_by_signature", lambda *_: [parent])
    second = coord.create_multiview_job(payload)
    assert second.id != parent.id and second.previousJobId is None
    assert (b.videoId, "cam_2", b.cameraId) in second.recordingSourceSnapshot.viewBindings


def test_bound_camera_and_scene(registered):
    from app.analysis_runtime.web_sources import verified_metadata
    from app.services.multiview_coordinator import validate_scene_view_provenance
    db, take, data = registered
    take.session_dir = None
    data.update(registered_video_ids={"cam_1": "a", "cam_2": "b"},
                camera_slots={"cam_1": {"camera_id": "A"}, "cam_2": {"camera_id": "B"}})
    views = [SimpleNamespace(video_id=v, view_id=k, camera_id=v.upper(), image_width=None, image_height=None)
             for k, v in data["registered_video_ids"].items()]
    meta = request(meta={"capture_take_id": "t"}).metadata
    binding = SimpleNamespace(take_id="t")
    assert verified_metadata(meta, views, binding, db=db).recording_session_id == "s"
    scene = SimpleNamespace(capture_take_id="t", status="ready", views=views)
    inputs = [SimpleNamespace(videoId=v.video_id, cameraId=v.camera_id, viewId=v.view_id) for v in views]
    assert not validate_scene_view_provenance(scene, "t", inputs)
    views[1].camera_id = "A"
    assert validate_scene_view_provenance(scene, "t", inputs)
    with pytest.raises(AnalysisRuntimeError):
        verified_metadata(meta, views, binding, db=db)


def test_windows_volume_identity(jobs, monkeypatch):
    from app.services import job_artifact_location as loc

    monkeypatch.setattr(loc, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(loc, "_volumes", {})
    monkeypatch.setattr(Path, "is_mount", lambda p: pytest.fail("WindowsPath.is_mount"))
    now = 0
    monkeypatch.setattr(loc, "time", SimpleNamespace(monotonic=lambda: now))
    guid = "\\\\?\\Volume{12345678-abcd-1234-5678-123456789abc}\\"
    mount = "D:\\data\\"
    calls = []

    def query(function, value):
        calls.append(function)
        if function == "GetVolumePathNameW":
            return mount
        assert function == "GetVolumeNameForVolumeMountPointW" and value == mount
        return guid

    monkeypatch.setattr(loc, "_windows_volume_query", query)
    jobs.create_job(request(videoId="v"), job_id="win", source=source.snapshot_for(None, "v"))
    assert jobs.control_plane.get("win")["trustedArtifactLocation"]["volumeId"] == "guid:" + guid
    assert jobs.storage.trusted_job_root("win") == jobs.storage.outputs_dir.resolve() / "win"
    assert calls.count("GetVolumePathNameW") >= 2
    assert calls.count("GetVolumeNameForVolumeMountPointW") == 1
    now = 60
    guid = guid.replace("abcd", "aaaa")
    with pytest.raises(loc.LocationUnavailable):
        jobs.storage.trusted_job_root("win")
    assert calls.count("GetVolumeNameForVolumeMountPointW") == 2
    for name in ("job:stream", "NUL", "job.", "job "):
        with pytest.raises(loc.LocationUnavailable):
            loc.namespace(jobs.storage, name, source.snapshot_for(None, "v"))
        with pytest.raises(AnalysisRuntimeError):
            source.read_session(name)


@pytest.mark.parametrize("reply", [OSError(), "", "D:\\", "not-a-guid"])
def test_windows_missing_guid(tmp_path, monkeypatch, reply):
    from app.services import job_artifact_location as loc

    monkeypatch.setattr(loc, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(loc, "_volumes", {})
    monkeypatch.setattr(Path, "is_mount", lambda p: pytest.fail("WindowsPath.is_mount"))
    monkeypatch.setattr(loc, "_windows_volume_query", MagicMock(side_effect=["D:\\", reply]))
    with pytest.raises(loc.LocationUnavailable) as error:
        loc.volume_identity(tmp_path)
    assert error.value.code == "location_unavailable"
    assert not loc._volumes


def test_windows_kernel_calls(monkeypatch, tmp_path):
    from app.services import job_artifact_location as loc

    kernel = MagicMock()
    monkeypatch.setattr(loc.ctypes, "WinDLL", MagicMock(return_value=kernel), raising=False)
    monkeypatch.setattr(loc, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(loc, "_volumes", {})
    monkeypatch.setattr(Path, "is_mount", lambda p: pytest.fail("WindowsPath.is_mount"))
    mount = "C:\\"
    guid = "\\\\?\\Volume{01234567-89ab-cdef-0123-456789abcdef}\\"

    def write_root(value, output, size):
        assert value == str(tmp_path) and len(output) == size
        output.value = mount
        return True

    def write_guid(value, output, size):
        assert value == mount and size > len(guid)
        output.value = guid
        return True

    kernel.GetVolumePathNameW.side_effect = write_root
    kernel.GetVolumeNameForVolumeMountPointW.side_effect = write_guid
    assert loc.volume_identity(tmp_path) == "guid:" + guid
    kernel.GetVolumePathNameW.side_effect = None
    kernel.GetVolumePathNameW.return_value = False
    with pytest.raises(loc.LocationUnavailable):
        loc.volume_identity(tmp_path)
