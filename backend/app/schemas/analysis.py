"""
分析任务相关的 Pydantic 数据模型 —— 任务创建、状态追踪、报告结构等。

本文件是整个"分析任务"业务的核心数据契约：
- 任务的生命周期（创建→排队→处理→完成/失败/取消）与阶段（stages）
- 任务摘要（Summary）返回给前端轮询进度
- 最终给用户的"分析报告"（Report）及其中各类可视化/诊断/训练建议结构
"""

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas.performance_insights import ReportPerformanceInsights
from app.schemas.rally_context import RosterConfirmationRequest
from app.analysis_runtime.contracts import AnalysisRequest, NodeRun

# 比赛制式
MatchFormat = Literal["singles", "doubles"]

# 趋势方向：上升 / 下降 / 持平
TrendDirection = Literal["up", "down", "steady"]
# 报告类型：运动表现 / 诊断
ReportType = Literal["movement", "diagnosis", "performance"]
# 洞察语气：优势 / 风险 / 错误 / 训练
InsightTone = Literal["advantage", "risk", "error", "training"]
# 任务业务状态
AnalysisJobStatus = Literal["uploaded", "queued", "processing", "failed", "completed", "canceled", "interrupted"]
# 任务规范化状态（前端统一展示用）
AnalysisCanonicalStatus = Literal["queued", "running", "succeeded", "failed", "canceled", "interrupted"]
# 分析模式：演示 / 真实 / 受限
AnalysisMode = Literal["demo", "real", "limited"]
# 任务类型：普通单视角 / 双摄多视角（Parent）
AnalysisKind = Literal["single_view", "multiview"]
# 任务可见性：public 对用户可见；internal 为双摄 Source Job，默认不进入任务列表
Visibility = Literal["public", "internal"]
JobRole = Literal["analysis", "segmentation_prerequisite"]
# 任务分析范围：full = 完整单摄流水线；perception = 仅感知（预留，P0.5 不实现）
AnalysisScope = Literal["full", "perception"]
# 多视角编排状态（独立于 canonicalStatus 的编排维度）
AnalysisOrchestrationStatus = Literal[
    "none",  # 普通 single_view
    "waiting_segmentation",  # Parent 等内部正式回合切分前置任务
    "waiting_sources",  # Parent 等 child
    "fallback_ready",  # child 不完整，可单摄降级
    "fusion_ready",  # 两 child 完成，可 fusion
    "fusing",
    "composing",
    "completed",
    "joint_ready",  # joint_tracking_v2:preflight 通过,可直接 claim 执行
    "joint_tracking",  # joint_tracking_v2:正在双摄同步 tracking
    "joint_ball_analysis",  # joint_tracking_v2:基于共享 canonical tick 完成球路分析
]
# 流水线阶段 id（稳定集合，外加 str 兼容未来扩展）
AnalysisStageId = (
    Literal[
        "upload",
        "queue",
        "calibration",
        "video-read",
        "frame-sampling",
        "detection",
        "pose",
        "tracking",
        "projection",
        "metrics",
        "visualization",
        "report",
    ]
    | str
)
# 阶段状态：待执行 / 进行中 / 完成 / 失败 / 跳过 / 取消
AnalysisStageStatus = Literal["pending", "active", "done", "failed", "skipped", "canceled"]

# 稳定的阶段 id 列表（用于校验/排序）
STABLE_ANALYSIS_STAGE_IDS: tuple[str, ...] = (
    "upload",
    "queue",
    "calibration",
    "video-read",
    "frame-sampling",
    "detection",
    "pose",
    "tracking",
    "projection",
    "metrics",
    "visualization",
    "report",
)

# 错误码 → 对外错误标识 的映射表
ANALYSIS_ERROR_CODES: dict[str, str] = {
    "video_not_found": "ANALYSIS_VIDEO_NOT_FOUND",
    "stage_failed": "ANALYSIS_STAGE_FAILED",
    "job_canceled": "ANALYSIS_JOB_CANCELED",
    "stage_timeout": "ANALYSIS_STAGE_TIMEOUT",
    "worker_heartbeat_timeout": "ANALYSIS_WORKER_HEARTBEAT_TIMEOUT",
    "worker_lost": "ANALYSIS_WORKER_LOST",
    "internal_error": "ANALYSIS_INTERNAL_ERROR",
}

