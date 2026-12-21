"""通过隔离的 FastAPI 客户端验证导入流程及源文件只读约定。"""

from __future__ import annotations

import errno
import hashlib
import logging
import shutil
import struct
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.analysis_runtime import retention
from app.api import routes_prerecorded_imports as routes
from app.database import Base
from app.main import app
from app.models.analysis_batch import AnalysisBatch
from app.models.capture_take import CaptureTake
from app.models.capture_track import CaptureTrack
from app.models.field_session import FieldSession
from app.models.live_coding_state import LiveCodingState
from app.models.media_fragment import MediaFragment
from app.models.timeline_event import SessionTimelineEvent
from app.models.track_finalization import TrackFinalization
from app.models.track_timeline_span import TrackTimelineSpan
from app.schemas.analysis import AnalysisJobCreate, AnalysisUploadMetadata
from app.services import mock_analysis
from app.services import prerecorded_import_assets as assets_module
from app.services import prerecorded_import_service as imports
from app.services import video_service as videos
from app.services.capture_storage_service import write_json_atomic
from app.services.job_orchestration import JobStore
from app.services.multiview_acceptance import repair_capture_track_video_indices
from app.services.prerecorded_import_assets import IMPORT_SOURCE, MARKER, read_json
from app.services.prerecorded_import_media import FINGERPRINT_WINDOW, fingerprint, import_key
from app.services.storage_service import StorageService
from app.services.sync_anchor_service import SyncAnchorAssetService
from scripts.cleanup_test_uploads import DEFAULT_THRESHOLD_BYTES, build_plan

API = "/api/prerecorded-imports"


def _snapshot(directory: Path) -> dict:
    """记录源目录中的文件列表、完整摘要、大小和纳秒级修改时间。"""
    result = {}
    for path in sorted(directory.iterdir()):
        info = path.stat()
        result[path.name] = (hashlib.sha256(path.read_bytes()).hexdigest(), info.st_size, info.st_mtime_ns)
    return result


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    """生成三段短视频，包括两个不同内容的 H.264 视频及一个 MPEG-4 视频。"""
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("需要 ffmpeg 和 ffprobe")
    directory = tmp_path_factory.mktemp("pb034-samples")
    for name, codec, filter_args, rate in [
        ("A.MP4", "libx264", [], 10),
        ("B.mp4", "libx264", ["-vf", "hflip"], 10),
        ("C.mov", "mpeg4", ["-vf", "scale=80:60"], 15),
    ]:
        subprocess.run(
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                f"testsrc=size=96x64:rate={rate}:duration=1.2",
                *filter_args,
                "-c:v",
                codec,
                "-threads",
                "1",
                "-pix_fmt",
                "yuv420p",
                "-metadata",
                "creation_time=2026-07-12T04:09:29Z",
                str(directory / name),
            ],
            check=True,
            capture_output=True,
            timeout=25,
        )
    return directory


@pytest.fixture
def source_guard():
    """每个测试退出时验证其所有受保护的源目录。"""
    snapshots = {}

    def protect(directory: Path) -> None:
        snapshots[directory] = _snapshot(directory)

    yield protect
    assert snapshots
    for directory, before in snapshots.items():
        assert _snapshot(directory) == before


@dataclass
class ImportEnv:
    """隔离的测试客户端、存储位置、源文件和数据库。"""

    service: imports.PrerecordedImportService
    client: TestClient
    source: Path
    storage: Path

    def request(self, first="A.MP4", second="B.mp4", **fields):
        return {
            "cam_1_path": str(self.source / first),
            "cam_2_path": str(self.source / second),
            "storage_root": str(self.storage),
            "match_format": "doubles",
            **fields,
        }

    def post(self, **fields):
        return self.client.post(API, json=self.request(**fields))

    def precheck(self, **fields):
        response = self.client.post(API + "/precheck", json=self.request(**fields))
        assert response.status_code == 200, response.text
        return response.json()

    def wait(self, job_id):
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            response = self.client.get(f"{API}/jobs/{job_id}")
            assert response.status_code == 200, response.text
            job = response.json()
            if job["status"] not in {"queued", "running"}:
                return job
            time.sleep(0.02)
        pytest.fail(f"任务未及时结束：{job_id}")

    def complete(self, **fields):
        response = self.post(**fields)
        assert response.status_code == 202, response.text
        job = self.wait(response.json()["job_id"])
        assert job["status"] == "completed", job
        assert (job["progress"], job["phase"], job["error"]) == (1.0, "completed", None)
        return job, self.ready_item(job)

    def ready_item(self, job):
        item = self.client.get(f"{API}/{job['take_id']}").json()
        # 避免异步封面恰好在预检前后两次文件快照之间写入。
        for video_id in item["registered_video_ids"].values():
            deadline = time.monotonic() + 5
            while self.client.get(f"/api/videos/{video_id}/poster").status_code != 200:
                assert time.monotonic() < deadline, f"封面未生成：{video_id}"
                time.sleep(0.02)
        return item

    def inventory(self):
        """记录数据库表行数、视频登记内容及保存位置的文件列表。"""
        with self.service.db() as db:
            counts = {
                table.name: db.scalar(select(func.count()).select_from(table))
                for table in Base.metadata.tables.values()
            }
        return (
            counts,
            sorted(self.service.videos.storage.uploads_dir.glob("*.json")),
            sorted(video.id for video in self.service.videos.list_videos()),
            sorted(self.storage.rglob("*")),
        )

    def assert_clean(self):
        counts, json_paths, video_ids, _ = self.inventory()
        assert not any(counts.values()), counts
        assert json_paths == video_ids == []
        assert not list(self.storage.rglob("take_import_*"))


