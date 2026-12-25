// ── 通用基础类型 ──

/** 趋势方向 */
export type TrendDirection = "up" | "down" | "steady";

/** 球场模式 */
export type CourtMode = "movement";

/** 报告类型 */
export type ReportType = "movement" | "diagnosis" | "performance";

/** 分析任务状态 */
export type AnalysisJobStatus =
  | "uploaded"
  | "queued"
  | "processing"
  | "failed"
  | "completed"
  | "canceled"
  | "interrupted";

/** 规范化分析状态 */
export type AnalysisCanonicalStatus =
  | "queued"
  | "running"
  | "succeeded"
  | "failed"
  | "canceled"
  | "interrupted";

/** 分析阶段 ID */
export type AnalysisStageId =
  | "upload"
  | "queue"
  | "calibration"
  | "video-read"
  | "frame-sampling"
  | "detection"
  | "pose"
  | "tracking"
  | "projection"
  | "metrics"
  | "visualization"
  | "report"
  | string;

/** 摄像头角度 */
export type CameraAngle =
  | "baseline"
  | "sideline"
  | "elevated"
  | "unknown";

/** 比赛形式 */
export type MatchFormat = "singles" | "doubles";

/**
 * 应用路由路径。
 * 单一权威定义位于 `src/app/navigationTypes.ts`；此处仅再导出以保持遗留导入兼容，
 * 不得在此独立重复定义 `AppPath`，否则会与导航类型契约漂移。
 */
import type { AppPath, NavigateFn, RouteState } from "../app/navigationTypes";
export type { AppPath, NavigateFn, RouteState };

/** 洞察语气 */
export type InsightTone = "advantage" | "risk" | "error" | "training";

export type ShotType =
  | "发球"
  | "接发"
  | "第三拍"
  | "轻吊"
  | "抽击"
  | "重置"
  | "截击"
  | "扣杀"
  | "失误";

export type ShotResult =
  | "制胜分"
  | "受迫失误"
  | "非受迫失误"
  | "中性"
  | "建立优势";

// ── 报告/分析基础结构 ──

/** 质量等级 */
export type QualityBand = "high" | "medium" | "low";

/** 单项指标 */
export interface Metric {
  id: string;
  label: string;
  value: string;
  detail: string;
  trend: string;
  direction: TrendDirection;
}

/** 球场落点 */
export interface CourtPoint {
  id: string;
  x: number;           // X 坐标
  y: number;           // Y 坐标
  intensity: number;   // 密度强度
  label: string;
}

/** 球场路线 */
export interface CourtRoute {
  id: string;
  from: CourtPoint;  // 起点
  to: CourtPoint;    // 终点
  label: string;
  result: "得分" | "受迫回球" | "失误" | "相持";
}

/** 移动点 */
export interface MovementPoint {
  x: number;
  y: number;
}

/** 回合 */
export interface Rally {
  id: string;
  title: string;
  duration: string;
  shots: number;          // 拍数
  pattern: string;        // 模式
  result: string;         // 结果
  observation: string;    // 观察说明
}

/** 报告会话 */
export interface ReportSession {
  athlete: string;
  venue: string;
  date: string;
  level: string;
  reportId: string;
  summary: string;
  metrics: Metric[];
  landingPoints: CourtPoint[];   // 落点
  routes: CourtRoute[];          // 路线
  movementPath: MovementPoint[]; // 移动轨迹
  rallies: Rally[];
}

export interface Diagnosis {
  id: string;
  issue: string;
  severity: "高" | "中" | "低";
  evidence: string;
  suggestion: string;
  expectedOutcome: string;
  priority: string;
}

export interface TrainingRecommendation {
  id: string;
  issueId: string;
  title: string;
  learningContent: string;
  practiceTask: string;
  nextTarget: string;
  progress: {
    previous: number;
    current: number;
    target: number;
    unit: string;
  };
}

export interface HardwareMetric {
  id: string;
  label: string;
  value: string;
  detail: string;
}

export interface SweetZoneCell {
  id: string;
  row: number;
  col: number;
  intensity: number;
}

export interface HardwarePreview {
  phaseLabel: string;
  disclaimer: string;
  metrics: HardwareMetric[];
  sweetZone: SweetZoneCell[];
  highlightedCellId: string;
  fusionPoints: Array<{
    visual: string;
    sensor: string;
    insight: string;
  }>;
}

export interface CameraInfo {
  camera_id: string;
  name: string;
  stream_url: string;
  protocol: "rtsp" | "rtmp" | "http";
  username?: string;
  password?: string;
  created_at: string;
}

export interface CameraCreateRequest {
  camera_id: string;
  name: string;
  stream_url: string;
  protocol: "rtsp" | "rtmp" | "http";
  username?: string;
  password?: string;
}

export interface CameraUpdateRequest {
  camera_id: string;
  name: string;
}

export interface ProbeResult {
  camera_id: string;
  online: boolean;
  latency_ms?: number;
  resolution?: string;
  detected_at: string;
  error_message?: string;
}

// ── 单摄录制相关 ──

/** 单摄录制会话状态 */
export type RecordingSessionStatus = "recording" | "completed" | "failed" | "canceled";

/** 单摄录制启动请求 */
export interface RecordingStartRequest {
  camera_id: string;
  field_session_id?: string;
  court_name?: string;
  match_format?: "singles" | "doubles";
  camera_angle?: string;
  fps?: number;
  resolution?: string;
  auto_analyze_after_stop?: boolean;
  storage_root?: string;
}

/** 单摄录制会话 */
export interface RecordingSession {
  session_id: string;
  camera_id: string;
  field_session_id?: string;
  court_name: string;
  match_format: string;
  camera_angle: string;
  fps: number;
  resolution: string;
  auto_analyze_after_stop: boolean;
  status: RecordingSessionStatus;
  started_at: string;
  stopped_at?: string;
  duration_sec?: number;
  video_path?: string;
  video_id?: string;
  auto_analysis_job_id?: string;
  error_message?: string;
  capture_take_id?: string;
  storage_root?: string;
  session_dir?: string;
  storage_status?: string;
  display_title?: string; // 用户自定义显示标题（Library 卡片优先采用）
  display_date?: string; // 用户自定义比赛日期（Library 卡片优先采用）
}

// ── 双摄同步录制相关 ──

/** 双摄同步录制状态 */
export type SyncRecordingStatus = "recording" | "completed" | "failed" | "canceled";
export type SyncMergeStatus = "pending" | "running" | "completed" | "failed";

/** 同步片段状态 */
export type SyncSegmentStatus = "recording" | "completed" | "failed";

/** 摄像头槽位角色 */
export type CameraSlotRole = "cam_1" | "cam_2";

/** 摄像头槽位配置 */
export interface CameraSlotConfig {
  role: CameraSlotRole;
  camera_id: string;
  camera_angle: string;
  stream_url_snapshot: string;
}

export interface SyncSegmentFile {
  camera_id: string;
  role: CameraSlotRole;
  file_path: string;
  file_size: number;
  started_at?: string;
  ended_at?: string;
  error_message?: string;
}

export interface SyncSegment {
  segment_index: number;
  status: SyncSegmentStatus;
  files: SyncSegmentFile[];
  started_at?: string;
  ended_at?: string;
  restart_count: number;
  error_message?: string;
}

export interface SyncStartRequest {
  cam_1_id: string;
  cam_2_id: string;
  field_session_id?: string;
  court_name?: string;
  match_format?: "singles" | "doubles";
  cam_1_angle?: string;
  cam_2_angle?: string;
  fps?: number;
  resolution?: string;
  auto_analyze_after_stop?: boolean;
  storage_root?: string;
}

export interface SyncTestRequest {
  cam_1_id: string;
  cam_2_id: string;
  duration: number;
}

export interface SyncTestResult {
  success: boolean;
  cam_1_id: string;
  cam_2_id: string;
  duration_sec: number;
  cam_1_online: boolean;
  cam_2_online: boolean;
  cam_1_first_frame_url?: string | null;
  cam_2_first_frame_url?: string | null;
  cam_1_first_frame_exists: boolean;
  cam_2_first_frame_exists: boolean;
  cam_1_file_size: number;
  cam_2_file_size: number;
  cam_1_error?: string;
  cam_2_error?: string;
  test_completed_at?: string;
}

/** 双摄同步录制会话（后端格式） */
export interface SyncRecordingSession {
  session_id: string;
  field_session_id?: string;
  status: SyncRecordingStatus;
  camera_slots: Record<string, CameraSlotConfig>;  // 摄像头槽位配置
  segments: SyncSegment[];                          // 片段列表
  output_dir: string;                               // 输出目录
  default_analysis_video_id?: string;
  registered_video_ids?: Partial<Record<CameraSlotRole, string>>;
  video_availability?: Partial<Record<CameraSlotRole, "available" | "unavailable" | "pending">>;
  associated_video_paths: string[];
  court_name: string;
  match_format: string;
  fps: number;
  resolution: string;
  auto_analyze_after_stop: boolean;
  started_at?: string;
  stopped_at?: string;
  duration_sec?: number;
  error_message?: string;
  total_restarts: number;                           // 总重启次数
  capture_take_id?: string;
  storage_root?: string;
  session_dir?: string;
  storage_status?: string;
  display_mode?: "standard" | "showcase";
  showcase_runtime_id?: string;
  merge_status?: SyncMergeStatus;
  merge_error?: string;
  merge_started_at?: string;
  merge_completed_at?: string;
  merge_results?: Partial<Record<CameraSlotRole, {
    status: string;
    video_id?: string;
    output_path?: string;
    fragment_count?: number;
    error?: string | null;
  }>>;
  display_title?: string; // 用户自定义显示标题（Library 卡片优先采用）
  display_date?: string; // 用户自定义比赛日期（Library 卡片优先采用）
}

export interface SyncStopResponse {
  session: SyncRecordingSession;
  default_analysis_video_id?: string;
  analysis_available: boolean;
  analysis_blocked_reason?: string;
}

