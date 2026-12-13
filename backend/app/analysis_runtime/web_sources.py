"""Web 来源准备及只读绑定校验，不参与算法执行。"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

from app.analysis_runtime.hashing import AnalysisRuntimeError
from app.analysis_runtime.sources import prepare_source, sync_contract
from app.services.sync_anchor_service import SyncAnchorAssetService, SyncAnchorNotFoundError, _read_json


@contextmanager
def session(db=None):
    if db is not None:
        yield db
    else:
        from app.database import get_session_factory
        with get_session_factory()() as owned:
            yield owned


def take_context(db, take_id, *, prepare=False):
    service = SyncAnchorAssetService(db)
    try:
        take = service._take(take_id)
        status = service.status(take_id, require_manual=True, allow_migration=prepare)
        if status.state != "confirmed" or not status.analysis_allowed or len(status.provenance) != 2:
            raise AnalysisRuntimeError("authoritative_sync_required", "请先完成两机位同步确认", details=status.reason_codes)
        calibration = _read_json(service._paths(take, create=False)["calibration"])
        sync = sync_contract(calibration or {})
        return take, status, sync
    except SyncAnchorNotFoundError as exc:
        raise AnalysisRuntimeError("source_binding_invalid", "录制来源不可用") from exc


def prepare_take_sources(store, db, take_id):
    take, status, sync = take_context(db, take_id, prepare=True)
    service = SyncAnchorAssetService(db)
    sources = []
    for item in status.provenance:
        video = service.video_service.get_video(item.registered_video_id)
        if video is None:
            raise AnalysisRuntimeError("source_missing", "录制视频不可用")
        sources.append(prepare_source(store, Path(video.path), view_id=item.slot,
                                     camera_id=item.camera_id, video_id=video.id, require_pts=True))
    reference = next((s.view_id for s in sources if s.camera_id == sync["reference_camera"]), None)
    if reference is None:
        raise AnalysisRuntimeError("sync_reference_mismatch", "同步参考机位与来源不符")
    binding = {"take_id": take.id, "sync_revision": status.revision,
               "provenance_fingerprint": status.provenance_fingerprint}
    # 准备过程可能较长；返回前再核对确认版本和来源。
    from app.analysis_runtime.contracts import AnalysisRequest
    request = AnalysisRequest(source_ids=tuple(s.source_id for s in sources), targets=("ball.detect",),
                              window={"start_ms": 0, "end_ms": 1}, source_binding=binding, sync=sync)
    validate_binding(request, sources, db=db)
    return {"sources": [s.model_dump(mode="json") for s in sources],
            "source_ids": [s.source_id for s in sources], "reference_view_id": reference,
            "sync": sync, "source_binding": binding, "recording_session_id": take.source_session_id}


def validate_binding(request, sources, *, db=None):
    binding = request.source_binding
    if binding is None:
        return
    from app.services.recording_source_service import registry
    with registry(db) as current:
        _take, status, sync = take_context(current, binding.take_id)
        expected = {(p.registered_video_id, p.slot, p.camera_id) for p in status.provenance}
        actual = {(s.video_id, s.view_id, s.camera_id) for s in sources}
        if (len(sources) != 2 or actual != expected or status.revision != binding.sync_revision
                or status.provenance_fingerprint != binding.provenance_fingerprint
                or sync_contract(request.sync or {}) != sync):
            raise AnalysisRuntimeError("source_binding_stale", "来源或同步已变化，请重新准备")


def verified_metadata(metadata, sources, binding, *, db=None, with_registration=False):
    """No single-camera call to take_context: it requires two synced views."""
    from app.services.recording_source_service import consistent, registry, registration, registered_bindings, mismatch

    take_id = consistent(metadata.capture_take_id, binding.take_id if binding else None)
    reg = None
    if take_id is not None or metadata.recording_session_id is not None:
        if len(sources) > 1 and not binding:
            raise mismatch()
        with registry(db) as current:
            reg = registration(current, metadata.recording_session_id, take_id,
                               [s.video_id for s in sources], metadata.camera_slot)
            if binding and {(s.video_id, s.view_id, s.camera_id) for s in sources} != registered_bindings(reg):
                raise mismatch()
        metadata = metadata.model_copy(update={"capture_take_id": reg.take_id,
                                               "recording_session_id": reg.session_id})
    return (metadata, reg) if with_registration else metadata