@pytest.fixture
def env(tmp_path, samples, source_guard, isolated_database, isolated_settings, monkeypatch):
    """使用临时 SQLite、视频登记和保存位置，退出前等待后台任务。"""
    source = tmp_path / "sources"
    shutil.copytree(samples, source)
    source_guard(source)
    storage = tmp_path / "target"
    storage.mkdir()
    isolated_settings.resolved_recordings_dir.mkdir(parents=True)
    monkeypatch.setattr(videos.video_service, "storage", StorageService(isolated_settings))
    monkeypatch.setattr(videos, "VIDEOS", {})
    service = imports.PrerecordedImportService(isolated_settings, db_factory=isolated_database)
    monkeypatch.setitem(app.dependency_overrides, routes.get_import_service, lambda: service)
    client = TestClient(app)
    try:
        yield ImportEnv(service, client, source, storage)
    finally:
        service._worker.shutdown(wait=True)
        client.close()


def test_fingerprint_and_ordered_key(tmp_path, source_guard):
    source = tmp_path / "sources"
    source.mkdir()
    first, other, second = (source / name for name in ("a", "copy", "b"))
    first.write_bytes(b"abc")
    shutil.copyfile(first, other)
    second.write_bytes(b"x" * FINGERPRINT_WINDOW + b"ignored" + b"y" * FINGERPRINT_WINDOW)
    source_guard(source)

    small = hashlib.sha256(b"fpv1|3|abc").hexdigest()
    assert fingerprint(first, 3) == fingerprint(other, 3) == small
    hasher = hashlib.sha256(f"fpv1|{second.stat().st_size}|".encode())
    hasher.update(b"x" * FINGERPRINT_WINDOW)
    hasher.update(b"y" * FINGERPRINT_WINDOW)
    large = fingerprint(second, second.stat().st_size)
    assert large == hasher.hexdigest()
    assert import_key(small, large) == hashlib.sha256(f"prerecorded.v1|{small}|{large}".encode()).hexdigest()
    assert import_key(small, large) != import_key(large, small)


def test_picker_defaults_and_missing_job(env, monkeypatch):
    monkeypatch.setattr(routes, "_run_picker", lambda slot: str(env.source / "B.mp4") if slot == "cam_2" else None)
    assert env.client.post(API + "/pick-file", json={"slot": "cam_1"}).json() == {"canceled": True, "path": ""}
    assert env.client.post(API + "/pick-file", json={"slot": "cam_2"}).json() == {
        "canceled": False,
        "path": str(env.source / "B.mp4"),
    }

    def fail(error):
        def picker(_slot):
            raise error

        return picker

    for error, expected in [(RuntimeError("没有选择器"), 400), (subprocess.TimeoutExpired("picker", 120), 503)]:
        monkeypatch.setattr(routes, "_run_picker", fail(error))
        assert env.client.post(API + "/pick-file", json={"slot": "cam_1"}).status_code == expected
    assert env.client.get(API + "/defaults").json() == {
        "storage_root": str(env.service.settings.resolved_recordings_dir),
        "source": "default",
    }
    assert env.client.get(API + "/jobs/active").json() == {"job": None}
    assert env.client.get(API + "/jobs/pimp_000000000000").status_code == 404
    assert env.client.post(API + "/jobs/invalid/cancel").status_code == 404


@pytest.mark.parametrize(
    "code",
    [
        "path_not_found",
        "relative",
        "not_a_file",
        "not_readable",
        "no_video_stream",
        "duration_unreadable",
        "probe_failed",
    ],
)
def test_precheck_slot_errors_read_only(env, monkeypatch, code):
    request = env.request()
    probe = env.service.probe
    chosen = env.source / "A.MP4"
    if code in {"path_not_found", "relative", "not_a_file"}:
        request["cam_1_path"] = {
            "path_not_found": str(env.source / "missing.mp4"),
            "relative": "A.MP4",
            "not_a_file": str(env.source),
        }[code]
    elif code == "not_readable":
        from app.services import prerecorded_import_media as media

        access = media.os.access
        monkeypatch.setattr(media.os, "access", lambda path, mode: path != chosen and access(path, mode))
    else:

        def broken(path):
            data = probe(path)
            if path != chosen:
                return data
            if code == "probe_failed":
                raise subprocess.TimeoutExpired("ffprobe", 60)
            if code == "no_video_stream":
                data["streams"] = [{"codec_type": "audio"}]
            else:
                data["format"]["duration"] = "N/A"
                data["streams"][0]["duration"] = "0"
            return data

        monkeypatch.setattr(env.service, "probe", broken)
    before = env.inventory()
    response = env.client.post(API + "/precheck", json=request)
    result = response.json()
    assert response.status_code == 200
    assert not result["ok"]
    assert [error["code"] for error in result["slots"]["cam_1"]["errors"]] == [
        "path_not_found" if code == "relative" else code,
    ]
    rejected = env.client.post(API, json=request)
    assert rejected.status_code == 422
    detail = rejected.json()["detail"]
    # 可用空间随其它进程写盘浮动，比较时去掉这一项。
    for payload in (detail["precheck"], result):
        if payload.get("storage"):
            payload["storage"].pop("free_bytes")
    assert detail == {
        "code": "precheck_failed",
        "message": "导入预检未通过",
        "precheck": result,
    }
    assert env.inventory() == before


