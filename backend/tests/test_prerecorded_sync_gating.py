"""PB-034：预录导入 Take 的同步门控。

预录导入素材没有可信的录制时钟，必须在同步工作台人工确认后才能进入双摄分析；
同步录制素材的既有策略保持不变。
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from app.models.capture_take import CaptureMode, CaptureTake, CaptureTakeStatus, SourceSessionType
from app.schemas.sync_anchor import SyncAnchor, SyncAnchorConfirmRequest, SyncAnchorDraftRequest
from app.schemas.video import VideoMetadata
from app.services.sync_anchor_service import (
    CALIBRATION_FILENAME,
    PRERECORDED_MANUAL_SYNC_REQUIRED,
    SyncAnchorAssetService,
)

IMPORT_KEY = "a" * 64


class _Query:
    def __init__(self, value: CaptureTake):
        self.value = value

    def filter(self, *args, **kwargs):
        return self

    def first(self):
        return self.value


class _Db:
    def __init__(self, take: CaptureTake):
        self.take = take

    def query(self, model):
        return _Query(self.take)


class _Videos:
    def __init__(self, values: dict[str, VideoMetadata]):
        self.values = values

    def get_video(self, video_id: str):
        return self.values.get(video_id)


def _media(tmp_path: Path, name: str, video_id: str, source: str) -> VideoMetadata:
    media = tmp_path / f"{name}.mp4"
    media.write_bytes(b"media-" + name.encode())
    Path(f"{media}.pts.jsonl").write_text(
        "\n".join(json.dumps({"frame_index": index, "pts_seconds": float(index * 50)}) for index in range(3)) + "\n",
        encoding="utf-8",
    )
    return VideoMetadata(
        id=video_id,
        original_filename=f"{name}.mp4",
        content_type="video/mp4",
        size_bytes=media.stat().st_size,
        path=str(media),
        source=source,
        uploaded_at=datetime.now(UTC),
    )


def _prerecorded_service(tmp_path: Path) -> tuple[CaptureTake, SyncAnchorAssetService]:
    """按导入约定构造 Take：只有 manifest.json，没有 metadata/recording_session.json。"""
    session_dir = tmp_path / "take_import"
    (session_dir / "metadata").mkdir(parents=True)
    (session_dir / "timeline").mkdir()
    (session_dir / "manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "capture_manifest.v1",
                "source_session_type": "prerecorded",
                "source_session_id": IMPORT_KEY,
                "registered_video_ids": {"cam_1": "imp-a", "cam_2": "imp-b"},
                "camera_slots": {
                    "cam_1": {"camera_id": "imported-a", "label": "A 机位", "role": "primary"},
                    "cam_2": {"camera_id": "imported-b", "label": "B 机位", "role": "secondary"},
                },
            }
        ),
        encoding="utf-8",
    )
    take = CaptureTake(
        id="ct_prerecorded",
        field_session_id="fs_import",
        capture_mode=CaptureMode.dual,
        source_session_type=SourceSessionType.prerecorded,
        source_session_id=IMPORT_KEY,
        session_dir=str(session_dir),
        status=CaptureTakeStatus.completed,
    )
    videos = _Videos(
        {
            "imp-a": _media(tmp_path, "cam_1", "imp-a", "prerecorded_import"),
            "imp-b": _media(tmp_path, "cam_2", "imp-b", "prerecorded_import"),
        }
    )
    return take, SyncAnchorAssetService(_Db(take), video_service=videos)


def _sync_recording_service(tmp_path: Path) -> tuple[CaptureTake, SyncAnchorAssetService]:
    session_dir = tmp_path / "take_sync"
    (session_dir / "metadata").mkdir(parents=True)
    (session_dir / "timeline").mkdir()
    (session_dir / "metadata" / "recording_session.json").write_text(
        json.dumps(
            {
                "camera_slots": {"cam_1": {"camera_id": "camera-a"}, "cam_2": {"camera_id": "camera-b"}},
                "registered_video_ids": {"cam_1": "rec-a", "cam_2": "rec-b"},
            }
        ),
        encoding="utf-8",
    )
    take = CaptureTake(
        id="ct_sync",
        field_session_id="fs_capture",
        capture_mode=CaptureMode.dual,
        source_session_type=SourceSessionType.sync_recording,
        source_session_id="sync-1",
        session_dir=str(session_dir),
        status=CaptureTakeStatus.completed,
    )
    videos = _Videos(
        {
            "rec-a": _media(tmp_path, "rec_a", "rec-a", "recording"),
            "rec-b": _media(tmp_path, "rec_b", "rec-b", "recording"),
        }
    )
    return take, SyncAnchorAssetService(_Db(take), video_service=videos)


def _anchors() -> list[SyncAnchor]:
    return [
        SyncAnchor(id="a1", label="start", pts_by_camera={"imported-a": 10.0, "imported-b": 10.4}),
        SyncAnchor(id="a2", label="middle", pts_by_camera={"imported-a": 40.0, "imported-b": 40.4}),
        SyncAnchor(id="a3", label="end", pts_by_camera={"imported-a": 70.0, "imported-b": 70.4}),
    ]


def _draft(revision: int) -> SyncAnchorDraftRequest:
    return SyncAnchorDraftRequest(
        reference_camera="imported-a",
        cameras=["imported-a", "imported-b"],
        anchors=_anchors(),
        expected_revision=revision,
    )


@pytest.mark.parametrize("require_manual", [False, True])
def test_prerecorded_take_requires_manual_sync_regardless_of_caller(tmp_path, require_manual):
    take, service = _prerecorded_service(tmp_path)

    status = service.status(take.id, require_manual=require_manual)

    assert status.state == "required"
    assert status.analysis_allowed is False
    assert PRERECORDED_MANUAL_SYNC_REQUIRED in status.reason_codes
    # manifest.json 足以解析两路登记与相机标识，无需 recording_session.json
    assert [item.camera_id for item in status.provenance] == ["imported-a", "imported-b"]
    assert {item.timing_authority for item in status.provenance} == {"source_pts"}


@pytest.mark.parametrize("require_manual", [False, True])
def test_prerecorded_draft_is_not_analysis_ready(tmp_path, require_manual):
    take, service = _prerecorded_service(tmp_path)
    service.save_draft(take.id, _draft(0))

    status = service.status(take.id, require_manual=require_manual)

    assert status.state == "draft"
    assert status.analysis_allowed is False
    assert PRERECORDED_MANUAL_SYNC_REQUIRED in status.reason_codes


def test_prerecorded_manual_confirmation_unlocks_analysis(tmp_path):
    take, service = _prerecorded_service(tmp_path)
    revision, _ = service.save_draft(take.id, _draft(0))
    confirm = SyncAnchorConfirmRequest.model_validate(_draft(revision).model_dump())

    result = service.confirm(take.id, confirm)

    assert result["status"].state == "confirmed"
    for require_manual in (False, True):
        status = service.status(take.id, require_manual=require_manual)
        assert status.state == "confirmed"
        assert status.analysis_allowed is True
        assert PRERECORDED_MANUAL_SYNC_REQUIRED not in status.reason_codes


def test_prerecorded_ignores_auto_degraded_calibration(tmp_path):
    take, service = _prerecorded_service(tmp_path)
    timeline = Path(take.session_dir) / "timeline"
    (timeline / CALIBRATION_FILENAME).write_text(
        json.dumps(
            {
                "schema_version": "dual_camera_sync_calibration.v1",
                "reference_camera": "imported-a",
                "source": "auto_degraded_from_recording_timing",
                "mappings": {},
            }
        ),
        encoding="utf-8",
    )

    status = service.status(take.id)

    assert status.state == "required"
    assert status.analysis_allowed is False
    assert PRERECORDED_MANUAL_SYNC_REQUIRED in status.reason_codes


def test_sync_recording_policy_is_unchanged(tmp_path):
    take, service = _sync_recording_service(tmp_path)

    relaxed = service.status(take.id)
    strict = service.status(take.id, require_manual=True)

    assert relaxed.state == "required"
    assert relaxed.analysis_allowed is True
    assert relaxed.reason_codes == ["recording_timing_policy"]
    assert strict.analysis_allowed is False
    assert strict.reason_codes == ["manual_anchors_required"]


# ---- 4.2：编排层不为预录 Take 推导同步，未确认时拒绝创建双摄分析 -----------------


def _persist_prerecorded_take(tmp_path: Path) -> str:
    from app.database import get_session_factory, init_db
    from app.schemas.field_session import FieldSessionCreate
    from app.services.capture_take_service import create_capture_take
    from app.services.field_session_service import create_field_session

    init_db()
    db = get_session_factory()()
    try:
        field_session = create_field_session(
            db,
            FieldSessionCreate(title="导入", capture_mode="match", match_format="doubles", camera_setup="dual"),
        )
        take = create_capture_take(
            db,
            field_session_id=field_session.id,
            capture_mode="dual",
            source_session_type="prerecorded",
            source_session_id=uuid4().hex + uuid4().hex,
        )
        session_dir = tmp_path / "take_import_db"
        (session_dir / "timeline").mkdir(parents=True)
        take.session_dir = str(session_dir)
        take.status = CaptureTakeStatus.completed
        db.commit()
        return take.id
    finally:
        db.close()


def _coordinator(monkeypatch, tmp_path):
    from app.core.config import Settings
    from app.services import mock_analysis
    from app.services.storage_service import StorageService

    storage = StorageService(
        Settings(
            uploads_dir=tmp_path / "uploads",
            outputs_dir=tmp_path / "outputs",
            calibrations_dir=tmp_path / "calibrations",
            tmp_dir=tmp_path / "tmp",
        )
    )
    monkeypatch.setattr("app.services.mock_analysis._STORAGE", storage)
    mock_analysis._sync_orchestration_storage()
    return mock_analysis._get_coordinator()


def test_ensure_sync_calibration_skips_prerecorded_take(monkeypatch, tmp_path):
    from app.camera.sync_recorder_service import sync_recording_service
    import app.services.multiview_coordinator as mc

    take_id = _persist_prerecorded_take(tmp_path)
    coord = _coordinator(monkeypatch, tmp_path)

    def _unexpected(*_args, **_kwargs):
        raise AssertionError("预录导入不得读取同步录制会话")

    monkeypatch.setattr(sync_recording_service, "get_session", _unexpected)

    assert coord._resolve_sync_session_id(take_id) is None
    assert coord._ensure_sync_calibration(take_id) is False
    take_dir = mc._check_capture_take_dir(take_id)
    assert take_dir is not None
    assert not mc.sync_calibration_path(take_dir).exists()


def test_create_multiview_job_rejects_unconfirmed_prerecorded_take(monkeypatch, tmp_path):
    from app.schemas.analysis import AnalysisJobCreate, AnalysisUploadMetadata, MultiViewCreateRequest, MultiViewViewPayload
    import app.services.multiview_coordinator as mc

    take_id = _persist_prerecorded_take(tmp_path)
    coord = _coordinator(monkeypatch, tmp_path)
    payload = AnalysisJobCreate(
        metadata=AnalysisUploadMetadata(
            fileName="dual.mp4",
            matchTitle="导入",
            venue="",
            matchDate="2026-07-12",
            matchFormat="doubles",
            cameraAngle="baseline",
            athleteLabel="",
            level="",
            capture_take_id=take_id,
        ),
        analysisKind="multiview",
        multiview=MultiViewCreateRequest(
            referenceViewId="cam_1",
            views=[
                MultiViewViewPayload(viewId="cam_1", videoId="imp-a", calibrationId="cal1", courtOrientation="identity"),
                MultiViewViewPayload(viewId="cam_2", videoId="imp-b", calibrationId="cal2", courtOrientation="rotate_180"),
            ],
            executionMode="late_fusion_v1",
            sceneCalibrationMode="approximate",
        ),
    )

    with pytest.raises(mc.MultiviewPreflightError) as error:
        coord.create_multiview_job(payload)

    assert any(PRERECORDED_MANUAL_SYNC_REQUIRED in issue for issue in error.value.issues)
