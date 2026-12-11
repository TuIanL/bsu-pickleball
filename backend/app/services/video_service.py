"""视频上传服务 —— 保存上传视频文件并在内存中维护 MVP 元数据。

职责：
- 接收前端传来的上传视频，流式写入磁盘（支持大文件，分块读写）；
- 用一个全局字典 `VIDEOS` 在内存里缓存"video_id → 元数据"；
- 同时把元数据落到磁盘 JSON，便于程序重启后还能找回。

这里只管"视频文件本身和它的基本信息"，不负责分析。
"""

from __future__ import annotations

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from uuid import uuid4

from fastapi import UploadFile

from app.core.config import get_settings
from app.schemas.video import VideoMetadata
from app.services.cover_poster import generate_poster
from app.services.storage_service import StorageService

# 允许上传的视频后缀白名单（不在里面的直接报错，避免乱传文件）
SUPPORTED_VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}
# 内存中的视频元数据缓存：video_id -> VideoMetadata
VIDEOS: dict[str, VideoMetadata] = {}
_REGISTRY_LOCK = RLock()


class UnsupportedVideoError(ValueError):
    # 自定义异常：用于表示"视频格式不支持"。继承自 ValueError，方便上层捕获。
    pass


class UploadSizeExceededError(ValueError):
    """Raised when an upload exceeds the configured byte limit."""


class EmptyUploadError(ValueError):
    """Raised when an upload contains no media bytes."""


_POSTER_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="pickleball-poster")
logger = logging.getLogger(__name__)