# 失败归因类别（回答「为什么失败」，与回答「哪一步失败」的 ANALYSIS_ERROR_CODES 正交）。
# 这是唯一的权威定义；`app.services.analysis_failure_taxonomy` 从这里导入，避免两份枚举漂移。
ANALYSIS_FAILURE_CLASSES: tuple[str, ...] = (
    "input_media",
    "calibration",
    "model_environment",
    "resource_timeout",
    "worker_lease",
    "orchestration",
    "internal_defect",
)

# 轨迹读取可用性
RunTraceAvailability = Literal["available", "partial", "unavailable"]


class AnalysisFailureEvidence(BaseModel):
    """运行期间**首次**失败留下的证据。

    终态（取消 / 失联）不得覆盖它：任务可能「先因 X 失败并重试，最后被取消」，
    这两件事必须同时可见。
    """

    errorCode: str | None = None
    failureClass: str | None = None  # 取值见 ANALYSIS_FAILURE_CLASSES
    stage: str | None = None
    attempt: int | None = None
    at: str | None = None


class AnalysisRetryHistoryEntry(BaseModel):
    """一次阶段内重试的记录。"""

    stage: str
    retryIndex: int = Field(default=1, ge=1)
    retryLimit: int = Field(default=0, ge=0)
    willRetry: bool = False
    failureClass: str | None = None  # 取值见 ANALYSIS_FAILURE_CLASSES
    errorCode: str | None = None
    exceptionType: str | None = None
    exceptionDigest: str | None = None
    progressBefore: int | None = None
    progressAfter: int | None = None
    at: str | None = None


class AnalysisRunTraceStatus(BaseModel):
    """运行轨迹的可用性摘要（轨迹本体按需单独读取，不内联进任务摘要）。"""

    availability: RunTraceAvailability
    reason: str | None = None
    target: str | None = None
    eventCount: int = Field(default=0, ge=0)


class AnalysisUploadMetadata(BaseModel):
    """上传分析时附带的比赛元信息（前端填写/自动生成）。"""

    videoId: str | None = Field(None, exclude_if=lambda value: value is None)
    fileName: str
    fileSize: int | None = None
    sourceFps: float | None = Field(default=None, gt=0, le=240)
    matchTitle: str  # 比赛标题
    venue: str  # 场馆
    matchDate: str  # 比赛日期
    matchFormat: MatchFormat  # 单打/双打
    cameraAngle: Literal["baseline", "sideline", "elevated", "unknown"]  # 机位角度
    athleteLabel: str  # 运动员标签
    level: str  # 水平/级别
    camera_id: str | None = None
    recording_session_id: str | None = None
    capture_take_id: str | None = None
    session_dir: str | None = None
    camera_slot: Literal["cam_1", "cam_2"] | None = None  # 双摄机位标识


class AnalysisPipelineOptions(BaseModel):
    """分析流水线的选项（视频/标定 id、抽帧步长、门控阈值覆盖）。"""

    videoId: str | None = None
    calibrationId: str | None = None
    frameStride: int = Field(default=1, ge=1)  # 每隔几帧处理一帧（≥1）
    sourceFps: float | None = Field(default=None, gt=0, le=240)
    courtViewMatchThreshold: float | None = Field(default=None, ge=0.0, le=1.0)  # 覆盖场地视角门控匹配阈值


class AnalysisStage(BaseModel):
    """单个任务阶段的信息（前端进度条用）。"""

    id: AnalysisStageId
    label: str
    status: AnalysisStageStatus
    detail: str
    startedAt: str | None = None
    endedAt: str | None = None
    durationMs: int | None = None  # 耗时（毫秒）
    progress: int = Field(default=0, ge=0, le=100)  # 进度百分比
    errorCode: str | None = None
    publicMessage: str | None = None  # 给用户看的信息
    internalMessage: str | None = None  # 内部调试信息
    failureClass: str | None = None  # 失败归因类别，取值见 ANALYSIS_FAILURE_CLASSES
    retryCount: int = Field(default=0, ge=0)
    counters: dict[str, Any] = Field(default_factory=dict)


