"""E2a：真实 HTTP 路由、临时 SQLite 和合成登记。"""
import json
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.api import routes_analysis
from app.main import app
from app.services import mock_analysis, recording_source_service as lineage
from app.services.video_service import VIDEOS
from test_modular_analysis_runtime import runtime, metadata, module_jobs, request  # noqa: F401


@pytest.fixture
def web(runtime, isolated_settings, isolated_database, monkeypatch):
    jobs = module_jobs(runtime, isolated_settings)
    storage = jobs.storage
    monkeypatch.setattr(mock_analysis, "_JOB_STORE", jobs)
    monkeypatch.setattr(mock_analysis, "_WORKER", MagicMock())
    monkeypatch.setattr(mock_analysis, "_STORAGE", storage)
    monkeypatch.setattr(mock_analysis, "JOBS", {})
    monkeypatch.setattr(mock_analysis, "REPORTS", {})
    monkeypatch.setattr(routes_analysis, "_STORAGE", storage)
    monkeypatch.setattr(lineage, "get_settings", lambda: isolated_settings)
    monkeypatch.setattr(lineage.video_service, "storage", storage)
    store, _, _, source = runtime
    for key in ("upload-a", "upload-b", "recorded"):
        monkeypatch.setitem(VIDEOS, key, None)
        storage.write_json(storage.video_metadata_path(key), dict(
            id=key, path=source.media_path, original_filename="synthetic", size_bytes=1,
            uploaded_at="2026-01-01T00:00:00Z", source="recording" if key == "recorded" else "upload",
        ))
        store.register_source(source.model_copy(update={"source_id": key, "video_id": key}))
    sessions = isolated_settings.resolved_recordings_dir / "sessions"
    sessions.mkdir()
    for sid in ("one", "two"):
        (sessions / f"{sid}.json").write_text(json.dumps(dict(
            session_id=sid, video_id="recorded", session_dir=str(sessions.parent),
        )))
    return TestClient(app), jobs, sessions


URL = "/api/analysis/jobs"
PRIVATE = ("AnalysisJobRecord", "recordingSourceSnapshot", "trustedArtifactLocation", "declaredBy",
           "sourceFingerprint", "rootDigest", "volumeId", "session_dir", "/private/", "/Volumes/", "/secret/")


def checked(response):
    assert response.status_code == 200, response.text
    for key in PRIVATE:
        assert key not in response.text
    return response.json()


def submit(client, video, sid=None, *, modular=False, new=False):
    fields = metadata().model_dump()
    fields.update(recording_session_id=sid, session_dir="/private/spoof",
                  sourceAssetRef={"kind": "upload", "sourceId": "wrong"}, trusted=True,
                  recordingSourceSnapshot={"declaredBy": "fake"}, trustedArtifactLocation={})
    body = dict(metadata=fields, sourceStatus="unknown", requestNewVersion=new, useRallyContext=False)
    if modular:
        body.update(analysisEngine="modular_v1", modularRequest=request(source_ids=[video]).model_dump(mode="json"))
    else:
        body.update(videoId=video, recording_session_id=sid)
    return checked(client.post(URL, json=body))


@pytest.mark.parametrize("modular", [False, True])
def test_public_roundtrip(web, modular):
    client, jobs, sessions = web
    first = submit(client, "recorded", "one", modular=modular)
    assert first["sourceStatus"] == "verified_recording"
    assert first["sourceAssetRef"] == {"kind": "recording", "sourceId": "one"}
    assert first["recordingSessionId"] == "one"
    assert submit(client, "recorded", "one", modular=modular)["id"] == first["id"]
    other = submit(client, "recorded", "two", modular=modular)
    assert other["id"] != first["id"] and other["previousJobId"] is None
    version = submit(client, "recorded", "one", modular=modular, new=True)
    assert version["previousJobId"] == first["id"]
    path = URL + "/" + first["id"]
    saved = jobs.control_plane.get(first["id"])
    assert saved["recordingSourceSnapshot"]["sessionId"] == "one"
    assert saved["trustedArtifactLocation"]["storageId"] == "session:recording:one"
    for suffix in ("", "/result"):
        assert checked(client.get(path + suffix))["sourceAssetRef"] == first["sourceAssetRef"]
    if modular:
        assert checked(client.get(path + "/manifest"))["job_id"] == first["id"]
        jobs.update(first["id"], status="failed", canonicalStatus="failed")
        assert checked(client.post(path + "/resume"))["sourceStatus"] == "verified_recording"
    assert checked(client.post(path + "/cancel"))["sourceAssetRef"] == first["sourceAssetRef"]
    a, b = [submit(client, key, modular=modular) for key in ("upload-a", "upload-b")]
    assert a["id"] != b["id"]
    if modular:
        assert a["planHash"] == b["planHash"]
    for job in (a, b):
        assert job["sourceStatus"] == "upload" and job["recordingSessionId"] is None
        assert job["sourceAssetRef"] == {"kind": "upload", "sourceId": job["videoId"]}
    assert {j["id"] for j in checked(client.get(URL + "?recording_session_id=one"))} == {first["id"], version["id"]}
    (sessions / "one.json").write_text(json.dumps(dict(session_id="one", video_id="different")))
    assert checked(client.get(path))["sourceAssetRef"] is None
    assert not checked(client.get(URL + "?recording_session_id=one"))


