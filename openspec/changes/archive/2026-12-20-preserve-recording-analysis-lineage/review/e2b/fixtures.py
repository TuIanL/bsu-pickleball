"""Seed a fresh local root. No lifespan, worker, camera or network listener."""
import argparse
from datetime import UTC, datetime, timedelta
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

REPO = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(REPO / "backend"))


def configure(root, worker=False):
    for key in list(os.environ):
        if key.startswith(("PICKLEBALL_", "VITE_")):
            del os.environ[key]
    data = root / "data"
    paths = dict(DATA_DIR=data, DATABASE_PATH=data / "app.sqlite3",
                 ANALYSIS_CONTROL_DATABASE_PATH=data / "analysis_control.sqlite3",
                 RUNTIME_DIR=root / "runtime", MODEL_DIR=root / "models",
                 MATCH_STATE_SEGMENTATION_PACKAGE_DIR=root / "models/match_state")
    for key in ("uploads", "outputs", "calibrations", "recordings", "cameras", "tmp",
                "modular_artifacts", "match_state_candidate", "static_test_frames"):
        paths[key.upper() + "_DIR"] = data / key
    os.environ.update({"PICKLEBALL_" + k: str(v) for k, v in paths.items()})
    # False invokes run_one synchronously on submit. External without a consumer is queue-only.
    os.environ.update(PICKLEBALL_ENABLE_MODEL_INFERENCE="false", PICKLEBALL_ENABLE_POSE_INFERENCE="false",
                      PICKLEBALL_VIDAT_DIR=str(root / "vidat"), PICKLEBALL_ENABLE_JOB_WORKER="true", PICKLEBALL_AUTH_DISABLED="false",
                      PICKLEBALL_ANALYSIS_WORKER_MODE="embedded" if worker else "external",
                      PICKLEBALL_RALLY_CONTEXT_ENABLED="false", PICKLEBALL_API_TOKEN=secrets.token_hex(32))


def seed(root):
    from app.camera.models import RecordingSession
    from app.camera.session_service import session_service
    from app.database import init_db, get_session_factory
    from app.models.capture_take import CaptureTake
    from app.models.capture_track import CaptureTrack
    from app.models.field_session import FieldSession
    from app.schemas.analysis import AnalysisJobCreate
    from app.services import mock_analysis as service
    from app.services.recording_source_service import verify_single, snapshot_for
    from app.services.video_service import video_service

    init_db()
    jobs = service._JOB_STORE
    storage = jobs.storage
    for x in ("a", "b"):
        sid, vid, tid = "session-" + x, "video-" + x, "take-" + x
        folder = root / "captures" / tid
        media = folder / "media" / (sid + ".mp4")
        media.parent.mkdir(parents=True)
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                        "testsrc2=size=640x360:rate=30:duration=4", "-vf",
                        "drawbox=x=200:y=30:w=240:h=300:color=blue:t=fill,"
                        "drawbox=x=200:y=30:w=240:h=300:color=white:t=4,"
                        "drawbox=x=200:y=178:w=240:h=4:color=white:t=fill",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(media)], check=True)
        video_service.register_recording(media, media.name, media.stat().st_size, video_id=vid)
        end = datetime.now(UTC)
        session = RecordingSession(session_id=sid, video_id=vid, capture_take_id=tid, camera_id="synthetic",
                                   court_name="E2b " + x.upper(), display_title="E2b " + x.upper(),
                                   match_format="doubles", camera_angle="baseline", fps=30, resolution="640x360",
                                   auto_analyze_after_stop=False, status="completed", video_path=str(media),
                                   started_at=end - timedelta(seconds=4), stopped_at=end, duration_sec=4,
                                   field_session_id="field-" + x, storage_root=str(root), session_dir=str(folder))
        with get_session_factory()() as db:
            db.add(FieldSession(id=session.field_session_id, title=session.court_name, capture_mode="match",
                                match_format="doubles", status="completed"))
            db.flush()
            db.add(CaptureTake(id=tid, field_session_id=session.field_session_id, capture_mode="single",
                               source_session_type="recording", source_session_id=sid, status="completed",
                               storage_root=str(root), session_dir=str(folder), duration_ms=4000,
                               started_at=session.started_at, ended_at=end))
            db.flush()
            db.add(CaptureTrack(id="track-" + x, capture_take_id=tid, role="primary",
                                camera_id=session.camera_id, video_id=vid))
            db.commit()
        session_service._persist(session)
        storage.write_json(folder / "metadata/recording_session.json", session.model_dump(mode="json"))
        body, reg = verify_single(AnalysisJobCreate(videoId=vid, recording_session_id=sid, useRallyContext=False,
            metadata=dict(fileName=media.name, matchTitle="Demo " + x, venue="fixture", matchDate="2026-12-13",
                          matchFormat="doubles", cameraAngle="baseline", athleteLabel="Demo", level="Demo")))
        source = snapshot_for(reg, vid)
        done = jobs.create_job(body, job_id="job-done-" + x, source=source, registration=reg)
        if x == "a":
            jobs.create_job(body, job_id="job-active-a", source=source, registration=reg, previous=done)
        print(sid, vid, tid, done.id, "$BASE/library/recording/" + sid)
    historical = jobs.control_plane.get("job-done-a")
    for key in ("recordingSourceSnapshot", "trustedArtifactLocation"):
        historical.pop(key)
    historical.update(id="job-conflict", reportId="PV-CONFLICT")
    historical["metadata"].update(recording_session_id="session-b", capture_take_id=None, matchTitle="Conflict")
    jobs.control_plane.upsert(historical)
    for key in ("job-done-a", "job-done-b", "job-conflict"):
        stages = [stage.model_copy(update={"status": "done", "progress": 100}) for stage in jobs.get(key).stages]
        job = jobs.update(key, stages=stages, finishedAt=datetime.now(UTC).isoformat(), status="completed", canonicalStatus="succeeded", displayStatus="completed",
                          stage="report", progress=100)
        report = service.build_demo_report(job, job.metadata, job.reportId or key, job.createdAt)
        storage.write_json(storage.report_json_path(key), report.model_dump(mode="json"))
        storage.write_json(storage.output_json_path(key), dict(
            job_id=key, status="completed", generated_at=job.createdAt, stages=[], message="Synthetic",
            metrics=dict(distances=[], speeds=[], kitchen_dwell=[], doubles_spacing=[],
                         heatmap=dict(rows=1, cols=1, cells=[])), artifacts=dict(result_json_path="result.json")))
    print("A-01 $BASE/analysis/new?videoId=video-a&source=recording&sessionId=session-a&fps=30 (new Job ID on POST)")
    print("A-40 job-active-a + job-done-a vs job-done-b + job-conflict $BASE/library/recording/session-a?view=analysis")
    print("A-55 job-conflict (A/B) $BASE/analysis/job-conflict/details")