class MultiViewViewPayload(BaseModel):
    """双摄创建请求中的一路 view 输入（video + calibration + orientation）。"""

    viewId: str  # 如 "cam_1" / "cam_2"
    # 稳定硬件 identity；历史请求缺省时兼容回退到 viewId。
    cameraId: str | None = None
    videoId: str
    calibrationId: str
    # None = 尚未声明（preflight 不通过，绝不猜测）。
    courtOrientation: Literal["identity", "rotate_180", "mirror_x", "mirror_y"] | None = None
    imageWidth: int | None = Field(default=None, ge=1)
    imageHeight: int | None = Field(default=None, ge=1)


class CanonicalFramePayload(BaseModel):
    """首次创建 take canonical frame 时使用的物理端点定义。"""

    endA: str = Field(default="end_a", min_length=1)
    endB: str = Field(default="end_b", min_length=1)


class MultiViewCreateRequest(BaseModel):
    """双摄（multiview）创建协议：一个 CaptureTake + 两路 view 输入。"""

    referenceViewId: str
    views: list[MultiViewViewPayload] = Field(min_length=2, max_length=8)  # P0.5 恒 2 路，数组为多机位扩展留位
    # 执行模式:late_fusion_v1(2 child → FusionRun)| joint_tracking_v2(直接 runnable → ViewRun A/B)
    executionMode: Literal["late_fusion_v1", "joint_tracking_v2"] = "late_fusion_v1"
    canonicalFrame: CanonicalFramePayload | None = None
    # Visual Acceptance Run 的诊断开关；开启即要求 authoritative joint gate。
    debugTraceEnabled: bool = False
    # 场景标定引用按 CaptureTake 复用；approximate 是旧 Homography 路径的显式降级模式。
    sceneCalibrationMode: Literal["metric", "approximate"] = "approximate"
    sceneCalibrationRevision: int | None = Field(default=None, ge=1)
    sceneViewIds: list[str] = Field(default_factory=list)


class AnalysisJobCreate(BaseModel):
    """创建分析任务的请求。"""

    metadata: AnalysisUploadMetadata
    analysisEngine: Literal["legacy_v1", "modular_v1"] = "legacy_v1"
    modularRequest: AnalysisRequest | None = None
    expectedPlanHash: str | None = None

    @model_validator(mode="after")
    def validate_engine_payload(self):
        if (self.analysisEngine == "modular_v1") != (self.modularRequest is not None):
            raise ValueError("modular_v1 requires modularRequest; legacy_v1 must omit it")
        return self
    videoId: str | None = None
    calibrationId: str | None = None
    frameStride: int = Field(default=1, ge=1)
    sourceFps: float | None = Field(default=None, gt=0, le=240)
    priority: int = Field(default=0, ge=0, le=100)
    requestNewVersion: bool = False
    courtViewMatchThreshold: float | None = Field(default=None, ge=0.0, le=1.0)
    clipStartMs: int | None = Field(default=None, ge=0)
    clipEndMs: int | None = Field(default=None, ge=0)
    captureSegmentId: str | None = None
    segmentVersion: int | None = None
    recording_session_id: str | None = None
    capture_take_id: str | None = None
    camera_slot: Literal["cam_1", "cam_2"] | None = None
    # 任务级推理开关：None 表示沿用后端全局配置（enable_model_inference / enable_pose_inference）
    enableModelInference: bool | None = None
    enablePoseInference: bool | None = None
    # 任务类型与双摄编排负载（analysisKind=multiview 时必带 multiview，且 metadata.capture_take_id 必须存在）
    analysisKind: AnalysisKind = "single_view"
    multiview: MultiViewCreateRequest | None = None
    # 正式双摄切分策略；None 表示沿用后端 profile 配置，旧请求保持兼容。
    segmentationRequired: bool | None = None
    # 分析流程选择：None 沿用全局默认（现在为新流程），False 显式走旧流程。
    useRallyContext: bool | None = None
    # 分析前名册/端位确认（P1–P4、Team A/B、初始端位）。None 或 skipped=True 时
    # 普通分析照常创建，依赖正式身份的消费者读到 unavailable。
    rosterConfirmation: RosterConfirmationRequest | None = None