def test_conflict_direct_result_report(web):
    client, jobs, sessions = web
    original = submit(client, "recorded", "one")
    data = jobs.control_plane.get(original["id"])
    for field in ("recordingSourceSnapshot", "trustedArtifactLocation"):
        del data[field]
    data.update(id="job-old", status="completed", canonicalStatus="succeeded", recordingSessionId="two")
    jobs.control_plane.upsert(data)
    old = jobs.get("job-old")
    before = jobs.control_plane.get(old.id)
    report = mock_analysis.build_demo_report(old, old.metadata, "report", old.createdAt)
    jobs.storage.write_json(jobs.storage.report_json_path(old.id), report.model_dump(mode="json"))
    jobs.storage.write_json(jobs.storage.output_json_path(old.id), dict(
        job_id=old.id, status="completed", generated_at=old.createdAt, stages=[], message="/secret/fixture",
        metrics=dict(distances=[], speeds=[], kitchen_dwell=[], doubles_spacing=[], heatmap=dict(rows=1, cols=1, cells=[])),
        artifacts=dict(result_json_path="/private/result"), analysis_window={"nested": [dict(
            recordingSourceSnapshot={"declaredBy": "x"}, trustedArtifactLocation={"volumeId": "y"})]},
    ))
    path = URL + "/" + old.id
    for sid in ("one", "two"):
        assert old.id not in [j["id"] for j in checked(client.get(URL + "?recording_session_id=" + sid))]
    for item in [checked(client.get(path)), next(j for j in checked(client.get(URL)) if j["id"] == old.id)]:
        assert item["sourceStatus"] == "unknown"
        assert item["recordingSessionId"] is item["sourceAssetRef"] is item["metadata"]["recording_session_id"] is None
    assert checked(client.get(path + "/result"))["job_id"] == old.id
    assert checked(client.get(path + "/report"))["metadata"]["recording_session_id"] is None
    assert jobs.control_plane.get(old.id) == before
    data.update(id="job-historical", recordingSessionId="one")
    jobs.control_plane.upsert(data)
    assert checked(client.get(URL + "/job-historical"))["sourceAssetRef"] == original["sourceAssetRef"]
    (sessions / "one.json").write_text("{")
    assert checked(client.get(URL + "/job-historical"))["sourceStatus"] == "unknown"


def test_public_schema(web, monkeypatch):
    monkeypatch.setenv("PICKLEBALL_LOCAL_DOCS", "1")
    client = TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000))
    response = client.get("/openapi.json")
    assert response.status_code == 200
    spec = response.json()
    schemas = spec["components"]["schemas"]
    for key in PRIVATE[:7]:
        assert key not in json.dumps(spec)
    assert "session_dir" not in schemas["PublicMetadata"]["properties"]
    assert "sourceStatus" not in schemas["AnalysisJobCreate"]["properties"]
    assert "sourceAssetRef" in schemas["PublicJob"]["properties"]
    for key in ("TrustedRecordingSource", "trusted_source", "TrustedArtifactLocation", "RecordingSourceSnapshot"):
        assert key not in json.dumps(spec)
    for model in ("PublicStage", "PublicPipelineStage", "PublicArtifacts", "PublicArtifactManifest", "PublicNode"):
        assert not set(schemas[model]["properties"]).intersection({
            "internalMessage", "internal_message", "result_json_path", "storage_id", "relative_key", "diagnostics",
        })
    for suffix, method, name in (
        ("", "get", "PublicJob"), ("", "post", "PublicJob"), ("/{job_id}", "get", "PublicJob"),
        ("/{job_id}/resume", "post", "PublicJob"), ("/{job_id}/cancel", "post", "PublicJob"),
        ("/{job_id}/manifest", "get", "PublicManifest"), ("/{job_id}/report", "get", "PublicReport"),
        ("/{job_id}/result", "get", "PublicResult"),
    ):
        response_schema = spec["paths"][URL + suffix][method]["responses"]["200"]
        assert name in json.dumps(response_schema)


