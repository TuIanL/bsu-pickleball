import { prerecordedSlots } from "../../types/prerecordedImport";
import { capabilityName } from "../../services/analysisModeConfig";
import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft } from "lucide-react";
import type { NavigateFn } from "../../app/navigationTypes";
import type { LibraryItemRef, LibraryItemViewModel, LibraryAnalysisJobView } from "../../services/libraryAdapter";
import type { AnalysisPipelineResult } from "../../types/report";
import { resolveLibraryItemByRef } from "../../services/libraryAdapter";
import { getAnalysisRuntimeSnapshot, subscribeAnalysisRuntime, unwatchAnalysisJob, watchAnalysisJob } from "../../services/analysisRuntimeStore";
import { SourceVideoContent } from "./SourceVideoContent";
import { computeLibraryViewCapabilities, resolveViewCapability, type LibraryView } from "./viewCapabilities";
import { libraryAnalysisEntryPoints, libraryAnalysisPathFor, libraryItemOverviewPath } from "../../services/libraryAnalysisRouting";
import { buildAnalysisProgressPath } from "../../app/navigationContext";
import { deleteAnalysisJob, cancelAnalysisJob } from "../../services/analysisClient";
import { loadAnalysisResultManifest } from "../../services/analysisResultManifestCache";
import { buildLibraryWorkspacePath, resolveSelectedAnalysisJob } from "../../services/libraryAnalysisVersion";

const BallTrajectoryView = lazy(() =>
  import("../../pages/BallTrajectoryPage").then((m) => ({ default: m.BallTrajectoryPage })),
);
const LandingAnalysisView = lazy(() =>
  import("../../pages/LandingAnalysisPage").then((m) => ({ default: m.LandingAnalysisPage })),
);
const ReportContentView = lazy(() =>
  import("../report/ReportContent").then((m) => ({ default: m.ReportContent })),
);
const RecordingWorkspaceView = lazy(() =>
  import("../../pages/RecordingWorkspacePage").then((m) => ({ default: m.RecordingWorkspacePage })),
);
const MultiviewObservabilityView = lazy(() =>
  import("../../pages/MultiviewObservabilityPage").then((m) => ({ default: m.MultiviewObservabilityPage })),
);
const AnalysisDetailsView = lazy(() =>
  import("../../pages/AnalysisDetailsPage").then((m) => ({ default: m.AnalysisDetailsPage })),
);
const VisionView = lazy(() => import("../../pages/VisionPage").then((m) => ({ default: m.VisionPage })));

const VIEW_TABS: { key: LibraryView; label: string }[] = [
  { key: "overview", label: "概览" },
  { key: "video", label: "视频" },
  { key: "analysis", label: "数据分析" },
  { key: "trajectory", label: "球路" },
  { key: "landing", label: "落点" },
  { key: "report", label: "报告" },
  { key: "technical", label: "技术详情" },
];

interface LibraryItemWorkspaceProps {
  kind: LibraryItemRef["kind"];
  sourceId: string;
  view: LibraryView;
  analysisJobId?: string;
  querySearch?: string;
  onNavigate: NavigateFn;
}

