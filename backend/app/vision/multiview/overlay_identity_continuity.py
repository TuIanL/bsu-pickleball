"""展示层身份连续性：用前后很短时间内已确认的位置，接上中间没认出的帧。

逐帧关联宁缺毋滥：同一个人的检测框在个别帧可能通不过身份门槛，于是画面上具名框和
"未确认球员"框来回切换。离线产物可以同时看到前后两端，因此这里只在两端都是同一名球员
的真实框、位移和大小都连续、且不会和别的球员混淆时，把中间补上。

只改展示：补上的实体标为 `continuity_linked`，不进入姿态、动作标签、轨迹或统计。
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from math import hypot, isfinite

from app.vision.multiview.fused_overlay_types import FusedPlayerOverlayFrame, FusedPlayerOverlayPlayer

VERSION = "overlay-identity-continuity.v1"
MEASURED = frozenset({"base_observed", "guided_observed", "refined_observed"})

Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class ContinuityConfig:
    # 完全没有检测时，最多凭两端位置补多久
    max_interpolation_s: float = 1.0
    # 中间有连续的检测框可跟时，最多接多久
    max_link_s: float = 3.0
    # 两端之间允许的移动速度（身高/秒）与固定余量（身高）
    max_speed_heights_per_s: float = 3.0
    position_slack_heights: float = 0.2
    # 检测框与预期位置的最大偏差（身高）
    max_offset_heights: float = 0.3
    max_height_ratio: float = 1.4
    # 与另一名球员的预期位置相比，至少要近这么多（身高），否则视为分不清
    ambiguity_margin_heights: float = 0.2
    min_detection_confidence: float = 0.25
    duplicate_iou: float = 0.4
    # 比前后都矮很多、又落在同一位置的短暂真实框，是只框到半身，不当作锚点
    max_partial_s: float = 0.2
    # 仍无法归属的框至少持续这么久才显示
    min_anonymous_s: float = 0.5


def _valid(box) -> bool:
    return bool(box) and len(box) == 4 and all(map(isfinite, box)) and box[2] > box[0] and box[3] > box[1]


def _height(box) -> float:
    return box[3] - box[1]


def _offset(a, b) -> float:
    """两框中心与脚点中较大的位移，以较大的身高为单位。"""
    dx = (a[0] + a[2] - b[0] - b[2]) / 2
    return max(hypot(dx, (a[1] + a[3] - b[1] - b[3]) / 2), hypot(dx, a[3] - b[3])) / max(_height(a), _height(b))


def _ratio(a, b) -> float:
    return max(_height(a), _height(b)) / min(_height(a), _height(b))


def _overlap(a, b) -> tuple[float, float]:
    """(IoU, 较小框被覆盖的比例)"""
    inter = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    one, two = ((x[2] - x[0]) * _height(x) for x in (a, b))
    return inter / (one + two - inter), inter / min(one, two)


def _lerp(a, b, ratio: float) -> Box:
    return tuple(x + (y - x) * ratio for x, y in zip(a, b))  # type: ignore[return-value]


class _Linker:
    def __init__(self, frames: list[FusedPlayerOverlayFrame], config: ContinuityConfig) -> None:
        self.frames, self.config = frames, config
        self.time = [frame.timestamp_seconds for frame in frames]
        self.known: dict[str, dict[int, Box]] = {}
        self.current: list[dict[str, FusedPlayerOverlayPlayer]] = []
        self.free = [
            {
                i: tuple(item.bbox)
                for i, item in enumerate(frame.anonymous_observations)
                if _valid(item.bbox) and item.source_confidence >= config.min_detection_confidence
            }
            for frame in frames
        ]
        for index, frame in enumerate(frames):
            self.current.append({player.player_id: player for player in frame.players})
            for player in frame.players:
                boxes = self.known.setdefault(player.player_id, {})
                if player.evidence_type in MEASURED and _valid(player.bbox):
                    boxes[index] = tuple(player.bbox)
        for boxes in self.known.values():
            self._forget_partial_boxes(boxes)
        self.linked: dict[tuple[int, str], tuple[Box, int | None]] = {}
        self.gaps = [
            (pid, a, b)
            for pid, boxes in self.known.items()
            for a, b in zip(sorted(boxes), sorted(boxes)[1:])
            if b - a > 1
        ]
        # 每名球员在缺口内的预期位置，只用于判断是否分不清
        self.expected: list[dict[str, Box]] = [
            {pid: boxes[i] for pid, boxes in self.known.items() if i in boxes} for i in range(len(frames))
        ]
        for pid, a, b in self.gaps:
            if self.time[b] - self.time[a] <= config.max_link_s:
                for i in range(a + 1, b):
                    self.expected[i][pid] = self._between(self.known[pid][a], self.known[pid][b], a, b, i)

    def _forget_partial_boxes(self, boxes: dict[int, Box]) -> None:
        indices, position = sorted(boxes), 1
        while position < len(indices) - 1:
            before = indices[position - 1]
            for stop in range(position + 1, len(indices)):
                run, after = indices[position:stop], indices[stop]
                if (
                    self.time[run[-1]] - self.time[run[0]] > self.config.max_partial_s
                    or self.time[after] - self.time[before] > self.config.max_interpolation_s
                ):
                    break
                if self._partial(boxes, before, run, after):
                    for i in run:
                        del boxes[i]
                    del indices[position:stop]
                    position -= 1
                    break
            position += 1

    def _partial(self, boxes: dict[int, Box], before: int, run: list[int], after: int) -> bool:
        return all(
            min(_height(boxes[before]), _height(boxes[after])) > self.config.max_height_ratio * _height(boxes[i])
            and _overlap(boxes[i], self._between(boxes[before], boxes[after], before, after, i))[1] >= 0.7
            for i in run
        )

    def _between(self, one, two, a: int, b: int, i: int) -> Box:
        return _lerp(one, two, (self.time[i] - self.time[a]) / (self.time[b] - self.time[a]))

    def _continuous(self, one, two, seconds: float) -> bool:
        limit = self.config.position_slack_heights + self.config.max_speed_heights_per_s * seconds
        return _offset(one, two) <= limit and _ratio(one, two) <= self.config.max_height_ratio

    def _match(self, i: int, pid: str, expected: Box) -> tuple[int, Box] | None:
        """本帧唯一说得通的未归属检测框；分不清就不接。"""
        options = sorted(
            (_offset(box, expected), key, box)
            for key, box in self.free[i].items()
            if _ratio(box, expected) <= self.config.max_height_ratio
        )
        if not options or options[0][0] > self.config.max_offset_heights:
            return None
        offset, key, box = options[0]
        for other, place in self.expected[i].items():
            if other == pid:
                continue
            if i in self.known[other] and _overlap(box, place)[0] >= self.config.duplicate_iou:
                return None  # 更像是另一名已具名球员的重复框
            if _offset(box, place) < offset + self.config.ambiguity_margin_heights:
                return None
        for other, player in self.current[i].items():
            # 缺口太长、没有预期位置的球员，用另一机位投影过来的脚点防止认错
            if other == pid or other in self.expected[i] or not player.footpoint:
                continue
            x, y = player.footpoint
            if hypot((box[0] + box[2]) / 2 - x, box[3] - y) / _height(box) < offset + self.config.ambiguity_margin_heights:
                return None
        return key, box

    def _chain(self, pid: str, a: int, b: int) -> dict[int, tuple[int, Box]]:
        """从前端逐帧跟检测框，直到与后端相接；接不上则整段放弃。"""
        found: dict[int, tuple[int, Box]] = {}
        last, last_box = a, self.known[pid][a]
        end = self.known[pid][b]
        for i in range(a + 1, b):
            if self.time[i] - self.time[last] > self.config.max_interpolation_s:
                return {}
            match = self._match(i, pid, last_box)
            if match and self._continuous(last_box, match[1], self.time[i] - self.time[last]):
                found[i] = match
                last, last_box = i, match[1]
        seconds = self.time[b] - self.time[last]
        ok = found and seconds <= self.config.max_interpolation_s and self._continuous(last_box, end, seconds)
        return found if ok else {}

    def link(self) -> None:
        for pid, a, b in sorted(self.gaps, key=lambda gap: gap[2] - gap[1]):
            boxes, seconds = self.known[pid], self.time[b] - self.time[a]
            if seconds > self.config.max_link_s:
                continue
            found: dict[int, tuple[int, Box]] = {}
            if seconds <= self.config.max_interpolation_s:
                if not self._continuous(boxes[a], boxes[b], seconds):
                    continue
                for i in range(a + 1, b):
                    match = self._match(i, pid, self._between(boxes[a], boxes[b], a, b, i))
                    if match:
                        found[i] = match
            else:
                found = self._chain(pid, a, b)
                if not found:
                    continue
            for i, (key, box) in found.items():
                self.linked[i, pid] = (box, key)
                del self.free[i][key]
            stops = [a, *sorted(found), b]
            places = {a: boxes[a], b: boxes[b], **{i: box for i, (_, box) in found.items()}}
            for one, two in zip(stops, stops[1:]):
                for i in range(one + 1, two):
                    self.linked[i, pid] = (self._between(places[one], places[two], one, two, i), None)

    def _entity(self, i: int, pid: str) -> FusedPlayerOverlayPlayer:
        box, key = self.linked[i, pid]
        observation = None if key is None else self.frames[i].anonymous_observations[key]
        old = self.current[i].get(pid)
        confidence = observation.source_confidence if observation else 0.0
        return FusedPlayerOverlayPlayer(
            player_id=pid,
            label=pid.replace("Player_", "P"),
            bbox=list(box),
            footpoint=[(box[0] + box[2]) / 2, box[3]],
            evidence_type="continuity_linked",
            source_confidence=confidence,
            overlay_confidence=confidence,
            bbox_source="continuity_detection" if observation else "continuity_interpolated",
            canonical_court_position_ft=old.canonical_court_position_ft if old else None,
            display_state="ASSISTED_BOX",
        )

    def apply(self, expected_player_count: int) -> dict[str, int]:
        counts: Counter[str] = Counter()
        kept: list[list] = []
        for i, frame in enumerate(self.frames):
            players = dict(self.current[i])
            for pid in self.known:
                if (i, pid) in self.linked:
                    players[pid] = self._entity(i, pid)
                    counts[str(players[pid].bbox_source)] += 1
            frame.players = [players[pid] for pid in sorted(players)][:max(expected_player_count, len(frame.players))]
            named = [player.bbox for player in frame.players if _valid(player.bbox)]
            rest = []
            for item in frame.anonymous_observations:
                if _valid(item.bbox) and any(
                    iou >= self.config.duplicate_iou or cover >= 0.8
                    for iou, cover in (_overlap(item.bbox, box) for box in named)
                ):
                    counts["duplicate_hidden"] += 1
                    continue
                rest.append(item)
            if len(frame.players) >= expected_player_count and rest:
                # 四名球员都已在画面上，剩下的框不可能是第五名球员
                counts["surplus_hidden"] += len(rest)
                rest = []
            kept.append(rest)
        self._drop_blips(kept, counts)
        for frame, rest in zip(self.frames, kept):
            frame.anonymous_observations = rest
        return dict(counts)

    def _drop_blips(self, kept: list[list], counts: Counter[str]) -> None:
        """一闪而过的无名框不显示；持续存在的保留，因为那可能真是还没认出的人。"""
        runs: list[dict] = []
        for i, rest in enumerate(kept):
            for item in rest:
                run = next(
                    (
                        run
                        for run in reversed(runs)
                        if run["last"] < i
                        and self.time[i] - self.time[run["last"]] <= 0.2
                        and (
                            run["item"].observation_id == item.observation_id
                            or (
                                _valid(item.bbox)
                                and _valid(run["item"].bbox)
                                and _overlap(item.bbox, run["item"].bbox)[0] >= 0.3
                            )
                        )
                    ),
                    None,
                )
                if run is None:
                    run = {"first": i, "members": []}
                    runs.append(run)
                run["last"], run["item"] = i, item
                run["members"].append((i, id(item)))
        drop = {
            member
            for run in runs
            if self.time[run["last"]] - self.time[run["first"]] < self.config.min_anonymous_s
            for member in run["members"]
        }
        counts["blip_hidden"] += len(drop)
        for i, rest in enumerate(kept):
            kept[i] = [item for item in rest if (i, id(item)) not in drop]


def link_identity_gaps(
    frames: list[FusedPlayerOverlayFrame],
    *,
    expected_player_count: int = 4,
    config: ContinuityConfig | None = None,
) -> dict[str, int]:
    """就地补齐一个机位的展示帧，返回各类处理的计数。"""
    linker = _Linker(frames, config or ContinuityConfig())
    linker.link()
    return linker.apply(expected_player_count)
