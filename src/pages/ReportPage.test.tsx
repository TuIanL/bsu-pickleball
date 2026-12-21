import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ReportPage } from "./ReportPage";

afterEach(() => {
  cleanup();
  window.localStorage.removeItem("reportLegacy");
  window.history.replaceState({}, "", "/");
});

describe("ReportPage 训练入口", () => {
  it("不显示通往隐藏训练页的按钮或链接", () => {
    window.localStorage.setItem("reportLegacy", "1");

    render(<ReportPage onNavigate={vi.fn()} reportType="movement" />);

    expect(screen.queryByRole("button", { name: /查看相关训练|打开训练计划/ })).toBeNull();
    expect(screen.queryByRole("link", { name: /训练/ })).toBeNull();
  });
});
