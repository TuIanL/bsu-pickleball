import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { LibraryCover } from "./LibraryCover";
import { coverLayout } from "./libraryCoverLayout";

describe("coverLayout（只映射 poster）", () => {
  it("单摄没有 poster 时使用单幅占位", () => {
    expect(coverLayout({ sourceType: "upload", cameraSetup: "single" })).toEqual({ kind: "single", src: undefined });
  });

  it("单摄使用 thumbnailUrl", () => {
    expect(coverLayout({ sourceType: "recording", thumbnailUrl: "/poster/a" })).toEqual({ kind: "single", src: "/poster/a" });
  });

  it("预录双摄按机位 poster 左右拼接", () => {
    expect(coverLayout({
      sourceType: "prerecorded",
      cameraPosterSources: { cam_1: "/poster/cam1", cam_2: "/poster/cam2" },
    })).toEqual({ kind: "dual", left: "/poster/cam1", right: "/poster/cam2" });
  });

  it("预录双摄缺一路 poster 时保留另一路", () => {
    expect(coverLayout({
      sourceType: "prerecorded",
      cameraPosterSources: { cam_2: "/poster/cam2" },
      thumbnailUrl: undefined,
    })).toEqual({ kind: "dual", left: undefined, right: "/poster/cam2" });
  });

  it("sync 双摄使用 merged poster 单图", () => {
    expect(coverLayout({ sourceType: "sync_recording", cameraSetup: "dual", thumbnailUrl: "/poster/merged" }))
      .toEqual({ kind: "single", src: "/poster/merged" });
  });
});

describe("LibraryCover 渲染", () => {
  it("预录双摄渲染两张 poster、双摄角标，各自错误时显示对应半幅占位", () => {
    const { container } = render(
      <LibraryCover
        item={{
          sourceType: "prerecorded",
          cameraSetup: "dual",
          cameraPosterSources: { cam_1: "/poster/cam1", cam_2: "/poster/cam2" },
        }}
        alt="测试比赛"
      />,
    );
    expect(screen.getByRole("img", { name: "测试比赛 · 机位 1" }).getAttribute("src")).toBe("/poster/cam1");
    expect(screen.getByRole("img", { name: "测试比赛 · 机位 2" }).getAttribute("src")).toBe("/poster/cam2");
    expect(screen.getByText("双摄")).toBeTruthy();

    fireEvent.error(screen.getByRole("img", { name: "测试比赛 · 机位 1" }));
    expect(container.querySelector('[data-cover-placeholder="cam_1"]')).toBeTruthy();
    expect(screen.getByRole("img", { name: "测试比赛 · 机位 2" }).getAttribute("src")).toBe("/poster/cam2");
    expect(container.querySelectorAll("video")).toHaveLength(0);
  });

  it("sync 双摄 merged poster 保持单图并显示角标", () => {
    render(
      <LibraryCover
        item={{ sourceType: "sync_recording", cameraSetup: "dual", thumbnailUrl: "/poster/merged" }}
        alt="合并比赛"
      />,
    );
    expect(screen.getByRole("img", { name: "合并比赛" }).getAttribute("src")).toBe("/poster/merged");
    expect(screen.getByText("双摄")).toBeTruthy();
    expect(screen.getByRole("img")).toBeTruthy();
  });

  it("poster 缺失或加载失败时显示球场纹理与 Video 图标", () => {
    const { container, rerender } = render(
      <LibraryCover item={{ sourceType: "upload", thumbnailUrl: "/poster/missing" }} />,
    );
    fireEvent.error(screen.getByRole("img", { name: "比赛封面" }));
    expect(container.querySelector('[data-cover-placeholder="single"]')).toBeTruthy();
    expect(container.querySelectorAll("video")).toHaveLength(0);

    rerender(<LibraryCover item={{ sourceType: "upload" }} />);
    expect(container.querySelector('[data-cover-placeholder="single"]')).toBeTruthy();
  });
});

afterEach(cleanup);