/** CaptureTake 轨道停止结果（后端格式） */
export interface CaptureTrackStopResult {
  track_id: string;
  slot: string;
  camera_id: string;
  analysis_role: string;
  status: string;
  video_id?: string;
  duration_ms?: number;
  fragment_count: number;
  restart_count: number;
}

/** CaptureTake 停止结果（后端格式） */
export interface CaptureStopResult {
  capture_take?: {
    id: string;
    field_session_id: string;
    capture_mode: string;
    source_session_type: string;
    source_session_id: string;
    status: string;
    started_at: string;
    ended_at?: string;
    duration_ms?: number;
    revision: number;
  };
  tracks: CaptureTrackStopResult[];
  analysis_available: boolean;
  default_analysis_track_id?: string;
  default_analysis_video_id?: string;
  analysis_blocked_reason?: string;
  warnings: string[];
}

// ── 场次（FieldSession） ──

/** 采集场次 */
export interface FieldSession {
  origin?: "capture" | "prerecorded_import";
  id: string;
  title: string;
  venue: string;
  court_name: string;
  capture_mode: string;   // 采集模式
  match_format: string;
  camera_setup: string;   // 摄像头配置
  display_mode?: "standard" | "showcase";
  status: string;
  notes: string;
  started_at?: string;
  ended_at?: string;
  created_at: string;
  updated_at: string;
}

/** 创建场次请求 */
export interface FieldSessionCreate {
  title?: string;
  venue?: string;
  court_name?: string;
  capture_mode?: string;
  match_format?: string;
  camera_setup?: string;
  display_mode?: "standard" | "showcase";
  notes?: string;
}

/** Field Session 元数据更新请求（卡片内联编辑：改标题/比赛日期） */
export interface FieldSessionUpdateRequest {
  title?: string;
  venue?: string;
  court_name?: string;
  notes?: string;
  started_at?: string;
}

export interface ShowcaseCameraStatus {
  slot: string;
  camera_id: string;
  connection_status: string;
  last_frame_at?: string | null;
  actual_inference_fps: number;
  actual_output_fps: number;
  latency_ms?: number | null;
  track_count: number;
  person_status: string;
  ball_status: string;
  degradation_reason?: string | null;
  frame_sequence: number;
}

export interface ShowcaseRuntimeStatus {
  runtime_id: string;
  capture_take_id: string;
  field_session_id?: string | null;
  status: string;
  recording_status: string;
  target_inference_fps: number;
  processing_width: number;
  jpeg_quality: number;
  ball_enabled: boolean;
  cameras: Record<string, ShowcaseCameraStatus>;
  degradation_reasons: string[];
  started_at: string;
  stopped_at?: string | null;
}

/** 场次删除结果 */
export interface FieldSessionDeleteResult {
  id: string;
  status: "deleted" | "blocked" | "not_found";
  detail: string;
}

// —— Session Timeline Event 类型 ——

export type TimelineEventType =
  | "session_note"
  | "non_play_start"
  | "non_play_end"
  | "game_start"
  | "game_end"
  | "set_start"
  | "set_end"
  | "rally_start"
  | "rally_end"
  | "score_update"
  | "score_correction"
  | "side_change"
  | "timeout_start"
  | "timeout_end"
  | "drill_start"
  | "drill_end"
  | "custom_marker"
  | "add_note"
  | "score_correction";

export type TimelineEventSource = "manual" | "algorithm" | "corrected" | "vidat_import";
export type TimelineEventPayload = Record<string, unknown>;

export interface SessionTimelineEvent {
  id: string;
  field_session_id: string;
  recording_session_id?: string;
  capture_take_id?: string;
  is_undone?: boolean;
  timestamp_ms: number;
  occurred_at: string;
  event_type: TimelineEventType;
  source: TimelineEventSource;
  label: string;
  note: string;
  payload_json: TimelineEventPayload;
  annotation_package_id?: string;
  vidat_import_audit_id?: string;
  created_at: string;
  updated_at: string;
}

export interface TimelineEventCreate {
  recording_session_id?: string;
  capture_take_id?: string;
  timestamp_ms?: number;
  occurred_at?: string;
  event_type: TimelineEventType;
  source?: TimelineEventSource;
  label?: string;
  note?: string;
  payload_json?: TimelineEventPayload;
}

export interface TimelineEventUpdate {
  timestamp_ms?: number;
  event_type?: TimelineEventType;
  source?: TimelineEventSource;
  label?: string;
  note?: string;
  payload_json?: TimelineEventPayload;
}

export interface TimelineEventListParams {
  event_type?: TimelineEventType;
  source?: TimelineEventSource;
  recording_session_id?: string;
  capture_take_id?: string;
  from_ms?: number;
  to_ms?: number;
  include_undone?: boolean;
}

// ── CaptureTake & Coding Actions ──

/** 编码动作类型 */
export type CodingActionType =
  | "start_set" | "start_game" | "start_next_rally"
  | "end_rally" | "end_game" | "end_set"
  | "toggle_non_play" | "start_timeout" | "change_side" | "add_note" | "undo"
  | "rally_result_a" | "rally_result_b" | "rally_replay" | "correct_score";

/** 比赛阶段 */
export type MatchPhase = "idle" | "rally_active" | "intermission";
/** 间歇类型 */
export type IntermissionKind = "between_rallies" | "timeout" | "side_change";

/** 编码动作请求 */
export interface CodingActionRequest {
  action: CodingActionType;
  timestamp_ms?: number;
  client_occurred_at?: string;
  client_action_id: string;         // 客户端幂等 ID
  expected_revision: number;        // 期望修订号（冲突检测）
  payload?: Record<string, unknown>;
}

/** 实时编码状态（服务端返回） */
export interface LiveCodingState {
  revision: number;
  set_ordinal: number;              // 当前盘序号
  game_ordinal: number;             // 当前局序号
  rally_ordinal: number;            // 当前分序号
  non_play: boolean;                // 是否非比赛状态
  match_phase?: MatchPhase;
  intermission_kind?: IntermissionKind;
  current_set_segment_id?: string;  // 当前盘段 ID
  current_game_segment_id?: string; // 当前局段 ID
  current_rally_segment_id?: string;// 当前分段 ID
  server_team?: "A" | "B" | null;  // 当前发球方
  score_a: number;                  // A 方得分
  score_b: number;                  // B 方得分
  scoring_mode: string;             // 计分模式
  scoring_ruleset_version?: string; // 规则版本
  recent_results: Array<{ winner: string | null; validity: string }>;  // 最近 N 分
  games_won_a: number;
  games_won_b: number;
  scoring_phase: "rally" | "serve_only";
  serving_side?: "left" | "right" | null;
  match_status: "not_started" | "in_progress" | "completed";
  match_winner?: "A" | "B" | null;
}

/** 编码动作响应 */
export interface CodingActionResponse {
  revision: number;
  created_events: Record<string, unknown>[];
  updated_segments: Record<string, unknown>[];
  live_state: LiveCodingState;
  timeline_events?: SessionTimelineEvent[];
  segments?: CaptureSegmentSummary[];
  duplicate?: boolean;
}

export interface CaptureTakeSummary {
  id: string;
  field_session_id: string;
  capture_mode: string;
  display_mode?: "standard" | "showcase";
  source_session_type: string;
  source_session_id: string;
  status: string;
  started_at: string;
  ended_at?: string;
  duration_ms?: number;
  revision: number;
  sync_anchor_status?: import("./syncAnchors").SyncAnchorStatus | null;
  /** 可播放视频源（来自 capture_tracks，按机位 cam_1→cam_2 排序） */
  video_ids?: string[];
}

/** 普通片段页使用的正式回合切分运行摘要（不暴露候选/QA 状态）。 */
export interface FormalSegmentationSummary {
  capture_take_id: string;
  status: string;
  run_id: string | null;
  model_package_id: string | null;
  model_version: string | null;
  generated_at: string | null;
  segment_count: number;
  window_plan_hash: string | null;
  artifact_available: boolean;
  detail?: string | null;
}

export interface CaptureSegmentSummary {
  id: string;
  capture_take_id?: string;
  segment_type: "set" | "game" | "rally" | "custom";
  ordinal: number;
  label: string;
  start_ms: number;
  end_ms?: number;
  corrected_start_ms?: number;
  corrected_end_ms?: number;
  corrected_at?: string | null;
  effective_start_ms?: number;
  effective_end_ms?: number;
  edit_version: number;
  edit_status: "active" | "superseded" | "archived";
  status: "open" | "closed" | "inferred" | "corrected";
  source: string;
  segmentation_run_id?: string | null;
  is_highlight: boolean;
  parent_segment_id?: string;
  boundary_review_status?: "pending" | "confirmed" | "corrected" | "excluded";
  boundary_review_note?: string | null;
  boundary_reviewed_at?: string | null;
  boundary_review_operation_id?: string | null;
  created_by_operation_id?: string | null;
}

export interface MatchStateSegmentationArtifactSummary {
  schema_version?: string;
  planning_job_id: string;
  capture_take_id: string;
  run_id: string;
  status: string;
  model?: Record<string, unknown>;
  input_provenance?: Record<string, unknown>;
  decoder?: Record<string, unknown>;
  state_summary?: Record<string, unknown>;
  state_timeline?: Array<Record<string, unknown>>;
  algorithm_segments: Array<Record<string, unknown>>;
  window_plan: {
    run_id: string;
    plan_hash: string;
    windows: Array<{ segment_id: string; start_ms: number; end_ms: number }>;
  };
}

export interface NavigationItem {
  id: string;
  label: string;
  shortLabel: string;
  path: AppPath;
}

export interface AnalysisUploadMetadata {
  fileName: string;
  fileSize?: number;
  sourceFps?: number;
  matchTitle: string;
  venue: string;
  matchDate: string;
  matchFormat: MatchFormat;
  cameraAngle: CameraAngle;
  athleteLabel: string;
  level: string;
  camera_id?: string;
  recording_session_id?: string;
  capture_take_id?: string;
  session_dir?: string;
  camera_slot?: "cam_1" | "cam_2";
}

