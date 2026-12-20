"""Read-only RecordingSession, Video Registry and CaptureTake ownership checks."""
from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.analysis_runtime.hashing import AnalysisRuntimeError
from app.core.config import get_settings
from app.models.capture_take import CaptureTake
from app.models.capture_track import CaptureTrack
from app.services.sync_anchor_service import SyncAnchorAssetService
from app.services.video_service import video_service


def mismatch():
    return AnalysisRuntimeError("source_ownership_mismatch", "分析请求与录制来源不一致，请从录制页重新发起")


def missing():
    return AnalysisRuntimeError("recording_source_not_found", "录制来源不存在，请刷新录制列表")


def unavailable():
    return AnalysisRuntimeError("recording_source_unavailable", "录制登记暂不可用，请稍后重试")


def required():
    return AnalysisRuntimeError("recording_source_required", "缺少录制或视频信息，请从录制页重新发起")


@contextmanager
def registry(db=None):
    try:
        if db is None:
            from app.database import get_session_factory
            with get_session_factory()() as owned:
                yield owned
        else:
            with db.no_autoflush:
                yield db
    except AnalysisRuntimeError:
        raise
    except Exception as exc:
        raise unavailable() from exc


@dataclass(frozen=True)
class TakeResolution:
    state: Literal["none", "unique", "ambiguous", "unavailable"]
    take: CaptureTake | None = None


def resolve_recording_take(db, session_type, session_id) -> TakeResolution:
    try:
        rows = db.query(CaptureTake).filter_by(
            source_session_type=session_type, source_session_id=session_id
        ).limit(2).all()
    except Exception:
        return TakeResolution("unavailable")
    if len(rows) == 1:
        return TakeResolution("unique", rows[0])
    return TakeResolution("ambiguous" if rows else "none")


def read_session(session_id):
    from app.services.job_artifact_location import safe_windows_component

    # SyncRecordingService.get_session can repair the registry. Never invoke it here.
    if (not session_id or Path(session_id).name != session_id or session_id in (".", "..")
            or not safe_windows_component(session_id)):
        raise missing()
    settings = get_settings()
    roots = {"recording": settings.resolved_recordings_dir,
             "sync_recording": settings.resolve_path(settings.data_dir) / "sync-recordings"}
    found = []
    for kind, root in roots.items():
        path = root / "sessions" / f"{session_id}.json"
        try:
            if path.is_symlink():
                raise unavailable()
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        if data.get("session_id") != session_id:
            raise mismatch()
        found.append((kind, data))
    if len(found) > 1:
        raise mismatch()
    return found[0] if found else None


def explicit_take(db, take_id):
    take = db.get(CaptureTake, take_id)
    if take is None:
        raise missing()
    return take


def check_tracks(db, take, slots, single_video):
    seen = {}
    for track in db.query(CaptureTrack).filter_by(capture_take_id=take.id):
        if not track.video_id:
            continue
        expected = slots.get(track.slot, single_video)
        if (track.video_id != expected or
                seen.setdefault(track.slot, track.video_id) != track.video_id):
            raise mismatch()
    if take.source_session_type == "prerecorded" and seen != slots:
        raise mismatch()


@dataclass(frozen=True)
class Registration:
    session_type: str
    session_id: str
    take_id: str | None
    slots: dict[str, str]
    cameras: dict[str, str]
    session: dict
    take_dir: str | None
    storage_root: str | None


@dataclass(frozen=True)
class TrustedRecordingSource:
    session_id: str
    video_id: str
    capture_take_id: str | None
    camera_slot: Literal["cam_1", "cam_2"] | None
    issued_by: Literal["session_stop"]