class SourceJobRef(BaseModel):
    """Parent 对 owned child 的引用（数组，非 childJob1/childJob2 双字段）。"""

    cameraSlot: str
    jobId: str
    # 同步 artifact 使用的真实硬件 camera identity；历史任务缺省时回退到 cameraSlot。
    cameraId: str | None = None
    # 该 view（CaptureTrack + Calibration）的 local→canonical 变换；None = 未声明。
    courtOrientation: Literal["identity", "rotate_180", "mirror_x", "mirror_y"] | None = None


class ViewRunSummary(BaseModel):
    """双摄任务中某一机位 child 的运行聚合状态（前端展示子进度用）。"""

    status: str
    stage: str
    progress: int = Field(ge=0, le=100)


class AnalysisJobSummary(BaseModel):
    """任务摘要：前端轮询进度时返回的核心信息。"""

    id: str
    analysisEngine: Literal["legacy_v1", "modular_v1"] = "legacy_v1"
    planId: str | None = None
    planHash: str | None = None
    resultKind: Literal["legacy", "modular"] = "legacy"
    analysisTargets: list[str] = Field(default_factory=list)
    nodeRuns: list[NodeRun] = Field(default_factory=list)
    resultCompleteness: Literal["complete", "partial", "none"] | None = None
    status: AnalysisJobStatus
    canonicalStatus: AnalysisCanonicalStatus = "queued"
    displayStatus: AnalysisJobStatus | None = None
    stage: AnalysisStageId
    progress: int = Field(ge=0, le=100)
    createdAt: str
    updatedAt: str
    queuedAt: str | None = None
    startedAt: str | None = None
    finishedAt: str | None = None
    cancelRequestedAt: str | None = None
    canceledAt: str | None = None
    workerId: str | None = None
    workerPid: int | None = None
    workerRunId: str | None = None
    claimedAt: str | None = None
    workerHeartbeatAt: str | None = None
    lastProgressAt: str | None = None
    interruptedAt: str | None = None
    interruptionCode: str | None = None
    priority: int = Field(default=0, ge=0, le=100)
    attempt: int = Field(default=0, ge=0)  # 当前尝试次数
    inputSignature: str | None = None  # 输入签名（用于幂等/去重）
    configSignature: str | None = None  # 配置签名
    analysisVersion: int = Field(default=1, ge=1)
    previousJobId: str | None = None
    frameStride: int = Field(default=1, ge=1)
    sourceFps: float | None = Field(default=None, gt=0, le=240)
    metadata: AnalysisUploadMetadata
    stages: list[AnalysisStage]  # 各阶段详情
    reportId: str | None = None
    errorMessage: str | None = None
    errorCode: str | None = None
    publicErrorMessage: str | None = None
    internalErrorMessage: str | None = None
    # 运行期间失败证据与重试历史：终态（取消/失联）不得清空，使
    # 「先因 X 失败并重试 N 次」与「最终被取消」可以同时被消费者看到。
    # 历史任务缺这两个字段时保持 None / 空列表。
    failureEvidence: AnalysisFailureEvidence | None = None
    retryHistory: list[AnalysisRetryHistoryEntry] = Field(default_factory=list)
    artifactStorageStatus: Literal["normal", "degraded"] = "normal"
    artifactStorageReason: str | None = None
    # 运行轨迹可用性摘要（轨迹本体按需读取，不内联进摘要以控制轮询体积）。
    runTrace: AnalysisRunTraceStatus | None = None
    videoId: str | None = None
    calibrationId: str | None = None
    analysisMode: AnalysisMode = "demo"
    clipStartMs: int | None = None
    clipEndMs: int | None = None
    captureSegmentId: str | None = None
    segmentVersion: int | None = None
    recordingSessionId: str | None = None
    cameraSlot: Literal["cam_1", "cam_2"] | None = None
    # 任务实际使用的推理开关（创建时由 payload 或全局配置解析后固化；旧任务缺失时为 None）
    enableModelInference: bool | None = None
    enablePoseInference: bool | None = None
    # 编排字段（历史 job 缺省兼容）
    analysisKind: AnalysisKind = "single_view"
    visibility: Visibility = "public"
    jobRole: JobRole = "analysis"
    parentJobId: str | None = None
    analysisScope: AnalysisScope | None = None
    orchestrationStatus: AnalysisOrchestrationStatus = "none"
    segmentationRequired: bool = False
    segmentationPrerequisiteJobId: str | None = None
    segmentationRunId: str | None = None
    windowPlanHash: str | None = None
    segmentationStatus: str | None = None
    segmentationErrorCode: str | None = None
    segmentationArtifactRef: str | None = None
    fusionRunId: str | None = None
    # 执行模式:late_fusion_v1(P0 现状,2 child → FusionRun)| joint_tracking_v2(直接 runnable → ViewRun A/B)
    executionMode: Literal["late_fusion_v1", "joint_tracking_v2"] = "late_fusion_v1"
    debugTraceEnabled: bool = False
    # joint_tracking_v2 的持久化输入(无 child,重启后据此重建 JointRun);元素为 JointViewInput 序列化 dict
    jointViewInputs: list[dict[str, object]] = Field(default_factory=list)
    # 创建时冻结的 CaptureTake view 描述，供 segmentation 成功后创建 late child。
    multiviewViews: list[dict[str, object]] = Field(default_factory=list)
    # joint_tracking_v2 的运行标识(不复用 fusionRunId;late 仅用 fusionRunId)
    jointRunId: str | None = None
    # Parent 对 owned child 的所有权映射（数组）
    sourceJobs: list[SourceJobRef] = Field(default_factory=list)
    # 双摄任务参考机位（Composer/Executor 据此决定 reference view）
    referenceViewId: str | None = None
    # 同一 CaptureTake 的 canonical court frame；历史任务缺省时保持只读兼容。
    canonicalFrameId: str | None = None
    # 录制级同步锚点 revision 的只读引用；不复制 anchors/calibration 内容。
    syncCalibrationRevision: int | None = Field(default=None, ge=0)
    # CaptureTake-scoped metric scene reference; historical jobs may omit it.
    sceneCalibrationRevision: int | None = Field(default=None, ge=1)
    sceneCalibrationMode: Literal["metric", "approximate"] = "approximate"
    sceneCalibrationStatus: Literal["ready", "degraded", "invalidated", "missing"] = "missing"
    # 分析名册与分析回合上下文绑定（历史 job 缺省兼容）。
    rosterSnapshotHash: str | None = None
    rosterStatus: str | None = None
    analysisRallyContextSetHash: str | None = None
    analysisRallyContextStatus: str | None = None
    # 任务实际使用的分析流程；历史任务缺省为 legacy，避免误把旧结果标成新流程。
    rallyContextMode: Literal["new", "legacy"] = "legacy"
    # 双摄任务各机位子进度（cam_1 / cam_2）
    viewRuns: dict[str, ViewRunSummary] | None = None

    @model_validator(mode="after")
    def infer_context_mode_for_historical_jobs(self) -> "AnalysisJobSummary":
        """Recognize context jobs written before the explicit mode field existed."""
        if (
            "rallyContextMode" not in self.model_fields_set
            and (self.rosterSnapshotHash is not None or self.analysisRallyContextSetHash is not None)
        ):
            self.rallyContextMode = "new"
        return self


