from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


@pytest.fixture
def importer(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    spec = importlib.util.spec_from_file_location("import_local_models", SCRIPTS / "import_local_models.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def put(path, contents):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents, encoding="utf-8")
    return path


def test_import_only_missing_files_and_fallback(tmp_path, importer, capsys):
    root = tmp_path / "target"
    source = tmp_path / "old checkout"
    detector = put(source / "backend/yolo11n.pt", "local detector")
    existing = put(root / "models/ball/pickleball-ball.pt", "keep existing")
    put(source / "models/ball/pickleball-ball.pt", "different content")
    preferred = put(source / "ball/tennis-ball.pt", "preferred asset")
    put(source / "models/ball/tennis-ball.pt", "fallback asset")
    arguments = ["--from", str(source), "--repo-root", str(root), "--json"]
    assert importer.main(arguments) == 0
    results = {item["path"]: item["status"] for item in json.loads(capsys.readouterr().out)["files"]}
    assert results["yolo11n.pt"] == "imported"
    assert results["ball/pickleball-ball.pt"] == "skipped"
    assert results["court-line/best.pt"] == "missing"
    assert existing.read_text() == "keep existing"
    assert (root / "models/yolo11n.pt").read_bytes() == detector.read_bytes()
    assert (root / "models/ball/tennis-ball.pt").read_bytes() == preferred.read_bytes()
    assert importer.main(arguments) == 0


def test_wrong_checksum_is_not_installed_or_left_in_temporary_file(tmp_path, importer, capsys):
    root = tmp_path / "target"
    source = tmp_path / "old"
    model = "court-line/best.pt"
    manifest = {"models": [{"path": model, "sha256": hashlib.sha256(b"expected weight").hexdigest()}]}
    put(root / "models/MODEL_MANIFEST.json", json.dumps(manifest))
    put(source / model, "wrong weight")
    arguments = ["--from", str(source), "--repo-root", str(root)]
    assert importer.main(arguments) == 1
    assert "校验不符，未采用" in capsys.readouterr().out
    assert not list((root / "models/court-line").iterdir())
    put(source / model, "expected weight")
    assert importer.main(arguments) == 0
    assert (root / "models" / model).read_text() == "expected weight"


def test_match_package_and_rtmpose_import(tmp_path, importer):
    source = tmp_path / "source"
    root = tmp_path / "target"
    package = source / "models/match_state"
    put(package / "model_package.json", '{"artifacts":{"weights":"model.pt"}}')
    put(package / "model.pt", "my weights")
    put(package / "artifacts/evaluation.json", "{}")
    config = "rtmpose/custom.py"
    weights = "rtmpose/weights.pth"
    files = {config: "configuration", weights: "weight file"}
    for name, contents in files.items():
        put(source / "models" / name, contents)
    put(root / "models/MODEL_MANIFEST.json", json.dumps({"models": [
        {"path": name, "sha256": hashlib.sha256(contents.encode()).hexdigest()}
        for name, contents in files.items()
    ]}))
    assert importer.main(["--from", str(source), "--repo-root", str(root)]) == 0
    for relative in ["model_package.json", "model.pt", "artifacts/evaluation.json"]:
        assert (root / "models/match_state" / relative).read_bytes() == (package / relative).read_bytes()
    assert (root / "models" / config).read_text() == "configuration"
    assert (root / "models" / weights).read_text() == "weight file"


def test_dry_run_keeps_file_tree_unchanged(tmp_path, importer, capsys):
    source = tmp_path / "source"
    root = tmp_path / "target"
    root.mkdir()
    put(source / "yolo11n.pt", "new weight")
    put(source / "match_state/model_package.json", "{}")
    paths_before = set(tmp_path.rglob("*"))
    assert importer.main(["--from", str(source), "--repo-root", str(root), "--dry-run"]) == 0
    assert set(tmp_path.rglob("*")) == paths_before
    assert "yolo11n.pt：将导入" in capsys.readouterr().out


def test_concurrent_destination_wins(tmp_path, importer, monkeypatch):
    origin = put(tmp_path / "source.txt", "new weight")
    target = tmp_path / "models/target.pt"
    publish = importer.publish_file

    def race(temporary, destination):
        put(destination, "first writer")
        publish(temporary, destination)

    monkeypatch.setattr(importer, "publish_file", race)
    assert importer.copy_model(origin, target, None)[0] == "skipped"
    assert target.read_text() == "first writer"
    assert list(target.parent.iterdir()) == [target]
