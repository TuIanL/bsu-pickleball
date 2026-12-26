"""
应用配置管理 —— 通过环境变量和默认值管理所有后端运行参数。

本文件是整个后端的"总开关"：所有可调参数（目录位置、模型路径、各种阈值、
开关……）都集中定义在这里。启动时既可以用代码里的默认值，
也可以通过 PICKLEBALL_ 前缀的环境变量来覆盖（方便在不同机器/环境下部署）。
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field


class Settings(BaseModel):
    """后端全局配置（Pydantic 模型）。

    所有字段都可以在启动时通过 PICKLEBALL_ 前缀的环境变量来覆盖，
    例如 app_name 默认是 "Pre Pickleball Vision API"，
    可用环境变量 PICKLEBALL_APP_NAME 改成别的。
    没有设置环境变量时就使用下面写的默认值。
    """

    # ---- 应用基本信息 ----
    app_name: str = "Pre Pickleball Vision API"  # 应用名称
    app_version: str = "0.2.0"  # 应用版本号
    cors_origins: list[str] = Field(  # 允许跨域访问的前端来源（CORS 白名单）
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    # ---- 数据与模型存放目录 ----
    data_dir: Path = Path("data")  # 总数据目录
    database_path: Path = Path("data/app.sqlite3")  # 本地 SQLite 数据库文件
    analysis_control_database_path: Path | None = None  # 分析任务控制面；缺省与 database_path 同目录
    modular_analysis_enabled: bool = True  # 仅显式 modular_v1 请求使用；可关闭新提交
    modular_artifacts_dir: Path | None = None
    uploads_dir: Path = Path("data/uploads")  # 上传视频存放目录
    outputs_dir: Path = Path("data/outputs")  # 分析结果输出目录
    calibrations_dir: Path = Path("data/calibrations")  # 标定文件目录
    recordings_dir: Path = Path("data/recordings")  # 录制视频目录
    match_state_candidate_dir: Path = Path("data/match_state_candidates")  # 模型候选时间线（不覆盖人工时间线）
    cameras_dir: Path = Path("data/cameras")  # 摄像头配置目录
    tmp_dir: Path = Path("data/tmp")  # 临时文件目录
    tmp_retention_hours: float = Field(default=24.0, gt=0)  # 非运行任务临时目录保留时长
    static_test_frames_dir: Path = Path("data/test_frames")  # 测试生成帧目录
    # 运行时根目录（含 logs/）。缺省为仓库根下的 .runtime；`PICKLEBALL_RUNTIME_DIR`
    # 可覆盖。启动脚本用它写 PID 与日志，后端按同一变量读日志目录——两者若不一致，
    # `GET /api/analysis/jobs/{id}/logs` 会恒返回 no_matching_log_lines。
    runtime_dir: Path = Path(".runtime")
    max_upload_bytes: int = Field(default=20 * 1024 * 1024 * 1024, gt=0)  # 单个上传视频的大小上限（默认 20 GiB）
    capture_min_free_space_bytes: int = 1024 * 1024 * 1024  # 录制开始前至少保留 1 GiB 空间
    model_dir: Path = Path("../models")  # 模型权重所在目录（相对项目根）
    # 正式比赛状态切分模型包。与 match_state_candidate_dir 隔离，避免把
    # 训练/候选资产误当作生产输入。
    match_state_segmentation_package_dir: Path = Path("models/match_state")
    match_state_segmentation_device: str = "cpu"
    match_state_segmentation_batch_size: int = Field(default=8, ge=1, le=256)
    match_state_segmentation_required_profile: str = "match_default"
    match_state_segmentation_enabled: bool = False

    # ---- 人体检测模型 ----
    default_detector_model: str = "yolo11n.pt"  # 默认人体检测模型文件名
    detector_confidence: float = 0.15  # 检测置信度阈值（低于此值不认为是人）
    # 双摄联合跟踪整帧检测的输入边长。模型默认会把 1080p 缩到 640，远端球员只剩约 40 像素高，容易漏检。
    joint_detector_image_size: int = Field(default=1280, ge=320, le=2560)
    detector_device: str | None = None  # 推理设备（None=自动/CPU；或 "cuda:0" 等 GPU）

    # ---- 姿态（Pose）推理 ----
    enable_model_inference: bool = False  # 是否启用模型推理（总开关）
    enable_stroke_classification: bool = True  # 是否给已确认的击球判断正手 / 反手（仅双摄）
    enable_pose_inference: bool = False  # 是否启用姿态（关键点）推理
    rtmpose_config_path: str | None = None  # RTMPose 配置文件路径
    rtmpose_checkpoint_path: str | None = None  # RTMPose 权重文件路径
    rtmpose_device: str | None = None  # RTMPose 推理设备
    pose_confidence: float = 0.3  # 姿态关键点置信度阈值（进入可见）
    pose_confidence_exit: float = 0.20  # 姿态关键点置信度阈值（退出可见，hysteresis）
    pose_keypoint_schema: str = "rtmpose26"  # 姿态关键点方案名（26 点）

    # ---- 视频 / overlay 渲染 ----
    overlay_frame_stride: int = 2  # overlay 抽帧步长（每隔几帧画一次叠加）

    # ---- 主球员筛选（从多人中确定"关注对象"）----
    primary_player_min_confidence: float = 0.65  # 主球员最低置信度
    primary_player_max_subjects: int = 4  # 最多同时关注几个目标
    primary_player_min_box_area_ratio: float = 0.0005  # 检测框最小面积占比（过滤太小框）
    primary_player_max_box_area_ratio: float = 0.85  # 检测框最大面积占比（过滤太大框）
    primary_player_court_margin_ft: float = 12.0  # 球场外扩边距（英尺）
    primary_player_window_frames: int = 90  # 判定主球员的滑动窗口帧数
    primary_player_window_seconds: float = 1.0  # 判定主球员的滑动窗口时长
    primary_player_target_court_threshold: float = 0.65  # 主球员在目标球场的比例阈值（提高以减少邻场干扰）
    primary_player_quality_threshold: float = 0.28  # 主球员质量阈值

    # ---- 注意力式主球员选择器（可选，默认关闭）----
    enable_attention_player_selector: bool = False  # 是否用注意力模型选主球员
    attention_player_selector_model_path: str | None = None  # 注意力选择器模型路径
    attention_player_selector_confidence: float = 0.65  # 注意力选择器置信度阈值

    # ---- 球检测 / 弹跳检测（默认开启，缺少模型时自动降级为 unavailable）----
    ball_model_path: str | None = None  # 球检测模型路径
    enable_ball_detection: bool = True  # 是否启用球检测
    enable_bounce_detection: bool = True  # 是否启用弹跳检测
    enable_ball_reconstruction: bool = True  # 是否启用事件切分球轨迹重建（第三套产物）
    enable_hybrid_ball_trajectory: bool = True  # v4 分段混合球路；false 回滚只读/发布历史 v3
    ball_reconstruction_contact_height_m: float = 1.10  # 击球接触高度先验（米）
    ball_analysis_strict: bool = False  # 球分析严格模式：true 时球分析异常导致 pipeline failed
    ball_stationary_blacklist_frames: int = 60  # 球静止候选加入黑名单的累计帧阈值
    ball_stationary_blacklist_seconds: float = 2.0  # 球静止候选加入黑名单的累计时长

    # ---- 比赛语义驱动球搜索（第一阶段默认 Shadow + fail-open）----
    enable_ball_semantic_policy: bool = True
    ball_semantic_policy_mode: str = "shadow"  # shadow | enforced
    ball_semantic_enforce_authoritative_non_play: bool = False
    # 第二阶段按 take/job 显式启用的正式门控；默认仍关闭，保持第一阶段回滚语义。
    ball_semantic_enforced_rollout: bool = False
    ball_semantic_rollout_id: str = "default"
    ball_semantic_timeline_enabled: bool = True
    ball_semantic_serve_prepare_confidence: float = 0.55
    ball_semantic_serve_armed_confidence: float = 0.70
    ball_semantic_rally_end_min_evidence: int = 2
    ball_semantic_policy_version: str = "semantic_boundary_policy.v1"
    ball_semantic_min_confirm_ticks: int = 2
    ball_semantic_grace_window_seconds: float = 0.20
    ball_semantic_rescue_min_consecutive_ticks: int = 2
    ball_semantic_rescue_min_motion_pixels: float = 15.0
    ball_semantic_evidence_freshness_seconds: float = 0.50
    ball_semantic_conflict_penalty: float = 0.25
    ball_semantic_boundary_eval_enabled: bool = True

    # ---- 分析名册与分析回合上下文（feature gate）----
    # 新分析流程默认开启；调用方仍可通过任务级 useRallyContext=false 选择旧流程，
    # 或用环境变量关闭新流程作为部署级回滚开关。
    rally_context_enabled: bool = True
    # 厨房线到位产物/卡片的独立 kill switch；默认仅双打任务计算。
    kitchen_arrival_enabled: bool = True
    # 卡片发布开关与计算开关分离：可以保留 artifact 供审计而暂时不在前端展示。
    kitchen_arrival_card_enabled: bool = True
    kitchen_arrival_band_m: float = 0.75
    kitchen_arrival_stable_ms: int = 500
    kitchen_arrival_min_detected_support_ms: int = 250
    kitchen_arrival_min_coverage_ratio: float = 0.80
    kitchen_arrival_max_gap_ms: int = 500
    kitchen_arrival_min_sample_count: int = 3

    # ---- 可视化输出 ----
    enable_analysis_overlay_video: bool = False  # 是否生成分析叠加视频（骨架已由前端 SVG 实时渲染）
    enable_position_visualizations: bool = True  # 是否生成位置可视化图
    visualization_language: str = "zh-CN"  # 可视化文字语言
    kitchen_line_reference_distance_m: float = (
        0.9  # 平均站位距厨房线"参考基准"（米，硬编码常数，反馈文案标注为参考基准）
    )
    enable_projection_debug_jsonl: bool = False  # 是否生成逐帧投影诊断 JSONL
    enable_projection_debug_overlay: bool = False  # 是否生成投影诊断叠加视频
    near_clip_threshold: float = 0.94  # bbox 底边裁切检测阈值（画面高度比例）

    # ---- 球员身份跟踪（跨帧保持同一人身份）----
    player_identity_max_players: int = 4  # 最多追踪人数
    player_identity_lost_buffer_frames: int = 90  # 跟丢后保留缓存帧数
    player_identity_inactive_buffer_frames: int = 180  # 不活跃时保留缓存帧数
    player_identity_interpolation_buffer_frames: int = 90  # 插值补齐缓存帧数
    player_identity_lost_buffer_seconds: float = 1.0  # 跟丢后保留缓存时长
    player_identity_inactive_buffer_seconds: float = 2.0  # 不活跃时保留缓存时长
    player_identity_interpolation_buffer_seconds: float = 1.0  # 插值补齐缓存时长
    player_identity_match_threshold: float = 0.55  # 身份匹配阈值
    player_identity_max_reconnect_distance_m: float = 2.5  # 重连最大距离（米）
    player_identity_max_speed_mps: float = 7.0  # 最大速度（米/秒，过滤异常跳变）
    player_identity_court_buffer_m: float = 0.75  # 球场缓冲距离（米）
    player_identity_smoothing_window: int = 5  # 平滑窗口帧数

    # ---- 球员分析容量（统一硬限制）----
    player_analysis_hard_limit: int = 4  # 系统能同时分析的最大球员数（容量上限）

    # ---- 球员锁定（跨帧保持 Player_1~Player_4 身份稳定性，锁定后硬锁到底）----
    player_lock_target_player_count: int = (
        4  # 主球员目标数量（singles=2, doubles=4）【deprecated: 改用 player_analysis_hard_limit】
    )
    player_lock_bootstrap_min_frames: int = 60  # bootstrap 最短收集帧数
    player_lock_bootstrap_max_frames: int = 180  # bootstrap 最长收集帧数
    player_lock_min_observed_frames: int = 8  # 候选最少出现帧数
    player_lock_lock_min_hits: int = 5  # 锁定所需连续命中帧数
    player_lock_plausible_min_hits: int = 3  # 进入 tentative 所需连续帧数
    player_lock_lost_grace_frames: int = 3  # 从 locked 到 lost 的容错帧数
    player_lock_lost_max_frames_locked: int = 300  # lost 状态最长容忍帧数【deprecated: 硬锁到底后不再触发回退】
    player_lock_bootstrap_min_seconds: float = 1.0  # bootstrap 最短收集时长
    player_lock_bootstrap_max_seconds: float = 3.0  # bootstrap 最长收集时长
    player_lock_lost_grace_seconds: float = 0.1  # 从 locked 到 lost 的容错时长
    player_lock_lost_max_seconds_locked: float = 10.0  # lost 状态最长容忍时长
    player_lock_locked_conf: float = 0.06  # locked 状态最低置信度
    player_lock_tentative_conf: float = 0.12  # tentative 状态最低置信度
    player_lock_searching_conf: float = 0.20  # searching 状态最低置信度
    player_lock_reconnect_threshold: float = 0.45  # 重连评分阈值
    player_lock_court_margin_ft: float = 12.0  # 近场区域外扩边距（英尺）
    player_lock_max_reconnect_distance_ft: float = 15.0  # 重连最大距离（英尺）
    player_lock_bootstrap_court_margin_ft: float = 12.0  # bootstrap 期间球场外扩（英尺）
    player_lock_lost_reconnect_court_margin_ft: float = 20.0  # lost 重连球场外扩（英尺）
    player_lock_enable_appearance_score: bool = False  # 是否启用人脸/外观特征重连评分
    four_player_appearance_mode: str = "shadow"  # disabled | shadow | enabled

    # ---- 重复重叠 track 抑制（同一目标被跟踪器分身时的去重）----
    player_duplicate_track_iou_threshold: float = 0.6  # 判定同一目标所需的最小 bbox 重叠度
    player_duplicate_track_sustain_frames: int = 3  # 重叠需持续的连续帧数（含缺席容错）

    # ---- 场地线检测（用于自动标定）----
    court_line_model_path: str | None = None  # 场地线分割模型路径
    court_line_device: str | None = None  # 场地线模型推理设备
    court_line_confidence: float = 0.35  # 场地线置信度阈值
    court_line_geometry_min_area_ratio: float = 0.03  # 场地线最小面积占比
    court_line_frame_ratio: float = 0.1  # 场地线检测抽帧比例

    # ---- 任务队列 / Worker ----
    enable_job_worker: bool = True  # 是否启用后台任务 Worker
    analysis_worker_mode: str = "embedded"  # embedded 兼容模式 / external 独立进程模式
    analysis_worker_heartbeat_interval_seconds: float = 5.0
    analysis_worker_heartbeat_timeout_seconds: float = 30.0
    analysis_worker_poll_interval_seconds: float = 0.5
    analysis_worker_shutdown_grace_seconds: float = 10.0
    max_cpu_jobs: int = 1  # 最大并行 CPU 任务数
    job_stage_timeout_seconds: int = 0  # 单个阶段超时秒数（0=不限制）
    job_max_retries: int = 1  # 任务失败最大重试次数
    job_zombie_timeout_seconds: int = 120  # 僵尸任务判定阈值（秒，启动时超此时间未更新的 running 任务标为 failed）
    capture_take_late_event_grace_minutes: int = 5  # CaptureTake 完成后允许补传事件的宽限期（分钟）

    # ---- 发球（serve）检测相关 ----
    serve_baseline_margin_ft: float = 6.0  # 发球基线边距（英尺）
    serve_pre_still_window_seconds: float = 1.5  # 发球前静止窗口（秒）
    serve_pre_still_gap_seconds: float = 0.2  # 发球前静止间隔（秒）
    serve_post_rally_window_seconds: float = 3.0  # 发球后回合窗口（秒）
    serve_min_gap_seconds: float = 6.0  # 发球之间最小间隔（秒）
    serve_pose_smooth_window_frames: int = 5  # 发球姿态平滑窗口帧数
    serve_clip_pre_seconds: float = 2.0  # 发球片段前置秒数
    serve_clip_post_seconds: float = 4.0  # 发球片段后置秒数
    enable_serve_debug_artifacts: bool = True  # 是否生成发球调试产物
    enable_serve_debug_clips: bool = False  # 是否生成发球调试片段
    enable_serve_debug_overlay: bool = False  # 是否生成发球调试叠加视频
    serve_debug_clip_limit: int = 20  # 发球调试片段数量上限

    # ---- 场地视角（court view）门控 ----
    enable_court_view_gate: bool = True  # 是否启用场地视角门控
    court_view_match_threshold: float = 0.75  # 场地视角匹配阈值
    court_view_start_frames: int = 5  # 场地视角起始帧数
    court_view_end_frames: int = 5  # 场地视角结束帧数
    court_view_match_width: int = 320  # 场地视角匹配宽度（像素）
    court_view_diagnostic_only: bool = False  # 仅诊断模式（不输出正式结果）
    court_view_skip_non_court_frames: bool = True  # 跳过非球场帧

    # ---- 检测 ROI 过滤 ----
    enable_detection_roi_filter: bool = True  # 是否启用检测 ROI 过滤（只检测球场附近）
    detection_roi_padding_ratio: float = 0.15  # ROI 外扩比例
    detection_roi_min_padding_px: int = 24  # ROI 最小外扩像素

    def resolve_path(self, path: Path) -> Path:
        # 把相对路径解析成基于"当前工作目录"的绝对路径；绝对路径原样返回
        if path.is_absolute():
            return path
        return Path.cwd() / path

    @property
    def resolved_uploads_dir(self) -> Path:
        return self.resolve_path(self.uploads_dir)

    @property
    def resolved_outputs_dir(self) -> Path:
        return self.resolve_path(self.outputs_dir)

    @property
    def resolved_calibrations_dir(self) -> Path:
        return self.resolve_path(self.calibrations_dir)

    @property
    def resolved_recordings_dir(self) -> Path:
        return self.resolve_path(self.recordings_dir)

    @property
    def resolved_match_state_candidate_dir(self) -> Path:
        if self.match_state_candidate_dir.is_absolute():
            return self.match_state_candidate_dir

        # The local runtime starts uvicorn from ``backend/``, while the
        # generated candidate artifacts intentionally live in the repository
        # level ``data/match_state_candidates`` directory.  Prefer that
        # repository-level location when it exists, and retain the original
        # cwd-relative behavior as a fallback for deployments that keep all
        # data below the backend directory.
        repository_root = Path(__file__).resolve().parents[3]
        repository_candidate_dir = repository_root / self.match_state_candidate_dir
        if repository_candidate_dir.exists():
            return repository_candidate_dir
        return self.resolve_path(self.match_state_candidate_dir)

    @property
    def resolved_cameras_dir(self) -> Path:
        return self.resolve_path(self.cameras_dir)

    @property
    def resolved_tmp_dir(self) -> Path:
        return self.resolve_path(self.tmp_dir)

    @property
    def resolved_static_test_frames_dir(self) -> Path:
        return self.resolve_path(self.static_test_frames_dir)

    @property
    def resolved_runtime_dir(self) -> Path:
        """运行时根目录。日志目录为`<runtime_dir>/logs`。

        由 `PICKLEBALL_RUNTIME_DIR` 覆盖。路由层必须经本property 读取，
        不要自己按`Path(__file__).parents[N]` 猜测——那种猜测在自定义运行时
        目录下会与实际写日志的位置不一致，导致日志读取端点恒返回空结果。
        """
        return self.resolve_path(self.runtime_dir)

    @property
    def resolved_runtime_logs_dir(self) -> Path:
        return self.resolved_runtime_dir / "logs"

    def ensure_data_dirs(self) -> None:
        # 确保各个数据目录都存在（不存在就创建，已存在也不报错）
        for path in (
            self.resolved_uploads_dir,
            self.resolved_outputs_dir,
            self.resolved_calibrations_dir,
            self.resolved_tmp_dir,
            self.resolved_recordings_dir,
            self.resolved_match_state_candidate_dir,
            self.resolved_cameras_dir,
            self.resolved_static_test_frames_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    # @lru_cache 让本函数只在第一次被调用时真正执行，之后直接返回缓存（配置只加载一次）。
    settings = read_settings()
    settings.ensure_data_dirs()  # 确保各数据目录都已存在
    return settings


def read_settings() -> Settings:
    """只读取配置，不创建任何目录；供只读脚本使用。"""
    # 从环境变量读取配置。约定：所有变量以 PICKLEBALL_ 开头，
    # 找不到环境变量时就用 Settings 类里写的默认值。
    cors_origins = os.getenv("PICKLEBALL_CORS_ORIGINS")
    model_dir = Path(os.getenv("PICKLEBALL_MODEL_DIR", "../models"))

    # RTMPose 配置/权重路径：优先用环境变量，否则在模型目录里按已知文件名顺序找一个存在的
    rtmpose_config_path = (
        os.getenv("PICKLEBALL_RTMPOSE_CONFIG_PATH")
        or os.getenv("RTMPOSE_CONFIG_PATH")
        or _first_existing_path(
            model_dir,
            [
                "rtmpose/configs/body_2d_keypoint/rtmpose/body8/rtmpose-m_8xb512-700e_body8-halpe26-256x192.py",
                "rtmpose/rtmpose-m_8xb512-700e_body8-halpe26-256x192.py",
            ],
        )
    )
    rtmpose_checkpoint_path = (
        os.getenv("PICKLEBALL_RTMPOSE_CHECKPOINT_PATH")
        or os.getenv("RTMPOSE_CHECKPOINT_PATH")
        or _first_existing_path(
            model_dir,
            ["rtmpose/rtmpose-m_simcc-body7_pt-body7-halpe26_700e-256x192-4d3e73dd_20230605.pth"],
        )
    )
    pose_inference_env = os.getenv("PICKLEBALL_ENABLE_POSE_INFERENCE")
    ball_model_path = os.getenv("PICKLEBALL_BALL_MODEL_PATH") or _first_existing_path(
        model_dir,
        [
            "ball/pickleball-ball.pt",
            "ball/tennis-ball.pt",
            "ball/best.pt",
            "pickleball-multitarget/model.pt",
        ],
    )

    # 构造最终配置对象：逐项从环境变量读取，未设置则用默认值。
    # 注意下面大量使用 _env_bool(...) / _clamp_float(...) / max(...) 等，
    # 目的是把环境变量的"字符串"安全地转成对应的类型并限定取值范围。
    settings = Settings(
        app_name=os.getenv("PICKLEBALL_APP_NAME", Settings.model_fields["app_name"].default),
        data_dir=Path(os.getenv("PICKLEBALL_DATA_DIR", "data")),
        database_path=Path(os.getenv("PICKLEBALL_DATABASE_PATH", "data/app.sqlite3")),
        analysis_control_database_path=(
            Path(os.environ["PICKLEBALL_ANALYSIS_CONTROL_DATABASE_PATH"])
            if os.getenv("PICKLEBALL_ANALYSIS_CONTROL_DATABASE_PATH")
            else None
        ),
        uploads_dir=Path(os.getenv("PICKLEBALL_UPLOADS_DIR", "data/uploads")),
        outputs_dir=Path(os.getenv("PICKLEBALL_OUTPUTS_DIR", "data/outputs")),
        modular_analysis_enabled=os.getenv("PICKLEBALL_MODULAR_ANALYSIS_ENABLED", "true").lower() in {"1", "true", "yes"},
        modular_artifacts_dir=Path(os.environ["PICKLEBALL_MODULAR_ARTIFACTS_DIR"]) if os.getenv("PICKLEBALL_MODULAR_ARTIFACTS_DIR") else None,
        calibrations_dir=Path(os.getenv("PICKLEBALL_CALIBRATIONS_DIR", "data/calibrations")),
        recordings_dir=Path(os.getenv("PICKLEBALL_RECORDINGS_DIR", "data/recordings")),
        match_state_candidate_dir=Path(
            os.getenv("PICKLEBALL_MATCH_STATE_CANDIDATE_DIR", "data/match_state_candidates")
        ),
        cameras_dir=Path(os.getenv("PICKLEBALL_CAMERAS_DIR", "data/cameras")),
        tmp_dir=Path(os.getenv("PICKLEBALL_TMP_DIR", "data/tmp")),
        tmp_retention_hours=max(0.1, float(os.getenv("PICKLEBALL_TMP_RETENTION_HOURS", "24"))),
        static_test_frames_dir=Path(os.getenv("PICKLEBALL_STATIC_TEST_FRAMES_DIR", "data/test_frames")),
        runtime_dir=Path(os.getenv("PICKLEBALL_RUNTIME_DIR", ".runtime")),
        max_upload_bytes=int(os.getenv("PICKLEBALL_MAX_UPLOAD_BYTES", str(20 * 1024 * 1024 * 1024))),
        model_dir=model_dir,
        match_state_segmentation_package_dir=Path(
            os.getenv("PICKLEBALL_MATCH_STATE_SEGMENTATION_PACKAGE_DIR", "models/match_state")
        ),
        match_state_segmentation_device=os.getenv("PICKLEBALL_MATCH_STATE_SEGMENTATION_DEVICE", "cpu"),
        match_state_segmentation_batch_size=max(
            1, int(os.getenv("PICKLEBALL_MATCH_STATE_SEGMENTATION_BATCH_SIZE", "8"))
        ),
        match_state_segmentation_required_profile=os.getenv(
            "PICKLEBALL_MATCH_STATE_SEGMENTATION_REQUIRED_PROFILE", "match_default"
        ),
        match_state_segmentation_enabled=_env_bool(
            os.getenv("PICKLEBALL_MATCH_STATE_SEGMENTATION_ENABLED", "false")
        ),
        # Rally Context 默认开启；部署可通过 PICKLEBALL_RALLY_CONTEXT_ENABLED=false
        # 关闭，任务级 useRallyContext 仍可覆盖本次任务的选择。
        rally_context_enabled=_env_bool(
            os.getenv("PICKLEBALL_RALLY_CONTEXT_ENABLED", "true")
        ),
        kitchen_arrival_enabled=_env_bool(
            os.getenv("PICKLEBALL_KITCHEN_ARRIVAL_ENABLED", "true")
        ),
        kitchen_arrival_card_enabled=_env_bool(
            os.getenv("PICKLEBALL_KITCHEN_ARRIVAL_CARD_ENABLED", "true")
        ),
        kitchen_arrival_band_m=float(os.getenv("PICKLEBALL_KITCHEN_ARRIVAL_BAND_M", "0.75")),
        kitchen_arrival_stable_ms=max(1, int(os.getenv("PICKLEBALL_KITCHEN_ARRIVAL_STABLE_MS", "500"))),
        kitchen_arrival_min_detected_support_ms=max(
            1, int(os.getenv("PICKLEBALL_KITCHEN_ARRIVAL_MIN_DETECTED_SUPPORT_MS", "250"))
        ),
        kitchen_arrival_min_coverage_ratio=min(
            1.0, max(0.01, float(os.getenv("PICKLEBALL_KITCHEN_ARRIVAL_MIN_COVERAGE_RATIO", "0.80")))
        ),
        kitchen_arrival_max_gap_ms=max(1, int(os.getenv("PICKLEBALL_KITCHEN_ARRIVAL_MAX_GAP_MS", "500"))),
        kitchen_arrival_min_sample_count=max(
            1, int(os.getenv("PICKLEBALL_KITCHEN_ARRIVAL_MIN_SAMPLE_COUNT", "3"))
        ),
        default_detector_model=os.getenv("PICKLEBALL_DEFAULT_DETECTOR_MODEL", "yolo11n.pt"),
        detector_confidence=float(os.getenv("PICKLEBALL_DETECTOR_CONFIDENCE", "0.15")),
        joint_detector_image_size=int(os.getenv("PICKLEBALL_JOINT_DETECTOR_IMAGE_SIZE", "1280")),
        detector_device=os.getenv("PICKLEBALL_DETECTOR_DEVICE") or None,
        enable_model_inference=os.getenv("PICKLEBALL_ENABLE_MODEL_INFERENCE", "false").lower() in {"1", "true", "yes"},
        enable_stroke_classification=_env_bool(os.getenv("PICKLEBALL_ENABLE_STROKE_CLASSIFICATION", "true")),
        # 姿态推理开关：显式设了环境变量就用它；否则根据配置文件/权重是否齐全自动判断
        enable_pose_inference=_env_bool(pose_inference_env)
        if pose_inference_env is not None
        else bool(rtmpose_config_path and rtmpose_checkpoint_path),
        rtmpose_config_path=rtmpose_config_path,
        rtmpose_checkpoint_path=rtmpose_checkpoint_path,
        rtmpose_device=os.getenv("PICKLEBALL_RTMPOSE_DEVICE") or os.getenv("RTMPOSE_DEVICE") or None,
        pose_confidence=float(os.getenv("PICKLEBALL_POSE_CONFIDENCE", "0.3")),
        pose_confidence_exit=float(os.getenv("PICKLEBALL_POSE_CONFIDENCE_EXIT", "0.20")),
        pose_keypoint_schema=os.getenv("PICKLEBALL_POSE_KEYPOINT_SCHEMA", "rtmpose26"),
        overlay_frame_stride=max(1, int(os.getenv("PICKLEBALL_OVERLAY_FRAME_STRIDE", "2"))),
        primary_player_min_confidence=float(os.getenv("PICKLEBALL_PRIMARY_PLAYER_MIN_CONFIDENCE", "0.65")),
        primary_player_max_subjects=max(1, int(os.getenv("PICKLEBALL_PRIMARY_PLAYER_MAX_SUBJECTS", "4"))),
        primary_player_min_box_area_ratio=float(os.getenv("PICKLEBALL_PRIMARY_PLAYER_MIN_BOX_AREA_RATIO", "0.0005")),
        primary_player_max_box_area_ratio=float(os.getenv("PICKLEBALL_PRIMARY_PLAYER_MAX_BOX_AREA_RATIO", "0.85")),
        primary_player_court_margin_ft=float(os.getenv("PICKLEBALL_PRIMARY_PLAYER_COURT_MARGIN_FT", "12.0")),
        primary_player_window_frames=max(1, int(os.getenv("PICKLEBALL_PRIMARY_PLAYER_WINDOW_FRAMES", "90"))),
        primary_player_window_seconds=_seconds_env(
            "PICKLEBALL_PRIMARY_PLAYER_WINDOW_SECONDS",
            "PICKLEBALL_PRIMARY_PLAYER_WINDOW_FRAMES",
            1.0,
            reference_fps=90.0,
        ),
        primary_player_target_court_threshold=_clamp_float(
            os.getenv("PICKLEBALL_PRIMARY_PLAYER_TARGET_COURT_THRESHOLD", "0.65"),
            0.0,
            1.0,
        ),
        primary_player_quality_threshold=_clamp_float(
            os.getenv("PICKLEBALL_PRIMARY_PLAYER_QUALITY_THRESHOLD", "0.28"),
            0.0,
            1.0,
        ),
        enable_attention_player_selector=os.getenv("PICKLEBALL_ENABLE_ATTENTION_PLAYER_SELECTOR", "false").lower()
        in {"1", "true", "yes"},
        attention_player_selector_model_path=os.getenv("PICKLEBALL_ATTENTION_PLAYER_SELECTOR_MODEL_PATH") or None,
        attention_player_selector_confidence=_clamp_float(
            os.getenv("PICKLEBALL_ATTENTION_PLAYER_SELECTOR_CONFIDENCE", "0.65"),
            0.0,
            1.0,
        ),
        ball_model_path=ball_model_path,
        enable_ball_detection=os.getenv("PICKLEBALL_ENABLE_BALL_DETECTION", "true").lower() in {"1", "true", "yes"},
        enable_bounce_detection=os.getenv("PICKLEBALL_ENABLE_BOUNCE_DETECTION", "true").lower() in {"1", "true", "yes"},
        enable_ball_reconstruction=os.getenv("PICKLEBALL_ENABLE_BALL_RECONSTRUCTION", "true").lower()
        in {"1", "true", "yes"},
        enable_hybrid_ball_trajectory=os.getenv("PICKLEBALL_ENABLE_HYBRID_BALL_TRAJECTORY", "true").lower()
        in {"1", "true", "yes"},
        ball_reconstruction_contact_height_m=float(
            os.getenv("PICKLEBALL_BALL_RECONSTRUCTION_CONTACT_HEIGHT_M", "1.10")
        ),
        ball_analysis_strict=os.getenv("PICKLEBALL_BALL_ANALYSIS_STRICT", "false").lower() in {"1", "true", "yes"},
        ball_stationary_blacklist_frames=max(1, int(os.getenv("PICKLEBALL_BALL_STATIONARY_BLACKLIST_FRAMES", "60"))),
        ball_stationary_blacklist_seconds=_seconds_env(
            "PICKLEBALL_BALL_STATIONARY_BLACKLIST_SECONDS",
            "PICKLEBALL_BALL_STATIONARY_BLACKLIST_FRAMES",
            2.0,
            reference_fps=30.0,
        ),
        enable_ball_semantic_policy=os.getenv("PICKLEBALL_ENABLE_BALL_SEMANTIC_POLICY", "true").lower()
        in {"1", "true", "yes"},
        ball_semantic_policy_mode=os.getenv("PICKLEBALL_BALL_SEMANTIC_POLICY_MODE", "shadow").lower(),
        ball_semantic_enforce_authoritative_non_play=os.getenv(
            "PICKLEBALL_BALL_SEMANTIC_ENFORCE_AUTHORITATIVE_NON_PLAY", "false"
        ).lower()
        in {"1", "true", "yes"},
        ball_semantic_enforced_rollout=os.getenv(
            "PICKLEBALL_BALL_SEMANTIC_ENFORCED_ROLLOUT", "false"
        ).lower()
        in {"1", "true", "yes"},
        ball_semantic_rollout_id=os.getenv("PICKLEBALL_BALL_SEMANTIC_ROLLOUT_ID", "default"),
        ball_semantic_timeline_enabled=os.getenv("PICKLEBALL_BALL_SEMANTIC_TIMELINE_ENABLED", "true").lower()
        in {"1", "true", "yes"},
        ball_semantic_serve_prepare_confidence=_clamp_float(
            os.getenv("PICKLEBALL_BALL_SEMANTIC_SERVE_PREPARE_CONFIDENCE", "0.55"), 0.0, 1.0
        ),
        ball_semantic_serve_armed_confidence=_clamp_float(
            os.getenv("PICKLEBALL_BALL_SEMANTIC_SERVE_ARMED_CONFIDENCE", "0.70"), 0.0, 1.0
        ),
        ball_semantic_rally_end_min_evidence=max(
            2, int(os.getenv("PICKLEBALL_BALL_SEMANTIC_RALLY_END_MIN_EVIDENCE", "2"))
        ),
        ball_semantic_policy_version=os.getenv(
            "PICKLEBALL_BALL_SEMANTIC_POLICY_VERSION", "semantic_boundary_policy.v1"
        ),
        ball_semantic_min_confirm_ticks=max(
            1, int(os.getenv("PICKLEBALL_BALL_SEMANTIC_MIN_CONFIRM_TICKS", "2"))
        ),
        ball_semantic_grace_window_seconds=max(
            0.0, float(os.getenv("PICKLEBALL_BALL_SEMANTIC_GRACE_WINDOW_SECONDS", "0.20"))
        ),
        ball_semantic_rescue_min_consecutive_ticks=max(
            1, int(os.getenv("PICKLEBALL_BALL_SEMANTIC_RESCUE_MIN_CONSECUTIVE_TICKS", "2"))
        ),
        ball_semantic_rescue_min_motion_pixels=max(
            0.0, float(os.getenv("PICKLEBALL_BALL_SEMANTIC_RESCUE_MIN_MOTION_PIXELS", "15.0"))
        ),
        ball_semantic_evidence_freshness_seconds=max(
            0.0, float(os.getenv("PICKLEBALL_BALL_SEMANTIC_EVIDENCE_FRESHNESS_SECONDS", "0.50"))
        ),
        ball_semantic_conflict_penalty=_clamp_float(
            os.getenv("PICKLEBALL_BALL_SEMANTIC_CONFLICT_PENALTY", "0.25"), 0.0, 1.0
        ),
        ball_semantic_boundary_eval_enabled=os.getenv(
            "PICKLEBALL_BALL_SEMANTIC_BOUNDARY_EVAL_ENABLED", "true"
        ).lower()
        in {"1", "true", "yes"},
        enable_analysis_overlay_video=os.getenv("PICKLEBALL_ENABLE_ANALYSIS_OVERLAY_VIDEO", "true").lower()
        in {"1", "true", "yes"},
        enable_position_visualizations=os.getenv("PICKLEBALL_ENABLE_POSITION_VISUALIZATIONS", "true").lower()
        in {"1", "true", "yes"},
        visualization_language=os.getenv("PICKLEBALL_VISUALIZATION_LANGUAGE", "zh-CN"),
        kitchen_line_reference_distance_m=max(
            0.0,
            float(os.getenv("PICKLEBALL_KITCHEN_LINE_REFERENCE_DISTANCE_M", "0.9")),
        ),
        enable_projection_debug_jsonl=os.getenv("PICKLEBALL_ENABLE_PROJECTION_DEBUG_JSONL", "false").lower()
        in {"1", "true", "yes"},
        enable_projection_debug_overlay=os.getenv("PICKLEBALL_ENABLE_PROJECTION_DEBUG_OVERLAY", "false").lower()
        in {"1", "true", "yes"},
        near_clip_threshold=float(os.getenv("PICKLEBALL_NEAR_CLIP_THRESHOLD", "0.94")),
        player_identity_max_players=max(1, int(os.getenv("PICKLEBALL_PLAYER_IDENTITY_MAX_PLAYERS", "4"))),
        player_identity_lost_buffer_frames=max(
            1,
            int(os.getenv("PICKLEBALL_PLAYER_IDENTITY_LOST_BUFFER_FRAMES", "90")),
        ),
        player_identity_inactive_buffer_frames=max(
            1,
            int(os.getenv("PICKLEBALL_PLAYER_IDENTITY_INACTIVE_BUFFER_FRAMES", "180")),
        ),
        player_identity_interpolation_buffer_frames=max(
            1,
            int(os.getenv("PICKLEBALL_PLAYER_IDENTITY_INTERPOLATION_BUFFER_FRAMES", "90")),
        ),
        player_identity_lost_buffer_seconds=_seconds_env(
            "PICKLEBALL_PLAYER_IDENTITY_LOST_BUFFER_SECONDS",
            "PICKLEBALL_PLAYER_IDENTITY_LOST_BUFFER_FRAMES",
            1.0,
            reference_fps=90.0,
        ),
        player_identity_inactive_buffer_seconds=_seconds_env(
            "PICKLEBALL_PLAYER_IDENTITY_INACTIVE_BUFFER_SECONDS",
            "PICKLEBALL_PLAYER_IDENTITY_INACTIVE_BUFFER_FRAMES",
            2.0,
            reference_fps=90.0,
        ),
        player_identity_interpolation_buffer_seconds=_seconds_env(
            "PICKLEBALL_PLAYER_IDENTITY_INTERPOLATION_BUFFER_SECONDS",
            "PICKLEBALL_PLAYER_IDENTITY_INTERPOLATION_BUFFER_FRAMES",
            1.0,
            reference_fps=90.0,
        ),
        player_identity_match_threshold=_clamp_float(
            os.getenv("PICKLEBALL_PLAYER_IDENTITY_MATCH_THRESHOLD", "0.55"),
            0.0,
            1.0,
        ),
        player_identity_max_reconnect_distance_m=float(
            os.getenv("PICKLEBALL_PLAYER_IDENTITY_MAX_RECONNECT_DISTANCE_M", "2.5")
        ),
        player_identity_max_speed_mps=float(os.getenv("PICKLEBALL_PLAYER_IDENTITY_MAX_SPEED_MPS", "7.0")),
        player_identity_court_buffer_m=float(os.getenv("PICKLEBALL_PLAYER_IDENTITY_COURT_BUFFER_M", "0.75")),
        player_identity_smoothing_window=max(1, int(os.getenv("PICKLEBALL_PLAYER_IDENTITY_SMOOTHING_WINDOW", "5"))),
        # ---- 球员分析容量 ----
        player_analysis_hard_limit=max(1, int(os.getenv("PICKLEBALL_PLAYER_ANALYSIS_HARD_LIMIT", "4"))),
        # ---- 球员锁定配置（deprecated）----
        player_lock_target_player_count=max(1, int(os.getenv("PICKLEBALL_PLAYER_LOCK_TARGET_PLAYER_COUNT", "4"))),
        player_lock_bootstrap_min_frames=max(1, int(os.getenv("PICKLEBALL_PLAYER_LOCK_BOOTSTRAP_MIN_FRAMES", "60"))),
        player_lock_bootstrap_max_frames=max(1, int(os.getenv("PICKLEBALL_PLAYER_LOCK_BOOTSTRAP_MAX_FRAMES", "180"))),
        player_lock_min_observed_frames=max(1, int(os.getenv("PICKLEBALL_PLAYER_LOCK_MIN_OBSERVED_FRAMES", "8"))),
        player_lock_lock_min_hits=max(1, int(os.getenv("PICKLEBALL_PLAYER_LOCK_LOCK_MIN_HITS", "5"))),
        player_lock_plausible_min_hits=max(1, int(os.getenv("PICKLEBALL_PLAYER_LOCK_PLAUSIBLE_MIN_HITS", "3"))),
        player_lock_lost_grace_frames=max(0, int(os.getenv("PICKLEBALL_PLAYER_LOCK_LOST_GRACE_FRAMES", "3"))),
        player_lock_lost_max_frames_locked=max(
            1, int(os.getenv("PICKLEBALL_PLAYER_LOCK_LOST_MAX_FRAMES_LOCKED", "300"))
        ),
        player_lock_bootstrap_min_seconds=_seconds_env(
            "PICKLEBALL_PLAYER_LOCK_BOOTSTRAP_MIN_SECONDS",
            "PICKLEBALL_PLAYER_LOCK_BOOTSTRAP_MIN_FRAMES",
            1.0,
            reference_fps=60.0,
        ),
        player_lock_bootstrap_max_seconds=_seconds_env(
            "PICKLEBALL_PLAYER_LOCK_BOOTSTRAP_MAX_SECONDS",
            "PICKLEBALL_PLAYER_LOCK_BOOTSTRAP_MAX_FRAMES",
            3.0,
            reference_fps=60.0,
        ),
        player_lock_lost_grace_seconds=_seconds_env(
            "PICKLEBALL_PLAYER_LOCK_LOST_GRACE_SECONDS",
            "PICKLEBALL_PLAYER_LOCK_LOST_GRACE_FRAMES",
            0.1,
            reference_fps=30.0,
        ),
        player_lock_lost_max_seconds_locked=_seconds_env(
            "PICKLEBALL_PLAYER_LOCK_LOST_MAX_SECONDS_LOCKED",
            "PICKLEBALL_PLAYER_LOCK_LOST_MAX_FRAMES_LOCKED",
            10.0,
            reference_fps=30.0,
        ),
        player_lock_locked_conf=float(os.getenv("PICKLEBALL_PLAYER_LOCK_LOCKED_CONF", "0.06")),
        player_lock_tentative_conf=float(os.getenv("PICKLEBALL_PLAYER_LOCK_TENTATIVE_CONF", "0.12")),
        player_lock_searching_conf=float(os.getenv("PICKLEBALL_PLAYER_LOCK_SEARCHING_CONF", "0.20")),
        player_lock_reconnect_threshold=_clamp_float(
            os.getenv("PICKLEBALL_PLAYER_LOCK_RECONNECT_THRESHOLD", "0.45"), 0.0, 1.0
        ),
        player_lock_court_margin_ft=float(os.getenv("PICKLEBALL_PLAYER_LOCK_COURT_MARGIN_FT", "12.0")),
        player_lock_max_reconnect_distance_ft=float(
            os.getenv("PICKLEBALL_PLAYER_LOCK_MAX_RECONNECT_DISTANCE_FT", "15.0")
        ),
        player_lock_bootstrap_court_margin_ft=float(
            os.getenv("PICKLEBALL_PLAYER_LOCK_BOOTSTRAP_COURT_MARGIN_FT", "12.0")
        ),
        player_lock_lost_reconnect_court_margin_ft=float(
            os.getenv("PICKLEBALL_PLAYER_LOCK_LOST_RECONNECT_COURT_MARGIN_FT", "20.0")
        ),
        player_lock_enable_appearance_score=os.getenv("PICKLEBALL_PLAYER_LOCK_ENABLE_APPEARANCE_SCORE", "false").lower()
        in {"1", "true", "yes"},
        four_player_appearance_mode=os.getenv("PICKLEBALL_FOUR_PLAYER_APPEARANCE_MODE", "shadow").lower(),
        player_duplicate_track_iou_threshold=_clamp_float(
            os.getenv("PICKLEBALL_PLAYER_DUPLICATE_TRACK_IOU_THRESHOLD", "0.6"), 0.0, 1.0
        ),
        player_duplicate_track_sustain_frames=max(
            1, int(os.getenv("PICKLEBALL_PLAYER_DUPLICATE_TRACK_SUSTAIN_FRAMES", "3"))
        ),
        court_line_model_path=os.getenv("PICKLEBALL_COURT_LINE_MODEL_PATH")
        or _first_existing_path(model_dir, ["court-line/best.pt", "court-line/court-line-seg.pt"]),
        court_line_device=os.getenv("PICKLEBALL_COURT_LINE_DEVICE") or None,
        court_line_confidence=float(os.getenv("PICKLEBALL_COURT_LINE_CONFIDENCE", "0.35")),
        court_line_geometry_min_area_ratio=float(os.getenv("PICKLEBALL_COURT_LINE_GEOMETRY_MIN_AREA_RATIO", "0.03")),
        court_line_frame_ratio=_clamp_float(os.getenv("PICKLEBALL_COURT_LINE_FRAME_RATIO", "0.1"), 0.0, 0.95),
        enable_job_worker=os.getenv("PICKLEBALL_ENABLE_JOB_WORKER", "true").lower() in {"1", "true", "yes"},
        analysis_worker_mode=os.getenv("PICKLEBALL_ANALYSIS_WORKER_MODE", "embedded").lower(),
        analysis_worker_heartbeat_interval_seconds=max(
            0.5, float(os.getenv("PICKLEBALL_ANALYSIS_WORKER_HEARTBEAT_INTERVAL_SECONDS", "5"))
        ),
        analysis_worker_heartbeat_timeout_seconds=max(
            2.0, float(os.getenv("PICKLEBALL_ANALYSIS_WORKER_HEARTBEAT_TIMEOUT_SECONDS", "30"))
        ),
        analysis_worker_poll_interval_seconds=max(
            0.1, float(os.getenv("PICKLEBALL_ANALYSIS_WORKER_POLL_INTERVAL_SECONDS", "0.5"))
        ),
        analysis_worker_shutdown_grace_seconds=max(
            1.0, float(os.getenv("PICKLEBALL_ANALYSIS_WORKER_SHUTDOWN_GRACE_SECONDS", "10"))
        ),
        max_cpu_jobs=max(1, int(os.getenv("PICKLEBALL_MAX_CPU_JOBS", "1"))),
        job_stage_timeout_seconds=max(0, int(os.getenv("PICKLEBALL_JOB_STAGE_TIMEOUT_SECONDS", "0"))),
        job_max_retries=max(0, int(os.getenv("PICKLEBALL_JOB_MAX_RETRIES", "1"))),
        job_zombie_timeout_seconds=max(0, int(os.getenv("PICKLEBALL_JOB_ZOMBIE_TIMEOUT_SECONDS", "120"))),
        capture_take_late_event_grace_minutes=max(
            0, int(os.getenv("PICKLEBALL_CAPTURE_TAKE_LATE_EVENT_GRACE_MINUTES", "5"))
        ),
        serve_baseline_margin_ft=float(os.getenv("PICKLEBALL_SERVE_BASELINE_MARGIN_FT", "6.0")),
        serve_pre_still_window_seconds=float(os.getenv("PICKLEBALL_SERVE_PRE_STILL_WINDOW_SECONDS", "1.5")),
        serve_pre_still_gap_seconds=float(os.getenv("PICKLEBALL_SERVE_PRE_STILL_GAP_SECONDS", "0.2")),
        serve_post_rally_window_seconds=float(os.getenv("PICKLEBALL_SERVE_POST_RALLY_WINDOW_SECONDS", "3.0")),
        serve_min_gap_seconds=float(os.getenv("PICKLEBALL_SERVE_MIN_GAP_SECONDS", "6.0")),
        serve_pose_smooth_window_frames=max(1, int(os.getenv("PICKLEBALL_SERVE_POSE_SMOOTH_WINDOW_FRAMES", "5"))),
        serve_clip_pre_seconds=float(os.getenv("PICKLEBALL_SERVE_CLIP_PRE_SECONDS", "2.0")),
        serve_clip_post_seconds=float(os.getenv("PICKLEBALL_SERVE_CLIP_POST_SECONDS", "4.0")),
        enable_serve_debug_artifacts=os.getenv("PICKLEBALL_ENABLE_SERVE_DEBUG_ARTIFACTS", "true").lower()
        in {"1", "true", "yes"},
        enable_serve_debug_clips=os.getenv("PICKLEBALL_ENABLE_SERVE_DEBUG_CLIPS", "false").lower()
        in {"1", "true", "yes"},
        enable_serve_debug_overlay=os.getenv("PICKLEBALL_ENABLE_SERVE_DEBUG_OVERLAY", "false").lower()
        in {"1", "true", "yes"},
        serve_debug_clip_limit=max(0, int(os.getenv("PICKLEBALL_SERVE_DEBUG_CLIP_LIMIT", "20"))),
        enable_court_view_gate=os.getenv("PICKLEBALL_ENABLE_COURT_VIEW_GATE", "true").lower() in {"1", "true", "yes"},
        court_view_match_threshold=_clamp_float(
            os.getenv("PICKLEBALL_COURT_VIEW_MATCH_THRESHOLD", "0.75"),
            0.0,
            1.0,
        ),
        court_view_start_frames=max(1, int(os.getenv("PICKLEBALL_COURT_VIEW_START_FRAMES", "5"))),
        court_view_end_frames=max(1, int(os.getenv("PICKLEBALL_COURT_VIEW_END_FRAMES", "5"))),
        court_view_match_width=max(1, int(os.getenv("PICKLEBALL_COURT_VIEW_MATCH_WIDTH", "320"))),
        court_view_diagnostic_only=os.getenv("PICKLEBALL_COURT_VIEW_DIAGNOSTIC_ONLY", "false").lower()
        in {"1", "true", "yes"},
        court_view_skip_non_court_frames=os.getenv("PICKLEBALL_COURT_VIEW_SKIP_NON_COURT_FRAMES", "true").lower()
        in {"1", "true", "yes"},
        enable_detection_roi_filter=os.getenv("PICKLEBALL_ENABLE_DETECTION_ROI_FILTER", "true").lower()
        in {"1", "true", "yes"},
        detection_roi_padding_ratio=max(0.0, float(os.getenv("PICKLEBALL_DETECTION_ROI_PADDING_RATIO", "0.15"))),
        detection_roi_min_padding_px=max(0, int(os.getenv("PICKLEBALL_DETECTION_ROI_MIN_PADDING_PX", "24"))),
        capture_min_free_space_bytes=max(
            0, int(os.getenv("PICKLEBALL_CAPTURE_MIN_FREE_SPACE_BYTES", str(1024 * 1024 * 1024)))
        ),
        # CORS 来源：把环境变量里逗号分隔的字符串拆成列表；未设置则用默认值
        cors_origins=[origin.strip() for origin in cors_origins.split(",")]
        if cors_origins
        else Settings.model_fields["cors_origins"].default_factory(),
    )
    return settings


def rally_context_enabled_for(payload: object | None = None) -> bool:
    """Resolve the effective analysis flow for one task.

    ``None`` keeps API/worker callers compatible with the deployment default;
    an explicit task value chooses legacy/new while the deployment gate is on.
    """
    settings = get_settings()
    # The deployment flag remains a hard kill switch.  The task-level value
    # only chooses between new/legacy while the consumer is enabled.
    if not settings.rally_context_enabled:
        return False
    override = getattr(payload, "useRallyContext", None) if payload is not None else None
    return bool(override) if override is not None else True


# 把字符串环境变量解析成布尔值（"1"/"true"/"yes" 视为真，其余为假）
def _env_bool(value: str | None) -> bool:
    return (value or "").lower() in {"1", "true", "yes"}


# 把字符串转成浮点数，并限制在 [minimum, maximum] 区间内（防止配置越界）
def _clamp_float(value: str, minimum: float, maximum: float) -> float:
    return min(max(float(value), minimum), maximum)


def _seconds_env(seconds_name: str, legacy_frames_name: str, default_seconds: float, *, reference_fps: float) -> float:
    seconds_value = os.getenv(seconds_name)
    if seconds_value is not None:
        return max(0.0, float(seconds_value))
    frames_value = os.getenv(legacy_frames_name)
    if frames_value is not None:
        return max(0.0, float(frames_value) / max(reference_fps, 1.0))
    return default_seconds


# 在 base 目录下按 relative_paths 顺序找第一个真实存在的文件，返回其绝对路径字符串；都找不到返回 None
def _first_existing_path(base: Path, relative_paths: list[str]) -> str | None:
    for relative_path in relative_paths:
        candidate = base / relative_path
        if not candidate.is_absolute():
            candidate = Path.cwd() / candidate
        if candidate.exists():
            return str(candidate)
    return None
