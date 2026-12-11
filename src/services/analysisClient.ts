import type {
  ImportedDualSource,
  PrerecordedImportJob,
  PrerecordedImportPatch,
  PrerecordedImportRequest,
  PrerecordedImportStart,
  PrerecordedPrecheck,
  PrerecordedPrecheckRequest,
  PrerecordedSlot,
} from "../types/prerecordedImport";
import { demoAnalysisReport } from "../data/demoData";
import type { ModularRunManifest } from "../types/report";
import type {
  AnalysisJobSummary,
  AnalysisPipelineResult,
  AnalysisReport,
  AnalysisDeleteResult,
  AnalysisStage,
  AnalysisStageId,
  AnalysisUploadMetadata,
  AutomaticCalibrationResponse,
  BallTrajectoryArtifact,
  BounceEventsArtifact,
  CalibrationPoint,
  ManualCalibrationResponse,
  MultiviewBallStereoEvidenceArtifact,
  PoseOverlayArtifact,
  ReconstructedBallTrajectoryArtifact,
  ServeEventsArtifact,
  TrackingOverlayArtifact,
  FusedPlayerOverlayArtifact,
  FourPlayerIdentificationQuality,
  StructuredVisualizationData,
  VisualizationManifest,
  VideoUploadResponse,
  VideoCatalogResponse,
  VideoMetadata,
  RawPlayerRenderTrajectory,
  CodingActionRequest,
  CodingActionResponse,
  LiveCodingState,
  CaptureTakeSummary,
  CaptureSegmentSummary,
  FusedManifest,
  ShowcaseRuntimeStatus,
  PlayerDisplayDiagnosticsResponse,
  MatchStateSegmentationArtifactSummary,
  FormalSegmentationSummary,
  AnalysisRunTraceResponse,
  AnalysisJobLogsResponse,
} from "../types/report";
import {
  AnalysisPayloadValidationError,
  analysisJobListSchema,
  analysisResultSchema,
  captureTakeSummarySchema,
  validateAnalysisPayload,
} from "./analysisClientSchemas";
import type { CaptureTakeRuntimeStatus } from "../types/captureRuntimeStatus";
import type {
  MetricSnapshotArtifact,
  ShotRallyEventsArtifact,
} from "../types/shotRallyEvents";
import type { KitchenArrivalArtifact } from "../types/kitchenArrival";
import { isShotLandingsArtifact, type ShotLandingsArtifact } from "../types/shotLandings";
import type { NormalizedMetricArtifact } from "../types/metricNormalization";
import type {
  MultiviewObservabilitySummary,
  RecoveryEpisodePage,
  RecoveryOutcome,
} from "../types/multiviewObservability";
import type {
  SyncAnchorConfirmResponse,
  SyncAnchorDraft,
  SyncAnchorDraftResponse,
  SyncAnchorStatus,
} from "../types/syncAnchors";
import type {
  AnnotationPackageCreateRequest,
  AnnotationPackageRevisionRequest,
  AnnotationUpdateRequest,
  AnnotationUpsertRequest,
  CandidateDecisionRequest,
  ScoringCalibrationPackage,
} from "../types/scoringCalibrationAnnotation";
import type {
  MetricCourtSceneCalibration,
  MetricCourtSceneDraftRequest,
  MetricCourtSceneRevisionSummary,
  MetricCourtSceneValidationResponse,
} from "../types/metricCourtScene";
import type { CalibrationReadResponse } from "../types/videoCourtOverlay";
import {
  isBootstrapV2,
  type BootstrapBindingAudit,
  type PlayerBootstrapResponse,
  type RosterConfirmationRequest,
} from "../types/rallyContext";

const API_BASE_URL = import.meta.env.VITE_ANALYSIS_API_URL ?? "/__analysis_api";
const STORAGE_KEY = "pre-pickleball-analysis-jobs";
const RECENT_JOB_KEY = "pre-pickleball-recent-analysis-job";
export const RECENT_ANALYSIS_JOB_EVENT = "pre-pickleball-recent-analysis-job-change";

export interface VidatPackage {
  id: string;
  capture_take_id: string;
  version: number;
  package_dir: string;
  manifest: { video?: { file?: string; fps?: number; duration?: number }; [key: string]: unknown };
  imported_at: string | null;
  name: string;
  owner: string | null;
  note: string | null;
  provenance: "generated" | "derived" | string;
  source_package_id: string | null;
  created_at: string | null;
  deleted_at: string | null;
  is_active: boolean;
}

export interface VidatPackageMetadataInput {
  name?: string | null;
  owner?: string | null;
  note?: string | null;
}

export interface VidatPackageComparison {
  capture_take_id: string;
  before: Record<string, unknown>;
  after: Record<string, unknown>;
  changes: Array<{ kind: string; before?: unknown; after?: unknown; winner_changed?: boolean }>;
}

export interface VidatServiceStatus {
  url: string;
  status: "running" | "stopped" | "uncontrolled" | "unknown" | string;
  running: boolean;
  controlled: boolean;
  started?: boolean;
  stopped?: boolean;
  pid?: number | null;
  started_at?: string | number | null;
}

export interface VidatImportPreview {
  preview_id: string;
  confirmation_token: string;
  expires_at: string;
  operations: unknown[];
  coding_actions: unknown[];
  changes: Array<{ kind: string; before?: unknown; after?: unknown }>;
  blocking_errors: string[];
  conflicts: string[];
  score_summary: { affected_scores: unknown[]; final: Record<string, unknown> };
}

export interface AnalysisApiErrorInfo {
  backendDetail?: string;
  detail?: unknown;
  causeMessage?: string;
  isNetworkError: boolean;
  message: string;
  path: string;
  status?: number;
  statusText?: string;
  url: string;
}

export class AnalysisApiError extends Error {
  readonly backendDetail?: string;
  readonly detail?: unknown;
  readonly causeMessage?: string;
  readonly isNetworkError: boolean;
  readonly path: string;
  readonly status?: number;
  readonly statusText?: string;
  readonly url: string;

  constructor(info: AnalysisApiErrorInfo) {
    super(info.message);
    this.name = "AnalysisApiError";
    this.backendDetail = info.backendDetail;
    this.detail = info.detail;
    this.causeMessage = info.causeMessage;
    this.isNetworkError = info.isNetworkError;
    this.path = info.path;
    this.status = info.status;
    this.statusText = info.statusText;
    this.url = info.url;
  }
}

export function isAnalysisApiError(error: unknown): error is AnalysisApiError {
  return error instanceof AnalysisApiError;
}

export function getAnalysisApiErrorDetail(error: unknown): Record<string, unknown> | undefined {
  if (!isAnalysisApiError(error)) return undefined;
  const { detail } = error;
  return detail && typeof detail === "object" && !Array.isArray(detail)
    ? detail as Record<string, unknown>
    : undefined;
}

interface StoredJob {
  report: AnalysisReport;
  summary: AnalysisJobSummary;
}

interface DemoFallbackOptions {
  useDemoFallback?: boolean;
}

type LegacyAnalysisJobSummary = AnalysisJobSummary & {
  recording_session_id?: string;
  camera_slot?: "cam_1" | "cam_2";
  metadata: AnalysisUploadMetadata & {
    recordingSessionId?: string;
    cameraSlot?: "cam_1" | "cam_2";
  };
};

export function normalizeAnalysisJobSummary(job: AnalysisJobSummary): AnalysisJobSummary {
  const raw = job as LegacyAnalysisJobSummary;
  const recordingSessionId = job.recordingSessionId
    ?? raw.recording_session_id
    ?? job.metadata.recording_session_id
    ?? raw.metadata.recordingSessionId;
  const cameraSlot = job.cameraSlot
    ?? raw.camera_slot
    ?? job.metadata.camera_slot
    ?? raw.metadata.cameraSlot;

  return {
    ...job,
    recordingSessionId,
    cameraSlot,
    metadata: {
      ...job.metadata,
      recording_session_id: job.metadata.recording_session_id ?? recordingSessionId,
      camera_slot: job.metadata.camera_slot ?? cameraSlot,
    },
    viewRuns: job.viewRuns && Object.keys(job.viewRuns).length > 0 ? job.viewRuns : undefined,
  };
}

function isAnalysisJobSummary(value: AnalysisPipelineResult | AnalysisJobSummary): value is AnalysisJobSummary {
  return Boolean(
    value
    && typeof value === "object"
    && "id" in value
    && "metadata" in value
    && "stages" in value,
  );
}

const stageLabels: Record<AnalysisStageId, string> = {
  upload: "视频上传",
  queue: "任务排队",
  calibration: "场地标定",
  "video-read": "读取视频",
  "frame-sampling": "抽帧采样",
  detection: "目标检测",
  pose: "人体姿态",
  tracking: "轨迹跟踪",
  projection: "脚点投影",
  metrics: "运动指标",
  visualization: "可视化输出",
  report: "报告生成",
};

const orderedStages: AnalysisStageId[] = [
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
];

function buildStages(activeStage: AnalysisStageId, failed = false): AnalysisStage[] {
  const activeIndex = orderedStages.indexOf(activeStage);

  return orderedStages.map((stage, index) => {
    let status: AnalysisStage["status"] = "pending";

    if (index < activeIndex) {
      status = "done";
    }

    if (index === activeIndex) {
      status = failed ? "failed" : "active";
    }

    if (!failed && activeStage === "report" && index === activeIndex) {
      status = "done";
    }

    return {
      id: stage,
      label: stageLabels[stage] ?? stage,
      status,
      detail: getStageDetail(stage),
    };
  });
}

