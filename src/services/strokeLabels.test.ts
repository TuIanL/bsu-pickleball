import { describe, expect, it } from "vitest";
import { strokeLabelPosition, strokeLabels, type LabelBox, type StrokeShot } from "./strokeLabels";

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

describe("strokeLabelPosition", () => {
  const source = { width: 1920, height: 1080 };
  const font = 32;

  it("stays above the head when there is room", () => {
    expect(strokeLabelPosition([800, 400, 900, 700], [], source, font)).toEqual({ x: 850, y: 400 - font * 2.1 });
  });

  it("goes beside a far player, toward the middle of the picture, not onto a near player's head", () => {
    // 84.47 秒 A 机位：远端 2 号在右上角，近端 4 号的头就在 2 号脚下。
    const nearPlayer: LabelBox = [1290, 190, 1410, 375];
    const { x, y } = strokeLabelPosition([1310, 25, 1370, 135], [nearPlayer], source, font);
    expect(x + font * 1.4).toBeLessThan(1310);
    expect(y).toBeLessThan(135);
    expect(strokeLabelPosition([500, 25, 560, 135], [], source, font).x).toBeGreaterThan(560);
  });

  it("tries the other side, then the feet, when neighbours are in the way", () => {
    const far: LabelBox = [900, 25, 950, 135];
    const right: LabelBox = [960, 20, 1060, 140];
    const left: LabelBox = [790, 20, 890, 140];
    expect(strokeLabelPosition(far, [right], source, font).x).toBeLessThan(900);
    expect(strokeLabelPosition(far, [left, right], source, font)).toEqual({ x: 925, y: 135 + font });
  });

  it("keeps the label inside the picture", () => {
    const { x, y } = strokeLabelPosition([0, 0, 30, 60], [], source, font);
    expect(x).toBeGreaterThanOrEqual(font * 1.5);
    expect(y).toBeGreaterThanOrEqual(font);
  });
});
