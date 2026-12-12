import { Fragment, useEffect, useState } from "react";
import { ArrowLeft, ArrowLeftRight } from "lucide-react";
import { buildSyncCalibrationPath } from "../app/navigationContext";
import type { NavigateFn } from "../app/navigationTypes";
import { Field } from "../components/Field";
import { PageFrame } from "../components/PageFrame";
import {
  cancelPrerecordedImportJob,
  getActivePrerecordedImportJob,
  getAnalysisApiErrorDetail,
  getPrerecordedImportDefaults,
  getPrerecordedImportJob,
  isAnalysisApiError,
  pickPrerecordedImportFile,
  pickStorageLocation,
  precheckPrerecordedImport,
  startPrerecordedImport,
} from "../services/analysisClient";
import {
  prerecordedSlots,
  type PrerecordedImportIssue,
  type PrerecordedImportJob,
  type PrerecordedImportRequest,
  type PrerecordedJobPhase,
  type PrerecordedPrecheck,
  type PrerecordedPrecheckRequest,
  type PrerecordedSlot,
} from "../types/prerecordedImport";

const RECENT_IMPORT_KEY = "pre-pickleball-recent-prerecorded-import-job";
const SLOT_LABELS = { cam_1: "A 机位（参考机位）", cam_2: "B 机位" };
const PHASE_LABELS: Record<PrerecordedJobPhase, string> = {
  probing: "正在检查视频",
  copying_cam_1: "复制 A 机位",
  copying_cam_2: "复制 B 机位",
  extracting_timing: "生成帧时间",
  registering: "登记素材",
  completed: "导入完成",
};

const PANEL = "space-y-4 rounded-2xl border border-[var(--capture-border-default,#d9e3dd)] bg-[var(--capture-surface-card,#fff)] p-5";
const INPUT = "w-full rounded-lg border border-[var(--capture-border-default,#d9e3dd)] bg-[var(--ui-surface-soft)] px-3 py-2 text-sm focus:border-[var(--capture-brand-primary,#23985b)]";
const BUTTON = "quiet-button rounded-full px-4 py-2 text-sm font-bold disabled:opacity-50";
const PRIMARY = "rounded-full bg-[var(--capture-brand-strong,#197947)] px-4 py-2 text-sm font-bold text-white hover:bg-[var(--capture-brand-primary-hover,#14683d)] disabled:opacity-50";
const ERROR = "text-sm text-[var(--capture-status-failed,#b42318)]";
const MUTED = "text-sm text-[var(--capture-text-secondary,#64736c)]";

type ImportForm = Omit<PrerecordedImportRequest, "confirm_swapped">;
const INITIAL_FORM: ImportForm = {
  cam_1_path: "",
  cam_2_path: "",
  storage_root: "",
  title: "",
  venue: "",
  court_name: "",
  match_date: null,
  match_format: "doubles",
  capture_mode: "match",
  camera_labels: { cam_1: "A 机位", cam_2: "B 机位" },
};

function errorMessage(error: unknown, fallback: string): string {
  const detail = getAnalysisApiErrorDetail(error);
  if (typeof detail?.message === "string") return detail.message;
  return (isAnalysisApiError(error) ? error.backendDetail : undefined) ?? fallback;
}

function formatBytes(bytes?: number | null): string {
  if (bytes == null) return "—";
  if (bytes < 1024) return `${bytes} B`;
  const unit = Math.min(3, Math.floor(Math.log(bytes) / Math.log(1024)));
  return `${(bytes / 1024 ** unit).toFixed(1)} ${["B", "KiB", "MiB", "GiB"][unit]}`;
}

/** 一分钟以内保留一位小数，更长的视频按「分 秒」显示。 */
function formatDuration(seconds: number): string {
  if (seconds < 60) return `${seconds.toFixed(1)} 秒`;
  const total = Math.round(seconds);
  return `${Math.floor(total / 60)} 分 ${total % 60} 秒`;
}