/** 失败归因类别：回答「为什么失败」，与回答「哪一步失败」的 errorCode 正交。 */
export type AnalysisFailureClass =
  | "input_media"
  | "calibration"
  | "model_environment"
  | "resource_timeout"
  | "worker_lease"
  | "orchestration"
  | "internal_defect";

export const ANALYSIS_FAILURE_CLASS_LABELS: Record<AnalysisFailureClass, string> = {
  input_media: "输入或媒体问题",
  calibration: "标定或场地几何问题",
  model_environment: "模型或运行环境问题",
  resource_timeout: "资源不足或超时",
  worker_lease: "Worker 租约或心跳问题",
  orchestration: "任务编排问题",
  internal_defect: "代码缺陷或未归类",
};

export function analysisFailureClassLabel(value?: string | null): string {
  if (!value) return "未提供";
  return ANALYSIS_FAILURE_CLASS_LABELS[value as AnalysisFailureClass] ?? value;
}

/** 运行期间**首次**失败的证据；终态（取消 / 失联）不会清空它。 */
export interface AnalysisFailureEvidence {
  errorCode?: string | null;
  failureClass?: AnalysisFailureClass | null;
  stage?: string | null;
  attempt?: number | null;
  at?: string | null;
}

/** 一次阶段内重试的记录。 */
export interface AnalysisRetryHistoryEntry {
  stage: string;
  retryIndex: number;
  retryLimit: number;
  willRetry: boolean;
  failureClass?: AnalysisFailureClass | null;
  errorCode?: string | null;
  exceptionType?: string | null;
  exceptionDigest?: string | null;
  progressBefore?: number | null;
  progressAfter?: number | null;
  at?: string | null;
}

/** 运行轨迹的可用性摘要（事件本体按需单独读取，不内联进任务摘要）。 */
export interface AnalysisRunTraceStatus {
  availability: "available" | "partial" | "unavailable";
  reason?: string | null;
  target?: string | null;
  eventCount: number;
}

export type AnalysisRunTraceEventName =
  | "start"
  | "end"
  | "retry"
  | "fail"
  | "lease_lost"
  | "canceled"
  | "trace_sink_unavailable";

export interface AnalysisRunTraceEvent {
  schema_version: string;
  seq: number;
  ts: string;
  job_id: string;
  attempt: number;
  worker_id?: string | null;
  worker_run_id?: string | null;
  stage?: string | null;
  event: AnalysisRunTraceEventName;
  outcome?: string | null;
  error_code?: string | null;
  failure_class?: AnalysisFailureClass | null;
  exception_type?: string | null;
  exception_message?: string | null;
  traceback_digest?: string | null;
  traceback_frames?: string[];
  retry_index?: number | null;
  retry_limit?: number | null;
  will_retry?: boolean | null;
  progress_before?: number | null;
  progress_after?: number | null;
  detail?: string | null;
  from_stage?: string | null;
}

export interface AnalysisRunTraceResponse {
  job_id: string;
  availability: "available" | "partial" | "unavailable";
  reason: string | null;
  target: string;
  event_count: number;
  events: AnalysisRunTraceEvent[];
}

export interface AnalysisJobLogsResponse {
  job_id: string;
  lines: string[];
  availability: "available" | "partial" | "unavailable";
  reason?: string | null;
  scanned_files: string[];
  truncated: boolean;
}

export interface AnalysisStage {
  id: AnalysisStageId;
  label: string;
  status: "pending" | "active" | "done" | "partial" | "failed" | "skipped" | "unavailable" | "canceled";
  detail: string;
  startedAt?: string;
  endedAt?: string;
  durationMs?: number;
  progress?: number;
  errorCode?: string;
  publicMessage?: string;
  internalMessage?: string;
  /** 失败归因类别（取值见 ANALYSIS_FAILURE_CLASS_LABELS） */
  failureClass?: string;
  retryCount?: number;
  counters?: Record<string, unknown>;
}

export interface AnalysisJobSummary {
  sourceStatus?: "verified_recording" | "upload" | "unknown";
  sourceAssetRef?: { kind: "recording" | "sync_recording" | "prerecorded" | "upload"; sourceId: string } | null;
  id: string;
  analysisEngine?: "legacy_v1" | "modular_v1";
  planId?: string | null;
  planHash?: string | null;
  resultKind?: "legacy" | "modular";
  analysisTargets?: string[];
  nodeRuns?: AnalysisNodeRun[];
  resultCompleteness?: "complete" | "partial" | "none" | null;
  status: AnalysisJobStatus;
  canonicalStatus?: AnalysisCanonicalStatus;
  displayStatus?: AnalysisJobStatus;
  stage: AnalysisStageId;
  progress: number;
  createdAt: string;
  updatedAt: string;
  queuedAt?: string;
  startedAt?: string;
  finishedAt?: string;
  cancelRequestedAt?: string;
  canceledAt?: string;
  workerId?: string;
  workerPid?: number;
  workerRunId?: string;
  claimedAt?: string;
  workerHeartbeatAt?: string;
  lastProgressAt?: string;
  interruptedAt?: string;
  interruptionCode?: string;
  priority?: number;
  attempt?: number;
  inputSignature?: string;
  configSignature?: string;
  analysisVersion?: number;
  previousJobId?: string;
  frameStride?: number;
  metadata: AnalysisUploadMetadata;
  stages: AnalysisStage[];
  reportId?: string;
  errorMessage?: string;
  errorCode?: string;
  publicErrorMessage?: string;
  internalErrorMessage?: string;
  /** 运行期间首次失败的证据（终态不会清空，因此「曾失败后被取消」仍可读） */
  failureEvidence?: AnalysisFailureEvidence | null;
  /** 每次阶段内重试的记录 */
  retryHistory?: AnalysisRetryHistoryEntry[];
  /** 运行轨迹可用性摘要；轨迹事件请用 GET /jobs/{id}/run-trace 按需读取 */
  runTrace?: AnalysisRunTraceStatus | null;
  videoId?: string;
  calibrationId?: string;
  analysisMode?: "demo" | "real" | "limited";
  clipStartMs?: number | null;
  clipEndMs?: number | null;
  recordingSessionId?: string;
  cameraSlot?: "cam_1" | "cam_2";
  /** 任务实际使用的推理开关（YOLO 人体检测 / RTMPose 姿态识别），后端解析后固化 */
  enableModelInference?: boolean;
  enablePoseInference?: boolean;
  /** 任务类型：普通单视角 / 双摄多视角 Parent */
  analysisKind?: "single_view" | "multiview";
  executionMode?: "late_fusion_v1" | "joint_tracking_v2";
  jointRunId?: string | null;
  canonicalFrameId?: string | null;
  /** Frozen analysis roster referenced by this job, when the new identity workflow is active. */
  rosterSnapshotHash?: string | null;
  /** 可见性：internal = 双摄 Source Job，默认不进任务列表 */
  visibility?: "public" | "internal";
  jobRole?: "analysis" | "segmentation_prerequisite";
  /** internal Source Job 的 Parent 引用 */
  parentJobId?: string | null;
  /** 分析范围：child 恒 full；Parent 不适用 */
  analysisScope?: "full" | "perception" | null;
  /** 多视角编排状态（独立于 canonicalStatus） */
  orchestrationStatus?:
    | "none"
    | "waiting_segmentation"
    | "waiting_sources"
    | "fallback_ready"
    | "fusion_ready"
    | "fusing"
    | "composing"
    | "joint_ready"
    | "joint_tracking"
    | "completed";
  segmentationRequired?: boolean;
  segmentationPrerequisiteJobId?: string | null;
  segmentationRunId?: string | null;
  windowPlanHash?: string | null;
  segmentationStatus?: string | null;
  segmentationErrorCode?: string | null;
  segmentationArtifactRef?: string | null;
  /** 融合 Run 标识（执行融合前持久化） */
  fusionRunId?: string | null;
  /** Parent 对 owned child 的所有权映射（数组） */
  sourceJobs?: Array<{
    cameraSlot: string;
    jobId: string;
    cameraId?: string | null;
    courtOrientation?: "identity" | "rotate_180" | "mirror_x" | "mirror_y" | null;
  }>;
  /** 双摄任务参考机位 */
  referenceViewId?: string | null;
  /** 双摄任务只读展示输入清单；displayViewId 不属于创建/分析输入。 */
  jointViewInputs?: Array<{
    cameraSlot: string;
    captureTrackId?: string | null;
    cameraId?: string | null;
    videoId?: string | null;
    calibrationId?: string | null;
    courtOrientation?: "identity" | "rotate_180" | "mirror_x" | "mirror_y" | null;
    imageWidth?: number | null;
    imageHeight?: number | null;
    sourceTimestampOffsetMs?: number | null;
    sourceTimestampRate?: number | null;
    sourceTimestampMappingStatus?: "available" | "degraded" | "unavailable" | null;
  }>;
  multiviewViews?: Array<Record<string, unknown>>;
  /** 双摄任务各机位子进度 */
  sceneCalibrationRevision?: number | null;
  sceneCalibrationMode?: "metric" | "approximate";
  sceneCalibrationStatus?: "ready" | "degraded" | "invalidated" | "missing";
  /** 本任务实际采用的新/旧分析流程。 */
  rallyContextMode?: "new" | "legacy";
  viewRuns?: Record<string, { status: string; stage: string; progress: number }> | null;
}

export type AnalysisDeleteStatus = "deleted" | "blocked" | "not_found" | "failed";

/** 多视角产物清单（Parent 唯一产品出口，前端只消费它，不接触 fusion run） */
export interface FusedManifest {
  schema_version?: string;
  requested_mode?: string;
  effective_mode?: string;
  canonical_frame_id?: string | null;
  analysis_source?: {
    mode: string;
    source_job_id?: string;
    source_view?: string;
    reason?: string;
    requested_mode?: string;
    effective_mode?: string;
  };
  artifacts?: {
    playerTrajectory?: { source?: string; url?: string };
    fusionDiagnostics?: { url?: string };
    referenceOverlay?: { source?: string };
  };
}

/** 球场端位置（MVP 人工确认的产品语义，而非算法枚举） */
export type CourtEndChoice = "end_a" | "end_b";