# 删除任务的状态
AnalysisDeleteStatus = Literal["deleted", "blocked", "not_found", "failed"]


class AnalysisDeleteResult(BaseModel):
    """单个任务删除结果。"""

    job_id: str
    status: AnalysisDeleteStatus
    detail: str


class AnalysisDeleteRequest(BaseModel):
    """批量删除请求：一组 job_id。"""

    job_ids: list[str] = Field(min_length=1)


class Metric(BaseModel):
    """看板上的一个指标卡片（数值 + 趋势 + 迷你折线）。"""

    id: str
    icon: str
    label: str
    value: str
    detail: str
    trend: str
    direction: TrendDirection  # 趋势方向
    progress: int
    sparkline: list[float]  # 迷你折线数据


class CourtPoint(BaseModel):
    """球场上的一个坐标点（用于落点/路线可视化）。"""

    id: str
    x: float
    y: float
    intensity: float  # 强度（热力用）
    label: str


class CourtRoute(BaseModel):
    """球场上的一条路线（如某次击球的移动路径）。"""

    id: str
    from_: CourtPoint = Field(alias="from")  # 起点（字段名别名 from，避免与 Python 关键字冲突）
    to: CourtPoint  # 终点
    label: str
    result: Literal["得分", "受迫回球", "失误", "相持"]


