import { describe, expect, it } from "vitest";
import {
  adaptPipelineResultToReport,
  playerSideFromId,
  tracksToPlayerMarkers,
} from "./pipelineReportAdapter";
import type { AnalysisJobSummary, AnalysisPipelineResult } from "../types/report";
import { demoAnalysisReport } from "../data/demoData";

function makeResult(trackIds: string[]): AnalysisPipelineResult {
  return {
    job_id: "job-test",
    status: "completed",
    generated_at: "2026-08-15T00:00:00Z",
    message: "ok",
    stages: [],
    artifacts: {} as AnalysisPipelineResult["artifacts"],
    tracks: trackIds.map((track_id, index) => ({
      track_id,
      frame_index: index,
      timestamp_seconds: index,
      court_point: { x: 5 + index, y: 10 + index, valid: true },
      image_point: { x: 0, y: 0 },
      confidence: 0.9,
      side: "unknown",
    })) as AnalysisPipelineResult["tracks"],
    metrics: {
      distances: [],
      speeds: [],
      kitchen_dwell: [],
      doubles_spacing: [],
      heatmap: { rows: 0, cols: 0, cells: [] },
    },
  };
}

function makeJob(): AnalysisJobSummary {
  return {
    id: "job-adapter-test",
    status: "completed",
    stage: "report",
    progress: 100,
    createdAt: "2026-08-15T00:00:00Z",
    updatedAt: "2026-08-15T00:00:00Z",
    analysisMode: "limited",
    metadata: {
      fileName: "fixture.mp4",
      matchTitle: "测试比赛",
      venue: "测试球场",
      matchDate: "2026-08-15",
      matchFormat: "doubles",
      cameraAngle: "elevated",
      athleteLabel: "测试球员",
      level: "MVP",
    },
    stages: [],
  } as unknown as AnalysisJobSummary;
}

describe("tracksToPlayerMarkers (fix-multiview-player-identity D2)", () => {
  it("乱序输入按 Player_N 数字升序排序，team 按槽位语义分侧", () => {
    const result = makeResult(["Player_2", "Player_4", "Player_1", "Player_3"]);
    const markers = tracksToPlayerMarkers(result, true);
    expect(markers.map((m) => m.id)).toEqual([
      "Player_1",
      "Player_2",
      "Player_3",
      "Player_4",
    ]);
    expect(markers.map((m) => m.team)).toEqual(["near", "near", "far", "far"]);
    expect(markers.map((m) => m.label)).toEqual(["A", "B", "C", "D"]);
  });

  it("单打模式：Player_1=near、Player_2=far", () => {
    const result = makeResult(["Player_2", "Player_1"]);
    const markers = tracksToPlayerMarkers(result, false);
    expect(markers.map((m) => m.id)).toEqual(["Player_1", "Player_2"]);
    expect(markers.map((m) => m.team)).toEqual(["near", "far"]);
  });

  it("非 canonical track_id 回退按 court y 推断且不崩溃", () => {
    const result = makeResult(["global_player_1", "global_player_2"]);
    const markers = tracksToPlayerMarkers(result, true);
    // court_point.y 依次为 10, 11 → 均 < 22 → near
    expect(markers.every((m) => m.team === "near")).toBe(true);
    expect(markers).toHaveLength(2);
  });
});

describe("playerSideFromId", () => {
  it("双打 1/2=near、3/4=far", () => {
    expect(playerSideFromId("Player_1", true)).toBe("near");
    expect(playerSideFromId("Player_2", true)).toBe("near");
    expect(playerSideFromId("Player_3", true)).toBe("far");
    expect(playerSideFromId("Player_4", true)).toBe("far");
  });

  it("单打 1=near、2=far", () => {
    expect(playerSideFromId("Player_1", false)).toBe("near");
    expect(playerSideFromId("Player_2", false)).toBe("far");
  });

  it("非 canonical 返回 null", () => {
    expect(playerSideFromId("candidate_3", true)).toBeNull();
    expect(playerSideFromId("track_7", false)).toBeNull();
  });
});

describe("pipeline 报告占位内容", () => {
  it("不输出空动作诊断、固定推荐练习或移动数据完整度评分", () => {
    const report = adaptPipelineResultToReport(makeJob(), makeResult(["Player_1"]), demoAnalysisReport);

    expect(report.diagnoses).toEqual([]);
    expect(report.drillRecommendations).toEqual([]);
    expect(report.skillRatings).toEqual([]);
    expect(report.reportDefinitions.some((definition) => definition.type === "diagnosis")).toBe(false);
    expect(JSON.stringify(report)).not.toContain("移动数据完整度");
  });

  it("缺少显式报告模板时不提供 demo 默认报告", () => {
    expect(() => adaptPipelineResultToReport(makeJob(), null)).toThrow("不提供 demo 默认报告");
  });
});
