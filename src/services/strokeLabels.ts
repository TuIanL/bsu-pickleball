import type { CanonicalShotEvent } from "../types/shotRallyEvents";

export type StrokeShot = Pick<CanonicalShotEvent,
  "contact_ms" | "hitter_player_id" | "ownership_status" | "stage" | "stroke_type" | "is_volley">;

export function strokeLabel(shot: StrokeShot) {
  if (shot.ownership_status !== "confirmed" || !shot.hitter_player_id) return null;
  if (shot.stage === "serve") return "发球";
  const side = shot.stroke_type === "forehand" ? "正手" : shot.stroke_type === "backhand" ? "反手" : "";
  // 只有确认球没落地才写截击；左右手判断不出时单独显示截击。
  return `${side}${shot.is_volley ? "截击" : ""}` || null;
}

export function strokeLabels(shots: readonly StrokeShot[], canonicalSeconds: number) {
  const labels = new Map<string, string>();
  const ranks = new Map<string, number>();
  const now = canonicalSeconds * 1000;
  if (!Number.isFinite(now)) return labels;
  for (const shot of shots) {
    const player = shot.hitter_player_id;
    if (shot.ownership_status !== "confirmed" || !player || shot.contact_ms == null || !Number.isFinite(shot.contact_ms)) continue;
    const delta = now - shot.contact_ms;
    if (delta < -200 || delta > 800) continue;
    // 已触球优先，只有尚未触球的候选时才预显最近一拍。
    const rank = delta >= 0 ? delta : 801 - delta;
    if (rank >= (ranks.get(player) ?? Infinity)) continue;
    ranks.set(player, rank);
    // 当前这一拍没有结论时清空，避免把上一拍的动作留在画面上。
    const label = strokeLabel(shot);
    if (label) labels.set(player, label);
    else labels.delete(player);
  }
  return labels;
}

/** [x1, y1, x2, y2]，与人体框同一坐标。 */
export type LabelBox = readonly number[];

const overlapArea = (a: LabelBox, b: LabelBox) =>
  Math.max(0, Math.min(a[2], b[2]) - Math.max(a[0], b[0])) * Math.max(0, Math.min(a[3], b[3]) - Math.max(a[1], b[1]));

/** 标签半宽，随字数变化。 */
export const strokeLabelHalfWidth = (label: string, font: number) => font * (label.length / 2 + 0.4);

/**
 * 标签中心点。默认在头顶；头顶放不下（远端球员贴着画面顶边）时改放身侧。
 * 头顶放得下就不挪，否则球员一移动标签会来回跳。
 * 放脚下容易落到近端球员头上，看起来像是别人的动作，所以只在两侧都被挡住时使用。
 */
export function strokeLabelPosition(
  box: LabelBox, others: readonly LabelBox[], source: { width: number; height: number }, font: number,
  label: string,
) {
  const halfWidth = strokeLabelHalfWidth(label, font);
  const edge = halfWidth + font * 0.1;
  const halfHeight = font * 0.75;
  const [left, top, right, bottom] = box;
  const clampX = (x: number) => Math.max(edge, Math.min(source.width - edge, x));
  const center = clampX((left + right) / 2);
  // 头顶与标签之间留给身份文字。
  const above = top - font * 2.1;
  if (above >= font) return { x: center, y: above };

  const sideY = Math.max(font, (top + bottom) / 2);
  const gap = halfWidth + font * 0.4;
  const toRight = { x: clampX(right + gap), y: sideY };
  const toLeft = { x: clampX(left - gap), y: sideY };
  // 先放靠画面中间的一侧，避开画面两角的按钮。
  const sides = (left + right) / 2 < source.width / 2 ? [toRight, toLeft] : [toLeft, toRight];
  const covered = ({ x, y }: { x: number; y: number }) => {
    const label: LabelBox = [x - halfWidth, y - halfHeight, x + halfWidth, y + halfHeight];
    return [box, ...others].reduce((sum, item) => sum + overlapArea(label, item), 0);
  };
  const below = { x: center, y: Math.min(source.height - font, bottom + font) };
  return [...sides, below].reduce((best, next) => (covered(next) < covered(best) ? next : best));
}