class VideoService:
    """保存上传的源视频，并在内存中维护 MVP 阶段的元数据。"""

    def __init__(self, storage: StorageService | None = None) -> None:
        # 没传存储服务就新建一个
        self.storage = storage or StorageService()

    async def save_upload(self, upload: UploadFile) -> VideoMetadata:
        # 异步保存前端上传的视频文件。
        # UploadFile 是 FastAPI 提供的类型，表示一个上传的文件流。
        # 1) 取原始文件名，转小写得到后缀（如 .mp4）
        original_name = upload.filename or "uploaded-video"
        suffix = Path(original_name).suffix.lower()

        # 2) 后缀不在白名单就抛异常
        if suffix not in SUPPORTED_VIDEO_SUFFIXES:
            raise UnsupportedVideoError(f"Unsupported video type: {suffix or 'unknown'}")

        # 3) 生成一个唯一的 video_id，拼出目标文件路径
        video_id = f"video-{uuid4().hex[:10]}"
        destination = self.storage.uploads_dir / f"{video_id}{suffix}"
        temporary = destination.with_name(f".{destination.name}.part")
        size = 0

        try:
            # 4) 以临时文件流式接收，达到上限立即清理，避免失败内容进入正式目录。
            with temporary.open("wb") as output:
                while chunk := await upload.read(1024 * 1024):
                    size += len(chunk)
                    if size > get_settings().max_upload_bytes:
                        raise UploadSizeExceededError(
                            f"upload exceeds {get_settings().max_upload_bytes} bytes"
                        )
                    output.write(chunk)
            if size == 0:
                raise EmptyUploadError("uploaded video is empty")
            temporary.replace(destination)
        except BaseException:
            temporary.unlink(missing_ok=True)
            destination.unlink(missing_ok=True)
            raise

        # 5) 组装元数据对象（记录 id、原始文件名、类型、大小、路径、上传时间）
        metadata = VideoMetadata(
            id=video_id,
            original_filename=original_name,
            content_type=upload.content_type,
            size_bytes=size,
            path=str(destination),
            uploaded_at=datetime.now(UTC),
        )
        # 6) 写入内存缓存 + 落盘 JSON.  If registration fails, remove the
        # media file as well so a partial upload never becomes an orphan.
        metadata_path = self.storage.video_metadata_path(video_id)
        try:
            VIDEOS[video_id] = metadata
            self.storage.write_json(metadata_path, metadata.model_dump(mode="json"))
        except Exception:
            VIDEOS.pop(video_id, None)
            metadata_path.unlink(missing_ok=True)
            destination.unlink(missing_ok=True)
            raise
        # 7) 预生成封面 poster（非阻断：失败仅告警，不影响上传）
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(_POSTER_EXECUTOR, generate_poster, destination)
        return metadata

    def register_recording(
        self,
        file_path: Path,
        original_filename: str,
        file_size: int,
        *,
        video_id: str | None = None,
    ) -> str:
        # 登记一个"由摄像头录制产生"的视频（不是前端上传的）。
        # 与 save_upload 的区别：文件已经在磁盘上，这里只是登记元数据。
        # 恢复已持久化的录制会话时复用原 ID，避免重启后会话快照指向孤儿 ID。
        video_id = video_id or f"rec-{uuid4().hex[:10]}"
        metadata = VideoMetadata(
            id=video_id,
            original_filename=original_filename,
            content_type="video/mp4",
            size_bytes=file_size,
            path=str(file_path),
            uploaded_at=datetime.now(UTC),
            source="recording",  # 标记来源为"录制"
        )
        VIDEOS[video_id] = metadata
        self.storage.write_json(
            self.storage.video_metadata_path(video_id),
            metadata.model_dump(mode="json"),
        )
        # 预生成封面 poster（非阻断：失败仅告警，不影响录制登记）
        _POSTER_EXECUTOR.submit(generate_poster, Path(file_path))
        return video_id

    def register_imported_media(
        self,
        file_path: Path,
        original_filename: str,
        file_size: int,
        *,
        content_type: str,
        video_id: str | None = None,
        generate_cover: bool = True,
    ) -> str:
        """登记已写好的受管副本，可由导入任务在事务提交后再安排封面。"""
        video_id = video_id or f"imp-{uuid4().hex[:10]}"
        metadata = VideoMetadata(
            id=video_id,
            original_filename=original_filename,
            content_type=content_type,
            size_bytes=file_size,
            path=str(file_path),
            uploaded_at=datetime.now(UTC),
            source="prerecorded_import",
        )
        with _REGISTRY_LOCK:
            if self.get_video(video_id) is not None:
                raise ValueError(f"导入视频 ID 已登记：{video_id}")
            self.storage.write_json_atomic(self.storage.video_metadata_path(video_id), metadata.model_dump(mode="json"))
            VIDEOS[video_id] = metadata
        if generate_cover:
            self.schedule_imported_poster(file_path)
        return video_id

    @staticmethod
    def schedule_imported_poster(file_path: Path) -> None:
        """异步生成导入副本的封面，失败沿用视频流封面的回退规则。"""
        try:
            _POSTER_EXECUTOR.submit(generate_poster, file_path)
        except RuntimeError:
            logger.warning("无法安排导入视频封面：%s", file_path, exc_info=True)

    def unregister_imported_media(self, video_id: str, *, expected_path: Path | None = None) -> None:
        """仅撤销导入视频登记，可按副本路径验证归属。"""
        with _REGISTRY_LOCK:
            metadata = self.get_video(video_id)
            if metadata is None or metadata.source != "prerecorded_import":
                return
            if expected_path is not None and Path(metadata.path) != expected_path:
                return
            self.storage.video_metadata_path(video_id).unlink(missing_ok=True)
            VIDEOS.pop(video_id, None)

    def get_video(self, video_id: str) -> VideoMetadata | None:
        # 读取登记与撤销串行，避免删除后把旧 JSON 重新载入缓存。
        with _REGISTRY_LOCK:
            cached = VIDEOS.get(video_id)
            if cached is not None:
                return cached

            path = self.storage.video_metadata_path(video_id)
            if not path.exists():
                return None

            metadata = VideoMetadata.model_validate(self.storage.read_json(path))
            VIDEOS[video_id] = metadata
            return metadata

    def get_available_video(self, video_id: str | None) -> VideoMetadata | None:
        """Return metadata only when the referenced media file is currently readable."""
        if not video_id:
            return None
        metadata = self.get_video(video_id)
        if metadata is None:
            return None
        path = Path(metadata.path)
        try:
            if not path.is_file() or path.stat().st_size <= 0:
                return None
        except OSError:
            return None
        return metadata

    def update_video(
        self,
        video_id: str,
        *,
        display_title: str | None = None,
        display_date: datetime | None = None,
    ) -> VideoMetadata | None:
        """更新视频的用户自定义显示元数据（Library 卡片内联编辑真源）。

        - `display_title` / `display_date` 传空值（空串 / None）表示撤销覆盖，回退到派生值。
        - 更新成功后同时写内存缓存与磁盘 JSON，保证重启后可找回。
        """
        metadata = self.get_video(video_id)
        if metadata is None:
            return None

        # 空串/None 一律视为「撤销覆盖」→ 归一化为 None
        new_title = (display_title or "").strip() or None
        new_date = display_date

        if new_title != metadata.display_title:
            metadata.display_title = new_title
        if new_date != metadata.display_date:
            metadata.display_date = new_date

        if new_title is None and new_date is None:
            # 没有实际改动时直接返回当前元数据（不写盘）
            return metadata

        VIDEOS[video_id] = metadata
        self.storage.write_json(
            self.storage.video_metadata_path(video_id),
            metadata.model_dump(mode="json"),
        )
        return metadata

    def list_videos(self) -> list[VideoMetadata]:
        """Return every registered video (disk-persisted metadata + memory cache).

        Disk JSON files are the source of truth after a restart; the in-memory
        cache may additionally hold newer entries not yet flushed.  Malformed
        or unrelated JSON files are skipped silently.
        """
        result: dict[str, VideoMetadata] = {}
        for path in self.storage.uploads_dir.glob("*.json"):
            try:
                payload = self.storage.read_json(path)
                metadata = VideoMetadata.model_validate(payload)
                result[metadata.id] = metadata
            except Exception:  # noqa: BLE001
                continue
        result.update(VIDEOS)
        return list(result.values())


# 全局单例：整个进程共用一个 VideoService（MVP 阶段足够）
video_service = VideoService()
