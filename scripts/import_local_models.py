#!/usr/bin/env python3
"""从本机目录补齐瞬境的模型权重。"""

from __future__ import annotations

import ctypes
import errno
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

MODEL_FILES = ("yolo11n.pt", "ball/pickleball-ball.pt", "ball/tennis-ball.pt", "court-line/best.pt")
MATCH_MANIFEST = "match_state/model_package.json"


def model_source(source, name):
    paths = [source / name, source / "models" / name]
    if name == "yolo11n.pt":
        paths.append(source / "backend/yolo11n.pt")
    return next((path for path in paths if path.is_file()), None)


def match_files(source):
    package = model_source(source, MATCH_MANIFEST)
    if package is None:
        return [(MATCH_MANIFEST, None)]
    files = []
    for directory, dirs, names in os.walk(package.parent):
        root = Path(directory)
        dirs[:] = sorted(name for name in dirs if not (root / name).is_symlink())
        for name in sorted(names):
            path = root / name
            if path != package and path.is_file():
                files.append((f"match_state/{path.relative_to(package.parent).as_posix()}", path))
    return files + [(MATCH_MANIFEST, package)]


def publish_file(temporary, destination):
    """原子发布文件，目标在复制期间被创建时也保留现有文件。"""
    if sys.platform == "darwin":
        rename_exclusive = ctypes.CDLL(None, use_errno=True).renamex_np
        rename_exclusive.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        rename_exclusive.restype = ctypes.c_int
        rename_excl = 0x00000004
        if rename_exclusive(os.fsencode(temporary), os.fsencode(destination), rename_excl) != 0:
            code = ctypes.get_errno()
            raise OSError(code, os.strerror(code), destination)
    elif os.name == "nt":
        temporary.rename(destination)
    else:
        os.link(temporary, destination)


def copy_model(source, destination, expected):
    from pickleball_doctor import sha256_file

    destination.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix=f".{destination.name}.", dir=destination.parent)
    os.close(handle)
    temporary = Path(name)
    try:
        cloned = False
        if platform.system() == "Darwin":
            try:
                cloned = subprocess.run(
                    ["/bin/cp", "-c", source.resolve(), temporary], capture_output=True, check=False
                ).returncode == 0
            except OSError:
                pass
        if not cloned:
            shutil.copy2(source, temporary)
        if expected and sha256_file(temporary) != expected:
            return "mismatch", "校验不符，未采用"
        try:
            publish_file(temporary, destination)
        except OSError as exc:
            if exc.errno == errno.EEXIST:
                return "skipped", "已存在跳过"
            raise
        return "imported", "已导入"
    finally:
        temporary.unlink(missing_ok=True)


def import_models(source, model_dir, checksums, dry_run):
    names = [*MODEL_FILES, *(name for name in checksums if name.startswith("rtmpose/"))]
    files = [(name, model_source(source, name)) for name in names] + match_files(source)
    results = []
    match_failed = False
    for name, origin in files:
        destination = model_dir / name
        if os.path.lexists(destination):
            status, message = "skipped", "已存在跳过"
        elif origin is None:
            status, message = "missing", "来源里没有"
        elif name == MATCH_MANIFEST and match_failed:
            status, message = "error", "模型包有文件未导入，暂不采用清单"
        else:
            try:
                if not destination.parent.resolve().is_relative_to(model_dir.resolve()):
                    raise ValueError("目标目录的符号链接指向模型目录之外")
                if dry_run:
                    status, message = "planned", "将导入"
                else:
                    status, message = copy_model(origin, destination, checksums.get(name))
            except (OSError, ValueError) as exc:
                status, message = "error", f"复制失败：{exc}"
        if name.startswith("match_state/") and status in {"mismatch", "error"}:
            match_failed = True
        results.append({"path": name, "status": status, "message": message})
    return results


def main(argv=None):
    from pickleball_doctor import REPO_ROOT, ChineseParser, manifest_hashes

    argv = sys.argv[1:] if argv is None else argv
    parser = ChineseParser(description="从本机目录导入缺少的瞬境模型")
    parser.add_argument("--from", dest="source", type=Path, required=True)
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true")
    try:
        args = parser.parse_args(argv)
        if not args.source.is_dir():
            raise ValueError(f"模型来源目录不存在：{args.source}")
        if not args.repo_root.is_dir():
            raise ValueError(f"仓库目录不存在：{args.repo_root}")
    except ValueError as exc:
        message = f"无法导入模型：{exc}"
        if "--json" in argv:
            print(json.dumps({"error": message}, ensure_ascii=False))
        else:
            print(message, file=sys.stderr)
        return 2

    model_dir = args.repo_root / "models"
    try:
        checksums = manifest_hashes(model_dir / "MODEL_MANIFEST.json")
        results = import_models(args.source, model_dir, checksums, args.dry_run)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        results = [{"path": "MODEL_MANIFEST.json", "status": "error", "message": f"无法读取模型清单：{exc}"}]
    if args.json:
        print(json.dumps({"files": results}, ensure_ascii=False))
    else:
        for item in results:
            print(f"{item['path']}：{item['message']}")
    return int(any(item["status"] in {"mismatch", "error"} for item in results))


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    raise SystemExit(main())