function getStageDetail(stage: AnalysisStageId) {
  const details: Record<AnalysisStageId, string> = {
    upload: "保存视频和基础比赛信息",
    queue: "等待视觉分析任务执行",
    calibration: "读取或跳过四角手工标定",
    "video-read": "读取上传视频元数据和帧流",
    "frame-sampling": "按时间轴抽取关键帧",
    detection: "预留 YOLO11 检测球员和场地元素",
    pose: "预留 RTMPose26 识别人体关键点",
    tracking: "关联球员移动轨迹",
    projection: "映射画面坐标到匹克球场",
    metrics: "计算移动距离、速度、厨房区停留和热力图",
    visualization: "生成可供前端展示的结果引用",
    report: "生成报告 JSON 并交给前端展示",
  };

  return details[stage] ?? "等待后端返回该阶段详情";
}

function getStoredJobs(): Record<string, StoredJob> {
  try {
    return JSON.parse(window.localStorage.getItem(STORAGE_KEY) ?? "{}") as Record<string, StoredJob>;
  } catch {
    return {};
  }
}

function getStoredJobSummaries(): AnalysisJobSummary[] {
  return Object.values(getStoredJobs())
    .map((job) => normalizeAnalysisJobSummary(job.summary))
    .filter((summary): summary is AnalysisJobSummary => Boolean(summary?.id && summary.analysisMode === "demo"))
    .sort((a, b) => Date.parse(b.updatedAt || b.createdAt) - Date.parse(a.updatedAt || a.createdAt));
}

function getStoredDemoJob(jobId: string): StoredJob | undefined {
  const stored = getStoredJobs()[jobId];
  return stored?.summary.analysisMode === "demo" ? stored : undefined;
}

function getStoredDemoJobs(): Record<string, StoredJob> {
  return Object.fromEntries(
    Object.entries(getStoredJobs()).filter(([, job]) => job.summary.analysisMode === "demo"),
  );
}

function saveStoredJob(job: StoredJob) {
  const jobs = getStoredJobs();
  jobs[job.summary.id] = job;
  window.localStorage.setItem(STORAGE_KEY, JSON.stringify(jobs));
}

function deleteStoredJobs(jobIds: string[]): AnalysisDeleteResult[] {
  const jobs = getStoredJobs();
  const results = jobIds.map((jobId) => {
    if (!jobs[jobId]) {
      return { job_id: jobId, status: "not_found", detail: "Local demo job not found" } satisfies AnalysisDeleteResult;
    }
    delete jobs[jobId];
    return { job_id: jobId, status: "deleted", detail: "Deleted local demo job" } satisfies AnalysisDeleteResult;
  });
  window.localStorage.setItem(STORAGE_KEY, JSON.stringify(jobs));
  return results;
}

export function getRecentAnalysisJob(): AnalysisJobSummary | null {
  try {
    const payload = window.localStorage.getItem(RECENT_JOB_KEY);
    if (!payload) {
      return null;
    }
    const job = JSON.parse(payload) as AnalysisJobSummary;
    return job?.id ? normalizeAnalysisJobSummary(job) : null;
  } catch {
    return null;
  }
}

export function rememberAnalysisJob(job?: AnalysisJobSummary | null) {
  if (!job) {
    return;
  }

  try {
    const normalizedJob = normalizeAnalysisJobSummary(job);
    window.localStorage.setItem(RECENT_JOB_KEY, JSON.stringify(normalizedJob));
    window.dispatchEvent(new CustomEvent(RECENT_ANALYSIS_JOB_EVENT, { detail: normalizedJob }));
  } catch {
    // localStorage can be unavailable in private browsing; navigation still works for the current route.
  }
}

function buildMockJob(metadata: AnalysisUploadMetadata): StoredJob {
  const now = new Date().toISOString();
  const id = `job-${Date.now().toString(36)}`;
  const reportId = `PV-${id.toUpperCase()}`;

  const summary: AnalysisJobSummary = {
    id,
    status: "completed",
    stage: "report",
    progress: 100,
    createdAt: now,
    updatedAt: now,
    metadata,
    stages: buildStages("report"),
    reportId,
    analysisMode: "demo",
    recordingSessionId: metadata.recording_session_id,
    cameraSlot: metadata.camera_slot,
  };

  const report: AnalysisReport = {
    ...demoAnalysisReport,
    source: "job",
    jobId: id,
    reportId,
    generatedAt: now,
    metadata,
    match: {
      ...demoAnalysisReport.match,
      title: metadata.matchTitle,
      date: metadata.matchDate,
      venue: metadata.venue,
      subtitle: `${metadata.matchFormat === "doubles" ? "双打" : "单打"}训练样本 · ${metadata.level}`,
    },
    session: {
      ...demoAnalysisReport.session,
      athlete: metadata.athleteLabel,
      venue: metadata.venue,
      date: metadata.matchDate,
      level: metadata.level,
      reportId,
    },
  };

  return { summary, report };
}

function toApiUrl(path: string): string {
  return /^https?:\/\//.test(path) ? path : `${API_BASE_URL}${path}`;
}

export function resolveAnalysisApiUrl(path: string): string {
  return toApiUrl(path);
}

/** Native media and JSON use the same authenticated local server in dev and preview. */
function toBrowserResourceUrl(path: string): string {
  return toApiUrl(path);
}

function stringifyBackendDetail(detail: unknown): string | undefined {
  if (detail == null) {
    return undefined;
  }
  if (typeof detail === "string") {
    return detail;
  }
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (typeof item === "string") {
          return item;
        }
        if (item && typeof item === "object" && "msg" in item && typeof item.msg === "string") {
          return item.msg;
        }
        return JSON.stringify(item);
      })
      .join("；");
  }
  if (typeof detail === "object") {
    try {
      return JSON.stringify(detail);
    } catch {
      return String(detail);
    }
  }
  return String(detail);
}

async function parseErrorBody(response: Response): Promise<{ backendDetail?: string; detail?: unknown }> {
  const contentType = response.headers.get("content-type") ?? "";

  try {
    if (contentType.includes("application/json")) {
      const payload = (await response.json()) as { detail?: unknown; message?: unknown; error?: unknown };
      if (
        payload
        && typeof payload === "object"
        && "code" in payload
      ) {
        return { backendDetail: JSON.stringify(payload), detail: payload.detail };
      }
      return {
        backendDetail: stringifyBackendDetail(payload.detail) ??
          stringifyBackendDetail(payload.message) ??
          stringifyBackendDetail(payload.error) ??
          stringifyBackendDetail(payload),
        detail: payload.detail,
      };
    }

    const text = await response.text();
    return { backendDetail: text.trim() || undefined };
  } catch {
    return {};
  }
}

async function throwResponseError(path: string, url: string, response: Response): Promise<never> {
  const { backendDetail, detail } = await parseErrorBody(response);
  throw new AnalysisApiError({
    backendDetail,
    detail,
    isNetworkError: false,
    message: backendDetail
      ? `Analysis API ${response.status} ${response.statusText}: ${backendDetail}`
      : `Analysis API returned ${response.status} ${response.statusText}`.trim(),
    path,
    status: response.status,
    statusText: response.statusText,
    url,
  });
}

function toNetworkError(path: string, url: string, error: unknown): AnalysisApiError {
  const causeMessage = error instanceof Error ? error.message : String(error);
  return new AnalysisApiError({
    causeMessage,
    isNetworkError: true,
    message: `Analysis API request failed: ${causeMessage}`,
    path,
    url,
  });
}

export async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const url = toApiUrl(path);
  let response: Response;

  try {
    response = await fetch(url, {
      headers: {
        "Content-Type": "application/json",
        ...init?.headers,
      },
      ...init,
    });
  } catch (error) {
    throw toNetworkError(path, url, error);
  }

  if (!response.ok) {
    await throwResponseError(path, url, response);
  }

  return response.json() as Promise<T>;
}

export function getAnalysisModuleManifest(jobId: string): Promise<ModularRunManifest> {
  return requestJson(`/api/analysis/jobs/${encodeURIComponent(jobId)}/manifest`);
}

export function getAnalysisModuleArtifact(artifactId: string): Promise<unknown> {
  return requestJson(`/api/analysis/artifacts/${encodeURIComponent(artifactId)}?content=true`);
}

async function requestVoid(path: string, init?: RequestInit): Promise<void> {
  const url = toApiUrl(path);
  let response: Response;

  try {
    response = await fetch(url, {
      headers: {
        "Content-Type": "application/json",
        ...init?.headers,
      },
      ...init,
    });
  } catch (error) {
    throw toNetworkError(path, url, error);
  }

  if (!response.ok) {
    await throwResponseError(path, url, response);
  }
}

async function requestForm<T>(path: string, body: FormData): Promise<T> {
  const url = toApiUrl(path);
  let response: Response;

  try {
    response = await fetch(url, {
      body,
      method: "POST",
    });
  } catch (error) {
    throw toNetworkError(path, url, error);
  }

  if (!response.ok) {
    await throwResponseError(path, url, response);
  }

  return response.json() as Promise<T>;
}

interface AnalysisJobRequest {
  calibrationId?: string;
  frameStride?: number;
  metadata: AnalysisUploadMetadata;
  priority?: number;
  requestNewVersion?: boolean;
  useDemoFallback?: boolean;
  videoId?: string;
  recordingSessionId?: string;
  cameraSlot?: "cam_1" | "cam_2";
  /** 任务级推理开关：YOLO 人体检测 / RTMPose 姿态识别（不传则后端沿用全局配置） */
  enableModelInference?: boolean;
  enablePoseInference?: boolean;
  segmentationRequired?: boolean;
  /** 任务级分析流程：默认新流程；false 明确选择旧流程兼容模式。 */
  useRallyContext?: boolean;
  /**
   * 分析前名册/端位确认（P1–P4、Team A/B、初始端位）。
   * 不传或 skipped=true 时，后端照常创建普通分析，只把依赖正式身份的消费者标记为 unavailable。
   */
  rosterConfirmation?: RosterConfirmationRequest;
}

export async function uploadVideo(file: File): Promise<VideoUploadResponse> {
  const body = new FormData();
  body.append("file", file);
  return requestForm<VideoUploadResponse>("/api/videos/upload", body);
}

