"""预录 Take 清单、素材投影和受管资产删除。"""

from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path
from typing import Any

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.analysis_runtime import retention
from app.core.config import Settings
from app.database import Base
from app.models.capture_take import CaptureTake, CaptureTakeStatus, SourceSessionType
from app.models.capture_track import CaptureTrack
from app.models.field_session import FieldSession
from app.models.media_fragment import MediaFragment
from app.models.timeline_event import SessionTimelineEvent
from app.models.track_finalization import TrackFinalization
from app.models.track_timeline_span import TrackTimelineSpan
from app.schemas.prerecorded_import import UpdateImportRequest
from app.services.capture_storage_service import write_json_atomic
from app.services.capture_track_service import get_tracks_for_take
from app.services.prerecorded_import_media import SLOTS, ImportErrorDetail, utc_iso
from app.services.video_service import VideoService

logger = logging.getLogger(__name__)
MARKER = ".prerecorded-import.json"
IMPORT_SOURCE = Path("metadata/import_source.json")
CAMERA_SLOTS = {
    "cam_1": {"camera_id": "imported-a", "role": "primary"},
    "cam_2": {"camera_id": "imported-b", "role": "secondary"},
}
_TAKE_CHILDREN = {
    "session_timeline_events",
    "capture_segments",
    "capture_coding_actions",
    "live_coding_states",
    "track_timeline_spans",
    "track_finalizations",
    "media_fragments",
    "capture_tracks",
}


def read_json(path: Path) -> dict[str, Any]:
    """读取清单或状态文件；磁盘离线及文件不存在时返回空对象。"""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        logger.warning("无法读取导入文件：%s", path, exc_info=True)
        return {}


def imported_takes(db: Session):
    """查询已登记完成的预录 Take。"""
    return db.query(CaptureTake).filter_by(
        source_session_type=SourceSessionType.prerecorded, status=CaptureTakeStatus.completed
    )


def get_imported_take(db: Session, take_id: str) -> CaptureTake:
    """按 ID 读取导入 Take，普通录制不进入该流程。"""
    take = imported_takes(db).filter_by(id=take_id).first()
    if take is None:
        raise ImportErrorDetail("not_found", "导入素材不存在", status=404)
    return take


def take_dir(take: CaptureTake) -> Path | None:
    """取 Take 的磁盘路径，避免将空路径解释为工作目录。"""
    return Path(take.session_dir) if take.session_dir else None


def import_sources(take: CaptureTake) -> dict[str, Any]:
    """读取两路导入来源，供幂等检查和预检使用。"""
    directory = take_dir(take)
    return read_json(directory / IMPORT_SOURCE).get("slots", {}) if directory is not None else {}


def media_available(directory: Path | None, manifest: dict) -> bool:
    """确认清单里的两路受管副本都仍存在。"""
    paths = manifest.get("associated_video_paths") or []
    if directory is None or len(paths) != 2:
        return False
    try:
        media_dir = (directory / "media").resolve()
        return all(Path(path).resolve().parent == media_dir and Path(path).is_file() for path in paths)
    except (OSError, RuntimeError, TypeError, ValueError):
        return False


def project_import(db: Session, take: CaptureTake) -> dict[str, Any]:
    """从场次记录、Take 和两份磁盘清单组装 API 素材。"""
    directory = take_dir(take)
    manifest = read_json(directory / "manifest.json") if directory is not None else {}
    provenance = read_json(directory / IMPORT_SOURCE) if directory is not None else {}
    field = db.get(FieldSession, take.field_session_id)
    sources = provenance.get("slots", {})
    source_fields = ("original_path", "file_name", "size_bytes", "mtime", "sha256", "probe")
    camera_slots = manifest.get("camera_slots") or {
        slot: {**identity, "label": label}
        for (slot, identity), label in zip(CAMERA_SLOTS.items(), ("A 机位", "B 机位"), strict=True)
    }
    registered_ids = manifest.get("registered_video_ids")
    if not registered_ids:
        registered_ids = {
            str(track.slot): track.video_id for track in get_tracks_for_take(db, take.id) if track.video_id
        }
    first_probe = sources.get("cam_1", {}).get("probe", {})
    return {
        "take_id": take.id,
        "field_session_id": take.field_session_id,
        "import_key": take.source_session_id,
        "source_session_type": "prerecorded",
        "title": manifest.get("display_title") or (field.title if field else ""),
        "display_title": manifest.get("display_title"),
        "display_date": manifest.get("display_date"),
        "venue": field.venue if field else "",
        "court_name": field.court_name if field else "",
        "match_format": field.match_format if field else "doubles",
        "capture_mode": field.capture_mode if field else "match",
        "started_at": utc_iso(take.started_at),
        "duration_sec": first_probe.get("duration_sec", (take.duration_ms or 0) / 1000),
        "fps": first_probe.get("fps"),
        "registered_video_ids": registered_ids,
        "camera_slots": camera_slots,
        "media_available": media_available(directory, manifest),
        "storage_root": take.storage_root,
        "session_dir": take.session_dir,
        "sources": {
            slot: {key: sources[slot][key] for key in source_fields if key in sources[slot]} if slot in sources else {}
            for slot in SLOTS
        },
        "imported_at": provenance.get("imported_at") or utc_iso(take.created_at),
        "created_at": utc_iso(take.created_at),
    }