export function LibraryItemWorkspace({ kind, sourceId, view, analysisJobId, querySearch = "", onNavigate }: LibraryItemWorkspaceProps) {
  const [loadedItem, setItem] = useState<LibraryItemViewModel | null>(null);
  const item = loadedItem?.ref.kind === kind && loadedItem.ref.sourceId === sourceId ? loadedItem : null;
  const [invalidRef, setInvalidRef] = useState<LibraryItemRef | null>(null);
  const [loading, setLoading] = useState(true);
  const [reloadToken, setReloadToken] = useState(0);

  const ref: LibraryItemRef = useMemo(() => ({ kind, sourceId }), [kind, sourceId]);
  const requestedAnalysisJobId = analysisJobId;

  useEffect(() => {
    let cancelled = false;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- 重新请求时重置加载态
    setLoading(true);
    // 按 ref 单条直查，不跑全量 buildLibraryItems（那会拉全部 580 视频 + 33 sync，
    // 在 workspace 这个「已知单个素材」的场景是重负载且非必要）。单条解析最稳健、最快。
    resolveLibraryItemByRef({ kind, sourceId })
      .then((resolved) => {
        if (!cancelled) setItem(resolved);
      })
      .catch(() => {
        if (!cancelled) setItem(null);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [kind, sourceId, reloadToken]);

  // 实时进度：素材存在 active job 时登记定向轮询 + 订阅快照；terminal → 定向重投影
  const itemRef = useRef<LibraryItemViewModel | null>(null);
  useEffect(() => {
    itemRef.current = item;
  }, [item]);

  useEffect(() => {
    if (!item?.activeAnalysisJobId) return;
    watchAnalysisJob(item.activeAnalysisJobId);
  }, [item?.activeAnalysisJobId]);

  useEffect(() => {
    return subscribeAnalysisRuntime(() => {
      const current = itemRef.current;
      const jobId = current?.activeAnalysisJobId;
      if (!jobId) return;
      const snap = getAnalysisRuntimeSnapshot(jobId);
      if (!snap) return;
      const terminal = !["uploaded", "queued", "processing"].includes(snap.status);
      const matches = snap.sourceAssetRef?.kind === current.ref.kind && snap.sourceAssetRef.sourceId === current.ref.sourceId;
      if (!matches || terminal) {
        unwatchAnalysisJob(jobId, true);
        const itemRef2 = itemRef.current;
        if (itemRef2) {
          void resolveLibraryItemByRef(itemRef2.ref)
            .then((fresh) => {
              if (fresh && itemRef.current?.ref === itemRef2.ref) setItem(fresh);
            })
            .catch(() => undefined);
        }
      }
      setItem((prev) =>
        prev?.activeAnalysisJobId !== jobId ? prev : matches
          ? { ...prev, analysisProgress: snap.progress, analysisStage: snap.stage }
          : { ...prev, activeAnalysisJobId: undefined, analysisProgress: undefined, analysisStage: undefined },
      );
    });
  }, []);

  // D14：无成功分析时，结果类 view 落到 overview + 待分析提示（stable fallback，不空白）
  const selection = useMemo(
    () => (item ? resolveSelectedAnalysisJob(item, requestedAnalysisJobId) : null),
    [item, requestedAnalysisJobId],
  );
  if (selection?.invalidRequestedJob && invalidRef !== ref) setInvalidRef(ref);
  if (invalidRef && (invalidRef !== ref || selection?.explicit)) setInvalidRef(null);
  const selectedJobId = selection?.selectedJobId;
  const selectedJob = selection?.selectedJob;
  const [manifestState, setManifestState] = useState<{
    jobId?: string;
    status: "idle" | "loading" | "loaded" | "error";
    result: AnalysisPipelineResult | null;
  }>({ status: "idle", result: null });

  useEffect(() => {
    if (!selectedJobId || selectedJob?.status !== "completed" || selection?.invalidRequestedJob) {
      return;
    }
    let alive = true;
    loadAnalysisResultManifest(selectedJobId)
      .then((result) => {
        if (alive) setManifestState({ jobId: selectedJobId, status: "loaded", result });
      })
      .catch(() => {
        if (alive) setManifestState({ jobId: selectedJobId, status: "error", result: null });
      });
    return () => {
      alive = false;
    };
  }, [selectedJobId, selectedJob?.status, selection?.invalidRequestedJob]);

  const hasAnalysis = item?.primaryAnalysisJobId != null;
  // P1C：view capability 门控 —— 非法 view（该 source 不支持）→ replace 到 overview；
  //       合法但缺产物 → 停在原 view 显示缺产物提示；可达 → 正常渲染。
  const selectedManifest = manifestState.jobId === selectedJobId ? manifestState.result : null;
  const selectedManifestStatus = manifestState.jobId === selectedJobId ? manifestState.status : "loading";
  const caps = useMemo(
    () => (item ? computeLibraryViewCapabilities(item, {
      job: selectedJob,
      manifest: selectedManifest,
      manifestState: selectedManifestStatus,
    }) : null),
    [item, selectedJob, selectedManifest, selectedManifestStatus],
  );
  const resolution = !item || view === "overview" ? "available" : caps ? resolveViewCapability(item, view, caps) : "loading";
  const effectiveView: LibraryView = resolution === "invalid" ? "overview" : view;
  const missingReason = caps?.reasons?.[view];

  // 非法 view：修正 URL 回到 overview，避免 URL/UI 二次不一致
  useEffect(() => {
    if (item && !selection?.invalidRequestedJob && !selection?.moduleJobId && view !== "overview" && resolution === "invalid") {
      onNavigate(buildLibraryWorkspacePath(ref, { view: "overview", search: querySearch }), { replace: true });
    }
  }, [item, resolution, view, ref, querySearch, onNavigate, selection?.moduleJobId, selection?.invalidRequestedJob]);

  // Fail closed: invalid/cross-material/internal/deleted IDs are never used to load artifacts.
  useEffect(() => {
    if (item && selection?.invalidRequestedJob) {
      onNavigate(buildLibraryWorkspacePath(ref, { analysisJobId: null, search: querySearch }), { replace: true });
    }
  }, [item, selection?.invalidRequestedJob, ref, querySearch, onNavigate]);

  useEffect(() => {
    if (item && selection?.moduleJobId) {
      onNavigate(buildAnalysisProgressPath(selection.moduleJobId, libraryItemOverviewPath(item)), { replace: true });
    }
  }, [item, selection?.moduleJobId, onNavigate]);

  const goView = (v: LibraryView) => {
    if (v !== "overview" && caps && caps[v] !== "available") {
      return;
    }
    // D3：view 切换用 replace（同一素材对象内）
    onNavigate(buildLibraryWorkspacePath(ref, {
      view: v,
      analysisJobId: selection?.explicit ? selectedJobId : undefined,
      search: querySearch,
    }), { replace: true });
  };

  const title = item?.displayTitle ?? item?.title ?? (ref.kind === "upload" ? "上传视频" : ref.kind === "recording" ? "录制" : ref.kind === "prerecorded" ? "双机位导入" : "双摄录制");

  if (selection?.moduleJobId) return <p role="status" className="p-6">正在打开专项结果…</p>;

  if (loading) {
    return <div className="grid min-h-[60vh] place-items-center text-sm text-[var(--capture-text-muted,#8f9d96)]">加载素材…</div>;
  }

  if (!item) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-16 text-center">
        <p className="text-sm font-bold text-[var(--capture-text-secondary,#64736c)]">未找到该素材</p>
        <button className="mt-4 text-sm font-bold text-[var(--capture-brand-primary,#23985b)]" onClick={() => onNavigate("/library")} type="button">
          返回比赛库
        </button>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[var(--capture-surface-soft,#f7faf8)]">
      {/* 顶栏 */}
      <div className="border-b border-[var(--capture-border-default,#d9e3dd)]">
        <div className="mx-auto max-w-7xl px-4 py-4 sm:px-6">
          <button
            className="mb-3 inline-flex items-center gap-1 text-xs font-bold text-[var(--capture-text-secondary,#64736c)] hover:text-[var(--capture-text-primary,#182b24)]"
            onClick={() => onNavigate("/library")}
            type="button"
          >
            <ArrowLeft size={14} aria-hidden="true" />
            比赛库
          </button>
          <h1 className="text-xl font-black text-[var(--capture-text-primary,#182b24)]">{title}</h1>
          <p className="mt-1 text-xs text-[var(--capture-text-secondary,#64736c)]">
            {item.matchFormat === "singles" ? "单打" : item.matchFormat === "doubles" ? "双打" : ""}
            {item.cameraSetup ? ` · ${item.cameraSetup === "dual" ? "双摄" : "单摄"}` : ""}
            {item.startedAt ? ` · ${new Date(item.startedAt).toLocaleString("zh-CN", { hour12: false })}` : ""}
          </p>
          {invalidRef === ref && (
            <p role="status" className="mt-2 text-sm">所选任务不存在或无法确认属于此素材，仅显示本素材的分析。</p>
          )}
          {selection?.explicit && selectedJobId !== item.primaryResultAnalysisJobId ? (
            <div className="mt-3 flex flex-wrap items-center gap-2 text-xs font-bold text-[var(--capture-status-processing,#8a570e)]">
              <span>正在查看历史分析版本</span>
              {item.primaryResultAnalysisJobId ? (
                <button
                  className="rounded-full border border-current px-3 py-1"
                  onClick={() => onNavigate(buildLibraryWorkspacePath(ref, { view, analysisJobId: null, search: querySearch }), { replace: true })}
                  type="button"
                >
                  查看最新版本
                </button>
              ) : null}
            </div>
          ) : null}
        </div>

        {/* Tab 栏 */}
        <div className="mx-auto max-w-7xl px-4 sm:px-6">
          <div className="flex gap-1 overflow-x-auto">
            {VIEW_TABS.map((tab) => {
              // P1C：素材层面结果类 view 依据 capability 门控，缺产物时不可点。
              // video 例外：availability 不可用时不禁用（内容区给出明确不可用提示）。
              const lockable = ["analysis", "trajectory", "landing", "report", "technical"].includes(tab.key);
              const locked = Boolean(caps && lockable && caps[tab.key as Exclude<LibraryView, "overview">] !== "available");
              const lockReason = locked ? caps?.reasons?.[tab.key] : undefined;
              return (
                <button
                  key={tab.key}
                  disabled={locked}
                  className={`-mb-px inline-flex shrink-0 items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-bold transition disabled:cursor-not-allowed disabled:text-[var(--capture-text-muted,#8f9d96)]/60 ${effectiveView === tab.key ? "border-[var(--capture-brand-primary,#23985b)] text-[var(--capture-brand-primary,#23985b)]" : "border-transparent text-[var(--capture-text-secondary,#64736c)] hover:text-[var(--capture-text-primary,#182b24)]"}`}
                  onClick={() => goView(tab.key)}
                  title={lockReason}
                  type="button"
                >
                  {tab.key === "trajectory" ? (
                    <>{tab.label}<span className="rounded-full border border-violet-300 bg-violet-50 px-2 py-0.5 text-[0.65rem] font-black text-violet-800">实验</span></>
                  ) : tab.key === "technical" && selectedJob?.analysisKind === "multiview" ? (
                    <>{tab.label}<span className="rounded-full border border-amber-300 bg-amber-50 px-2 py-0.5 text-[0.65rem] font-black text-amber-800">诊断</span></>
                  ) : tab.label}
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* 内容区：每个 view 都用 `effectiveView === xxx && ...` 两段式守卫，
          避免「非当前 view 也走 else 渲染空态」的三目 bug。 */}
      <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
        {view !== "overview" && resolution === "loading" && (
          <div className="grid place-items-center py-24 text-sm text-[var(--capture-text-muted,#8f9d96)]">正在核对该分析版本的可用产物…</div>
        )}
        {view !== "overview" && resolution === "missing" && (
          <div className="flex flex-col items-center justify-center gap-3 py-24 text-center">
            <p className="text-sm font-bold text-[var(--capture-text-secondary,#64736c)]">本次分析未生成该数据</p>
            <p className="text-xs text-[var(--capture-text-muted,#8f9d96)]">{missingReason ?? "请返回概览查看素材状态，或检查分析产物。"}</p>
          </div>
        )}
        {!(view !== "overview" && (resolution === "missing" || resolution === "loading")) && (
          <>
        {effectiveView === "overview" && (
          <OverviewView
            item={item}
            hasAnalysis={hasAnalysis}
            onNavigate={onNavigate}
            onRefresh={() => setReloadToken((t) => t + 1)}
            selectedJobId={selectedJobId}
            explicitSelection={Boolean(selection?.explicit)}
            onSelectJob={(job) => job.analysisEngine === "modular_v1"
              ? onNavigate(buildAnalysisProgressPath(job.id, libraryItemOverviewPath(item)))
              : onNavigate(buildLibraryWorkspacePath(ref, {
              view: job.status === "completed" ? "analysis" : "technical",
              analysisJobId: job.id,
              search: querySearch,
            }), { replace: true })}
            onSelectedDeleted={() => {
              onNavigate(buildLibraryWorkspacePath(ref, { analysisJobId: null, search: querySearch }), { replace: true });
              setReloadToken((t) => t + 1);
            }}
          />
        )}

        {effectiveView === "video" && (
          item.availabilityState === "unavailable" ? (
            <div className="grid place-items-center py-24 text-sm text-[var(--capture-text-muted,#8f9d96)]">视频暂不可用</div>
          ) : item.ref.kind === "upload" ? (
            <SourceVideoContent videoId={item.ref.sourceId} seekToMs={Number(new URLSearchParams(querySearch).get("t")) || undefined} />
          ) : item.ref.kind === "prerecorded" ? (
            <PrerecordedVideoPreviews item={item} seekToMs={Number(new URLSearchParams(querySearch).get("t")) || undefined} />
          ) : (
            <Suspense fallback={<div className="grid place-items-center py-24 text-sm text-[var(--capture-text-muted,#8f9d96)]">正在加载视频回放…</div>}>
              <RecordingWorkspaceView sessionId={item.ref.sourceId} onNavigate={onNavigate} embedded />
            </Suspense>
          )
        )}

        {effectiveView === "analysis" && (
          selectedJobId ? (
            <Suspense fallback={<div className="grid place-items-center py-24 text-sm text-[var(--capture-text-muted,#8f9d96)]">正在加载分析视图…</div>}>
              <VisionView key={selectedJobId} jobId={selectedJobId} onNavigate={onNavigate} recentJob={null} embedded onSelectView={goView} />
            </Suspense>
          ) : (
            <div className="grid place-items-center py-24 text-sm text-[var(--capture-text-muted,#8f9d96)]">暂无可用分析结果</div>
          )
        )}

        {effectiveView === "trajectory" && (
          selectedJobId ? (
            <Suspense fallback={<div className="grid place-items-center py-24 text-sm text-[var(--capture-text-muted,#8f9d96)]">正在加载球路视图…</div>}>
              <BallTrajectoryView key={selectedJobId} jobId={selectedJobId} onNavigate={onNavigate} embedded onSelectView={goView} />
            </Suspense>
          ) : (
            <div className="grid place-items-center py-24 text-sm text-[var(--capture-text-muted,#8f9d96)]">暂无可用球路</div>
          )
        )}

        {effectiveView === "landing" && (
          selectedJobId ? (
            <Suspense fallback={<div className="grid place-items-center py-24 text-sm text-[var(--capture-text-muted,#8f9d96)]">正在加载落点视图…</div>}>
              <LandingAnalysisView key={selectedJobId} jobId={selectedJobId} onNavigate={onNavigate} embedded videoPath={(timeMs) => buildLibraryWorkspacePath(ref, { view: "video", analysisJobId: selectedJobId, search: querySearch, time: timeMs })} />
            </Suspense>
          ) : <div className="grid place-items-center py-24 text-sm text-[var(--capture-text-muted,#8f9d96)]">暂无可用落点</div>
        )}

        {effectiveView === "report" && (
          selectedJobId ? (
            <Suspense fallback={<div className="grid place-items-center py-24 text-sm text-[var(--capture-text-muted,#8f9d96)]">正在加载报告…</div>}>
              <ReportContentView key={selectedJobId} jobId={selectedJobId} onNavigate={onNavigate} backPath={buildLibraryWorkspacePath(ref, { view: "overview", analysisJobId: selection?.explicit ? selectedJobId : undefined, search: querySearch })} />
            </Suspense>
          ) : (
            <div className="grid place-items-center py-24 text-sm text-[var(--capture-text-muted,#8f9d96)]">暂无可用报告</div>
          )
        )}

        {effectiveView === "technical" && (
          selectedJobId ? (
            selectedJob?.analysisKind === "multiview" ? (
              <Suspense fallback={<div className="grid place-items-center py-24 text-sm text-[var(--capture-text-muted,#8f9d96)]">正在加载技术详情…</div>}>
                <MultiviewObservabilityView key={selectedJobId} jobId={selectedJobId} onNavigate={onNavigate} embedded />
              </Suspense>
            ) : (
              <Suspense fallback={<div className="grid place-items-center py-24 text-sm text-[var(--capture-text-muted,#8f9d96)]">正在加载技术详情…</div>}>
                <AnalysisDetailsView key={selectedJobId} jobId={selectedJobId} onNavigate={onNavigate} embedded onSelectView={goView} />
              </Suspense>
            )
          ) : (
            <div className="grid place-items-center py-24 text-sm text-[var(--capture-text-muted,#8f9d96)]">暂无可用技术详情</div>
          )
        )}
          </>
        )}
      </div>
    </div>
  );
}

function OverviewView({ item, hasAnalysis, onNavigate, onRefresh, selectedJobId, explicitSelection, onSelectJob, onSelectedDeleted }: {
  item: LibraryItemViewModel;
  hasAnalysis: boolean;
  onNavigate: NavigateFn;
  onRefresh: () => void;
  selectedJobId?: string;
  explicitSelection: boolean;
  onSelectJob: (job: LibraryAnalysisJobView) => void;
  onSelectedDeleted: () => void;
}) {
  const entryPoints = libraryAnalysisEntryPoints(item);
  const startPath = libraryAnalysisPathFor(item);
  const [busyJobId, setBusyJobId] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const handleDeleteJob = async (job: LibraryAnalysisJobView) => {
    if (busyJobId) return;
    const confirmed = window.confirm(
      `确定删除该分析任务吗？后端会同步删除它的本地产物（报告/球路/覆盖图等），原视频保留且无法恢复。`,
    );
    if (!confirmed) return;
    setBusyJobId(job.id);
    setNotice(null);
    try {
      await deleteAnalysisJob(job.id);
      if (job.id === selectedJobId) {
        setNotice("当前历史版本已删除，已切换到最新可用版本");
        onSelectedDeleted();
      } else {
        onRefresh();
      }
    } catch {
      setNotice("删除分析任务失败，请检查后端服务后重试");
    } finally {
      setBusyJobId(null);
    }
  };

  const handleCancelJob = async (job: LibraryAnalysisJobView) => {
    if (busyJobId) return;
    const confirmed = window.confirm(`确定取消该分析任务吗？运行中的分析会在安全检查点停止。`);
    if (!confirmed) return;
    setBusyJobId(job.id);
    setNotice(null);
    try {
      await cancelAnalysisJob(job.id);
      onRefresh();
    } catch {
      setNotice("取消分析任务失败，请刷新后重试");
    } finally {
      setBusyJobId(null);
    }
  };

  const importSource = item.importSource;

  return (
    <div className="grid gap-4 md:grid-cols-3">
      <div className="rounded-2xl border border-[var(--capture-border-default,#d9e3dd)] bg-[var(--capture-surface-card,#ffffff)] p-4">
        <p className="text-xs font-bold text-[var(--capture-text-muted,#8f9d96)]">分析状态</p>
        <p className="mt-1 text-lg font-black text-[var(--capture-text-primary,#182b24)]">{statusText(item)}</p>
        {!hasAnalysis ? (
          startPath ? (
            <button
              className="mt-3 rounded-full bg-[var(--capture-brand-strong,#197947)] px-4 py-1.5 text-xs font-bold text-white hover:bg-[var(--capture-brand-primary-hover,#14683d)]"
              onClick={() => onNavigate(startPath)}
              type="button"
            >
              开始分析
            </button>
          ) : (
            <p className="mt-3 text-xs text-[var(--capture-text-muted,#8f9d96)]">视频就绪后即可开始分析</p>
          )
        ) : (
          <div className="mt-3 flex flex-col gap-1.5">
            <p className="text-xs font-bold text-[var(--capture-text-muted,#8f9d96)]">再次分析</p>
            {entryPoints.map((ep) => {
              const path = ep.path;
              if (!path) return null;
              return (
                <button
                  key={ep.label}
                  className="rounded-full border border-[var(--capture-border-default,#d9e3dd)] px-4 py-1.5 text-left text-xs font-bold text-[var(--capture-brand-primary,#23985b)] transition hover:bg-[var(--capture-surface-soft,#f7faf8)]"
                  onClick={() => onNavigate(path)}
                  type="button"
                >
                  {ep.label}
                </button>
              );
            })}
          </div>
        )}

        {/* 历史分析任务：逐任务删除/取消（保留视频） */}
        {item.analysisJobs.length > 0 && (
          <div className="mt-4 border-t border-[var(--capture-border-default,#d9e3dd)] pt-3">
            <p className="text-xs font-bold text-[var(--capture-text-muted,#8f9d96)]">历史分析任务</p>
            <ul className="mt-2 space-y-1.5">
              {item.analysisJobs.map((job) => {
                const active = ["uploaded", "queued", "processing"].includes(job.status);
                return (
                  <li
                    key={job.id}
                    className={`flex items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 ${job.id === selectedJobId && explicitSelection ? "border-[var(--capture-brand-primary,#23985b)] bg-[var(--capture-surface-soft,#f7faf8)]" : "border-[var(--capture-border-default,#d9e3dd)]"}`}
                  >
                    <div className="min-w-0">
                      <p className="truncate text-xs font-bold text-[var(--capture-text-primary,#182b24)]">
                        {analysisJobKindLabel(job)}
                      </p>
                      <p className="text-[11px] text-[var(--capture-text-muted,#8f9d96)]">
                        {active
                          ? `正在分析${typeof job.progress === "number" ? ` · ${Math.round(job.progress)}%` : ""}${job.stageLabel ? ` · ${job.stageLabel}` : ""}`
                          : analysisJobStatusLabel(job.status)}
                      </p>
                      <p className="mt-0.5 text-[10px] text-[var(--capture-text-muted,#8f9d96)]">
                        {formatAnalysisJobMeta(job)}
                      </p>
                      {job.id === selectedJobId && explicitSelection ? (
                        <span className="mt-1 inline-block rounded-full bg-[var(--capture-brand-primary,#23985b)] px-2 py-0.5 text-[10px] font-bold text-white">当前版本</span>
                      ) : null}
                    </div>
                    <div className="flex shrink-0 items-center gap-1">
                      {active ? (
                        <button
                          className="rounded-md bg-[var(--capture-surface-soft,#f7faf8)] px-2 py-1 text-[11px] font-bold text-[var(--capture-brand-primary,#23985b)] transition hover:bg-[var(--ui-brand-soft)] disabled:opacity-50"
                          disabled={busyJobId !== null}
                          onClick={() => onNavigate(buildAnalysisProgressPath(job.id, libraryItemOverviewPath(item)))}
                          type="button"
                        >
                          查看进度
                        </button>
                      ) : null}
                      {!active ? (
                        <button
                          className="rounded-md bg-[var(--capture-surface-soft,#f7faf8)] px-2 py-1 text-[11px] font-bold text-[var(--capture-brand-primary,#23985b)] transition hover:bg-[var(--ui-brand-soft)] disabled:opacity-50"
                          disabled={busyJobId !== null}
                          onClick={() => onSelectJob(job)}
                          type="button"
                        >
                          {job.analysisEngine === "modular_v1" ? "查看专项结果" : job.status === "completed" ? "查看结果" : "查看详情"}
                        </button>
                      ) : null}
                      <button
                        className={`shrink-0 rounded-md px-2 py-1 text-[11px] font-bold transition disabled:opacity-50 ${
                          active
                            ? "bg-[var(--capture-status-processing-soft,#fff3dc)] text-[var(--capture-status-processing,#8a570e)] hover:bg-[var(--ui-warning-soft-2)]"
                            : "bg-[var(--capture-status-failed-soft,#fde8e7)] text-[var(--capture-status-failed,#b42318)] hover:bg-[var(--ui-danger-soft)]"
                        }`}
                        onClick={() => (active ? handleCancelJob(job) : handleDeleteJob(job))}
                        disabled={busyJobId !== null}
                        type="button"
                      >
                        {active ? "取消" : "删除"}
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
            {notice && <p className="mt-2 text-[11px] text-[var(--capture-status-failed,#b42318)]">{notice}</p>}
          </div>
        )}
      </div>
      <div className="rounded-2xl border border-[var(--capture-border-default,#d9e3dd)] bg-[var(--capture-surface-card,#ffffff)] p-4">
        <p className="text-xs font-bold text-[var(--capture-text-muted,#8f9d96)]">比赛信息</p>
        <p className="mt-1 text-sm font-bold text-[var(--capture-text-primary,#182b24)]">
          {item.ref.kind === "upload" ? "上传视频" : item.ref.kind === "recording" ? "录制素材" : item.ref.kind === "prerecorded" ? "双机位导入" : "双摄录制"}
          {item.matchFormat === "singles" ? " · 单打" : item.matchFormat === "doubles" ? " · 双打" : ""}
        </p>
        <p className="mt-2 text-xs text-[var(--capture-text-muted,#8f9d96)]">
          {item.courtName ? `场地：${item.courtName}` : ""}
          {item.startedAt ? ` · ${new Date(item.startedAt).toLocaleString("zh-CN", { hour12: false })}` : ""}
        </p>
      </div>
      {importSource && (
        <div className="rounded-2xl border border-[var(--capture-border-default,#d9e3dd)] bg-[var(--capture-surface-card,#ffffff)] p-4">
          <h2 className="text-sm font-bold">导入来源</h2>
          <p className="mt-2 text-xs text-[var(--capture-text-secondary,#64736c)]">
            导入时间 {new Date(importSource.imported_at).toLocaleString("zh-CN", { hour12: false })}
          </p>
          <dl className="mt-3 space-y-3 text-sm">
            {prerecordedSlots.map((slot) => {
              const source = importSource.sources[slot];
              return (
                <div key={slot}>
                  <dt className="font-bold">{importSource.camera_slots[slot].label}</dt>
                  <dd className="break-all">{source.file_name}</dd>
                  <dd className="break-all text-xs text-[var(--capture-text-secondary,#64736c)]">{source.original_path}</dd>
                </div>
              );
            })}
          </dl>
        </div>
      )}
      {item.ref.kind === "prerecorded" && (
        <div className="md:col-span-3">
          {item.availabilityState === "unavailable"
            ? <p className="text-sm text-[var(--capture-text-secondary,#64736c)]">视频暂不可用</p>
            : <PrerecordedVideoPreviews item={item} />}
        </div>
      )}
    </div>
  );
}

function PrerecordedVideoPreviews({ item, seekToMs }: { item: LibraryItemViewModel; seekToMs?: number }) {
  const details = item.importSource;
  if (!details) return null;
  return (
    <div className="grid gap-4 md:grid-cols-2">
      {prerecordedSlots.map((slot) => (
        <section key={slot} className="space-y-2">
          <h2 className="text-sm font-bold">{details.camera_slots[slot].label}</h2>
          <SourceVideoContent videoId={details.registered_video_ids[slot]} seekToMs={seekToMs} />
        </section>
      ))}
    </div>
  );
}

function analysisJobKindLabel(job: LibraryAnalysisJobView): string {
  if (job.analysisEngine === "modular_v1") return `专项分析 · ${(job.analysisTargets ?? []).map(capabilityName).join("、") || "模块任务"} · ${job.analysisKind === "multiview" ? "双摄" : job.cameraSlot === "cam_2" ? "B 机位" : job.cameraSlot === "cam_1" ? "A 机位" : "单摄"}`;
  if (job.analysisKind === "multiview") return "双摄协同分析";
  if (job.analysisKind === "single_view") return "单视角分析";
  return "分析任务";
}

function analysisJobStatusLabel(status: LibraryAnalysisJobView["status"]): string {
  switch (status) {
    case "uploaded":
    case "queued":
      return "排队中";
    case "processing":
      return "分析中";
    case "completed":
      return "已完成";
    case "failed":
      return "已失败";
    case "canceled":
      return "已取消";
    case "interrupted":
      return "任务失联";
    default:
      return status;
  }
}

function formatAnalysisJobMeta(job: LibraryAnalysisJobView): string {
  const parts: string[] = [];
  const created = new Date(job.createdAt);
  if (!Number.isNaN(created.getTime())) parts.push(created.toLocaleString("zh-CN", { hour12: false }));
  if (job.analysisEngine !== "modular_v1" && job.executionMode) parts.push(job.executionMode === "joint_tracking_v2" ? "联合跟踪" : "后融合");
  if (job.clipStartMs != null || job.clipEndMs != null) {
    const start = Math.max(0, (job.clipStartMs ?? 0) / 1000).toFixed(1);
    const end = job.clipEndMs == null ? "末尾" : `${Math.max(0, job.clipEndMs / 1000).toFixed(1)}s`;
    parts.push(`${start}s–${end}`);
  }
  return parts.join(" · ");
}

function statusText(item: LibraryItemViewModel): string {
  if (item.mediaState === "recording") return "正在录制";
  if (item.mediaState === "processing") {
    if (item.requiredAction === "merge") return "待合并";
    return "视频处理中";
  }
  if (item.mediaState === "failed") return "视频失败";
  if (item.mediaState === "canceled") return "已取消";
  switch (item.analysisState) {
    case "not_started": return "待分析";
    case "running": return "正在分析";
    case "succeeded": return "分析完成";
    case "failed": return "分析失败";
    case "interrupted": return "任务失联";
    default: return "待分析";
  }
}