/**
 * 只读枚举全部已注册视频（Library 的 upload 素材目录）。
 * 供 libraryAdapter 构建 upload LibraryItem，前端不依赖 listAnalysisJobs 反推有哪些上传视频。
 */
export async function listVideosCatalog(): Promise<VideoMetadata[]> {
  const response = await requestJson<VideoCatalogResponse>("/api/videos");
  return response.videos ?? [];
}

/** 更新 upload 素材的用户自定义显示标题/日期（Library 卡片内联编辑真源；空值撤销覆盖）。 */
export async function updateVideo(
  videoId: string,
  request: { display_title?: string; display_date?: string },
): Promise<VideoMetadata> {
  return requestJson<VideoMetadata>(`/api/videos/${videoId}`, {
    body: JSON.stringify(request),
    method: "PATCH",
  });
}

/** 更新单摄录制素材的显示元数据（per-asset 真源，卡片内联编辑写此接口；空值撤销覆盖）。 */
export async function updateRecording(
  sessionId: string,
  request: { display_title?: string; display_date?: string },
): Promise<RecordingSession> {
  return requestJson<RecordingSession>(`/api/recordings/${sessionId}`, {
    body: JSON.stringify(request),
    method: "PATCH",
  });
}

/** 更新双摄素材的显示元数据（per-asset 真源，卡片内联编辑写此接口；空值撤销覆盖）。 */
export async function updateSyncRecording(
  sessionId: string,
  request: { display_title?: string; display_date?: string },
): Promise<SyncRecordingSession> {
  return requestJson<SyncRecordingSession>(`/api/sync-recordings/${sessionId}`, {
    body: JSON.stringify(request),
    method: "PATCH",
  });
}

export async function createManualCalibration(
  videoId: string,
  points: Record<"top_left" | "top_right" | "bottom_right" | "bottom_left", CalibrationPoint>
): Promise<ManualCalibrationResponse> {
  return requestJson<ManualCalibrationResponse>("/calibration/manual", {
    body: JSON.stringify({
      video_id: videoId,
      image_points: {
        top_left: [points.top_left.x, points.top_left.y],
        top_right: [points.top_right.x, points.top_right.y],
        bottom_right: [points.bottom_right.x, points.bottom_right.y],
        bottom_left: [points.bottom_left.x, points.bottom_left.y],
      },
    }),
    method: "POST",
  });
}

/** 读取指定机位的完整标定详情，供展示层复用已保存的 court→image 矩阵。 */
export async function getCalibration(calibrationId: string): Promise<CalibrationReadResponse> {
  return requestJson<CalibrationReadResponse>(`/calibration/${encodeURIComponent(calibrationId)}`);
}

export async function requestAutomaticCalibration(
  videoId: string,
  options?: { timestampSeconds?: number; frameIndex?: number }
): Promise<AutomaticCalibrationResponse> {
  return requestJson<AutomaticCalibrationResponse>("/calibration/automatic", {
    body: JSON.stringify({
      video_id: videoId,
      timestamp_seconds: options?.timestampSeconds,
      frame_index: options?.frameIndex,
    }),
    method: "POST",
  });
}

export async function acceptAutomaticCalibration(
  videoId: string,
  points: Record<"top_left" | "top_right" | "bottom_right" | "bottom_left", CalibrationPoint>,
  source: "automatic" | "corrected" = "automatic"
): Promise<AutomaticCalibrationResponse> {
  return requestJson<AutomaticCalibrationResponse>("/calibration/automatic/accept", {
    body: JSON.stringify({
      video_id: videoId,
      source,
      image_points: {
        top_left: [points.top_left.x, points.top_left.y],
        top_right: [points.top_right.x, points.top_right.y],
        bottom_right: [points.bottom_right.x, points.bottom_right.y],
        bottom_left: [points.bottom_left.x, points.bottom_left.y],
      },
    }),
    method: "POST",
  });
}

export async function createAnalysisJob(request: AnalysisJobRequest): Promise<AnalysisJobSummary> {
  try {
    const job = normalizeAnalysisJobSummary(await requestJson<AnalysisJobSummary>("/api/analysis/jobs", {
      body: JSON.stringify({
        metadata: request.metadata,
        videoId: request.videoId,
        calibrationId: request.calibrationId,
        frameStride: request.frameStride ?? 2,
        sourceFps: request.metadata.sourceFps,
        priority: request.priority ?? 0,
        requestNewVersion: request.requestNewVersion ?? false,
        recording_session_id: request.recordingSessionId,
        camera_slot: request.cameraSlot,
        enableModelInference: request.enableModelInference,
        enablePoseInference: request.enablePoseInference,
        useRallyContext: request.useRallyContext,
        rosterConfirmation: request.rosterConfirmation,
      }),
      method: "POST",
    }));
    rememberAnalysisJob(job);
    return job;
  } catch (error) {
    if (request.videoId || request.useDemoFallback !== true) {
      throw error;
    }

    const metadata = request.metadata;
    const job = buildMockJob(metadata);
    saveStoredJob(job);
    rememberAnalysisJob(job.summary);
    return job.summary;
  }
}

export async function listAnalysisJobs(options: DemoFallbackOptions = {}): Promise<AnalysisJobSummary[]> {
  try {
    const payload = await requestJson<unknown>("/api/analysis/jobs");
    const jobs = validateAnalysisPayload<AnalysisJobSummary[]>(analysisJobListSchema, payload, "analysis job list")
      .map(normalizeAnalysisJobSummary);
    if (jobs.length) {
      rememberAnalysisJob(jobs[0]);
      return jobs;
    }
    const storedJobs = options.useDemoFallback ? getStoredJobSummaries() : [];
    if (storedJobs.length) {
      rememberAnalysisJob(storedJobs[0]);
    }
    return storedJobs;
  } catch (error) {
    if (error instanceof AnalysisPayloadValidationError) throw error;
    const storedJobs = options.useDemoFallback ? getStoredJobSummaries() : [];
    if (storedJobs.length) {
      rememberAnalysisJob(storedJobs[0]);
      return storedJobs;
    }
    throw error;
  }
}

// ── 双摄（multiview）协同分析 ──

export interface MultiViewCreateViewPayload {
  viewId: string;
  cameraId?: string;
  videoId: string;
  calibrationId: string;
  courtOrientation: "identity" | "rotate_180" | "mirror_x" | "mirror_y" | null;
  imageWidth?: number;
  imageHeight?: number;
}

export interface MultiviewAnalysisJobRequest {
  metadata: AnalysisUploadMetadata;
  frameStride?: number;
  enableModelInference?: boolean;
  enablePoseInference?: boolean;
  referenceViewId: string;
  views: MultiViewCreateViewPayload[];
  executionMode?: "late_fusion_v1" | "joint_tracking_v2";
  /** Opt-in canonical diagnostic replay; requires joint_tracking_v2. */
  debugTraceEnabled?: boolean;
  sceneCalibrationMode?: "metric" | "approximate";
  sceneCalibrationRevision?: number;
  sceneViewIds?: string[];
  canonicalFrame?: { endA: string; endB: string };
  /** 分析窗口（take 公共时间轴 ms；缺省整场）。secondary 由后端经 sync 换算到自身时间轴。 */
  clipStartMs?: number;
  clipEndMs?: number;
  /** Formal match-state segmentation prerequisite; omitted uses backend policy. */
  segmentationRequired?: boolean;
  /** 任务级分析流程：默认新流程；false 明确选择旧流程兼容模式。 */
  useRallyContext?: boolean;
  /** 创建双摄任务时冻结的 P1–P4、Team A/B 与初始端位确认。 */
  rosterConfirmation?: RosterConfirmationRequest;
}

/**
 * 创建双摄协同分析任务：后端创建 1 个 public Parent + 2 个 internal child。
 * 前端绝不 create 两个 job 再调 fusion（业务编排不泄漏到浏览器）。
 */
export async function createMultiviewAnalysisJob(request: MultiviewAnalysisJobRequest): Promise<AnalysisJobSummary> {
  const job = normalizeAnalysisJobSummary(await requestJson<AnalysisJobSummary>("/api/analysis/jobs", {
    body: JSON.stringify({
      metadata: request.metadata,
      frameStride: request.frameStride ?? 2,
      enableModelInference: request.enableModelInference,
      enablePoseInference: request.enablePoseInference,
      clipStartMs: request.clipStartMs,
      clipEndMs: request.clipEndMs,
      analysisKind: "multiview",
      multiview: {
        referenceViewId: request.referenceViewId,
        views: request.views,
        executionMode: request.executionMode ?? "late_fusion_v1",
        debugTraceEnabled: request.debugTraceEnabled ?? false,
        sceneCalibrationMode: request.sceneCalibrationMode ?? "approximate",
        sceneCalibrationRevision: request.sceneCalibrationRevision,
        sceneViewIds: request.sceneViewIds,
        canonicalFrame: request.canonicalFrame,
      },
      segmentationRequired: request.segmentationRequired,
      useRallyContext: request.useRallyContext,
      rosterConfirmation: request.rosterConfirmation,
    }),
    method: "POST",
  }));
  rememberAnalysisJob(job);
  return job;
}

export async function getFusedManifest(jobId: string): Promise<FusedManifest | null> {
  try {
    return await requestJson<FusedManifest>(`/api/analysis/jobs/${jobId}/artifacts/fused-manifest`);
  } catch (error) {
    if (error && typeof error === "object" && "status" in error && (error as { status: number }).status === 404) {
      return null;
    }
    throw error;
  }
}