/** 帧率最多保留两位小数（59.94、60、29.97）。 */
function formatFps(fps: number): string {
  return `${Number(fps.toFixed(2))} fps`;
}

/** 两路副本的实际大小，以及保存位置额外要求保留的余量。 */
function storageNeeds(check: PrerecordedPrecheck | null): { copies: number; reserve: number } | null {
  const required = check?.storage?.required_bytes;
  if (required == null || !check) return null;
  const copies = Object.values(check.slots).reduce((sum, slot) => sum + (slot?.size_bytes ?? 0), 0);
  return { copies, reserve: Math.max(0, required - copies) };
}

function isActive(job: PrerecordedImportJob): boolean {
  return job.status === "queued" || job.status === "running";
}

function readRecentJob(): string | null {
  try {
    return window.localStorage.getItem(RECENT_IMPORT_KEY);
  } catch {
    return null;
  }
}

function rememberJob(id: string) {
  try {
    window.localStorage.setItem(RECENT_IMPORT_KEY, id);
  } catch {
    // 隐私模式禁用存储时，仍可通过 active 接口恢复运行中的任务。
  }
}

function forgetJob(id: string) {
  try {
    if (readRecentJob() === id) window.localStorage.removeItem(RECENT_IMPORT_KEY);
  } catch {
    // 浏览器可能禁用了本地存储。
  }
}

function pathForTake(takeId: string): `/library/prerecorded/${string}` {
  return `/library/prerecorded/${encodeURIComponent(takeId)}`;
}

function Issues({ errors = [], warnings = [] }: { errors?: PrerecordedImportIssue[]; warnings?: PrerecordedImportIssue[] }) {
  return (
    <>
      {errors.length > 0 && (
        <ul className={ERROR} role="alert">
          {errors.map((issue) => <li key={issue.code}>{issue.message}</li>)}
        </ul>
      )}
      {warnings.length > 0 && (
        <ul className="text-sm text-[var(--capture-status-processing,#8a570e)]">
          {warnings.map((issue) => <li key={issue.code}>{issue.message}</li>)}
        </ul>
      )}
    </>
  );
}

