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


def test_public_parent_with_only_joint_view_inputs(web, monkeypatch):
    """August joint runs declared their views only in jointViewInputs."""
    client, jobs, sessions = web
    sync = sessions.parent.parent / "sync-recordings" / "sessions"
    sync.mkdir(parents=True, exist_ok=True)
    second = lineage.video_service.get_video("recorded").model_copy(update={"id": "second"})
    monkeypatch.setitem(VIDEOS, "second", second)
    data = dict(session_id="dual", registered_video_ids={"cam_1": "recorded", "cam_2": "second"},
                camera_slots={"cam_1": {"camera_id": "a"}, "cam_2": {"camera_id": "b"}})
    (sync / "dual.json").write_text(json.dumps(data))
    template = submit(client, "recorded", "one")
    payload = jobs.control_plane.get(template["id"])
    for key in ("trustedArtifactLocation", "recordingSourceSnapshot"):
        del payload[key]
    payload["metadata"]["recording_session_id"] = "dual"
    inputs = [dict(cameraSlot="cam_1", cameraId="a", videoId="recorded", calibrationId="c1"),
              dict(cameraSlot="cam_2", cameraId="b", videoId="second", calibrationId="c2")]
    payload.update(id="parent", recordingSessionId=None, analysisKind="multiview", referenceViewId="cam_1",
                   multiviewViews=[], jointViewInputs=inputs)
    jobs.control_plane.upsert(payload)
    query = URL + "?recording_session_id=dual"
    parent, = checked(client.get(query))
    assert parent["sourceStatus"] == "verified_recording"
    assert parent["sourceAssetRef"] == {"kind": "sync_recording", "sourceId": "dual"}
    assert "recordingSourceSnapshot" not in jobs.control_plane.get("parent")
    # 结果页靠这份清单显示 A/B 切换按钮；相机绑定等内部字段不得随之公开。
    for job in (parent, checked(client.get(URL + "/parent"))):
        assert [(v["cameraSlot"], v["videoId"], v["calibrationId"]) for v in job["jointViewInputs"]] == [
            ("cam_1", "recorded", "c1"), ("cam_2", "second", "c2")]
        assert all("cameraId" not in v for v in job["jointViewInputs"])

    wrong = [dict(inputs[0]), dict(inputs[1], cameraId="replacement")]
    jobs.control_plane.upsert(dict(payload, jointViewInputs=wrong))
    assert checked(client.get(query)) == []
    assert checked(client.get(URL + "/parent"))["sourceStatus"] == "unknown"
    jobs.control_plane.upsert(dict(payload, jointViewInputs=inputs[:1]))
    assert checked(client.get(query)) == []


def test_cli_without_video_has_no_asset(web):
    from app.analysis_runtime.service import submit as submit_module

    client, jobs, _ = web
    job = submit_module(jobs, request(), metadata())
    result = checked(client.get(URL + "/" + job.id))
    assert result["sourceStatus"] == "upload"
    assert result["sourceAssetRef"] is result["recordingSessionId"] is None


