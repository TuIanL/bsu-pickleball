import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertCircle, ArrowLeft, CircleDot, Loader2, Route, SlidersHorizontal } from "lucide-react";
import type { NavigateFn } from "../app/navigationTypes";
import { taskContextForJob, taskListPathForJob, withTaskListContext } from "../app/navigationContext";
import type { LibraryView } from "../components/library/viewCapabilities";
import { PageFrame } from "../components/PageFrame";
import { BallTrajectoryScene } from "../components/platform/BallTrajectoryScene";
import {
  getAnalysisJob,
  getAnalysisResult,
  getBallTrajectory,
  getMetricCourtSceneRevision,
  getReconstructedBallTrajectory,
} from "../services/analysisClient";
import {
  buildBallTrajectoryVisualization,
  buildReconstructedBallTrajectoryVisualization,
  filterTrajectories,
  type BallTrajectoryVisualizationData,
  type EstimatedBallShot,
  type EstimatedBallTrajectory,
} from "../services/ballTrajectoryVisualization";
import { isPipelineResult } from "../services/pipelineReportAdapter";
import type { AnalysisJobSummary, ReconstructedBallTrajectoryArtifact } from "../types/report";
import type { MetricCourtSceneCalibration } from "../types/metricCourtScene";

type LoadState = "loading" | "available" | "empty" | "failed";
type ConfidenceFilter = "all" | "high";
type DisplayLimit = 12 | 24 | 48 | "all";
type PlayerFilter = "all" | "unassigned" | string;

interface BallTrajectoryPageProps {
  jobId: string;
  onNavigate: NavigateFn;
  /** embedded：嵌入 Library Workspace 时隐藏页面级头部外壳（返回按钮/标题） */
  embedded?: boolean;
  /** embedded 下结果切换留在同一 Library Item（如「返回视觉分析」→ analysis view） */
  onSelectView?: (view: LibraryView) => void;
}

function formatTime(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  const remainder = Math.max(0, seconds - minutes * 60);
  return `${String(minutes).padStart(2, "0")}:${remainder.toFixed(1).padStart(4, "0")}`;
}

function confidenceLabel(value: number | null): string {
  return value === null ? "未知" : `${Math.round(value * 100)}%`;
}

function directionLabel(trajectory: EstimatedBallTrajectory): string {
  return trajectory.direction === "near-to-far" ? "近端 → 远端" : "远端 → 近端";
}

function shotLabel(shot: EstimatedBallShot): string {
  const hitter = shot.hitterPlayerId === null ? "未归属" : shot.hitterPlayerId.replace("Player_", "P");
  return `球路 ${shot.sequence} · ${hitter} · ${shot.segments.length} 个飞行段 · ${shot.durationSeconds.toFixed(1)}s`;
}

function ownershipBadge(status: string): { label: string; className: string } | null {
  switch (status) {
    case "confirmed":
      return { label: "归属确认", className: "bg-[var(--ui-surface-mint)] text-[var(--ui-brand-deep)]" };
    case "ambiguous":
      return { label: "归属不明", className: "bg-[var(--ui-warning-soft-2)] text-[var(--ui-warning-deep)]" };
    case "unassigned":
      return { label: "击球者不明", className: "bg-[var(--ui-surface-neutral)] text-[var(--ui-text-secondary-alt)]" };
    case "not_applicable":
      return { label: "无 Shot 上下文", className: "bg-[var(--ui-surface-neutral)] text-[var(--ui-text-secondary-alt)]" };
    default:
      return null;
  }
}

