import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  AnalysisApiError,
  cancelPrerecordedImportJob,
  getActivePrerecordedImportJob,
  getPrerecordedImportDefaults,
  getPrerecordedImportJob,
  pickPrerecordedImportFile,
  pickStorageLocation,
  precheckPrerecordedImport,
  startPrerecordedImport,
} from "../services/analysisClient";
import type { PrerecordedImportJob, PrerecordedPrecheck } from "../types/prerecordedImport";
import { PrerecordedImportPage } from "./PrerecordedImportPage";

vi.mock("../services/analysisClient", async (importOriginal) => ({
  ...await importOriginal<typeof import("../services/analysisClient")>(),
  cancelPrerecordedImportJob: vi.fn(),
  getActivePrerecordedImportJob: vi.fn(),
  getPrerecordedImportDefaults: vi.fn(),
  getPrerecordedImportJob: vi.fn(),
  pickPrerecordedImportFile: vi.fn(),
  pickStorageLocation: vi.fn(),
  precheckPrerecordedImport: vi.fn(),
  startPrerecordedImport: vi.fn(),
}));

const JOB_ID = "pimp_job";
const RECENT_KEY = "pre-pickleball-recent-prerecorded-import-job";
const SOURCE = { cam_1_path: "/source/a.mp4", cam_2_path: "/source/b.mov", storage_root: "/managed" };
const TAKE_PATH = "/library/prerecorded/ct_done";
const RUNNING = { status: "running", job_id: JOB_ID, take_id: null } as const;

function precheck(overrides: Partial<PrerecordedPrecheck> = {}): PrerecordedPrecheck {
  return {
    ok: true,
    import_key: "import-key",
    slots: {
      cam_1: {
        path: SOURCE.cam_1_path, file_name: "a.mp4", size_bytes: 1024, errors: [], warnings: [],
        probe: {
          container: "mp4", video_codec: "h264", width: 1920, height: 1080, fps: 59.94,
          avg_frame_rate: "60000/1001", r_frame_rate: "60000/1001", variable_frame_rate: false,
          duration_sec: 31.2, has_audio: true, creation_time: null,
        },
      },
      cam_2: { path: SOURCE.cam_2_path, file_name: "b.mov", size_bytes: 2048, errors: [], warnings: [] },
    },
    storage: { storage_root: SOURCE.storage_root, captures_root: "/managed/captures", free_bytes: 4 * 1024 ** 3, required_bytes: 1024 ** 3 + 3072 },
    errors: [],
    warnings: [],
    existing: null,
    active_job: null,
    swapped_existing_take_id: null,
    ...overrides,
  };
}

function job(overrides: Partial<PrerecordedImportJob> = {}): PrerecordedImportJob {
  return {
    job_id: JOB_ID,
    import_key: "import-key",
    status: "running",
    phase: "copying_cam_1",
    progress: 0.25,
    bytes_copied: 768,
    bytes_total: 3072,
    cancel_requested: false,
    take_id: null,
    error: null,
    created_at: "2026-12-11T10:18:40Z",
    updated_at: "2026-12-11T10:18:41Z",
    request: { ...SOURCE, title: "上一次的比赛", match_format: "singles" },
    ...overrides,
  };
}

function apiError(status: number, detail?: unknown) {
  return new AnalysisApiError({ status, detail, isNetworkError: false, message: "API error", path: "/api/prerecorded-imports", url: "/api/prerecorded-imports" });
}

async function openPage(onNavigate = vi.fn()) {
  const rendered = render(<PrerecordedImportPage onNavigate={onNavigate} />);
  await act(async () => {});
  return { ...rendered, onNavigate };
}

async function advance(ms = 300) {
  await act(async () => { await vi.advanceTimersByTimeAsync(ms); });
}

async function fillPaths() {
  fireEvent.change(screen.getByRole("textbox", { name: "A 机位视频路径" }), { target: { value: SOURCE.cam_1_path } });
  fireEvent.change(screen.getByRole("textbox", { name: "B 机位视频路径" }), { target: { value: SOURCE.cam_2_path } });
  await advance();
}

function startButton() {
  return screen.getByRole<HTMLButtonElement>("button", { name: "开始导入" });
}