/** Read the immutable formal segmentation artifact bound to a Parent job. */
export async function getFormalSegmentationArtifact(
  jobId: string,
): Promise<MatchStateSegmentationArtifactSummary | null> {
  try {
    return await requestJson<MatchStateSegmentationArtifactSummary>(
      `/api/analysis/jobs/${jobId}/artifacts/match-state-segmentation`,
    );
  } catch (error) {
    if (error && typeof error === "object" && "status" in error && (error as { status: number }).status === 404) {
      return null;
    }
    throw error;
  }
}

/** 融合质量诊断（fused_diagnostics）：双视角共同观测 / 单视角补偿 / 预测补点 / 视角位置差异等 */
export interface FusionDiagnostics {
  schema_version?: string;
  run_id?: string;
  fusion_status_counts?: Record<string, number>;
  sample_count?: number;
  metric_eligible_count?: number;
  view_disagreement?: { median_distance_ft?: number | null; mean_distance_ft?: number | null; dual_samples?: number };
  fallback?: boolean;
  reason?: string;
}

export async function getFusionDiagnostics(jobId: string): Promise<FusionDiagnostics | null> {
  try {
    return await requestJson<FusionDiagnostics>(`/api/analysis/jobs/${jobId}/artifacts/fusion-diagnostics`);
  } catch (error) {
    if (error && typeof error === "object" && "status" in error && (error as { status: number }).status === 404) {
      return null;
    }
    throw error;
  }
}

export async function getMultiviewObservability(jobId: string): Promise<MultiviewObservabilitySummary | null> {
  try {
    return await requestJson<MultiviewObservabilitySummary>(`/api/analysis/jobs/${jobId}/multiview/observability`);
  } catch (error) {
    if (isAnalysisApiError(error) && error.status === 404) {
      return null;
    }
    throw error;
  }
}

export interface RecoveryEpisodeFilters {
  cursor?: string | null;
  limit?: number;
  outcome?: RecoveryOutcome | "";
  global_player_id?: string;
  donor_view?: string;
  target_view?: string;
  from_ms?: number;
  to_ms?: number;
}

export async function getMultiviewRecoveryEpisodes(jobId: string, filters: RecoveryEpisodeFilters = {}): Promise<RecoveryEpisodePage> {
  const params = new URLSearchParams();
  if (filters.cursor) params.set("cursor", filters.cursor);
  if (filters.limit) params.set("limit", String(filters.limit));
  if (filters.outcome) params.set("outcome", filters.outcome);
  if (filters.global_player_id) params.set("global_player_id", filters.global_player_id);
  if (filters.donor_view) params.set("donor_view", filters.donor_view);
  if (filters.target_view) params.set("target_view", filters.target_view);
  if (filters.from_ms != null) params.set("from_ms", String(filters.from_ms));
  if (filters.to_ms != null) params.set("to_ms", String(filters.to_ms));
  const query = params.toString();
  return requestJson<RecoveryEpisodePage>(`/api/analysis/jobs/${jobId}/multiview/recovery-events${query ? `?${query}` : ""}`);
}

export function getMultiviewDebugVideoUrl(jobId: string): string {
  return toBrowserResourceUrl(`/api/analysis/jobs/${jobId}/multiview/debug-video`);
}

export async function deleteAnalysisJob(jobId: string, options: DemoFallbackOptions = {}): Promise<AnalysisDeleteResult> {
  try {
    const result = await requestJson<AnalysisDeleteResult>(`/api/analysis/jobs/${jobId}`, {
      method: "DELETE",
    });
    if (result.status === "deleted") {
      deleteStoredJobs([jobId]);
    }
    return result;
  } catch (error) {
    const stored = options.useDemoFallback ? getStoredDemoJob(jobId) : undefined;
    if (stored) {
      return deleteStoredJobs([jobId])[0];
    }
    throw error;
  }
}

export async function deleteAnalysisJobs(jobIds: string[], options: DemoFallbackOptions = {}): Promise<AnalysisDeleteResult[]> {
  try {
    const results = await requestJson<AnalysisDeleteResult[]>("/api/analysis/jobs/delete", {
      body: JSON.stringify({ job_ids: jobIds }),
      method: "POST",
    });
    const deletedJobIds = results.filter((result) => result.status === "deleted").map((result) => result.job_id);
    if (deletedJobIds.length) {
      deleteStoredJobs(deletedJobIds);
    }
    return results;
  } catch (error) {
    const storedJobs = options.useDemoFallback ? getStoredDemoJobs() : {};
    const hasAnyStored = jobIds.some((jobId) => storedJobs[jobId]);
    if (hasAnyStored) {
      return deleteStoredJobs(jobIds);
    }
    throw error;
  }
}

export async function cancelAnalysisJob(jobId: string): Promise<AnalysisJobSummary> {
  const job = normalizeAnalysisJobSummary(await requestJson<AnalysisJobSummary>(`/api/analysis/jobs/${jobId}/cancel`, {
    method: "POST",
  }));
  rememberAnalysisJob(job);
  return job;
}

export async function getAnalysisJob(jobId: string): Promise<AnalysisJobSummary | null> {
  try {
    const job = normalizeAnalysisJobSummary(await requestJson<AnalysisJobSummary>(`/api/analysis/jobs/${jobId}`));
    rememberAnalysisJob(job);
    return job;
  } catch (error) {
    const stored = getStoredDemoJob(jobId);
    if (stored) {
      rememberAnalysisJob(stored.summary);
      return stored.summary;
    }
    if (isAnalysisApiError(error) && error.status === 404) {
      return null;
    }
    throw error;
  }
}

export async function getAnalysisRunTrace(jobId: string): Promise<AnalysisRunTraceResponse | null> {
  try {
    return await requestJson<AnalysisRunTraceResponse>(`/api/analysis/jobs/${jobId}/run-trace`);
  } catch (error) {
    // 轨迹不可用不是致命错误：调用方按 availability 降级展示，不打断任务页。
    if (isAnalysisApiError(error) && error.status === 404) {
      return null;
    }
    throw error;
  }
}

export async function getAnalysisJobLogs(jobId: string, tail = 200): Promise<AnalysisJobLogsResponse | null> {
  try {
    return await requestJson<AnalysisJobLogsResponse>(`/api/analysis/jobs/${jobId}/logs?tail=${tail}`);
  } catch (error) {
    if (isAnalysisApiError(error) && (error.status === 404 || error.status === 403)) {
      return null;
    }
    throw error;
  }
}

export async function getAnalysisReport(jobId: string): Promise<AnalysisReport | null> {
  try {
    return await requestJson<AnalysisReport>(`/api/analysis/jobs/${jobId}/report`);
  } catch (error) {
    const stored = getStoredDemoJob(jobId);
    if (stored?.report) {
      return stored.report;
    }
    if (isAnalysisApiError(error) && error.status === 404) {
      return null;
    }
    throw error;
  }
}

export async function getAnalysisResult(jobId: string): Promise<AnalysisPipelineResult | AnalysisJobSummary | null> {
  try {
    const payload = await requestJson<unknown>(`/api/analysis/jobs/${jobId}/result`);
    const result = validateAnalysisPayload<AnalysisPipelineResult | AnalysisJobSummary>(
      analysisResultSchema,
      payload,
      "analysis result",
    );
    return isAnalysisJobSummary(result) ? normalizeAnalysisJobSummary(result) : result;
  } catch (error) {
    if (error instanceof AnalysisPayloadValidationError) throw error;
    const stored = getStoredDemoJob(jobId);
    if (stored) {
      return stored.summary;
    }
    if (isAnalysisApiError(error) && error.status === 404) {
      return null;
    }
    throw error;
  }
}

export function getVideoStreamUrl(videoId?: string): string | undefined {
  return videoId ? toBrowserResourceUrl(`/api/videos/${videoId}/stream`) : undefined;
}

export function getVideoPosterUrl(videoId?: string): string | undefined {
  return videoId ? toBrowserResourceUrl(`/api/videos/${videoId}/poster`) : undefined;
}

export interface VideoTimingFrame {
  frame_index: number;
  pts_seconds: number;
  dts_seconds?: number | null;
  keyframe?: boolean;
}

export interface VideoTimingResponse {
  schema_version: string;
  authority: "source_pts" | "legacy_nominal_fps" | "missing";
  frame_count: number;
  fps?: number | null;
  first_pts_seconds?: number | null;
  last_pts_seconds?: number | null;
  frames: VideoTimingFrame[];
}

export async function getVideoTiming(videoId: string): Promise<VideoTimingResponse> {
  return requestJson<VideoTimingResponse>(`/api/videos/${videoId}/timing`);
}

export interface VideoTimingMaterializeResponse {
  schema_version: string;
  authority: "source_pts" | "missing";
  status: "ready" | "failed";
  reused: boolean;
  frame_count: number;
  fps?: number | null;
  first_pts_seconds?: number | null;
  last_pts_seconds?: number | null;
  sidecar_path?: string | null;
  reason?: string | null;
}

/**
 * 同步补写（或复用）registered video 的 source PTS sidecar。
 * 视频不存在/不可用 → AnalysisApiError(status 404)；
 * PTS 无法生成（媒体损坏、ffprobe 失败等）→ AnalysisApiError(status 409, code source_pts_invalid)。
 */
export async function materializeVideoTiming(videoId: string): Promise<VideoTimingMaterializeResponse> {
  return requestJson<VideoTimingMaterializeResponse>(`/api/videos/${videoId}/timing/materialize`, {
    method: "POST",
  });
}

export function resolveAnalysisAssetUrl(path?: string): string | undefined {
  return path ? toBrowserResourceUrl(path) : undefined;
}

export async function getTrackingOverlay(result: AnalysisPipelineResult): Promise<TrackingOverlayArtifact | null> {
  const path = result.artifacts.tracking_overlay_url;
  return path ? requestJson<TrackingOverlayArtifact>(path) : null;
}

export async function getFusedPlayerOverlay(
  result: AnalysisPipelineResult,
): Promise<FusedPlayerOverlayArtifact | null> {
  const path = result.artifacts.fused_player_overlay_url;
  return path ? requestJson<FusedPlayerOverlayArtifact>(`${path}${path.includes("?") ? "&" : "?"}playback=true`) : null;
}

