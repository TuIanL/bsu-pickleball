"""
Field Session API 路由 (/api/field-sessions)
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.camera.session_service import session_service
from app.camera.sync_recorder_service import sync_recording_service
from app.database import get_db
from app.models.field_session import FieldSession, FieldSessionStatus
from app.schemas.field_session import (
    FieldSessionCreate,
    FieldSessionDeleteResult,
    FieldSessionDetail,
    FieldSessionSummary,
    FieldSessionUpdate,
)
from app.services.field_session_service import (
    FIELD_SESSION_ORIGIN_CAPTURE,
    archive_field_session,
    complete_field_session,
    create_field_session,
    field_session_has_prerecorded_takes,
    field_session_origins,
    get_field_session,
    list_field_sessions,
    start_field_session,
    update_field_session,
)

router = APIRouter(prefix="/api/field-sessions", tags=["field-sessions"])


def _detail(db: Session, field_session: FieldSession) -> FieldSessionDetail:
    """序列化详情并附上派生来源。"""
    origin = field_session_origins(db, [field_session.id]).get(field_session.id, FIELD_SESSION_ORIGIN_CAPTURE)
    return FieldSessionDetail.model_validate(field_session).model_copy(update={"origin": origin})


@router.post("", response_model=FieldSessionDetail, status_code=201)
def create(payload: FieldSessionCreate, db: Session = Depends(get_db)) -> FieldSessionDetail:
    """创建 Field Session"""
    try:
        return _detail(db, create_field_session(db, payload))
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@router.get("", response_model=list[FieldSessionSummary])
def list_all(
    status: str | None = Query(default=None),
    capture_mode: str | None = Query(default=None),
    match_format: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[FieldSessionSummary]:
    """列出 Field Session"""
    sessions = list_field_sessions(
        db, status=status, capture_mode=capture_mode, match_format=match_format, limit=limit, offset=offset
    )
    origins = field_session_origins(db, [s.id for s in sessions])
    return [
        FieldSessionSummary.model_validate(s).model_copy(
            update={"origin": origins.get(s.id, FIELD_SESSION_ORIGIN_CAPTURE)}
        )
        for s in sessions
    ]


@router.get("/{field_session_id}", response_model=FieldSessionDetail)
def get_detail(field_session_id: str, db: Session = Depends(get_db)) -> FieldSessionDetail:
    """获取 Field Session 详情"""
    fs = get_field_session(db, field_session_id)
    if fs is None:
        raise HTTPException(status_code=404, detail=f"Field Session {field_session_id} 不存在")
    return _detail(db, fs)


@router.patch("/{field_session_id}", response_model=FieldSessionDetail)
def update(field_session_id: str, payload: FieldSessionUpdate, db: Session = Depends(get_db)) -> FieldSessionDetail:
    """更新 Field Session 元数据"""
    try:
        fs = update_field_session(db, field_session_id, payload)
    except ValueError as e:
        raise HTTPException(status_code=409 if "进行中" in str(e) else 422, detail=str(e)) from e
    if fs is None:
        raise HTTPException(status_code=404, detail=f"Field Session {field_session_id} 不存在")
    return _detail(db, fs)


@router.post("/{field_session_id}/start", response_model=FieldSessionDetail)
def start(field_session_id: str, db: Session = Depends(get_db)) -> FieldSessionDetail:
    """开始 Field Session (planned -> live)"""
    try:
        fs = start_field_session(db, field_session_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if fs is None:
        raise HTTPException(status_code=404, detail=f"Field Session {field_session_id} 不存在")
    return _detail(db, fs)


@router.post("/{field_session_id}/complete", response_model=FieldSessionDetail)
def complete(field_session_id: str, db: Session = Depends(get_db)) -> FieldSessionDetail:
    """完成 Field Session (planned/live -> completed)"""
    try:
        fs = complete_field_session(db, field_session_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if fs is None:
        raise HTTPException(status_code=404, detail=f"Field Session {field_session_id} 不存在")
    return _detail(db, fs)


@router.post("/{field_session_id}/archive", response_model=FieldSessionDetail)
def archive(field_session_id: str, db: Session = Depends(get_db)) -> FieldSessionDetail:
    """归档 Field Session (completed -> archived)"""
    try:
        fs = archive_field_session(db, field_session_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if fs is None:
        raise HTTPException(status_code=404, detail=f"Field Session {field_session_id} 不存在")
    return _detail(db, fs)


@router.delete("/{field_session_id}", response_model=FieldSessionDeleteResult)
def delete(field_session_id: str, db: Session = Depends(get_db)) -> FieldSessionDeleteResult:
    """删除 Field Session。有视频的录制会被保护，无视频的孤立数据将级联清理。"""
    fs = db.query(FieldSession).filter(FieldSession.id == field_session_id).first()
    if fs is None:
        raise HTTPException(status_code=404, detail=f"Field Session {field_session_id} 不存在")
    if fs.status == FieldSessionStatus.live:
        raise HTTPException(status_code=409, detail="采集任务进行中，无法删除")
    if field_session_has_prerecorded_takes(db, field_session_id):
        # 级联删除只清数据库，会留下导入素材的受管副本和视频登记；必须走导入素材删除接口。
        raise HTTPException(
            status_code=409,
            detail="该场次包含导入的双机位素材，请到比赛库删除导入素材",
        )

    # 收集关联录制
    recordings = session_service.list_sessions(field_session_id=field_session_id)
    sync_recordings = sync_recording_service.list_sessions(field_session_id=field_session_id)

    # 录制记录本身就是任务数据，删除 Field Session 前必须先显式删除录制。
    has_video = bool(recordings or sync_recordings)

    if has_video:
        raise HTTPException(
            status_code=409,
            detail="采集任务下存在已录制视频，请先删除视频再删除任务",
        )

    # 无视频 → 级联删除
    from app.services.field_session_service import cascade_delete_field_session

    cascade_delete_field_session(db, field_session_id, recordings, sync_recordings)

    return FieldSessionDeleteResult(id=field_session_id, status="deleted", detail="采集任务已删除")