export interface AnalysisDeleteResult {
  job_id: string;
  status: AnalysisDeleteStatus;
  detail: string;
}

export interface VideoMetadata {
  id: string;
  original_filename: string;
  content_type?: string;
  size_bytes: number;
  path: string;
  uploaded_at: string;
  /** 视频来源：upload=用户上传（Library upload 素材），也可能是 recording 等录制注册视频 */
  source?: string;
  display_title?: string; // 用户自定义显示标题（Library 卡片优先采用）
  display_date?: string; // 用户自定义比赛日期（Library 卡片优先采用）
}

export interface VideoUploadResponse {
  video: VideoMetadata;
}

export interface VideoCatalogResponse {
  videos: VideoMetadata[];
}

export interface CalibrationPoint {
  x: number;
  y: number;
}

export interface ManualCalibrationResponse {
  calibration_id: string;
  homography: number[][];
  inverse_homography: number[][];
  quality: {
    reprojection_error: number;
    status: "ok" | "warning";
  };
}

export type AutomaticCalibrationStatus = "available" | "accepted" | "rejected" | "unavailable" | "error";

export interface AutomaticCalibrationKeypoints {
  top_left: CalibrationPoint;
  top_right: CalibrationPoint;
  bottom_right: CalibrationPoint;
  bottom_left: CalibrationPoint;
}

export interface AutomaticCalibrationResponse {
  status: AutomaticCalibrationStatus;
  detail: string;
  suggestion_id?: string;
  selected_frame?: {
    video_id: string;
    frame_index: number;
    timestamp_seconds: number;
    width: number;
    height: number;
  };
  keypoints?: AutomaticCalibrationKeypoints;
  confidence?: number;
  quality?: {
    reprojection_error: number;
    status: "ok" | "warning";
  };
  mask: {
    model_configured: boolean;
    model_path?: string;
    confidence?: number;
    mask_area_ratio?: number;
    line_count: number;
    detail: string;
  };
  preview_image_url?: string;
  calibration_id?: string;
  reference?: ReferenceLineDiagnostics;
  confidence_breakdown?: ConfidenceBreakdown;
}

export interface ReferenceLineDiagnostics {
  reference_score: number;
  coverage: number;
  supported_lines: number;
  total_lines: number;
  tolerance_px: number;
  line_count_supported: number;
  passing_line_names: string[];
  rejection_reason?: string;
  summary: string;
}

export interface ConfidenceBreakdown {
  segmentation: number;
  geometry: number;
  reference: number;
  combined: number;
}

export interface PipelineStageResult {
  id: string;
  label: string;
  status: "pending" | "active" | "done" | "failed" | "skipped" | "unavailable" | "canceled";
  detail: string;
  started_at?: string;
  finished_at?: string;
  duration_ms?: number;
  progress?: number;
  error_code?: string;
  public_message?: string;
  internal_message?: string;
  retry_count?: number;
  counters?: Record<string, unknown>;
}

export interface PipelineTrackPoint {
  frame_index: number;
  timestamp_seconds: number;
  track_id: string;
  image_point: CalibrationPoint;
  confidence: number;
  side: "near" | "far" | "unknown";
  court_point: CalibrationPoint;
}

export interface FrameSourceSize {
  width: number;
  height: number;
}

export interface DetectionOverlayBox {
  frame_index: number;
  timestamp_seconds: number;
  bbox: [number, number, number, number] | number[];
  confidence: number;
  class_name: "person";
  track_id?: string;
  /** canonical 球员身份（Player_1..Player_4）；未关联时为空。原始 track_id 不作为展示身份。 */
  player_id?: string;
  /** 后端生成的 canonical 展示标签；前端在相同 track 的身份恢复时可补全。 */
  label?: string;
  source_width: number;
  source_height: number;
}

export interface DetectionOverlayFrame {
  frame_index: number;
  timestamp_seconds: number;
  detections: DetectionOverlayBox[];
}

export interface TrackingOverlayArtifact {
  job_id: string;
  video_id?: string;
  status: "available" | "no_detections" | "unavailable";
  detail: string;
  source: FrameSourceSize;
  fps: number;
  frame_count: number;
  processed_frame_count: number;
  frame_stride: number;
  frames: DetectionOverlayFrame[];
}

// ---- multiview-fused-player-overlay.v1（joint 模式正式球员叠加层）-----------

export type FusedPlayerEvidenceType =
  | "base_observed" // F0 strong/base 真实观测
  | "guided_observed" // F0 guided_roi 真实观测（跨摄 guidance 重检测成功）
  | "refined_observed" // accepted F1 recovered observation
  | "cross_view_projected" // 本 view 无观测，donor 真实观测 + 投影补全
  | "predicted_only" // 双 view 无观测，短时预测兜底
  | "bootstrap_backfill" // 启动 bootstrap 窗口内 retrospective 真实观测回填（display-only）
  | "continuity_linked"; // 前后都已确认同一球员，短暂断开的几帧按连续性接上（display-only）

export type FusedPlayerBBoxSource = "last_good_bbox_reanchored" | "view_scale_profiled" | "none" | "continuity_detection" | "continuity_interpolated";

export interface FusedPlayerOverlayEntity {
  player_id: string;
  label?: string;
  /** 图像空间检测框 [x1,y1,x2,y2]；cross_view/predicted 且无历史 bbox 时为 null */
  bbox: [number, number, number, number] | number[] | null;
  footpoint?: [number, number] | number[] | null;
  evidence_type: FusedPlayerEvidenceType;
  /** 真实 detector/recovered evidence 的原始置信（cross_view 来自 donor） */
  source_confidence: number;
  /** 该 presentation entity 值得展示的程度（builder 决策输出） */
  overlay_confidence: number;
  donor_quality?: number | null;
  /** cross_view_projected 必须携带 donor view */
  donor_view?: string | null;
  donor_global_player_id?: string | null;
  target_player_slot?: string | null;
  geometry_residual_ft?: number | null;
  bbox_memory_owner_global_id?: string | null;
  uncertainty_ft?: number | null;
  bbox_source?: FusedPlayerBBoxSource | null;
  provenance?: "offline_refinement" | null;
  /** 迟滞状态机当前展示状态（stabilize-multiview-overlay-display） */
  display_state?: string | null;
  /** bbox 是否来自 stale memory（前端可淡化） */
  bbox_stale?: boolean;
  /** last real observed 距今毫秒（单一 freshness 权威） */
  bbox_age_ms?: number | null;
  display_reason?: string | null;
  projection_rejection_reason?: string | null;
  bbox_footpoint_residual_px?: number | null;
  presentation_geometry_reused?: boolean;
  previous_display_state?: string | null;
  display_transition_count?: number;
  display_state_sequence?: string[];
  display_window_start_ms?: number | null;
  /** bootstrap_backfill 携带的 canonical court 坐标 [x, y]（英尺），供小地图消费；其余类型可为 null */
  canonical_court_position_ft?: [number, number] | number[] | null;
}

export interface FusedPlayerOverlayFrame {
  frame_index: number;
  source_frame_index?: number | null;
  timestamp_seconds: number;
  players: FusedPlayerOverlayEntity[];
  anonymous_observations?: Array<{
    observation_id: string;
    bbox?: [number, number, number, number] | number[] | null;
    footpoint?: [number, number] | number[] | null;
    source_confidence: number;
    evidence_type: "base_observed" | "guided_observed";
  }>;
}

export interface FusedPlayerOverlayView {
  view_id: string;
  video_id?: string | null;
  status: "available" | "no_detections" | "unavailable";
  detail: string;
  source: { width: number; height: number };
  frames: FusedPlayerOverlayFrame[];
}

export interface OverlayPlaybackIndex {
  schema_version: "overlay-playback.v1";
  chunk_seconds: number;
  generation: string;
  url: string;
  chunks: Record<string, number[]>;
}

export interface FusedPlayerOverlayArtifact {
  playback?: OverlayPlaybackIndex;
  schema_version: "multiview-fused-player-overlay.v1" | "multiview-fused-player-overlay.v2";
  job_id: string;
  video_id?: string;
  reference_view_id: string;
  status: "available" | "no_detections" | "unavailable";
  detail: string;
  frame_count: number;
  processed_frame_count: number;
  source: { width: number; height: number };
  frames: FusedPlayerOverlayFrame[];
  /** v2/兼容扩展：同一 canonical tick 的按视角 image-space 投影。 */
  views?: Record<string, FusedPlayerOverlayView>;
  diagnostics?: Record<string, unknown>;
}

/** four-player-identification-quality.v1（四人身份稳定性与外观诊断） */
export interface PlayerAppearanceQualitySummary {
  descriptor_attempts: number;
  descriptor_available: number;
  mean_quality?: number | null;
  template_updates: number;
  template_freezes: number;
  template_age_ticks?: number | null;
  decision_contributions: number;
  decision_supports: number;
  decision_conflicts: number;
  effective_weight: number;
  fallback_reason?: string | null;
}

export interface PlayerIdentificationQualitySummary {
  player_id: string;
  detection_ticks: number;
  canonical_ticks: number;
  detection_coverage: number;
  canonical_coverage: number;
  longest_gap_seconds: number;
  source_track_history: Record<string, number[]>;
  source_track_count: number;
  reconnect_count: number;
  identity_switch_count: number;
  duplicate_binding_count: number;
  cross_side_count: number;
  ambiguous_count: number;
  quarantined_count: number;
  accepted_count: number;
  appearance: PlayerAppearanceQualitySummary;
}

export interface FourPlayerIdentificationQuality {
  schema_version: "four-player-identification-quality.v1";
  job_id: string;
  baseline_job_id?: string | null;
  status: "available" | "unavailable" | "failed";
  detail: string;
  algorithm_version: string;
  config_signature?: string | null;
  attempted_ticks?: number;
  duration_seconds?: number;
  confirmed_roster_count?: number;
  players: Record<string, PlayerIdentificationQualitySummary>;
  funnel?: Record<string, number>;
  camera_profiles?: Record<string, Record<string, unknown>>;
  hard_invariants?: Record<string, boolean>;
  absolute_gates?: Record<string, boolean>;
  verdict: "pass" | "fail" | "unavailable";
  failure_reasons?: string[];
}