export async function getFourPlayerIdentificationQuality(
  jobId: string,
): Promise<FourPlayerIdentificationQuality> {
  return requestJson<FourPlayerIdentificationQuality>(
    `/api/analysis/jobs/${jobId}/artifacts/four-player-identification-quality`,
  );
}

export async function getPlayerDisplayDiagnostics(
  jobId: string,
  playerId: string,
  timestampMs: number,
  windowMs = 500,
): Promise<PlayerDisplayDiagnosticsResponse> {
  const query = new URLSearchParams({
    timestamp_ms: String(timestampMs),
    window_ms: String(windowMs),
  });
  return requestJson<PlayerDisplayDiagnosticsResponse>(
    `/api/analysis/jobs/${jobId}/multiview/players/${playerId}/display-diagnostics?${query.toString()}`,
  );
}

export async function getPoseOverlay(result: AnalysisPipelineResult): Promise<PoseOverlayArtifact | null> {
  const path = result.artifacts.pose_overlay_url;
  return path ? requestJson<PoseOverlayArtifact>(`${path}${path.includes("?") ? "&" : "?"}playback=true`) : null;
}

export async function getServeEvents(result: AnalysisPipelineResult): Promise<ServeEventsArtifact | null> {
  const path = result.artifacts.serve_events_url;
  return path ? requestJson<ServeEventsArtifact>(path) : null;
}

export async function getBallTrajectory(result: AnalysisPipelineResult): Promise<BallTrajectoryArtifact | null> {
  const path = result.artifacts.cleaned_ball_trajectory_url ?? result.artifacts.ball_trajectory_url;
  return path ? requestJson<BallTrajectoryArtifact>(path) : null;
}

export async function getBounceEvents(result: AnalysisPipelineResult): Promise<BounceEventsArtifact | null> {
  const path = result.artifacts.bounce_events_url;
  return path ? requestJson<BounceEventsArtifact>(path) : null;
}

export async function getReconstructedBallTrajectory(
  result: AnalysisPipelineResult,
): Promise<ReconstructedBallTrajectoryArtifact | null> {
  const path = result.artifacts.reconstructed_ball_trajectory_url;
  return path ? requestJson<ReconstructedBallTrajectoryArtifact>(path) : null;
}

export async function getShotRallyEvents(
  result: AnalysisPipelineResult,
): Promise<ShotRallyEventsArtifact | null> {
  const path = result.artifacts.shot_rally_events_url;
  if (!path) return null;
  try {
    return await requestJson<ShotRallyEventsArtifact>(path);
  } catch (error) {
    if (error instanceof AnalysisApiError && error.status === 404) return null;
    throw error;
  }
}

export async function getShotLandings(
  result: AnalysisPipelineResult,
): Promise<ShotLandingsArtifact | null> {
  const path = result.artifacts.shot_landings_url;
  if (!path) return null;
  try {
    const payload = await requestJson<unknown>(path);
    if (!isShotLandingsArtifact(payload)) throw new Error("Invalid shot-landings.v1 payload");
    return payload;
  } catch (error) {
    if (error instanceof AnalysisApiError && error.status === 404) return null;
    throw error;
  }
}

export async function getMetricSnapshot(
  result: AnalysisPipelineResult,
): Promise<MetricSnapshotArtifact | null> {
  const path = result.artifacts.metric_snapshot_url;
  if (!path) return null;
  try {
    return await requestJson<MetricSnapshotArtifact>(path);
  } catch (error) {
    if (error instanceof AnalysisApiError && error.status === 404) return null;
    throw error;
  }
}

export async function getKitchenArrival(
  result: AnalysisPipelineResult,
): Promise<KitchenArrivalArtifact | null> {
  const path = result.artifacts.kitchen_arrival_url;
  if (!path) return null;
  try {
    return await requestJson<KitchenArrivalArtifact>(path);
  } catch (error) {
    if (error instanceof AnalysisApiError && error.status === 404) return null;
    throw error;
  }
}

export async function getNormalizedMetrics(
  result: AnalysisPipelineResult,
): Promise<NormalizedMetricArtifact | null> {
  const path = result.artifacts.normalized_metrics_url;
  if (!path) return null;
  try {
    return await requestJson<NormalizedMetricArtifact>(path);
  } catch (error) {
    if (error instanceof AnalysisApiError && error.status === 404) return null;
    throw error;
  }
}

export async function getMultiviewBallStereoEvidence(
  result: AnalysisPipelineResult,
): Promise<MultiviewBallStereoEvidenceArtifact | null> {
  const path = result.artifacts.multiview_ball_stereo_evidence_url;
  return path ? requestJson<MultiviewBallStereoEvidenceArtifact>(path) : null;
}

export function getAnalysisOverlayVideoUrl(result: AnalysisPipelineResult): string | undefined {
  return resolveAnalysisAssetUrl(result.artifacts.analysis_overlay_video_url);
}

export async function getPositionHeatmaps(result: AnalysisPipelineResult): Promise<VisualizationManifest | null> {
  const path = result.artifacts.heatmaps_url;
  return path ? requestJson<VisualizationManifest>(path) : null;
}

export async function getPositionScatterPlots(result: AnalysisPipelineResult): Promise<VisualizationManifest | null> {
  const path = result.artifacts.scatter_plots_url;
  return path ? requestJson<VisualizationManifest>(path) : null;
}

export async function getStructuredVizData(jobId: string): Promise<StructuredVisualizationData | null> {
  return requestJson<StructuredVisualizationData>(`/api/analysis/jobs/${jobId}/visualization-data`);
}

export async function getPlayerRenderTrajectory(jobId: string): Promise<RawPlayerRenderTrajectory | null> {
  try {
    return await requestJson<RawPlayerRenderTrajectory>(`/api/analysis/jobs/${jobId}/artifacts/player-render-trajectories`);
  } catch (error: unknown) {
    if (error && typeof error === "object" && "status" in error && (error as { status: number }).status === 404) {
      return null;
    }
    throw error;
  }
}

/**
 * 受限 player bootstrap（v2 契约）：按所选片段做有界多窗口预检，返回
 * P1–P4 候选、可核对画面与质量诊断。**不启动完整 Pipeline**。
 *
 * 拿不到候选时返回 `unavailable`/`insufficient_candidates` 且 `skippable=true`；
 * 遇到尚未升级的后端会回落到 v1 响应，由确认页降级渲染。
 */
export async function getPlayerBootstrap(params: {
  captureTakeId?: string | null;
  videoId?: string | null;
  videoIdB?: string | null;
  matchFormat?: string | null;
  clipStartMs?: number | null;
  clipEndMs?: number | null;
  contract?: "v1" | "v2";
}): Promise<PlayerBootstrapResponse> {
  const query = new URLSearchParams();
  if (params.captureTakeId) query.set("captureTakeId", params.captureTakeId);
  if (params.videoId) query.set("videoId", params.videoId);
  if (params.videoIdB) query.set("videoIdB", params.videoIdB);
  if (params.matchFormat) query.set("matchFormat", params.matchFormat);
  if (params.clipStartMs != null) query.set("clipStartMs", String(Math.max(0, Math.round(params.clipStartMs))));
  if (params.clipEndMs != null) query.set("clipEndMs", String(Math.max(0, Math.round(params.clipEndMs))));
  query.set("contract", params.contract ?? "v2");
  const result = await requestJson<PlayerBootstrapResponse>(
    `/api/analysis/players/bootstrap?${query.toString()}`,
  );
  if (isBootstrapV2(result)) {
    return {
      ...result,
      reference_frame: result.reference_frame
        ? {
            ...result.reference_frame,
            frame_url: result.reference_frame.frame_url
              ? resolveAnalysisApiUrl(result.reference_frame.frame_url)
              : null,
          }
        : null,
      candidates: result.candidates.map((candidate) => ({
        ...candidate,
        frame_url: candidate.frame_url ? resolveAnalysisApiUrl(candidate.frame_url) : null,
        crop_url: candidate.crop_url ? resolveAnalysisApiUrl(candidate.crop_url) : null,
      })),
    };
  }
  return {
    ...result,
    reference_frame_url: result.reference_frame_url
      ? resolveAnalysisApiUrl(result.reference_frame_url)
      : null,
  };
}

/** 读取 bootstrap anchor → 正式 canonical Player 的绑定审计产物（缺失时返回 null）。 */
export async function getBootstrapBindingAudit(jobId: string): Promise<BootstrapBindingAudit | null> {
  try {
    return await requestJson<BootstrapBindingAudit>(`/api/analysis/jobs/${jobId}/artifacts/bootstrap-binding-audit`);
  } catch (error: unknown) {
    if (error && typeof error === "object" && "status" in error && (error as { status: number }).status === 404) {
      return null;
    }
    throw error;
  }
}

// Camera API functions
import type {
  CameraCreateRequest,
  CameraUpdateRequest,
  CameraInfo,
  FieldSession,
  FieldSessionCreate,
  FieldSessionDeleteResult,
  FieldSessionUpdateRequest,
  ProbeResult,
  CaptureStopResult,
  RecordingSession,
  RecordingStartRequest,
  SessionTimelineEvent,
  SyncRecordingSession,
  SyncStartRequest,
  SyncTestRequest,
  SyncTestResult,
  TimelineEventCreate,
  TimelineEventUpdate,
  TimelineEventListParams,
} from "../types/report";

export async function listCameras(): Promise<CameraInfo[]> {
  return requestJson<CameraInfo[]>("/api/cameras");
}

export async function createCamera(request: CameraCreateRequest): Promise<CameraInfo> {
  return requestJson<CameraInfo>("/api/cameras", {
    body: JSON.stringify(request),
    method: "POST",
  });
}