def test_precheck_pair_errors_read_only(env, tmp_path, source_guard, monkeypatch):
    duplicate = tmp_path / "duplicates"
    duplicate.mkdir()
    shutil.copyfile(env.source / "A.MP4", duplicate / "renamed.mp4")
    source_guard(duplicate)
    before = env.inventory()
    same = env.precheck(second="A.MP4")
    different_path_same_video = env.precheck(second=str(duplicate / "renamed.mp4"))
    for result in (same, different_path_same_video):
        assert not result["ok"]
        assert [error["code"] for error in result["errors"]] == ["same_video"]
    invalid = env.precheck(storage_root=str(env.storage / "missing"))
    assert not invalid["ok"] and invalid["storage"] is None
    assert invalid["errors"][0]["code"] == "storage_invalid"
    source_target = env.precheck(storage_root=str(env.source))
    assert source_target["errors"][0]["code"] == "storage_invalid"
    monkeypatch.setattr(shutil, "disk_usage", lambda _path: SimpleNamespace(free=1024))
    tight = env.precheck()
    assert not tight["ok"] and tight["errors"][0]["code"] == "insufficient_space"
    assert tight["storage"] == {
        "storage_root": str(env.storage),
        "captures_root": str(env.storage / "captures"),
        "free_bytes": 1024,
        "required_bytes": sum((env.source / name).stat().st_size for name in ("A.MP4", "B.mp4"))
        + env.service.settings.capture_min_free_space_bytes,
    }
    assert env.inventory() == before


def test_precheck_protects_source_in_video_registry(env, source_guard):
    directory = env.service.videos.storage.uploads_dir
    source = directory / "original.mp4"
    shutil.copyfile(env.source / "A.MP4", source)
    source_guard(directory)
    before = env.inventory()
    result = env.precheck(first=str(source))
    assert result["slots"]["cam_1"]["probe"]["video_codec"] == "h264"
    assert not result["ok"] and result["errors"][0]["code"] == "storage_invalid"
    assert env.post(first=str(source)).status_code == 422
    assert env.inventory() == before


def test_precheck_media_and_source_warnings_read_only(env, monkeypatch):
    job, item = env.complete()
    # 登记录制素材是预检的输入，封面生成替换为无写入的测试替身。
    monkeypatch.setattr(videos, "generate_poster", lambda _path: False)
    record_id = env.service.videos.register_recording(
        env.source / "C.mov", "C.mov", (env.source / "C.mov").stat().st_size
    )
    assert record_id.startswith("rec-")
    probe = env.service.probe

    def warnings(path):
        data = probe(path)
        if path.name == "C.mov":
            data["format"]["duration"] = "25"
            data["streams"][0]["avg_frame_rate"] = "10/1"
            data["streams"][0]["r_frame_rate"] = "15/1"
        else:
            data["streams"][0]["avg_frame_rate"] = "0/0"
        return data

    monkeypatch.setattr(env.service, "probe", warnings)
    before = env.inventory()
    result = env.precheck(second="C.mov")
    assert result["ok"]
    assert {warn["code"] for warn in result["warnings"]} == {"duration_mismatch", "resolution_mismatch"}
    assert result["slots"]["cam_1"]["probe"]["fps"] == 10
    assert result["slots"]["cam_1"]["warnings"] == [
        {
            "code": "used_in_other_import",
            "message": "该视频已被另一条导入素材使用",
            "take_id": job["take_id"],
        }
    ]
    assert result["slots"]["cam_2"]["probe"]["video_codec"] == "mpeg4"
    assert {warning["code"] for warning in result["slots"]["cam_2"]["warnings"]} == {
        "already_registered_recording",
        "non_h264_codec",
        "variable_frame_rate",
    }
    assert (
        next(w for w in result["slots"]["cam_2"]["warnings"] if w["code"] == "already_registered_recording")["video_id"]
        == record_id
    )

    monkeypatch.setattr(env.service, "probe", probe)
    assert "fps_mismatch" in {w["code"] for w in env.precheck(second="C.mov")["warnings"]}
    swapped = env.precheck(first="B.mp4", second="A.MP4")
    assert swapped["ok"] and swapped["swapped_existing_take_id"] == item["take_id"]
    assert swapped["warnings"][0]["code"] == "swapped_duplicate"
    assert env.precheck()["existing"] == {"take_id": item["take_id"]}
    assert env.inventory() == before


