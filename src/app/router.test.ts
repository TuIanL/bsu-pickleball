import { buildLibraryWorkspacePath } from "../services/libraryAnalysisVersion";
import { resolveAnalysisFlowOrigin } from "./navigationContext";
import type { NavigatePath } from "./navigationTypes";
import { describe, expect, it } from "vitest";
import { parsePath, parseLocation } from "./router";
import type { RouteState } from "./navigationTypes";

describe("parsePath", () => {
  const cases: { pathname: string; expected: Partial<RouteState> }[] = [
    // Core product routes
    { pathname: "/", expected: { name: "library", path: "/library", shellMode: "standard", navigationSection: "library" } },
    { pathname: "", expected: { name: "library", path: "/library", shellMode: "standard", navigationSection: "library" } },
    { pathname: "/upload", expected: { name: "upload", path: "/upload", shellMode: "landing", navigationSection: null } },
    { pathname: "/tasks", expected: { name: "tasks", path: "/tasks", shellMode: "standard", navigationSection: "analysis" } },
    { pathname: "/capture", expected: { name: "captureHome", path: "/capture", shellMode: "standard", navigationSection: "capture" } },
    { pathname: "/capture/new", expected: { name: "captureNew", path: "/capture/new", shellMode: "standard", navigationSection: "capture" } },
    { pathname: "/showcase/showcase-1", expected: { name: "showcase", path: "/showcase/showcase-1", runtimeId: "showcase-1", shellMode: "landing", navigationSection: null } },
    // captureConsole (dynamic sessionId)
    { pathname: "/capture/fs-1", expected: { name: "captureConsole", path: "/capture/fs-1", sessionId: "fs-1", shellMode: "capture", navigationSection: "capture" } },
    { pathname: "/capture/fs-1/analyze", expected: { name: "recording-analyze", path: "/capture/fs-1/analyze", sessionId: "fs-1", shellMode: "standard", navigationSection: "analysis" } },
    // Legacy segment URL redirects through the capture take to its Library analysis workspace.
    {
      pathname: "/capture/fs-1/takes/take-1/segments",
      expected: {
        name: "legacy-segments-redirect",
        path: "/capture/fs-1/takes/take-1/segments",
        takeId: "take-1",
        shellMode: "standard",
        navigationSection: "capture",
      },
    },
    {
      pathname: "/capture/fs-1/takes/take-1/scoring-calibration",
      expected: {
        name: "scoringCalibration",
        path: "/capture/fs-1/takes/take-1/scoring-calibration",
        fieldSessionId: "fs-1",
        takeId: "take-1",
        shellMode: "standard",
        navigationSection: "capture",
      },
    },
    // Workspace
    { pathname: "/workspace", expected: { name: "library", path: "/library", shellMode: "standard", navigationSection: "library" } },
    // Library
    { pathname: "/library", expected: { name: "library", path: "/library", shellMode: "standard", navigationSection: "library" } },
    {
      pathname: "/library/sync_recording/sync-1",
      expected: { name: "library-item", path: "/library/sync_recording/sync-1", kind: "sync_recording", sourceId: "sync-1", view: "overview", shellMode: "standard", navigationSection: "library" },
    },
    {
      pathname: "/library/upload/vid-9",
      expected: { name: "library-item", path: "/library/upload/vid-9", kind: "upload", sourceId: "vid-9", view: "overview", shellMode: "standard", navigationSection: "library" },
    },
    { pathname: "/library/recording/rec-2", expected: { name: "library-item", path: "/library/recording/rec-2", kind: "recording", sourceId: "rec-2", view: "overview", shellMode: "standard", navigationSection: "library" } },
    // Analysis routes
    { pathname: "/analysis/tasks", expected: { name: "analysis-tasks", path: "/analysis/tasks", shellMode: "standard", navigationSection: "analysis" } },
    { pathname: "/analysis/job-1", expected: { name: "analysis-job", path: "/analysis/job-1", jobId: "job-1", shellMode: "standard", navigationSection: "analysis" } },
    { pathname: "/analysis/job-1/details", expected: { name: "analysis-details", path: "/analysis/job-1/details", jobId: "job-1", shellMode: "standard", navigationSection: "analysis" } },
    { pathname: "/analysis/job-1/vision", expected: { name: "vision", path: "/analysis/job-1/vision", jobId: "job-1", shellMode: "standard", navigationSection: "analysis" } },
    { pathname: "/analysis/job-1/trajectory", expected: { name: "ball-trajectory", path: "/analysis/job-1/trajectory", jobId: "job-1", shellMode: "standard", navigationSection: "analysis" } },
    {
      pathname: "/analysis/job-1/reports/movement",
      expected: { name: "report", path: "/analysis/job-1/reports/movement", reportType: "movement", jobId: "job-1", shellMode: "standard", navigationSection: "reports" },
    },
    {
      pathname: "/analysis/job-1/reports/diagnosis",
      expected: { name: "report", path: "/analysis/job-1/reports/diagnosis", reportType: "diagnosis", jobId: "job-1", shellMode: "standard", navigationSection: "reports" },
    },
    {
      pathname: "/analysis/job-1/reports/performance",
      expected: { name: "report", path: "/analysis/job-1/reports/performance", reportType: "performance", jobId: "job-1", shellMode: "standard", navigationSection: "reports" },
    },
    // Standalone reports
    { pathname: "/reports/movement", expected: { name: "report", path: "/reports/movement", reportType: "movement", shellMode: "standard", navigationSection: "reports" } },
    { pathname: "/reports/diagnosis", expected: { name: "report", path: "/reports/diagnosis", reportType: "diagnosis", shellMode: "standard", navigationSection: "reports" } },
    // Camera
    { pathname: "/camera", expected: { name: "camera-hub", path: "/camera", shellMode: "standard", navigationSection: "devices" } },
    // v1.0 隐藏页面
    { pathname: "/training", expected: { name: "library", path: "/library", shellMode: "standard", navigationSection: "library" } },
    { pathname: "/hardware", expected: { name: "library", path: "/library", shellMode: "standard", navigationSection: "library" } },
    // Standalone vision
    { pathname: "/vision", expected: { name: "vision", path: "/vision", shellMode: "standard", navigationSection: "analysis" } },
    // Recording workspace
    { pathname: "/recording/sess-1", expected: { name: "recordingWorkspace", path: "/recording/sess-1", sessionId: "sess-1", shellMode: "standard", navigationSection: "videos" } },
    // Upload with query params
    {
      pathname: "/upload?videoId=video-1&source=recording",
      expected: { name: "upload", path: "/upload", videoId: "video-1", source: "recording", shellMode: "landing", navigationSection: null },
    },
    // Unknown -> landing
    { pathname: "/unknown", expected: { name: "landing", path: "/", shellMode: "landing", navigationSection: null } },
  ];

  it.each(cases)("parses $pathname -> $expected.name", ({ pathname, expected }) => {
    const result = parsePath(pathname);
    for (const key of Object.keys(expected) as (keyof RouteState)[]) {
      expect(result[key]).toEqual(expected[key]);
    }
  });

  it.each(["/", "/training", "/hardware"]) ("redirects %s to the library route", (pathname) => {
    expect(parseLocation(pathname, "")).toMatchObject({
      name: "library",
      path: "/library",
      shellMode: "standard",
      navigationSection: "library",
    });
  });
});

