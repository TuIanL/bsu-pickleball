"""预录双机位导入的预检、后台任务与事务登记。"""

from __future__ import annotations

import logging
import mimetypes
import re
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import RLock
from typing import Any
from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.database import get_session_factory
from app.models.capture_take import CaptureTake
from app.models.field_session import CameraSetup, FieldSession, FieldSessionStatus
from app.schemas.prerecorded_import import (
    ActiveImportJob,
    ExistingImport,
    ImportIssue,
    ImportJob,
    ImportPrecheck,
    PrecheckRequest,
    StartImportRequest,
    UpdateImportRequest,
)
from app.services import prerecorded_import_assets as assets
from app.services.capture_storage_service import (
    CaptureStorageError,
    create_capture_storage_plan,
    validate_storage_root,
    write_json_atomic,
)
from app.services.capture_take_service import (
    create_prerecorded_take,
    generate_capture_take_id,
    get_capture_take_by_source,
)
from app.services.capture_track_service import create_track
from app.services.multiview_acceptance import materialize_registered_video_timing
from app.services.prerecorded_import_media import (
    FINGERPRINT_VERSION,
    SLOTS,
    ImportErrorDetail,
    check_storage,
    copy_source,
    fps_differ,
    import_key,
    inspect_source,
    run_ffprobe,
    timestamp,
    utc_iso,
)
from app.services.video_service import VideoService, video_service

logger = logging.getLogger(__name__)
_ACTIVE = {"queued", "running"}
_JOB_ID = re.compile(r"pimp_[0-9a-f]{12}")
_CONTENT_TYPES = {".mp4": "video/mp4", ".mov": "video/quicktime", ".m4v": "video/x-m4v"}
_PROGRESS_INTERVAL_SEC = 0.25


class _Canceled(Exception):
    """导入任务在检查点收到取消请求。"""


def _db_session() -> Session:
    """为当前请求或后台任务打开独立会话。"""
    return get_session_factory()()