/** player-display-diagnostics.v1（joint 模式逐球员逐 stage 显示漏斗） */
export type ExpectedRegionStatus =
  | "available"
  | "prediction_unavailable"
  | "uncertainty_too_high"
  | "target_geometry_unavailable";

export interface PlayerDisplayDiagnosticsRow {
  canonical_tick: number;
  timestamp_ms: number;
  /** canonical Player_N（产物层直接存 Player_N，不暴露 global id） */
  player_id: string;
  view_id: string;
  frame_status: string;
  expected_region_status: ExpectedRegionStatus;
  expected_image_position?: [number, number] | number[] | null;
  /** expected region 不可用时为 null（非 0） */
  eligible_detections_in_expected_gate: number | null;
  eligible_detection_present: boolean;
  position_present: boolean;
  court_position_present: boolean;
  projection_status?: string | null;
  projection_confidence?: number | null;
  formal_observation_emitted: boolean;
  formal_local_observation: boolean;
  local_player_id?: string | null;
  tracking_status?: string | null;
  global_associated: boolean;
  association_reason?: string | null;
  binding_visibility?: string | null;
  /** 连续 available global-view miss 计数（fast path 触发依据；缺失按 0） */
  available_miss_streak?: number;
  guidance_status?: string | null;
  guidance_skip_reason?: string | null;
  /** guidance 触发来源：visibility_age | available_miss | null */
  guidance_trigger_source?: string | null;
  /** same-tick usable-candidate recovery（B-Phase-2） */
  pre_association_status?: string | null;
  same_tick_guidance_status?: string | null;
  /** reference 槽位身份冲突（两个 global 抢同一 Player_N；旧产物按 false） */
  roster_conflict?: boolean;
  /** local slot rebind diagnostics（旧产物缺失时为 unavailable） */
  local_slot?: string | null;
  local_identity_epoch?: number | null;
  tracklet_lineage_id?: string | null;
  local_slot_reassociation_status?: string | null;
  incumbent_global_player_id?: string | null;
  challenger_global_player_id?: string | null;
  reassociation_evidence_count?: number | null;
  reassociation_reason?: string | null;
  /** 查询 API 合并的 fused overlay 展示层信息（可选） */
  overlay_evidence_type?: string | null;
  overlay_bbox_source?: string | null;
}

export interface PlayerDisplayDiagnosticsResponse {
  job_id: string;
  player_id: string;
  timestamp_ms: number;
  window_ms: number;
  status: string;
  detail: string;
  rows: PlayerDisplayDiagnosticsRow[];
  events?: Array<Record<string, unknown>>;
  /** 产物缺失/不可用时后端返回结构化 unavailable（fix-multiview-player-identity T1.3） */
  error?: { code: string; message: string; job_id?: string };
}

export interface PoseKeypoint {
  name: string;
  x: number;
  y: number;
  confidence: number;
  visible: boolean;
}

export interface SkeletonEdge {
  from_keypoint: string;
  to_keypoint: string;
}

export interface PoseSubject {
  track_id: string;
  bbox: [number, number, number, number] | number[];
  confidence: number;
  keypoints: PoseKeypoint[];
}

export interface PoseOverlayFrame {
  frame_index: number;
  timestamp_seconds: number;
  subjects: PoseSubject[];
}

export interface PoseOverlayArtifact {
  playback?: OverlayPlaybackIndex;
  job_id: string;
  video_id?: string;
  status: "available" | "no_poses" | "unavailable";
  detail: string;
  keypoint_schema: string;
  source: FrameSourceSize;
  skeleton_edges: SkeletonEdge[];
  frames: PoseOverlayFrame[];
  reference_view_id?: string;
  timing_provenance?: Record<string, unknown>;
  views?: Record<string, Pick<PoseOverlayArtifact, "video_id" | "source" | "status" | "frames"> & { detail?: string }>;
}

export interface BallTrajectorySample {
  frame_index: number;
  timestamp_sec: number;
  image_xy?: [number, number] | number[] | null;
  court_xy?: [number, number] | number[] | null;
  confidence?: number | null;
  visible?: boolean;
  accepted?: boolean;
  interpolated?: boolean;
  candidate_count?: number;
  source?: string;
  in_bounds?: boolean | null;
}

export interface BallTrajectoryArtifact {
  schema_version: string;
  job_id: string;
  status: "available" | "partial" | "no_candidates" | "no_detections" | "unavailable" | "skipped" | "failed";
  detail: string;
  coordinate_system?: {
    image?: string;
    court?: string;
    court_width?: number;
    court_length?: number;
  };
  filtering?: Record<string, unknown>;
  samples: BallTrajectorySample[];
  reference_view_id?: string;
  source?: FrameSourceSize;
  views?: Record<string, Pick<BallTrajectoryArtifact, "status" | "detail" | "source" | "samples">>;
}

export interface BounceEventCandidate {
  event_id: string;
  frame_index: number;
  timestamp_sec: number;
  image_xy: [number, number] | number[];
  court_xy?: [number, number] | number[] | null;
  confidence: number;
  detection_method: string;
  diagnostics?: Record<string, unknown>;
  rally_id?: string | null;
}

export interface BounceEventsArtifact {
  schema_version: string;
  job_id: string;
  status: "available" | "no_candidates" | "partial" | "unavailable" | "skipped" | "failed";
  detail: string;
  coordinate_system?: {
    image?: string;
    court?: string;
    court_width?: number;
    court_length?: number;
  };
  detection_method?: string;
  events: BounceEventCandidate[];
}

// ---- 事件切分重建球轨迹（第三套产物，前端按段直接渲染） ----

export type ReconstructedSampleSource = "detected" | "interpolated" | "predicted" | "model_predicted" | "anchor";

export interface ReconstructedBallTrajectorySample {
  frame_index: number;
  timestamp_sec: number;
  court_xy?: [number, number] | number[] | null;
  image_xy?: [number, number] | number[] | null;
  estimated_height_ft?: number | null;
  source: ReconstructedSampleSource;
  validity?: "valid" | "invalid" | string;
  confidence?: number | null;
  height_source?: string | null;
  height_confidence?: number | null;
  height_uncertainty_ft?: number | null;
  height_validity?: "valid" | "unknown" | "unknown_open_end" | string;
  gap_length_frames?: number | null;
  reprojection_error_px?: number | null;
  source_view_id?: string | null;
  source_view_ids?: string[];
  provenance?: "detected" | "interpolated" | "predicted" | "stereo_anchor_constrained" | "single_view_visual_fit" | string;
}

export type BallEndpointOutcome = "in_court" | "legal_out_candidate" | "calibration_uncertain" | "environment_outlier" | string;

export interface ReconstructedTrajectoryEndpoint {
  position?: "start" | "end";
  event_id?: string | null;
  event_type?: "hit" | "bounce" | "loss" | "serve_reset" | "end_of_stream" | "unknown" | string;
  timestamp_sec?: number | null;
  confidence?: number | null;
  court_xy?: [number, number] | number[] | null;
  court_location?: "inside_court" | "outside_line" | "unknown" | string;
  outcome_classification?: BallEndpointOutcome;
  calibration_uncertainty_ft?: number | null;
  automatic_adjudication?: boolean;
  non_adjudication_notice?: string | null;
  rejection_reasons?: string[];
}

export interface ReconstructedImagePathSample {
  frame_index: number;
  timestamp_sec: number;
  image_xy?: [number, number] | number[] | null;
  source?: ReconstructedSampleSource | string;
  provenance?: string;
  confidence?: number | null;
  validity?: string;
  gap_length_seconds?: number | null;
  gap_boundary_reason?: string | null;
  display_break?: boolean;
}

export interface ReconstructedTrajectoryAnchor {
  anchor_id: string;
  anchor_type: "bounce" | "contact" | "raw_endpoint" | "loss";
  frame_index: number;
  court_xy?: [number, number] | number[] | null;
  height_ft?: number | null;
  confidence?: number;
  uncertainty_ft?: number;
}

export interface ReconstructedTrajectoryQuality {
  observation_coverage?: number;
  detection_score?: number;
  image_fit_rmse_px?: number | null;
  fit_score?: number;
  predicted_ratio?: number;
  continuity_score?: number;
  anchor_confidence?: number;
  event_confidence?: number;
  physical_plausibility?: number;
  net_crossing_status?: "not_expected" | "expected" | "estimated" | "implausible" | "unknown";
  height_confidence?: number;
  overall?: number;
  display_level?: "high" | "medium" | "low" | "none";
  metric_validity?: "approximate_multiview" | "visualization_only" | "unavailable" | string;
  display_eligible?: boolean;
}

export type ShotOwnershipStatus = "confirmed" | "ambiguous" | "unassigned" | "not_applicable";

export type ReconstructedBallTrajectoryMode =
  | "event_anchored_2_5d"
  | "dual_anchor_warp"
  | "single_anchor_warp"
  | "image_only"
  | "local_visual_arc"
  | "multiview_estimated_3d"
  | "stereo_estimated_3d"
  | "stereo_anchored_2_5d"
  | "single_view_event_anchored_2_5d"
  | "single_view_visual_arc"
  | "unavailable"
  | "hybrid_segmented";