def test_import_success_metadata_streams_and_display_edit(env):
    job, item = env.complete(
        venue="训练馆",
        court_name="三号场",
        match_date="2026-10-02T18:10:00+08:00",
        camera_labels={"cam_1": "端线", "cam_2": "侧线"},
    )
    take_id = job["take_id"]
    directory = Path(item["session_dir"])
    manifest = read_json(directory / "manifest.json")
    source = read_json(directory / IMPORT_SOURCE)
    assert read_json(directory / MARKER) == {
        "capture_take_id": take_id,
        "import_key": job["import_key"],
        "job_id": job["job_id"],
        "status": "completed",
    }
    assert manifest["schema_version"] == "capture_manifest.v1"
    assert manifest["source_session_type"] == "prerecorded"
    assert manifest["source_session_id"] == manifest["import_key"] == source["import_key"] == job["import_key"]
    assert manifest["display_title"] is None and manifest["display_date"] is None
    assert manifest["storage_root"] == str(env.storage) and manifest["session_dir"] == str(directory)
    assert directory.name.startswith("take_import_") and directory.is_relative_to(env.storage / "captures")
    assert source["schema_version"] == "prerecorded_import_source.v1" and source["fingerprint_version"] == "fpv1"
    assert source["request"]["venue"] == "训练馆" and source["field_session_id"] == item["field_session_id"]
    assert not (directory / "metadata/recording_session.json").exists()
    assert list((directory / "fragments").iterdir()) == []
    assert item["media_available"] and item["fps"] == 10 and item["duration_sec"] == 1.2
    # 默认标题的日期按后端所在机器的本地时区（即用户本机）显示。
    local_date = datetime(2026, 10, 2, 10, 10, tzinfo=UTC).astimezone().date().isoformat()
    assert item["title"] == f"训练馆 {local_date} 导入"
    assert item["started_at"] == "2026-10-02T10:10:00Z"
    assert env.client.get(API).json()["items"] == [item]
    assert env.client.get(API + "/defaults").json() == {"storage_root": str(env.storage), "source": "last_import"}
    assert env.client.post(f"{API}/jobs/{job['job_id']}/cancel").json() == job

    catalog = env.client.get("/api/videos").json()["videos"]
    assert len(catalog) == 2
    assert {video["source"] for video in catalog} == {"prerecorded_import"}
    assert not [video for video in catalog if video["source"] == "upload"]
    assert all(
        row["disposition"] == "keep"
        for row in build_plan(env.service.videos.storage.uploads_dir, DEFAULT_THRESHOLD_BYTES)
    )

    with env.service.db() as db:
        take = db.get(CaptureTake, take_id)
        field = db.get(FieldSession, take.field_session_id)
        assert (field.status, field.camera_setup, field.capture_mode, field.match_format) == (
            "completed",
            "dual",
            "match",
            "doubles",
        )
        assert (take.status, take.capture_mode, take.source_session_type) == ("completed", "dual", "prerecorded")
        assert take.started_at == field.started_at and take.ended_at == field.ended_at
        assert (take.ended_at - take.started_at).total_seconds() == 1.2 and take.duration_ms == 1200
        assert db.get(LiveCodingState, take_id).scoring_mode == "hybrid_21_best_of_5_v1"
        assert db.query(SessionTimelineEvent).filter_by(capture_take_id=take_id).one().timestamp_ms == 0
        tracks = db.query(CaptureTrack).filter_by(capture_take_id=take_id).order_by(CaptureTrack.slot).all()
        assert [(track.slot, track.role, track.camera_id) for track in tracks] == [
            ("cam_1", "primary", "imported-a"),
            ("cam_2", "secondary", "imported-b"),
        ]
        provenance = SyncAnchorAssetService(db).current_provenance(take_id)
        assert [(entry.slot, entry.camera_id, entry.timing_authority) for entry in provenance] == [
            ("cam_1", "imported-a", "source_pts"),
            ("cam_2", "imported-b", "source_pts"),
        ]
        assert repair_capture_track_video_indices(db, take_id, directory)["ok"]
        for track in tracks:
            slot = str(track.slot)
            video_id = manifest["registered_video_ids"][slot]
            assert track.video_id == video_id and video_id.startswith("imp-") and len(video_id) == 14
            assert track.timing_authority == "source_pts" and Path(track.timing_sidecar_path).is_file()
            entry = source["slots"][slot]
            original = Path(entry["original_path"])
            copy = Path(entry["managed_path"])
            assert copy == directory / "media" / f"{slot}.mp4"
            assert copy.read_bytes() == original.read_bytes()
            assert entry["sha256"] == hashlib.sha256(original.read_bytes()).hexdigest()
            assert entry["fingerprint"] == fingerprint(original, original.stat().st_size)
            assert entry["file_name"] == original.name and entry["size_bytes"] == original.stat().st_size
            assert entry["mtime"].endswith("Z")
            assert env.client.get(f"/api/videos/{video_id}/stream").content == original.read_bytes()
            timing = env.client.get(f"/api/videos/{video_id}/timing")
            assert timing.status_code == 200 and timing.json()["authority"] == "source_pts"

    show = env.client.patch(f"{API}/{take_id}", json={"display_title": "复盘", "display_date": "2026-10-03"})
    assert show.status_code == 200 and show.json()["title"] == "复盘"
    assert show.json()["display_date"] == "2026-10-03"
    assert env.client.patch(f"{API}/{take_id}", json={"display_date": "2026-02-30"}).status_code == 422
    assert env.client.patch(f"{API}/{take_id}", json={"display_title": ""}).json()["display_date"] == "2026-10-03"
    assert env.client.patch(f"{API}/{take_id}", json={"display_date": ""}).json() == item
    assert read_json(directory / IMPORT_SOURCE) == source


