import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.services.stroke_labels import KEY, classify, select_view
from scripts import backfill_stroke_labels as cli

SHOT = dict(
    contact_ms=1000, ownership_status="confirmed", hitter_player_id="P1", rally_id="r", stage="return", stroke_type=None
)
ON = SimpleNamespace(enable_stroke_classification=True)


def view(height=200, n=12):
    return {
        "frames": [
            dict(
                timestamp_seconds=0.4 + i * 0.05,
                source_frame_index=99 + 2 * i,
                players=[dict(player_id="P1", evidence_type="base_observed", bbox=[0, 0, 100, height])],
            )
            for i in range(n)
        ]
    }


def overlay(**kw):
    return {"views": {"a": view(**kw), "b": view(110)}}


def test_selection():
    views = overlay()["views"]
    rows = views["a"]["frames"]
    rows[0]["players"] *= 2
    for i, e in enumerate(["predicted", "predicted_only", "cross_view_projected"], 1):
        rows[i]["players"][0]["evidence_type"] = e
    rows[4]["players"][0]["bbox_stale"] = True
    rows[5].pop("source_frame_index")
    rows[6]["players"][0]["bbox_source"] = "view_scale_profiled"
    rows[7]["timestamp_seconds"] = 1.401
    rows[8]["timestamp_seconds"] = 0.399
    rows[9]["timestamp_seconds"] = 1.4
    rows[10]["players"][0]["evidence_type"] = "guided_observed"
    rows[11]["players"][0]["evidence_type"] = "refined_observed"
    name, height, samples = select_view(SHOT, views)
    assert (name, height) == ("a", 200)
    assert [s.index for s in samples] == [119, 121, 117]


@pytest.mark.parametrize(
    "data,reason",
    [
        (overlay(height=149), "player_too_small"),
        (overlay(n=11), "insufficient_frames"),
        ({"views": {"a": {}, "b": {}}}, "no_observed_view"),
    ],
)
def test_no_evidence(data, reason):
    runtime = Mock()
    result = classify({"shots": [SHOT]}, data, {}, ON, runtime=runtime)
    runtime.assert_not_called()
    assert result["shots"][0]["provenance"][KEY]["reason"] == reason


def test_skips():
    shots = [
        dict(SHOT, **change)
        for change in [
            dict(stage="serve"),
            dict(ownership_status="ambiguous"),
            dict(ownership_status="unassigned"),
            dict(rally_id=None),
            dict(contact_ms=None),
            dict(hitter_player_id=None),
        ]
    ]
    loader = Mock()
    assert classify({"shots": shots}, overlay(), {}, ON, model_loader=loader)["shots"] == shots
    loader.assert_not_called()
    for settings, data, reason in [
        (ON, None, "unsupported_source"),
        (SimpleNamespace(enable_stroke_classification=False), overlay(), "disabled"),
    ]:
        assert classify({"shots": [SHOT]}, data, {}, settings)["provenance"][KEY]["reason"] == reason
    result = classify({"shots": [SHOT]}, overlay(), {}, ON, runtime=Mock(side_effect=RuntimeError))
    assert result["provenance"][KEY]["reason"] == "pose_runtime_unavailable"
    assert result["shots"] == [SHOT]


def test_per_shot_isolation():
    def reader(path, samples):
        assert path == "video"
        assert [s.index for s in samples] == list(range(99, 123, 2))
        return [(s, None) for s in samples]

    model = Mock(model_version="v")
    model.backhand_probability.side_effect = [RuntimeError, 0.47, 0.7, 0.3]
    runtime = Mock(return_value=lambda frame, box: [[1, 2, 0.9]] * 26)
    events = {"status": "available", "shots": [SHOT.copy() for _ in range(4)]}
    result = classify(events, overlay(), {"a": "video"}, ON, reader=reader, runtime=runtime, model_loader=lambda: model)
    runtime.assert_called_once()
    assert [s["stroke_type"] for s in result["shots"]] == [None, None, None, "forehand"]
    info = [s["provenance"][KEY] for s in result["shots"]]
    assert [s["reason"] for s in info] == ["inference_error", "low_confidence", "backhand_not_released", None]
    assert info[2]["backhand_probability"] == 0.7
    assert info[1]["backhand_probability"] == 0.47
    assert cli.protected(result) == cli.protected(events)


def test_preview_copy_backup_and_guard(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "locate", lambda *_: (tmp_path, {}))
    path = tmp_path / "shot_rally_events.json"
    original = json.dumps({"job_id": "j", "shots": [SHOT], "extra": True})
    path.write_text(original)
    (tmp_path / "fused_player_overlay.json").write_text(json.dumps(dict(overlay(height=130), job_id="j")))
    before = {p: p.stat().st_mtime_ns for p in tmp_path.iterdir()}
    cli.run("j", ON)
    assert before == {p: p.stat().st_mtime_ns for p in tmp_path.iterdir()}
    copy = tmp_path / "copy.json"
    cli.run("j", ON, output=copy)
    assert KEY in json.loads(copy.read_text())["provenance"]
    assert path.read_text() == original
    with pytest.raises(FileExistsError):
        cli.run("j", ON, output=path)
    cli.run("j", ON, write=True)
    assert next(tmp_path.glob("*.bak")).read_text() == original
    updated = path.read_text()
    assert cli.protected(json.loads(updated)) == cli.protected(json.loads(original))

    def corrupt(events, *args):
        events["shots"][0]["contact_ms"] = 123
        return events

    monkeypatch.setattr(cli, "classify", corrupt)
    with pytest.raises(ValueError):
        cli.run("j", ON, write=True)
    assert path.read_text() == updated


def test_adapter_is_shared_only_inside_one_job():
    from app.core.config import Settings
    from app.services.joint_pose_runtime import joint_pose_adapter, joint_pose_scope

    with joint_pose_scope():
        first = joint_pose_adapter(Settings())
        assert joint_pose_adapter(Settings()) is first
    with joint_pose_scope():
        assert joint_pose_adapter(Settings()) is not first
