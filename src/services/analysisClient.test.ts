import { afterEach, describe, expect, it, vi } from "vitest";
import {
  cancelPrerecordedImportJob,
  confirmSyncAnchors,
  deletePrerecordedImport,
  getActivePrerecordedImportJob,
  getPrerecordedImport,
  getPrerecordedImportDefaults,
  getPrerecordedImportJob,
  listPrerecordedImports,
  pickPrerecordedImportFile,
  precheckPrerecordedImport,
  startPrerecordedImport,
  updatePrerecordedImport,
  createAnalysisJob,
  createMultiviewAnalysisJob,
  deleteRecordingAnalysis,
  getAnalysisReport,
  getAnalysisResult,
  getCaptureTake,
  getStructuredVizData,
  getMultiviewBallStereoEvidence,
  getShotRallyEvents,
  getShotLandings,
  getSyncAnchorExportUrl,
  getSyncAnchorStatus,
  listAnalysisJobs,
  saveSyncAnchorDraft,
} from "./analysisClient";
import structuredVisualizationFixture from "../test/fixtures/structured-visualization.zone-stats.v1.json";

describe("analysis job compatibility", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("keeps legacy metadata readable without inferring ownership", async () => {
    const legacyJob = {
      id: "job-legacy-recording",
      status: "completed",
      stage: "report",
      progress: 100,
      createdAt: "2026-08-03T00:00:00.000Z",
      updatedAt: "2026-08-03T00:00:00.000Z",
      metadata: {
        fileName: "legacy.mp4",
        matchTitle: "历史任务",
        venue: "测试球场",
        matchDate: "2026-08-03",
        matchFormat: "doubles",
        cameraAngle: "baseline",
        athleteLabel: "Player A",
        level: "MVP",
        recording_session_id: "rec-legacy",
        camera_slot: "cam_2",
      },
      stages: [],
    };

    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify([legacyJob]), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );

    const [job] = await listAnalysisJobs();

    expect(job.recordingSessionId).toBeUndefined();
    expect(job.cameraSlot).toBeUndefined();
    expect(job.sourceStatus).toBe("unknown");
    expect(job.sourceAssetRef).toBeNull();
    expect(job.metadata.recording_session_id).toBe("rec-legacy");
    expect(job.metadata.camera_slot).toBe("cam_2");
  });

  it("reports malformed core analysis reads with endpoint context", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify([{ id: "job-bad", status: "processing", progress: "34" }]), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );
    await expect(listAnalysisJobs()).rejects.toThrow(/Invalid analysis job list payload/);
  });

  it("validates the essential fields in analysis result and CaptureTake payloads", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(JSON.stringify({ job_id: "job-bad", status: "completed", metrics: {}, tracks: [], artifacts: {} }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ id: "take-bad", revision: "new" }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }));

    await expect(getAnalysisResult("job-bad")).rejects.toThrow(/Invalid analysis result payload/);
    await expect(getCaptureTake("take-bad")).rejects.toThrow(/Invalid capture take payload/);
  });

  it("reads Parent-owned multiview stereo evidence through the scoped artifact URL", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({
        schema_version: "multiview_ball_stereo_evidence.v1",
        measurements: [],
      }), { status: 200, headers: { "content-type": "application/json" } }),
    );

    const result = {
      artifacts: {
        multiview_ball_stereo_evidence_url: "/api/analysis/jobs/job-parent/artifacts/multiview-ball-stereo-evidence",
      },
    } as never;
    await expect(getMultiviewBallStereoEvidence(result)).resolves.toMatchObject({
      schema_version: "multiview_ball_stereo_evidence.v1",
    });
    expect(fetch).toHaveBeenCalledWith(
      expect.stringContaining("/api/analysis/jobs/job-parent/artifacts/multiview-ball-stereo-evidence"),
      expect.any(Object),
    );
  });

  it("reads the job-scoped structured visualization artifact without replacing it with demo data", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(structuredVisualizationFixture), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );

    const data = await getStructuredVizData("job-zone-fixture");
    expect(data?.zone_stats?.players[0]?.id).toBe("Player_1");
    expect(data?.zone_stats?.players[0]?.zones).toHaveLength(3);
    expect(fetch).toHaveBeenCalledWith(
      expect.stringContaining("/api/analysis/jobs/job-zone-fixture/visualization-data"),
      expect.any(Object),
    );
  });

  it("preserves a missing historical structured artifact for the evidence layer to classify", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("not found", { status: 404 }));
    await expect(getStructuredVizData("job-old")).rejects.toMatchObject({ status: 404 });
  });

  it("does not turn a real API failure into a local demo job", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("backend offline"));

    await expect(createAnalysisJob({
      metadata: {
        fileName: "real.mp4",
        matchTitle: "真实任务",
        venue: "测试球场",
        matchDate: "2026-08-03",
        matchFormat: "doubles",
        cameraAngle: "baseline",
        athleteLabel: "Player A",
        level: "MVP",
      },
      videoId: "video-real",
    })).rejects.toMatchObject({
      name: "AnalysisApiError",
      isNetworkError: true,
    });
  });

  it("does not create or read local demo jobs when the backend fails", async () => {
    const metadata = {
      fileName: "demo.mp4",
      matchTitle: "样例任务",
      venue: "测试球场",
      matchDate: "2026-08-03",
      matchFormat: "doubles" as const,
      cameraAngle: "baseline" as const,
      athleteLabel: "Player A",
      level: "MVP" as const,
    };

    window.localStorage.setItem("pre-pickleball-analysis-jobs", JSON.stringify({
      "job-local-demo": {
        summary: { id: "job-local-demo", analysisMode: "demo", metadata, stages: [] },
        report: { source: "job", jobId: "job-local-demo" },
      },
    }));
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(JSON.stringify({ detail: "source required" }), {
        status: 400,
        headers: { "content-type": "application/json" },
      }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ detail: "database unavailable" }), {
        status: 503,
        headers: { "content-type": "application/json" },
      }))
      .mockResolvedValueOnce(new Response("missing", { status: 404 }))
      .mockResolvedValueOnce(new Response("missing", { status: 404 }));

    await expect(createAnalysisJob({ metadata })).rejects.toMatchObject({ status: 400 });
    await expect(listAnalysisJobs()).rejects.toMatchObject({ name: "AnalysisApiError" });
    await expect(getAnalysisReport("job-local-demo")).resolves.toBeNull();
    await expect(getAnalysisResult("job-local-demo")).resolves.toBeNull();
  });

  it("treats a missing historical shot-rally artifact as unavailable", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("not found", { status: 404 }));
    const result = { artifacts: { shot_rally_events_url: "/api/analysis/jobs/job-old/artifacts/shot-rally-events" } } as never;

    await expect(getShotRallyEvents(result)).resolves.toBeNull();
  });

  it("surfaces malformed shot-rally artifact payloads to the independent card state", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("{malformed", { status: 200, headers: { "content-type": "application/json" } }));
    const result = { artifacts: { shot_rally_events_url: "/api/analysis/jobs/job-bad/artifacts/shot-rally-events" } } as never;

    await expect(getShotRallyEvents(result)).rejects.toBeTruthy();
  });

  it("loads, validates, and handles missing shot landing artifacts", async () => {
    const result = { artifacts: { shot_landings_url: "/api/analysis/jobs/job-landing/artifacts/shot-landings" } } as never;
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(JSON.stringify({
      schema_version: "shot-landings.v1", job_id: "job-landing", status: "available", detail: "ok",
      generated_at: "2026-09-21T00:00:00Z", normalization_profile: { profile_id: "landing-orientation.v1", parameters: {} },
      zone_profiles: {}, landings: [], summary: { shot_count: 0 },
    }), { status: 200, headers: { "content-type": "application/json" } }));
    await expect(getShotLandings(result)).resolves.toMatchObject({ schema_version: "shot-landings.v1" });
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response("missing", { status: 404 }));
    await expect(getShotLandings(result)).resolves.toBeNull();
    await expect(getShotLandings({ artifacts: {} } as never)).resolves.toBeNull();
  });

  it("rejects a malformed shot landing payload", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ schema_version: "shot-landings.v1" }), { status: 200, headers: { "content-type": "application/json" } }));
    await expect(getShotLandings({ artifacts: { shot_landings_url: "/bad" } } as never)).rejects.toThrow("Invalid shot-landings.v1 payload");
  });

  it("preserves HTTP errors instead of reading unrelated local jobs", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ detail: "database unavailable" }), {
        status: 503,
        statusText: "Service Unavailable",
        headers: { "content-type": "application/json" },
      }),
    );

    await expect(listAnalysisJobs()).rejects.toMatchObject({
      name: "AnalysisApiError",
      status: 503,
      isNetworkError: false,
      backendDetail: "database unavailable",
    });
  });

  it("keeps structured sync-anchor errors intact for conflict and validation UI", async () => {
    const errorBody = {
      code: "revision_conflict",
      message: "sync anchor revision conflict",
      current_revision: 4,
      issues: [],
    };
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(errorBody), { status: 409, statusText: "Conflict", headers: { "content-type": "application/json" } }),
    );

    await expect(saveSyncAnchorDraft("take-1", {
      reference_camera: "camera-a",
      cameras: ["camera-a", "camera-b"],
      anchors: [],
      expected_revision: 3,
    })).rejects.toMatchObject({ status: 409, backendDetail: JSON.stringify(errorBody) });
  });

  it("uses the dedicated sync-anchor endpoints and leaves export read-only", async () => {
    const status = {
      capture_take_id: "take-1",
      state: "confirmed",
      analysis_allowed: true,
      reason_codes: [],
      source: "manual_anchors",
      revision: 4,
      provenance: [],
      invalidation_reasons: [],
    };
    const fetchMock = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(JSON.stringify(status), { status: 200, headers: { "content-type": "application/json" } }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ status, calibration: {}, anchors: { reference_camera: "camera-a", cameras: [], anchors: [] } }), { status: 200, headers: { "content-type": "application/json" } }));

    await expect(getSyncAnchorStatus("take-1")).resolves.toMatchObject({ state: "confirmed", revision: 4 });
    await expect(confirmSyncAnchors("take-1", {
      reference_camera: "camera-a",
      cameras: ["camera-a", "camera-b"],
      anchors: [],
      expected_revision: 4,
    })).resolves.toMatchObject({ status: { state: "confirmed" } });
    expect(getSyncAnchorExportUrl("take-1")).toContain("/api/capture-takes/take-1/sync-anchors/export");
    expect(fetchMock.mock.calls[0][0]).toContain("/sync-anchors/status");
    expect(fetchMock.mock.calls[1][1]?.method).toBe("POST");
  });

  it("sends a multiview clip only when the caller enables it", async () => {
    const responseJob = {
      id: "job-multiview",
      status: "queued",
      stage: "queue",
      progress: 10,
      createdAt: "2026-08-03T00:00:00.000Z",
      updatedAt: "2026-08-03T00:00:00.000Z",
      metadata: {
        fileName: "dual.mp4",
        matchTitle: "双摄",
        venue: "测试球场",
        matchDate: "2026-08-03",
        matchFormat: "doubles",
        cameraAngle: "baseline",
        athleteLabel: "Player A",
        level: "MVP",
      },
      stages: [],
    };
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(responseJob), { status: 200, headers: { "content-type": "application/json" } }),
    );
    const metadata = { ...responseJob.metadata, matchFormat: "doubles", cameraAngle: "baseline", level: "MVP" } as const;
    await createMultiviewAnalysisJob({
      metadata,
      referenceViewId: "cam_1",
      clipStartMs: 2000,
      clipEndMs: 4000,
      enableModelInference: true,
      enablePoseInference: false,
      segmentationRequired: false,
      views: [
        { viewId: "cam_1", videoId: "v1", calibrationId: "c1", courtOrientation: "identity" },
        { viewId: "cam_2", videoId: "v2", calibrationId: "c2", courtOrientation: "rotate_180" },
      ],
    });
    const body = JSON.parse(String(fetchMock.mock.calls[0][1]?.body));
    expect(body.clipStartMs).toBe(2000);
    expect(body.clipEndMs).toBe(4000);
    expect(body.enableModelInference).toBe(true);
    expect(body.enablePoseInference).toBe(false);
    expect(body.segmentationRequired).toBe(false);
    expect(body.multiview.executionMode).toBe("late_fusion_v1");

    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(responseJob), { status: 200, headers: { "content-type": "application/json" } }),
    );
    await createMultiviewAnalysisJob({
      metadata,
      referenceViewId: "cam_1",
      views: [
        { viewId: "cam_1", videoId: "v1", calibrationId: "c1", courtOrientation: "identity" },
        { viewId: "cam_2", videoId: "v2", calibrationId: "c2", courtOrientation: "rotate_180" },
      ],
    });
    const bodyWithoutClip = JSON.parse(String(fetchMock.mock.calls[1][1]?.body));
    expect(bodyWithoutClip).not.toHaveProperty("clipStartMs");
    expect(bodyWithoutClip).not.toHaveProperty("clipEndMs");

    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(responseJob), { status: 200, headers: { "content-type": "application/json" } }),
    );
    await createMultiviewAnalysisJob({
      metadata,
      referenceViewId: "cam_1",
      executionMode: "joint_tracking_v2",
      views: [
        { viewId: "cam_1", cameraId: "hardware-a", videoId: "v1", calibrationId: "c1", courtOrientation: "identity" },
        { viewId: "cam_2", cameraId: "hardware-b", videoId: "v2", calibrationId: "c2", courtOrientation: "rotate_180" },
      ],
    });
    const jointBody = JSON.parse(String(fetchMock.mock.calls[2][1]?.body));
    expect(jointBody.multiview.executionMode).toBe("joint_tracking_v2");
    expect(jointBody.multiview.views[1].cameraId).toBe("hardware-b");
  });
});