def test_concurrent_start_duplicate_swap_and_active_job(env, tmp_path, source_guard, monkeypatch):
    entered, release = Event(), Event()
    copy = imports.copy_source

    def pause(*args):
        entered.set()
        assert release.wait(10)
        return copy(*args)

    monkeypatch.setattr(imports, "copy_source", pause)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            starts = list(pool.map(lambda _: env.post(), range(2)))
        assert [response.status_code for response in starts] == [202, 202]
        assert starts[0].json() == starts[1].json()
        job_id = starts[0].json()["job_id"]
        assert entered.wait(10)
        active = env.client.get(API + "/jobs/active").json()["job"]
        assert (active["job_id"], active["status"], active["phase"]) == (job_id, "running", "copying_cam_1")
        assert env.precheck()["active_job"] == {"job_id": job_id, "status": "running"}
        assert env.client.get(API).json() == {"items": []}
        blocked = env.post(second="C.mov")
        assert blocked.status_code == 409 and blocked.json()["detail"]["code"] == "import_in_progress"
        assert blocked.json()["detail"]["job_id"] == job_id
    finally:
        release.set()

    job = env.wait(job_id)
    assert job["status"] == "completed"
    env.ready_item(job)
    copied = tmp_path / "copies"
    shutil.copytree(env.source, copied)
    source_guard(copied)
    before = env.inventory()
    existing = env.post(first=str(copied / "A.MP4"), second=str(copied / "B.mp4"))
    assert existing.status_code == 200 and existing.json() == {
        "status": "existing",
        "take_id": job["take_id"],
        "job_id": None,
    }
    assert len(list((env.service._root / "jobs").glob("*.json"))) == 1
    assert env.inventory() == before
    swap = env.post(first="B.mp4", second="A.MP4")
    assert swap.status_code == 409 and swap.json()["detail"]["code"] == "swapped_requires_confirmation"
    assert swap.json()["detail"]["take_id"] == job["take_id"]
    swapped, _ = env.complete(first="B.mp4", second="A.MP4", confirm_swapped=True)
    assert swapped["take_id"] != job["take_id"]


@pytest.mark.parametrize(
    ("failure", "code"),
    [
        ("source_disappeared", "source_unavailable"),
        ("disk_full", "insufficient_space"),
        ("timing", "timing_unavailable"),
        ("manifest", "import_failed"),
        ("second_registry", "import_failed"),
        ("second_track", "import_failed"),
    ],
)
def test_failures_roll_back_and_allow_retry(env, monkeypatch, failure, code):
    with monkeypatch.context() as patch:
        if failure == "source_disappeared":
            stat = Path.stat
            disappeared = False
            copy = imports.copy_source

            def after_chunk(slot, destination, on_chunk):
                def progress(size):
                    nonlocal disappeared
                    on_chunk(size)
                    disappeared = True

                return copy(slot, destination, progress)

            def fake_stat(path, **kwargs):
                if disappeared and path == env.source / "A.MP4":
                    raise FileNotFoundError(errno.ENOENT, "源盘离线", str(path))
                return stat(path, **kwargs)

            patch.setattr(imports, "copy_source", after_chunk)
            patch.setattr(Path, "stat", fake_stat)
        elif failure == "disk_full":
            original_open = Path.open

            def out_of_space(path, mode="r", *args, **kwargs):
                if path.name.endswith(".part") and mode == "xb":
                    output = Mock()
                    output.write.side_effect = OSError(errno.ENOSPC, "模拟磁盘写满")
                    return nullcontext(output)
                return original_open(path, mode, *args, **kwargs)

            patch.setattr(Path, "open", out_of_space)
        elif failure == "timing":
            patch.setattr(
                imports,
                "materialize_registered_video_timing",
                lambda *args, **kwargs: SimpleNamespace(status="ready", timing_authority="nominal_fps", reason=""),
            )
        elif failure == "manifest":
            write = imports.write_json_atomic

            def fail_manifest(path, payload):
                if path.name == "manifest.json":
                    raise OSError("模拟清单写入失败")
                return write(path, payload)

            patch.setattr(imports, "write_json_atomic", fail_manifest)
        elif failure == "second_registry":
            register = env.service.videos.register_imported_media

            def fail_registration(path, *args, **kwargs):
                if path.stem == "cam_2":
                    raise OSError("模拟登记写入失败")
                return register(path, *args, **kwargs)

            patch.setattr(env.service.videos, "register_imported_media", fail_registration)
        else:
            create = imports.create_track

            def fail_track(db, **kwargs):
                if kwargs["slot"] == "cam_2":
                    raise RuntimeError("模拟第二轨写入失败")
                return create(db, **kwargs)

            patch.setattr(imports, "create_track", fail_track)

        response = env.post()
        assert response.status_code == 202, response.text
        job = env.wait(response.json()["job_id"])
        assert job["status"] == "failed" and job["error"]["code"] == code, job
        env.assert_clean()
    env.complete()


