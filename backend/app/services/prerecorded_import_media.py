"""只读检查预录媒体，并把已验证的文件分块复制到受管位置。"""

from __future__ import annotations

import errno
import hashlib
import json
import math
import os
import shutil
import stat
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.schemas.prerecorded_import import ImportIssue, ImportStorage, MediaProbe, PrecheckSlot
from app.services.capture_storage_service import CaptureStorageError, validate_storage_root

CHUNK_SIZE = 1024 * 1024
FINGERPRINT_WINDOW = 8 * CHUNK_SIZE
FINGERPRINT_VERSION = "fpv1"
SLOTS = ("cam_1", "cam_2")


class ImportErrorDetail(Exception):
    """携带 API 或任务使用的机器错误码。"""

    def __init__(self, code: str, message: str, *, status: int = 409, **details: Any) -> None:
        super().__init__(message)
        self.status = status
        self.detail = {"code": code, "message": message, **details}


def utc_iso(value: datetime) -> str:
    """将数据库或探测得到的时间统一输出为 UTC ISO 时间。"""
    aware = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    return aware.isoformat().replace("+00:00", "Z")


def timestamp() -> str:
    """生成当前 UTC 时间戳。"""
    return utc_iso(datetime.now(UTC))


def fingerprint(path: Path, size: int) -> str:
    """计算 fpv1 指纹，小文件读取全文，大文件仅读首尾。"""
    digest = hashlib.sha256(f"{FINGERPRINT_VERSION}|{size}|".encode())
    with open(path, "rb") as source:
        if size <= FINGERPRINT_WINDOW * 2:
            digest.update(source.read(size))
        else:
            digest.update(source.read(FINGERPRINT_WINDOW))
            source.seek(-FINGERPRINT_WINDOW, os.SEEK_END)
            digest.update(source.read(FINGERPRINT_WINDOW))
    return digest.hexdigest()


def import_key(first: str, second: str) -> str:
    """按参考机位、辅助机位的顺序计算导入键。"""
    return hashlib.sha256(f"prerecorded.v1|{first}|{second}".encode()).hexdigest()


def run_ffprobe(path: Path) -> dict[str, Any]:
    """调用可替换的 ffprobe 入口读取媒体摘要。"""
    entries = (
        "format=format_name,duration:format_tags=creation_time:"
        "stream=index,codec_type,codec_name,width,height,avg_frame_rate,r_frame_rate,duration"
    )
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", entries, "-of", "json", str(path)],
        capture_output=True,
        check=True,
        timeout=60,
    )
    return json.loads(result.stdout)


def _rate(value: str) -> float:
    """把 ffprobe 帧率分数转换为可比较的数值。"""
    try:
        return _positive_number(float(Fraction(value)))
    except (ValueError, ZeroDivisionError, OverflowError):
        return 0.0


def _positive_number(value: Any) -> float:
    """过滤探测结果中的 N/A、非有限值和非正数。"""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return number if math.isfinite(number) and number > 0 else 0.0


def fps_differ(first: float, second: float) -> bool:
    """两路有效帧率的差值超过较大值的 1% 时给出提醒。"""
    return bool(first and second and abs(first - second) > max(first, second) * 0.01)


def _probe_summary(payload: dict[str, Any]) -> MediaProbe:
    """提取第一路视频流和容器摘要。"""
    streams = payload.get("streams", [])
    video = next((stream for stream in streams if stream.get("codec_type") == "video"), None)
    if video is None:
        raise ImportErrorDetail("no_video_stream", "文件没有视频流")
    fmt = payload.get("format", {})
    duration = _positive_number(fmt.get("duration")) or _positive_number(video.get("duration"))
    if not duration:
        raise ImportErrorDetail("duration_unreadable", "无法读取视频时长")
    avg = str(video.get("avg_frame_rate") or "0/0")
    nominal = str(video.get("r_frame_rate") or "0/0")
    creation_time = fmt.get("tags", {}).get("creation_time")
    if creation_time:
        try:
            creation_time = utc_iso(datetime.fromisoformat(creation_time))
        except (TypeError, ValueError, OverflowError):
            creation_time = None
    return MediaProbe(
        container=fmt.get("format_name") or "",
        video_codec=video.get("codec_name") or "",
        width=int(video.get("width") or 0),
        height=int(video.get("height") or 0),
        fps=_rate(avg) or _rate(nominal),
        avg_frame_rate=avg,
        r_frame_rate=nominal,
        variable_frame_rate=fps_differ(_rate(avg), _rate(nominal)),
        duration_sec=duration,
        has_audio=any(stream.get("codec_type") == "audio" for stream in streams),
        creation_time=creation_time or None,
    )