describe("deleteRecordingAnalysis", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("calls the recording-scoped analysis delete endpoint", async () => {
    const results = [
      { job_id: "job-parent", status: "deleted", detail: "ok" },
      { job_id: "job-single", status: "blocked", detail: "active" },
    ];
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(results), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );

    const out = await deleteRecordingAnalysis("sync_1");

    expect(out).toEqual(results);
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toContain("/api/sync-recordings/sync_1/analysis");
    expect(init?.method).toBe("DELETE");
  });

  it("surfaces blocked results without treating them as deleted", async () => {
    const results = [
      { job_id: "job-active", status: "blocked", detail: "analysis in progress" },
    ];
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(results), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );

    const out = await deleteRecordingAnalysis("sync_1");
    expect(out).toHaveLength(1);
    expect(out[0].status).toBe("blocked");
  });
});

describe("预录双机位导入 API", () => {
  afterEach(() => vi.restoreAllMocks());

  const paths = { cam_1_path: "/source/a.mp4", cam_2_path: "/source/b.mp4", storage_root: "/managed" };
  const request = {
    ...paths,
    title: "",
    venue: "",
    court_name: "",
    match_format: "doubles",
    capture_mode: "match",
    match_date: null,
    camera_labels: { cam_1: "A 机位", cam_2: "B 机位" },
    confirm_swapped: true,
  } as const;

  function response(payload: unknown, status = 200) {
    return new Response(JSON.stringify(payload), { status, headers: { "content-type": "application/json" } });
  }

  it.each([
    [200, { status: "existing", take_id: "ct_a", job_id: null }],
    [202, { status: "running", take_id: null, job_id: "pimp_a" }],
  ])("返回开始导入的 %i 响应体", async (status, payload) => {
    const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(response(payload, status));
    await expect(startPrerecordedImport(request)).resolves.toEqual(payload);
    expect(fetch).toHaveBeenCalledWith(expect.stringMatching(/\/api\/prerecorded-imports$/), expect.objectContaining({
      method: "POST", body: JSON.stringify(request),
    }));
  });

  it.each([
    [409, { code: "swapped_requires_confirmation", take_id: "ct_swapped" }],
    [409, { code: "import_in_progress", job_id: "pimp_active" }],
    [422, { code: "precheck_failed", precheck: { ok: false } }],
    [409, { code: "analysis_references" }],
  ])("HTTP %i 保留导入 API 的原始 detail 与现有字符串", async (status, detail) => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(response({ detail }, status));
    const pending = detail.code === "analysis_references" ? deletePrerecordedImport("ct_a") : startPrerecordedImport(request);
    await expect(pending).rejects.toMatchObject({
      name: "AnalysisApiError",
      status,
      detail,
      backendDetail: JSON.stringify(detail),
    });
  });

  it("按约定发送选择、预检、轮询、取消、列表、详情和编辑请求", async () => {
    const job = { job_id: "pimp_a", status: "running" };
    const source = { take_id: "ct_a" };
    const defaults = { storage_root: paths.storage_root, source: "last_import" };
    const patch = { display_title: "比赛", display_date: "2026-12-11" };
    const fetch = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(response({ canceled: false, path: paths.cam_1_path }))
      .mockResolvedValueOnce(response(defaults))
      .mockResolvedValueOnce(response({ ok: true }))
      .mockResolvedValueOnce(response({ job }))
      .mockResolvedValueOnce(response(job))
      .mockResolvedValueOnce(response({ ...job, cancel_requested: true }))
      .mockResolvedValueOnce(response({ items: [source] }))
      .mockResolvedValueOnce(response(source))
      .mockResolvedValueOnce(response({ ...source, ...patch }))
      .mockResolvedValueOnce(response({ status: "deleted", take_id: source.take_id }));

    await expect(pickPrerecordedImportFile("cam_1")).resolves.toEqual({ canceled: false, path: paths.cam_1_path });
    await expect(getPrerecordedImportDefaults()).resolves.toEqual(defaults);
    await expect(precheckPrerecordedImport(paths)).resolves.toEqual({ ok: true });
    await expect(getActivePrerecordedImportJob()).resolves.toEqual(job);
    await expect(getPrerecordedImportJob(job.job_id)).resolves.toEqual(job);
    await expect(cancelPrerecordedImportJob(job.job_id)).resolves.toEqual({ ...job, cancel_requested: true });
    await expect(listPrerecordedImports()).resolves.toEqual([source]);
    await expect(getPrerecordedImport(source.take_id)).resolves.toEqual(source);
    await expect(updatePrerecordedImport(source.take_id, patch)).resolves.toEqual({ ...source, ...patch });
    await expect(deletePrerecordedImport(source.take_id)).resolves.toEqual({ status: "deleted", take_id: source.take_id });

    expect(fetch.mock.calls.map(([url, init]) => [
      String(url).split("/api/prerecorded-imports")[1],
      init?.method ?? "GET",
      init?.body ? JSON.parse(String(init.body)) : undefined,
    ])).toEqual([
      ["/pick-file", "POST", { slot: "cam_1" }],
      ["/defaults", "GET", undefined],
      ["/precheck", "POST", paths],
      ["/jobs/active", "GET", undefined],
      ["/jobs/pimp_a", "GET", undefined],
      ["/jobs/pimp_a/cancel", "POST", undefined],
      ["", "GET", undefined],
      ["/ct_a", "GET", undefined],
      ["/ct_a", "PATCH", patch],
      ["/ct_a", "DELETE", undefined],
    ]);
  });
});