def test_module_preview_upload_versions(web):
    client, jobs, _ = web
    first = submit(client, "upload-a", modular=True)
    before = jobs.control_plane.get(first["id"])

    def create(new):
        spec = request(source_ids=["upload-b"], new_version=new).model_dump(mode="json")
        plan = checked(client.post("/api/analysis/plans/preview", json=spec))
        assert plan["plan_hash"] == first["planHash"]
        return checked(client.post(URL, json=dict(
            analysisEngine="modular_v1", modularRequest=spec, metadata=metadata().model_dump(),
            expectedPlanHash=plan["plan_hash"],
        )))

    second = create(True)
    assert second["previousJobId"] is None and second["id"] != first["id"]
    assert create(False)["id"] == second["id"]
    assert create(True)["previousJobId"] == second["id"]
    assert jobs.control_plane.get(first["id"]) == before
    assert {job["id"] for job in checked(client.get(URL))
            if job["sourceAssetRef"] == first["sourceAssetRef"]} == {first["id"]}


def test_ambiguous_session_and_offline_media(web, monkeypatch):
    client, jobs, sessions = web
    job = submit(client, "recorded", "one")
    upload = submit(client, "upload-a")
    sync = sessions.parent.parent / "sync-recordings" / "sessions"
    sync.mkdir(parents=True, exist_ok=True)
    (sync / "one.json").write_text((sessions / "one.json").read_text())
    assert not checked(client.get(URL + "?recording_session_id=one"))
    assert checked(client.get(URL + "/" + job["id"]))["sourceAssetRef"] is None
    monkeypatch.setattr(lineage.video_service, "get_available_video", lambda _: None)
    assert checked(client.get(URL + "/" + upload["id"]))["sourceAssetRef"] is None
    assert jobs.get(upload["id"]).recordingSourceSnapshot.kind == "upload"


@pytest.mark.parametrize("modular", [False, True])
def test_forged_lineage_and_validation_errors(web, modular):
    client, jobs, _ = web
    fake = dict(sourceStatus="verified_recording", sourceAssetRef={"kind": "recording", "sourceId": "one"},
                recordingSourceSnapshot={"declaredBy": "session_stop"}, trustedArtifactLocation={"volumeId": "fake"})
    fields = dict(metadata().model_dump(), **fake, session_dir="/secret/spoof", recording_session_id="one")
    body = dict(fake, metadata=fields, videoId="upload-a", useRallyContext=False)
    if modular:
        body.update(analysisEngine="modular_v1", modularRequest=request(source_ids=["upload-a"]).model_dump(mode="json"))
    error = client.post(URL, json=body)
    assert error.status_code == 409 and error.json()["code"] == "source_ownership_mismatch"
    invalid = client.post(URL, json={**body, "metadata": fake})
    assert invalid.status_code == 422 and invalid.json()["detail"]
    for response in (error, invalid):
        assert all(key not in response.text for key in PRIVATE)
    assert not jobs.list()
    fields.pop("recording_session_id")
    actual = checked(client.post(URL, json=body))
    assert actual["sourceAssetRef"] == {"kind": "upload", "sourceId": "upload-a"}
    assert jobs.get(actual["id"]).recordingSourceSnapshot.provenance == "none"


