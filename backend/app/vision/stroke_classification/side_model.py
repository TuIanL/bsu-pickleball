"""正手 / 反手分类：从一次击球前后的 Halpe-26 骨架算特征，并对冻结的树模型求值。

训练脚本直接调用本文件的 ``extract_side_features``，所以训练与推理共用同一份特征定义；
改动特征必须同时重训模型并升级 ``model_version``。树模型用纯 numpy 求值，运行时不依赖 xgboost。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
import warnings

import numpy as np

MODEL_PATH = Path(__file__).resolve().parents[2] / "resources" / "stroke_side_model.v1.json"
MODEL_SCHEMA = "stroke-side-model.v1"
KEYPOINT_COUNT = 26
MIN_FRAMES = 4
PRESENCE_SCORE = 0.3

_SHOULDERS = (5, 6)
_HIPS = (11, 12)
_WRISTS = (("l", 9), ("r", 10))
# 相对腕速峰值的取样偏移，单位为 1/30 秒。
_OFFSETS = (-6, -3, 0, 3, 6)


def _feature_names() -> tuple[str, ...]:
    names: list[str] = []
    for side, _ in _WRISTS:
        for offset in _OFFSETS:
            names += [f"{side}_x@{offset}", f"{side}_y@{offset}"]
        names += [f"{side}_{stat}" for stat in ("x_min", "x_max", "x_mean", "y_min", "y_max", "speed_max")]
    return (*names, "wrist_gap_min", "wrist_gap_mean", "shoulder_width_signed")


FEATURE_NAMES = _feature_names()


def extract_side_features(keypoints: np.ndarray, times_seconds: np.ndarray) -> np.ndarray:
    """把 ``(帧, 26, [x, y, score])`` 的骨架序列转成特征向量。

    坐标以身体中心为原点、以肩髋距离为单位，因此与人体框的像素大小无关。
    算不出的特征保留为 NaN，由树模型的缺失分支处理。
    """
    keypoints = np.asarray(keypoints, dtype=float)
    times = np.asarray(times_seconds, dtype=float)
    if keypoints.ndim != 3 or keypoints.shape[1:] != (KEYPOINT_COUNT, 3):
        raise ValueError(f"keypoints must have shape (frames, {KEYPOINT_COUNT}, 3)")
    if times.shape != (len(keypoints),):
        raise ValueError("times_seconds must match the number of frames")
    if len(times) < MIN_FRAMES:
        raise ValueError(f"at least {MIN_FRAMES} frames are required")
    if not np.all(np.diff(times) > 0):
        raise ValueError("times_seconds must be strictly increasing")

    def joint(index: int) -> np.ndarray:
        present = keypoints[:, index, 2] >= PRESENCE_SCORE
        return np.where(present[:, None], keypoints[:, index, :2], np.nan)

    with warnings.catch_warnings(), np.errstate(invalid="ignore"):
        warnings.simplefilter("ignore", RuntimeWarning)  # 整段缺失的关节会触发全 NaN 告警
        shoulder = (joint(_SHOULDERS[0]) + joint(_SHOULDERS[1])) / 2
        hip = (joint(_HIPS[0]) + joint(_HIPS[1])) / 2
        center = (shoulder + hip) / 2
        unit = float(np.nanmedian(np.linalg.norm(shoulder - hip, axis=1)))
        if not unit > 1:
            unit = np.nan

        values: list[float] = []
        for _, index in _WRISTS:
            wrist = joint(index)
            offset_xy = (wrist - center) / unit
            speed = np.linalg.norm(np.diff(wrist, axis=0), axis=1) / unit / np.diff(times)
            peak = int(np.nanargmax(speed)) if np.isfinite(speed).any() else 0
            for offset in _OFFSETS:
                nearest = int(np.argmin(np.abs(times - (times[peak] + offset / 30))))
                values += [offset_xy[nearest, 0], offset_xy[nearest, 1]]
            values += [
                np.nanmin(offset_xy[:, 0]),
                np.nanmax(offset_xy[:, 0]),
                np.nanmean(offset_xy[:, 0]),
                np.nanmin(offset_xy[:, 1]),
                np.nanmax(offset_xy[:, 1]),
                np.nanmax(speed),
            ]
        gap = np.linalg.norm(joint(_WRISTS[0][1]) - joint(_WRISTS[1][1]), axis=1) / unit
        shoulder_width = (joint(_SHOULDERS[0]) - joint(_SHOULDERS[1]))[:, 0] / unit
        values += [np.nanmin(gap), np.nanmean(gap), np.nanmean(shoulder_width)]
    return np.asarray(values, dtype=float)


def faces_camera(keypoints: np.ndarray) -> bool:
    """正对镜头时，左肩在画面里位于右肩的右侧。"""
    keypoints = np.asarray(keypoints, dtype=float)
    return bool(np.median(keypoints[:, _SHOULDERS[0], 0] - keypoints[:, _SHOULDERS[1], 0]) > 0)


def mirror_horizontally(keypoints: np.ndarray) -> np.ndarray:
    """把正对镜头的骨架左右翻转成"背对镜头"的样子，左右关节名称保持不变。

    训练画面几乎都是背对镜头。对面相机看到的是正面：同一个动作在画面里左右相反，但左右手的名称没有变，
    所以只翻转 x，不交换左右关节；翻转后才能交给同一个模型判断。
    """
    mirrored = np.array(keypoints, dtype=float)
    center = mirrored[:, [*_SHOULDERS, *_HIPS], 0].mean(axis=1, keepdims=True)
    mirrored[..., 0] = 2 * center - mirrored[..., 0]
    return mirrored


@dataclass(frozen=True)
class StrokeSideModel:
    """多组 boosting 树的概率均值；每个节点为 ``[特征, 阈值, 左, 右, 缺失走左, 叶值]``。"""

    model_version: str
    members: tuple[tuple[float, tuple[tuple[tuple[float, ...], ...], ...]], ...]

    def backhand_probability(self, features: Sequence[float] | np.ndarray) -> float:
        # xgboost 内部以 float32 比较阈值，这里保持一致才能逐条对齐。
        row = np.asarray(features, dtype=np.float32)
        if row.shape != (len(FEATURE_NAMES),):
            raise ValueError(f"expected {len(FEATURE_NAMES)} features, got {row.shape}")
        probabilities = []
        for base_margin, trees in self.members:
            margin = base_margin + sum(self._leaf(tree, row) for tree in trees)
            probabilities.append(1.0 / (1.0 + np.exp(-margin)))
        return float(np.mean(probabilities))

    @staticmethod
    def _leaf(tree: tuple[tuple[float, ...], ...], row: np.ndarray) -> float:
        index = 0
        while True:
            feature, threshold, left, right, missing_left, leaf = tree[index]
            if feature < 0:
                return leaf
            value = row[int(feature)]
            go_left = bool(missing_left) if np.isnan(value) else bool(value < np.float32(threshold))
            index = int(left if go_left else right)


@lru_cache(maxsize=1)
def load_side_model(path: Path = MODEL_PATH) -> StrokeSideModel:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != MODEL_SCHEMA:
        raise ValueError(f"unsupported stroke side model: {payload.get('schema_version')}")
    if tuple(payload["feature_names"]) != FEATURE_NAMES:
        raise ValueError("stroke side model features do not match this runtime")
    return StrokeSideModel(
        model_version=payload["model_version"],
        members=tuple(
            (float(member["base_margin"]), tuple(tuple(tuple(node) for node in tree) for tree in member["trees"]))
            for member in payload["members"]
        ),
    )
