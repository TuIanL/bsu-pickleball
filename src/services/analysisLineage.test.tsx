import { cleanup, render, renderHook, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AnalysisJobSummary, RecordingSession, VideoMetadata } from "../types/report";
import * as client from "./analysisClient";
import * as library from "./libraryAdapter";
import { RecordingTaskCard } from "../components/platform/RecordingTaskCard";
import { AnalysisTaskCard } from "../pages/AnalysisTasksPage";
import { resolveSelectedAnalysisJob } from "./libraryAnalysisVersion";
import { moduleError } from "./analysisModuleClient";
import { resolveLibraryRefFromAnalysisJob } from "../app/navigationContext";
import { useAnalysisResultReport } from "../pages/AnalysisDetailsPage";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("公共来源", () => {
  it.each([400, 409])("按 code 处理冲突 %i", async (status) => {
    const body = { code: "source_ownership_mismatch", details: { retry: false }, message: "failed" };
    vi.spyOn(globalThis, "fetch").mockResolvedValue(Response.json(body, { status }));
    const error = await client.requestJson("/api/analysis/jobs").catch(e => e);
    expect(error).toMatchObject({ errorCode: body.code, errorDetails: body.details, status });
    expect(client.ownershipErrorMessage(error)).toContain("从录制页重新发起");
    expect(moduleError(error).message).toBe(client.ownershipErrorMessage(error));
  });

  it("普通 400 不提示冲突", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(Response.json({ message: "参数错误" }, { status: 400 }));
    const error = await client.requestJson("/api/analysis/jobs").catch(e => e);
    expect(client.ownershipErrorMessage(error)).toBeUndefined();
    expect(moduleError(error).message).toBe("参数错误");
  });

  const old: AnalysisJobSummary = { id: "old", status: "completed", stage: "report", stages: [], videoId: "a",
    progress: 100, createdAt: "2026-01-01", updatedAt: "2026-01-01",
    recordingSessionId: "s", metadata: { recording_session_id: "s", matchTitle: "原任务", fileName: "old", venue: "",
      matchDate: "", matchFormat: "doubles", cameraAngle: "baseline", athleteLabel: "", level: "" } };

  it.each([{}, { sourceStatus: "verified_recording" as const, sourceAssetRef: null }])("直接报告保留自身标题和访问权限 %j", async projection => {
    const job = { ...old, ...projection };
    const lookup = vi.spyOn(library, "resolveLibraryItemByRef").mockResolvedValue(null);
    vi.spyOn(client, "getAnalysisJob").mockResolvedValue(job);
    vi.spyOn(client, "getAnalysisReport").mockResolvedValue({ jobId: "old", source: "job" } as never);
    vi.spyOn(client, "getAnalysisResult").mockResolvedValue(job);
    const { result } = renderHook(() => useAnalysisResultReport("old"));
    await waitFor(() => expect(result.current.report?.jobId).toBe("old"));
    expect(result.current.displayTitle).toBeUndefined();
    expect(result.current.job?.metadata.matchTitle).toBe("原任务");
    expect(resolveLibraryRefFromAnalysisJob(job)).toBeNull();
    expect(lookup).not.toHaveBeenCalled();
  });

  it("同字节上传按登记 ID 分离历史、活动与结果", async () => {
    const videos = ["a","b"].map(id => ({ id, source: "upload", original_filename: "same.mp4" } as VideoMetadata));
    const jobs: AnalysisJobSummary[] = [old,
      { ...old, id: "a1", sourceStatus: "upload", sourceAssetRef: { kind: "upload", sourceId: "a" } },
      { ...old, id: "b1", status: "processing", sourceStatus: "upload", sourceAssetRef: { kind: "upload", sourceId: "b" } },
      { ...old, id: "wrong", sourceStatus: "unknown", sourceAssetRef: { kind: "upload", sourceId: "a" } }];
    const items = await library.buildLibraryItems({ videos, jobs, recordings: [], syncRecordings: [] });
    expect(items.find(item => item.ref.sourceId === "a")).toMatchObject({ analysisHistoryCount: 1, primaryResultAnalysisJobId: "a1", activeAnalysisJobId: undefined });
    expect(items.find(item => item.ref.sourceId === "b")).toMatchObject({ analysisHistoryCount: 1, activeAnalysisJobId: "b1", primaryResultAnalysisJobId: undefined });
  });

  it("列表和直达工作区按同一录制引用选择历史、活动与报告", async () => {
    const session = { session_id: "s", status: "completed", video_id: "a" } as RecordingSession;
    const owned: AnalysisJobSummary = { ...old, id: "owned", sourceStatus: "verified_recording",
      sourceAssetRef: { kind: "recording", sourceId: "s" } };
    const jobs: AnalysisJobSummary[] = [
      old, owned, { ...owned, id: "active", status: "processing" },
      { ...owned, id: "older", createdAt: "2025-01-01", updatedAt: "2025-01-01" },
      { ...owned, id: "empty", sourceAssetRef: null, status: "processing" },
      { ...owned, id: "child", visibility: "internal" },
      { ...owned, id: "sync", sourceAssetRef: { kind: "sync_recording", sourceId: "s" } },
      { ...owned, id: "foreign", sourceAssetRef: { kind: "recording", sourceId: "other" } },
    ];
    vi.spyOn(client, "getRecording").mockResolvedValue(session);
    vi.spyOn(client, "listAnalysisJobs").mockResolvedValue(jobs);
    const [card] = await library.buildLibraryItems({ jobs, recordings: [session], videos: [], syncRecordings: [] });
    const workspace = await library.resolveLibraryItemByRef(card.ref);
    for (const item of [card, workspace!]) {
      expect(item).toMatchObject({ primaryResultAnalysisJobId: "owned", activeAnalysisJobId: "active", analysisHistoryCount: 3 });
      expect(item.analysisJobs.map(job => job.id).sort()).toEqual(["active", "older", "owned"]);
      expect(resolveSelectedAnalysisJob(item, "older").selectedJobId).toBe("older");
      for (const id of ["old", "empty", "child", "sync", "foreign"]) {
        expect(resolveSelectedAnalysisJob(item, id)).toMatchObject({ invalidRequestedJob: true, selectedJobId: "owned" });
      }
    }
  });

  it("未知任务可见，单摄卡不能仅凭自动任务 ID 认领", () => {
    const session = { session_id: "s", status: "completed", video_id: "a", auto_analysis_job_id: "old" } as RecordingSession;
    const props = { session, onNavigate: vi.fn(), onRefresh: vi.fn(), onPlay: vi.fn() };
    const general = render(<AnalysisTaskCard job={old} onNavigate={vi.fn()} onDelete={vi.fn()} onCancel={vi.fn()} onToggleSelected={vi.fn()} />);
    expect(screen.getByText("来源未知")).toBeTruthy();
    expect(screen.queryByText("返回录制")).toBeNull();
    expect(screen.getByText("查看分析结果")).toBeTruthy();
    general.unmount();
    const card = render(<RecordingTaskCard {...props} jobs={[old]} />);
    expect(screen.queryByText("查看分析结果")).toBeNull();
    card.rerender(<RecordingTaskCard {...props} jobs={[{ ...old, sourceStatus: "verified_recording", sourceAssetRef: { kind: "recording", sourceId: "s" } }]} />);
    expect(screen.getByText("查看分析结果")).toBeTruthy();
  });

  it("Full 请求发送单摄 Session，旧字段和状态冲突不能覆盖服务端引用", async () => {
    const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(Response.json({
      ...old, sourceStatus: "verified_recording", sourceAssetRef: { kind: "recording", sourceId: "s" },
    }));
    const job = await client.createAnalysisJob({ videoId: "a", recordingSessionId: "s", metadata: old.metadata });
    expect(JSON.parse(String(fetch.mock.calls[0][1]?.body))).toMatchObject({ videoId: "a", recording_session_id: "s" });
    expect(job.sourceAssetRef).toEqual({ kind: "recording", sourceId: "s" });
    expect(client.normalizeAnalysisJobSummary({ ...job, sourceStatus: "upload" })).toMatchObject({ sourceStatus: "unknown", sourceAssetRef: null });
    expect(client.normalizeAnalysisJobSummary({ ...job, sourceAssetRef: undefined }).sourceStatus).toBe("unknown");
    expect(client.normalizeAnalysisJobSummary({ ...job, sourceAssetRef: null }).sourceAssetRef).toBeNull();
  });
});
