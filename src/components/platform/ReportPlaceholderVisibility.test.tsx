import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RecommendedDrills } from "../RecommendedDrills";
import { ReportVisualization } from "./ReportVisualization";
import { SkillRatings } from "./SkillRatings";
import type { ReportDefinition } from "../../types/report";

describe("空报告列表的卡片可见性", () => {
  afterEach(() => {
    cleanup();
  });

  it("隐藏空动作诊断、推荐练习和技能评分卡片", () => {
    const definition: ReportDefinition = {
      type: "diagnosis",
      title: "动作诊断暂不可用",
      eyebrow: "动作诊断报告",
      summary: "当前没有动作诊断证据。",
      heroMetric: "N/A",
      heroMetricLabel: "姿态诊断",
      visualization: "diagnosis",
      metrics: [],
      insights: [],
      trainingLink: "",
    };

    render(
      <>
        <ReportVisualization definition={definition} diagnoses={[]} movementPath={[]} />
        <RecommendedDrills drills={[]} onNavigate={vi.fn()} />
        <SkillRatings ratings={[]} />
      </>,
    );

    expect(screen.queryByText("动作诊断暂不可用")).toBeNull();
    expect(screen.queryByText("推荐训练")).toBeNull();
    expect(screen.queryByText("六维能力评分")).toBeNull();
  });
});