def owned_directory(
    storage_root: str | None,
    session_dir: str | None,
    take_id: str,
    import_key: str,
    job_id: str | None = None,
) -> Path | None:
    """校验真实路径及归属标记，拒绝指向其它目录的符号链接。"""
    if not storage_root or not session_dir:
        return None
    try:
        captures = Path(storage_root).resolve() / "captures"
        directory = Path(session_dir)
        if directory != directory.resolve() or len(directory.relative_to(captures).parts) != 2:
            return None
        marker_file = directory / MARKER
        if marker_file.is_symlink() or not marker_file.is_file():
            return None
        marker = read_json(marker_file)
        if marker.get("capture_take_id") != take_id or marker.get("import_key") != import_key:
            return None
        if job_id is not None and marker.get("job_id") != job_id:
            return None
        return directory
    except (OSError, RuntimeError, ValueError):
        return None


def remove_owned_directory(
    storage_root: str | None,
    session_dir: str | None,
    take_id: str,
    import_key: str,
    job_id: str | None = None,
) -> None:
    """只清理具有归属标记且位于该保存位置内的 Take 目录。"""
    if not session_dir:
        return
    directory = owned_directory(storage_root, session_dir, take_id, import_key, job_id)
    if directory is None:
        logger.warning("跳过没有匹配导入标记或不在受管位置的 Take 目录：%s", session_dir)
        return
    try:
        shutil.rmtree(directory)
    except OSError:
        logger.warning("无法清理导入 Take 目录：%s", directory, exc_info=True)


def update_import(db: Session, take_id: str, request: UpdateImportRequest) -> dict:
    """原子更新两项展示字段，保留清单其它内容。"""
    take = get_imported_take(db, take_id)
    directory = owned_directory(take.storage_root, take.session_dir, take.id, take.source_session_id)
    if directory is None:
        raise ImportErrorDetail("not_found", "素材清单不可用", status=404)
    path = directory / "manifest.json"
    manifest = read_json(path)
    if not manifest or path.is_symlink():
        raise ImportErrorDetail("not_found", "素材清单不可用", status=404)
    changes = request.model_dump(exclude_unset=True)
    if changes:
        manifest.update({key: (value or "").strip() or None for key, value in changes.items()})
        write_json_atomic(path, manifest)
    return project_import(db, take)


def _analysis_reference_error() -> ImportErrorDetail:
    """统一提示调用方先移除分析引用。"""
    return ImportErrorDetail("analysis_references", "素材仍被分析任务或分析证据引用，请先删除分析结果")


def _check_analysis_jobs(settings: Settings, take: CaptureTake, video_ids: set[str]) -> None:
    """检查分析证据索引和 JobStore 中的公开及内部任务。"""
    from app.services.mock_analysis import list_analysis_jobs

    by_video = retention.references(settings, video_ids=sorted(video_ids))
    directory = take_dir(take)
    by_directory = retention.references(settings, path=directory) if directory is not None else []
    # 删除分析任务后，分析运行时仍把模块结果留作可复用缓存；没有任务再用的缓存产物不阻止删除素材。
    live_artifacts = retention.live_artifact_ids(settings)
    blocking = [
        ref
        for ref in (*by_video, *by_directory)
        if not ref.startswith("artifact:") or ref.removeprefix("artifact:") in live_artifacts
    ]
    if blocking:
        raise _analysis_reference_error()
    for job in list_analysis_jobs(include_internal=True):
        if job.videoId in video_ids or job.metadata.capture_take_id == take.id:
            raise _analysis_reference_error()
        if any(
            view.get("videoId") in video_ids or view.get("video_id") in video_ids
            for view in (*job.multiviewViews, *job.jointViewInputs)
        ):
            raise _analysis_reference_error()