def test_cancel_during_copy_cleans_and_allows_retry(env, monkeypatch):
    entered, release = Event(), Event()
    copy = imports.copy_source

    def pause(slot, target, on_chunk):
        def progress(size):
            if slot.file_name == "A.MP4":
                assert target.with_name(target.name + ".part").exists()
                entered.set()
                assert release.wait(10)
            on_chunk(size)

        return copy(slot, target, progress)

    with monkeypatch.context() as patch:
        patch.setattr(imports, "copy_source", pause)
        try:
            job_id = env.post().json()["job_id"]
            assert entered.wait(10)
            job = env.client.post(f"{API}/jobs/{job_id}/cancel").json()
            assert job["cancel_requested"] and job["status"] == "running"
        finally:
            release.set()
        assert env.wait(job_id)["status"] == "canceled"
        env.assert_clean()
    env.complete()


def test_database_unique_conflict_returns_winner_and_cleans_loser(env, monkeypatch):
    winner, item = env.complete()
    with env.service.db() as db:
        db.get(CaptureTake, winner["take_id"]).source_session_id = "temporarily-hidden-winner"
        db.commit()
    register = env.service.videos.register_imported_media

    def restore_winner(path, *args, **kwargs):
        video_id = register(path, *args, **kwargs)
        if path.stem == "cam_2":
            with env.service.db() as db:
                db.get(CaptureTake, winner["take_id"]).source_session_id = winner["import_key"]
                db.commit()
        return video_id

    before = env.inventory()
    with monkeypatch.context() as patch:
        patch.setattr(env.service.videos, "register_imported_media", restore_winner)
        loser, result = env.complete()
    assert loser["job_id"] != winner["job_id"] and result == item
    assert env.inventory() == before
    assert env.post().json()["take_id"] == winner["take_id"]


def test_same_fingerprint_is_treated_as_existing_import(env, tmp_path, source_guard):
    """设计 D3：导入键只看 fpv1 指纹（大小 + 首尾各 8 MiB），首尾相同的文件视为同一素材。"""
    alternatives = tmp_path / "alternatives"
    alternatives.mkdir()
    prefix = (env.source / "A.MP4").read_bytes()
    padding = FINGERPRINT_WINDOW + 64
    atom = struct.pack(">I4s", padding * 2 + 9, b"free") + b"\0" * padding
    first, changed = (alternatives / name for name in ("first.mp4", "changed.mp4"))
    first.write_bytes(prefix + atom + b"X" + b"\0" * padding)
    changed.write_bytes(prefix + atom + b"Y" + b"\0" * padding)
    source_guard(alternatives)

    _, item = env.complete(first=str(first))
    before = env.inventory()
    assert env.precheck(first=str(changed))["existing"] == {"take_id": item["take_id"]}
    response = env.post(first=str(changed))
    assert response.status_code == 200
    assert response.json() == {"status": "existing", "take_id": item["take_id"], "job_id": None}
    assert env.inventory() == before