def registration(db, session_id, take_id, videos, slot=None, *, trusted_source=None):
    explicit = explicit_take(db, take_id) if take_id is not None else None
    if explicit:
        if session_id is not None and session_id != explicit.source_session_id:
            raise mismatch()
        session_id = explicit.source_session_id
    if not session_id or not videos or not all(videos):
        raise required()
    found = read_session(session_id)
    if not found and not explicit and trusted_source is None:
        raise missing()
    kind, data = found or (str(explicit.source_session_type) if explicit else "recording", {})
    if trusted_source is not None:
        if (kind != "recording" or trusted_source.issued_by != "session_stop"
                or (session_id, videos, take_id, slot) != (trusted_source.session_id, [trusted_source.video_id],
                                                         trusted_source.capture_take_id, trusted_source.camera_slot)):
            raise mismatch()
    result = resolve_recording_take(db, kind, session_id)
    if result.state == "unavailable":
        raise unavailable()
    take = result.take
    if result.state == "ambiguous" or (explicit and (not take or take.id != take_id)):
        raise mismatch()
    for video_id in videos:
        video = video_service.get_video(video_id)
        if video is None:
            raise missing()
        if video.id != video_id:
            raise mismatch()
    slots = dict(data.get("registered_video_ids") or {})
    single = data.get("video_id")
    cameras = {k: v.get("camera_id") for k, v in (data.get("camera_slots") or {}).items()}
    pending = trusted_source is not None and not single and not slots
    if pending:
        # 停录时以本次登记为准，磁盘快照还没有 Video。根仍由 StorageService 校验。
        single = trusted_source.video_id
    if take and take.session_dir and not pending:
        root = Path(take.session_dir)
        if (not root.is_absolute() or not root.is_dir() or root.is_symlink() or ".." in root.parts
                or (take.storage_root and not root.resolve().is_relative_to(Path(take.storage_root).resolve()))):
            raise unavailable()
        from app.services.job_artifact_location import LocationUnavailable, volume_identity
        try:
            volume_identity(root.resolve())
        except LocationUnavailable as exc:
            raise unavailable() from exc
        if getattr(take, "storage_status", None) in ("offline", "unavailable"):
            raise unavailable()
        service = SyncAnchorAssetService(db, video_service=video_service)
        # The sync adapter tolerates unreadable files for diagnostics. An ownership
        # decision must distinguish a missing file from corrupt/offline evidence.
        local = {}
        for path in (root / "metadata/recording_session.json", root / "manifest.json"):
            if not path.resolve().is_relative_to(root.resolve()):
                raise unavailable()
            try:
                local = json.loads(path.read_text(encoding="utf-8"))
                break
            except FileNotFoundError:
                continue
        if not local and not found:
            raise unavailable()
        for key in ("source_session_id", "session_id"):
            if local.get(key) not in (None, session_id):
                raise mismatch()
        if local.get("capture_take_id") not in (None, take.id):
            raise mismatch()
        if local.get("video_id"):
            if single and single != local["video_id"]:
                raise mismatch()
            single = local["video_id"]
        if not found and not (local.get("session_id") or local.get("source_session_id")):
            raise missing()
        if kind == "prerecorded":
            # 导入没有独立的录制会话，只有受管 Take 清单可证明归属。
            from app.services.prerecorded_import_assets import owned_directory

            if not owned_directory(take.storage_root, take.session_dir, take.id, session_id):
                raise unavailable()
            if (local.get("source_session_type") != kind or local.get("capture_take_id") != take.id
                    or local.get("import_key") != session_id or take.status != "completed"
                    or set(local.get("registered_video_ids") or {}) != {"cam_1", "cam_2"}):
                raise mismatch()
            data = local
        registered = service._registered_inputs(take)
        mapped = {p["slot"]: p["registered_video_id"] for p in registered}
        if local.get("registered_video_ids") and mapped != local["registered_video_ids"]:
            raise unavailable()
        if slots and mapped and mapped != slots:
            raise mismatch()
        slots = mapped or slots
        for p in registered:
            if cameras.get(p["slot"]) not in (None, p["camera_id"]):
                raise mismatch()
            cameras[p["slot"]] = p["camera_id"]
    if not pending and not found and not (take and take.session_dir):
        raise missing()
    if data.get("capture_take_id") not in (None, take.id if take else None):
        raise mismatch()
    if single and set(videos) != {single}:
        raise mismatch()
    if slots and not set(videos) <= set(slots.values()):
        raise mismatch()
    if not single and not slots:
        raise mismatch()
    if any(k not in ("cam_1", "cam_2") for k in slots):
        raise mismatch()
    if slot and (len(videos) != 1 or slots.get(slot) != videos[0]):
        raise mismatch()
    if take:
        check_tracks(db, take, slots, single)
    return Registration(kind, session_id, take.id if take else None, slots, cameras, data,
                        take.session_dir if take else None, take.storage_root if take else None)