class PrerecordedImportService:
    """单进程中串行执行导入，按导入键复用正在运行的任务。"""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        db_factory: Callable[[], Session] = _db_session,
        videos: VideoService = video_service,
        probe: Callable[[Path], dict] = run_ffprobe,
    ) -> None:
        self._settings = settings
        self.db = db_factory
        self.videos = videos
        self.probe = probe
        self._lock = RLock()
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="prerecorded-import")
        self._recovery: Future[None] | None = None

    @property
    def settings(self) -> Settings:
        """使用当前应用配置或调用方注入的隔离配置。"""
        return self._settings if self._settings is not None else get_settings()

    @property
    def _root(self) -> Path:
        return self.settings.resolve_path(self.settings.data_dir.expanduser()).resolve() / "prerecorded-imports"

    def defaults(self) -> dict[str, str]:
        """恢复有效的上次保存位置。"""
        last = assets.read_json(self._root / "preferences.json").get("last_storage_root")
        if isinstance(last, str) and last:
            try:
                root, captures = validate_storage_root(last, settings=self.settings, read_only=True)
                if not captures.is_symlink():
                    return {"storage_root": str(root), "source": "last_import"}
            except (OSError, ValueError, RuntimeError):
                pass
        return {"storage_root": str(self.settings.resolved_recordings_dir), "source": "default"}

    def precheck(self, request: PrecheckRequest) -> ImportPrecheck:
        """生成媒体、来源关系和存储空间的只读预检结果。"""
        slots = {
            "cam_1": inspect_source(request.cam_1_path, self.probe),
            "cam_2": inspect_source(request.cam_2_path, self.probe),
        }
        first, second = slots.values()
        key = import_key(first.fingerprint, second.fingerprint) if first.fingerprint and second.fingerprint else None
        result = ImportPrecheck(ok=False, import_key=key, slots=slots)
        if (first.fingerprint and first.fingerprint == second.fingerprint) or (
            first.path == second.path and first.file_name and second.file_name
        ):
            result.errors.append(ImportIssue(code="same_video", message="A、B 机位不能是同一段视频"))

        try:
            self._check_source_directories(result)
            result.storage = check_storage(request.storage_root, slots, self.settings)
        except ImportErrorDetail as exc:
            result.errors.append(ImportIssue.model_validate(exc.detail))
        if result.storage and result.storage.free_bytes < result.storage.required_bytes:
            result.errors.append(ImportIssue(code="insufficient_space", message="保存位置空间不足，请更换保存位置"))

        _add_pair_warnings(result)
        for video in self.videos.list_videos():
            if video.source == "prerecorded_import":
                continue
            try:
                path = str(Path(video.path).resolve())
            except (OSError, RuntimeError, ValueError):
                continue
            for slot in slots.values():
                if slot.file_name and path == slot.path:
                    slot.warnings.append(
                        ImportIssue(
                            code="already_registered_recording", message="该文件已登记为系统视频", video_id=video.id
                        )
                    )

        self._add_import_relationships(result)
        result.ok = not (result.errors or any(slot.errors for slot in slots.values()))
        return result

    def _check_source_directories(self, precheck: ImportPrecheck) -> None:
        """避免任务状态、视频登记或数据库写入源文件所在目录。"""
        root = self._root
        folders = {
            root,
            root / "jobs",
            self.videos.storage.uploads_dir,
            self.settings.resolve_path(self.settings.database_path.expanduser()).parent,
        }
        if not root.exists():
            folders.add(root.parent)
        writable_locations = {path.resolve() for path in folders}
        if any(Path(slot.path).parent in writable_locations for slot in precheck.slots.values() if slot.fingerprint):
            raise ImportErrorDetail("storage_invalid", "源文件位于系统登记目录，请选择独立目录里的原始视频")

    def _add_import_relationships(self, result: ImportPrecheck) -> None:
        first, second = result.slots.values()
        swapped_key = import_key(second.fingerprint, first.fingerprint) if result.import_key else None
        with self.db() as db:
            for take in assets.imported_takes(db).all():
                if take.source_session_id == result.import_key:
                    # 一个导入键只对应一条素材；副本所在磁盘暂时离线时也指向已有素材，
                    # 避免重复复制后在登记时撞唯一约束。
                    result.existing = ExistingImport(take_id=take.id)
                    continue
                if take.source_session_id == swapped_key:
                    result.swapped_existing_take_id = take.id
                    result.warnings.append(
                        ImportIssue(code="swapped_duplicate", message="这两段视频已按相反机位导入过", take_id=take.id)
                    )
                fingerprints = {entry.get("fingerprint") for entry in assets.import_sources(take).values()}
                for slot in result.slots.values():
                    if slot.fingerprint and slot.fingerprint in fingerprints:
                        slot.warnings.append(
                            ImportIssue(
                                code="used_in_other_import", message="该视频已被另一条导入素材使用", take_id=take.id
                            )
                        )
        with self._lock:
            active = self._active()
            if active and active["import_key"] == result.import_key:
                result.active_job = ActiveImportJob(job_id=active["job_id"], status=active["status"])

    def start(self, request: StartImportRequest) -> dict:
        """重新预检，原子地仲裁同键重试、对调和单任务互斥。"""
        precheck = self.precheck(request)
        if not precheck.ok:
            raise ImportErrorDetail("precheck_failed", "导入预检未通过", status=422, precheck=precheck.public_payload())
        if self._recovery is not None:
            self._recovery.result()
        key = precheck.import_key
        first, second = precheck.slots.values()
        with self._lock, self.db() as db:
            # 预检在锁外执行，锁内重新读取可能刚提交的 Take 和活动任务。
            existing = get_capture_take_by_source(db, "prerecorded", key)
            if existing is not None:
                return {"status": "existing", "take_id": existing.id, "job_id": None}

            active = self._active()
            if active:
                if active["import_key"] == key:
                    return {"status": "running", "job_id": active["job_id"], "take_id": None}
                raise ImportErrorDetail("import_in_progress", "另一组双机位视频正在导入", job_id=active["job_id"])

            swapped = get_capture_take_by_source(db, "prerecorded", import_key(second.fingerprint, first.fingerprint))
            if swapped and not request.confirm_swapped:
                raise ImportErrorDetail("swapped_requires_confirmation", "请确认按相反机位导入", take_id=swapped.id)

            now = timestamp()
            job_id = f"pimp_{uuid4().hex[:12]}"
            job = {
                "job_id": job_id,
                "import_key": key,
                "status": "queued",
                "phase": "probing",
                "progress": 0.0,
                "bytes_copied": 0,
                "bytes_total": first.size_bytes + second.size_bytes,
                "cancel_requested": False,
                "take_id": None,
                "error": None,
                "created_at": now,
                "updated_at": now,
                "request": request.model_dump(mode="json"),
            }
            write_json_atomic(self._job_path(job_id), job)
            self._worker.submit(self._run, job_id, request, precheck)
        return {"status": "running", "job_id": job_id, "take_id": None}

    def _job_path(self, job_id: str) -> Path:
        if not _JOB_ID.fullmatch(job_id):
            raise ImportErrorDetail("not_found", "导入任务不存在", status=404)
        return self._root / "jobs" / f"{job_id}.json"

    def _job(self, job_id: str) -> dict:
        job = assets.read_json(self._job_path(job_id))
        if not job:
            raise ImportErrorDetail("not_found", "导入任务不存在", status=404)
        return job

    def _jobs(self):
        for path in (self._root / "jobs").glob("pimp_*.json"):
            job = assets.read_json(path)
            if _JOB_ID.fullmatch(path.stem) and job.get("job_id") == path.stem:
                yield job

    def _active(self) -> dict | None:
        return next((job for job in self._jobs() if job["status"] in _ACTIVE), None)

    def _update(self, job_id: str, **values: Any) -> dict:
        with self._lock:
            job = self._job(job_id)
            job.update(values, updated_at=timestamp())
            write_json_atomic(self._job_path(job_id), job)
            return job

    def active_job(self) -> ImportJob | None:
        """查询仍在排队或运行中的任务。"""
        with self._lock:
            job = self._active()
            return ImportJob.model_validate(job) if job else None

    def get_job(self, job_id: str) -> ImportJob:
        """读取任务状态与公开进度。"""
        return ImportJob.model_validate(self._job(job_id))

    def cancel(self, job_id: str) -> ImportJob:
        """记录取消请求，已结束的任务原样返回。"""
        with self._lock:
            job = self._job(job_id)
            if job["status"] in _ACTIVE and not job["cancel_requested"]:
                job = self._update(job_id, cancel_requested=True)
            return ImportJob.model_validate(job)

    def _checkpoint(self, job_id: str) -> None:
        if self._job(job_id)["cancel_requested"]:
            raise _Canceled

    def _run(self, job_id: str, request: StartImportRequest, precheck: ImportPrecheck) -> None:
        """执行导入并按事务提交状态决定是否回滚文件与登记。"""
        committed = False
        hashes: dict[str, str] = {}
        try:
            self._checkpoint(job_id)
            take_id = generate_capture_take_id()
            now = datetime.now(UTC)
            directory_name = f"take_import_{now:%Y%m%d_%H%M%S}_{uuid4().hex[:6]}"
            storage = check_storage(precheck.storage.storage_root, precheck.slots, self.settings, started_at=now)
            if storage.free_bytes < storage.required_bytes:
                raise ImportErrorDetail("insufficient_space", "保存位置空间不足，请更换保存位置")
            directory = Path(storage.captures_root) / now.strftime("%Y-%m-%d") / directory_name
            video_ids = {slot: f"imp-{uuid4().hex[:10]}" for slot in SLOTS}
            destinations = {
                slot: directory / "media" / (slot + Path(source.file_name).suffix.lower())
                for slot, source in precheck.slots.items()
            }
            # 先持久化所有归属信息，便于恢复处在任意登记步骤的任务。
            self._update(
                job_id,
                status="running",
                capture_take_id=take_id,
                storage_root=storage.storage_root,
                session_dir=str(directory),
                managed_paths={k: str(v) for k, v in destinations.items()},
                registered_video_ids=video_ids,
            )
            marker = {
                "job_id": job_id,
                "import_key": precheck.import_key,
                "capture_take_id": take_id,
                "status": "running",
            }
            try:
                create_capture_storage_plan(
                    directory_name,
                    storage.storage_root,
                    started_at=now,
                    settings=self.settings,
                    directory_marker=(assets.MARKER, marker),
                )
            except CaptureStorageError as exc:
                raise ImportErrorDetail("storage_invalid", str(exc)) from exc

            byte_count = 0
            bytes_total = sum(source.size_bytes for source in precheck.slots.values())
            last_report = 0.0

            def report_chunk(size: int) -> None:
                nonlocal byte_count, last_report
                self._checkpoint(job_id)
                byte_count += size
                now_mono = time.monotonic()
                # 大文件有上千个分块：进度文件限频写入，复制结束时总会写最后一次。
                if now_mono - last_report < _PROGRESS_INTERVAL_SEC and byte_count < bytes_total:
                    return
                last_report = now_mono
                progress = min(0.8, 0.8 * byte_count / bytes_total)
                self._update(job_id, bytes_copied=byte_count, progress=progress)

            for slot, path in destinations.items():
                self._checkpoint(job_id)
                self._update(job_id, phase=f"copying_{slot}")
                hashes[slot] = copy_source(precheck.slots[slot], path, report_chunk)

            self._update(job_id, phase="extracting_timing", progress=0.8)
            sidecars = {}
            for count, (slot, path) in enumerate(destinations.items(), start=1):
                self._checkpoint(job_id)
                result = materialize_registered_video_timing(path, slot=slot)
                self._checkpoint(job_id)
                if result.status != "ready" or result.timing_authority != "source_pts":
                    raise ImportErrorDetail(
                        "timing_unavailable", f"{slot} 无法提取有效的源帧时间：{result.reason or ''}"
                    )
                sidecars[slot] = str(result.sidecar_path)
                self._update(job_id, progress=0.8 + count * 0.075)

            self._update(job_id, phase="registering", progress=0.95)
            take, field = _new_records(request, take_id, precheck, storage.storage_root, directory)
            camera_slots = {
                slot: {**identity, "label": getattr(request.camera_labels, slot)}
                for slot, identity in assets.CAMERA_SLOTS.items()
            }
            _write_manifests(
                directory,
                take,
                field,
                request,
                precheck,
                job_id,
                destinations,
                video_ids,
                camera_slots,
                hashes,
                utc_iso(now),
            )
            for slot, path in destinations.items():
                self._checkpoint(job_id)
                source = precheck.slots[slot]
                content_type = _CONTENT_TYPES.get(path.suffix) or mimetypes.guess_type(path.name)[0]
                self.videos.register_imported_media(
                    path,
                    source.file_name,
                    source.size_bytes,
                    content_type=content_type or "application/octet-stream",
                    video_id=video_ids[slot],
                    generate_cover=False,
                )

            with self.db() as db:
                db.add(field)
                db.flush()
                create_prerecorded_take(db, **take)
                for slot, identity in assets.CAMERA_SLOTS.items():
                    create_track(
                        db,
                        capture_take_id=take_id,
                        slot=slot,
                        **identity,
                        video_id=video_ids[slot],
                        timing_authority="source_pts",
                        timing_sidecar_path=sidecars[slot],
                    )
                with self._lock:
                    self._checkpoint(job_id)
                    db.commit()
                    committed = True
                    _write_completed_marker(directory, marker)
                    try:
                        write_json_atomic(self._root / "preferences.json", {"last_storage_root": storage.storage_root})
                    except OSError:
                        logger.warning("无法保存上次导入位置", exc_info=True)
                    for path in destinations.values():
                        self.videos.schedule_imported_poster(path)
                    self._complete(job_id, take_id)

        except _Canceled:
            self._discard_attempt(self._job(job_id))
            self._update(job_id, status="canceled")
        except IntegrityError as exc:
            if committed:
                logger.exception("导入已提交，但任务状态更新失败：%s", job_id)
                return
            self._discard_attempt(self._job(job_id))
            try:
                other = self._recover_unique_conflict(precheck.import_key, exc, hashes)
            except (IntegrityError, ImportErrorDetail) as conflict:
                self._fail(job_id, conflict)
            else:
                self._complete(job_id, other)
        except Exception as exc:
            if committed:
                logger.exception("导入已提交，但任务状态更新失败：%s", job_id)
                return
            self._discard_attempt(self._job(job_id))
            self._fail(job_id, exc)

    def _recover_unique_conflict(self, key: str, exc: IntegrityError, hashes: dict[str, str]) -> str:
        # Flush 失败后会话已关闭。用新的事务读取唯一约束的胜出者。
        if "uq_take_source" not in str(exc.orig) and (
            "capture_takes.source_session_type, capture_takes.source_session_id" not in str(exc.orig)
        ):
            raise exc
        with self.db() as db:
            existing = get_capture_take_by_source(db, "prerecorded", key)
            if existing:
                sources = assets.import_sources(existing)
                if all(sources.get(slot, {}).get("sha256") == hashes[slot] for slot in SLOTS):
                    return existing.id
                raise ImportErrorDetail("fingerprint_collision", "同一导入键对应不同内容，无法登记")
        raise exc

    def _discard_attempt(self, job: dict) -> None:
        for slot, video_id in job.get("registered_video_ids", {}).items():
            path = job.get("managed_paths", {}).get(slot)
            if path:
                try:
                    self.videos.unregister_imported_media(video_id, expected_path=Path(path))
                except (OSError, ValueError):
                    logger.warning("无法撤销导入视频登记：%s", video_id, exc_info=True)
        assets.remove_owned_directory(
            job.get("storage_root"),
            job.get("session_dir"),
            job.get("capture_take_id"),
            job["import_key"],
            job["job_id"],
        )

    def _fail(self, job_id: str, exc: Exception) -> None:
        if isinstance(exc, ImportErrorDetail):
            detail = exc.detail
        else:
            logger.error("导入任务失败：%s", job_id, exc_info=exc)
            detail = {"code": "import_failed", "message": "导入失败，请查看后端日志后重试"}
        self._update(job_id, status="failed", error=detail)

    def _complete(self, job_id: str, take_id: str) -> None:
        self._update(job_id, status="completed", phase="completed", progress=1.0, take_id=take_id, error=None)

    def start_recovery(self) -> None:
        """启动时异步恢复持久化任务，导入提交会等待恢复结束。"""
        with self._lock:
            if self._recovery is None or self._recovery.done():
                self._recovery = self._worker.submit(self.recover_jobs)

    def recover_jobs(self) -> None:
        """处理重启前的任务，优先保留已提交的数据库记录和媒体。"""
        with self._lock, self.db() as db:
            for job in self._jobs():
                if job["status"] not in _ACTIVE:
                    continue
                try:
                    existing = get_capture_take_by_source(db, "prerecorded", job["import_key"])
                    if existing is not None:
                        if existing.id == job.get("capture_take_id") and existing.session_dir:
                            directory = assets.owned_directory(
                                existing.storage_root,
                                existing.session_dir,
                                existing.id,
                                existing.source_session_id,
                                job["job_id"],
                            )
                            if directory is not None:
                                _write_completed_marker(directory, assets.read_json(directory / assets.MARKER))
                        self._complete(job["job_id"], existing.id)
                    else:
                        self._discard_attempt(job)
                        self._update(
                            job["job_id"],
                            status="interrupted",
                            error={"code": "interrupted", "message": "后端重启中断了导入，请重新导入"},
                        )
                except (OSError, ValueError):
                    logger.warning("无法恢复导入任务：%s", job["job_id"], exc_info=True)

    def list_imports(self) -> list[dict]:
        """按比赛开始时间倒序列出已完成导入的素材。"""
        with self.db() as db:
            takes = assets.imported_takes(db).order_by(CaptureTake.started_at.desc(), CaptureTake.id).all()
            return [assets.project_import(db, take) for take in takes]

    def get_import(self, take_id: str) -> dict:
        """读取导入素材详情。"""
        with self.db() as db:
            return assets.project_import(db, assets.get_imported_take(db, take_id))

    def update_import(self, take_id: str, request: UpdateImportRequest) -> dict:
        """串行更新导入展示字段。"""
        with self._lock, self.db() as db:
            return assets.update_import(db, take_id, request)

    def delete_import(self, take_id: str) -> dict:
        """串行执行分析引用检查、删除和清理。"""
        with self._lock, self.db() as db:
            return assets.delete_import(db, self.settings, self.videos, take_id)


