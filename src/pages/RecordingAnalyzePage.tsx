import { ownershipErrorMessage } from "../services/analysisClient";
import { AnalysisModeSelector } from "../components/analysis/AnalysisModeSelector";
import { ModularAnalysisCreator } from "../components/analysis/ModularAnalysisCreator";
import { readAnalysisMode } from "../services/analysisModeConfig";
import { prepareModuleVideo } from "../services/analysisModuleClient";
import { useEffect, useState, type ReactNode } from "react";
import { Activity, Camera } from "lucide-react";
import type { SyncRecordingSession } from "../types/report";
import type { NavigateFn, NavigatePath } from "../app/navigationTypes";
import { buildAnalysisProgressPath, taskListPath } from "../app/navigationContext";
import type { CalibrationPointDraft } from "../components/platform/CourtCornerCalibrator";
import { CourtCornerCalibrator } from "../components/platform/CourtCornerCalibrator";
import { AnalysisRosterConfirmation } from "../components/platform/AnalysisRosterConfirmation";
import { AnalysisFlowSelector, type AnalysisFlowMode } from "../components/platform/AnalysisFlowSelector";
import type { RosterConfirmationRequest } from "../types/rallyContext";
import { PageFrame } from "../components/PageFrame";
import {
  getSyncRecording,
  getVideoStreamUrl,
  createAnalysisJob,
} from "../services/analysisClient";

// ── Types ───────────────────────────────────────────────────────────────────

interface RecordingAnalyzePageProps {
  sessionId: string;
  cam: "cam_1" | "cam_2" | null;
  onNavigate: NavigateFn;
}

// ── Helpers ─────────────────────────────────────────────────────────────────

function InfoRow({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-[10px] font-bold uppercase tracking-[0.12em] text-slate-400">{label}</span>
      <span className="text-sm font-semibold text-[var(--ui-ink)]">{value}</span>
    </div>
  );
}

function formatDate(iso?: string): string {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleDateString("zh-CN", {
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    });
  } catch {
    return iso.slice(0, 10);
  }
}

// ── Component ───────────────────────────────────────────────────────────────

