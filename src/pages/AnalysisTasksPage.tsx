import { resolveLibraryRefFromAnalysisJob } from "../app/navigationContext";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Camera, ChevronDown, ChevronRight, Play, RefreshCw, Trash2, Upload, LayoutDashboard, Video, ArrowRight, ArrowDownUp, ListFilter } from "lucide-react";
import type { NavigateFn, AppPath, TaskListSource } from "../app/navigationTypes";
import { parseTaskListContext, taskListPath, withTaskListContext } from "../app/navigationContext";
import type { AnalysisJobSummary, RecordingSession, FieldSession, SyncRecordingSession } from "../types/report";
import { analysisFailureClassLabel } from "../types/report";
import type { DiagnosticNotice } from "../services/analysisDiagnostics";
import { PageFrame } from "../components/PageFrame";
import { Modal } from "../components/platform/Modal";
import { JobStageStepper } from "../components/platform/JobStageStepper";
import { DiagnosticNoticeCard } from "../components/DiagnosticNoticeCard";
import DeleteToast, { type DeleteToastData } from "../components/platform/DeleteToast";
import { FieldSessionGroupCard } from "../components/platform/FieldSessionGroupCard";
import { groupRecordingsByFieldSession } from "../services/recordingGrouping";
import { groupDualCameraAnalysisJobs, isAnalysisJobForSyncRecording, splitAnalysisJobsBySyncRecordings } from "../services/dualCameraAnalysisGrouping";
import type { DualCameraTaskGroup, DualCameraTaskSlot } from "../services/dualCameraAnalysisGrouping";
import { getVideoStreamUrl } from "../services/analysisClient";
import { canUseSyncVideos, getSyncMergeStatus } from "../services/syncMergeState";
import {
  listAnalysisJobs,
  deleteAnalysisJob,
  deleteAnalysisJobs,
  cancelAnalysisJob,
  rememberAnalysisJob,
  listRecordings,
  deleteRecording,
  listFieldSessions,
  deleteFieldSession,
  listSyncRecordings,
  mergeSyncRecording,
  deleteSyncRecording,
  deleteRecordingAnalysis,
} from "../services/analysisClient";
import {
  errorToNotice,
  isActiveAnalysisJob,
  isCancelableAnalysisJob,
  isTerminalAnalysisJob,
  sortAnalysisJobs,
  analysisStatusMeta,
  analysisModeLabel,
  formatDateTime,
  ANALYSIS_MODES,
  applyModeSelection,
  modeSelectionState,
} from "../utils/analysisHelpers";
import type { AnalysisSortKey, AnalysisSortDir, AnalysisModeValue } from "../utils/analysisHelpers";
import { AnalysisModeSelectPopover } from "../components/platform/AnalysisModeSelectPopover";
import type { AnalysisModeFilter } from "../components/platform/AnalysisModeSelectPopover";
import { useDocumentVisible } from "../hooks/useDocumentVisible";

// 会话级持久化：进入任务详情再返回后保持「按类型筛选」的选择
const MODE_FILTER_SESSION_KEY = "analysis-tasks-mode-filter";
const ANALYSIS_MODE_VALUES = ANALYSIS_MODES as readonly AnalysisModeValue[];

function readPersistedModeFilter(): AnalysisModeFilter {
  if (typeof window === "undefined") return "all";
  try {
    const stored = window.sessionStorage.getItem(MODE_FILTER_SESSION_KEY);
    if (stored && ANALYSIS_MODE_VALUES.includes(stored as AnalysisModeValue)) {
      return stored as AnalysisModeValue;
    }
  } catch {
    // sessionStorage 在隐私模式可能不可用，静默回退到默认
  }
  return "all";
}