def _add_pair_warnings(result: ImportPrecheck) -> None:
    first, second = (slot.probe for slot in result.slots.values())
    if first is None or second is None:
        return
    delta = abs(first.duration_sec - second.duration_sec)
    if delta > 10 and delta > max(first.duration_sec, second.duration_sec) * 0.05:
        result.warnings.append(
            ImportIssue(code="duration_mismatch", message=f"两路时长相差 {delta:.1f} 秒，请确认是同一场比赛")
        )
    if (first.width, first.height) != (second.width, second.height):
        result.warnings.append(ImportIssue(code="resolution_mismatch", message="两路视频的分辨率不同"))
    if fps_differ(first.fps, second.fps):
        result.warnings.append(ImportIssue(code="fps_mismatch", message="两路视频的帧率不同"))


def _new_records(
    request: StartImportRequest, take_id: str, precheck: ImportPrecheck, storage_root: str, directory: Path
) -> tuple[dict, FieldSession]:
    """生成场次和 Take 的登记字段，共用比赛开始时间和参考机位时长。"""
    first = precheck.slots["cam_1"]
    started_at = request.match_date or datetime.fromisoformat(first.probe.creation_time or first.mtime)
    started_at = started_at.replace(tzinfo=UTC) if started_at.tzinfo is None else started_at.astimezone(UTC)
    # 后端跑在用户本机：默认标题里的日期按本机时区，和比赛库卡片显示的日期一致。
    date_label = started_at.astimezone().date().isoformat()
    ended_at = started_at + timedelta(seconds=first.probe.duration_sec)
    location = request.venue.strip() or request.court_name.strip()
    fallback_title = f"{location} {date_label} 导入" if location else f"双机位导入 {date_label}"
    field = FieldSession(
        id=f"fs_{uuid4().hex[:12]}",
        title=(request.title.strip() or fallback_title)[:256],
        venue=request.venue,
        court_name=request.court_name,
        capture_mode=request.capture_mode,
        match_format=request.match_format,
        camera_setup=CameraSetup.dual,
        status=FieldSessionStatus.completed,
        started_at=started_at,
        ended_at=ended_at,
    )
    take = {
        "take_id": take_id,
        "field_session_id": field.id,
        "import_key": precheck.import_key,
        "started_at": started_at,
        "ended_at": ended_at,
        "duration_ms": round(first.probe.duration_sec * 1000),
        "storage_root": storage_root,
        "session_dir": str(directory),
    }
    return take, field