export async function updateCamera(cameraId: string, request: CameraUpdateRequest): Promise<CameraInfo> {
  return requestJson<CameraInfo>(`/api/cameras/${encodeURIComponent(cameraId)}`, {
    body: JSON.stringify(request),
    method: "PATCH",
  });
}

export async function deleteCamera(cameraId: string): Promise<{ deleted: boolean }> {
  return requestJson<{ deleted: boolean }>(`/api/cameras/${cameraId}`, {
    method: "DELETE",
  });
}

export async function probeCamera(cameraId: string): Promise<ProbeResult> {
  return requestJson<ProbeResult>(`/api/cameras/${cameraId}/probe`, {
    method: "POST",
  });
}

export type StorageLocation = {
  canceled: boolean;
  storage_root: string;
  captures_root?: string;
};

export async function getDefaultStorageLocation(): Promise<{ storage_root: string; source: "default" }> {
  return requestJson<{ storage_root: string; source: "default" }>("/api/storage/default");
}

export async function pickStorageLocation(): Promise<StorageLocation> {
  return requestJson<StorageLocation>("/api/storage/pick", { method: "POST" });
}

const PRERECORDED_IMPORTS_PATH = "/api/prerecorded-imports";

function prerecordedImportJobPath(jobId: string): string {
  return `${PRERECORDED_IMPORTS_PATH}/jobs/${encodeURIComponent(jobId)}`;
}

function prerecordedImportPath(takeId: string): string {
  return `${PRERECORDED_IMPORTS_PATH}/${encodeURIComponent(takeId)}`;
}

export function pickPrerecordedImportFile(slot: PrerecordedSlot): Promise<{ canceled: boolean; path: string }> {
  return requestJson(`${PRERECORDED_IMPORTS_PATH}/pick-file`, {
    method: "POST",
    body: JSON.stringify({ slot }),
  });
}

export function getPrerecordedImportDefaults(): Promise<{ storage_root: string; source: "last_import" | "default" }> {
  return requestJson(`${PRERECORDED_IMPORTS_PATH}/defaults`);
}

export function precheckPrerecordedImport(req: PrerecordedPrecheckRequest): Promise<PrerecordedPrecheck> {
  return requestJson(`${PRERECORDED_IMPORTS_PATH}/precheck`, {
    method: "POST",
    body: JSON.stringify(req),
  });
}

export function startPrerecordedImport(req: PrerecordedImportRequest): Promise<PrerecordedImportStart> {
  return requestJson(PRERECORDED_IMPORTS_PATH, {
    method: "POST",
    body: JSON.stringify(req),
  });
}

export async function getActivePrerecordedImportJob(): Promise<PrerecordedImportJob | null> {
  const { job } = await requestJson<{ job: PrerecordedImportJob | null }>(`${PRERECORDED_IMPORTS_PATH}/jobs/active`);
  return job;
}

export function getPrerecordedImportJob(jobId: string): Promise<PrerecordedImportJob> {
  return requestJson(prerecordedImportJobPath(jobId));
}

export function cancelPrerecordedImportJob(jobId: string): Promise<PrerecordedImportJob> {
  return requestJson(`${prerecordedImportJobPath(jobId)}/cancel`, { method: "POST" });
}

export async function listPrerecordedImports(): Promise<ImportedDualSource[]> {
  const { items } = await requestJson<{ items: ImportedDualSource[] }>(PRERECORDED_IMPORTS_PATH);
  return items;
}

export function getPrerecordedImport(takeId: string): Promise<ImportedDualSource> {
  return requestJson(prerecordedImportPath(takeId));
}

