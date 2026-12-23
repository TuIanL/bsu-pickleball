import { expect, it } from "vitest";
import { strokeLabels, type StrokeShot } from "./strokeLabels";

const shot: StrokeShot = { contact_ms: 1000, hitter_player_id: "P1", ownership_status: "confirmed", stroke_type: "forehand" };

it("includes both contact window boundaries", () => {
  for (const t of [0.8, 1.8]) expect(strokeLabels([shot], t).get("P1")).toBe("正手");
  for (const t of [0.799, 1.801]) expect(strokeLabels([shot], t).size).toBe(0);
});

it("keeps the closest started shot and resolves each player separately", () => {
  const shots: StrokeShot[] = [
    { ...shot, contact_ms: 1500, stroke_type: "backhand" }, shot,
    { ...shot, stage: "serve", hitter_player_id: "P2" },
  ];
  expect(strokeLabels(shots, 1.49).get("P1")).toBe("正手");
  expect(strokeLabels(shots, 1.5).get("P1")).toBe("反手");
  expect(strokeLabels(shots, 1.5).get("P2")).toBe("发球");
});

it("omits unknown strokes, missing contacts and unconfirmed serves", () => {
  expect(strokeLabels([
    { ...shot, stroke_type: null }, { ...shot, stroke_type: "unknown" },
    { ...shot, contact_ms: null }, { ...shot, ownership_status: "ambiguous", stage: "serve" },
  ], 1).size).toBe(0);
});

it("clears the previous label once an undecided shot starts", () => {
  const shots: StrokeShot[] = [shot, { ...shot, contact_ms: 1500, stroke_type: null }];
  for (const order of [shots, [...shots].reverse()]) {
    expect(strokeLabels(order, 1.4).get("P1")).toBe("正手");
    expect(strokeLabels(order, 1.6).size).toBe(0);
  }
});
