import type { CanonicalShotEvent } from "../types/shotRallyEvents";

export type StrokeShot = Pick<CanonicalShotEvent,
  "contact_ms" | "hitter_player_id" | "ownership_status" | "stage" | "stroke_type">;

export function strokeLabel(shot: StrokeShot) {
  if (shot.ownership_status !== "confirmed" || !shot.hitter_player_id) return null;
  if (shot.stage === "serve") return "发球";
  if (shot.stroke_type === "forehand") return "正手";
  if (shot.stroke_type === "backhand") return "反手";
  return null;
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