def _delete_take_children(db: Session, take_id: str, track_ids: list[str]) -> None:
    """先发现外键引用，再按依赖顺序清理 Take 自有记录。"""
    targets = {
        CaptureTake.__table__.c.id: [take_id],
        CaptureTrack.__table__.c.id: track_ids,
    }
    owned_filters = {
        SessionTimelineEvent.__table__: SessionTimelineEvent.capture_take_id == take_id,
        MediaFragment.__table__: or_(
            MediaFragment.capture_take_id == take_id, MediaFragment.capture_track_id.in_(track_ids)
        ),
        TrackFinalization.__table__: TrackFinalization.capture_track_id.in_(track_ids),
    }
    spans = TrackTimelineSpan.__table__
    owned_filters[spans] = or_(
        TrackTimelineSpan.track_finalization_id.in_(
            select(TrackFinalization.id).where(owned_filters[TrackFinalization.__table__])
        ),
        TrackTimelineSpan.fragment_id.in_(select(MediaFragment.id).where(owned_filters[MediaFragment.__table__])),
    )
    for table in Base.metadata.tables.values():
        conditions = [fk.parent.in_(targets[fk.column]) for fk in table.foreign_keys if fk.column in targets]
        if not conditions:
            continue
        if table.name in _TAKE_CHILDREN:
            if table in owned_filters:
                conditions.append(owned_filters[table])
            owned_filters[table] = or_(*conditions)
        elif db.execute(select(1).select_from(table).where(or_(*conditions)).limit(1)).first() is not None:
            raise _analysis_reference_error()

    # 历史模型的 span、finalization 和 fragment 没有声明这些外键。
    db.execute(delete(spans).where(owned_filters.pop(spans)))
    for table in reversed(Base.metadata.sorted_tables):
        if table in owned_filters:
            db.execute(delete(table).where(owned_filters[table]))


def _delete_import_directory(take: CaptureTake) -> None:
    """显式删除必须清理成功。保留归属标记到最后，允许中途失败后重试。"""
    directory = owned_directory(take.storage_root, take.session_dir, take.id, take.source_session_id)
    if directory is None:
        logger.warning("跳过没有匹配导入标记或不在受管位置的 Take 目录：%s", take.session_dir)
        raise ImportErrorDetail("storage_unavailable", "无法确认素材目录，请检查保存磁盘和导入标记后重试")

    marker = directory / MARKER
    try:
        marker_data = marker.read_bytes()
        for child in directory.iterdir():
            if child == marker:
                continue
            if child.is_symlink() or not child.is_dir():
                child.unlink()
            else:
                shutil.rmtree(child)
        marker.unlink()
        try:
            directory.rmdir()
        except OSError:
            # 目录仍在时恢复标记，不重建离线目录或覆盖其它文件。
            with marker.open("xb") as stream:
                stream.write(marker_data)
            raise
    except OSError as exc:
        logger.warning("无法清理导入 Take 目录：%s", directory, exc_info=True)
        raise ImportErrorDetail("cleanup_failed", "副本未清理完成，请检查磁盘连接和写入权限后重试") from exc


def delete_import(db: Session, settings: Settings, videos: VideoService, take_id: str) -> dict[str, str]:
    """先验证数据库删除，再清理受管副本；清理失败时由会话回滚。"""
    take = get_imported_take(db, take_id)
    tracks = get_tracks_for_take(db, take.id)
    video_ids = {track.video_id for track in tracks if track.video_id}
    if len(video_ids) < len(SLOTS) and (directory := take_dir(take)) is not None:
        manifest = read_json(directory / "manifest.json")
        for value in (manifest.get("registered_video_ids") or {}).values():
            if isinstance(value, str) and value.startswith("imp-"):
                video = videos.get_video(value)
                if video is not None and Path(video.path).parent == directory / "media":
                    video_ids.add(value)
    _check_analysis_jobs(settings, take, video_ids)
    _delete_take_children(db, take.id, [track.id for track in tracks])
    field_id = take.field_session_id
    db.delete(take)
    db.flush()
    if db.query(CaptureTake.id).filter_by(field_session_id=field_id).first() is None:
        db.execute(
            delete(SessionTimelineEvent).where(
                SessionTimelineEvent.field_session_id == field_id, SessionTimelineEvent.capture_take_id.is_(None)
            )
        )
        field = db.get(FieldSession, field_id)
        if field is not None:
            db.delete(field)
    db.flush()
    _delete_import_directory(take)
    db.commit()

    for video_id in video_ids:
        videos.unregister_imported_media(video_id)
    return {"status": "deleted", "take_id": take_id}