export function PrerecordedImportPage({ onNavigate }: { onNavigate: NavigateFn }) {
  const [form, setForm] = useState(INITIAL_FORM);
  const [restoring, setRestoring] = useState(true);
  const [storageError, setStorageError] = useState("");
  const [notice, setNotice] = useState("");
  const [pollError, setPollError] = useState("");
  const [picking, setPicking] = useState<PrerecordedSlot | "storage" | null>(null);
  const [check, setCheck] = useState<PrerecordedPrecheck | null>(null);
  const [checkError, setCheckError] = useState("");
  const [checkAttempt, setCheckAttempt] = useState(0);
  const [confirmSwapped, setConfirmSwapped] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [jobId, setJobId] = useState<string | null>(null);
  const [job, setJob] = useState<PrerecordedImportJob | null>(null);
  const [canceling, setCanceling] = useState(false);

  const pathA = form.cam_1_path;
  const pathB = form.cam_2_path;
  const storageRoot = form.storage_root;
  const canPrecheck = Boolean(pathA.trim() && pathB.trim() && storageRoot);
  const jobActive = Boolean(jobId && (!job || isActive(job)));

  useEffect(() => {
    let alive = true;
    void getPrerecordedImportDefaults()
      .then(({ storage_root }) => {
        if (alive) setForm((current) => current.storage_root ? current : { ...current, storage_root });
      })
      .catch(() => {
        if (alive) setStorageError("无法加载默认保存位置，请选择保存位置");
      });

    async function restoreJob() {
      let active: PrerecordedImportJob | null = null;
      try {
        active = await getActivePrerecordedImportJob();
      } catch {
        if (alive) setNotice("暂时无法检查进行中的导入任务");
      }
      if (!alive) return;
      const recentId = readRecentJob();
      try {
        const restored = active ?? (recentId ? await getPrerecordedImportJob(recentId) : null);
        if (!alive || !restored) return;
        const { match_date, ...request } = restored.request;
        let date = null;
        if (match_date) {
          const parsed = new Date(match_date);
          if (Number.isFinite(parsed.getTime())) {
            date = [parsed.getFullYear(), String(parsed.getMonth() + 1).padStart(2, "0"), String(parsed.getDate()).padStart(2, "0")].join("-");
          }
        }
        setForm({ ...INITIAL_FORM, ...request, match_date: date });
        setNotice("");
        if (isActive(restored)) rememberJob(restored.job_id);
        setJobId(restored.job_id);
        setJob(restored);
      } catch (error) {
        if (!alive) return;
        if (recentId && isAnalysisApiError(error) && error.status === 404) forgetJob(recentId);
        setNotice(errorMessage(error, "无法恢复上次导入任务"));
      } finally {
        if (alive) setRestoring(false);
      }
    }
    void restoreJob();
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    if (restoring || jobId || !canPrecheck) return;
    let alive = true;
    const timer = window.setTimeout(async () => {
      try {
        const result = await precheckPrerecordedImport({
          cam_1_path: pathA.trim(),
          cam_2_path: pathB.trim(),
          storage_root: storageRoot,
        });
        if (!alive) return;
        setCheck(result);
        if (result.active_job) {
          rememberJob(result.active_job.job_id);
          setJobId(result.active_job.job_id);
        }
      } catch (error) {
        if (alive) setCheckError(errorMessage(error, "预检失败，请重试"));
      }
    }, 300);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [canPrecheck, checkAttempt, jobId, pathA, pathB, restoring, storageRoot]);

  useEffect(() => {
    if (!jobId || !jobActive) return;
    const id = jobId;
    let alive = true;
    let timer: number | undefined;
    const schedule = () => {
      timer = window.setTimeout(poll, document.hidden ? 5000 : 1000);
    };
    async function poll() {
      try {
        const next = await getPrerecordedImportJob(id);
        if (!alive) return;
        setPollError("");
        setJob((current) => {
          if (current && !isActive(current)) return current;
          return current?.cancel_requested ? { ...next, cancel_requested: true } : next;
        });
        if (isActive(next)) schedule();
      } catch (error) {
        if (!alive) return;
        if (isAnalysisApiError(error) && error.status === 404) {
          forgetJob(id);
          setJob(null);
          setJobId(null);
          setNotice("导入任务已不存在，请重新导入");
          setCheck(null);
          setConfirmSwapped(false);
          return;
        }
        setPollError(errorMessage(error, "暂时无法获取导入进度，正在重试"));
        schedule();
      }
    }
    void poll();
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [jobActive, jobId]);

  useEffect(() => {
    if (job && !isActive(job)) forgetJob(job.job_id);
  }, [job]);

  function resetPrecheck() {
    setCheck(null);
    setCheckError("");
    setConfirmSwapped(false);
  }

  function changeSource(patch: Partial<PrerecordedPrecheckRequest>) {
    resetPrecheck();
    setCheckAttempt((attempt) => attempt + 1);
    setNotice("");
    setForm((current) => ({ ...current, ...patch }));
  }

  async function pickFile(slot: PrerecordedSlot) {
    setPicking(slot);
    setNotice("");
    try {
      const result = await pickPrerecordedImportFile(slot);
      if (!result.canceled) changeSource({ [`${slot}_path`]: result.path });
    } catch (error) {
      setNotice(isAnalysisApiError(error) && error.status === 400
        ? "当前系统无法打开文件选择框，请直接粘贴视频的完整路径"
        : errorMessage(error, "无法打开文件选择框"));
    } finally {
      setPicking(null);
    }
  }

  async function pickStorage() {
    setPicking("storage");
    setStorageError("");
    try {
      const result = await pickStorageLocation();
      if (!result.canceled) changeSource({ storage_root: result.storage_root });
    } catch (error) {
      setStorageError(errorMessage(error, "无法更改保存位置"));
    } finally {
      setPicking(null);
    }
  }

  const canStart = Boolean(check?.ok && !check.existing
    && (!check.swapped_existing_take_id || confirmSwapped) && !submitting && !picking);

  async function startImport() {
    if (!canStart) return;
    setSubmitting(true);
    setNotice("");
    try {
      const result = await startPrerecordedImport({
        ...form,
        cam_1_path: pathA.trim(),
        cam_2_path: pathB.trim(),
        match_date: form.match_date ? new Date(`${form.match_date}T00:00:00`).toISOString() : null,
        confirm_swapped: confirmSwapped,
      });
      if (result.status === "existing") {
        onNavigate(pathForTake(result.take_id));
      } else {
        rememberJob(result.job_id);
        setJobId(result.job_id);
      }
    } catch (error) {
      const detail = getAnalysisApiErrorDetail(error);
      if (check && detail?.code === "swapped_requires_confirmation" && typeof detail.take_id === "string") {
        setConfirmSwapped(false);
        setCheck({ ...check, swapped_existing_take_id: detail.take_id });
      } else if (detail?.code === "import_in_progress" && typeof detail.job_id === "string") {
        setNotice("另一对视频正在导入，请等待当前任务结束");
        rememberJob(detail.job_id);
        setJobId(detail.job_id);
      } else if (detail?.code === "precheck_failed" && detail.precheck && typeof detail.precheck === "object") {
        setConfirmSwapped(false);
        setCheck(detail.precheck as PrerecordedPrecheck);
      } else {
        setNotice(errorMessage(error, "开始导入失败，请重试"));
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function cancelImport() {
    if (!jobId || canceling) return;
    setCanceling(true);
    setNotice("");
    try {
      const updated = await cancelPrerecordedImportJob(jobId);
      setJob((current) => current && !isActive(current) ? current : updated);
    } catch (error) {
      setNotice(errorMessage(error, "无法取消导入，请重试"));
    } finally {
      setCanceling(false);
    }
  }

  function retryImport() {
    setJobId(null);
    setJob(null);
    setNotice("");
    setPollError("");
    resetPrecheck();
  }

  function changeField<K extends keyof ImportForm>(key: K, value: ImportForm[K]) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  const completedTakeId = job?.status === "completed" ? job.take_id : null;
  const completedTake = completedTakeId ? pathForTake(completedTakeId) : null;
  const terminalReason = job?.status === "canceled" ? "导入已取消" : job?.status === "interrupted" ? "导入已中断" : "导入失败";
  const jobProgress = Math.round((job?.progress ?? 0) * 100);
  const needs = storageNeeds(check);

  return (
    <PageFrame>
      <section className="mx-auto max-w-5xl space-y-5 text-[var(--capture-text-primary,#182b24)]">
        <header>
          <button type="button" className="mb-3 inline-flex items-center gap-2 text-sm font-bold" onClick={() => onNavigate("/library")}>
            <ArrowLeft size={16} aria-hidden="true" /> 返回比赛库
          </button>
          <h1 className="text-2xl font-black">导入双机位视频</h1>
        </header>
        {notice && <p className={ERROR} role="alert">{notice}</p>}
        {restoring ? (
          <p className={MUTED} role="status">正在检查导入任务…</p>
        ) : jobId ? (
          <section className={PANEL} aria-label="导入进度">
            {jobActive ? (
              <>
                <h2 className="text-lg font-bold" role="status">
                  {job?.status === "queued" ? "等待导入" : job ? PHASE_LABELS[job.phase] : "正在获取导入进度…"}
                </h2>
                <progress aria-label="整体导入进度" className="h-2 w-full accent-[var(--capture-brand-strong,#197947)]" max={100} value={jobProgress} />
                <p className={MUTED}>{jobProgress}% · 已复制 {formatBytes(job?.bytes_copied)} / {formatBytes(job?.bytes_total)}</p>
                {pollError && <p className={ERROR} role="status">{pollError}</p>}
                <button type="button" className={BUTTON} disabled={canceling || job?.cancel_requested} onClick={() => void cancelImport()}>
                  {canceling || job?.cancel_requested ? "正在取消…" : "取消导入"}
                </button>
              </>
            ) : completedTake && completedTakeId ? (
              <>
                <h2 className="text-lg font-bold" role="status">导入完成</h2>
                <div className="flex flex-wrap gap-2">
                  <button type="button" className={PRIMARY} onClick={() => onNavigate(buildSyncCalibrationPath(completedTakeId, completedTake))}>去同步两路视频</button>
                  <button type="button" className={BUTTON} onClick={() => onNavigate(completedTake)}>打开素材</button>
                </div>
              </>
            ) : (
              <>
                <h2 className="text-lg font-bold" role="status">{terminalReason}</h2>
                {job?.error && <p className={ERROR}>{job.error.message}</p>}
                <button type="button" className={PRIMARY} onClick={retryImport}>重新导入</button>
              </>
            )}
          </section>
        ) : (
          <form onSubmit={(event) => { event.preventDefault(); void startImport(); }}>
            <fieldset disabled={submitting} className="space-y-5">
              <div className="grid items-start gap-3 md:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)]">
                {prerecordedSlots.map((slot) => {
                  const pathKey = `${slot}_path` as const;
                  const path = form[pathKey];
                  const slotCheck = check?.slots[slot];
                  const probe = slotCheck?.probe;
                  return (
                    <Fragment key={slot}>
                      {slot === "cam_2" && (
                        <button
                          type="button"
                          className={`${BUTTON} inline-flex items-center justify-center gap-2 md:self-center`}
                          disabled={Boolean(picking) || (!pathA && !pathB)}
                          onClick={() => changeSource({ cam_1_path: pathB, cam_2_path: pathA })}
                        >
                          <ArrowLeftRight size={16} aria-hidden="true" /> 交换 A/B
                        </button>
                      )}
                      <section className={PANEL}>
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <h2 className="font-bold">{SLOT_LABELS[slot]}</h2>
                          <button type="button" className={BUTTON} disabled={Boolean(picking)} onClick={() => void pickFile(slot)}>选择文件</button>
                        </div>
                        <Field label={`${slot === "cam_1" ? "A" : "B"} 机位视频路径`}>
                          <input className={INPUT} placeholder="粘贴视频的完整路径" value={path} onChange={(event) => changeSource({ [pathKey]: event.target.value })} />
                        </Field>
                        {path && <p className={`break-all ${MUTED}`}>{slotCheck?.file_name || path.split(/[/\\]/).at(-1)} · {formatBytes(slotCheck?.size_bytes)}</p>}
                        {probe && (
                          <p className={MUTED}>{probe.width} × {probe.height} · {formatFps(probe.fps)} · {formatDuration(probe.duration_sec)} · {probe.video_codec} · {probe.has_audio ? "有音频" : "无音频"}</p>
                        )}
                        <Issues errors={slotCheck?.errors} warnings={slotCheck?.warnings} />
                      </section>
                    </Fragment>
                  );
                })}
              </div>
              <section className={PANEL}>
                <h2 className="font-bold">比赛信息</h2>
                <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                  <Field label="标题（可选）"><input className={INPUT} value={form.title} onChange={(e) => changeField("title", e.target.value)} /></Field>
                  <Field label="场馆"><input className={INPUT} value={form.venue} onChange={(e) => changeField("venue", e.target.value)} /></Field>
                  <Field label="球场"><input className={INPUT} value={form.court_name} onChange={(e) => changeField("court_name", e.target.value)} /></Field>
                  <Field label="比赛日期（可选）">
                    <input className={INPUT} type="date" value={form.match_date ?? ""} onChange={(e) => changeField("match_date", e.target.value || null)} aria-describedby="import-date-hint" />
                    <span id="import-date-hint" className={MUTED}>留空则用视频里的拍摄时间</span>
                  </Field>
                  <Field label="比赛形式">
                    <select className={INPUT} required value={form.match_format} onChange={(e) => changeField("match_format", e.target.value === "singles" ? "singles" : "doubles")}>
                      <option value="singles">单打</option><option value="doubles">双打</option>
                    </select>
                  </Field>
                  <Field label="类型">
                    <select className={INPUT} value={form.capture_mode} onChange={(e) => changeField("capture_mode", e.target.value === "practice" ? "practice" : "match")}>
                      <option value="match">比赛</option><option value="practice">训练</option>
                    </select>
                  </Field>
                  {prerecordedSlots.map((slot) => (
                    <Field key={slot} label={`${slot === "cam_1" ? "A" : "B"} 机位名称`}>
                      <input className={INPUT} value={form.camera_labels[slot]} onChange={(e) => changeField("camera_labels", { ...form.camera_labels, [slot]: e.target.value })} />
                    </Field>
                  ))}
                </div>
              </section>
              <section className={PANEL}>
                <div className="flex items-center justify-between gap-2">
                  <h2 className="font-bold">保存位置</h2>
                  <button type="button" className={BUTTON} disabled={Boolean(picking)} onClick={() => void pickStorage()}>更改</button>
                </div>
                <p className={`break-all ${MUTED}`}>{storageRoot || "尚未选择保存位置"}</p>
                {storageError && <p className={ERROR} role="alert">{storageError}</p>}
                <p className={MUTED}>
                  可用空间 {formatBytes(check?.storage?.free_bytes)} · 两路副本 {formatBytes(needs?.copies)}
                  {needs && needs.reserve > 0 ? `（另需保留 ${formatBytes(needs.reserve)} 余量）` : ""}
                </p>
                <p className={MUTED}>会把两路视频复制一份到这里，原始文件不会被修改或移动</p>
              </section>
              {canPrecheck && !check && !checkError && <p className={MUTED} role="status">正在预检两路视频…</p>}
              {checkError && (
                <div className="flex flex-wrap items-center gap-2">
                  <p className={ERROR} role="alert">{checkError}</p>
                  <button type="button" className={BUTTON} onClick={() => { resetPrecheck(); setCheckAttempt((attempt) => attempt + 1); }}>重新预检</button>
                </div>
              )}
              <Issues errors={check?.errors} warnings={check?.warnings} />
              {check?.existing && (
                <div className="flex flex-wrap items-center gap-2">
                  <p>这对视频已经导入过</p>
                  <button type="button" className={BUTTON} onClick={() => {
                    if (check.existing) onNavigate(pathForTake(check.existing.take_id));
                  }}>打开已有素材</button>
                </div>
              )}
              {check?.swapped_existing_take_id && !check.existing && (
                <div className="space-y-2 rounded-xl bg-[var(--capture-status-processing-soft,#fff3dc)] p-4 text-sm text-[var(--capture-status-processing,#8a570e)]">
                  <p>这两段视频已按相反机位导入过</p>
                  <label className="flex items-center gap-2">
                    <input type="checkbox" checked={confirmSwapped} onChange={(event) => setConfirmSwapped(event.target.checked)} />
                    我确认机位与上次相反，要另外导入一份
                  </label>
                </div>
              )}
              <button type="submit" disabled={!canStart} className={PRIMARY}>{submitting ? "正在开始导入…" : "开始导入"}</button>
            </fieldset>
          </form>
        )}
      </section>
    </PageFrame>
  );
}