export function BallTrajectoryPage({ jobId, onNavigate, embedded, onSelectView }: BallTrajectoryPageProps) {
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const [v3Artifact, setV3Artifact] = useState<ReconstructedBallTrajectoryArtifact | null>(null);
  const [job, setJob] = useState<AnalysisJobSummary | null>(null);
  const [sceneCalibration, setSceneCalibration] = useState<MetricCourtSceneCalibration | null>(null);
  const [data, setData] = useState<BallTrajectoryVisualizationData | null>(null);
  const [errorMessage, setErrorMessage] = useState("");
  const [webGlError, setWebGlError] = useState("");
  const [filter, setFilter] = useState<ConfidenceFilter>("all");
  const [playerFilter, setPlayerFilter] = useState<PlayerFilter>("all");
  const [displayLimit, setDisplayLimit] = useState<DisplayLimit>(24);
  const [selectedShotId, setSelectedShotId] = useState<string | null>(null);

  const roster = useMemo(() => data?.playerRoster ?? [], [data]);

  useEffect(() => {
    let alive = true;

    const load = async () => {
      try {
        const [nextJob, rawResult] = await Promise.all([getAnalysisJob(jobId), getAnalysisResult(jobId)]);
        const result = isPipelineResult(rawResult) ? rawResult : null;
        if (!nextJob) throw new Error("分析任务不存在或已被删除");
        if (!result) throw new Error("该任务尚未生成可读取的分析结果");

        const scene = nextJob.metadata.capture_take_id
          && nextJob.sceneCalibrationMode === "metric"
          && nextJob.sceneCalibrationRevision != null
          ? await getMetricCourtSceneRevision(
            nextJob.metadata.capture_take_id,
            nextJob.sceneCalibrationRevision,
          )
          : null;

        const trajectoryArtifact = await getReconstructedBallTrajectory(result);
        const pipelineStatus = result.artifacts.reconstructed_ball_trajectory_status;
        const pipelineDetail = result.artifacts.reconstructed_ball_trajectory_detail;
        const hasUnifiedArtifact = Boolean(trajectoryArtifact) || Boolean(pipelineStatus);
        const unifiedWithStatus = trajectoryArtifact ?? (pipelineStatus ? {
          schema_version: "reconstructed_ball_trajectory.v3",
          job_id: jobId,
          status: pipelineStatus === "succeeded" ? "available" : pipelineStatus === "degraded" ? "partial" : "unavailable",
          detail: pipelineDetail ?? "双摄球路分析尚未生成可用轨迹",
          reconstruction_mode: "multiview_estimated_3d" as const,
          events: [],
          segments: [],
          overall_status: "UNAVAILABLE" as const,
          display_trajectory_status: "unavailable" as const,
          pipeline_status: pipelineStatus,
        } : null);
        setV3Artifact(hasUnifiedArtifact ? unifiedWithStatus : null);
        let nextData = buildReconstructedBallTrajectoryVisualization(unifiedWithStatus);
        // 历史 v1/v2 或尚未发布统一产物的任务仍可读旧像素轨迹；
        // v4 则只由 display_trajectory_status 控制展示，3D UNAVAILABLE 不再阻断 2.5D。
        if (!hasUnifiedArtifact && nextData.trajectories.length === 0) {
          const legacyArtifact = await getBallTrajectory(result);
          nextData = buildBallTrajectoryVisualization(legacyArtifact);
        }
        if (!alive) return;
        setJob(nextJob);
        setSceneCalibration(scene);
        setData(nextData);
        setSelectedShotId(nextData.shots[0]?.shotId ?? nextData.trajectories[0]?.id ?? null);
        setLoadState(nextData.trajectories.length || hasUnifiedArtifact ? "available" : "empty");
      } catch (error) {
        if (!alive) return;
        setErrorMessage(error instanceof Error ? error.message : "无法读取球轨迹数据");
        setLoadState("failed");
      }
    };

    load();
    return () => {
      alive = false;
    };
  }, [jobId]);

  const { trajectories: filteredTrajectories, shots: filteredShots } = useMemo(
    () => filterTrajectories(data?.trajectories ?? [], data?.shots ?? [], {
      playerFilter,
      confidence: filter,
      displayLimit,
    }),
    [data, displayLimit, filter, playerFilter],
  );

  const effectiveSelectedShotId = useMemo(() => {
    if (selectedShotId !== null) {
      const matches = filteredTrajectories.some((t) => t.shotId === selectedShotId || t.id === selectedShotId);
      if (matches) return selectedShotId;
    }
    return filteredShots[0]?.shotId ?? filteredTrajectories[0]?.id ?? null;
  }, [filteredShots, filteredTrajectories, selectedShotId]);

  const selectedShot = useMemo(() => {
    if (effectiveSelectedShotId === null) return null;
    const shot = filteredShots.find((s) => s.shotId === effectiveSelectedShotId);
    if (shot) return shot;
    const single = filteredTrajectories.find((t) => t.id === effectiveSelectedShotId);
    return single ? {
      shotId: single.shotId ?? single.id,
      hitterPlayerId: single.hitterPlayerId,
      hitterRenderSlot: single.hitterRenderSlot,
      ownershipStatus: single.ownershipStatus,
      ownershipConfidence: single.ownershipConfidence,
      segmentIds: [single.id],
      segments: [single],
      startTimeSeconds: single.startTimeSeconds,
      endTimeSeconds: single.endTimeSeconds,
      durationSeconds: single.durationSeconds,
      pointCount: single.pointCount,
      sequence: single.sequence,
    } : null;
  }, [effectiveSelectedShotId, filteredShots, filteredTrajectories]);

  const selectedTrajectory = selectedShot?.segments[0] ?? null;
  const totalShots = data?.shots.length ?? 0;
  const highConfidenceShots = data?.shots.filter((shot) => shot.segments.some((segment) => segment.highConfidence)).length ?? 0;
  const totalDuration = data?.shots.reduce((total, shot) => total + shot.durationSeconds, 0) ?? 0;
  const perPlayerCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const shot of data?.shots ?? []) {
      if (shot.hitterPlayerId === null) continue;
      counts.set(shot.hitterPlayerId, (counts.get(shot.hitterPlayerId) ?? 0) + 1);
    }
    return counts;
  }, [data]);

  const handleSelectShot = useCallback((shotId: string | null) => setSelectedShotId(shotId), []);
  const handleWebGlError = useCallback((message: string) => setWebGlError(message), []);
  const visionPath = withTaskListContext(`/analysis/${jobId}/vision`, taskContextForJob(job));

  if (loadState === "loading") {
    if (embedded) {
      return <div className="grid min-h-[50vh] place-items-center text-sm text-[var(--capture-text-muted,#8f9d96)]">正在构建球路…</div>;
    }
    return (
      <PageFrame>
        <div className="grid min-h-[62vh] place-items-center text-center">
          <div>
            <Loader2 className="mx-auto animate-spin text-[var(--ui-brand-deep)]" size={28} aria-hidden="true" />
            <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
              <h1 className="text-xl font-bold text-[var(--ui-ink-alt)]">正在构建球路</h1>
              <span className="rounded-full border border-violet-300 bg-violet-50 px-2.5 py-1 text-xs font-black text-violet-800">实验</span>
            </div>
            <p className="mt-2 text-sm text-[var(--ui-text-secondary-alt)]">读取清洗轨迹并生成球路视图…</p>
          </div>
        </div>
      </PageFrame>
    );
  }

  if (loadState === "failed" || loadState === "empty") {
    const failed = loadState === "failed";
    if (embedded) {
      return (
        <div className="mx-auto grid min-h-[50vh] max-w-xl place-items-center px-6 text-center">
          <div>
            <h1 className="text-xl font-bold text-[var(--ui-ink-alt)]">{failed ? "球路读取失败" : "暂无可用球路"}</h1>
            <p className="mt-3 text-sm leading-6 text-[var(--ui-text-secondary-alt)]">
              {failed ? errorMessage : "当前任务没有足够的有效球场坐标形成连续轨迹。"}
            </p>
            {onSelectView ? (
              <button className="quiet-button mt-6 px-4 py-2.5" onClick={() => onSelectView("analysis")} type="button">
                返回视觉分析
              </button>
            ) : null}
          </div>
        </div>
      );
    }
    return (
      <PageFrame>
        <div className="mx-auto grid min-h-[62vh] max-w-xl place-items-center text-center">
          <div>
            <span className="mx-auto grid size-12 place-items-center rounded-lg bg-[var(--ui-surface-neutral)] text-[var(--ui-text-secondary-alt)]">
              {failed ? <AlertCircle size={24} aria-hidden="true" /> : <Route size={24} aria-hidden="true" />}
            </span>
            <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
              <h1 className="text-2xl font-bold text-[var(--ui-ink-alt)]">{failed ? "球路读取失败" : "暂无可用球路"}</h1>
              <span className="rounded-full border border-violet-300 bg-violet-50 px-2.5 py-1 text-xs font-black text-violet-800">实验</span>
            </div>
            <p className="mt-3 text-sm leading-6 text-[var(--ui-text-secondary-alt)]">
              {failed
                ? errorMessage
                : "当前任务没有足够的有效球场坐标形成连续轨迹。可以返回视觉分析检查球检测、轨迹清洗和场地标定状态。"}
            </p>
            <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
              <button className="green-button px-4 py-2.5" onClick={() => onNavigate(taskListPathForJob(job))} type="button">
                返回任务管理
              </button>
              <button className="quiet-button px-4 py-2.5" onClick={() => onNavigate(visionPath)} type="button">
                返回视觉分析
              </button>
            </div>
          </div>
        </div>
      </PageFrame>
    );
  }

  return (
    <PageFrame>
      {!embedded && (
        <header className="mb-5 flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
          <div className="min-w-0">
            <button
              className="mb-4 inline-flex items-center gap-2 text-sm font-semibold text-[var(--ui-text-secondary-alt)] transition hover:text-[var(--ui-brand-deep)]"
              onClick={() => onNavigate(visionPath)}
              type="button"
            >
              <ArrowLeft size={16} aria-hidden="true" />
              返回视觉分析
            </button>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs text-[var(--ui-text-muted-alt)]">任务 {jobId}</span>
              <span className="rounded-full border border-violet-300 bg-violet-50 px-2.5 py-1 text-xs font-black text-violet-800">实验</span>
            </div>
            <h1 className="mt-3 text-3xl font-black text-[var(--ui-ink-alt)] sm:text-4xl">球路可视化</h1>
            <p className="mt-2 max-w-3xl text-sm leading-6 text-[var(--ui-text-secondary-alt)]">
              {job?.metadata.matchTitle ?? "比赛分析"}
            </p>
          </div>
          <div className="flex flex-wrap gap-x-6 gap-y-2 border-y border-[var(--ui-border-neutral)] py-3 lg:border-y-0 lg:py-0">
            <Metric label="球路（Shot）" value={`${totalShots}`} />
            <Metric label="较高可信" value={`${highConfidenceShots}`} />
            <Metric label="累计时长" value={`${totalDuration.toFixed(1)}s`} />
            {[...perPlayerCounts.entries()].map(([playerId, count]) => (
              <Metric key={playerId} label={playerId.replace("Player_", "P")} value={`${count}`} />
            ))}
          </div>
        </header>
      )}

      <section className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_304px]">
        <div className="min-w-0">
          {webGlError ? (
            <div className="grid min-h-[430px] place-items-center rounded-lg border border-[var(--ui-danger-border)] bg-[var(--ui-surface-danger-panel)] p-8 text-center">
              <div>
                <AlertCircle className="mx-auto text-[var(--ui-danger-deep)]" size={26} aria-hidden="true" />
                <h2 className="mt-4 text-lg font-bold text-[var(--ui-ink-alt)]">3D 渲染不可用</h2>
                <p className="mt-2 max-w-md text-sm leading-6 text-[var(--ui-text-secondary-alt)]">{webGlError}</p>
              </div>
            </div>
          ) : v3Artifact?.display_trajectory_status === "unavailable" ? (
            <div className="grid min-h-[430px] place-items-center rounded-lg border border-[var(--ui-danger-border)] bg-[var(--ui-surface-danger-panel)] p-8 text-center">
              <div>
                <AlertCircle className="mx-auto text-[var(--ui-danger-deep)]" size={24} aria-hidden="true" />
                <h2 className="mt-4 text-lg font-bold text-[var(--ui-ink-alt)]">双摄球路暂不可用</h2>
                <p className="mt-2 max-w-md text-sm leading-6 text-[var(--ui-text-secondary-alt)]">{v3Artifact.detail}</p>
              </div>
            </div>
          ) : filteredTrajectories.length ? (
            <BallTrajectoryScene
              trajectories={filteredTrajectories}
              selectedShotId={effectiveSelectedShotId}
              onSelectShot={handleSelectShot}
              onWebGlError={handleWebGlError}
              sceneCalibration={sceneCalibration}
              metricValidity={v3Artifact?.coordinate_semantics?.validity ?? v3Artifact?.coordinate_semantics?.metric_validity ?? null}
            />
          ) : (
            <div className="grid min-h-[430px] place-items-center rounded-lg border border-[var(--ui-border)] bg-[var(--ui-surface-subtle)] p-8 text-center">
              <div>
                <SlidersHorizontal className="mx-auto text-[var(--ui-text-secondary-alt)]" size={24} aria-hidden="true" />
                <h2 className="mt-4 text-lg font-bold text-[var(--ui-ink-alt)]">筛选后没有球路</h2>
                <p className="mt-2 text-sm text-[var(--ui-text-secondary-alt)]">切换到“全部轨迹”以查看低可信度或插值较多的结果。</p>
              </div>
            </div>
          )}
        </div>

        <aside className="min-w-0 border-t border-[var(--ui-border-neutral)] pt-4 xl:border-l xl:border-t-0 xl:pl-4 xl:pt-0">
          <section className="border-b border-[var(--ui-border-neutral)] pb-4">
            <div className="flex items-center justify-between gap-3">
              <h2 className="text-sm font-bold text-[var(--ui-ink-alt)]">显示设置</h2>
              <SlidersHorizontal size={16} className="text-[var(--ui-text-muted-alt)]" aria-hidden="true" />
            </div>
            {roster.length > 0 && (
              <div className="mt-3" aria-label="球员筛选">
                <div className="grid grid-cols-3 rounded-lg bg-[var(--ui-surface-neutral)] p-1">
                  {["all", ...roster.map((entry) => entry.player_id)].map((playerId) => (
                    <button
                      aria-pressed={playerFilter === playerId}
                      className={`min-h-9 rounded-md px-1 text-xs font-bold transition ${playerFilter === playerId ? "bg-[var(--ui-surface)] text-[var(--ui-ink-alt)] shadow-sm" : "text-[var(--ui-text-secondary-alt)]"}`}
                      key={playerId}
                      onClick={() => setPlayerFilter(playerId)}
                      type="button"
                    >
                      {playerId === "all" ? "全部" : playerId.replace("Player_", "P")}
                    </button>
                  ))}
                </div>
                <button
                  aria-pressed={playerFilter === "unassigned"}
                  className={`mt-2 min-h-9 w-full rounded-md px-2 text-xs font-bold transition ${playerFilter === "unassigned" ? "bg-[var(--ui-surface-mint)] text-[var(--ui-brand-deep)]" : "bg-[var(--ui-surface-neutral)] text-[var(--ui-text-secondary-alt)]"}`}
                  onClick={() => setPlayerFilter("unassigned")}
                  type="button"
                >
                  未归属（击球者不明 / 无 Shot 上下文）
                </button>
              </div>
            )}
            <div className="mt-3 grid grid-cols-2 rounded-lg bg-[var(--ui-surface-neutral)] p-1" aria-label="轨迹可信度筛选">
              {(["all", "high"] as ConfidenceFilter[]).map((mode) => (
                <button
                  aria-pressed={filter === mode}
                  className={`min-h-9 rounded-md px-2 text-xs font-bold transition ${filter === mode ? "bg-[var(--ui-surface)] text-[var(--ui-ink-alt)] shadow-sm" : "text-[var(--ui-text-secondary-alt)]"}`}
                  key={mode}
                  onClick={() => setFilter(mode)}
                  type="button"
                >
                  {mode === "all" ? "全部轨迹" : "较高可信"}
                </button>
              ))}
            </div>
            <label className="mt-3 flex items-center justify-between gap-3 text-xs font-semibold text-[var(--ui-text-secondary-alt)]">
              场景数量
              <select
                className="h-9 rounded-md border border-[var(--ui-border-neutral-2)] bg-[var(--ui-surface)] px-2 text-xs text-[var(--ui-neutral-strong)] outline-none focus:border-[var(--ui-brand-cta)]"
                onChange={(event) => setDisplayLimit(event.target.value === "all" ? "all" : Number(event.target.value) as 12 | 24 | 48)}
                value={displayLimit}
              >
                <option value={12}>最近 12 条</option>
                <option value={24}>最近 24 条</option>
                <option value={48}>最近 48 条</option>
                <option value="all">全部</option>
              </select>
            </label>
          </section>

          <section className="border-b border-[var(--ui-border-neutral)] py-4">
            <h2 className="text-sm font-bold text-[var(--ui-ink-alt)]">图例</h2>
            <div className="mt-3 grid grid-cols-2 gap-x-3 gap-y-2 text-xs text-[var(--ui-text-secondary-alt)]">
              <Legend color="#25B86A" label="近端到远端" />
              <Legend color="#F04438" label="远端到近端" />
              <Legend color="#A7B0AA" label="推算点（虚线）" dash />
            </div>
          </section>

          {selectedShot ? (
            <section className="border-b border-[var(--ui-border-neutral)] py-4" aria-live="polite">
              <div className="flex items-center justify-between gap-3">
                <h2 className="text-sm font-bold text-[var(--ui-ink-alt)]">球路 {selectedShot.sequence}</h2>
                <span className={`rounded-md px-2 py-1 text-[11px] font-bold ${selectedTrajectory?.highConfidence ? "bg-[var(--ui-surface-mint)] text-[var(--ui-brand-deep)]" : "bg-[var(--ui-surface-neutral)] text-[var(--ui-text-secondary-alt)]"}`}>
                  {selectedTrajectory?.highConfidence ? "较高可信" : "谨慎参考"}
                </span>
              </div>
              <dl className="mt-3 grid gap-2 text-xs">
                <Detail label="击球者" value={selectedShot.hitterPlayerId === null ? "未归属" : selectedShot.hitterPlayerId.replace("Player_", "P")} />
                <Detail label="归属" value={ownershipBadge(selectedShot.ownershipStatus)?.label ?? selectedShot.ownershipStatus} />
                <Detail label="归属置信" value={confidenceLabel(selectedShot.ownershipConfidence)} />
                <Detail label="飞行段" value={`${selectedShot.segments.length} 段`} />
                <Detail label="时间" value={`${formatTime(selectedShot.startTimeSeconds)} – ${formatTime(selectedShot.endTimeSeconds)}`} />
                <Detail label="持续" value={`${selectedShot.durationSeconds.toFixed(2)} 秒`} />
                <Detail label="轨迹点" value={`${selectedShot.pointCount}`} />
                {selectedTrajectory ? <Detail label="方向" value={directionLabel(selectedTrajectory)} /> : null}
              </dl>
            </section>
          ) : null}

          <section className="pt-4">
            <div className="mb-3 flex items-center justify-between gap-3">
              <h2 className="text-sm font-bold text-[var(--ui-ink-alt)]">可见球路</h2>
              <span className="text-xs text-[var(--ui-text-muted-alt)]">{filteredShots.length || filteredTrajectories.length}</span>
            </div>
            <div className="max-h-64 space-y-1 overflow-y-auto pr-1 xl:max-h-[calc(100vh-620px)] xl:min-h-36">
              {filteredShots.length ? filteredShots.map((shot) => {
                const badge = ownershipBadge(shot.ownershipStatus);
                return (
                  <button
                    className={`flex min-h-12 w-full items-center gap-3 rounded-md px-2.5 py-2 text-left transition ${shot.shotId === effectiveSelectedShotId ? "bg-[var(--ui-surface-mint)]" : "hover:bg-[var(--ui-surface-green-soft)]"}`}
                    key={shot.shotId}
                    onClick={() => setSelectedShotId(shot.shotId)}
                    type="button"
                  >
                    <CircleDot
                      size={15}
                      color={shot.segments[0]?.direction === "near-to-far" ? "#25B86A" : "#F04438"}
                      aria-hidden="true"
                    />
                    <span className="min-w-0 flex-1">
                      <strong className="block text-xs text-[var(--ui-neutral-strong)]">{shotLabel(shot)}</strong>
                      <span className="mt-0.5 flex items-center gap-2 text-[11px] text-[var(--ui-text-muted-alt)]">
                        {badge ? <em className={`rounded px-1.5 py-0.5 text-[10px] font-bold not-italic ${badge.className}`}>{badge.label}</em> : null}
                        {formatTime(shot.startTimeSeconds)} · {shot.pointCount} 点
                      </span>
                    </span>
                  </button>
                );
              }) : filteredTrajectories.map((trajectory) => (
                <button
                  className={`flex min-h-12 w-full items-center gap-3 rounded-md px-2.5 py-2 text-left transition ${trajectory.id === effectiveSelectedShotId ? "bg-[var(--ui-surface-mint)]" : "hover:bg-[var(--ui-surface-green-soft)]"}`}
                  key={trajectory.id}
                  onClick={() => setSelectedShotId(trajectory.id)}
                  type="button"
                >
                  <CircleDot
                    size={15}
                    color={trajectory.direction === "near-to-far" ? "#25B86A" : "#F04438"}
                    aria-hidden="true"
                  />
                  <span className="min-w-0 flex-1">
                    <strong className="block text-xs text-[var(--ui-neutral-strong)]">球路 {trajectory.sequence}</strong>
                    <span className="mt-0.5 block truncate text-[11px] text-[var(--ui-text-muted-alt)]">
                      {formatTime(trajectory.startTimeSeconds)} · {confidenceLabel(trajectory.averageConfidence)}
                    </span>
                  </span>
                </button>
              ))}
            </div>
          </section>
        </aside>
      </section>
    </PageFrame>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="text-lg font-black text-[var(--ui-ink-alt)]">{value}</div>
      <div className="text-[11px] text-[var(--ui-text-muted-alt)]">{label}</div>
    </div>
  );
}

function Legend({ color, label, dot = false, dash = false, ring = false, diamond = false }: {
  color: string;
  label: string;
  dot?: boolean;
  dash?: boolean;
  ring?: boolean;
  diamond?: boolean;
}) {
  const marker = diamond ? (
    <span className="inline-block size-2 rotate-45" style={{ backgroundColor: color }} />
  ) : ring ? (
    <span className="inline-block size-2.5 rounded-full border-2" style={{ borderColor: color }} />
  ) : dash ? (
    <span className="inline-block h-0.5 w-4 border-t-2 border-dashed" style={{ borderColor: color }} />
  ) : dot ? (
    <span className="size-2 rounded-full" style={{ backgroundColor: color }} />
  ) : (
    <span className="h-0.5 w-4" style={{ backgroundColor: color }} />
  );
  return (
    <span className="flex items-center gap-2">
      {marker}
      {label}
    </span>
  );
}

function Detail({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-start justify-between gap-3">
      <dt className="text-[var(--ui-text-muted-alt)]">{label}</dt>
      <dd className="text-right font-semibold text-[var(--ui-text-body)]">{value}</dd>
    </div>
  );
}