export interface ReconstructedBallTrajectorySegment {
  segment_id: string;
  reconstruction_mode: ReconstructedBallTrajectoryMode;
  status: "available" | "unavailable" | "reconstructed" | "insufficient_spatial_anchors" | "FULL_ESTIMATED_3D" | "PARTIAL_3D" | "LANDING_ONLY" | "UNAVAILABLE";
  start_event_id?: string | null;
  end_event_id?: string | null;
  start_event_type?: string | null;
  end_event_type?: string | null;
  boundary_reason?: string;
  fit_space?: string;
  model?: string;
  anchors: ReconstructedTrajectoryAnchor[];
  quality?: ReconstructedTrajectoryQuality;
  samples: ReconstructedBallTrajectorySample[];
  shot_id?: string | null;
  hitter_player_id?: string | null;
  hitter_render_slot?: string | null;
  ownership_status?: ShotOwnershipStatus;
  ownership_confidence?: number | null;
  ownership_source_event_id?: string | null;
  // v3（多视角估算三维）指标与覆盖率
  reprojection_error_px?: number;
  stereo_coverage?: number;
  prediction_ratio?: number;
  metrics?: MultiviewBallTrajectoryMetrics;
  display_level?: "high" | "medium" | "low" | "none";
  display_eligible?: boolean;
  quality_gate_summary?: {
    schema_version?: string;
    observed_count?: number;
    observed_ratio?: number;
    interpolated_count?: number;
    predicted_count?: number;
    predicted_ratio?: number;
    stereo_coverage?: number;
    display_eligible_reason?: string;
  };
  metric_validity?: "approximate_multiview" | "visualization_only" | "unavailable" | string;
  metric_eligibility?: {
    speed?: boolean;
    peak_height?: boolean;
    authoritative_landing?: boolean;
    reason?: string | null;
  };
  primary_view_id?: string | null;
  secondary_view_id?: string | null;
  primary_view_reason?: string | null;
  image_paths_by_view?: Record<string, ReconstructedImagePathSample[]>;
  video_overlay?: {
    render_view_id?: string | null;
    available?: boolean;
    path_source?: "native_target_view" | "reprojected_target_view" | "unavailable" | string;
    reason?: string | null;
  };
  start_endpoint?: ReconstructedTrajectoryEndpoint | null;
  end_endpoint?: ReconstructedTrajectoryEndpoint | null;
  height_validity?: "valid" | "unknown" | "unknown_open_end" | string;
  height_quality_reason?: string | null;
}

export interface ReconstructedBallTrajectoryAttribution {
  candidate_id?: string;
  status?: ShotOwnershipStatus;
  player_id?: string | null;
  render_slot?: string | null;
  confidence?: number;
  score_margin?: number;
  attributed_frame_index?: number | null;
  method?: string;
  candidate_scores?: Array<{ player_id: string; score: number }>;
}

export interface ReconstructedBallTrajectoryEvent {
  event_id: string;
  event_type: "hit" | "bounce" | "loss" | "serve_reset" | "end_of_stream";
  frame_index: number;
  timestamp_sec: number;
  image_xy?: [number, number] | number[] | null;
  court_xy?: [number, number] | number[] | null;
  confidence?: number;
  source?: string;
  diagnostics?: Record<string, unknown>;
  event_status?: "confirmed" | "ambiguous";
  hitter_player_id?: string | null;
  hitter_render_slot?: string | null;
  ownership_status?: ShotOwnershipStatus;
  ownership_confidence?: number | null;
  ownership_source_event_id?: string | null;
  attribution?: ReconstructedBallTrajectoryAttribution | null;
  height_ft?: number | null;
  height_source?: string | null;
  height_confidence?: number | null;
  height_uncertainty_ft?: number | null;
}

export interface PlayerRosterEntry {
  player_id: string;
  render_slot?: string | null;
  initial_side?: string | null;
}

export interface ReconstructedBallTrajectoryArtifact {
  schema_version: string;
  job_id: string;
  status: "available" | "no_candidates" | "partial" | "unavailable" | "skipped" | "failed";
  detail: string;
  reconstruction_mode: ReconstructedBallTrajectoryMode;
  /** 任务视频的参考/渲染视角；segment.primary_view_id 仅用于重建质量。 */
  reference_view_id?: string | null;
  render_view_id?: string | null;
  video_overlay_policy?: {
    window_semantics?: "half_open" | string;
    retention_policy?: "single_active_segment" | string;
    path_coordinate_space?: "render_view_id" | string;
  };
  coordinate_semantics?: {
    xy?: string;
    z?: string;
    metric_validity?: string;
    validity?: string;
    scene_calibration_revision?: number | null;
    height_uncertainty_ft?: number | null;
  };
  player_roster?: PlayerRosterEntry[];
  events: ReconstructedBallTrajectoryEvent[];
  segments: ReconstructedBallTrajectorySegment[];
  // v3（多视角估算三维）落点权威与整体可用状态
  bounce_source?: string;
  landing_point?: {
    landing_x_ft?: number | null;
    landing_y_ft?: number | null;
    landing_source?: string;
    landing_validity?: string;
    geometry_quality?: number;
  } | null;
  overall_status?: "FULL_ESTIMATED_3D" | "PARTIAL_3D" | "LANDING_ONLY" | "UNAVAILABLE";
  display_trajectory_status?: "available" | "degraded" | "unavailable";
  quality_summary?: {
    stereo_coverage?: number;
    reprojection_error_px?: number;
    prediction_ratio?: number;
    measurement_count?: number;
    average_speed_validity?: string;
  };
  diagnostics?: Record<string, unknown>;
  pipeline_status?: string;
}

export interface MultiviewBallTrajectoryMetrics {
  average_speed_kmh?: number | null;
  average_speed_validity?: "estimated" | "unavailable";
  speed_eligibility_reason?: string | null;
  peak_height_ft?: number | null;
  net_height_ft?: number | null;
  derived_from?: string;
}

export interface MultiviewStereoMeasurement {
  take_timestamp_ms: number;
  cam1_timestamp_ms: number;
  cam2_timestamp_ms: number;
  cam1_image_xy: [number, number];
  cam2_image_xy: [number, number];
  estimated_xy_ft: [number, number];
  estimated_z_ft: number;
  reprojection_error_cam1_px: number;
  reprojection_error_cam2_px: number;
  geometry_quality: number;
  confidence: number;
  source: string;
  sync_error_ms?: number;
  stereo_time_delta_ms?: number;
  canonical_tick?: number | null;
  cam1_source_frame_index?: number | null;
  cam2_source_frame_index?: number | null;
  scene_calibration_revision?: number | null;
  camera_model_source?: string;
  metric_validity?: string;
  height_uncertainty_ft?: number | null;
  scene_quality?: Record<string, unknown>;
}

export interface MultiviewBallStereoEvidenceArtifact {
  schema_version: string;
  take_id?: string;
  measurements: MultiviewStereoMeasurement[];
  pairings?: unknown[];
  diagnostics?: Record<string, unknown>;
  source_context?: Record<string, unknown>;
  content_sha256?: string;
}

export interface ServeEventCandidate {
  id: string;
  timestamp_seconds: number;
  frame_index: number;
  confidence: number;
  seek_time_seconds: number;
  reason: string;
  source_signals: Array<"tracking" | "pose" | "trajectory" | "roi" | "video">;
  track_id?: string;
  player_id?: string;
  start_time_seconds?: number;
  end_time_seconds?: number;
  detection_mode?: "pose" | "roi" | "trajectory" | "tracking";
  context_state?: "ready_to_serve" | "candidate" | "rejected" | "unavailable";
  court_position?: [number, number] | number[];
  court_unit?: string;
  signals?: {
    baseline_position_score?: number;
    pre_stillness_score?: number;
    arm_motion_peak_score?: number;
    roi_motion_peak_score?: number;
    rally_after_score?: number;
    receiver_waiting_score?: number;
  };
}

export interface ServeEventsArtifact {
  job_id: string;
  video_id?: string;
  status: "available" | "no_candidates" | "partial" | "unavailable";
  detail: string;
  detector_version: string;
  duration_seconds?: number;
  fps: number;
  frame_count: number;
  processed_frame_count: number;
  frame_stride: number;
  detection_mode?: "pose" | "roi" | "trajectory" | "tracking";
  available_signals?: Array<"tracking" | "pose" | "trajectory" | "roi" | "video">;
  coverage?: {
    source_duration_seconds?: number;
    tracking_first_timestamp_seconds?: number;
    tracking_last_timestamp_seconds?: number;
    pose_first_timestamp_seconds?: number;
    pose_last_timestamp_seconds?: number;
    trajectory_first_timestamp_seconds?: number;
    trajectory_last_timestamp_seconds?: number;
    score_series_first_timestamp_seconds?: number;
    score_series_last_timestamp_seconds?: number;
    score_series_count?: number;
    candidate_first_timestamp_seconds?: number;
    candidate_last_timestamp_seconds?: number;
    candidate_count?: number;
    coverage_ratio?: number;
    warnings?: string[];
    gaps?: string[];
  };
  debug_artifacts?: {
    candidates_url?: string;
    score_series_url?: string;
    clips_manifest_url?: string;
    debug_overlay_url?: string;
    status?: string;
    detail?: string;
  };
  events: ServeEventCandidate[];
}