def consistent(*values):
    declared = {v for v in values if v is not None}
    if len(declared) > 1:
        raise mismatch()
    return next(iter(declared), None)


def normalize_request(payload):
    meta = payload.metadata
    binding = payload.modularRequest.source_binding if payload.modularRequest else None
    sid = consistent(payload.recording_session_id, meta.recording_session_id)
    slot = consistent(payload.camera_slot, meta.camera_slot)
    video = consistent(payload.videoId, meta.videoId)
    take = consistent(payload.capture_take_id, meta.capture_take_id, binding.take_id if binding else None)
    metadata = meta.model_copy(update=dict(recording_session_id=sid, camera_slot=slot, capture_take_id=take))
    return payload.model_copy(update=dict(recording_session_id=sid, camera_slot=slot, videoId=video, metadata=metadata))


def verify_single(payload, db=None, *, trusted_source=None):
    payload = normalize_request(payload)
    meta = payload.metadata
    if trusted_source is None and meta.capture_take_id is None and meta.recording_session_id is None:
        return payload, None
    with registry(db) as current:
        reg = registration(current, meta.recording_session_id, meta.capture_take_id, [payload.videoId],
                           meta.camera_slot, trusted_source=trusted_source)
    meta = meta.model_copy(update=dict(recording_session_id=reg.session_id, capture_take_id=reg.take_id))
    return payload.model_copy(update=dict(metadata=meta, recording_session_id=reg.session_id)), reg


def prepared_video_id(item):
    """CLI prepare-source accepts a user-supplied ID. Check the prepared media against the registry."""
    if not item.video_id:
        return None
    try:
        video = video_service.get_video(item.video_id)
        if video and video.id == item.video_id and Path(video.path).resolve() == Path(item.media_path).resolve():
            return video.id
    except Exception as exc:
        raise unavailable() from exc
    return None


def snapshot_for(reg, video_id, bindings=(), *, declared_by="web"):
    from app.services.analysis_job_record import RecordingSourceSnapshot
    if reg is None:
        return RecordingSourceSnapshot.build(kind="upload", videoId=video_id, provenance="none",
                                             declaredBy=declared_by)
    matching = [slot for slot, video in reg.slots.items() if video == video_id]
    return RecordingSourceSnapshot.build(
        kind="recording", sessionType=reg.session_type, sessionId=reg.session_id, videoId=video_id,
        captureTakeId=reg.take_id, cameraSlot=matching[0] if len(matching) == 1 and not bindings else None,
        viewBindings=bindings, declaredBy=declared_by,
        provenance="verified_internal" if declared_by == "session_stop" else "verified_declared",
    )


def source_identity_equivalent(left, right):
    return bool(left and right and left.videoId and left.identity() == right.identity())


def resolve_job_source(job, db=None, *, canonicalize=True):
    """A failed historical check is local to this candidate. Never persist a repair."""
    if getattr(job, "invalidLineage", False):
        return None
    snapshot = getattr(job, "recordingSourceSnapshot", None)
    try:
        meta = job.metadata
        sid = consistent(job.recordingSessionId, meta.recording_session_id)
        video = consistent(job.videoId, meta.videoId)
        slot = consistent(job.cameraSlot, meta.camera_slot)
        take_id = meta.capture_take_id
        if snapshot:
            if snapshot.videoId != video or (sid is not None and snapshot.sessionId != sid
                                            or take_id is not None and snapshot.captureTakeId != take_id):
                return None
            if snapshot.kind == "recording":
                if job.analysisKind == "multiview":
                    if not snapshot.viewBindings:
                        return None
                elif snapshot.viewBindings:
                    return None
                elif snapshot.cameraSlot is None and canonicalize:
                    # A previously unspecified slot may now be provable. Never
                    # rewrite the original fingerprint, or attach a later Take.
                    with registry(db) as current:
                        reg = registration(current, snapshot.sessionId, snapshot.captureTakeId, [video], slot)
                    if reg.session_type != snapshot.sessionType or reg.take_id != snapshot.captureTakeId:
                        return None
                    canonical = snapshot_for(reg, video, declared_by=snapshot.declaredBy)
                    return canonical.model_copy(update={"provenance": snapshot.provenance})
                elif slot and snapshot.cameraSlot != slot:
                    return None
            return snapshot
        if not video or not (sid or take_id):
            return None
        with registry(db) as current:
            if job.analysisKind == "multiview":
                bindings = legacy_view_bindings(job)
                if len(bindings) != 2 or not all(all(b) for b in bindings):
                    return None
                reg = registration(current, sid, take_id, [b[0] for b in bindings])
                if set(bindings) != registered_bindings(reg):
                    return None
                if not any(v == video and s == job.referenceViewId for v, s, _ in bindings):
                    return None
                return snapshot_for(reg, video, bindings, declared_by="legacy")
            reg = registration(current, sid, take_id, [video], slot)
            return snapshot_for(reg, video, declared_by="legacy")
    except (AnalysisRuntimeError, KeyError, ValueError, TypeError):
        return None


