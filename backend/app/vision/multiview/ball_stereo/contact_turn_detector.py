"""双机位击球判定：球在球场长边方向上掉头，就是被击打了一次。

旧规则在单个机位的图像里找方向或速度突变，落地、飞行最高点和检测抖动都会触发，
球在触拍前后被身体挡住时又看不到突变。这里改为：

  1. 用两个机位的球点三角化出球在球场上的位置，只用沿场地长边的坐标 ``y``（球网在 22 英尺）；
  2. 落地、最高点和过网都不会让 ``y`` 掉头，只有球拍、球网和围挡会，后两者按位置和离开速度排除；
  3. 发球没有掉头，单独判断：球在底线附近几乎不动，随后快速飞向对面；
  4. 掉头前后各拟合一条直线，交点就是触拍时刻，所以触拍时球被挡住也能算出来。

三角化只用四角标定得到的相机。球高的误差不影响 ``y`` 的掉头，但相机方向错了会影响。

门槛由 2026-07-20 两场比赛的 93 次击球确定，见 ``openspec/changes/improve-contact-detection``。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from app.vision.pickleball_game_analysis.schemas import TrajectoryPoint

DETECTION_METHOD = "dual_view_court_turn.v1"

NET_Y_FT = 22.0
COURT_CENTER_X_FT = 10.0


@dataclass(frozen=True)
class ContactTurnConfig:
    """长度单位英尺，速度单位英尺/秒，误差单位像素。"""

    max_reprojection_px: float = 40.0
    max_offset_x_ft: float = 30.0
    max_offset_y_ft: float = 45.0
    # 误差突然变大的点多半是某个机位跟错了球。
    good_reprojection_px: float = 10.0
    reprojection_outlier_ratio: float = 1.6
    reprojection_window_sec: float = 0.35
    # 三角化整体对不上时说明标定不可信，不使用本规则。
    max_median_reprojection_px: float = 20.0
    min_pairs: int = 8

    spike_max_points: int = 3
    spike_max_span_sec: float = 0.4

    max_gap_sec: float = 1.6
    turn_ft: float = 2.5
    fit_window_sec: float = 0.3
    unseen_gap_sec: float = 0.1

    min_speed_in: float = 3.0
    min_speed_out: float = 5.0
    min_travel_out_ft: float = 3.0
    net_zone_ft: float = 2.0
    net_min_speed_out: float = 12.0
    max_from_net_ft: float = 36.0

    held_speed: float = 10.0
    serve_speed_in: float = 8.0
    serve_speed_out: float = 15.0
    serve_travel_ft: float = 10.0
    serve_from_net_ft: float = 16.0
    unseen_serve_from_net_ft: float = 12.0

    full_score_speed: float = 40.0


@dataclass(frozen=True)
class ContactTurn:
    """一次击球。``court_xy`` 是球在空中的位置，不是落点。"""

    timestamp_sec: float
    kind: str  # turn / serve
    court_xy: tuple[float, float]
    speed_in: float
    speed_out: float
    unseen_sec: float
    confidence: float


@dataclass(frozen=True)
class _Line:
    slope: float
    value: float
    origin: float


def _fit(times: np.ndarray, values: np.ndarray) -> _Line:
    if len(times) < 2 or times[-1] == times[0]:
        return _Line(0.0, float(np.mean(values)), float(times[0]))
    slope, value = np.polyfit(times - times[0], values, 1)
    return _Line(float(slope), float(value), float(times[0]))


class ContactTurnDetector:
    def __init__(self, config: ContactTurnConfig | None = None) -> None:
        self.config = config or ContactTurnConfig()

    def detect(
        self,
        points_by_view: Mapping[str, Sequence[TrajectoryPoint]],
        projections: Mapping[str, object],
    ) -> list[ContactTurn] | None:
        """返回按时间排序的击球；两个机位的球点不足或标定对不上时返回 None。"""
        track = self.track(points_by_view, projections)
        return None if track is None else self.contacts(track)

    def track(
        self,
        points_by_view: Mapping[str, Sequence[TrajectoryPoint]],
        projections: Mapping[str, object],
    ) -> np.ndarray | None:
        """球的空中轨迹，每行为 ``(时间, x, y, 平均重投影误差, z)``；不可信时返回 None。"""
        if len(points_by_view) != 2:
            raise ValueError("contact turn detection needs exactly two views")
        track = self._triangulate(points_by_view, projections)
        if (
            len(track) < self.config.min_pairs
            or np.median(track[:, 3]) > self.config.max_median_reprojection_px
        ):
            return None
        return self._clean(track)

    def contacts(self, track: np.ndarray) -> list[ContactTurn]:
        breaks = np.where(np.diff(track[:, 0]) > self.config.max_gap_sec)[0] + 1
        return [contact for part in np.split(track, breaks) if len(part) >= 4 for contact in self._contacts(part)]

    @staticmethod
    def _triangulate(points_by_view, projections) -> np.ndarray:
        """每行为 ``(时间, x, y, 平均重投影误差, z)``。"""
        first, second = points_by_view
        matrices = [np.asarray(projections[view], dtype=float) for view in (first, second)]
        others = {point.frame_index: point for point in points_by_view[second] if point.image_xy is not None}
        rows = []
        for point in points_by_view[first]:
            other = others.get(point.frame_index)
            if point.image_xy is None or other is None:
                continue
            pixels = [np.asarray(item.image_xy, dtype=float) for item in (point, other)]
            system = np.vstack(
                [pixel[:, None] * matrix[2] - matrix[:2] for matrix, pixel in zip(matrices, pixels, strict=True)]
            )
            system /= np.linalg.norm(system[:, :3], axis=1, keepdims=True)
            position = np.linalg.lstsq(system[:, :3], -system[:, 3], rcond=None)[0]
            errors = []
            for matrix, pixel in zip(matrices, pixels, strict=True):
                projected = matrix @ np.append(position, 1.0)
                errors.append(np.linalg.norm(projected[:2] / projected[2] - pixel))
            row = (point.timestamp_sec, position[0], position[1], np.mean(errors), position[2])
            if np.isfinite(row).all():
                rows.append(row)
        return np.array(rows, dtype=float).reshape(-1, 5)

    def _clean(self, track: np.ndarray) -> np.ndarray:
        cfg = self.config
        track = track[
            (track[:, 3] < cfg.max_reprojection_px)
            & (abs(track[:, 1] - COURT_CENTER_X_FT) < cfg.max_offset_x_ft)
            & (abs(track[:, 2] - NET_Y_FT) < cfg.max_offset_y_ft)
        ]
        times, errors = track[:, 0], track[:, 3]
        usual = np.array(
            [np.median(errors[abs(times - time) < cfg.reprojection_window_sec]) for time in times], dtype=float
        )
        track = track[(errors < cfg.good_reprojection_px) | (errors < cfg.reprojection_outlier_ratio * usual)]
        return track[self._without_spikes(track[:, 0], track[:, 2])]

    def _without_spikes(self, times: np.ndarray, y: np.ndarray) -> list[int]:
        """去掉一到三帧的跳点：跳过去又跳回来，路程远大于两端的距离。"""
        cfg = self.config
        keep = list(range(len(times)))
        # 删掉一处只影响它附近，所以每次删除后退回几个点继续，而不是从头再扫。
        start = 1
        while True:
            worst = None
            for i in range(start, len(keep)):
                if worst is not None and i > worst[1] + 2 * cfg.spike_max_points:
                    break
                for count in range(1, cfg.spike_max_points + 1):
                    if i + count >= len(keep):
                        break
                    left, first, last, right = keep[i - 1], keep[i], keep[i + count - 1], keep[i + count]
                    if times[right] - times[left] > cfg.spike_max_span_sec:
                        break
                    jump_in, jump_out = abs(y[first] - y[left]), abs(y[right] - y[last])
                    detour = jump_in + jump_out - abs(y[right] - y[left])
                    speed = max(jump_in / (times[first] - times[left]), jump_out / (times[right] - times[last]))
                    spiky = (detour / count > 5.0 and speed > 60.0) or (detour / count > 2.5 and speed > 100.0)
                    if spiky and (worst is None or detour > worst[0]):
                        worst = (detour, i, count)
            if worst is None:
                return keep
            _, i, count = worst
            del keep[i : i + count]
            start = max(1, i - 2 * cfg.spike_max_points)

    def _turning_points(self, y: np.ndarray) -> list[int]:
        """``y`` 的转折点下标，最后一项是最后一段的终点；第一项是第一段的起点。"""
        turn_ft = self.config.turn_ft
        turns: list[int] = []
        direction = low = high = 0
        for i in range(1, len(y)):
            if direction >= 0 and y[i] >= y[high]:
                high = i
            if direction <= 0 and y[i] <= y[low]:
                low = i
            if direction >= 0 and y[high] - y[i] > turn_ft:
                turns.append(high)
                direction, low = -1, i
            elif direction <= 0 and y[i] - y[low] > turn_ft:
                turns.append(low)
                direction, high = 1, i
        return [*turns, high if direction > 0 else low] if turns else []

    def _contacts(self, track: np.ndarray) -> list[ContactTurn]:
        times, y = track[:, 0], track[:, 2]
        turns = self._turning_points(y)
        contacts = []
        for index, (turn, end) in enumerate(zip(turns[:-1], turns[1:], strict=True)):
            begin = turns[index - 1] if index else 0
            contact = self._contact(track, times, y, begin, turn, end)
            if contact is not None:
                contacts.append(contact)
        return contacts

    def _contact(self, track, times, y, begin: int, turn: int, end: int) -> ContactTurn | None:
        cfg = self.config
        sign = float(np.sign(y[end] - y[turn]))

        # out 是离开后的第一个点。触拍发生在转折点前的空白里时，转折点本身已经在往回飞。
        out = turn + 1
        if turn > begin and times[turn] - times[turn - 1] > max(cfg.unseen_gap_sec, times[turn + 1] - times[turn]):
            out = turn
        before = np.arange(begin, out)
        before = before[times[before] >= times[out - 1] - cfg.fit_window_sec]
        after = np.arange(out, end + 1)
        after = after[(times[after] <= times[out] + cfg.fit_window_sec) | (after < out + 4)]
        if len(after) < 2:
            after = np.arange(out - 1, min(end, out + 1) + 1)
        line_in, line_out = _fit(times[before], y[before]), _fit(times[after], y[after])
        speed_in, speed_out = -sign * line_in.slope, sign * line_out.slope

        serve = self._serve(track, times, y, begin, turn, end, sign) if speed_in < cfg.serve_speed_in else None
        if serve is not None:
            return serve

        from_net = abs(y[turn] - NET_Y_FT)
        needed = cfg.net_min_speed_out if from_net < cfg.net_zone_ft else cfg.min_speed_out
        if (
            speed_in < cfg.min_speed_in
            or speed_out < needed
            or abs(y[end] - y[turn]) < cfg.min_travel_out_ft
            or from_net > cfg.max_from_net_ft
        ):
            return None
        # 两条直线的交点；速度方向相反，所以斜率一定不同。
        crossing = (
            line_out.value - line_out.slope * line_out.origin - line_in.value + line_in.slope * line_in.origin
        ) / (line_in.slope - line_out.slope)
        unseen = times[out] - times[out - 1]
        earliest = times[out - 1] if unseen >= cfg.unseen_gap_sec else times[max(out - 2, 0)]
        return self._result(
            "turn", float(np.clip(crossing, earliest, times[out])), track[turn], speed_in, speed_out, unseen
        )

    def _serve(self, track, times, y, begin: int, turn: int, end: int, sign: float) -> ContactTurn | None:
        cfg = self.config

        def still_held(i: int) -> bool:
            flying = sign * _fit(times[i : i + 4], y[i : i + 4]).slope >= cfg.held_speed
            return not flying or abs(y[i + 1] - y[i]) / (times[i + 1] - times[i]) < cfg.held_speed

        held = turn
        while held < end - 1 and still_held(held):
            held += 1
        flight = np.arange(held + 1, min(end, held + 6) + 1)
        if len(flight) < 2:
            return None
        waiting = np.arange(begin, held + 1)
        waiting = waiting[times[waiting] >= times[held] - cfg.fit_window_sec]
        line = _fit(times[flight], y[flight])
        speed_in, speed_out = abs(_fit(times[waiting], y[waiting]).slope), sign * line.slope
        from_net = cfg.serve_from_net_ft if held > begin else cfg.unseen_serve_from_net_ft
        if (
            speed_in >= cfg.serve_speed_in
            or speed_out < cfg.serve_speed_out
            or abs(y[end] - y[held]) < cfg.serve_travel_ft
            or not from_net <= abs(y[held] - NET_Y_FT) <= cfg.max_from_net_ft
        ):
            return None
        leaving = line.origin + (y[held] - line.value) / line.slope
        return self._result(
            "serve",
            float(np.clip(leaving, times[held], times[held + 1])),
            track[held],
            speed_in,
            speed_out,
            times[held + 1] - times[held],
        )

    def _result(self, kind, timestamp_sec, row, speed_in, speed_out, unseen) -> ContactTurn:
        change = max(speed_in, 0.0) + speed_out
        return ContactTurn(
            timestamp_sec=timestamp_sec,
            kind=kind,
            court_xy=(float(row[1]), float(row[2])),
            speed_in=float(speed_in),
            speed_out=float(speed_out),
            unseen_sec=float(unseen),
            confidence=round(float(np.clip(0.6 + 0.35 * change / self.config.full_score_speed, 0.6, 0.95)), 3),
        )