def test_poll_trace_and_artifacts(web, monkeypatch, tmp_path):
    client, jobs, _ = web
    job = submit(client, "upload-a")
    key = job["id"]
    path = URL + "/" + key
    secret = dict(recording_source_snapshot={"declaredBy": "hidden"}, trustedArtifactLocation={},
                  detail=[r"\\host\share\secret-file", "D:/secret-file", r"C:\secret-file", "/secret-file"],
                  log='{"recordingSourceSnapshot":{"fingerprint":"secret-file"}}')
    data = jobs.control_plane.get(key)
    data.update(progress=42, stages=[dict(id="queue", label="阶段", detail="公开说明", status="active",
                                          internalMessage="secret-file", counters=secret)])
    jobs.control_plane.upsert(data)
    for suffix in ("", "/result"):
        result = checked(client.get(path + suffix))
        assert result["progress"] == 42 and "secret-file" not in json.dumps(result)
    trace = jobs.storage.resolve_run_trace_path(key)
    trace.parent.mkdir(exist_ok=True, parents=True)
    trace.write_text(json.dumps({"event": "started", **secret}) + "\n")
    assert checked(client.get(path + "/run-trace"))["events"][0]["event"] == "started"
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "backend.log").write_text(key + " " + secret["log"] + "\n")
    monkeypatch.setenv("PICKLEBALL_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("PICKLEBALL_ANALYSIS_JOB_LOGS_ENABLED", "1")
    assert "secret-file" not in json.dumps(checked(client.get(path + "/logs")))
    jobs.storage.detections_jsonl_path(key).write_text(json.dumps(dict(secret, frame_index=3)) + "\n")
    detections = checked(client.get(path + "/artifacts/detections"))
    assert detections["frame_index"] == 3 and "secret-file" not in json.dumps(detections)


def test_public_parent_rechecks_both_views(web, monkeypatch):
    client, jobs, sessions = web
    sync = sessions.parent.parent / "sync-recordings" / "sessions"
    sync.mkdir(parents=True, exist_ok=True)
    second = lineage.video_service.get_video("recorded").model_copy(update={"id": "second"})
    monkeypatch.setitem(VIDEOS, "second", second)
    data = dict(session_id="dual", registered_video_ids={"cam_1": "recorded", "cam_2": "second"},
                camera_slots={"cam_1": {"camera_id": "a"}, "cam_2": {"camera_id": "b"}})
    path = sync / "dual.json"
    path.write_text(json.dumps(data))
    template = submit(client, "recorded", "one")
    payload = jobs.control_plane.get(template["id"])
    for key in ("trustedArtifactLocation", "recordingSourceSnapshot"):
        del payload[key]
    payload["metadata"]["recording_session_id"] = "dual"
    payload.update(id="parent", recordingSessionId="dual", analysisKind="multiview", referenceViewId="cam_1",
                   multiviewViews=[dict(videoId="recorded", viewId="cam_1", cameraId="a"),
                                   dict(videoId="second", viewId="cam_2", cameraId="b")])
    jobs.control_plane.upsert(payload)
    child = dict(payload, id="child", visibility="internal", parentJobId="parent",
                 analysisKind="single_view", cameraSlot="cam_1")
    jobs.control_plane.upsert(child)
    query = URL + "?recording_session_id=dual"
    parent, = checked(client.get(query))
    assert parent["id"] == "parent" and parent["sourceAssetRef"] == {"kind": "sync_recording", "sourceId": "dual"}
    assert {job["id"] for job in checked(client.get(query + "&include_internal=true"))} == {"parent", "child"}
    snapshot = lineage.resolve_job_source(jobs.get("parent"))
    jobs.control_plane.upsert(dict(payload, recordingSourceSnapshot=snapshot.model_dump(mode="json")))
    assert checked(client.get(query))[0]["id"] == "parent"
    data["camera_slots"]["cam_2"]["camera_id"] = "replacement"
    path.write_text(json.dumps(data))
    assert checked(client.get(query)) == []
    assert checked(client.get(URL + "/parent"))["sourceAssetRef"] is None


def test_cli_without_video_has_no_asset(web):
    from app.analysis_runtime.service import submit as submit_module

    client, jobs, _ = web
    job = submit_module(jobs, request(), metadata())
    result = checked(client.get(URL + "/" + job.id))
    assert result["sourceStatus"] == "upload"
    assert result["sourceAssetRef"] is result["recordingSessionId"] is None
