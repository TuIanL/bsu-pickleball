#!/usr/bin/env python3
"""为已登记且缺少 poster 的视频生成封面；默认只输出清单。"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.cover_poster import generate_poster, poster_path_for  # noqa: E402
from app.services.video_service import VideoService  # noqa: E402


def _source_is_readable(path: Path) -> bool:
    """检查源视频存在且当前进程可读，不读取视频内容。"""
    try:
        return path.is_file() and os.access(path, os.R_OK)
    except OSError:
        return False


def classify_video(video: Any) -> dict[str, Any]:
    """为登记视频生成清单行，不修改任何文件。"""
    video_path = Path(video.path)
    poster_path = poster_path_for(video_path)
    if poster_path.exists():
        status = "has_poster"
    elif not _source_is_readable(video_path):
        status = "source_unavailable"
    else:
        status = "missing"
    return {
        "video_id": video.id,
        "source": getattr(video, "source", None),
        "video_path": str(video_path),
        "poster_path": str(poster_path),
        "status": status,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="为已登记视频补生成缺失的 poster")
    parser.add_argument("--apply", action="store_true", help="生成缺失的 poster；省略时只列清单")
    parser.add_argument("--video-id", action="append", dest="video_ids", help="限定 video_id，可重复指定")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出清单和汇总")
    return parser


def _generate_missing_poster(video_path: str, poster_path: Path) -> tuple[str, str | None]:
    """先生成临时图片，再用不覆盖的硬链接安装目标 poster。"""
    temporary_path: Path | None = None
    try:
        if poster_path.exists():
            return "skipped_exists", None
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=".pb041-poster-",
            suffix=".jpg",
            dir=poster_path.parent,
        )
        os.close(descriptor)
        temporary_path = Path(temporary_name)
        if not generate_poster(video_path, temporary_path):
            return "failed", None
        try:
            os.link(temporary_path, poster_path)
        except FileExistsError:
            return "skipped_exists", None
        except OSError:
            # exFAT 等文件系统（常见于外接盘）不支持硬链接：改用独占创建写入，同样不会覆盖已有 poster
            try:
                with open(poster_path, "xb") as target:
                    target.write(temporary_path.read_bytes())
            except FileExistsError:
                return "skipped_exists", None
        return "ok", None
    except Exception as exc:  # noqa: BLE001 - 单条失败不影响后续素材
        return "failed", str(exc)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def run_backfill(videos: list[Any], data_root: Path, *, apply: bool = False) -> dict[str, Any]:
    """分类并按需补生成 poster；只对初始分类为 missing 的源调用生成器。"""
    items = [classify_video(video) for video in videos]
    summary = {"has_poster": 0, "missing": 0, "source_unavailable": 0, "ok": 0, "failed": 0, "skipped_exists": 0}

    for item in items:
        summary[item["status"]] += 1
        if not apply or item["status"] != "missing":
            continue

        item["result"], error = _generate_missing_poster(item["video_path"], Path(item["poster_path"]))
        if error:
            item["error"] = error
        summary[item["result"]] += 1

    return {"data_root": str(data_root), "apply": apply, "items": items, "summary": summary}


def _print_human_report(report: dict[str, Any]) -> None:
    print(f"数据根目录：{report['data_root']}")
    print("模式：" + ("apply" if report["apply"] else "dry-run"))
    for item in report["items"]:
        result = item.get("result")
        status = result or item["status"]
        print(
            f"[{status}] video_id={item['video_id']} source={item['source']} "
            f"视频={item['video_path']} poster={item['poster_path']}"
        )
        if item.get("error"):
            print(f"  错误：{item['error']}")
    print("汇总：" + json.dumps(report["summary"], ensure_ascii=False, sort_keys=True))


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    service = VideoService()
    all_videos = service.list_videos()
    requested_ids = set(args.video_ids or [])
    if requested_ids:
        found_ids = {video.id for video in all_videos}
        missing_ids = sorted(requested_ids - found_ids)
        videos = [video for video in all_videos if video.id in requested_ids]
    else:
        missing_ids = []
        videos = all_videos

    report = run_backfill(videos, service.storage.uploads_dir, apply=args.apply)
    report["not_found_video_ids"] = missing_ids
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        _print_human_report(report)
        if missing_ids:
            print("未登记的 video_id：" + ", ".join(missing_ids))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