class MovementPoint(BaseModel):
    """移动轨迹上的一个点。"""

    x: float
    y: float


class Rally(BaseModel):
    """一个回合（多拍来回）。"""

    id: str
    title: str
    duration: str
    shots: int  # 拍数
    pattern: str  # 回合模式
    result: str
    observation: str  # 观察点评


class ReportSession(BaseModel):
    """报告里的"会话"信息：运动员、场馆、各项可视化数据集合。"""

    athlete: str
    venue: str
    date: str
    level: str
    reportId: str
    summary: str
    metrics: list[dict]
    landingPoints: list[CourtPoint]  # 落点
    routes: list[CourtRoute]  # 路线
    movementPath: list[MovementPoint]  # 移动路径
    rallies: list[Rally]


class MatchSummary(BaseModel):
    """报告里的比赛概览信息。"""

    title: str
    subtitle: str
    date: str
    venue: str
    teams: str
    score: str
    currentRally: str
    currentTime: str
    duration: str


class PlayerMarker(BaseModel):
    """视频叠加层上的球员标记。"""

    id: str
    label: str
    team: Literal["near", "far"]  # 近/远侧队伍
    x: float
    y: float
    color: str


def canonical_player_side(player_id: str, doubles: bool) -> str:
    """fix-multiview-player-identity D2：按 canonical `Player_N` 槽位语义求 side。

    与 `player-lock-state-machine` 槽位位置语义一致：
    - 双打：`Player_1`/`Player_2` → near，`Player_3`/`Player_4` → far；
    - 单打：`Player_1` → near，`Player_2` → far。
    非 canonical id（无法解析为 `Player_N`）返回空串，由调用方兜底（如按 court y 推断）。
    """
    if not (player_id.startswith("Player_") and player_id[len("Player_"):].isdigit()):
        return ""
    index = int(player_id[len("Player_"):])
    if not doubles:
        return "near" if index == 1 else "far"
    return "near" if index <= 2 else "far"


class ShotTrajectory(BaseModel):
    """击球轨迹（叠加层用）。"""

    id: str
    path: str
    color: str
    label: str


class VideoOverlayLabel(BaseModel):
    """视频叠加层上的文字标签（带语气色）。"""

    id: str
    label: str
    tone: InsightTone
    x: float
    y: float


class TimelineMarker(BaseModel):
    """时间轴上的标记点。"""

    id: str
    time: str
    position: float
    label: str
    tone: InsightTone


class Highlight(BaseModel):
    """高光时刻。"""

    id: str
    title: str
    time: str
    result: str
    tone: InsightTone
    description: str


class CoachNote(BaseModel):
    """教练点评/建议。"""

    id: str
    tone: InsightTone
    title: str
    body: str


class Diagnosis(BaseModel):
    """诊断问题（发现问题 + 建议）。"""

    id: str
    issue: str
    severity: Literal["高", "中", "低"]  # 严重程度
    evidence: str  # 证据
    suggestion: str  # 建议
    expectedOutcome: str  # 预期效果
    priority: str


class ReportAction(BaseModel):
    """报告里的一个可点击动作（跳转到某页）。"""

    type: ReportType
    title: str
    description: str
    path: str


class ReportDefinition(BaseModel):
    """一个报告区块（如"移动表现"或"诊断"）的定义与内容。"""

    type: ReportType
    title: str
    eyebrow: str
    summary: str
    heroMetric: str
    heroMetricLabel: str
    visualization: Literal["movement", "diagnosis", "performance"]
    metrics: list[Metric]
    insights: list[CoachNote]
    trainingLink: str


class TrainingRecommendation(BaseModel):
    """训练建议（关联到某个诊断问题）。"""

    id: str
    issueId: str
    title: str
    learningContent: str  # 学习内容
    practiceTask: str  # 练习任务
    nextTarget: str  # 下一步目标
    progress: dict