export interface AnalysisPipelineResult {
  job_id: string;
  video_id?: string;
  calibration_id?: string;
  status: "completed" | "failed";
  generated_at: string;
  stages: PipelineStageResult[];
  tracks: PipelineTrackPoint[];
  metrics: {
    distances: Array<{ track_id: string; distance_ft: number }>;
    speeds: Array<{
      track_id: string;
      average_speed_ft_per_s: number;
      max_speed_ft_per_s: number;
      segments: Array<{
        track_id: string;
        start_time: number;
        end_time: number;
        speed_ft_per_s: number;
      }>;
    }>;
    kitchen_dwell: Array<{ track_id: string; kitchen_frames: number; kitchen_seconds: number }>;
    doubles_spacing: Array<{
      pair: [string, string];
      average_spacing_ft: number;
      min_spacing_ft: number;
      max_spacing_ft: number;
      samples: Array<{
        timestamp_seconds: number;
        track_a: string;
        track_b: string;
        distance_ft: number;
      }>;
    }>;
    heatmap: {
      rows: number;
      cols: number;
      cells: Array<{ row: number; col: number; count: number }>;
    };
    metric_statuses?: Record<string, {
      status: "available" | "not_applicable" | "insufficient_players";
      reason?: string;
      expected_player_count?: number;
      observed_player_count?: number;
    }>;
  };
  match_context?: {
    schema_version: string;
    match_format: "singles" | "doubles";
    expected_player_count: 2 | 4;
    players_per_side: 1 | 2;
    near_side_quota: 1 | 2;
    far_side_quota: 1 | 2;
    enable_doubles_spacing: boolean;
  };
  observed_player_count?: number;
  analysis_window?: {
    enabled?: boolean;
    requested_clip?: { start_ms?: number; end_ms?: number };
    decoded_range?: { start_ms?: number; end_ms?: number };
    source_duration_ms?: number;
    source_frame_count?: number;
    planned_frame_count?: number;
    processed_frame_count?: number;
    output_time_origin_ms?: number;
  };
  artifacts: {
    result_json_path?: string;
    tracking_result_json_path?: string;
    tracking_overlay_json_path?: string;
    tracking_overlay_url?: string;
    pose_overlay_json_path?: string;
    pose_overlay_url?: string;
    serve_events_json_path?: string;
    serve_events_url?: string;
    serve_debug_candidates_json_path?: string;
    serve_debug_candidates_url?: string;
    serve_score_series_json_path?: string;
    serve_score_series_url?: string;
    serve_clips_manifest_json_path?: string;
    serve_clips_manifest_url?: string;
    serve_debug_overlay_path?: string;
    serve_debug_overlay_url?: string;
    court_view_roi_json_path?: string;
    court_view_roi_url?: string;
    source_video_url?: string;
    detections_jsonl_path?: string;
    detections_url?: string;
    detections_status?: string;
    detections_detail?: string;
    ball_overlay_json_path?: string;
    ball_overlay_url?: string;
    ball_overlay_status?: string;
    ball_overlay_detail?: string;
    ball_trajectory_json_path?: string;
    ball_trajectory_url?: string;
    ball_trajectory_status?: string;
    ball_trajectory_detail?: string;
    cleaned_ball_trajectory_json_path?: string;
    cleaned_ball_trajectory_url?: string;
    cleaned_ball_trajectory_status?: string;
    cleaned_ball_trajectory_detail?: string;
    bounce_events_json_path?: string;
    bounce_events_url?: string;
    bounce_events_status?: string;
    bounce_events_detail?: string;
    reconstructed_ball_trajectory_json_path?: string;
    reconstructed_ball_trajectory_url?: string;
    reconstructed_ball_trajectory_status?: string;
    reconstructed_ball_trajectory_detail?: string;
    multiview_ball_stereo_evidence_json_path?: string;
    multiview_ball_stereo_evidence_url?: string;
    multiview_ball_stereo_evidence_status?: string;
    multiview_ball_stereo_evidence_detail?: string;
    analysis_overlay_video_path?: string;
    analysis_overlay_video_url?: string;
    analysis_overlay_video_status?: string;
    analysis_overlay_video_detail?: string;
    heatmaps_manifest_json_path?: string;
    heatmaps_url?: string;
    scatter_plots_manifest_json_path?: string;
    scatter_plots_url?: string;
    structured_visualization_data_url?: string | null;
    position_visualizations_status?: string;
    position_visualizations_detail?: string;
    roster_manifest_json_path?: string;
    roster_url?: string;
    roster_status?: string;
    roster_detail?: string;
    fused_player_overlay_json_path?: string;
    fused_player_overlay_url?: string;
    fused_player_overlay_status?: string;
    fused_player_overlay_detail?: string;
    shot_rally_events_json_path?: string;
    shot_rally_events_url?: string;
    shot_rally_events_status?: string;
    shot_rally_events_detail?: string;
    shot_landings_json_path?: string;
    shot_landings_url?: string;
    shot_landings_status?: string;
    shot_landings_detail?: string;
    metric_snapshot_json_path?: string;
    metric_snapshot_url?: string;
    metric_snapshot_status?: string;
    metric_snapshot_detail?: string;
    kitchen_arrival_json_path?: string;
    kitchen_arrival_url?: string;
    kitchen_arrival_status?: string;
    kitchen_arrival_detail?: string;
    kitchen_arrival_card_enabled?: boolean;
    normalized_metrics_json_path?: string;
    normalized_metrics_url?: string;
    normalized_metrics_status?: string;
    normalized_metrics_detail?: string;
    four_player_identification_quality_json_path?: string;
    four_player_identification_quality_url?: string;
    four_player_identification_quality_status?: string;
    four_player_identification_quality_detail?: string;
    tracking_overlay_status?: string;
    tracking_overlay_detail?: string;
    pose_overlay_status?: string;
    pose_overlay_detail?: string;
    serve_events_status?: string;
    serve_events_detail?: string;
    serve_debug_artifacts_status?: string;
    serve_debug_artifacts_detail?: string;
    court_view_roi_status?: string;
    court_view_roi_detail?: string;
    overlay_video_path?: string;
    analysis_window?: AnalysisPipelineResult["analysis_window"];
    analysis_overlay_video_metadata?: AnalysisPipelineResult["analysis_window"];
  };
  message: string;
}

export interface VisualizationManifestItem {
  id: string;
  kind: string;
  label: string;
  title: string;
  description: string;
  file_name: string;
  file_path?: string;
  url: string;
  artifact_url?: string;
  width: number;
  height: number;
  source_artifacts: string[];
}

export interface VisualizationManifest {
  schema_version: string;
  job_id: string;
  status: string;
  detail: string;
  items: VisualizationManifestItem[];
}

export interface AnalysisApiError {
  code: string;
  message: string;
  detail?: string;
}

export interface MatchSummary {
  title: string;
  subtitle: string;
  date: string;
  venue: string;
  teams: string;
  score: string;
  currentRally: string;
  currentTime: string;
  duration: string;
}

export interface PlayerMarker {
  id: string;
  label: string;
  team: "near" | "far";
  x: number;
  y: number;
  color: string;
}

export interface ShotTrajectory {
  id: string;
  path: string;
  color: string;
  label: string;
}

export interface VideoOverlayLabel {
  id: string;
  label: string;
  tone: InsightTone;
  x: number;
  y: number;
}

export interface TimelineMarker {
  id: string;
  time: string;
  position: number;
  label: string;
  tone: InsightTone;
}

export interface Highlight {
  id: string;
  title: string;
  time: string;
  result: string;
  tone: InsightTone;
  description: string;
}

export interface CoachNote {
  id: string;
  tone: InsightTone;
  title: string;
  body: string;
}

export interface ReportAction {
  type: ReportType;
  title: string;
  description: string;
  path: `/reports/${ReportType}`;
}

export interface DashboardMetric extends Metric {
  icon: string;
  progress: number;
  sparkline: number[];
}

export interface ShotRow {
  id: string;
  time: string;
  type: ShotType;
  player: string;
  placement: string;
  qualityScore: number;
  qualityBand: QualityBand;
  result: ShotResult;
}

export interface SkillRating {
  id: string;
  label: string;
  score: number;
  note: string;
}

// ── 球员六维雷达评分 ──────────────────────────────────────────────

export type PlayerScoreDimensionKey =
  | "serve"
  | "return_serve"
  | "offense"
  | "defense"
  | "agility"
  | "shot_consistency";

export interface PlayerScoreDimension {
  key: PlayerScoreDimensionKey;
  label: string;
}

/** 六维评分维度（顺序即雷达图轴序）：发球 / 接发球 / 进攻能力 / 防守能力 / 敏捷 / 击球稳定性。 */
export const PLAYER_SCORE_DIMENSIONS: readonly PlayerScoreDimension[] = [
  { key: "serve", label: "发球" },
  { key: "return_serve", label: "接发球" },
  { key: "offense", label: "进攻能力" },
  { key: "defense", label: "防守能力" },
  { key: "agility", label: "敏捷" },
  { key: "shot_consistency", label: "击球稳定性" },
];

/**
 * 单名球员的六维评分。
 * 键为 canonical player id（`Player_1`..`Player_4`），与视频叠加 HUD 的 P1..P4 对齐；
 * 分值 0–10、1 位小数。数据源当前为 mock，但键契约保持 canonical，为真实算法预留。
 */
export interface PlayerScore {
  player_id: string;
  serve: number;
  return_serve: number;
  offense: number;
  defense: number;
  agility: number;
  shot_consistency: number;
}

/** 球员评分聚合：按 canonical player id 索引，便于 O(1) 按球员取值。 */
export interface PlayerScoring {
  players: Record<string, PlayerScore>;
}

export interface DrillRecommendation {
  id: string;
  title: string;
  goal: string;
  duration: string;
  evidence: string;
  difficulty: "基础" | "进阶" | "高级";
  linkedReport: ReportType;
}

export interface ProgressPoint {
  match: string;
  performance: number;
  errors: number;
  thirdShot: number;
  kitchen: number;
}

export interface OverviewCard {
  id: string;
  title: string;
  body: string;
  path: AppPath;
  metric: string;
}

export interface ReportDefinition {
  type: ReportType;
  title: string;
  eyebrow: string;
  summary: string;
  heroMetric: string;
  heroMetricLabel: string;
  visualization: "movement" | "diagnosis";
  metrics: DashboardMetric[];
  insights: CoachNote[];
  trainingLink: string;
}

// ── 完整分析报告 ──

/** 六维表现维度（performance insights） */
export type PerformanceDimension =
  | "court_positioning"
  | "movement_recovery"
  | "placement_control"
  | "rally_consistency"
  | "transition_decision"
  | "doubles_cooperation";

/** 维度状态（6 态：Rule Engine 权威输出，前端只展示） */
export type DimensionStatus =
  | "strength"
  | "stable"
  | "needs_improvement"
  | "insufficient_evidence"
  | "not_applicable"
  | "unsupported";

/** Finding 评估（4 态：具体发现） */
export type FindingAssessment = "strength" | "stable" | "needs_improvement" | "insufficient_evidence";

/** 证据时间窗（毫秒，跳转 /analysis/{jobId}/vision?t={start_ms}） */
export interface EvidenceWindow {
  start_ms: number;
  end_ms: number;
  rally_id?: string | null;
}

export interface PerformanceSubject {
  id: string; // Player_1..Player_4 / team_near / team_far
  label: string;
  kind: "player" | "team";
}

export interface ProjectedDimensionCard {
  dimension: PerformanceDimension;
  label: string;
  subject_id: string;
  status: DimensionStatus;
  summary: string;
}