describe("parseLocation", () => {
  it("keeps only supported recording camera slots from the query", () => {
    expect(parseLocation("/capture/session-1/analyze", "?cam=cam_2")).toMatchObject({
      name: "recording-analyze",
      sessionId: "session-1",
      cam: "cam_2",
    });
    expect(parseLocation("/capture/session-1/analyze", "?cam=x")).not.toHaveProperty("cam");
  });

  it("parses analysis and library query state for route consumers", () => {
    expect(parseLocation("/analysis/job-1", "?return=%2Flibrary%2Frecording%2Frec-1")).toMatchObject({
      name: "analysis-job",
      returnParam: "/library/recording/rec-1",
    });
    expect(parseLocation("/capture/takes/take-1/analyze", "?session=sync-1&return=%2Flibrary%2Fsync_recording%2Fsync-1")).toMatchObject({
      name: "multiview-setup",
      routeSessionId: "sync-1",
      returnParam: "/library/sync_recording/sync-1",
    });
    expect(parseLocation("/library/recording/rec-1", "?analysisJob=job-1")).toMatchObject({
      name: "library-item",
      analysisJobId: "job-1",
    });
  });

  it("parses initial load with pathname and search", () => {
    const result = parseLocation("/upload", "?videoId=video-1&source=recording");
    expect(result).toEqual({
      name: "upload",
      path: "/upload",
      videoId: "video-1",
      source: "recording",
      shellMode: "landing",
      navigationSection: null,
    });
  });

  it("parses initial load without search on upload", () => {
    const result = parseLocation("/upload", "");
    expect(result).toEqual({ name: "upload", path: "/upload", shellMode: "landing", navigationSection: null });
  });

  it("hands normal routes through to parsePath ignoring search", () => {
    const result = parseLocation("/tasks", "?foo=bar");
    expect(result).toEqual({ name: "tasks", path: "/tasks", shellMode: "standard", navigationSection: "analysis" });
  });

  it("parses library-item view from query with fallback", () => {
    expect(parseLocation("/library/recording/rec-1", "?view=report")).toMatchObject({
      name: "library-item",
      kind: "recording",
      sourceId: "rec-1",
      view: "report",
    });
    expect(parseLocation("/library/recording/rec-1", "?view=invalid")).toMatchObject({
      name: "library-item",
      view: "overview",
    });
    expect(parseLocation("/library/upload/v1", "")).toMatchObject({
      name: "library-item",
      view: "overview",
    });
    expect(parseLocation("/library/sync_recording/sync-1", "?view=segments")).toMatchObject({
      name: "library-item",
      view: "overview",
    });
  });

  it("legacy segments URL discards boundary-review mode during redirect routing", () => {
    expect(parseLocation("/capture/fs-1/takes/take-1/segments", "?mode=boundary-review")).toMatchObject({
      name: "legacy-segments-redirect",
      takeId: "take-1",
    });
  });

  it("restores the dual-camera task tab and session from the URL", () => {
    expect(parseLocation("/analysis/tasks", "?source=sync_recording&session=sync-1")).toMatchObject({
      name: "analysis-tasks",
      taskSource: "sync_recording",
      taskSessionId: "sync-1",
    });
  });

  it("preserves a safe workbench return path across direct loads", () => {
    expect(parseLocation("/sync-calibration", "?take=take-1&return=%2Fcapture%2Ftakes%2Ftake-1%2Fanalyze")).toMatchObject({
      name: "sync-calibration",
      captureTakeId: "take-1",
      returnPath: "/capture/takes/take-1/analyze",
    });
    expect(parseLocation("/sync-calibration", "?take=take-1&return=https%3A%2F%2Fevil.invalid")).toMatchObject({
      name: "sync-calibration",
      captureTakeId: "take-1",
      returnPath: undefined,
    });
  });

  it("falls back to the upload task tab for an invalid URL source", () => {
    expect(parseLocation("/analysis/tasks", "?source=unknown")).toMatchObject({
      name: "analysis-tasks",
      taskSource: "upload",
    });
  });

  // ── vision 证据 seek 契约（performance finding → 视频证据跳转）──

  it("parses vision t param in milliseconds", () => {
    expect(parseLocation("/analysis/job-1/vision", "?t=184200")).toMatchObject({
      name: "vision",
      jobId: "job-1",
      seekToMs: 184200,
    });
  });

  it("ignores invalid vision t params (negative / non-numeric)", () => {
    const negative = parseLocation("/analysis/job-1/vision", "?t=-1");
    expect(negative).toMatchObject({ name: "vision", jobId: "job-1" });
    expect("seekToMs" in negative).toBe(false);
    const nonNumeric = parseLocation("/analysis/job-1/vision", "?t=abc");
    expect(nonNumeric).toMatchObject({ name: "vision", jobId: "job-1" });
    expect("seekToMs" in nonNumeric).toBe(false);
  });

  it("rounds fractional vision t params to milliseconds", () => {
    expect(parseLocation("/analysis/job-1/vision", "?t=184200.6")).toMatchObject({
      name: "vision",
      jobId: "job-1",
      seekToMs: 184201,
    });
  });

  // ── analysis 系列路由 return → 导航段覆盖（Library / capture origin 高亮）──

  it("overrides navigationSection to library for a library return on analysis routes", () => {
    expect(parseLocation("/analysis/job-1", "?return=%2Flibrary%2Fsync_recording%2Fsync-1%3Fview%3Doverview")).toMatchObject({
      name: "analysis-job",
      jobId: "job-1",
      navigationSection: "library",
    });
    expect(parseLocation("/analysis/job-1/vision", "?return=%2Flibrary%2Frecording%2Frec-1%3Fview%3Doverview")).toMatchObject({
      name: "vision",
      jobId: "job-1",
      navigationSection: "library",
    });
  });

  it("overrides navigationSection to capture for a capture return", () => {
    expect(parseLocation("/analysis/job-1", "?return=%2Fcapture%2Ffs-1")).toMatchObject({
      name: "analysis-job",
      jobId: "job-1",
      navigationSection: "capture",
    });
  });

  it("keeps the original navigationSection when return is absent or invalid", () => {
    expect(parseLocation("/analysis/job-1", "")).toMatchObject({
      name: "analysis-job",
      jobId: "job-1",
      navigationSection: "analysis",
    });
    expect(parseLocation("/analysis/job-1", "?return=https%3A%2F%2Fevil.invalid%2Fx")).toMatchObject({
      name: "analysis-job",
      jobId: "job-1",
      navigationSection: "analysis",
    });
  });

  it("does not override navigationSection on non-analysis routes", () => {
    expect(parseLocation("/library/upload/vid-1", "?return=%2Flibrary%2Fupload%2Fvid-1")).toMatchObject({
      name: "library-item",
      navigationSection: "library",
    });
  });
});

it("解析比赛库导入页并生成、解析导入素材详情地址", () => {
  const importPage: NavigatePath = "/library/import";
  expect(parseLocation(importPage, "")).toEqual({
    name: "library-import", path: importPage, shellMode: "standard", navigationSection: "library",
  });

  const path = buildLibraryWorkspacePath({ kind: "prerecorded", sourceId: "ct_import" }, { view: "video" });
  expect(path).toBe("/library/prerecorded/ct_import?view=video");
  const url = new URL(path, "http://localhost");
  expect(parseLocation(url.pathname, url.search)).toMatchObject({
    name: "library-item", kind: "prerecorded", sourceId: "ct_import", view: "video", shellMode: "standard", navigationSection: "library",
  });
  expect(resolveAnalysisFlowOrigin(path)).toEqual({
    kind: "library", itemKind: "prerecorded", sourceId: "ct_import", returnPath: path,
  });
});