class DrillRecommendation(BaseModel):
    """训练小项（ drill）推荐。"""

    id: str
    title: str
    goal: str
    duration: str
    evidence: str
    difficulty: Literal["基础", "进阶", "高级"]
    linkedReport: ReportType


class ShotRow(BaseModel):
    """击球明细表中的一行。"""

    id: str
    time: str
    type: str
    player: str
    placement: str
    qualityScore: int
    qualityBand: Literal["high", "medium", "low"]
    result: str


class SkillRating(BaseModel):
    """技能评分项。"""

    id: str
    label: str
    score: int
    note: str


class ProgressPoint(BaseModel):
    """进度追踪中的一个数据点（按比赛）。"""

    match: str
    performance: int
    errors: int
    thirdShot: int  # 第三拍质量
    kitchen: int  # 网前表现


class MatchAnalysisContext(BaseModel):
    """比赛制式驱动的分析上下文——只包含稳定的比赛领域事实，不含算法内部配置。"""

    schema_version: Literal["match-analysis-context.v1"] = "match-analysis-context.v1"
    match_format: MatchFormat
    expected_player_count: Literal[2, 4]
    players_per_side: Literal[1, 2]
    near_side_quota: Literal[1, 2]
    far_side_quota: Literal[1, 2]
    enable_doubles_spacing: bool


class PlayerGroupProfile(BaseModel):
    """球员分组期望配置——由 MatchAnalysisContext 派生，评分算法内部使用。"""

    expected_same_side_others: int
    expected_opposite_players: int


SINGLES_PROFILE = PlayerGroupProfile(expected_same_side_others=0, expected_opposite_players=1)
DOUBLES_PROFILE = PlayerGroupProfile(expected_same_side_others=1, expected_opposite_players=2)


def build_match_context(match_format: MatchFormat | None) -> MatchAnalysisContext:
    if match_format is None or match_format == "doubles":
        return MatchAnalysisContext(
            match_format="doubles",
            expected_player_count=4,
            players_per_side=2,
            near_side_quota=2,
            far_side_quota=2,
            enable_doubles_spacing=True,
        )
    return MatchAnalysisContext(
        match_format="singles",
        expected_player_count=2,
        players_per_side=1,
        near_side_quota=1,
        far_side_quota=1,
        enable_doubles_spacing=False,
    )


def build_player_group_profile(ctx: MatchAnalysisContext) -> PlayerGroupProfile:
    return SINGLES_PROFILE if ctx.match_format == "singles" else DOUBLES_PROFILE


def _count_match_score(actual: int, expected: int) -> float:
    return 1.0 - min(1.0, abs(actual - expected) / max(1, expected))


class AnalysisReport(BaseModel):
    """完整分析报告：前端报告页渲染所需的全部结构化数据。

    version 沿用既有字段扩展（不新增第二套 schema_version 字段）：
    - v1：旧 job 已落盘报告 / demo 报告（照常可读）；
    - v2：新 real report，新增可选 performanceInsights（洞察投影子集）。
    """

    version: Literal["analysis-report-v1", "analysis-report-v2"]
    source: Literal["demo", "job"]  # 数据来源（演示/真实任务）
    jobId: str | None = None
    reportId: str
    generatedAt: str
    metadata: AnalysisUploadMetadata
    match: MatchSummary
    session: ReportSession
    dashboardMetrics: list[Metric]
    reportDefinitions: list[ReportDefinition]
    reportActions: list[ReportAction]
    playerMarkers: list[PlayerMarker]
    shotTrajectories: list[ShotTrajectory]
    videoOverlayLabels: list[VideoOverlayLabel]
    timelineMarkers: list[TimelineMarker]
    highlights: list[Highlight]
    coachNotes: list[CoachNote]
    diagnoses: list[Diagnosis]
    trainingRecommendations: list[TrainingRecommendation]
    drillRecommendations: list[DrillRecommendation]
    shotRows: list[ShotRow]
    skillRatings: list[SkillRating]
    progressPoints: list[ProgressPoint]
    # v2 新增：performance insights 用户可读投影（旧 v1 报告无此字段，向后兼容）。
    performanceInsights: ReportPerformanceInsights | None = None