def _write_manifests(
    directory: Path,
    take: dict,
    field: FieldSession,
    request: StartImportRequest,
    precheck: ImportPrecheck,
    job_id: str,
    destinations: dict,
    video_ids: dict,
    camera_slots: dict,
    hashes: dict,
    created_at: str,
) -> None:
    """先写原始来源和 Take 清单，再发布视频登记。"""
    source_slots = {}
    for slot, source in precheck.slots.items():
        source_slots[slot] = {
            "original_path": source.path,
            "file_name": source.file_name,
            "size_bytes": source.size_bytes,
            "mtime": source.mtime,
            "fingerprint": source.fingerprint,
            "sha256": hashes[slot],
            "probe": source.probe.model_dump(mode="json"),
            "managed_path": str(destinations[slot]),
            "video_id": video_ids[slot],
        }
    write_json_atomic(
        directory / assets.IMPORT_SOURCE,
        {
            "schema_version": "prerecorded_import_source.v1",
            "fingerprint_version": FINGERPRINT_VERSION,
            "import_key": take["import_key"],
            "job_id": job_id,
            "imported_at": timestamp(),
            "field_session_id": field.id,
            "capture_take_id": take["take_id"],
            "slots": source_slots,
            "request": request.model_dump(
                mode="json",
                include={
                    "title",
                    "venue",
                    "court_name",
                    "match_format",
                    "capture_mode",
                    "match_date",
                },
            ),
        },
    )
    write_json_atomic(
        directory / "manifest.json",
        {
            "schema_version": "capture_manifest.v1",
            "capture_take_id": take["take_id"],
            "source_session_type": "prerecorded",
            "source_session_id": take["import_key"],
            "import_key": take["import_key"],
            "capture_mode": "dual",
            "status": "completed",
            "storage_root": take["storage_root"],
            "session_dir": str(directory),
            "associated_video_paths": [str(path) for path in destinations.values()],
            "registered_video_ids": video_ids,
            "camera_slots": camera_slots,
            "display_title": None,
            "display_date": None,
            "created_at": created_at,
        },
    )


def _write_completed_marker(directory: Path, marker: dict) -> None:
    """标明 Take 已提交，数据库仍是恢复时的权威。"""
    try:
        write_json_atomic(directory / assets.MARKER, {**marker, "status": "completed"})
    except OSError:
        logger.warning("无法更新导入 Take 标记：%s", directory, exc_info=True)


prerecorded_import_service = PrerecordedImportService()