async function startImport() {
  fireEvent.click(startButton());
  await act(async () => {});
}

describe("双机位导入页", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.resetAllMocks();
    window.localStorage.clear();
    vi.mocked(getPrerecordedImportDefaults).mockResolvedValue({ storage_root: SOURCE.storage_root, source: "default" });
    vi.mocked(getActivePrerecordedImportJob).mockResolvedValue(null);
    vi.mocked(precheckPrerecordedImport).mockResolvedValue(precheck());
    vi.mocked(startPrerecordedImport).mockResolvedValue(RUNNING);
    vi.mocked(getPrerecordedImportJob).mockResolvedValue(job());
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("显示单路和整体阻断错误并禁止提交", async () => {
    const check = precheck({ ok: false, errors: [{ code: "insufficient_space", message: "保存位置空间不足" }] });
    check.slots.cam_2.errors = [{ code: "no_video_stream", message: "B 机位缺少视频流" }];
    vi.mocked(precheckPrerecordedImport).mockResolvedValue(check);
    await openPage();
    expect(startButton().disabled).toBe(true);
    await fillPaths();

    expect(precheckPrerecordedImport).toHaveBeenCalledWith(SOURCE);
    expect(screen.getByText("保存位置空间不足")).toBeTruthy();
    expect(screen.getByText("B 机位缺少视频流")).toBeTruthy();
    expect(startButton().disabled).toBe(true);
    await startImport();
    expect(startPrerecordedImport).not.toHaveBeenCalled();
  });

  it("显示媒体摘要、空间和两级提醒，仍可导入", async () => {
    const check = precheck({ warnings: [{ code: "duration_mismatch", message: "两路时长差异较大" }] });
    check.slots.cam_2.warnings = [{ code: "non_h264_codec", message: "B 机位编码可能影响播放" }];
    vi.mocked(precheckPrerecordedImport).mockResolvedValue(check);
    await openPage();
    await fillPaths();

    expect(screen.getByText(/1920 × 1080 · 59.94 fps · 31.2 秒 · h264 · 有音频/)).toBeTruthy();
    expect(screen.getByText("a.mp4 · 1.0 KiB")).toBeTruthy();
    expect(screen.getByText(/可用空间 4\.0 GiB · 两路副本 3\.0 KiB/)).toBeTruthy();
    expect(screen.getByText(/另需保留 1\.0 GiB 余量/)).toBeTruthy();
    expect(screen.getByText("两路时长差异较大")).toBeTruthy();
    expect(screen.getByText("B 机位编码可能影响播放")).toBeTruthy();
    expect(startButton().disabled).toBe(false);
  });

  it("修改路径后忽略仍在途的旧预检", async () => {
    let finishPrevious: (result: PrerecordedPrecheck) => void = () => {};
    vi.mocked(precheckPrerecordedImport).mockReturnValueOnce(new Promise((resolve) => { finishPrevious = resolve; }));
    await openPage();
    await fillPaths();

    fireEvent.change(screen.getByRole("textbox", { name: "B 机位视频路径" }), { target: { value: "/source/new.mov" } });
    await act(async () => { finishPrevious(precheck({ existing: { take_id: "ct_old" } })); });
    expect(screen.queryByText("这对视频已经导入过")).toBeNull();
    expect(startButton().disabled).toBe(true);
    await advance();

    expect(precheckPrerecordedImport).toHaveBeenLastCalledWith({ ...SOURCE, cam_2_path: "/source/new.mov" });
    expect(startButton().disabled).toBe(false);
  });

  it("重复素材只可打开已有素材，提交时遇到的重复素材也直接跳转", async () => {
    vi.mocked(precheckPrerecordedImport).mockResolvedValueOnce(precheck({ existing: { take_id: "ct_done" } }));
    const { onNavigate } = await openPage();
    await fillPaths();

    expect(screen.getByText("这对视频已经导入过")).toBeTruthy();
    expect(startButton().disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "打开已有素材" }));
    expect(onNavigate).toHaveBeenCalledWith(TAKE_PATH);
    expect(startPrerecordedImport).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "交换 A/B" }));
    expect(startButton().disabled).toBe(true);
    await advance();
    expect(precheckPrerecordedImport).toHaveBeenLastCalledWith({
      cam_1_path: SOURCE.cam_2_path, cam_2_path: SOURCE.cam_1_path, storage_root: SOURCE.storage_root,
    });
    vi.mocked(startPrerecordedImport).mockResolvedValueOnce({ status: "existing", take_id: "ct_done", job_id: null });
    await startImport();
    expect(onNavigate).toHaveBeenCalledTimes(2);
    expect(onNavigate).toHaveBeenLastCalledWith(TAKE_PATH);
  });

  it.each(["预检", "提交"] as const)("%s发现对调时需要显式确认", async (stage) => {
    if (stage === "预检") {
      vi.mocked(precheckPrerecordedImport).mockResolvedValue(precheck({ swapped_existing_take_id: "ct_swapped" }));
    } else {
      vi.mocked(startPrerecordedImport).mockRejectedValueOnce(apiError(409, { code: "swapped_requires_confirmation", take_id: "ct_swapped" }));
    }
    await openPage();
    await fillPaths();
    if (stage === "提交") await startImport();

    expect(screen.getByText("这两段视频已按相反机位导入过")).toBeTruthy();
    expect(startButton().disabled).toBe(true);
    fireEvent.click(screen.getByRole("checkbox", { name: "我确认机位与上次相反，要另外导入一份" }));
    await startImport();
    expect(startPrerecordedImport).toHaveBeenLastCalledWith(expect.objectContaining({ ...SOURCE, confirm_swapped: true }));
  });

  it("轮询任务并提供两个完成跳转", async () => {
    vi.spyOn(document, "hidden", "get").mockReturnValue(false);
    vi.mocked(getPrerecordedImportJob)
      .mockResolvedValueOnce(job())
      .mockResolvedValueOnce(job({ status: "completed", phase: "completed", progress: 1, take_id: "ct_done" }));
    const { onNavigate } = await openPage();
    await fillPaths();
    await startImport();

    expect(screen.getByRole("region", { name: "导入进度" })).toBeTruthy();
    expect(screen.getByText("复制 A 机位")).toBeTruthy();
    expect(screen.getByText(/25% · 已复制 768 B/)).toBeTruthy();
    expect(window.localStorage.getItem(RECENT_KEY)).toBe(JOB_ID);
    expect(getPrerecordedImportJob).toHaveBeenCalledTimes(1);
    await advance(1000);
    expect(getPrerecordedImportJob).toHaveBeenLastCalledWith(JOB_ID);
    expect(screen.getByText("导入完成")).toBeTruthy();
    expect(window.localStorage.getItem(RECENT_KEY)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "去同步两路视频" }));
    expect(onNavigate).toHaveBeenLastCalledWith(`/sync-calibration?take=ct_done&return=${encodeURIComponent(TAKE_PATH)}`);
    fireEvent.click(screen.getByRole("button", { name: "打开素材" }));
    expect(onNavigate).toHaveBeenLastCalledWith(TAKE_PATH);
  });

  it("失败后保留表单并重新预检", async () => {
    vi.mocked(getPrerecordedImportJob).mockResolvedValueOnce(job({ status: "failed", error: { code: "disk_full", message: "磁盘空间不足" } }));
    await openPage();
    await fillPaths();
    fireEvent.change(screen.getByRole("textbox", { name: "标题（可选）" }), { target: { value: "我的比赛" } });
    await startImport();

    expect(screen.getByText("磁盘空间不足")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "重新导入" }));
    expect(screen.getByRole<HTMLInputElement>("textbox", { name: "标题（可选）" }).value).toBe("我的比赛");
    expect(startButton().disabled).toBe(true);
    await advance();
    expect(startButton().disabled).toBe(false);
    await startImport();
    expect(startPrerecordedImport).toHaveBeenLastCalledWith(expect.objectContaining({ ...SOURCE, title: "我的比赛" }));
  });

  it("重新进入时从 active 恢复，页面隐藏时降低轮询频率", async () => {
    vi.spyOn(document, "hidden", "get").mockReturnValue(true);
    vi.mocked(getActivePrerecordedImportJob).mockResolvedValue(job({ phase: "copying_cam_2" }));
    vi.mocked(getPrerecordedImportJob).mockResolvedValue(job({ phase: "copying_cam_2" }));
    await openPage();

    expect(screen.getByText("复制 B 机位")).toBeTruthy();
    expect(window.localStorage.getItem(RECENT_KEY)).toBe(JOB_ID);
    expect(getPrerecordedImportJob).toHaveBeenCalledWith(JOB_ID);
    expect(startPrerecordedImport).not.toHaveBeenCalled();
    await advance(1000);
    expect(getPrerecordedImportJob).toHaveBeenCalledTimes(1);
    await advance(4000);
    expect(getPrerecordedImportJob).toHaveBeenCalledTimes(2);
  });

  it("无进行中任务时恢复最近终态一次，重新导入可恢复之前的表单", async () => {
    window.localStorage.setItem(RECENT_KEY, JOB_ID);
    vi.mocked(getPrerecordedImportJob).mockResolvedValue(job({ status: "interrupted", error: { code: "restart", message: "服务已重启" } }));
    const { unmount } = await openPage();

    expect(screen.getByText("导入已中断")).toBeTruthy();
    expect(screen.getByText("服务已重启")).toBeTruthy();
    expect(window.localStorage.getItem(RECENT_KEY)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "重新导入" }));
    expect(screen.getByRole<HTMLInputElement>("textbox", { name: "标题（可选）" }).value).toBe("上一次的比赛");
    unmount();
    await openPage();
    expect(screen.queryByText("导入已中断")).toBeNull();
    expect(getPrerecordedImportJob).toHaveBeenCalledTimes(1);
  });

  it("跟进预检已存在的任务并请求取消", async () => {
    vi.mocked(precheckPrerecordedImport).mockResolvedValue(precheck({ active_job: { job_id: JOB_ID, status: "running" } }));
    vi.mocked(cancelPrerecordedImportJob).mockResolvedValue(job({ status: "canceled", cancel_requested: true }));
    await openPage();
    await fillPaths();

    expect(screen.getByText("复制 A 机位")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "取消导入" }));
    await act(async () => {});
    expect(cancelPrerecordedImportJob).toHaveBeenCalledWith(JOB_ID);
    expect(screen.getByText("导入已取消")).toBeTruthy();
  });

  it("默认保存位置可更改，选择器不可用时提示粘贴路径", async () => {
    vi.mocked(pickPrerecordedImportFile).mockRejectedValueOnce(apiError(400));
    vi.mocked(pickStorageLocation).mockResolvedValue({ canceled: false, storage_root: "/other" });
    await openPage();
    fireEvent.click(screen.getAllByRole("button", { name: "选择文件" })[0]);
    await act(async () => {});
    expect(pickPrerecordedImportFile).toHaveBeenCalledWith("cam_1");
    expect(screen.getByRole("alert").textContent).toBe("当前系统无法打开文件选择框，请直接粘贴视频的完整路径");
    fireEvent.click(screen.getByRole("button", { name: "更改" }));
    await act(async () => {});
    await fillPaths();
    expect(precheckPrerecordedImport).toHaveBeenCalledWith({ ...SOURCE, storage_root: "/other" });
  });

  it("服务端重新预检失败后用新阻断结果替换之前的预检", async () => {
    const blocked = precheck({ ok: false, errors: [{ code: "same_video", message: "A、B 机位不能是同一段视频" }] });
    vi.mocked(startPrerecordedImport).mockRejectedValueOnce(apiError(422, { code: "precheck_failed", precheck: blocked }));
    await openPage();
    await fillPaths();
    await startImport();
    expect(screen.getByRole("alert").textContent).toBe("A、B 机位不能是同一段视频");
    expect(startButton().disabled).toBe(true);
  });

  it("其它素材正在导入时显示冲突原因和当前进度", async () => {
    vi.mocked(startPrerecordedImport).mockRejectedValueOnce(apiError(409, { code: "import_in_progress", job_id: JOB_ID }));
    await openPage();
    await fillPaths();
    await startImport();
    expect(screen.getByRole("alert").textContent).toBe("另一对视频正在导入，请等待当前任务结束");
    expect(getPrerecordedImportJob).toHaveBeenCalledWith(JOB_ID);
  });
});
