"""poster 补生成脚本测试；所有素材均在 pytest 临时目录内创建。"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.services.cover_poster import poster_path_for
import scripts.backfill_posters as backfill_posters


def _make_small_video(tmp_path: Path, name: str) -> Path:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("ffmpeg 未安装，无法生成测试视频")
    path = tmp_path / name
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=3:size=96x64:rate=8",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=60,
        check=True,
    )
    return path


def _video(video_id: str, path: Path, source: str = "upload") -> SimpleNamespace:
    return SimpleNamespace(id=video_id, path=str(path), source=source)


def _patch_video_service(monkeypatch: pytest.MonkeyPatch, data_root: Path, videos: list[SimpleNamespace]) -> Mock:
    list_videos = Mock(return_value=videos)
    service = SimpleNamespace(
        storage=SimpleNamespace(uploads_dir=data_root),
        list_videos=list_videos,
    )
    monkeypatch.setattr(backfill_posters, "VideoService", lambda: service)
    return list_videos


def test_dry_run_lists_missing_poster_without_writing_files(tmp_path, monkeypatch, capsys):
    data_root = tmp_path / "uploads"
    data_root.mkdir()
    video_path = _make_small_video(tmp_path, "dry-run.mp4")
    registry = data_root / "dry-run.json"
    registry.write_text('{"id":"dry-run"}\n', encoding="utf-8")
    registry_before = registry.read_bytes()
    video_before = (video_path.stat().st_size, video_path.stat().st_mtime_ns)
    list_videos = _patch_video_service(monkeypatch, data_root, [_video("dry-run", video_path)])

    assert backfill_posters.main(["--json"]) == 0

    report = json.loads(capsys.readouterr().out)
    assert report["data_root"] == str(data_root)
    assert report["items"][0]["status"] == "missing"
    assert report["summary"]["missing"] == 1
    assert not poster_path_for(video_path).exists()
    assert registry.read_bytes() == registry_before
    assert (video_path.stat().st_size, video_path.stat().st_mtime_ns) == video_before
    list_videos.assert_called_once_with()


def test_apply_only_fills_missing_and_preserves_existing_poster_video_and_registry(tmp_path, monkeypatch, capsys):
    data_root = tmp_path / "uploads"
    data_root.mkdir()
    missing_video = _make_small_video(tmp_path, "missing.mp4")
    existing_video = _make_small_video(tmp_path, "existing.mp4")
    unavailable_video = tmp_path / "unavailable.mp4"
    existing_poster = poster_path_for(existing_video)
    existing_poster.write_bytes(b"existing poster must stay unchanged")
    registry = data_root / "registered.json"
    registry.write_text('{"id":"registered","path":"unchanged"}\n', encoding="utf-8")
    registry_before = registry.read_bytes()
    video_stats = {
        path: (path.stat().st_size, path.stat().st_mtime_ns)
        for path in (missing_video, existing_video)
    }
    videos = [
        _video("missing", missing_video),
        _video("existing", existing_video),
        _video("unavailable", unavailable_video),
    ]
    _patch_video_service(monkeypatch, data_root, videos)
    poster_generator = backfill_posters.generate_poster
    generated_sources: list[str] = []

    def record_generation(video_path: str, poster_path: Path) -> bool:
        generated_sources.append(video_path)
        return poster_generator(video_path, poster_path)

    monkeypatch.setattr(backfill_posters, "generate_poster", record_generation)

    assert backfill_posters.main(["--apply", "--json"]) == 0

    report = json.loads(capsys.readouterr().out)
    results = {item["video_id"]: item for item in report["items"]}
    assert results["missing"]["status"] == "missing"
    assert results["missing"]["result"] == "ok"
    assert poster_path_for(missing_video).is_file()
    assert results["existing"]["status"] == "has_poster"
    assert "result" not in results["existing"]
    assert existing_poster.read_bytes() == b"existing poster must stay unchanged"
    assert results["unavailable"]["status"] == "source_unavailable"
    assert results["unavailable"].get("result") is None
    assert generated_sources == [str(missing_video)]
    assert report["summary"] == {
        "failed": 0,
        "has_poster": 1,
        "missing": 1,
        "ok": 1,
        "skipped_exists": 0,
        "source_unavailable": 1,
    }
    assert registry.read_bytes() == registry_before
    assert {
        path: (path.stat().st_size, path.stat().st_mtime_ns)
        for path in video_stats
    } == video_stats
    assert list(tmp_path.glob(".pb041-poster-*.jpg")) == []


def test_video_id_can_be_repeated_to_limit_dry_run_scope(tmp_path, monkeypatch, capsys):
    data_root = tmp_path / "uploads"
    data_root.mkdir()
    paths = {name: _make_small_video(tmp_path, f"{name}.mp4") for name in ("one", "two", "three")}
    _patch_video_service(monkeypatch, data_root, [_video(name, path) for name, path in paths.items()])

    assert backfill_posters.main(["--video-id", "one", "--video-id", "three", "--json"]) == 0

    report = json.loads(capsys.readouterr().out)
    assert [item["video_id"] for item in report["items"]] == ["one", "three"]
    assert all(not poster_path_for(path).exists() for path in paths.values())


def test_unreadable_source_is_reported_and_does_not_stop_apply(tmp_path, monkeypatch, capsys):
    data_root = tmp_path / "uploads"
    data_root.mkdir()
    unreadable_video = _make_small_video(tmp_path, "unreadable.mp4")
    available_video = _make_small_video(tmp_path, "available.mp4")
    real_access = backfill_posters.os.access
    monkeypatch.setattr(
        backfill_posters.os,
        "access",
        lambda path, mode: False if Path(path) == unreadable_video else real_access(path, mode),
    )
    report = backfill_posters.run_backfill(
        [_video("unreadable", unreadable_video), _video("available", available_video)],
        data_root,
        apply=True,
    )

    assert report["items"][0]["status"] == "source_unavailable"
    assert report["items"][1]["result"] == "ok"
    assert poster_path_for(available_video).exists()
    assert report["summary"]["source_unavailable"] == 1
    assert report["summary"]["ok"] == 1
    assert capsys.readouterr().out == ""


def test_apply_does_not_replace_poster_created_during_generation(tmp_path, monkeypatch):
    data_root = tmp_path / "uploads"
    data_root.mkdir()
    video_path = _make_small_video(tmp_path, "racing.mp4")
    poster_path = poster_path_for(video_path)

    def create_existing_poster(_video_path: str, temporary_path: Path) -> bool:
        poster_path.write_bytes(b"concurrent poster")
        temporary_path.write_bytes(b"new poster")
        return True

    monkeypatch.setattr(backfill_posters, "generate_poster", create_existing_poster)
    report = backfill_posters.run_backfill([_video("racing", video_path)], data_root, apply=True)

    assert report["items"][0]["result"] == "skipped_exists"
    assert poster_path.read_bytes() == b"concurrent poster"
    assert report["summary"]["skipped_exists"] == 1
    assert list(tmp_path.glob(".pb041-poster-*.jpg")) == []


def test_apply_falls_back_when_filesystem_has_no_hard_links(tmp_path, monkeypatch):
    """外接盘常见的 exFAT 不支持硬链接，仍应以不覆盖的方式写入 poster。"""
    import errno

    data_root = tmp_path / "uploads"
    data_root.mkdir()
    video_path = _make_small_video(tmp_path, "exfat.mp4")
    poster_path = poster_path_for(video_path)

    def no_hard_links(*_args, **_kwargs):
        raise OSError(errno.ENOTSUP, "Operation not supported")

    monkeypatch.setattr(backfill_posters.os, "link", no_hard_links)
    report = backfill_posters.run_backfill([_video("exfat", video_path)], data_root, apply=True)

    assert report["items"][0]["result"] == "ok"
    assert poster_path.stat().st_size > 0
    assert list(tmp_path.glob(".pb041-poster-*.jpg")) == []