export function RecordingAnalyzePage({ sessionId, cam, onNavigate }: RecordingAnalyzePageProps) {
  const [creationMode, setCreationMode] = useState(readAnalysisMode);
  const [session, setSession] = useState<SyncRecordingSession | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<{ title: string; body: string } | null>(null);
  // 分析前名册/端位确认：随 Job 冻结。默认跳过，不阻塞普通分析。
  const [rosterConfirmation, setRosterConfirmation] = useState<RosterConfirmationRequest>({
    skipped: true,
    entries: [],
  });
  const [analysisFlow, setAnalysisFlow] = useState<AnalysisFlowMode>("new");

  const handleAnalysisFlowChange = (next: AnalysisFlowMode) => {
    setAnalysisFlow(next);
    if (next === "legacy") {
      setRosterConfirmation({ skipped: true, entries: [] });
    }
  };

  // ── Load session ────────────────────────────────────────────────────────

  useEffect(() => {
    let cancelled = false;
    getSyncRecording(sessionId)
      .then((s) => {
        if (!cancelled) setSession(s);
      })
      .catch((err) => {
        if (!cancelled) setLoadError(err instanceof Error ? err.message : "加载录制信息失败");
      });
    return () => { cancelled = true; };
  }, [sessionId]);

  // ── Derived data ────────────────────────────────────────────────────────

  const camSlot = cam ?? "cam_1";
  const taskContext = { source: "recorded" as const, sessionId, cameraSlot: cam ?? undefined };
  const returnParam = new URLSearchParams(window.location.search).get("return");
  const taskReturnPath = taskListPath(taskContext);
  // 从 Library 进入时优先回到来源工作区，否则回录制任务列表
  const goReturn = () => onNavigate((returnParam ?? taskReturnPath) as NavigatePath);
  const videoId = session?.registered_video_ids?.[camSlot];
  const videoSrc = videoId ? (getVideoStreamUrl(videoId) ?? undefined) : undefined;

  // ── Submit handler ──────────────────────────────────────────────────────

  const handleCalibrationComplete = async (calibrationId: string, points: CalibrationPointDraft[]) => {
    if (!session || !videoId) return;
    void points;

    setIsSubmitting(true);
    setSubmitError(null);

    try {
      const angleMap: Record<string, "baseline" | "sideline" | "elevated" | "unknown"> = {
        baseline_high: "baseline",
        baseline: "baseline",
        sideline: "sideline",
        elevated: "elevated",
        side: "sideline",
        overhead: "elevated",
        unknown: "unknown",
      };

      const cameraAngle: "baseline" | "sideline" | "elevated" | "unknown" =
        session.camera_slots?.[camSlot]?.camera_angle
          ? angleMap[session.camera_slots[camSlot].camera_angle] ?? "unknown"
          : "unknown";

      const job = await createAnalysisJob({
        metadata: {
          fileName: `${session.court_name || "录制比赛"}_${camSlot}.mp4`,
          fileSize: undefined,
          sourceFps: session.fps || 60,
          matchTitle: `${session.court_name || "录制比赛"} ${formatDate(session.started_at)}`,
          venue: session.court_name || "未知球场",
          matchDate: session.started_at ? new Date(session.started_at).toISOString().slice(0, 10) : new Date().toISOString().slice(0, 10),
          matchFormat: session.match_format === "singles" ? "singles" : "doubles",
          cameraAngle,
          athleteLabel: "球馆采集",
          level: "大众进阶",
          recording_session_id: sessionId,
          camera_slot: camSlot,
        },
        videoId,
        calibrationId,
        frameStride: 2,
        priority: 0,
        recordingSessionId: sessionId,
        cameraSlot: camSlot,
        useRallyContext: analysisFlow === "new",
        rosterConfirmation,
      });

      // 统一生命周期：创建成功后进入 Analysis Progress（replace，Back 不回已提交的 Setup）。
      // Library origin 用上游 return；采集入口无 return 时以当前录制会话 materialize capture return。
      const effectiveReturn = returnParam ?? `/capture/${encodeURIComponent(sessionId)}`;
      onNavigate(buildAnalysisProgressPath(job.id, effectiveReturn, undefined), { replace: true });
    } catch (err) {
      setSubmitError({
        title: "分析任务创建失败",
        body: ownershipErrorMessage(err) ?? (err instanceof Error ? err.message : "请检查后端连接后重试。"),
      });
    } finally {
      setIsSubmitting(false);
    }
  };

  // ── Error / loading states ──────────────────────────────────────────────

  if (loadError) {
    return (
      <PageFrame>
        <div className="mx-auto mt-20 max-w-md text-center">
          <div className="rounded-2xl border border-[var(--ui-danger-border)] bg-[var(--ui-danger-soft)] p-6">
            <strong className="text-[var(--ui-danger-deeper)]">加载失败</strong>
            <p className="mt-2 text-sm text-[var(--ui-danger-deep)]">{loadError}</p>
          </div>
          <button
            className="quiet-button mt-4 px-4 py-2 text-sm"
            onClick={() => goReturn()}
            type="button"
          >
            返回任务列表
          </button>
        </div>
      </PageFrame>
    );
  }

  if (!session) {
    return (
      <PageFrame>
        <div className="mx-auto mt-20 max-w-md text-center">
          <div className="rounded-2xl border border-[var(--ui-border)] bg-[var(--ui-surface-soft)] p-6">
            <p className="text-sm text-slate-500">正在加载录制信息…</p>
          </div>
        </div>
      </PageFrame>
    );
  }

  if (!videoId || !videoSrc) {
    return (
      <PageFrame>
        <div className="mx-auto mt-20 max-w-md text-center">
          <div className="rounded-2xl border border-[var(--ui-danger-border)] bg-[var(--ui-danger-soft)] p-6">
            <strong className="text-[var(--ui-danger-deeper)]">视频未就绪</strong>
            <p className="mt-2 text-sm text-[var(--ui-danger-deep)]">
              {camSlot === "cam_1" ? "A" : "B"} 机位的视频尚未合并完成。请先在任务管理中合并视频片段。
            </p>
          </div>
          <button
            className="quiet-button mt-4 px-4 py-2 text-sm"
            onClick={() => goReturn()}
            type="button"
          >
            返回任务列表
          </button>
        </div>
      </PageFrame>
    );
  }

  // ── Main render ──────────────────────────────────────────────────────────

  return (
    <PageFrame>
      <section className="mx-auto max-w-5xl">
        {/* Header */}
        <div className="mb-6">
          <button className="quiet-button mb-4 px-3 py-2 text-sm" onClick={() => goReturn()} type="button">
            返回录制任务
          </button>
          <div className="flex items-center gap-3">
          <span className="grid size-10 place-items-center rounded-xl bg-[var(--ui-brand-solid)]/15 text-[var(--ui-brand-deep)]">
            <Camera size={20} aria-hidden="true" />
          </span>
          <div>
            <h1 className="text-2xl font-black text-[var(--ui-ink)]">从录制创建分析任务</h1>
            <p className="mt-0.5 text-sm text-slate-500">
              {camSlot === "cam_1" ? "底线 A 机位" : "底线 B 机位"} · 场地信息已锁定
            </p>
          </div>
          </div>
        </div>

        {/* Read-only metadata banner */}
        <div className="mb-6 rounded-3xl border border-[var(--ui-border)] bg-[var(--ui-surface)]/70 p-5">
          <div className="flex items-center gap-2 mb-4">
            <Activity size={16} className="text-[var(--ui-brand-deep)]" aria-hidden="true" />
            <span className="text-xs font-bold uppercase tracking-[0.18em] text-[var(--ui-brand-deep)]">
              录制信息（只读）
            </span>
          </div>
          <div className="grid grid-cols-2 gap-x-8 gap-y-4 sm:grid-cols-3 lg:grid-cols-4">
            <InfoRow label="场地" value={session.court_name || "—"} />
            <InfoRow label="比赛日期" value={formatDate(session.started_at)} />
            <InfoRow label="帧率" value={`${session.fps || "—"} fps`} />
            <InfoRow label="赛制" value={session.match_format === "singles" ? "单打" : "双打"} />
            <InfoRow label="分析机位" value={camSlot === "cam_1" ? "底线 A" : "底线 B"} />
            <InfoRow
              label="录制时长"
              value={session.duration_sec != null ? `${Math.round(session.duration_sec)} 秒` : "—"}
            />
          </div>
        </div>

        <AnalysisModeSelector value={creationMode} onChange={setCreationMode} />
        {creationMode === "full" ? <>
        <AnalysisFlowSelector value={analysisFlow} onChange={handleAnalysisFlowChange} />

        {/* Roster / court-end confirmation（可跳过，不阻塞普通分析） */}
        {analysisFlow === "new" ? (
          <AnalysisRosterConfirmation
            videoId={videoId}
            matchFormat={session.match_format === "singles" ? "singles" : "doubles"}
            onChange={setRosterConfirmation}
          />
        ) : (
          <div className="mt-4 rounded-2xl border border-[var(--ui-warning-border)] bg-[var(--ui-warning-surface)] p-4 text-sm leading-6 text-[var(--ui-text-warning-contrast)]" data-testid="legacy-analysis-flow-note">
            已选择旧流程：本次任务不会冻结 P1–P4 名册和回合上下文。需要场地控制画像时，请切回新流程。
          </div>
        )}

        {/* Calibration */}
        <CourtCornerCalibrator
          videoSrc={videoSrc}
          videoId={videoId}
          onComplete={handleCalibrationComplete}
          onCancel={() => goReturn()}
          isSubmitting={isSubmitting}
        />

        </> : <ModularAnalysisCreator recordingKind="sync_recording" key={`${sessionId}:${camSlot}`} mode={creationMode} sourceKey={`${sessionId}:${camSlot}`}
          prepare={() => prepareModuleVideo(videoId!, camSlot)} sourceReady={Boolean(videoId)}
          metadata={{ fileName: `${sessionId}-${camSlot}.mp4`, matchTitle: session.court_name || "录制专项分析", venue: session.court_name || "未知球场",
            matchDate: session.started_at?.slice(0, 10) ?? new Date().toISOString().slice(0, 10),
            matchFormat: session.match_format === "singles" ? "singles" : "doubles", cameraAngle: "unknown", athleteLabel: "球馆采集", level: "大众进阶",
            recording_session_id: sessionId, camera_slot: camSlot }}
          onCreated={(job) => onNavigate(buildAnalysisProgressPath(job.id, returnParam ?? `/capture/${encodeURIComponent(sessionId)}`), { replace: true })}
        />}

        {/* Submit error */}
        {submitError && (
          <div className="mt-4 rounded-2xl border border-[var(--ui-danger-border)] bg-[var(--ui-danger-soft)] p-4">
            <strong className="block text-sm text-[var(--ui-danger-deeper)]">{submitError.title}</strong>
            <p className="mt-1 text-sm text-[var(--ui-danger-deep)]">{submitError.body}</p>
          </div>
        )}
      </section>
    </PageFrame>
  );
}
