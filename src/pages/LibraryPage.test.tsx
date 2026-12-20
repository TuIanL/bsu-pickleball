import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  AnalysisApiError, deletePrerecordedImport, deleteSyncRecording, getPrerecordedImport,
  listPrerecordedImports, listVideosCatalog, updatePrerecordedImport, updateSyncRecording,
} from "../services/analysisClient";
import { importedDualSource } from "../test/prerecordedImportFixture";
import { LibraryPage } from "./LibraryPage";

vi.mock("../services/analysisClient", async (importOriginal) => ({
  ...await importOriginal<typeof import("../services/analysisClient")>(),
  listAnalysisJobs: vi.fn().mockResolvedValue([]),
  listPrerecordedImports: vi.fn(),
  listRecordings: vi.fn().mockResolvedValue([]),
  listSyncRecordings: vi.fn().mockResolvedValue([]),
  listVideosCatalog: vi.fn(),
  getPrerecordedImport: vi.fn(),
  updatePrerecordedImport: vi.fn(),
  updateSyncRecording: vi.fn(),
  deletePrerecordedImport: vi.fn(),
  deleteSyncRecording: vi.fn(),
}));

describe("比赛库导入素材", () => {
  const takeId = importedDualSource.take_id;

  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(listPrerecordedImports).mockResolvedValue([importedDualSource]);
    vi.mocked(listVideosCatalog).mockResolvedValue([{
      id: "video-upload",
      original_filename: "上传的另一场比赛.mp4",
      uploaded_at: "2026-07-12T12:00:00Z",
      path: "/upload/example.mp4",
      size_bytes: 123,
      source: "upload",
    }]);
    vi.mocked(getPrerecordedImport).mockResolvedValue(importedDualSource);
    vi.mocked(updatePrerecordedImport).mockResolvedValue(importedDualSource);
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("显示导入入口、来源标识和双摄封面，按导入筛选", async () => {
    const onNavigate = vi.fn();
    const { container } = render(<LibraryPage onNavigate={onNavigate} />);

    await screen.findByText("上传的另一场比赛");
    fireEvent.click(screen.getByRole("button", { name: "导入" }));
    expect(screen.queryByText("上传的另一场比赛")).toBeNull();
    expect(screen.getAllByText("导入")).toHaveLength(2);
    expect(within(screen.getByRole("article")).getByText("双摄")).toBeTruthy();
    expect(screen.getByText(importedDualSource.title)).toBeTruthy();
    expect(container.querySelectorAll("article video")).toHaveLength(0);
    expect([...container.querySelectorAll("article img")].map((img) => img.getAttribute("src"))).toEqual([
      expect.stringContaining("/api/videos/imp-a/poster"),
      expect.stringContaining("/api/videos/imp-b/poster"),
    ]);
    fireEvent.click(screen.getByRole("button", { name: "导入双机位视频" }));
    expect(onNavigate).toHaveBeenLastCalledWith("/library/import");
  });

  it("内联编辑标题和日期只写入导入素材", async () => {
    render(<LibraryPage onNavigate={vi.fn()} />);
    fireEvent.click(await screen.findByRole("button", { name: "导入" }));

    fireEvent.click(await screen.findByRole("button", { name: "重命名标题" }));
    const title = screen.getByRole("textbox", { name: "重命名标题" });
    fireEvent.change(title, { target: { value: "新标题" } });
    fireEvent.keyDown(title, { key: "Enter" });
    await waitFor(() => expect(updatePrerecordedImport).toHaveBeenCalledWith(takeId, { display_title: "新标题" }));

    fireEvent.click(screen.getByRole("button", { name: "修改比赛日期" }));
    fireEvent.change(screen.getByLabelText("修改比赛日期"), { target: { value: "2026-07-13" } });
    await waitFor(() => expect(updatePrerecordedImport).toHaveBeenCalledWith(takeId, { display_date: "2026-07-13" }));
    expect(updateSyncRecording).not.toHaveBeenCalled();
  });

  it.each([
    ["analysis_references", "这条素材已有分析结果，请先删除分析结果再删除素材"],
    ["storage_unavailable", "无法确认素材目录，请检查保存磁盘是否已连接、导入标记是否完整后重试"],
    ["cleanup_failed", "副本未清理完成，请检查磁盘连接和写入权限后重试"],
  ])("删除失败时保留卡片并提示原因 %s", async (code, message) => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.mocked(deletePrerecordedImport).mockRejectedValueOnce(new AnalysisApiError({
      detail: { code, message },
      isNetworkError: false, message: "Conflict", path: "/api/prerecorded-imports", url: "/api/prerecorded-imports", status: 409,
    }));

    render(<LibraryPage onNavigate={vi.fn()} />);
    fireEvent.click(await screen.findByRole("button", { name: "导入" }));
    await screen.findByText(importedDualSource.title);
    fireEvent.click(screen.getByRole("button", { name: "更多操作" }));
    fireEvent.click(screen.getByRole("button", { name: "删除" }));

    expect(confirm).toHaveBeenCalledWith("删除这条导入素材？只会删除系统里的副本和记录，原始视频文件不受影响。");
    expect(deletePrerecordedImport).toHaveBeenCalledWith(takeId);
    expect(deleteSyncRecording).not.toHaveBeenCalled();
    expect((await screen.findByRole("alert")).textContent).toBe(message);
    expect(screen.getByText(importedDualSource.title)).toBeTruthy();
  });
});