export function updatePrerecordedImport(takeId: string, patch: PrerecordedImportPatch): Promise<ImportedDualSource> {
  return requestJson(prerecordedImportPath(takeId), {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
}

export function deletePrerecordedImport(takeId: string): Promise<{ status: "deleted"; take_id: string }> {
  return requestJson(prerecordedImportPath(takeId), { method: "DELETE" });
}

export async function validateStorageLocation(path: string): Promise<{ storage_root: string; captures_root: string }> {
  return requestJson<{ storage_root: string; captures_root: string }>("/api/storage/validate", {
    body: JSON.stringify({ path }),
    method: "POST",
  });
}

export async function startRecording(request: RecordingStartRequest): Promise<RecordingSession> {
  return requestJson<RecordingSession>("/api/recordings/start", {
    body: JSON.stringify(request),
    method: "POST",
  });
}

export async function stopRecording(sessionId: string): Promise<CaptureStopResult> {
  return requestJson<CaptureStopResult>(`/api/recordings/${sessionId}/stop`, {
    method: "POST",
  });
}

export async function cancelRecording(sessionId: string): Promise<RecordingSession> {
  return requestJson<RecordingSession>(`/api/recordings/${sessionId}/cancel`, {
    method: "POST",
  });
}

export async function listRecordings(params?: {
  camera_id?: string;
  status?: string;
  field_session_id?: string;
}): Promise<RecordingSession[]> {
  const searchParams = new URLSearchParams();
  if (params?.camera_id) searchParams.set("camera_id", params.camera_id);
  if (params?.status) searchParams.set("status", params.status);
  if (params?.field_session_id) searchParams.set("field_session_id", params.field_session_id);
  const query = searchParams.toString();
  return requestJson<RecordingSession[]>(`/api/recordings${query ? `?${query}` : ""}`);
}

export async function getRecording(sessionId: string): Promise<RecordingSession> {
  return requestJson<RecordingSession>(`/api/recordings/${sessionId}`);
}

export async function deleteRecording(sessionId: string): Promise<{ session_id: string; status: string; detail: string }> {
  return requestJson<{ session_id: string; status: string; detail: string }>(`/api/recordings/${sessionId}`, {
    method: "DELETE",
  });
}

// ── Dual-Camera Sync Recording API ──

export async function startSyncRecording(request: SyncStartRequest): Promise<SyncRecordingSession> {
  return requestJson<SyncRecordingSession>("/api/sync-recordings/start", {
    body: JSON.stringify(request),
    method: "POST",
  });
}

export async function stopSyncRecording(sessionId: string): Promise<CaptureStopResult> {
  return requestJson<CaptureStopResult>(`/api/sync-recordings/${sessionId}/stop`, {
    method: "POST",
  });
}

export async function cancelSyncRecording(sessionId: string): Promise<SyncRecordingSession> {
  return requestJson<SyncRecordingSession>(`/api/sync-recordings/${sessionId}/cancel`, {
    method: "POST",
  });
}

export async function listSyncRecordings(params?: {
  status?: string;
  field_session_id?: string;
}): Promise<SyncRecordingSession[]> {
  const searchParams = new URLSearchParams();
  if (params?.status) searchParams.set("status", params.status);
  if (params?.field_session_id) searchParams.set("field_session_id", params.field_session_id);
  const query = searchParams.toString();
  return requestJson<SyncRecordingSession[]>(`/api/sync-recordings${query ? `?${query}` : ""}`);
}

export async function getSyncRecording(sessionId: string): Promise<SyncRecordingSession> {
  return requestJson<SyncRecordingSession>(`/api/sync-recordings/${sessionId}`);
}

export async function getActiveSyncRecording(): Promise<SyncRecordingSession | null> {
  return requestJson<SyncRecordingSession | null>("/api/sync-recordings/active");
}

export async function runSyncTest(request: SyncTestRequest): Promise<SyncTestResult> {
  return requestJson<SyncTestResult>("/api/sync-recordings/test", {
    body: JSON.stringify(request),
    method: "POST",
  });
}

export async function deleteSyncRecording(sessionId: string): Promise<{ session_id: string; status: string; detail: string }> {
  return requestJson<{ session_id: string; status: string; detail: string }>(`/api/sync-recordings/${sessionId}`, {
    method: "DELETE",
  });
}

export async function deleteRecordingAnalysis(sessionId: string, options: DemoFallbackOptions = {}): Promise<AnalysisDeleteResult[]> {
  // 删除该双摄录制派生的所有分析任务及其本地产物；录制本身保留。
  try {
    const results = await requestJson<AnalysisDeleteResult[]>(`/api/sync-recordings/${sessionId}/analysis`, {
      method: "DELETE",
    });
    const deletedJobIds = results.filter((result) => result.status === "deleted").map((result) => result.job_id);
    if (deletedJobIds.length) {
      deleteStoredJobs(deletedJobIds);
    }
    return results;
  } catch (error) {
    if (options.useDemoFallback) {
      const storedJobs = getStoredDemoJobs();
      const recordingDerived = Object.values(storedJobs)
        .map((stored) => stored.summary)
        .filter(
          (job) => job.recordingSessionId === sessionId || job.metadata?.recording_session_id === sessionId,
        );
      if (recordingDerived.length) {
        return deleteStoredJobs(recordingDerived.map((job) => job.id));
      }
    }
    throw error;
  }
}

export async function mergeSyncRecording(sessionId: string): Promise<SyncRecordingSession> {
  return requestJson<SyncRecordingSession>(`/api/sync-recordings/${sessionId}/merge`, {
    method: "POST",
  });
}

export function getCameraPreviewUrl(cameraId?: string): string | undefined {
  return cameraId ? toBrowserResourceUrl(`/api/cameras/${cameraId}/preview`) : undefined;
}

export function getShowcaseStreamUrl(runtimeId: string, slot: "cam_1" | "cam_2"): string {
  return toBrowserResourceUrl(`/api/showcase-runtimes/${encodeURIComponent(runtimeId)}/streams/${slot}`);
}

export async function getShowcaseRuntimeStatus(runtimeId: string): Promise<ShowcaseRuntimeStatus> {
  return requestJson<ShowcaseRuntimeStatus>(`/api/showcase-runtimes/${encodeURIComponent(runtimeId)}`);
}

// Field Session API functions
export async function createFieldSession(request: FieldSessionCreate): Promise<FieldSession> {
  return normalizeFieldSession(await requestJson<FieldSession>("/api/field-sessions", {
    body: JSON.stringify(request),
    method: "POST",
  }));
}

function normalizeFieldSession(session: FieldSession): FieldSession {
  return { ...session, display_mode: session.display_mode === "showcase" ? "showcase" : "standard" };
}

export async function listFieldSessions(params?: {
  status?: string;
  capture_mode?: string;
  match_format?: string;
  limit?: number;
  offset?: number;
}): Promise<FieldSession[]> {
  const sp = new URLSearchParams();
  if (params?.status) sp.set("status", params.status);
  if (params?.capture_mode) sp.set("capture_mode", params.capture_mode);
  if (params?.match_format) sp.set("match_format", params.match_format);
  if (params?.limit) sp.set("limit", String(params.limit));
  if (params?.offset) sp.set("offset", String(params.offset));
  const q = sp.toString();
  return (await requestJson<FieldSession[]>(`/api/field-sessions${q ? `?${q}` : ""}`)).map(normalizeFieldSession);
}

export async function getFieldSession(id: string): Promise<FieldSession> {
  return normalizeFieldSession(await requestJson<FieldSession>(`/api/field-sessions/${id}`));
}

export async function updateFieldSession(id: string, request: FieldSessionUpdateRequest): Promise<FieldSession> {
  return requestJson<FieldSession>(`/api/field-sessions/${id}`, {
    body: JSON.stringify(request),
    method: "PATCH",
  });
}

export async function startFieldSession(id: string): Promise<FieldSession> {
  return requestJson<FieldSession>(`/api/field-sessions/${id}/start`, { method: "POST" });
}

export async function completeFieldSession(id: string): Promise<FieldSession> {
  return requestJson<FieldSession>(`/api/field-sessions/${id}/complete`, { method: "POST" });
}

export async function archiveFieldSession(id: string): Promise<FieldSession> {
  return requestJson<FieldSession>(`/api/field-sessions/${id}/archive`, { method: "POST" });
}

export async function deleteFieldSession(id: string): Promise<FieldSessionDeleteResult> {
  return requestJson<FieldSessionDeleteResult>(`/api/field-sessions/${id}`, { method: "DELETE" });
}

// —— Timeline Event API ——

export async function createTimelineEvent(
  fieldSessionId: string,
  payload: TimelineEventCreate,
): Promise<SessionTimelineEvent> {
  return requestJson<SessionTimelineEvent>(
    `/api/field-sessions/${fieldSessionId}/timeline-events`,
    { body: JSON.stringify(payload), method: "POST" },
  );
}

export async function listTimelineEvents(
  fieldSessionId: string,
  params?: TimelineEventListParams,
): Promise<SessionTimelineEvent[]> {
  const sp = new URLSearchParams();
  if (params?.event_type) sp.set("event_type", params.event_type);
  if (params?.source) sp.set("source", params.source);
  if (params?.recording_session_id) sp.set("recording_session_id", params.recording_session_id);
  if (params?.capture_take_id) sp.set("capture_take_id", params.capture_take_id);
  if (params?.from_ms !== undefined) sp.set("from_ms", String(params.from_ms));
  if (params?.to_ms !== undefined) sp.set("to_ms", String(params.to_ms));
  const q = sp.toString();
  return requestJson<SessionTimelineEvent[]>(
    `/api/field-sessions/${fieldSessionId}/timeline-events${q ? `?${q}` : ""}`,
  );
}

export async function updateTimelineEvent(
  eventId: string,
  payload: TimelineEventUpdate,
): Promise<SessionTimelineEvent> {
  return requestJson<SessionTimelineEvent>(`/api/timeline-events/${eventId}`, {
    body: JSON.stringify(payload),
    method: "PATCH",
  });
}

export async function deleteTimelineEvent(eventId: string): Promise<void> {
  await requestVoid(`/api/timeline-events/${eventId}`, { method: "DELETE" });
}

// ── CaptureTake & Coding Actions API ──

export async function getCaptureTake(takeId: string): Promise<CaptureTakeSummary> {
  const payload = await requestJson<unknown>(`/api/capture-takes/${takeId}`);
  return validateAnalysisPayload<CaptureTakeSummary>(captureTakeSummarySchema, payload, "capture take");
}

/** Read the current published formal segmentation run for the production segment page. */
export async function getFormalSegmentationSummary(takeId: string): Promise<FormalSegmentationSummary> {
  return requestJson<FormalSegmentationSummary>(
    `/api/capture-takes/${encodeURIComponent(takeId)}/formal-segmentation-summary`,
  );
}

export async function getMetricCourtSceneDraft(takeId: string): Promise<MetricCourtSceneCalibration | null> {
  try {
    return await requestJson<MetricCourtSceneCalibration>(
      `/api/capture-takes/${encodeURIComponent(takeId)}/metric-court-scene/draft`,
    );
  } catch (error) {
    if (isAnalysisApiError(error) && error.status === 404) return null;
    throw error;
  }
}

export async function saveMetricCourtSceneDraft(
  takeId: string,
  draft: MetricCourtSceneDraftRequest,
): Promise<MetricCourtSceneCalibration> {
  return requestJson<MetricCourtSceneCalibration>(
    `/api/capture-takes/${encodeURIComponent(takeId)}/metric-court-scene/draft`,
    { method: "PUT", body: JSON.stringify(draft) },
  );
}

export async function validateMetricCourtScene(
  takeId: string,
): Promise<MetricCourtSceneValidationResponse> {
  return requestJson<MetricCourtSceneValidationResponse>(
    `/api/capture-takes/${encodeURIComponent(takeId)}/metric-court-scene/validate`,
    { method: "POST" },
  );
}

export async function publishMetricCourtScene(takeId: string): Promise<MetricCourtSceneCalibration> {
  return requestJson<MetricCourtSceneCalibration>(
    `/api/capture-takes/${encodeURIComponent(takeId)}/metric-court-scene/publish`,
    { method: "POST" },
  );
}

export async function getCurrentMetricCourtScene(takeId: string): Promise<MetricCourtSceneCalibration | null> {
  try {
    return await requestJson<MetricCourtSceneCalibration>(
      `/api/capture-takes/${encodeURIComponent(takeId)}/metric-court-scene/current`,
    );
  } catch (error) {
    if (isAnalysisApiError(error) && error.status === 404) return null;
    throw error;
  }
}

export async function getMetricCourtSceneRevision(
  takeId: string,
  revision: number,
): Promise<MetricCourtSceneCalibration | null> {
  try {
    return await requestJson<MetricCourtSceneCalibration>(
      `/api/capture-takes/${encodeURIComponent(takeId)}/metric-court-scene/revisions/${revision}`,
    );
  } catch (error) {
    if (isAnalysisApiError(error) && error.status === 404) return null;
    throw error;
  }
}

export async function listMetricCourtSceneRevisions(takeId: string): Promise<MetricCourtSceneRevisionSummary[]> {
  return requestJson<MetricCourtSceneRevisionSummary[]>(
    `/api/capture-takes/${encodeURIComponent(takeId)}/metric-court-scene/revisions`,
  );
}

export async function getSyncAnchorStatus(takeId: string, requireManual = false): Promise<SyncAnchorStatus> {
  const query = requireManual ? "?require_manual=true" : "";
  return requestJson<SyncAnchorStatus>(`/api/capture-takes/${takeId}/sync-anchors/status${query}`);
}

export async function getSyncAnchorDraft(takeId: string): Promise<SyncAnchorDraftResponse> {
  return requestJson<SyncAnchorDraftResponse>(`/api/capture-takes/${takeId}/sync-anchors/draft`);
}

export async function saveSyncAnchorDraft(takeId: string, draft: SyncAnchorDraft): Promise<SyncAnchorDraftResponse> {
  return requestJson<SyncAnchorDraftResponse>(`/api/capture-takes/${takeId}/sync-anchors/draft`, {
    method: "PUT",
    body: JSON.stringify(draft),
  });
}

export async function confirmSyncAnchors(
  takeId: string,
  request: Omit<SyncAnchorDraft, "expected_revision"> & { expected_revision: number },
): Promise<SyncAnchorConfirmResponse> {
  return requestJson<SyncAnchorConfirmResponse>(`/api/capture-takes/${takeId}/sync-anchors/confirm`, {
    method: "POST",
    body: JSON.stringify(request),
  });
}

export function getSyncAnchorExportUrl(takeId: string): string {
  return toBrowserResourceUrl(`/api/capture-takes/${takeId}/sync-anchors/export`);
}

export async function getMergeStatus(takeId: string): Promise<{ status: string; detail?: string }> {
  return requestJson(`/api/capture-takes/${takeId}/finalization-status`);
}

export async function getLiveCodingState(takeId: string): Promise<LiveCodingState> {
  return requestJson<LiveCodingState>(`/api/capture-takes/${takeId}/live-state`);
}

export async function getActiveCaptureTake(): Promise<{
  takeId: string;
  fieldSessionId: string;
  captureTakeId: string;
  sourceSessionId: string;
  sourceSessionType: string;
  startedAt: string;
  serverNow: string;
  status: "starting" | "recording" | "stopping" | "recovering" | "finalizing";
  title: string | null;
  courtName: string | null;
  captureMode: "single" | "dual";
  videoSpec: { width?: number; height?: number; fps?: number } | null;
} | null> {
  return requestJson(`/api/capture-takes/active`);
}

export async function forceFinalizeActiveCaptureTake(): Promise<{ ok: boolean; detail: string }> {
  return requestJson<{ ok: boolean; detail: string }>(`/api/capture-takes/active/force-finalize`, {
    method: "POST",
  });
}

export async function executeCodingAction(
  takeId: string,
  request: CodingActionRequest,
): Promise<CodingActionResponse> {
  return requestJson<CodingActionResponse>(`/api/capture-takes/${takeId}/coding-actions`, {
    method: "POST",
    body: JSON.stringify(request),
  });
}

export async function listSegments(
  takeId: string,
  segmentType?: string,
): Promise<CaptureSegmentSummary[]> {
  const sp = new URLSearchParams();
  if (segmentType) sp.set("segment_type", segmentType);
  const q = sp.toString();
  return requestJson<CaptureSegmentSummary[]>(`/api/capture-takes/${takeId}/segments${q ? `?${q}` : ""}`);
}

// ── Scoring calibration annotation API ──

export function listScoringCalibrationPackages(takeId: string): Promise<ScoringCalibrationPackage[]> {
  return requestJson<ScoringCalibrationPackage[]>(`/api/capture-takes/${takeId}/scoring-calibration/packages`);
}

export function createScoringCalibrationPackage(
  takeId: string,
  payload: AnnotationPackageCreateRequest = {},
): Promise<ScoringCalibrationPackage> {
  return requestJson<ScoringCalibrationPackage>(`/api/capture-takes/${takeId}/scoring-calibration/packages`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getScoringCalibrationPackage(revisionId: string): Promise<ScoringCalibrationPackage> {
  return requestJson<ScoringCalibrationPackage>(`/api/scoring-calibration/packages/${revisionId}`);
}

export function createScoringCalibrationRevision(
  revisionId: string,
  payload: AnnotationPackageRevisionRequest = {},
): Promise<ScoringCalibrationPackage> {
  return requestJson<ScoringCalibrationPackage>(`/api/scoring-calibration/packages/${revisionId}/revisions`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function createScoringCalibrationAnnotation(
  revisionId: string,
  payload: AnnotationUpsertRequest,
): Promise<ScoringCalibrationPackage> {
  return requestJson<ScoringCalibrationPackage>(`/api/scoring-calibration/packages/${revisionId}/annotations`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateScoringCalibrationAnnotation(
  revisionId: string,
  annotationId: string,
  payload: AnnotationUpdateRequest,
): Promise<ScoringCalibrationPackage> {
  return requestJson<ScoringCalibrationPackage>(`/api/scoring-calibration/packages/${revisionId}/annotations/${annotationId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function revokeScoringCalibrationAnnotation(revisionId: string, annotationId: string): Promise<ScoringCalibrationPackage> {
  return requestJson<ScoringCalibrationPackage>(`/api/scoring-calibration/packages/${revisionId}/annotations/${annotationId}`, {
    method: "DELETE",
  });
}

export function decideScoringCalibrationCandidate(
  revisionId: string,
  candidateId: string,
  payload: CandidateDecisionRequest,
): Promise<ScoringCalibrationPackage> {
  return requestJson<ScoringCalibrationPackage>(`/api/scoring-calibration/packages/${revisionId}/candidates/${encodeURIComponent(candidateId)}/decision`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function reviewScoringCalibrationPackage(revisionId: string): Promise<ScoringCalibrationPackage> {
  return requestJson<ScoringCalibrationPackage>(`/api/scoring-calibration/packages/${revisionId}/review`, { method: "POST" });
}

export function lockScoringCalibrationPackage(revisionId: string): Promise<ScoringCalibrationPackage> {
  return requestJson<ScoringCalibrationPackage>(`/api/scoring-calibration/packages/${revisionId}/lock`, { method: "POST" });
}

export function getScoringCalibrationGoldSet(revisionId: string) {
  return requestJson(`/api/scoring-calibration/packages/${revisionId}/gold-set`);
}

export function getScoringCalibrationGoldSetStatus(takeId: string): Promise<{
  capture_take_id: string;
  status: "available" | "not_ready" | string;
  reason?: string;
  package_id?: string;
  revision?: number;
  schema_version?: string;
  quality?: Record<string, unknown>;
}> {
  return requestJson(`/api/capture-takes/${takeId}/scoring-calibration/gold-set-status`);
}

export function listVidatPackages(captureTakeId: string): Promise<VidatPackage[]> {
  return requestJson(`/api/vidat/capture-takes/${captureTakeId}/packages`);
}

export function createVidatPackage(
  captureTakeId: string,
  metadata: VidatPackageMetadataInput = {},
): Promise<VidatPackage> {
  return requestJson(`/api/vidat/capture-takes/${captureTakeId}/packages`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(metadata),
  });
}

export function deriveVidatPackage(
  packageId: string,
  metadata: VidatPackageMetadataInput = {},
): Promise<VidatPackage> {
  return requestJson(`/api/vidat/packages/${packageId}/versions`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(metadata),
  });
}

export function updateVidatPackage(
  packageId: string,
  metadata: VidatPackageMetadataInput,
): Promise<VidatPackage> {
  return requestJson(`/api/vidat/packages/${packageId}`, {
    method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(metadata),
  });
}

export function deleteVidatPackage(packageId: string): Promise<VidatPackage> {
  return requestJson(`/api/vidat/packages/${packageId}`, { method: "DELETE" });
}

export function purgeVidatPackage(packageId: string): Promise<{ package_id: string; purged: boolean }> {
  return requestJson(`/api/vidat/packages/${packageId}/purge`, { method: "POST" });
}

export function compareVidatPackages(firstPackageId: string, secondPackageId: string): Promise<VidatPackageComparison> {
  return requestJson(`/api/vidat/packages/${firstPackageId}/compare/${secondPackageId}`);
}

export function openVidatPackage(packageId: string): Promise<{ url: string; package_id: string }> {
  return requestJson(`/api/vidat/packages/${packageId}/open`, { method: "POST" });
}

export function startVidatService(): Promise<VidatServiceStatus> {
  return requestJson("/api/vidat/service/start", { method: "POST" });
}

export function getVidatServiceStatus(): Promise<VidatServiceStatus> {
  return requestJson("/api/vidat/service/status");
}

export function stopVidatService(): Promise<VidatServiceStatus> {
  return requestJson("/api/vidat/service/stop", { method: "POST" });
}

export function previewVidatImport(packageId: string, annotation: unknown): Promise<VidatImportPreview> {
  return requestJson(`/api/vidat/packages/${packageId}/import-previews`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ annotation }),
  });
}

export function confirmVidatImport(
  packageId: string,
  confirmationToken: string,
  annotation: unknown,
): Promise<{
  audit_id: string;
  source_package_id: string;
  result_package_id: string;
  active_vidat_package_id: string;
  operations: unknown[];
}> {
  return requestJson(`/api/vidat/packages/${packageId}/import-confirmations`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ confirmation_token: confirmationToken, annotation }),
  });
}

export async function getCaptureTakeRuntimeStatus(
  takeId: string,
): Promise<CaptureTakeRuntimeStatus> {
  const raw = await requestJson<{
    capture_take_id: string;
    capture_mode: "single" | "dual";
    storage: CaptureTakeRuntimeStatus["storage"] & {
      total_bytes?: number | null;
      used_bytes?: number | null;
      free_bytes?: number | null;
    };
    recording: {
      phase: string;
      started_at?: string | null;
      elapsed_ms?: number | null;
      duration_ms?: number | null;
      target_fps?: number | null;
      target_width?: number | null;
      target_height?: number | null;
      file_size_bytes?: CaptureTakeRuntimeStatus["recording"]["fileSizeBytes"];
      effective_fps?: CaptureTakeRuntimeStatus["recording"]["effectiveFps"];
      avg_bitrate_bps?: CaptureTakeRuntimeStatus["recording"]["avgBitrateBps"];
    };
    tracks: Array<{
      track_id: string;
      slot: "cam_1" | "cam_2";
      camera_id: string;
      phase: string;
      file_size_bytes: CaptureTakeRuntimeStatus["recording"]["fileSizeBytes"];
      effective_fps: CaptureTakeRuntimeStatus["recording"]["effectiveFps"];
      error?: string | null;
    }>;
    sync?: {
      dual_sync: CaptureTakeRuntimeStatus["sync"] extends infer S
        ? S extends { dualSync: infer D } ? D : never
        : never;
      dual_sync_quality?: "good" | "degraded" | "unknown" | null;
      event_sync: CaptureTakeRuntimeStatus["sync"] extends infer S
        ? S extends { eventSync: infer E } ? E : never
        : never;
      message?: string | null;
    } | null;
    updated_at: string;
  }>(
    `/api/capture-takes/${takeId}/runtime-status`,
  );
  return {
    captureTakeId: raw.capture_take_id,
    captureMode: raw.capture_mode,
    storage: {
      state: raw.storage.state,
      totalBytes: raw.storage.total_bytes,
      usedBytes: raw.storage.used_bytes,
      freeBytes: raw.storage.free_bytes,
      message: raw.storage.message,
    },
    recording: {
      phase: raw.recording.phase,
      startedAt: raw.recording.started_at,
      elapsedMs: raw.recording.elapsed_ms,
      durationMs: raw.recording.duration_ms,
      targetFps: raw.recording.target_fps,
      targetWidth: raw.recording.target_width,
      targetHeight: raw.recording.target_height,
      fileSizeBytes: raw.recording.file_size_bytes ?? { state: "collecting" },
      effectiveFps: raw.recording.effective_fps ?? { state: "collecting" },
      avgBitrateBps: raw.recording.avg_bitrate_bps ?? { state: "collecting" },
    },
    tracks: raw.tracks.map((track) => ({
      trackId: track.track_id,
      slot: track.slot,
      cameraId: track.camera_id,
      phase: track.phase,
      fileSizeBytes: track.file_size_bytes,
      effectiveFps: track.effective_fps,
      error: track.error,
    })),
    sync: raw.sync
      ? {
          dualSync: raw.sync.dual_sync,
          dualSyncQuality: raw.sync.dual_sync_quality,
          eventSync: raw.sync.event_sync,
          message: raw.sync.message,
        }
      : null,
    updatedAt: raw.updated_at,
  };
}

export { demoAnalysisReport };