def test_recovery_interrupted_and_committed_jobs(env):
    precheck = env.precheck()
    job_id, take_id, video_id = "pimp_0123456789ab", "ct_0123456789ab", "imp-0123456789"
    directory = env.storage / "captures/2026-12-11/take_import_20261211_101500_a1b2c3"
    media = directory / "media/cam_1.mp4"
    media.parent.mkdir(parents=True)
    shutil.copyfile(env.source / "A.MP4", media)
    write_json_atomic(
        directory / MARKER,
        {
            "job_id": job_id,
            "import_key": precheck["import_key"],
            "capture_take_id": take_id,
            "status": "running",
        },
    )
    env.service.videos.register_imported_media(
        media, "A.MP4", media.stat().st_size, content_type="video/mp4", video_id=video_id, generate_cover=False
    )
    state = {
        "job_id": job_id,
        "import_key": precheck["import_key"],
        "status": "running",
        "phase": "registering",
        "progress": 0.95,
        "bytes_copied": 0,
        "bytes_total": 0,
        "cancel_requested": False,
        "take_id": None,
        "error": None,
        "created_at": "2026-12-11T10:15:00Z",
        "updated_at": "2026-12-11T10:16:00Z",
        "request": env.request(),
        "capture_take_id": take_id,
        "session_dir": str(directory),
        "storage_root": str(env.storage),
        "managed_paths": {"cam_1": str(media)},
        "registered_video_ids": {"cam_1": video_id},
    }
    write_json_atomic(env.service._job_path(job_id), state)
    queued_id = "pimp_abcdef012345"
    write_json_atomic(
        env.service._job_path(queued_id),
        {
            **state,
            "job_id": queued_id,
            "status": "queued",
            "session_dir": None,
            "managed_paths": {},
            "registered_video_ids": {},
        },
    )
    env.service.recover_jobs()
    assert env.wait(job_id)["status"] == env.wait(queued_id)["status"] == "interrupted"
    env.assert_clean()

    committed, item = env.complete()
    env.service._update(committed["job_id"], status="running", take_id=None)
    before = env.inventory()
    env.service.recover_jobs()
    recovered = env.wait(committed["job_id"])
    assert recovered["status"] == "completed" and recovered["take_id"] == item["take_id"]
    assert env.inventory() == before


def test_delete_owned_children_and_reimport(env):
    _job, item = env.complete()
    take_id = item["take_id"]
    with env.service.db() as db:
        track = db.query(CaptureTrack).filter_by(capture_take_id=take_id, slot="cam_1").one()
        db.add(TrackFinalization(id="fin", capture_track_id=track.id, manifest_hash="hash"))
        db.add(
            MediaFragment(
                id="frag",
                capture_take_id=take_id,
                capture_track_id=track.id,
                fragment_index=0,
                rotation_index=0,
                file_path="fragment",
            )
        )
        db.add(
            TrackTimelineSpan(
                track_finalization_id="fin",
                fragment_id="frag",
                take_start_ms=0,
                take_end_ms=100,
                output_start_ms=0,
                output_end_ms=100,
            )
        )
        db.commit()
    endpoint = f"{API}/{take_id}"
    deleted = env.client.delete(endpoint)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json() == {"status": "deleted", "take_id": take_id}
    assert env.client.get(endpoint).status_code == env.client.delete(endpoint).status_code == 404
    assert env.client.get(API).json() == {"items": []}
    env.assert_clean()
    _, again = env.complete()
    assert again["take_id"] != take_id


@pytest.mark.parametrize("reference", ["retention_video", "retention_path", "job_video", "job_take", "foreign_key"])
def test_delete_blocked_by_analysis_references(env, monkeypatch, reference):
    _job, item = env.complete()
    video_id = item["registered_video_ids"]["cam_1"]
    if reference.startswith("retention"):

        def has_reference(_settings, *, path=None, video_ids=()):
            if reference == "retention_video" and video_id in video_ids:
                return ["job:video"]
            if reference == "retention_path" and path == Path(item["session_dir"]):
                return ["artifact:path"]
            return []

        monkeypatch.setattr(retention, "references", has_reference)
        monkeypatch.setattr(retention, "live_artifact_ids", lambda _settings: {"path"})
    elif reference.startswith("job"):
        storage = env.service.videos.storage
        store = JobStore(storage)
        payload = AnalysisJobCreate(
            videoId=video_id if reference == "job_video" else None,
            metadata=AnalysisUploadMetadata(
                capture_take_id=item["take_id"] if reference == "job_take" else None,
                fileName="imported",
                matchTitle="",
                venue="",
                matchDate="",
                matchFormat="doubles",
                cameraAngle="unknown",
                athleteLabel="",
                level="",
            ),
        )
        job = store.create_job(payload)
        assert job.analysisMode != "demo"
        store.update(job.id, status="completed")
        monkeypatch.setattr(mock_analysis, "_STORAGE", storage)
        monkeypatch.setattr(mock_analysis, "_JOB_STORE", store)
        monkeypatch.setattr(mock_analysis, "_WORKER", object())
    else:
        with env.service.db() as db:
            db.add(AnalysisBatch(id="batch", capture_take_id=item["take_id"]))
            db.commit()
    before = env.inventory()
    result = env.client.delete(f"{API}/{item['take_id']}")
    assert result.status_code == 409 and result.json()["detail"]["code"] == "analysis_references"
    assert env.inventory() == before


def test_delete_ignores_cached_artifacts_no_job_uses(env, monkeypatch):
    """删除分析任务后留下的缓存产物仍登记着两路视频，但没有任务再引用时不阻止删除素材。"""
    _job, item = env.complete()
    video_ids = set(item["registered_video_ids"].values())

    def cached_reference(_settings, *, path=None, video_ids=()):
        return ["artifact:cached"] if set(video_ids) & set(item["registered_video_ids"].values()) else []

    monkeypatch.setattr(retention, "references", cached_reference)
    monkeypatch.setattr(retention, "live_artifact_ids", lambda _settings: {"other"})
    result = env.client.delete(f"{API}/{item['take_id']}")
    assert result.status_code == 200
    assert not Path(item["session_dir"]).exists()
    assert not video_ids & {video.id for video in env.service.videos.list_videos()}