def inspect_source(raw_path: str, probe: Callable[[Path], dict] = run_ffprobe) -> PrecheckSlot:
    """检查绝对路径和文件权限，读取指纹及媒体摘要。"""
    slot = PrecheckSlot(path=raw_path)
    try:
        path = Path(raw_path).expanduser()
        if not path.is_absolute():
            raise ImportErrorDetail("path_not_found", "请输入本机视频的绝对路径")
        path = path.resolve()
        slot.path, slot.file_name = str(path), path.name
        info = path.stat()
        if not stat.S_ISREG(info.st_mode):
            raise ImportErrorDetail("not_a_file", "所选路径不是常规文件")
        slot.size_bytes = info.st_size
        slot.mtime = utc_iso(datetime.fromtimestamp(info.st_mtime, UTC))
        if not os.access(path, os.R_OK):
            raise PermissionError(path)
        slot.fingerprint = fingerprint(path, info.st_size)
    except ImportErrorDetail as exc:
        slot.errors.append(ImportIssue.model_validate(exc.detail))
    except (FileNotFoundError, NotADirectoryError, RuntimeError, ValueError):
        slot.errors.append(ImportIssue(code="path_not_found", message="找不到该视频文件，请检查绝对路径"))
    except OSError:
        slot.errors.append(ImportIssue(code="not_readable", message="无法读取该视频文件，请检查权限及磁盘连接"))
    if slot.errors:
        return slot

    try:
        summary = _probe_summary(probe(path))
    except ImportErrorDetail as exc:
        slot.errors.append(ImportIssue.model_validate(exc.detail))
        return slot
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, AttributeError, OverflowError):
        slot.errors.append(ImportIssue(code="probe_failed", message="ffprobe 无法读取该视频"))
        return slot

    slot.probe = summary
    if summary.video_codec != "h264":
        slot.warnings.append(
            ImportIssue(code="non_h264_codec", message="视频不是 H.264 编码，可能影响浏览器播放或分析")
        )
    if summary.variable_frame_rate:
        slot.warnings.append(ImportIssue(code="variable_frame_rate", message="视频为可变帧率，可能影响播放或分析"))
    return slot


def check_storage(
    raw_root: str,
    slots: dict[str, PrecheckSlot],
    settings: Settings,
    *,
    started_at: datetime | None = None,
) -> ImportStorage:
    """只读验证目标路径，按目标卷可用空间计算导入需求。"""
    try:
        root, captures = validate_storage_root(
            raw_root or None, min_free_space_bytes=0, settings=settings, read_only=True
        )
        date_dir = captures / (started_at or datetime.now(UTC)).strftime("%Y-%m-%d")
        # 拒绝经符号链接重定向的受管路径，并保护源文件所在目录的直接内容。
        if (
            captures.is_symlink()
            or date_dir.is_symlink()
            or (date_dir.exists() and (not date_dir.is_dir() or not os.access(date_dir, os.W_OK | os.X_OK)))
        ):
            raise CaptureStorageError("captures 或日期目录无效")
        source_dirs = {Path(slot.path).parent for slot in slots.values()}
        for folder in (captures, date_dir):
            if not folder.exists() and folder.parent in source_dirs:
                raise CaptureStorageError("保存位置会在源文件所在目录创建子目录，请另选保存位置")
        if date_dir in source_dirs:
            # Take 目录建在日期目录下；源文件就在日期目录里时同样会改动源目录。
            raise CaptureStorageError("保存位置会在源文件所在目录创建子目录，请另选保存位置")
        free = shutil.disk_usage(captures if captures.exists() else root).free
    except (OSError, ValueError, RuntimeError) as exc:
        raise ImportErrorDetail("storage_invalid", f"保存位置不可用：{exc}") from exc
    return ImportStorage(
        storage_root=str(root),
        captures_root=str(captures),
        free_bytes=free,
        required_bytes=sum(slot.size_bytes for slot in slots.values()) + settings.capture_min_free_space_bytes,
    )


def _file_signature(info: os.stat_result) -> tuple[int, int, int, int]:
    """记录 inode、大小和修改时间，识别复制期间的源文件替换。"""
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def copy_source(slot: PrecheckSlot, destination: Path, on_chunk: Callable[[int], None]) -> str:
    """校验并原子发布副本，返回复制时计算的完整 SHA-256。"""
    source = Path(slot.path)
    temporary = destination.with_name(destination.name + ".part")
    copied = 0
    digest = hashlib.sha256()
    try:
        with open(source, "rb") as input_file, temporary.open("xb") as output:
            initial = os.fstat(input_file.fileno())
            if (
                initial.st_size != slot.size_bytes
                or utc_iso(datetime.fromtimestamp(initial.st_mtime, UTC)) != slot.mtime
            ):
                raise ImportErrorDetail("source_changed", "源文件在预检后已变更，请重新预检")
            while chunk := input_file.read(CHUNK_SIZE):
                copied += len(chunk)
                if copied > slot.size_bytes:
                    raise ImportErrorDetail("source_changed", "源文件在复制期间已变更，请重新预检")
                output.write(chunk)
                digest.update(chunk)
                on_chunk(len(chunk))
            output.flush()
            os.fsync(output.fileno())
            if _file_signature(source.stat()) != _file_signature(initial):
                raise ImportErrorDetail("source_changed", "源文件在复制期间已变更，请重新预检")
        if copied != slot.size_bytes or temporary.stat().st_size != copied:
            raise ImportErrorDetail("copy_failed", "媒体副本大小与预检结果不一致")
        if fingerprint(temporary, copied) != slot.fingerprint:
            raise ImportErrorDetail("source_changed", "媒体副本与预检指纹不一致，请重新预检")
        os.replace(temporary, destination)
    except OSError as exc:
        if exc.errno == errno.ENOSPC:
            raise ImportErrorDetail("insufficient_space", "复制时保存位置空间不足") from exc
        if exc.filename is not None and Path(exc.filename) == source:
            raise ImportErrorDetail("source_unavailable", "复制时无法读取源文件，请检查磁盘连接") from exc
        raise ImportErrorDetail("copy_failed", f"复制视频失败：{exc}") from exc
    return digest.hexdigest()
