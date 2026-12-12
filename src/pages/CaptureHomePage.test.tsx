import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { listFieldSessions } from "../services/analysisClient";
import type { FieldSession } from "../types/report";
import { CaptureHomePage } from "./CaptureHomePage";

vi.mock("../services/analysisClient", () => ({
  listFieldSessions: vi.fn(),
  completeFieldSession: vi.fn(),
  deleteFieldSession: vi.fn(),
}));

afterEach(cleanup);

it("采集首页过滤导入场次，并保留显式采集场次与旧数据", async () => {
  const session: FieldSession = {
    id: "fs_capture", title: "现场比赛", origin: "capture", venue: "", court_name: "",
    capture_mode: "match", match_format: "doubles", camera_setup: "dual", status: "completed",
    notes: "", created_at: "2026-12-10T00:00:00Z", updated_at: "2026-12-10T00:00:00Z",
  };
  vi.mocked(listFieldSessions).mockResolvedValue([
    { ...session, id: "fs_import", title: "导入比赛", origin: "prerecorded_import" },
    session,
    { ...session, id: "fs_old", title: "旧采集场次", origin: undefined },
  ]);
  render(<CaptureHomePage onNavigate={vi.fn()} />);
  expect(await screen.findByText("现场比赛")).toBeTruthy();
  expect(screen.getByText("旧采集场次")).toBeTruthy();
  expect(screen.queryByText("导入比赛")).toBeNull();
});
