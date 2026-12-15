"""预录双机位导入 API 的请求与响应模型。"""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

CameraSlot = Literal["cam_1", "cam_2"]
ActiveStatus = Literal["queued", "running"]


class PickFileRequest(BaseModel):
    """选择视频及决定提示语的机位。"""

    slot: CameraSlot


class PrecheckRequest(BaseModel):
    """两路本机路径与受管副本保存位置。"""

    cam_1_path: str
    cam_2_path: str
    storage_root: str


class CameraLabels(BaseModel):
    """机位展示名称。"""

    cam_1: str = "A 机位"
    cam_2: str = "B 机位"


class StartImportRequest(PrecheckRequest):
    """预检之外的比赛信息和对调确认。"""

    title: str = Field(default="", max_length=256)
    venue: str = Field(default="", max_length=256)
    court_name: str = Field(default="", max_length=256)
    match_format: Literal["singles", "doubles"]
    capture_mode: Literal["match", "practice"] = "match"
    match_date: datetime | None = None
    camera_labels: CameraLabels = Field(default_factory=CameraLabels)
    confirm_swapped: bool = False


class UpdateImportRequest(BaseModel):
    """以空串清除展示字段，省略字段则保留原值。"""

    display_title: str | None = None
    display_date: str | None = None

    @field_validator("display_date")
    @classmethod
    def validate_display_date(cls, value: str | None) -> str | None:
        """只接收 YYYY-MM-DD 格式的有效日期。"""
        if value and date.fromisoformat(value).isoformat() != value:
            raise ValueError("展示日期必须为 YYYY-MM-DD")
        return value


class ImportIssue(BaseModel):
    """预检错误、提醒或任务失败原因。"""

    code: str
    message: str
    video_id: str | None = None
    take_id: str | None = None


class MediaProbe(BaseModel):
    """视频容器及第一路视频流的媒体摘要。"""

    container: str
    video_codec: str
    width: int
    height: int
    fps: float
    avg_frame_rate: str
    r_frame_rate: str
    variable_frame_rate: bool
    duration_sec: float
    has_audio: bool
    creation_time: str | None


class PrecheckSlot(BaseModel):
    """单机位的路径、指纹、探测结果及问题。"""

    path: str
    file_name: str = ""
    size_bytes: int = 0
    mtime: str | None = None
    fingerprint: str | None = None
    probe: MediaProbe | None = None
    errors: list[ImportIssue] = Field(default_factory=list)
    warnings: list[ImportIssue] = Field(default_factory=list)


class ImportStorage(BaseModel):
    """预检时的存储位置和空间。"""

    storage_root: str
    captures_root: str
    free_bytes: int
    required_bytes: int


class ExistingImport(BaseModel):
    """同一导入键对应的已完成素材。"""

    take_id: str


class ActiveImportJob(BaseModel):
    """预检返回的进行中任务摘要。"""

    job_id: str
    status: ActiveStatus


class ImportPrecheck(BaseModel):
    """两路只读预检结果及保存位置检查。"""

    ok: bool
    import_key: str | None
    slots: dict[CameraSlot, PrecheckSlot]
    errors: list[ImportIssue] = Field(default_factory=list)
    warnings: list[ImportIssue] = Field(default_factory=list)
    existing: ExistingImport | None = None
    active_job: ActiveImportJob | None = None
    swapped_existing_take_id: str | None = None
    storage: ImportStorage | None = None

    def public_payload(self) -> dict:
        """保留可空字段，省略无关的问题附加标识。"""
        payload = self.model_dump(mode="json")
        for scope in (payload, *payload["slots"].values()):
            for key in ("errors", "warnings"):
                for issue in scope[key]:
                    for identifier in ("video_id", "take_id"):
                        if issue[identifier] is None:
                            del issue[identifier]
        return payload


class ImportJob(BaseModel):
    """任务状态接口，过滤持久化文件中的内部恢复字段。"""

    job_id: str
    import_key: str
    status: Literal["queued", "running", "completed", "failed", "canceled", "interrupted"]
    phase: Literal["probing", "copying_cam_1", "copying_cam_2", "extracting_timing", "registering", "completed"]
    progress: float
    bytes_copied: int
    bytes_total: int
    cancel_requested: bool
    take_id: str | None
    error: dict[str, str] | None
    created_at: str
    updated_at: str
    request: StartImportRequest