export function AnalysisTasksPage({
  onNavigate,
  recentJob,
  taskSource: routeTaskSource,
  taskSessionId: routeTaskSessionId,
}: {
  onNavigate: NavigateFn;
  recentJob?: AnalysisJobSummary | null;
  taskSource?: TaskListSource;
  taskSessionId?: string;
}) {
  const isDocumentVisible = useDocumentVisible();
  const recordingsPollInFlightRef = useRef(false);
  const syncRecordingsPollInFlightRef = useRef(false);
  const [jobs, setJobs] = useState<AnalysisJobSummary[] | null>(null);
  const [loadError, setLoadError] = useState<DiagnosticNotice | null>(null);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [selectedJobIds, setSelectedJobIds] = useState<string[]>([]);
  const [deleteToast, setDeleteToast] = useState<DeleteToastData | null>(null);
  const [deletingJobIds, setDeletingJobIds] = useState<string[]>([]);
  const [cancelingJobIds, setCancelingJobIds] = useState<string[]>([]);

  // 上传任务列表排序：创建/更新时间 × 新→旧 / 旧→新
  const [sortKey, setSortKey] = useState<AnalysisSortKey>("updatedAt");
  const [sortDir, setSortDir] = useState<AnalysisSortDir>("desc");

  // 「按类型选择」弹层开关（仅上传视频任务 tab）
  const [modeSelectOpen, setModeSelectOpen] = useState(false);
  // 「按类型筛选」：全部或某一分析模式（上传任务 tab 列表过滤）
  // 进入详情页再返回时，从 sessionStorage 恢复，保持筛选上下文
  const [modeFilter, setModeFilter] = useState<AnalysisModeFilter>(readPersistedModeFilter);

  /** 写入 modeFilter 并同步持久化到 sessionStorage（详情页返回时 remount 会读回） */
  const updateModeFilter = (next: AnalysisModeFilter) => {
    setModeFilter(next);
    try {
      window.sessionStorage.setItem(MODE_FILTER_SESSION_KEY, next);
    } catch {
      // 忽略隐私模式/无 sessionStorage 时的写入失败
    }
  };

  // 来源筛选：上传视频 / 录制视频 / 双摄录制
  const initialTaskContext = parseTaskListContext(typeof window === "undefined" ? "" : window.location.search);
  const [sourceFilter, setSourceFilter] = useState<TaskListSource>(routeTaskSource ?? initialTaskContext.source);
  const [taskSessionId, setTaskSessionId] = useState<string | undefined>(routeTaskSessionId ?? initialTaskContext.sessionId);
  const [recordings, setRecordings] = useState<RecordingSession[]>([]);
  const [recordingsLoading, setRecordingsLoading] = useState(false);
  const [fieldSessions, setFieldSessions] = useState<FieldSession[]>([]);
  const [selectedRecordingIds, setSelectedRecordingIds] = useState<Set<string>>(() => new Set());
  const [isBatchDeleting, setIsBatchDeleting] = useState(false);

  // ── Field Session 批量删除 ──
  const [selectedFieldSessionIds, setSelectedFieldSessionIds] = useState<Set<string>>(() => new Set());
  const [isFieldSessionBatchDeleting, setIsFieldSessionBatchDeleting] = useState(false);

  // 双摄同步录制
  const [syncRecordings, setSyncRecordings] = useState<SyncRecordingSession[]>([]);
  const [syncRecordingsLoading, setSyncRecordingsLoading] = useState(false);
  const [mergingSyncRecordingIds, setMergingSyncRecordingIds] = useState<Set<string>>(() => new Set());
  const [deletingRecordingAnalysisIds, setDeletingRecordingAnalysisIds] = useState<Set<string>>(() => new Set());
  const [fieldSessionsLoading, setFieldSessionsLoading] = useState(false);
  const [playingSession, setPlayingSession] = useState<RecordingSession | null>(null);
  const [playingSyncSession, setPlayingSyncSession] = useState<SyncRecordingSession | null>(null);
  const [playbackError, setPlaybackError] = useState(false);
  const [syncPlaybackErrors, setSyncPlaybackErrors] = useState<Record<string, boolean>>({});

  const handlePlaySession = (session: RecordingSession) => { setPlaybackError(false); setPlayingSession(session); };
  const handleClosePlayer = () => { setPlayingSession(null); setPlaybackError(false); };
  const handlePlaySyncSession = (session: SyncRecordingSession) => {
    setSyncPlaybackErrors({});
    setPlayingSyncSession(session);
  };
  const handleCloseSyncPlayer = () => {
    setPlayingSyncSession(null);
    setSyncPlaybackErrors({});
  };

  const handleDeleteFieldSession = async (session: FieldSession) => {
    try {
      await deleteFieldSession(session.id);
      await Promise.all([loadFieldSessions(), loadRecordings()]);
    } catch (e) {
      const msg = e instanceof Error ? e.message : "删除失败，请刷新后重试";
      alert(msg);
    }
  };

  // ── 录制视频批量删除 ──
  const handleToggleSelectRecording = (sessionId: string) => {
    setSelectedRecordingIds(prev => {
      const next = new Set(prev);
      if (next.has(sessionId)) next.delete(sessionId);
      else next.add(sessionId);
      return next;
    });
  };

  const handleSelectAllRecordings = () => {
    const deletableIds = recordings
      .filter(r => r.status !== "recording")
      .map(r => r.session_id);
    if (deletableIds.length > 0 && deletableIds.every(id => selectedRecordingIds.has(id))) {
      setSelectedRecordingIds(new Set());
    } else {
      setSelectedRecordingIds(new Set(deletableIds));
    }
  };

  const handleBatchDeleteRecordings = async () => {
    const ids = [...selectedRecordingIds];
    if (!ids.length || isBatchDeleting) return;
    if (!window.confirm(`确定批量删除 ${ids.length} 个录制记录吗？此操作不可撤销。`)) return;

    setIsBatchDeleting(true);
    setDeleteToast(null);

    const results = await Promise.allSettled(ids.map(id => deleteRecording(id)));
    let deleted = 0, blocked = 0, failed = 0;
    for (const r of results) {
      if (r.status === "fulfilled") {
        if (r.value.status === "deleted") deleted++;
        else if (r.value.status === "blocked") blocked++;
        else failed++;
      } else {
        failed++;
      }
    }

    setDeleteToast(buildDeleteToast(deleted, blocked, failed, 0, "录制"));
    setSelectedRecordingIds(new Set());
    setIsBatchDeleting(false);
    void loadRecordings();
    void loadFieldSessions();
  };

  // ── Field Session 批量删除与清理 ──
  const handleToggleSelectFieldSession = (fsId: string) => {
    setSelectedFieldSessionIds(prev => {
      const next = new Set(prev);
      if (next.has(fsId)) next.delete(fsId);
      else next.add(fsId);
      return next;
    });
  };

  const handleBatchDeleteFieldSessions = async () => {
    const ids = [...selectedFieldSessionIds];
    if (!ids.length || isFieldSessionBatchDeleting) return;
    if (!window.confirm(`确定批量删除 ${ids.length} 个采集任务吗？\n注意：包含录制视频的采集任务将无法删除，请先删除录制。`)) return;

    setIsFieldSessionBatchDeleting(true);
    setDeleteToast(null);

    const results = await Promise.allSettled(ids.map(id => deleteFieldSession(id)));
    let deleted = 0, blocked = 0, failed = 0;
    for (const r of results) {
      if (r.status === "fulfilled") {
        if (r.value.status === "deleted") deleted++;
        else if (r.value.status === "blocked") blocked++;
        else failed++;
      } else failed++;
    }

    setDeleteToast(buildDeleteToast(deleted, blocked, failed, 0, "采集任务"));
    setSelectedFieldSessionIds(new Set());
    setIsFieldSessionBatchDeleting(false);
    void loadFieldSessions();
    void loadRecordings();
  };

  const handleCleanEmptyFieldSessions = async () => {
    const emptyGroups = recordingGroups.filter(g => g.recordings.length === 0 && g.fieldSession);
    if (emptyGroups.length === 0) {
      alert("当前没有空的采集任务");
      return;
    }
    if (!window.confirm(`确定清理 ${emptyGroups.length} 个没有录制视频的采集任务吗？此操作不可撤销。`)) return;

    setIsFieldSessionBatchDeleting(true);
    setDeleteToast(null);

    const results = await Promise.allSettled(emptyGroups.map(g => deleteFieldSession(g.fieldSession!.id)));
    let deleted = 0, blocked = 0, failed = 0;
    for (const r of results) {
      if (r.status === "fulfilled") {
        if (r.value.status === "deleted") deleted++;
        else if (r.value.status === "blocked") blocked++;
        else failed++;
      } else failed++;
    }

    setDeleteToast(buildDeleteToast(deleted, blocked, failed, 0, "采集任务"));
    setIsFieldSessionBatchDeleting(false);
    void loadFieldSessions();
    void loadRecordings();
  };

  const loadRecordings = useCallback(async () => {
    setRecordingsLoading(true);
    try {
      setRecordings(await listRecordings());
    } catch {
      setRecordings([]);
    } finally {
      setRecordingsLoading(false);
    }
  }, []);

  const loadFieldSessions = useCallback(async () => {
    setFieldSessionsLoading(true);
    try {
      setFieldSessions(await listFieldSessions());
    } catch {
      setFieldSessions([]);
    } finally {
      setFieldSessionsLoading(false);
    }
  }, []);

  const loadSyncRecordingsList = useCallback(async () => {
    setSyncRecordingsLoading(true);
    try {
      setSyncRecordings(await listSyncRecordings());
    } catch {
      setSyncRecordings([]);
    } finally {
      setSyncRecordingsLoading(false);
    }
  }, []);

  const handleDeleteSyncRecordingSession = async (sessionId: string) => {
    if (!window.confirm("确定要删除该双摄录制记录吗？")) return;
    try {
      await deleteSyncRecording(sessionId);
      await loadSyncRecordingsList();
    } catch (error) {
      alert(error instanceof Error ? error.message : "删除失败，请稍后重试");
    }
  };

  const handleDeleteRecordingAnalysis = async (sessionId: string) => {
    if (!window.confirm("确定删除该录制的所有分析任务及本地产物吗？录制本身会保留。")) return;
    setDeletingRecordingAnalysisIds((current) => new Set(current).add(sessionId));
    setDeleteToast(null);
    try {
      const results = await deleteRecordingAnalysis(sessionId);
      setDeleteToast(buildDeleteToast(
        results.filter((result) => result.status === "deleted").length,
        results.filter((result) => result.status === "blocked").length,
        results.filter((result) => result.status === "failed").length,
        results.filter((result) => result.status === "not_found").length,
        "分析任务",
      ));
    } catch (error) {
      alert(error instanceof Error ? error.message : "删除分析任务失败，请稍后重试");
    } finally {
      setDeletingRecordingAnalysisIds((current) => {
        const next = new Set(current);
        next.delete(sessionId);
        return next;
      });
      void loadJobs();
      void loadSyncRecordingsList();
    }
  };

  const handleMergeSyncRecording = async (sessionId: string) => {
    setMergingSyncRecordingIds((current) => new Set(current).add(sessionId));
    try {
      const updated = await mergeSyncRecording(sessionId);
      setSyncRecordings((current) => current.map((item) => item.session_id === sessionId ? updated : item));
    } catch (error) {
      alert(error instanceof Error ? error.message : "视频合并提交失败，请稍后重试");
      await loadSyncRecordingsList();
    } finally {
      setMergingSyncRecordingIds((current) => {
        const next = new Set(current);
        next.delete(sessionId);
        return next;
      });
    }
  };

  const recordingGroups = groupRecordingsByFieldSession(fieldSessions, recordings);
  const hasActiveRecording = recordings.some((s) => s.status === "recording");
  const hasRunningMerge = syncRecordings.some((item) => item.merge_status === "running");

  useEffect(() => {
    // 预加载 sync recordings（无论当前 tab），用于 upload tab 排除双摄派生任务
    // eslint-disable-next-line react-hooks/set-state-in-effect -- starts external task-list requests.
    void loadSyncRecordingsList();
    if (sourceFilter === "recorded") {
      void loadRecordings();
      void loadFieldSessions();
    }
  }, [sourceFilter, loadRecordings, loadFieldSessions, loadSyncRecordingsList]);

  // 录制列表轮询（有活跃录制时）
  useEffect(() => {
    if (sourceFilter !== "recorded" || !hasActiveRecording || !isDocumentVisible) return;
    const interval = window.setInterval(() => {
      if (recordingsPollInFlightRef.current) return;
      recordingsPollInFlightRef.current = true;
      void loadRecordings().finally(() => { recordingsPollInFlightRef.current = false; });
    }, 3000);
    return () => window.clearInterval(interval);
  }, [sourceFilter, hasActiveRecording, isDocumentVisible, loadRecordings]);

  useEffect(() => {
    if (sourceFilter !== "sync_recording" || !hasRunningMerge || !isDocumentVisible) return;
    const interval = window.setInterval(() => {
      if (syncRecordingsPollInFlightRef.current) return;
      syncRecordingsPollInFlightRef.current = true;
      void loadSyncRecordingsList().finally(() => { syncRecordingsPollInFlightRef.current = false; });
    }, 2500);
    return () => window.clearInterval(interval);
  }, [sourceFilter, hasRunningMerge, isDocumentVisible, loadSyncRecordingsList]);

  useEffect(() => {
    if (sourceFilter !== "sync_recording" || !taskSessionId || syncRecordingsLoading) return;
    const target = document.getElementById(`sync-recording-${taskSessionId}`);
    target?.scrollIntoView?.({ behavior: "smooth", block: "center" });
  }, [sourceFilter, syncRecordingsLoading, taskSessionId, syncRecordings.length]);

  const loadJobs = useCallback(async ({ silent = false }: { silent?: boolean } = {}) => {
    if (!silent) {
      setIsRefreshing(true);
    }
    try {
      const nextJobs = await listAnalysisJobs();
      setJobs(nextJobs);
      setLoadError(null);
    } catch (error) {
      setLoadError(errorToNotice("读取分析任务失败", "无法读取任务列表，请检查后端服务或稍后重试。", error));
      setJobs([]);
    } finally {
      if (!silent) {
        setIsRefreshing(false);
      }
    }
  }, []);

  useEffect(() => {
    let alive = true;
    let timer: number | undefined;

    const tick = async () => {
      if (!alive || !isDocumentVisible) {
        return;
      }
      try {
        const nextJobs = await listAnalysisJobs();
        if (!alive) {
          return;
        }
        setJobs(nextJobs);
        setLoadError(null);
        if (isDocumentVisible && nextJobs.some(isActiveAnalysisJob)) {
          timer = window.setTimeout(tick, 2200);
        }
      } catch (error) {
        if (!alive) {
          return;
        }
        setLoadError(errorToNotice("读取分析任务失败", "无法读取任务列表，请检查后端服务或稍后重试。", error));
        // 刻意**不**清空 jobs：一次网络抖动（后端重启、笔记本休眠、wifi 短暂断开、
        // 单次 502）不应让页面从"有 N 个任务"跳到空态——用户会误以为任务被删了。
        // 同时必须继续排程：此前此分支既不重排定时器也不清空之外的任何恢复动作，
        // 使一次失败后该页面永不再自动刷新，活跃任务的进度条永久冻结
        // （只能手动点「刷新任务」）。对照 AnalysisJobPage.tsx 的 catch 里有
        // scheduleLoad(3000)，此处属遗漏而非有意设计。
        if (isDocumentVisible) timer = window.setTimeout(tick, 3000);
      }
    };

    if (isDocumentVisible) tick();

    return () => {
      alive = false;
      if (timer) {
        window.clearTimeout(timer);
      }
    };
  }, [isDocumentVisible]);

  const visibleJobs = jobs ?? [];
  /** 双摄派生任务与上传任务使用同一归属解析，避免展示范围漂移。 */
  const { recordingDerivedJobs, uploadJobs, otherJobs } = useMemo(
    () => splitAnalysisJobsBySyncRecordings(visibleJobs, syncRecordings),
    [visibleJobs, syncRecordings],
  );
  const generalJobs = useMemo(() => [...uploadJobs, ...otherJobs], [uploadJobs, otherJobs]);
  /** 按当前排序配置渲染的一般任务列表（排序不改变统计与批量删除的可见集） */
  const sortedUploadJobs = useMemo(
    () => sortAnalysisJobs(generalJobs, sortKey, sortDir),
    [generalJobs, sortKey, sortDir],
  );
  /** 失败/取消的终端任务：一键清除的目标 */
  const terminalJobs = useMemo(
    () => generalJobs.filter(isTerminalAnalysisJob),
    [generalJobs],
  );
  const terminalJobIds = terminalJobs.map((job) => job.id);
  const activeCount = visibleJobs.filter(isActiveAnalysisJob).length;
  const completedCount = visibleJobs.filter((job) => job.status === "completed").length;
  const failedCount = visibleJobs.filter((job) => job.status === "failed").length;
  const canceledCount = visibleJobs.filter((job) => job.status === "canceled").length;
  const interruptedCount = visibleJobs.filter((job) => job.status === "interrupted").length;
  const eligibleJobs = visibleJobs.filter((job) => !isActiveAnalysisJob(job));
  const eligibleJobIds = eligibleJobs.map((job) => job.id);
  const eligibleJobKey = eligibleJobIds.join("|");
  const selectedJobIdSet = useMemo(() => new Set(selectedJobIds), [selectedJobIds]);
  const eligibleJobIdSet = useMemo(() => new Set(eligibleJobIds), [eligibleJobIds]);
  const selectedEligibleIds = selectedJobIds.filter((jobId) => eligibleJobIdSet.has(jobId));
  const isDeleting = deletingJobIds.length > 0;

  /** 上传 tab 内可删除任务：「按类型选择」只作用于这些可见任务 */
  const uploadEligibleJobs = useMemo(
    () => generalJobs.filter((job) => !isActiveAnalysisJob(job)),
    [generalJobs],
  );
  /** 「按类型选择」弹层的三个分析模式行：可删任务计数 + 勾选三态 */
  const modeRows = useMemo(
    () =>
      ANALYSIS_MODES.map((mode) => {
        const eligibleIds = uploadEligibleJobs.filter((job) => job.analysisMode === mode).map((job) => job.id);
        return {
          mode,
          eligibleCount: eligibleIds.length,
          state: modeSelectionState(eligibleIds, selectedJobIds),
        };
      }),
    [uploadEligibleJobs, selectedJobIds],
  );

  /** 按「类型筛选」过滤后的一般任务列表（默认全部） */
  const filteredUploadJobs = useMemo(
    () => (modeFilter === "all" ? sortedUploadJobs : sortedUploadJobs.filter((job) => job.analysisMode === modeFilter)),
    [sortedUploadJobs, modeFilter],
  );
  /** 当前筛选下可见的可删除任务：全选与已选计数按此范围计算 */
  const visibleEligibleIds = useMemo(
    () => filteredUploadJobs.filter((job) => !isActiveAnalysisJob(job)).map((job) => job.id),
    [filteredUploadJobs],
  );
  const visibleEligibleIdSet = useMemo(() => new Set(visibleEligibleIds), [visibleEligibleIds]);
  const selectedVisibleIds = selectedJobIds.filter((jobId) => visibleEligibleIdSet.has(jobId));
  const allVisibleSelected = visibleEligibleIds.length > 0 && visibleEligibleIds.every((jobId) => selectedJobIdSet.has(jobId));

  useEffect(() => {
    // Keep selections valid after the server-side job list changes.
    const eligibleIds = new Set(eligibleJobIds);
    // eslint-disable-next-line react-hooks/set-state-in-effect -- removes deleted/ineligible selections.
    setSelectedJobIds((current) => current.filter((jobId) => eligibleIds.has(jobId)));
  }, [eligibleJobKey]);

  const buildDeleteToast = (
    deleted: number,
    blocked: number,
    failed: number,
    missing: number,
    unit: string,
  ): DeleteToastData => {
    const parts: string[] = [];
    if (blocked) parts.push(`受保护 ${blocked}`);
    if (missing) parts.push(`未找到 ${missing}`);
    if (failed) parts.push(`失败 ${failed}`);
    if (parts.length === 0) {
      return { kind: "success", message: `已删除 ${deleted} 个${unit}` };
    }
    return {
      kind: "attention",
      message: `已删除 ${deleted} 个${unit}，${parts.length} 个未删除（${parts.join(" · ")}）`,
    };
  };

  const summarizeDeleteResults = (results: Awaited<ReturnType<typeof deleteAnalysisJobs>>) => {
    const deleted = results.filter((result) => result.status === "deleted").length;
    const blocked = results.filter((result) => result.status === "blocked").length;
    const missing = results.filter((result) => result.status === "not_found").length;
    const failed = results.filter((result) => result.status === "failed").length;
    setDeleteToast(buildDeleteToast(deleted, blocked, failed, missing, "任务"));
  };

  const toggleSelection = (jobId: string) => {
    setDeleteToast(null);
    setSelectedJobIds((current) => (
      current.includes(jobId) ? current.filter((item) => item !== jobId) : [...current, jobId]
    ));
  };

  const toggleSelectAll = () => {
    setDeleteToast(null);
    setSelectedJobIds(allVisibleSelected ? [] : visibleEligibleIds);
  };

  /** 按类型筛选：选择某模式即过滤列表；点击当前激活项回到「全部」 */
  const handleSelectModeFilter = (mode: AnalysisModeFilter) => {
    updateModeFilter(modeFilter === mode ? "all" : mode);
  };

  /** 按类型选择：勾选 = 加入该类全部可删任务，取消 = 同步移除（复用同一选择集） */
  const handleToggleMode = (mode: AnalysisModeValue, check: boolean) => {
    setDeleteToast(null);
    const eligibleIds = uploadEligibleJobs.filter((job) => job.analysisMode === mode).map((job) => job.id);
    setSelectedJobIds((current) => applyModeSelection(current, eligibleIds, check));
  };

  /** 来源 tab 切换：同时收起「按类型选择」弹层 */
  const switchSourceFilter = (filter: "upload" | "recorded" | "sync_recording") => {
    setModeSelectOpen(false);
    setSourceFilter(filter);
    const nextContext = {
      source: filter,
      sessionId: filter === "sync_recording" ? taskSessionId : undefined,
    } as const;
    setTaskSessionId(nextContext.sessionId);
    onNavigate(taskListPath(nextContext), { replace: true });
  };

  useEffect(() => {
    const nextSource = routeTaskSource ?? "upload";
    // eslint-disable-next-line react-hooks/set-state-in-effect -- follows browser history changes.
    setSourceFilter(nextSource);
    setTaskSessionId(routeTaskSessionId);
  }, [routeTaskSessionId, routeTaskSource]);

  const handleSingleDelete = async (job: AnalysisJobSummary) => {
    if (isActiveAnalysisJob(job) || isDeleting) {
      return;
    }
    const confirmed = window.confirm(`确定删除「${job.metadata.matchTitle}」吗？后端会同步删除该任务的本地产物，无法恢复。`);
    if (!confirmed) {
      return;
    }
    setDeletingJobIds([job.id]);
    setDeleteToast(null);
    try {
      const result = await deleteAnalysisJob(job.id);
      summarizeDeleteResults([result]);
      setSelectedJobIds((current) => current.filter((jobId) => jobId !== job.id));
      await loadJobs({ silent: true });
    } catch {
      setDeleteToast({ kind: "attention", message: "删除任务失败，没有删除任何任务，请检查后端服务后重试" });
    } finally {
      setDeletingJobIds([]);
    }
  };

  const handleCancelJob = async (job: AnalysisJobSummary) => {
    if (!isCancelableAnalysisJob(job) || cancelingJobIds.includes(job.id)) {
      return;
    }
    const confirmed = window.confirm(`确定取消「${job.metadata.matchTitle}」吗？运行中的任务会在安全检查点停止。`);
    if (!confirmed) {
      return;
    }
    setCancelingJobIds((current) => [...current, job.id]);
    setDeleteToast(null);
    try {
      const nextJob = await cancelAnalysisJob(job.id);
      setJobs((current) => current?.map((item) => (item.id === nextJob.id ? nextJob : item)) ?? [nextJob]);
      rememberAnalysisJob(nextJob);
      setDeleteToast({
        kind: "success",
        message:
          nextJob.status === "canceled"
            ? "任务已取消，生成的临时产物已由后端清理"
            : "已请求取消任务，运行中的分析会在安全检查点停止",
      });
      await loadJobs({ silent: true });
    } catch {
      setDeleteToast({ kind: "attention", message: "取消任务失败，无法取消该分析任务，请刷新后重试" });
    } finally {
      setCancelingJobIds((current) => current.filter((jobId) => jobId !== job.id));
    }
  };

  const handleBatchDelete = async () => {
    if (!selectedEligibleIds.length || isDeleting) {
      return;
    }
    const confirmed = window.confirm(`确定批量删除 ${selectedEligibleIds.length} 个历史分析任务吗？本地任务产物会被同步删除，无法恢复。`);
    if (!confirmed) {
      return;
    }
    setDeletingJobIds(selectedEligibleIds);
    setDeleteToast(null);
    try {
      const results = await deleteAnalysisJobs(selectedEligibleIds);
      summarizeDeleteResults(results);
      const deletedIds = results.filter((result) => result.status === "deleted" || result.status === "not_found").map((result) => result.job_id);
      setSelectedJobIds((current) => current.filter((jobId) => !deletedIds.includes(jobId)));
      await loadJobs({ silent: true });
    } catch {
      setDeleteToast({ kind: "attention", message: "批量删除失败，没有删除任何任务，请检查后端服务后重试" });
    } finally {
      setDeletingJobIds([]);
    }
  };

  const handleSortChange = (event: React.ChangeEvent<HTMLSelectElement>) => {
    const [key, dir] = event.target.value.split(":") as [AnalysisSortKey, AnalysisSortDir];
    setSortKey(key);
    setSortDir(dir);
  };

  const handleClearTerminal = async () => {
    if (!terminalJobIds.length || isDeleting) {
      return;
    }
    const confirmed = window.confirm(
      `确定清除全部 ${terminalJobIds.length} 个失败/取消任务吗？本地任务产物会被同步删除，无法恢复。`,
    );
    if (!confirmed) {
      return;
    }
    setDeletingJobIds(terminalJobIds);
    setDeleteToast(null);
    try {
      const results = await deleteAnalysisJobs(terminalJobIds);
      summarizeDeleteResults(results);
      const deletedIds = results.filter((result) => result.status === "deleted" || result.status === "not_found").map((result) => result.job_id);
      setSelectedJobIds((current) => current.filter((jobId) => !deletedIds.includes(jobId)));
      await loadJobs({ silent: true });
    } catch {
      setDeleteToast({ kind: "attention", message: "清除失败/取消任务失败，没有删除任何任务，请检查后端服务后重试" });
    } finally {
      setDeletingJobIds([]);
    }
  };

  return (
    <PageFrame>
      <section className="grid gap-6 lg:grid-cols-[1fr_0.38fr] lg:items-stretch">
        <div className="sport-card p-6 sm:p-8">
          <p className="inline-flex items-center gap-2 text-sm font-bold uppercase tracking-[0.18em] text-[var(--ui-brand-deep)]">
            <Camera size={16} aria-hidden="true" />
            视频分析
          </p>
          <h1 className="mt-3 text-4xl font-black text-[var(--ui-ink)] sm:text-5xl">分析任务管理</h1>
          <p className="mt-4 max-w-3xl text-base leading-7 text-slate-600">
            这里汇总从上传到完成的所有视觉分析任务。任务由后端队列和 worker 执行，阶段耗时、错误码和结果产物会被保留，方便产品调试和科研复现。
          </p>
          <div className="mt-6 flex flex-wrap gap-3">
            <button className="green-button px-4 py-2.5" onClick={() => onNavigate("/analysis/new")} type="button">
              <Upload size={16} aria-hidden="true" />
              上传比赛
            </button>
            <button className="quiet-button px-4 py-2.5" onClick={() => loadJobs()} disabled={isRefreshing} type="button">
              <RefreshCw size={16} aria-hidden="true" />
              {isRefreshing ? "刷新中" : "刷新任务"}
            </button>
            <button className="quiet-button px-4 py-2.5" onClick={() => onNavigate("/vision")} type="button">
              查看演示
            </button>
          </div>
        </div>
        <div className="grid gap-3 rounded-3xl border border-[var(--ui-border)] bg-[var(--ui-surface)]/75 p-5 shadow-sm">
          {(sourceFilter === "upload"
            ? [
              ["全部任务", generalJobs.length],
              ["分析中", activeCount],
              ["已完成", completedCount],
              ["失败", failedCount],
              ["已取消", canceledCount],
              ["任务失联", interruptedCount],
            ]
            : sourceFilter === "sync_recording"
              ? [
                ["全部双摄", syncRecordings.length],
                ["录制中", syncRecordings.filter((s) => s.status === "recording").length],
                ["已完成", syncRecordings.filter((s) => s.status === "completed").length],
                ["可预览", syncRecordings.filter((s) => canUseSyncVideos(s)).length],
                ["失败/取消", syncRecordings.filter((s) => s.status === "failed" || s.status === "canceled").length],
              ]
              : [
                ["全部录制", recordings.length],
                ["录制中", recordings.filter((s) => s.status === "recording").length],
                ["已完成", recordings.filter((s) => s.status === "completed").length],
                ["失败/取消", recordings.filter((s) => s.status === "failed" || s.status === "canceled").length],
              ]
          ).map(([label, value]) => (
                <div className="flex items-center justify-between rounded-2xl bg-[var(--ui-surface-soft)] px-4 py-3" key={label}>
                  <span className="text-sm font-bold text-slate-500">{label}</span>
                  <strong className="text-2xl font-black text-[var(--ui-ink)]">{value}</strong>
                </div>
              ))}
        </div>
      </section>

      {loadError ? (
        <div className="mt-6">
          <DiagnosticNoticeCard notice={loadError} />
        </div>
      ) : null}

      {/* 来源切换 Tab */}
      <div className="mt-6 flex gap-2">
        <button
          className={`px-5 py-2.5 rounded-full text-sm font-bold transition ${
            sourceFilter === "upload" ? "bg-[var(--ui-ink-solid)] text-white" : "bg-[var(--ui-surface-tint)] text-slate-600 hover:bg-[var(--ui-surface-lime-soft)]"
          }`}
          onClick={() => switchSourceFilter("upload")}
          type="button"
        >
          <Upload size={14} className="inline mr-1.5" />
          一般分析任务
        </button>
        <button
          className={`px-5 py-2.5 rounded-full text-sm font-bold transition ${
            sourceFilter === "recorded" ? "bg-[var(--ui-ink-solid)] text-white" : "bg-[var(--ui-surface-tint)] text-slate-600 hover:bg-[var(--ui-surface-lime-soft)]"
          }`}
          onClick={() => switchSourceFilter("recorded")}
          type="button"
        >
          <Camera size={14} className="inline mr-1.5" />
          录制视频任务
        </button>
        <button
          className={`px-5 py-2.5 rounded-full text-sm font-bold transition ${
            sourceFilter === "sync_recording" ? "bg-[var(--ui-ink-solid)] text-white" : "bg-[var(--ui-surface-tint)] text-slate-600 hover:bg-[var(--ui-surface-lime-soft)]"
          }`}
          onClick={() => switchSourceFilter("sync_recording")}
          type="button"
        >
          <Camera size={14} className="inline mr-1.5" />
          双摄录制
        </button>
      </div>

      {/* 一般分析任务列表 */}
      {sourceFilter === "upload" && (
        <>
          {jobs === null ? (
            <section className="mt-6 sport-card p-8 text-center">
              <p className="text-sm font-bold text-[var(--ui-brand-deep)]">正在读取任务列表</p>
              <p className="mt-2 text-sm text-slate-500">正在连接后端并同步历史分析任务。</p>
            </section>
          ) : generalJobs.length === 0 ? (
            <section className="mt-6 sport-card p-8 text-center">
              <p className="text-sm font-bold uppercase tracking-[0.18em] text-[var(--ui-brand-deep)]">暂无分析任务</p>
              <h2 className="mt-3 text-3xl font-black text-[var(--ui-ink)]">先上传一场比赛</h2>
              <p className="mx-auto mt-3 max-w-2xl text-sm leading-6 text-slate-600">
                上传视频并完成四角标定后，任务会出现在这里，状态会从排队、分析中更新到分析完成。
                {recordingDerivedJobs.length > 0 && (
                  <><br />通过录制创建的分析任务可在「双摄录制」tab 里查看。</>
                )}
              </p>
              <button className="green-button mx-auto mt-5" onClick={() => onNavigate("/analysis/new")} type="button">上传比赛</button>
            </section>
          ) : (
            <section className="mt-6 grid gap-4">
              <div className="flex flex-col gap-3 rounded-3xl border border-[var(--ui-border)] bg-[var(--ui-surface)]/75 p-4 shadow-sm sm:flex-row sm:items-center sm:justify-between">
                <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
                  <label className="inline-flex items-center gap-3 text-sm font-bold text-[var(--ui-ink)]">
                    <input checked={allVisibleSelected} className="size-4 accent-[var(--ui-brand)]" disabled={!visibleEligibleIds.length || isDeleting} onChange={toggleSelectAll} type="checkbox" />
                    已选 {selectedVisibleIds.length} / {visibleEligibleIds.length} 个可删除历史任务
                  </label>
                  <div className="relative">
                    <button
                      aria-expanded={modeSelectOpen}
                      aria-haspopup="menu"
                      className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-sm font-semibold outline-none transition focus:border-[var(--ui-brand)]/70 focus:ring-2 focus:ring-[var(--ui-brand)]/20 ${
                        modeFilter !== "all"
                          ? "border-[var(--ui-ink-solid)] bg-[var(--ui-ink-solid)] text-white hover:bg-[var(--ui-brand-solid-deep)]"
                          : "border-[var(--ui-border-soft)] bg-[var(--ui-surface)] text-[var(--ui-text-deep)] hover:bg-[var(--ui-surface-soft)]"
                      }`}
                      disabled={!modeRows.some((row) => row.eligibleCount > 0) || isDeleting}
                      onClick={() => setModeSelectOpen((open) => !open)}
                      type="button"
                    >
                      <ListFilter
                        aria-hidden="true"
                        className={modeFilter !== "all" ? "text-white/80" : "text-slate-500"}
                        size={15}
                      />
                      按类型选择{modeFilter !== "all" && (
                        <span className="font-bold">· {analysisModeLabel(modeFilter)}</span>
                      )}
                    </button>
                    <AnalysisModeSelectPopover
                      modeFilter={modeFilter}
                      onClose={() => setModeSelectOpen(false)}
                      onSelectModeFilter={handleSelectModeFilter}
                      onToggleMode={handleToggleMode}
                      open={modeSelectOpen}
                      rows={modeRows}
                    />
                  </div>
                  <label className="inline-flex items-center gap-2 text-sm font-semibold text-[var(--ui-text-deep)]">
                    <ArrowDownUp size={16} className="text-slate-500" aria-hidden="true" />
                    排序
                    <select
                      aria-label="任务排序"
                      className="rounded-lg border border-[var(--ui-border-soft)] bg-[var(--ui-surface)] px-2.5 py-1.5 text-sm font-semibold text-[var(--ui-text-deep)] outline-none transition focus:border-[var(--ui-brand)]/70 focus:ring-2 focus:ring-[var(--ui-brand)]/20"
                      onChange={handleSortChange}
                      value={`${sortKey}:${sortDir}`}
                    >
                      <option value="updatedAt:desc">更新时间 新→旧</option>
                      <option value="createdAt:desc">创建时间 新→旧</option>
                      <option value="createdAt:asc">创建时间 旧→新</option>
                      <option value="updatedAt:asc">更新时间 旧→新</option>
                    </select>
                  </label>
                </div>
                <div className="flex flex-wrap gap-2">
                  <button className="quiet-button px-4 py-2.5" disabled={!selectedEligibleIds.length || isDeleting} onClick={() => setSelectedJobIds([])} type="button">清空选择</button>
                  <button className="green-button px-4 py-2.5" disabled={!selectedEligibleIds.length || isDeleting} onClick={handleBatchDelete} type="button">
                    <Trash2 size={16} aria-hidden="true" />{isDeleting ? "删除中" : "批量删除"}
                  </button>
                  <button className="danger-button px-4 py-2.5" disabled={!terminalJobIds.length || isDeleting} onClick={handleClearTerminal} type="button">
                    <Trash2 size={16} aria-hidden="true" />{isDeleting ? "清除中" : `清除失败/取消${terminalJobIds.length ? ` (${terminalJobIds.length})` : ""}`}
                  </button>
                </div>
              </div>
              {filteredUploadJobs.map((job) => (
                <AnalysisTaskCard
                  canceling={cancelingJobIds.includes(job.id)}
                  deleting={deletingJobIds.includes(job.id)}
                  job={job}
                  key={job.id}
                  onCancel={handleCancelJob}
                  onDelete={handleSingleDelete}
                  onNavigate={onNavigate}
                  onToggleSelected={toggleSelection}
                  recent={recentJob?.id === job.id}
                  selectable={!isActiveAnalysisJob(job)}
                  selected={selectedJobIds.includes(job.id)}
                />
              ))}
            </section>
          )}
        </>
      )}

      {/* 录制视频任务列表（按采集任务分组） */}
      {sourceFilter === "recorded" && (
        <>
          {recordingsLoading || fieldSessionsLoading ? (
            <section className="mt-6 sport-card p-8 text-center">
              <p className="text-sm font-bold text-[var(--ui-brand-deep)]">正在读取录制列表</p>
            </section>
          ) : fieldSessions.length === 0 && recordings.length === 0 ? (
            <section className="mt-6 sport-card p-8 text-center">
              <p className="text-sm font-bold uppercase tracking-[0.18em] text-[var(--ui-brand-deep)]">暂无录制视频</p>
              <h2 className="mt-3 text-3xl font-black text-[var(--ui-ink)]">先去球场采集录制</h2>
              <p className="mx-auto mt-3 max-w-2xl text-sm leading-6 text-slate-600">
                在球场采集页面注册摄像头并录制比赛后，所有录制记录会在这里统一管理。
              </p>
              <button className="green-button mx-auto mt-5" onClick={() => onNavigate("/camera")} type="button">前往球场采集</button>
            </section>
          ) : (
            <section className="mt-6 grid gap-4">
              {/* 批量删除工具栏 */}
              <div className="flex flex-col gap-3 rounded-3xl border border-[var(--ui-border)] bg-[var(--ui-surface)]/75 p-4 shadow-sm sm:flex-row sm:items-center sm:justify-between">
                <label className="inline-flex items-center gap-3 text-sm font-bold text-[var(--ui-ink)]">
                  <input
                    checked={recordings.filter(r => r.status !== "recording").length > 0
                      && recordings.filter(r => r.status !== "recording").every(r => selectedRecordingIds.has(r.session_id))}
                    className="size-4 accent-[var(--ui-brand)]"
                    disabled={!recordings.some(r => r.status !== "recording") || isBatchDeleting}
                    onChange={handleSelectAllRecordings}
                    type="checkbox"
                  />
                  已选 {selectedRecordingIds.size} / {recordings.filter(r => r.status !== "recording").length} 个可删除录制
                </label>
                <div className="flex flex-wrap gap-2">
                  <button
                    className="quiet-button px-4 py-2.5"
                    disabled={!selectedRecordingIds.size || isBatchDeleting}
                    onClick={() => setSelectedRecordingIds(new Set())}
                    type="button"
                  >
                    清空选择
                  </button>
                  <button
                    className="green-button px-4 py-2.5"
                    disabled={!selectedRecordingIds.size || isBatchDeleting}
                    onClick={handleBatchDeleteRecordings}
                    type="button"
                  >
                    <Trash2 size={16} aria-hidden="true" />
                    {isBatchDeleting ? "删除中" : "批量删除"}
                  </button>
                </div>
              </div>

              {/* 采集任务操作工具栏 */}
              <div className="flex flex-col gap-3 rounded-3xl border border-[var(--ui-border)] bg-[var(--ui-surface)]/75 p-4 shadow-sm sm:flex-row sm:items-center sm:justify-between">
                <div className="flex items-center gap-3 text-sm font-bold text-[var(--ui-ink)]">
                  <input
                    checked={fieldSessions.length > 0 && fieldSessions.every(fs => selectedFieldSessionIds.has(fs.id))}
                    className="size-4 accent-[var(--ui-brand)]"
                    disabled={!fieldSessions.length || isFieldSessionBatchDeleting}
                    onChange={() => {
                      if (fieldSessions.every(fs => selectedFieldSessionIds.has(fs.id))) {
                        setSelectedFieldSessionIds(new Set());
                      } else {
                        setSelectedFieldSessionIds(new Set(fieldSessions.map(fs => fs.id)));
                      }
                    }}
                    type="checkbox"
                  />
                  已选 {selectedFieldSessionIds.size} / {fieldSessions.length} 个采集任务
                </div>
                <div className="flex flex-wrap gap-2">
                  <button
                    className="quiet-button px-4 py-2.5"
                    disabled={!selectedFieldSessionIds.size || isFieldSessionBatchDeleting}
                    onClick={() => setSelectedFieldSessionIds(new Set())}
                    type="button"
                  >
                    清空选择
                  </button>
                  <button
                    className="green-button px-4 py-2.5"
                    disabled={!selectedFieldSessionIds.size || isFieldSessionBatchDeleting}
                    onClick={handleBatchDeleteFieldSessions}
                    type="button"
                  >
                    <Trash2 size={16} aria-hidden="true" />
                    {isFieldSessionBatchDeleting ? "删除中" : "批量删除采集任务"}
                  </button>
                  <button
                    className="quiet-button px-4 py-2.5"
                    disabled={isFieldSessionBatchDeleting}
                    onClick={handleCleanEmptyFieldSessions}
                    type="button"
                  >
                    <Trash2 size={16} aria-hidden="true" />
                    清理空采集任务
                  </button>
                </div>
              </div>

              {recordingGroups.map((group) => (
                <FieldSessionGroupCard
                  key={group.fieldSession?.id ?? "uncategorized"}
                  fieldSession={group.fieldSession}
                  recordings={group.recordings}
                  jobs={visibleJobs}
                  onNavigate={onNavigate}
                  onRefresh={() => { void loadRecordings(); void loadFieldSessions(); }}
                  onPlay={handlePlaySession}
                  onDeleteFieldSession={handleDeleteFieldSession}
                  selectedRecordingIds={selectedRecordingIds}
                  onToggleSelectRecording={handleToggleSelectRecording}
                  selectedFieldSession={group.fieldSession ? selectedFieldSessionIds.has(group.fieldSession.id) : false}
                  onToggleSelectFieldSession={group.fieldSession ? () => handleToggleSelectFieldSession(group.fieldSession!.id) : undefined}
                />
              ))}
            </section>
          )}
        </>
      )}

      {/* 双摄录制任务列表 */}
      {sourceFilter === "sync_recording" && (
        <>
          {syncRecordingsLoading ? (
            <section className="mt-8 text-center py-12 rounded-2xl bg-[var(--ui-surface-tint)]/60">
              <RefreshCw size={20} className="mx-auto mb-3 text-slate-300 animate-spin" />
              <p className="text-sm text-slate-400">正在读取双摄录制列表</p>
            </section>
          ) : syncRecordings.length === 0 ? (
            <section className="mt-8 text-center py-12 rounded-2xl border border-dashed border-[var(--ui-border)]">
              <Camera size={28} className="mx-auto mb-3 text-slate-300" />
              <p className="text-sm font-bold text-slate-500 mb-1">暂无双摄录制记录</p>
              <p className="text-xs text-slate-400 mb-4">前往采集控制台开始双摄同步录制</p>
              <button
                className="green-button inline-flex items-center gap-2 px-4 py-2 text-sm"
                onClick={() => onNavigate("/capture" as AppPath)}
                type="button"
              >
                进入采集
              </button>
            </section>
          ) : (
            <section className="mt-6 grid gap-4">
              {syncRecordings.map((sr) => (
                <div
                  className={taskSessionId === sr.session_id ? "scroll-mt-6 rounded-2xl ring-2 ring-[var(--ui-brand)]/35 ring-offset-2" : undefined}
                  id={`sync-recording-${sr.session_id}`}
                  key={sr.session_id}
                >
                  <SyncRecordingTaskCard
                    session={sr}
                    onDelete={handleDeleteSyncRecordingSession}
                    onDeleteAnalysis={handleDeleteRecordingAnalysis}
                    deletingAnalysis={deletingRecordingAnalysisIds.has(sr.session_id)}
                    onDeleteJob={handleSingleDelete}
                    onCancelJob={handleCancelJob}
                    deletingJobIds={deletingJobIds}
                    cancelingJobIds={cancelingJobIds}
                    onNavigate={onNavigate}
                    onPlay={handlePlaySyncSession}
                    onMerge={handleMergeSyncRecording}
                    merging={mergingSyncRecordingIds.has(sr.session_id)}
                    analysisJobs={recordingDerivedJobs}
                  />
                </div>
              ))}
            </section>
          )}
        </>
      )}

      {/* 内联播放器（录制视频 Tab） */}
      {sourceFilter === "recorded" && playingSession && (
        <Modal isOpen onClose={handleClosePlayer} title={`录播回放 · ${playingSession.session_id}`} size="lg">
          <p className="mb-3 text-xs text-slate-400">{playingSession.camera_id} · {playingSession.court_name}{playingSession.duration_sec ? ` · ${playingSession.duration_sec.toFixed(0)}秒` : ""}</p>
          {playbackError ? (
            <div className="rounded-xl border border-[var(--ui-danger-strong)]/25 bg-[var(--ui-danger-solid)]/8 p-8 text-center">
              <p className="text-sm font-semibold text-[var(--ui-danger)] mb-2">视频播放失败</p>
              <button className="mt-3 quiet-button px-4 py-1.5 text-xs" onClick={() => setPlaybackError(false)} type="button">重试</button>
            </div>
          ) : (
            <video key={playingSession.session_id} className="w-full rounded-xl bg-black" controls autoPlay src={getVideoStreamUrl(playingSession.video_id)} onError={() => setPlaybackError(true)} />
          )}
        </Modal>
      )}

      {sourceFilter === "sync_recording" && playingSyncSession && (
        <Modal isOpen onClose={handleCloseSyncPlayer} title={`双摄回放 · ${playingSyncSession.session_id}`} size="xl">
          <div className="mb-3 flex flex-wrap gap-3 text-xs text-slate-400">
            <span>{playingSyncSession.court_name || "未命名球场"}</span>
            {playingSyncSession.duration_sec ? <span>{playingSyncSession.duration_sec.toFixed(0)}秒</span> : null}
            <span>{playingSyncSession.segments?.length ?? 0} 个同步分段</span>
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            {(["cam_1", "cam_2"] as const).map((role) => {
              const slot = playingSyncSession.camera_slots?.[role];
              const videoId = playingSyncSession.registered_video_ids?.[role] ?? (role === "cam_1" ? playingSyncSession.default_analysis_video_id : undefined);
              const hasError = syncPlaybackErrors[role];
              return (
                <section className="rounded-xl border border-[var(--ui-border)] bg-[var(--ui-surface-paper)] p-3" key={role}>
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <h3 className="text-sm font-black text-[var(--ui-ink)]">{role === "cam_1" ? "底线机位 A" : "底线机位 B"}</h3>
                    <span className="truncate text-xs font-bold text-slate-500">{slot?.camera_id ?? "未记录摄像头"}</span>
                  </div>
                  {videoId && !hasError ? (
                    <video
                      className="aspect-video w-full rounded-lg bg-black object-contain"
                      controls
                      src={getVideoStreamUrl(videoId)}
                      onError={() => setSyncPlaybackErrors((current) => ({ ...current, [role]: true }))}
                    />
                  ) : (
                    <div className="flex aspect-video items-center justify-center rounded-lg bg-[var(--ui-ink-alt)] px-4 text-center text-sm font-semibold text-white/60">
                      {hasError ? "视频播放失败" : "该机位还没有注册成可预览视频"}
                    </div>
                  )}
                </section>
              );
            })}
          </div>
        </Modal>
      )}

      {deleteToast && (
        <DeleteToast toast={deleteToast} onClose={() => setDeleteToast(null)} />
      )}
    </PageFrame>
  );
}

export function AnalysisTaskCard({
  job,
  canceling = false,
  deleting = false,
  onCancel,
  onDelete,
  onNavigate,
  onToggleSelected,
  recent,
  selectable = false,
  selected = false,
}: {
  canceling?: boolean;
  deleting?: boolean;
  job: AnalysisJobSummary;
  onCancel: (job: AnalysisJobSummary) => void;
  onDelete: (job: AnalysisJobSummary) => void;
  onNavigate: NavigateFn;
  onToggleSelected: (jobId: string) => void;
  recent?: boolean;
  selectable?: boolean;
  selected?: boolean;
}) {
  const status = analysisStatusMeta(job.status);
  const currentStage = job.stages.find((stage) => stage.id === job.stage) ?? job.stages.find((stage) => stage.status === "active");
  const ref = resolveLibraryRefFromAnalysisJob(job);
  const updatedAt = formatDateTime(job.updatedAt || job.createdAt);
  const canCancel = isCancelableAnalysisJob(job);
  const isInterrupted = job.status === "interrupted";

  return (
    <article className={`sport-card p-5 sm:p-6 ${recent ? "border-[var(--ui-brand)]/50" : ""}`}>
      <div className="grid gap-5 lg:grid-cols-[1fr_0.38fr] lg:items-center">
        <div>
          <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div className="flex flex-wrap items-center gap-2">
              <span className={`rounded-full px-3 py-1 text-xs font-black ${status.className}`}>{status.label}</span>
              <span className="rounded-full border border-[var(--ui-border)] bg-[var(--ui-surface)]/80 px-3 py-1 text-xs font-bold text-slate-500">
                {analysisModeLabel(job.analysisMode)}
              </span>
              {job.analysisEngine === "modular_v1" ? (
                <span className="text-xs font-bold">模块分析 · {job.nodeRuns?.map((node) => node.capability_id).join(" / ")}</span>
              ) : job.enableModelInference !== undefined || job.enablePoseInference !== undefined ? (
                <span className="rounded-full border border-[var(--ui-border)] bg-[var(--ui-surface)]/80 px-3 py-1 text-xs font-bold text-slate-500">
                  检测{job.enableModelInference ? "开" : "关"} · 姿态{job.enablePoseInference ? "开" : "关"}
                </span>
              ) : null}
              {recent ? (
                <span className="rounded-full border border-[var(--ui-brand)]/30 bg-[var(--ui-brand-solid)]/12 px-3 py-1 text-xs font-black text-[var(--ui-brand-deep)]">
                  最近任务
                </span>
              ) : null}
            </div>
            {selectable ? (
              <label className="inline-flex items-center gap-2 text-xs font-black text-slate-500">
                <input
                  checked={selected}
                  className="size-4 accent-[var(--ui-brand)]"
                  disabled={deleting}
                  onChange={() => onToggleSelected(job.id)}
                  type="checkbox"
                />
                选择
              </label>
            ) : null}
          </div>
          <h2 className="mt-4 text-2xl font-black text-[var(--ui-ink)]">{job.metadata.matchTitle}</h2>
          <p className="mt-2 text-sm leading-6 text-slate-600">
            {job.metadata.fileName} · {job.metadata.venue} · {job.metadata.athleteLabel}
          </p>
          {ref && ref.kind !== "upload" ? (
            <div className="mt-3 inline-flex flex-wrap items-center gap-2 rounded-2xl border border-[var(--ui-brand-deep)]/20 bg-[var(--ui-surface-mint-soft)] px-3 py-1.5 text-xs">
              <span className="inline-flex items-center gap-1 font-black text-[var(--ui-brand-deep)]">
                <Video size={12} aria-hidden="true" />
                来源录制
              </span>
              {job.cameraSlot ? (
                <span className="rounded-full bg-[var(--ui-surface)]/80 px-2 py-0.5 font-bold text-[var(--ui-ink)]">
                  {job.cameraSlot === "cam_1" ? "底线 A 机位" : "底线 B 机位"}
                </span>
              ) : null}
              <button
                className="ml-1 inline-flex items-center gap-0.5 font-bold text-[var(--ui-brand-deep)] underline-offset-2 hover:underline"
                onClick={() => onNavigate(`/library/${ref.kind}/${encodeURIComponent(ref.sourceId)}` as AppPath)}
                type="button"
              >
                <ArrowRight size={12} aria-hidden="true" />
                返回录制
              </button>
            </div>
          ) : <span className="text-xs">{job.sourceStatus === "upload" ? "普通上传" : job.sourceStatus === "verified_recording" ? "已核实录制" : "来源未知"}</span>}
          <div className="mt-4 grid gap-2 text-sm sm:grid-cols-3">
            <TaskMeta label="更新时间" value={updatedAt} />
            <TaskMeta label="当前阶段" value={currentStage?.label ?? job.stage} />
            <TaskMeta label="任务 ID" value={job.id} />
          </div>
          {job.status === "failed" ? (
            <p className="mt-3 rounded-2xl border border-[var(--ui-danger-strong)]/20 bg-[var(--ui-danger-solid)]/10 p-3 text-sm font-semibold leading-6 text-[var(--ui-danger)]">
              {job.publicErrorMessage ?? job.errorMessage ?? currentStage?.detail ?? "分析失败，请检查后端日志或重新上传。"}
              {job.errorCode ? <span className="mt-1 block text-xs font-black uppercase">错误码：{job.errorCode}</span> : null}
            </p>
          ) : null}
          {/* 分析进程：重试次数与首次失败归因（终态不抹除，取消/失联后仍可见） */}
          {(job.retryHistory?.length ?? 0) > 0 || job.failureEvidence ? (
            <p className="mt-3 rounded-2xl border border-[var(--ui-border)] bg-[var(--ui-surface-soft)] p-3 text-xs font-semibold leading-5 text-slate-600">
              {job.retryHistory && job.retryHistory.length > 0
                ? `已重试 ${job.retryHistory.length} 次`
                : "本次运行未发生重试"}
              {job.failureEvidence
                ? ` · 首次失败：${analysisFailureClassLabel(job.failureEvidence.failureClass)}${
                    job.failureEvidence.stage ? `（${job.failureEvidence.stage}）` : ""
                  }`
                : ""}
            </p>
          ) : null}
          {job.status === "canceled" ? (
            <p className="mt-3 rounded-2xl border border-slate-300 bg-slate-100 p-3 text-sm font-semibold leading-6 text-slate-600">
              任务已取消{job.canceledAt ? ` · ${formatDateTime(job.canceledAt)}` : ""}。
            </p>
          ) : null}
          {isInterrupted ? (
            <p className="mt-3 rounded-2xl border border-[var(--ui-stage)]/25 bg-[var(--ui-stage)]/10 p-3 text-sm font-semibold leading-6 text-[var(--ui-warning)]">
              任务失联：{job.publicErrorMessage ?? "Worker 在规定时间内没有心跳，已保留最后进度，请重新分析。"}
              {job.workerHeartbeatAt ? <span className="mt-1 block text-xs">最后心跳：{formatDateTime(job.workerHeartbeatAt)}</span> : null}
            </p>
          ) : null}
        </div>
        <div>
          {job.status !== "failed" && job.status !== "canceled" && !isInterrupted ? (
            <div className="rounded-3xl border border-[var(--ui-border)] bg-[var(--ui-surface-soft)] p-4">
              <div className="flex items-end justify-between">
                <span className="text-xs font-bold uppercase tracking-[0.16em] text-slate-500">进度</span>
                <strong className="text-3xl font-black text-[var(--ui-brand-deep)]">{job.progress}%</strong>
              </div>
              <div className="mt-3">
                <JobStageStepper compact stages={job.stages} ariaLabel={`任务 ${job.id} 分析阶段进度`} />
              </div>
              <div className="mt-3 h-1.5 rounded-full bg-[var(--ui-surface-track-green)]">
                <span className="block h-full rounded-full bg-[var(--ui-brand-solid)]" style={{ width: `${job.progress}%` }} />
              </div>
            </div>
          ) : null}
          <div className="mt-4 flex flex-wrap gap-2">
            {job.status === "completed" ? (
              <>
                <button className="green-button px-4 py-2.5" onClick={() => onNavigate(job.analysisEngine === "modular_v1" ? `/analysis/${job.id}` : `/analysis/${job.id}/vision`)} type="button">
                  查看分析结果
                </button>
                {job.analysisEngine !== "modular_v1" ? <button
                  className="quiet-button px-4 py-2.5"
                  onClick={() => onNavigate(`/analysis/${job.id}/reports/performance`)}
                  type="button"
                >
                  本场表现报告
                </button> : null}
                <button className="quiet-button px-4 py-2.5" onClick={() => onNavigate(`/analysis/${job.id}/details`)} type="button">
                  分析详情
                </button>
              </>
            ) : (
              <button className="quiet-button px-4 py-2.5" onClick={() => onNavigate(`/analysis/${job.id}`)} type="button">
                查看任务详情
              </button>
            )}
            {job.status === "failed" ? (
              <button className="green-button px-4 py-2.5" onClick={() => onNavigate("/analysis/new")} type="button">
                重新上传
              </button>
            ) : null}
            {job.status === "canceled" ? (
              <button className="green-button px-4 py-2.5" onClick={() => onNavigate("/analysis/new")} type="button">
                新建分析
              </button>
            ) : null}
            {isInterrupted ? (
              <button className="green-button px-4 py-2.5" onClick={() => onNavigate("/analysis/new")} type="button">
                重新分析
              </button>
            ) : null}
            {canCancel ? (
              <button className="quiet-button px-4 py-2.5 text-[var(--ui-warning)]" disabled={canceling} onClick={() => onCancel(job)} type="button">
                {canceling ? "取消中" : "取消任务"}
              </button>
            ) : null}
            {selectable ? (
              <button className="quiet-button px-4 py-2.5 text-[var(--ui-danger)]" disabled={deleting} onClick={() => onDelete(job)} type="button">
                <Trash2 size={15} aria-hidden="true" />
                {deleting ? "删除中" : "删除"}
              </button>
            ) : null}
          </div>
        </div>
      </div>
    </article>
  );
}

function TaskMeta({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-2xl bg-[var(--ui-surface-soft)] p-3">
      <span className="block text-xs font-black uppercase tracking-[0.12em] text-slate-500">{label}</span>
      <strong className="mt-1 block break-words text-[var(--ui-ink)]">{value}</strong>
    </div>
  );
}


export function SyncRecordingTaskCard({
  session,
  onDelete,
  onDeleteAnalysis,
  deletingAnalysis = false,
  onDeleteJob,
  onCancelJob,
  deletingJobIds = [],
  cancelingJobIds = [],
  onNavigate,
  onPlay,
  onMerge,
  merging = false,
  analysisJobs: candidates = [],
}: {
  session: SyncRecordingSession;
  onDelete: (sessionId: string) => void;
  onDeleteAnalysis: (sessionId: string) => void;
  deletingAnalysis?: boolean;
  onDeleteJob?: (job: AnalysisJobSummary) => void;
  onCancelJob?: (job: AnalysisJobSummary) => void;
  deletingJobIds?: string[];
  cancelingJobIds?: string[];
  onNavigate: NavigateFn;
  onPlay: (session: SyncRecordingSession) => void;
  onMerge: (sessionId: string) => void;
  merging?: boolean;
  analysisJobs?: AnalysisJobSummary[];
}) {
  const cam1Name = session.camera_slots?.cam_1?.camera_id ?? "—";
  const cam2Name = session.camera_slots?.cam_2?.camera_id ?? "—";
  const cam1VideoId = session.registered_video_ids?.cam_1 ?? session.default_analysis_video_id;
  const cam2VideoId = session.registered_video_ids?.cam_2;
  const mergeStatus = getSyncMergeStatus(session);
  const canPlay = canUseSyncVideos(session);
  const storageUnavailable = Object.values(session.video_availability ?? {}).some((state) => state === "unavailable");
  // 从存储根目录/会话目录/素材路径推断 macOS 外接卷名（如 /Volumes/Elements/... → "Elements"），
  // 用于把"视频不可访问"翻译成"外接盘未挂载"这类可操作提示。
  const externalVolumeName = (() => {
    const candidates = [
      session.storage_root,
      session.session_dir,
      session.output_dir,
      ...(session.associated_video_paths ?? []),
    ].filter((path): path is string => typeof path === "string" && path.length > 0);
    for (const path of candidates) {
      const match = /^\/Volumes\/([^/]+)/.exec(path);
      if (match) return match[1];
    }
    return null;
  })();
  const analysisJobs = candidates.filter(job => isAnalysisJobForSyncRecording(job, session));
  const taskGroups = groupDualCameraAnalysisJobs(analysisJobs, session);
  const taskContext = { source: "sync_recording" as const, sessionId: session.session_id };
  const navigateWithTaskContext = (path: string) => onNavigate(withTaskListContext(path, taskContext));
  const unassignedGroup: DualCameraTaskGroup = {
    all: taskGroups.unassigned,
    current: taskGroups.unassigned[0],
    history: taskGroups.unassigned.slice(1),
  };
  const [expandedHistory, setExpandedHistory] = useState<Record<string, boolean>>({});

  const statusLabel: Record<string, string> = {
    recording: "录制中", completed: "已完成", failed: "失败", canceled: "已取消",
  };
  const statusColor: Record<string, string> = {
    recording: "bg-[var(--ui-danger-solid)]/12 text-[var(--ui-danger)]",
    completed: "bg-[var(--ui-brand-solid)]/12 text-[var(--ui-brand-deep)]",
    failed: "bg-[var(--ui-danger-solid)]/12 text-[var(--ui-danger)]",
    canceled: "bg-slate-200 text-slate-500",
  };
  const mergeStatusLabel: Record<string, string> = {
    pending: "待合并", running: "合并中", completed: "视频已就绪", failed: "合并失败",
  };

  const taskStatusLabel = (job: AnalysisJobSummary) => {
    const meta = analysisStatusMeta(job.status);
    return job.status === "uploaded" || job.status === "queued" || job.status === "processing"
      ? `${meta.label} ${job.progress}%`
      : meta.label;
  };

  const renderTaskActions = (
    job: AnalysisJobSummary,
    label: string,
    slot?: DualCameraTaskSlot,
  ) => {
    const isDeleting = deletingJobIds.includes(job.id);
    const isCanceling = cancelingJobIds.includes(job.id);
    const isActive = isActiveAnalysisJob(job);
    const retryPath = slot
      ? `/capture/${session.session_id}/analyze?cam=${slot}` as AppPath
      : session.capture_take_id
        ? `/capture/takes/${session.capture_take_id}/analyze?session=${session.session_id}` as AppPath
        : `/analysis/${job.id}` as AppPath;

    return (
      <div className="flex shrink-0 flex-wrap items-center justify-end gap-1.5">
        {job.status === "completed" && (
          <button className="green-button px-2.5 py-1.5 text-xs" onClick={() => navigateWithTaskContext(job.analysisEngine === "modular_v1" ? `/analysis/${job.id}` : `/analysis/${job.id}/vision`)} type="button">
            {job.analysisEngine === "modular_v1" ? "查看能力结果" : <>查看{label}报告</>}
          </button>
        )}
        {(job.status === "failed" || job.status === "canceled") && (
          <button className="quiet-button px-2.5 py-1.5 text-xs" onClick={() => navigateWithTaskContext(retryPath)} type="button">
            重新分析
          </button>
        )}
        {isActive && (
          <button className="quiet-button px-2.5 py-1.5 text-xs" onClick={() => navigateWithTaskContext(`/analysis/${job.id}`)} type="button">
            查看进度
          </button>
        )}
        {(job.status === "failed" || job.status === "canceled" || job.status === "completed") && (
          <button className="quiet-button px-2.5 py-1.5 text-xs" onClick={() => navigateWithTaskContext(`/analysis/${job.id}`)} type="button">
            任务详情
          </button>
        )}
        {isActive && onCancelJob && (
          <button
            className="quiet-button px-2.5 py-1.5 text-xs text-[var(--ui-warning-deeper)]"
            disabled={isCanceling}
            onClick={() => onCancelJob(job)}
            type="button"
          >
            {isCanceling ? "取消中" : "取消"}
          </button>
        )}
        {!isActive && onDeleteJob && (
          <button
            className="quiet-button px-2.5 py-1.5 text-xs text-[var(--ui-danger)]"
            disabled={isDeleting}
            onClick={() => onDeleteJob(job)}
            type="button"
          >
            {isDeleting ? "删除中" : "删除此任务"}
          </button>
        )}
      </div>
    );
  };

  const renderTaskRow = (
    job: AnalysisJobSummary,
    label: string,
    slot?: DualCameraTaskSlot,
    history = false,
  ) => {
    const statusMeta = analysisStatusMeta(job.status);
    return (
      <div className={`flex flex-col gap-2 rounded-xl border px-3 py-3 sm:flex-row sm:items-center sm:justify-between ${history ? "border-[var(--ui-surface-line)] bg-[var(--ui-surface-paper)]" : "border-[var(--ui-border)] bg-[var(--ui-surface)]"}`}>
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className={`rounded-full px-2 py-0.5 text-xs font-bold ${statusMeta.className}`}>
              {taskStatusLabel(job)}
            </span>
            {job.executionMode && <span className="text-xs text-slate-400">{job.executionMode === "joint_tracking_v2" ? "联合跟踪" : "双视角融合"}</span>}
            {history && <span className="text-xs font-semibold text-slate-400">历史任务</span>}
          </div>
          <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-xs text-slate-400">
            <span>{formatDateTime(job.updatedAt || job.createdAt)}</span>
            <span className="font-mono">{job.id}</span>
            {job.errorMessage && <span className="text-[var(--ui-danger)]">{job.errorMessage}</span>}
          </div>
        </div>
        {renderTaskActions(job, label, slot)}
      </div>
    );
  };

  const renderTaskGroup = ({
    id,
    title,
    description,
    group,
    slot,
    createLabel,
    createPath,
    canCreate = false,
    actionLabel,
  }: {
    id: string;
    title: string;
    description: string;
    group: DualCameraTaskGroup;
    slot?: DualCameraTaskSlot;
    createLabel?: string;
    createPath?: string;
    canCreate?: boolean;
    actionLabel?: string;
  }) => {
    const current = group.current;
    const hasHistory = group.history.length > 0;
    const historyExpanded = Boolean(expandedHistory[id]);
    return (
      <div className="rounded-xl border border-[var(--ui-border)] bg-[var(--ui-surface)] p-3">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h4 className="text-sm font-black text-[var(--ui-ink)]">{title}</h4>
              {group.all.length > 0 && <span className="rounded-full bg-[var(--ui-surface-tint)] px-2 py-0.5 text-xs font-bold text-[var(--ui-brand-deep)]">{group.all.length} 个任务</span>}
              {hasHistory && (
                <button
                  className="inline-flex items-center gap-1 text-xs font-semibold text-slate-500 hover:text-[var(--ui-brand-deep)]"
                  aria-expanded={historyExpanded}
                  onClick={() => setExpandedHistory((currentState) => ({ ...currentState, [id]: !currentState[id] }))}
                  type="button"
                >
                  {historyExpanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
                  历史 {group.history.length} 个
                </button>
              )}
            </div>
            <p className="mt-0.5 text-xs text-slate-400">{description}</p>
          </div>
        </div>
        <div className="mt-2 grid gap-2">
          {current ? renderTaskRow(current, actionLabel ?? title.replace("分析", ""), slot) : createLabel && createPath && canCreate ? (
            <div className="flex flex-col gap-2 rounded-xl border border-dashed border-[var(--ui-border)] bg-[var(--ui-surface-paper)] px-3 py-3 sm:flex-row sm:items-center sm:justify-between">
              <span className="text-xs text-slate-400">尚未创建该类分析任务</span>
              <button className="quiet-button px-2.5 py-1.5 text-xs" onClick={() => navigateWithTaskContext(createPath)} type="button">
                {createLabel}
              </button>
            </div>
          ) : (
            <p className="rounded-xl border border-dashed border-[var(--ui-surface-line)] px-3 py-3 text-xs text-slate-400">当前暂无任务</p>
          )}
          {historyExpanded && group.history.map((job) => (
            <div key={job.id}>{renderTaskRow(job, actionLabel ?? title.replace("分析", ""), slot, true)}</div>
          ))}
        </div>
      </div>
    );
  };

  return (
    <div className="rounded-xl border border-[var(--ui-border)] bg-[var(--ui-surface)] p-4">
      <div className="flex items-start justify-between">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="text-sm font-bold text-[var(--ui-ink)]">
              底线机位 A: {cam1Name}
            </span>
            <span className="text-xs text-slate-400">·</span>
            <span className="text-sm font-bold text-[var(--ui-ink)]">
              底线机位 B: {cam2Name}
            </span>
            <span className={`rounded-full px-2 py-0.5 text-xs font-bold ${statusColor[session.status] ?? ""}`}>
              {statusLabel[session.status] ?? session.status}
            </span>
            <span className={`rounded-full px-2 py-0.5 text-xs font-bold ${mergeStatus === "completed" ? "bg-[var(--ui-brand-solid)]/12 text-[var(--ui-brand-deep)]" : mergeStatus === "failed" ? "bg-[var(--ui-danger-solid)]/12 text-[var(--ui-danger)]" : "bg-[var(--ui-warning)]/15 text-[var(--ui-warning-deeper)]"}`}>
              {mergeStatusLabel[mergeStatus] ?? mergeStatus}
            </span>
          </div>
          <div className="mt-1 flex flex-wrap gap-3 text-xs text-slate-500">
            {session.duration_sec != null && (
              <span>时长: {Math.floor(session.duration_sec / 60)}分{Math.floor(session.duration_sec % 60)}秒</span>
            )}
            <span>分段: {session.segments?.length ?? 0}</span>
            <span>可预览: {canPlay ? "A / B" : "合并完成后可用"}</span>
            {session.total_restarts > 0 && <span className="text-[var(--ui-warning)]">重启 {session.total_restarts} 次</span>}
          </div>
        </div>
      </div>
      {(session.error_message || session.merge_error) && (
        <p className="mt-2 text-xs text-[var(--ui-danger)] truncate">{session.merge_error || session.error_message}</p>
      )}
      {canPlay && session.default_analysis_video_id && (
        <div className="mt-3 pt-3 border-t border-[var(--ui-border)]">
          <span className="text-xs text-[var(--ui-brand-deep)] font-bold">默认分析视频已就绪</span>
        </div>
      )}
      <div className="mt-4 border-t border-[var(--ui-border)] pt-3">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="text-sm font-black text-[var(--ui-ink)]">分析任务</p>
            <p className="mt-0.5 text-xs text-slate-400">
              {analysisJobs.length > 0 ? `${analysisJobs.length} 个公开任务，按类型展示最新任务` : "尚未创建分析任务"}
            </p>
          </div>
          {analysisJobs.length > 0 && (
            <span className="rounded-full bg-[var(--ui-ink-solid)] px-2.5 py-1 text-xs font-black text-white">{analysisJobs.length} 个</span>
          )}
        </div>
        <div className="mt-2 grid gap-2">
          {/* A/B 机位单视角分析并排同一行 */}
          <div className="grid gap-2 sm:grid-cols-2">
            {renderTaskGroup({
              id: "cam_1",
              title: "A 机位分析",
              description: `${cam1Name} · 单视角工程分析入口`,
              group: taskGroups.singleView.cam_1,
              slot: "cam_1",
              createLabel: "分析 A 机位",
              createPath: `/capture/${session.session_id}/analyze?cam=cam_1`,
              canCreate: Boolean(canPlay && cam1VideoId),
              actionLabel: "A 机位分析",
            })}
            {renderTaskGroup({
              id: "cam_2",
              title: "B 机位分析",
              description: `${cam2Name} · 单视角工程分析入口`,
              group: taskGroups.singleView.cam_2,
              slot: "cam_2",
              createLabel: "分析 B 机位",
              createPath: `/capture/${session.session_id}/analyze?cam=cam_2`,
              canCreate: Boolean(canPlay && cam2VideoId),
              actionLabel: "B 机位分析",
            })}
          </div>
          {/* 双摄协同分析单独一行 */}
          {renderTaskGroup({
            id: "multiview",
            title: "双摄协同分析",
            description: "双路视频同步融合的主任务",
            group: taskGroups.multiview,
            createLabel: "创建双摄协同分析",
            createPath: session.capture_take_id ? `/capture/takes/${session.capture_take_id}/analyze?session=${session.session_id}` : undefined,
            canCreate: Boolean(canPlay && session.capture_take_id),
            actionLabel: "双摄分析",
          })}
          {unassignedGroup.all.length > 0 && renderTaskGroup({
            id: "unassigned",
            title: "其他分析任务",
            description: "无法可靠映射到 A/B 机位的历史公开任务",
            group: unassignedGroup,
          })}
        </div>
      </div>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--ui-border)] pt-3">
        <div className="flex flex-wrap gap-2">
        {(mergeStatus === "pending" || mergeStatus === "failed") && session.status === "completed" && (
          <button className="green-button inline-flex items-center gap-1 px-3 py-2 text-xs" onClick={() => onMerge(session.session_id)} disabled={merging} type="button">
            <RefreshCw size={12} className={merging ? "animate-spin" : ""} />
            {mergeStatus === "failed" ? "重新合并" : "合并视频"}
          </button>
        )}
        {mergeStatus === "running" && (
          <span className="self-center text-xs font-semibold text-[var(--ui-warning-deeper)]">正在后台合并两路视频...</span>
        )}
        {canPlay && (
          <button className="quiet-button px-3 py-2 text-xs" onClick={() => onPlay(session)} type="button">
            <Play size={12} className="inline mr-1" />查看双路视频
          </button>
        )}
        {canPlay && (
          <button className="quiet-button px-3 py-2 text-xs" onClick={() => navigateWithTaskContext(`/recording/${session.session_id}`)} type="button">
            <LayoutDashboard size={12} className="inline mr-1" />工作台
          </button>
        )}
        {session.field_session_id && (
          <button className="quiet-button px-3 py-2 text-xs" onClick={() => onNavigate(`/capture/${session.field_session_id}` as AppPath)} type="button">
            返回采集
          </button>
        )}
        </div>
        <div className="flex flex-wrap gap-2">
        {analysisJobs.length > 0 && (
          <button
            className="quiet-button px-3 py-2 text-xs text-[var(--ui-danger)]"
            disabled={deletingAnalysis}
            onClick={() => onDeleteAnalysis(session.session_id)}
            type="button"
          >
            <Trash2 size={12} className={`inline mr-1 ${deletingAnalysis ? "animate-pulse" : ""}`} />
            {deletingAnalysis ? "清除分析中..." : "清除本录制全部分析"}
          </button>
        )}
        {session.status !== "recording" && (
          <button className="quiet-button px-3 py-2 text-xs text-[var(--ui-danger)]" onClick={() => onDelete(session.session_id)} type="button">
            <Trash2 size={12} className="inline mr-1" />删除录制
          </button>
        )}
        </div>
        {!canPlay && session.status === "completed" && mergeStatus !== "running" && (
          <span className="self-center text-xs text-slate-400">
            {storageUnavailable
              ? externalVolumeName
                ? `外接盘 ${externalVolumeName} 未挂载：请挂载外接盘后刷新页面`
                : "视频存储位置暂不可访问，恢复后请刷新"
              : mergeStatus === "failed" ? "视频合并失败，请重试" : "视频尚未合并"}
          </span>
        )}
      </div>
    </div>
  );
}