def test_artifact_provenance_and_range(web):
    from app.services.ball_playback_artifact import playback_path
    from app.services.overlay_playback import publish_overlay_playback

    client, jobs, _ = web
    key = submit(client, "upload-a")["id"]
    storage = jobs.storage
    url = f"{URL}/{key}/artifacts/"
    samples = [{"provenance": kind} for kind in ("detected", "interpolated", "predicted")]
    ball = {"segments": [{"samples": samples}]}
    source = storage.reconstructed_ball_trajectory_json_path(key)
    storage.write_json(source, {**ball, "diagnostics": {"candidate_filtering": [1]}})
    assert client.get(url + "reconstructed-ball-trajectory").json() == {**ball, "diagnostics": {}}
    storage.write_json(playback_path(source), ball)
    frame = {"timestamp_seconds": 1, "players": [{"provenance": "offline_refinement"}]}
    overlay = {"job_id": key, "frames": [frame], "views": {"cam_1": {"frames": [frame]}}}
    evidence = {"provenance": {"declaredBy": "algorithm", "viewBindings": ["cam_1"]},
                "reason": "missing_view_bindings", "detail": "session_dir unavailable"}
    for name, path, payload in (
        ("reconstructed-ball-trajectory", playback_path(source), ball),
        ("fused-player-overlay", storage.fused_player_overlay_json_path(key), overlay),
        ("shot-rally-events", storage.shot_rally_events_json_path(key), {"shots": [evidence], "rallies": [evidence]}),
        ("kitchen-arrival", storage.kitchen_arrival_json_path(key), {"arrivals": [evidence]}),
        ("metric-snapshot", storage.metric_snapshot_json_path(key), {"metrics": [evidence]}),
        ("normalized-metrics", storage.normalized_metrics_json_path(key), {"metrics": [evidence]}),
        ("performance-insights", storage.performance_insights_json_path(key), {"insights": [evidence]}),
    ):
        storage.write_json(path, payload)
        raw = path.read_bytes()
        response = client.get(url + name)
        assert response.content == raw and response.json() == payload
        part = client.get(url + name, headers={"Range": "bytes=0-9"})
        assert part.status_code == 206 and part.content == raw[:10]
        storage.write_json(path, {**payload, "internal_message": "hidden", "location": "/secret/file"})
        assert client.get(url + name).json() == {**payload, "location": "<path>"}
    path = storage.fused_player_overlay_json_path(key)
    storage.write_json(path, overlay)
    publish_overlay_playback(path, overlay, artifact_name="fused-player-overlay")
    shard = client.get(url + "fused-player-overlay?chunk=0&view_id=cam_1")
    assert shard.json()["frames"] == [frame]


def test_artifact_preflight_never_bypasses_redaction(web):
    client, jobs, _ = web
    key = submit(client, "upload-a")["id"]
    url = f"{URL}/{key}/artifacts/"
    path = jobs.storage.metric_snapshot_json_path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [b'{"provenance": "predicted", "reason": "missing_view_bindings"}']
    for value in ("/secret/a b", "file:///secret/a", "FILE://host/secret", "D:/secret",
                  r"C:\secret", r"\\host\share\secret", "//host/share/secret"):
        lines.append(json.dumps({"source": value}).encode())
    lines.extend([br'{"source":"\/secret\/a"}', br'{"source":"\u002fsecret"}',
                  br'{"m\u0065dia_path":"secret"}', br'{"\u002fsecret":"x"}'])
    for field in ("media_path", "sidecarPath", "timing_path", "session_dir", "storage_root",
                  "root_path", "internal_message", "MEDIA__PATH"):
        lines.append(json.dumps({field: "secret"}).encode())
    for line in lines[1:]:
        path.write_bytes(line)
        response = client.get(url + "metric-snapshot", headers={"Range": "bytes=0-"})
        assert response.status_code == 200 and b"secret" not in response.content, line
        assert response.json() in ({}, {"source": "<path>"}, {"<path>": "x"})
    path = jobs.storage.detections_jsonl_path(key)
    path.write_bytes(lines[0])
    partial = client.get(url + "detections", headers={"Range": "bytes=0-9"})
    assert partial.status_code == 206 and partial.content == lines[0][:10]
    path.write_bytes(b"\n".join(lines))
    detections = client.get(url + "detections")
    assert detections.status_code == 200 and b"secret" not in detections.content
    assert detections.content.splitlines()[0] == lines[0]
    assert len(detections.content.splitlines()) == len(lines)