def client():
    from app.main import app
    from fastapi.testclient import TestClient
    return TestClient(app, headers={"Authorization": "Bearer " + os.environ["PICKLEBALL_API_TOKEN"]})


def verify():
    http = client()
    url = "/api/analysis/jobs"
    for key in ("job-done-a", "job-active-a", "job-done-b", "job-conflict"):
        path = url + "/" + key
        job = http.get(path).raise_for_status().json()
        ref = None if key == "job-conflict" else {"kind": "recording", "sourceId": "session-" + key[-1]}
        assert job["sourceAssetRef"] == ref and job["sourceStatus"] == ("verified_recording" if ref else "unknown")
        if key != "job-active-a":
            assert http.get(path + "/result").raise_for_status().json()["job_id"] == key
            assert http.get(path + "/report").raise_for_status().json()["metadata"]
        else:
            assert job["canonicalStatus"] == "queued"
        print(key, job["canonicalStatus"], job["sourceStatus"], ref)
    for x in ("a", "b"):
        sid = "session-" + x
        assert http.get("/api/recordings/" + sid).raise_for_status().json()["video_id"] == "video-" + x
        rows = http.get(url, params={"recording_session_id": sid}).raise_for_status().json()
        assert {j["id"] for j in rows} == ({"job-done-a", "job-active-a"} if x == "a" else {"job-done-b"})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    root = args.root.absolute()
    if not any(root.is_relative_to(p) for p in (Path("/private/tmp"), Path("/tmp"), Path(tempfile.gettempdir()))):
        parser.error("use mktemp -d under local temp")
    if root.is_symlink() or ".." in root.parts or not root.is_dir():
        parser.error("expected a fresh temporary directory")
    root = root.resolve()
    configure(root)
    os.chdir(root)
    marker = root / "runtime/fixture-root"
    if args.verify:
        if marker.read_text() != str(root):
            parser.error("wrong fixture root")
        verify()
    else:
        if any(root.iterdir()):
            parser.error("root must be empty")
        marker.parent.mkdir()
        seed(root)
        marker.write_text(str(root))
        print("T =", root, flush=True)
        subprocess.run([sys.executable, __file__, str(root), "--verify"], check=True)