export interface ProjectedFinding {
  id: string;
  subject_id: string;
  dimension: PerformanceDimension;
  dimension_label: string;
  assessment: FindingAssessment;
  priority: number;
  confidence: "high" | "medium" | "low";
  title: string;
  diagnosis: string;
  impact: string;
  evidence_ids: string[];
  evidence_windows: EvidenceWindow[];
}

export interface ProjectedRecommendation {
  id: string;
  subject_id: string;
  title: string;
  detail: string;
  metric: string;
  baseline: string;
  next_target: string;
  direction: "increase" | "decrease" | "maintain";
  finding_id?: string | null;
}

export interface ProjectedCandidateFact {
  kind: "bounce_candidates" | "ball_trajectory";
  count: number | null;
  detail: string;
  sample_windows: EvidenceWindow[];
}

/** AnalysisReport v2 的 performanceInsights 投影子集（用户可读） */
export interface ReportPerformanceInsights {
  status: "available" | "unavailable";
  unavailable_reason?: string | null;
  match_format?: "singles" | "doubles" | null;
  rule_profile_version?: string | null;
  data_quality_summary?: string | null;
  subjects: PerformanceSubject[];
  dimensions: ProjectedDimensionCard[];
  findings: ProjectedFinding[];
  recommendations: ProjectedRecommendation[];
  candidate_facts: ProjectedCandidateFact[];
  primary_focus_finding_id?: string | null;
}

/** 分析报告（聚合所有可视化数据） */
export interface AnalysisReport {
  version: "analysis-report-v1" | "analysis-report-v2";
  source: "demo" | "job";
  jobId?: string;
  reportId: string;
  generatedAt: string;
  metadata: AnalysisUploadMetadata;
  match: MatchSummary;
  session: ReportSession;
  dashboardMetrics: DashboardMetric[];
  reportDefinitions: ReportDefinition[];
  reportActions: ReportAction[];
  playerMarkers: PlayerMarker[];
  shotTrajectories: ShotTrajectory[];
  videoOverlayLabels: VideoOverlayLabel[];
  timelineMarkers: TimelineMarker[];
  highlights: Highlight[];
  coachNotes: CoachNote[];
  diagnoses: Diagnosis[];
  trainingRecommendations: TrainingRecommendation[];
  drillRecommendations: DrillRecommendation[];
  shotRows: ShotRow[];
  skillRatings: SkillRating[];
  progressPoints: ProgressPoint[];
  /** v2 新增：performance insights 投影（旧 v1 报告无此字段） */
  performanceInsights?: ReportPerformanceInsights | null;
  /** Legacy demo report fields retained for the evidence adapter. */
  metrics?: {
    distances?: Array<{ track_id?: string; player_id?: string; distance_ft?: number }>;
    heatmap?: { players?: HeatmapPlayerGrid[] };
  };
  visualizations?: { heatmaps?: { players?: HeatmapPlayerGrid[] } };
}

// ── 结构化可视化数据（前端 SVG 渲染） ──────────────────────────────

export interface HeatmapCell {
  row: number;
  col: number;
  count: number;
}

export interface VisualGrid {
  rows: number;
  cols: number;
  max_count: number;
  cells: HeatmapCell[];
}

export interface HeatmapPlayerGrid {
  id: string;
  label: string;
  color: string;
  grid: VisualGrid;
}

export interface VisualHeatmaps {
  visual_grid?: VisualGrid;
  players: HeatmapPlayerGrid[];
  identity_slots?: Array<{
    id: string;
    label: string;
    status: "confirmed" | "unconfirmed" | "unavailable";
    reason?: string | null;
    canonical_end?: "end_a" | "end_b" | null;
    global_player_id?: string | null;
    tracklet_lineage_id?: string | null;
    anchor_timestamp_ms?: number | null;
    observed_samples?: number;
  }>;
  aggregate_source?: string;
}

export interface ZoneStat {
  zone: string;          // kitchen / transition / backcourt
  label: string;         // 网前区 / 过渡区 / 后场区
  seconds: number;
  occupancy: number;
}

export interface ZoneFeedback {
  level: string;         // near_line / moderate / deep（描述性档位，非能力评价）
  summary: string;
}

export interface PlayerZoneStats {
  id: string;
  label: string;
  color: string;
  denominator_seconds: number;
  tracked_seconds: number;
  data_sufficiency: string;   // sufficient / insufficient
  /** NVZ 占用率（canonical，纯描述性） */
  nvz_occupancy_rate?: number;
  /** deprecated alias（与 nvz_occupancy_rate 同值同分母，兼容迁移期保留） */
  kitchen_control_rate: number;
  avg_distance_to_kitchen_line_m: number;
  zones: ZoneStat[];
  feedback?: ZoneFeedback | null;
}

export interface ZoneStats {
  players: PlayerZoneStats[];
}

export interface ScatterPlayer {
  id: string;
  label: string;
  color: string;
  points: [number, number][];
}

export interface ScatterPlots {
  players: ScatterPlayer[];
  ball: [number, number][];
  bounces: [number, number][];
}

export interface PlayerTrajectory {
  id: string;
  label: string;
  path: [number, number][];
}

export interface CourtGeometry {
  court_width_ft: number;
  court_length_ft: number;
}

export interface StructuredVisualizationData {
  court: CourtGeometry;
  heatmaps?: VisualHeatmaps;
  scatter_plots: ScatterPlots;
  player_trajectories: PlayerTrajectory[];
  zone_stats?: ZoneStats;
}

// ── player-render-trajectory v2 types ──

export interface RawPlayerRenderFrame {
  sequence_index?: number;
  frame_index: number;
  timestamp_seconds: number;
  x_ft: number;
  y_ft: number;
  source: string;
  confidence?: number | null;
  player_id: string;
  render_slot?: string | null;
  side?: string | null;
  segment_id?: string | null;
  identity_epoch?: number | null;
  source_track_id?: number | null;
  projection_status?: string | null;
  projection_confidence?: number | null;
  footpoint_method?: string | null;
}

export interface RenderPlayerMetadata {
  player_id: string;
  render_slot: string;
  initial_side: string;
  dominant_side: string;
  first_frame_index: number;
  source_track_ids: number[];
}

export interface RenderSegmentMetadata {
  segment_id: string;
  player_id: string;
  identity_epoch: number;
  start_frame_index: number;
  end_frame_index: number;
  start_timestamp_seconds: number;
  end_timestamp_seconds: number;
  break_before: string;
  sample_count: number;
}

export interface CourtVisualizationStyleProfile {
  version: string;
  players: Record<string, string>;
  ball: string;
  bounce: string;
  outside_player: string;
  player_trail_seconds: number;
  ball_trail_seconds: number;
  bounce_display_seconds: number;
  radius_min_px: number;
  radius_max_px: number;
}

export interface RawPlayerRenderTrajectoryV1 {
  schema_version?: string;
  players?: Record<string, RawPlayerRenderFrame[]>;
  samples?: RawPlayerRenderFrame[];
}

export type RawPlayerRenderTrajectoryV2 = {
  schema_version: string;
  players: RenderPlayerMetadata[];
  segments: RenderSegmentMetadata[];
  samples: RawPlayerRenderFrame[];
  style_profile?: CourtVisualizationStyleProfile | null;
  segmentation_profile?: { version: string; jump_threshold_ft: number; max_visible_gap_seconds: number } | null;
};

export type RawPlayerRenderTrajectory = RawPlayerRenderTrajectoryV1 | RawPlayerRenderTrajectoryV2;

export interface NormalizedRenderFrame {
  sequence_index: number;
  frame_index: number;
  timestamp_seconds: number;
  x_ft: number;
  y_ft: number;
  source: string;
  confidence: number | null;
  player_id: string;
  render_slot: string;
  side: "near" | "far" | "unknown";
  segment_id: string;
  identity_epoch: number;
  source_track_id: number | null;
  projection_status: string | null;
  projection_confidence: number | null;
  footpoint_method: string | null;
}

export interface NormalizedPlayerRenderTrajectory {
  players: RenderPlayerMetadata[];
  segments: RenderSegmentMetadata[];
  samples: NormalizedRenderFrame[];
  style_profile: CourtVisualizationStyleProfile;
  segmentation_profile: { version: string; jump_threshold_ft: number; max_visible_gap_seconds: number } | null;
  /** samples indexed by player_id → samples[] */
  byPlayer: Record<string, NormalizedRenderFrame[]>;
  /** samples indexed by segment_id → samples[] */
  bySegment: Record<string, NormalizedRenderFrame[]>;
}

export const DEFAULT_COURT_VISUAL_THEME_V1: CourtVisualizationStyleProfile = {
  version: "court-visual-theme.v1",
  players: {
    slot_1: "#22D3EE",
    slot_2: "#FBBF24",
    slot_3: "#A78BFA",
    slot_4: "#F97316",
  },
  ball: "#67E8F9",
  bounce: "#FB923C",
  outside_player: "#94A3B8",
  player_trail_seconds: 2.5,
  ball_trail_seconds: 1.0,
  bounce_display_seconds: 0.8,
  radius_min_px: 2.0,
  radius_max_px: 6.0,
};

export interface AnalysisArtifactRef {
  artifact_id: string;
  artifact_type: string;
  schema_version: string;
}

export interface AnalysisNodeRun {
  node_key: string;
  capability_id: string;
  implementation_id?: string | null;
  implementation_version?: string | null;
  configuration_digest?: string | null;
  status: "pending" | "running" | "cached" | "completed" | "failed" | "blocked" | "canceled" | "skipped";
  node_attempt: number;
  artifact?: AnalysisArtifactRef | null;
  error_code?: string | null;
  message?: string | null;
  counters: Record<string, unknown>;
}

export interface ModularRunManifest {
  schema_version: "modular-run.v1";
  result_kind: "modular";
  job_id: string;
  plan_id: string;
  plan_hash: string;
  status: AnalysisCanonicalStatus;
  completeness: "complete" | "partial" | "none";
  targets: string[];
  nodes: AnalysisNodeRun[];
  artifacts: AnalysisArtifactRef[];
  artifact_details?: Array<{ manifest: { ref: AnalysisArtifactRef; quality: string }; availability: string }>;
}