def test_result_envelope_redacts_nested_paths(web):
    client, jobs, _ = web
    job = submit(client, "upload-a")
    key = job["id"]
    jobs.update(key, status="completed", canonicalStatus="succeeded")
    jobs.storage.write_json(jobs.storage.output_json_path(key), dict(
        job_id=key, status="completed", generated_at=job["createdAt"], stages=[], message="file:///secret/result",
        metrics=dict(distances=[], speeds=[], kitchen_dwell=[], doubles_spacing=[], heatmap=dict(rows=1, cols=1, cells=[])),
        artifacts=dict(result_json_path="/secret/result", structured_visualization_data_path="/secret/data.json"),
        analysis_window=dict(media_path="secret", internal_message="secret", sidecar_path="secret",
                             nested=[r"\\host\share\secret", "C:/secret", "/secret/result"],
                             recordingSourceSnapshot={"provenance": "secret"}, trustedArtifactLocation={}),
    ))
    result = checked(client.get(f"{URL}/{key}/result"))
    assert result["analysis_window"] == {"nested": ["<path>"] * 3}
    # 只告诉网页可视化存在及读取地址，不公开磁盘路径。
    assert result["artifacts"]["structured_visualization_data_url"] == f"/api/analysis/jobs/{key}/visualization-data"
    assert "secret" not in json.dumps(result)


def test_spaced_slash_in_text_is_not_a_path():
    from app.api.analysis_projection import public_artifact, public_json

    # 双摄任务的阶段说明与产物说明里，“ / ”是正文分隔符，不是路径。
    for text in ("双视频 / 双标定 / 同步信息检查通过", "overlay context（view geometry / F1 evidence）"):
        assert public_json({"detail": text}) == {"detail": text}
        assert public_artifact({"detail": text}) == {"detail": text}
    assert public_artifact({"detail": "a / b /secret/x y"}) == {"detail": "a / b <path>"}


def test_report_routes_are_not_host_paths():
    from app.api.analysis_projection import public_json

    for path in ("/reports/performance", "/reports/movement", "/reports/diagnosis"):
        assert public_json({"path": path}) == {"path": path}
    for path in ("/reports/secret", "/reports/performance/secret", "/reports/performance.json", "/reports/movement x"):
        assert public_json({"path": path}) == {"path": "<path>"}


def test_legacy_upload_is_owned_only_with_registry_proof(web):
    client, jobs, _ = web
    payload = jobs.control_plane.get(submit(client, "upload-a")["id"])
    for key in ("trustedArtifactLocation", "recordingSourceSnapshot"):
        del payload[key]
    payload.update(id="legacy")
    payload["metadata"]["session_dir"] = None  # submit() 故意伪造的路径
    jobs.control_plane.upsert(payload)
    before = jobs.control_plane.get("legacy")
    job = checked(client.get(URL + "/legacy"))
    assert job["sourceStatus"] == "upload"
    assert job["sourceAssetRef"] == {"kind": "upload", "sourceId": "upload-a"}
    assert job["recordingSessionId"] is None
    assert jobs.control_plane.get("legacy") == before  # 不回填历史记录
    assert lineage.resolve_job_source(jobs.get("legacy")) is None  # 不参与复用判断

    def status(**changes):
        meta = changes.pop("metadata", {})
        jobs.control_plane.upsert(dict(payload, **changes, metadata=dict(payload["metadata"], **meta)))
        result = checked(client.get(URL + "/legacy"))
        assert result["sourceStatus"] != "unknown" or result["sourceAssetRef"] is None
        return result["sourceStatus"]

    # 录制视频、未登记视频，或带有任何录制、机位声明的任务仍为未知。
    assert status(videoId="recorded", metadata={"videoId": "recorded"}) == "unknown"
    assert status(videoId="missing", metadata={"videoId": "missing"}) == "unknown"
    assert status(cameraSlot="cam_1") == "unknown"
    assert status(metadata={"capture_take_id": "ct_x"}) == "unknown"
    assert status(metadata={"camera_id": "174"}) == "unknown"
    assert status(metadata={"session_dir": "/private/spoof"}) == "unknown"
    assert status(metadata={"videoId": "upload-b"}) == "unknown"