def test_live_artifact_ids_follow_job_refs_and_inputs(tmp_path, isolated_settings):
    """任务直接引用的产物和它的上游输入都算仍在使用，其余只是缓存。"""
    import sqlite3

    database = isolated_settings.resolved_outputs_dir.parent / "analysis_control.sqlite3"
    database.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE analysis_job_artifact_refs (job_id TEXT, artifact_id TEXT)")
        connection.execute("CREATE TABLE analysis_artifact_edges (consumer_artifact_id TEXT, input_artifact_id TEXT)")
        connection.execute("INSERT INTO analysis_job_artifact_refs VALUES ('job-1', 'artifact-root')")
        connection.executemany(
            "INSERT INTO analysis_artifact_edges VALUES (?, ?)",
            [("artifact-root", "artifact-input"), ("artifact-input", "artifact-deep"), ("artifact-cached", "artifact-x")],
        )
    assert retention.live_artifact_ids(isolated_settings) == {"artifact-root", "artifact-input", "artifact-deep"}


def test_delete_skips_outside_path_even_with_marker(env, tmp_path, caplog, monkeypatch):
    # 全量测试里 alembic 的 fileConfig 会禁用已存在的 logger；这里恢复以便捕获告警。
    monkeypatch.setattr(assets_module.logger, "disabled", False)
    caplog.set_level(logging.WARNING, logger=assets_module.logger.name)
    _job, item = env.complete()
    directory = Path(item["session_dir"])
    outside = tmp_path / "unsafe"
    outside.mkdir()
    (outside / MARKER).write_bytes((directory / MARKER).read_bytes())
    protected = outside / "keep"
    protected.write_text("保留", encoding="utf-8")
    with env.service.db() as db:
        take = db.get(CaptureTake, item["take_id"])
        take.session_dir = str(outside)
        db.commit()
    response = env.client.delete(f"{API}/{item['take_id']}")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "storage_unavailable"
    assert protected.read_text(encoding="utf-8") == "保留"
    assert directory.exists() and "跳过没有匹配导入标记或不在受管位置" in caplog.text
    assert len(env.service.videos.list_videos()) == 2


def test_delete_offline_keeps_records_until_reconnected(env):
    _, item = env.complete()
    endpoint = f"{API}/{item['take_id']}"
    before = env.inventory()
    detached = env.storage.with_name("detached")
    env.storage.rename(detached)
    try:
        result = env.client.delete(endpoint)
        assert result.status_code == 409
        assert result.json()["detail"]["code"] == "storage_unavailable"
        assert env.client.get(endpoint).status_code == 200
    finally:
        detached.rename(env.storage)
    assert env.inventory() == before
    assert env.client.delete(endpoint).status_code == 200
    env.assert_clean()


@pytest.mark.parametrize("failure", ["media", "directory"])
def test_delete_io_error_keeps_registration_and_allows_retry(env, monkeypatch, failure):
    _, item = env.complete()
    endpoint = f"{API}/{item['take_id']}"
    directory = Path(item["session_dir"])
    before = env.inventory()[:3]
    with monkeypatch.context() as patch:
        if failure == "media":
            patch.setattr(shutil, "rmtree", Mock(side_effect=PermissionError("read-only")))
        else:
            patch.setattr(Path, "rmdir", Mock(side_effect=PermissionError("busy")))
        result = env.client.delete(endpoint)
    assert result.status_code == 409
    assert result.json()["detail"]["code"] == "cleanup_failed"
    assert (directory / MARKER).is_file()
    assert env.inventory()[:3] == before
    assert env.client.delete(endpoint).status_code == 200
    env.assert_clean()


def test_import_lineage_uses_verified_take_not_import_key(env):
    from app.api.analysis_projection import SourceAssetRef, _current_ref
    from app.services import recording_source_service as lineage
    from app.services.analysis_job_record import RecordingSourceSnapshot

    _, item = env.complete()
    ids = item["registered_video_ids"]
    with env.service.db() as db:
        reg = lineage.registration(db, item["import_key"], item["take_id"], list(ids.values()))
        snapshot = lineage.snapshot_for(reg, ids["cam_1"], lineage.registered_bindings(reg))
        restored = RecordingSourceSnapshot.model_validate_json(snapshot.model_dump_json())
        assert restored.sessionType == "prerecorded"
        assert restored.sessionId == item["import_key"]
        ref = SourceAssetRef.model_validate(_current_ref(restored, db))
        assert ref.kind == "prerecorded" and ref.sourceId == item["take_id"]
        track = db.query(CaptureTrack).filter_by(capture_take_id=item["take_id"], slot="cam_2").one()
        track.video_id = None
        db.flush()
        assert _current_ref(restored, db) is None
        db.rollback()
        assert _current_ref(restored, db) == ref.model_dump()
        (Path(item["session_dir"]) / MARKER).unlink()
        assert _current_ref(restored, db) is None
