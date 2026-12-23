"""双机位落地判定：用球速折点区分落地、击球和飞行最高点。

旧的 ``BounceDetector`` 要求 20 帧连续轨迹，并把图像里的最高点和最低点同等对待，
所以会漏掉击球前后很短的落地，也会把飞行最高点当成落地。这里改为：

  1. 每个机位在每个时刻前后各取几帧拟合直线，得到折点前后的速度；
  2. 用球场单应换算出该位置每英尺对应多少像素，把速度换成英尺/秒，远近两端用同一套门槛；
  3. 落地 = 球原本向下，竖直速度突然变小或反弹，水平方向基本不变；
     击球 = 球被大力打回，或水平方向突变；
  4. 合并两个机位。只有一个机位像落地、另一个机位明确看到击球时，不算落地。

门槛由 2026-07-20 比赛前 120 秒的 14 次落地确定，见
``openspec/changes/improve-ground-bounce-detection``。
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np

from app.vision.pickleball_game_analysis.schemas import Point2D, TrajectoryPoint

DETECTION_METHOD = "dual_view_velocity_kink.v1"


@dataclass(frozen=True)
class GroundBounceConfig:
    """速度单位均为英尺/秒（按该图像位置的横向比例换算），向下为正。"""

    context_points: tuple[tuple[int, int], ...] = ((5, 5), (5, 3), (4, 4), (3, 5))
    nominal_step_sec: float = 1.0 / 30.0
    scan_step_sec: float = 1.0 / 60.0
    max_edge_gap_sec: float = 0.055
    max_missing_sec: float = 0.075
    min_speed_down_before: float = 1.0
    min_upward_change: float = 9.0
    max_rebound_speed: float = 18.0
    max_lateral_change: float = 6.5
    max_fit_error_ft: float = 0.38
    hit_return_speed: float = 19.0
    hit_upward_change: float = 22.0
    hit_lateral_change: float = 14.0
    hit_max_fit_error_ft: float = 0.8
    hit_max_offset_ft: float = 0.6
    same_bounce_sec: float = 0.07
    min_event_gap_sec: float = 0.20
    hit_veto_sec: float = 0.05
    full_score_change: float = 25.0


@dataclass(frozen=True)
class GroundBounce:
    """一次落地。``image_xy_by_view`` 只含确实看到折点的机位，``view_id`` 是其中比例更大的一个。"""

    timestamp_sec: float
    view_id: str
    image_xy_by_view: dict[str, Point2D]
    confidence: float
    diagnostics: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class _Kink:
    t: float
    view_id: str
    xy: Point2D
    scale: float
    down_before: float
    down_after: float
    lateral_change: float
    fit_error: float
    offset: float
    point_count: int

    @property
    def upward_change(self) -> float:
        return self.down_before - self.down_after


class CourtScale:
    """图像某一行上，球场横向每英尺对应多少像素。"""

    def __init__(self, homography: object, width_ft: float = 20.0, length_ft: float = 44.0) -> None:
        inverse = np.linalg.inv(np.asarray(homography, dtype=float))
        rows: list[tuple[float, float]] = []
        for y_ft in (0.0, length_ft):
            corners = [inverse @ np.array([x_ft, y_ft, 1.0]) for x_ft in (0.0, width_ft)]
            if any(abs(corner[2]) < 1e-9 for corner in corners):
                raise ValueError("球场单应退化，无法换算像素比例")
            left, right = (corner[:2] / corner[2] for corner in corners)
            rows.append((float(left[1] + right[1]) / 2.0, float(np.hypot(*(left - right))) / width_ft))
        rows.sort()
        (self._row0, self._scale0), (self._row1, self._scale1) = rows
        if not np.isfinite([*rows[0], *rows[1]]).all() or self._row1 - self._row0 < 1.0 or self._scale0 <= 0:
            raise ValueError("球场单应退化，无法换算像素比例")

    def __call__(self, row: float) -> float:
        slope = (self._scale1 - self._scale0) / (self._row1 - self._row0)
        value = self._scale0 + (row - self._row0) * slope
        return float(np.clip(value, self._scale0 * 0.75, self._scale1 * 1.4))


class GroundBounceDetector:
    """在两个机位的球轨迹上找落地。"""

    def __init__(self, config: GroundBounceConfig | None = None) -> None:
        self.config = config or GroundBounceConfig()

    def detect(
        self,
        points_by_view: Mapping[str, Sequence[TrajectoryPoint]],
        homography_by_view: Mapping[str, object],
    ) -> list[GroundBounce]:
        bounces: list[_Kink] = []
        hits: list[_Kink] = []
        for view_id, points in points_by_view.items():
            for kink in self._kinks(view_id, points, CourtScale(homography_by_view[view_id])):
                if self._is_bounce(kink):
                    bounces.append(kink)
                if self._is_hit(kink):
                    hits.append(kink)

        groups: list[dict[str, _Kink]] = []
        anchors: list[_Kink] = []
        for kink in sorted(bounces, key=self._score, reverse=True):
            near = next(
                (i for i, kept in enumerate(anchors) if abs(kept.t - kink.t) < self.config.min_event_gap_sec), None
            )
            if near is None:
                anchors.append(kink)
                groups.append({kink.view_id: kink})
            elif abs(anchors[near].t - kink.t) <= self.config.same_bounce_sec:
                groups[near].setdefault(kink.view_id, kink)

        result = []
        for anchor, group in zip(anchors, groups, strict=True):
            if any(
                hit.view_id not in group and abs(hit.t - anchor.t) <= self.config.hit_veto_sec for hit in hits
            ):
                continue
            closest = max(group.values(), key=lambda kink: kink.scale)
            result.append(
                GroundBounce(
                    timestamp_sec=anchor.t,
                    view_id=closest.view_id,
                    image_xy_by_view={view_id: kink.xy for view_id, kink in group.items()},
                    confidence=round(self._score(anchor), 3),
                    diagnostics={
                        "supporting_views": sorted(group),
                        "down_speed_before_ft_s": round(anchor.down_before, 2),
                        "down_speed_after_ft_s": round(anchor.down_after, 2),
                        "lateral_change_ft_s": round(anchor.lateral_change, 2),
                        "fit_error_ft": round(anchor.fit_error, 3),
                    },
                )
            )
        return sorted(result, key=lambda bounce: bounce.timestamp_sec)

    def _is_bounce(self, kink: _Kink) -> bool:
        config = self.config
        return (
            kink.down_before > config.min_speed_down_before
            and kink.upward_change > config.min_upward_change
            and kink.down_after > -config.max_rebound_speed
            and kink.lateral_change < config.max_lateral_change
            and kink.fit_error < config.max_fit_error_ft
        )

    def _is_hit(self, kink: _Kink) -> bool:
        config = self.config
        if kink.point_count < 8 or kink.offset >= config.hit_max_offset_ft:
            return False
        returned = kink.down_after < -config.hit_return_speed and kink.upward_change > config.hit_upward_change
        redirected = kink.lateral_change > config.hit_lateral_change and kink.fit_error < config.hit_max_fit_error_ft
        return returned or redirected

    def _score(self, kink: _Kink) -> float:
        return min(1.0, kink.upward_change / self.config.full_score_change) * (1.0 - kink.fit_error)

    def _kinks(self, view_id: str, points: Sequence[TrajectoryPoint], scale: CourtScale) -> Iterator[_Kink]:
        seen = [(p.timestamp_sec, *p.image_xy) for p in points if p.image_xy is not None]
        if len(seen) < min(before + after for before, after in self.config.context_points):
            return
        data = np.asarray(sorted(seen), dtype=float)
        times, xy = data[:, 0], data[:, 1:]
        step = self.config.scan_step_sec
        for index in range(round(times[0] / step), int(times[-1] / step) + 1):
            t = index * step
            for count_before, count_after in self.config.context_points:
                before = self._side(times, xy, t, count_before, before=True)
                after = self._side(times, xy, t, count_after, before=False)
                if before is None or after is None:
                    continue
                position = (before[0] + after[0]) / 2.0
                px_per_ft = scale(position[1])
                offset = float(np.hypot(*(before[0] - after[0]))) / px_per_ft
                yield _Kink(
                    t=t,
                    view_id=view_id,
                    xy=(float(position[0]), float(position[1])),
                    scale=px_per_ft,
                    down_before=float(before[1][1]) / px_per_ft,
                    down_after=float(after[1][1]) / px_per_ft,
                    lateral_change=abs(float(after[1][0] - before[1][0])) / px_per_ft,
                    fit_error=(before[2] + after[2]) / px_per_ft + offset,
                    offset=offset,
                    point_count=count_before + count_after,
                )

    def _side(
        self, times: np.ndarray, xy: np.ndarray, t: float, count: int, *, before: bool
    ) -> tuple[np.ndarray, np.ndarray, float] | None:
        """用折点一侧最近的几帧拟合直线，返回折点处的位置、速度和残差（像素）。"""
        if before:
            stop = int(np.searchsorted(times, t + 1e-6))
            start = stop - count
        else:
            start = int(np.searchsorted(times, t - 1e-6))
            stop = start + count
        if start < 0 or stop > len(times):
            return None
        side_times, side_xy = times[start:stop], xy[start:stop]
        nearest = side_times[-1] if before else side_times[0]
        span_limit = (count - 1) * self.config.nominal_step_sec + self.config.max_missing_sec
        if abs(nearest - t) > self.config.max_edge_gap_sec or side_times[-1] - side_times[0] > span_limit:
            return None
        centre_t, centre_xy = side_times.mean(), side_xy.mean(axis=0)
        delta = side_times - centre_t
        velocity = delta @ (side_xy - centre_xy) / float(delta @ delta)
        residual = side_xy - centre_xy - np.outer(delta, velocity)
        return centre_xy + velocity * (t - centre_t), velocity, float(np.sqrt((residual**2).sum(axis=1).mean()))