def legacy_view_bindings(job):
    """(videoId, slot, cameraId) declared by a historical multiview parent.

    Jobs created before `multiviewViews` existed (joint runs from August 2026)
    declare the same three values in `jointViewInputs`, with the slot under
    `cameraSlot`. Either list is only a declaration: the caller still requires an
    exact match with the registered bindings and never writes the result back.
    """
    if job.multiviewViews:
        return tuple((v.get("videoId"), v.get("viewId"), v.get("cameraId")) for v in job.multiviewViews)
    return tuple((v.get("videoId"), v.get("cameraSlot"), v.get("cameraId")) for v in job.jointViewInputs or ())


def created_key(job):
    from datetime import UTC, datetime
    try:
        instant = datetime.fromisoformat(job.createdAt)
        if instant.tzinfo is None:
            instant = instant.replace(tzinfo=UTC)
        return (True, instant.astimezone(UTC), job.id)
    except (ValueError, TypeError, OverflowError):
        return (False, None, job.id)


def select_candidate(candidates, source, *, db=None, all_states=False):
    import logging
    eligible = []
    for candidate in candidates:
        other = resolve_job_source(candidate, db)
        if not source_identity_equivalent(source, other):
            logging.getLogger(__name__).info("Skipped analysis candidate: source differs or unverified")
        elif not all_states and candidate.canonicalStatus not in {"queued", "running", "succeeded"}:
            logging.getLogger(__name__).info("Skipped analysis candidate: ineligible status")
        elif candidate.visibility == "public" and candidate.jobRole == "analysis":
            eligible.append(candidate)
    return max(eligible, key=created_key, default=None)


def registered_bindings(reg):
    return {(video, slot, reg.cameras.get(slot)) for slot, video in reg.slots.items()}


def verify_parent(payload, reference):
    if reference not in payload.multiview.views or payload.multiview.referenceViewId != reference.viewId:
        raise mismatch()
    meta = payload.metadata
    consistent(payload.videoId, meta.videoId, reference.videoId)
    consistent(payload.camera_slot, meta.camera_slot, reference.viewId)
    with registry() as current:
        reg = registration(current, consistent(payload.recording_session_id, meta.recording_session_id),
                           meta.capture_take_id, [v.videoId for v in payload.multiview.views])
    actual = {(v.videoId, v.viewId, v.cameraId or reg.cameras.get(v.viewId)) for v in payload.multiview.views}
    if len(payload.multiview.views) != 2 or len(actual) != 2 or actual != registered_bindings(reg) or not all(all(b) for b in actual):
        raise mismatch()
    return reg


def child_source(parent, view):
    from app.services.analysis_job_record import RecordingSourceSnapshot
    snapshot = parent.recordingSourceSnapshot
    if not snapshot or not any(v == view.videoId and s == view.viewId and c == (view.cameraId or c)
                               for v, s, c in snapshot.viewBindings):
        raise mismatch()
    return RecordingSourceSnapshot.build(
        kind="recording", sessionType=snapshot.sessionType, sessionId=snapshot.sessionId,
        videoId=view.videoId, cameraSlot=view.viewId, captureTakeId=snapshot.captureTakeId,
        provenance=snapshot.provenance, declaredBy=snapshot.declaredBy,
    )
