"""截击判定：上一拍打出后，球没落地就被打了回去。

只看有没有检测到落地是不够的：落地可能刚好被身体挡住，也可能和击球只差一两帧（半截击）。
所以截击要有正面证据，三条都满足才算，说不清就不下结论：

  1. 上一拍和这一拍分在球网两侧，球确实飞了过来；
  2. 两拍之间没有检测到落地；
  3. 球的高度全程离地。球看不见的空档里，用空档两端的飞行按自由落体推算，确认它够不到地面。

高度来自四角标定的两台相机三角化。落地时算出的高度应接近 0，用它检查标定是否可信。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np

from app.vision.multiview.ball_stereo.contact_turn_detector import NET_Y_FT, ContactTurn

DETECTION_METHOD = "dual_view_height.v1"
GRAVITY_FT_S2 = 32.2


@dataclass(frozen=True)
class VolleyConfig:
    """长度单位英尺，时间单位秒。"""

    # 触拍时刻有一两帧误差，两端各留一帧。
    contact_margin_sec: float = 0.02
    # 低于这个高度就可能是刚落地或正要落地。
    clear_height_ft: float = 1.0
    # 相邻两个球点之间，球最快以这个竖直速度落地再弹起。
    max_vertical_speed: float = 25.0
    fit_window_sec: float = 0.2
    fit_min_points: int = 3
    max_fit_error_ft: float = 0.6
    max_unseen_sec: float = 0.45
    # 标定检查：落地时刻的球高中位数。
    calibration_min_bounces: int = 3
    calibration_max_error_ft: float = 1.0
    bounce_match_sec: float = 0.04


@dataclass(frozen=True)
class VolleyCall:
    """``is_volley`` 为 None 表示证据不足，原因见 ``reason``。"""

    is_volley: bool | None
    reason: Literal[
        "ball_stayed_up", "bounced", "no_previous_contact", "same_side", "ball_unseen", "ball_near_ground",
        "height_unreliable",
    ]
    min_height_ft: float | None = None


def height_sign(projections: Mapping[str, object]) -> float | None:
    """相机都在地面上方，用相机所在一侧确定哪个方向是上。"""
    signs = set()
    for projection in projections.values():
        matrix = np.asarray(projection, dtype=float)
        try:
            centre = -np.linalg.solve(matrix[:, :3], matrix[:, 3])
        except np.linalg.LinAlgError:
            return None
        signs.add(float(np.sign(centre[2])))
    return signs.pop() if len(signs) == 1 and 0.0 not in signs else None


class VolleyDetector:
    def __init__(self, config: VolleyConfig | None = None) -> None:
        self.config = config or VolleyConfig()

    def classify(
        self,
        track: np.ndarray,
        contacts: Sequence[ContactTurn],
        bounce_times: Sequence[float],
        projections: Mapping[str, object],
    ) -> list[VolleyCall]:
        """逐拍给出结论，与 ``contacts`` 一一对应；``contacts`` 须按时间排序。"""
        sign = height_sign(projections)
        times = track[:, 0]
        heights = track[:, 4] * (sign or 1.0)
        trusted = sign is not None and self._calibrated(times, heights, bounce_times)
        calls = []
        for index, contact in enumerate(contacts):
            if index == 0 or contact.kind == "serve":
                calls.append(VolleyCall(None, "no_previous_contact"))
                continue
            calls.append(self._call(contacts[index - 1], contact, times, heights, bounce_times, trusted))
        return calls

    def _calibrated(self, times: np.ndarray, heights: np.ndarray, bounce_times: Sequence[float]) -> bool:
        cfg = self.config
        found = []
        for bounce in bounce_times:
            nearest = int(np.argmin(abs(times - bounce)))
            if abs(times[nearest] - bounce) <= cfg.bounce_match_sec:
                found.append(abs(heights[nearest]))
        return len(found) >= cfg.calibration_min_bounces and float(np.median(found)) <= cfg.calibration_max_error_ft

    def _call(self, previous, contact, times, heights, bounce_times, trusted: bool) -> VolleyCall:
        cfg = self.config
        start, end = previous.timestamp_sec, contact.timestamp_sec
        if any(start + cfg.contact_margin_sec < bounce < end for bounce in bounce_times):
            return VolleyCall(False, "bounced")
        if (previous.court_xy[1] - NET_Y_FT) * (contact.court_xy[1] - NET_Y_FT) >= 0:
            return VolleyCall(None, "same_side")
        if not trusted:
            return VolleyCall(None, "height_unreliable")
        inside = (times > start + cfg.contact_margin_sec) & (times < end + cfg.contact_margin_sec)
        t, h = times[inside], heights[inside]
        if len(t) < cfg.fit_min_points:
            return VolleyCall(None, "ball_unseen")
        lowest = round(float(h.min()), 2)
        if lowest < cfg.clear_height_ft:
            return VolleyCall(None, "ball_near_ground", lowest)

        gaps = [(None, 0), *((i, i + 1) for i in range(len(t) - 1)), (len(t) - 1, None)]
        for left, right in gaps:
            gap_start = start if left is None else t[left]
            gap_end = end if right is None else t[right]
            if gap_end > gap_start and not self._clears_ground(t, h, left, right, gap_start, gap_end):
                return VolleyCall(None, "ball_unseen", lowest)
        return VolleyCall(True, "ball_stayed_up", lowest)

    def _clears_ground(self, t, h, left, right, gap_start: float, gap_end: float) -> bool:
        """空档内球不可能落地：来不及，或者空档任一侧的飞行推算过来都够不到地面。"""
        cfg = self.config
        length = gap_end - gap_start
        ends = [h[i] for i in (left, right) if i is not None]
        # 触拍时的球高未知，按可能刚弹起来算。
        reach = sum(ends) if len(ends) == 2 else ends[0]
        if reach > cfg.max_vertical_speed * length + cfg.clear_height_ft:
            return True
        if length > cfg.max_unseen_sec:
            return False
        before = left is not None and self._flight_stays_up(t[: left + 1], h[: left + 1], gap_start, gap_end)
        return before or (right is not None and self._flight_stays_up(t[right:], h[right:], gap_end, gap_start))

    def _flight_stays_up(self, t: np.ndarray, h: np.ndarray, edge: float, target: float) -> bool:
        """用靠近 ``edge`` 的几个球点拟合自由落体，推算到 ``target`` 为止都不低于安全高度。"""
        cfg = self.config
        near = abs(t - edge) <= cfg.fit_window_sec
        if near.sum() < cfg.fit_min_points:
            return False
        tau = t[near] - edge
        lifted = h[near] + GRAVITY_FT_S2 / 2 * tau**2
        speed, base = np.polyfit(tau, lifted, 1)
        if np.sqrt(np.mean((speed * tau + base - lifted) ** 2)) > cfg.max_fit_error_ft:
            return False
        ahead = np.linspace(0.0, target - edge, 12)
        return bool((base + speed * ahead - GRAVITY_FT_S2 / 2 * ahead**2).min() >= cfg.clear_height_ft)
