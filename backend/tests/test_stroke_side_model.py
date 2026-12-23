"""正手/反手模型：导出权重与训练端逐条一致，特征与画面尺度、位置无关。"""
import json
from pathlib import Path

import numpy as np
import pytest

from app.vision.stroke_classification.side_model import (
    FEATURE_NAMES,
    extract_side_features,
    load_side_model,
)

GOLDEN = Path(__file__).parent / "fixtures" / "stroke_side_model_golden.v1.json"


def _swing(frames: int = 31) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(7)
    base = rng.uniform(0, 40, size=(26, 2)) + [900, 500]
    base[[5, 6]] = [[880, 440], [920, 440]]
    base[[11, 12]] = [[888, 520], [912, 520]]
    keypoints = np.ones((frames, 26, 3))
    keypoints[..., :2] = base
    phase = np.linspace(0, 1, frames)
    keypoints[:, 10, 0] = 940 + 90 * np.sin(phase * np.pi)
    keypoints[:, 10, 1] = 500 - 60 * phase
    return keypoints, np.arange(frames) / 30


def test_exported_trees_match_training_predictions():
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    model = load_side_model()
    assert model.model_version == golden["model_version"]
    assert any(None in case["features"] for case in golden["cases"])  # 覆盖缺失分支
    for case in golden["cases"]:
        features = [np.nan if value is None else value for value in case["features"]]
        assert model.backhand_probability(features) == pytest.approx(case["backhand_probability"], abs=1e-6)


def test_features_ignore_position_and_pixel_scale():
    keypoints, times = _swing()
    moved = keypoints.copy()
    moved[..., :2] = moved[..., :2] * 0.5 + [300, 120]
    features = extract_side_features(keypoints, times)
    assert features.shape == (len(FEATURE_NAMES),)
    assert np.isfinite(features).all()
    np.testing.assert_allclose(extract_side_features(moved, times), features)


def test_missing_wrist_stays_missing_and_still_scores():
    keypoints, times = _swing()
    keypoints[:, 9, 2] = 0.1
    features = extract_side_features(keypoints, times)
    assert np.isnan(features[FEATURE_NAMES.index("l_x@0")])
    assert np.isfinite(features[FEATURE_NAMES.index("r_x@0")])
    assert 0 <= load_side_model().backhand_probability(features) <= 1


@pytest.mark.parametrize("frames", [0, 3])
def test_too_few_frames_are_rejected(frames):
    keypoints, times = _swing()
    with pytest.raises(ValueError, match="frames"):
        extract_side_features(keypoints[:frames], times[:frames])


def test_times_must_increase():
    keypoints, times = _swing()
    with pytest.raises(ValueError, match="increasing"):
        extract_side_features(keypoints, times[::-1])
