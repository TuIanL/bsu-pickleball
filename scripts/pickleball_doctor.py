#!/usr/bin/env python3
"""只读检查瞬境的本机运行环境，并为启动脚本生成配置。"""

from __future__ import annotations

import argparse
import collections
import contextlib
import hashlib
import http.client
import json
import os
import platform
import re
import shlex
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
GROUPS = ("环境", "端口与运行状态", "数据", "模型")
STATUSES = {"ok": "正常", "warn": "提醒", "fail": "错误", "info": "信息"}
CORE_MODULES = ("fastapi", "uvicorn", "sqlalchemy", "alembic", "pydantic", "numpy", "cv2", "scipy", "pandas", "multipart")
VISION_MODULES = ("ultralytics", "torch")
MATCH_MODULES = ("torch", "torchvision", "cv2", "numpy")
POSE_MODULES = ("torch", "mmpose", "mmengine")
MODULES = sorted(set(CORE_MODULES + VISION_MODULES + MATCH_MODULES + POSE_MODULES + ("jsonschema",)))
DATA_DEFAULTS = {
    "data_dir": "data",
    "database_path": "data/app.sqlite3",
    "uploads_dir": "data/uploads",
    "outputs_dir": "data/outputs",
    "recordings_dir": "data/recordings",
    "calibrations_dir": "data/calibrations",
    "tmp_dir": "data/tmp",
    "cameras_dir": "data/cameras",
}
DATA_DIRS = tuple(key for key in DATA_DEFAULTS if key.endswith("_dir"))
BALL_PATHS = ("ball/pickleball-ball.pt", "ball/tennis-ball.pt", "ball/best.pt", "pickleball-multitarget/model.pt")
COURT_PATHS = ("court-line/best.pt", "court-line/court-line-seg.pt")
POSE_CONFIG = "rtmpose/configs/body_2d_keypoint/rtmpose/body8/rtmpose-m_8xb512-700e_body8-halpe26-256x192.py"
POSE_CHECKPOINT = "rtmpose/rtmpose-m_simcc-body7_pt-body7-halpe26_700e-256x192-4d3e73dd_20230605.pth"
MATCH_PREFIX = "MATCH_STATE_SEGMENTATION_"
BACKEND_TRUE = {"true", "1", "yes"}
INSTALL = "双击 install-pickleball.command 安装"
SYNC = "关掉网站后双击 install-pickleball.command 同步"
STOP = "双击 stop-pickleball.command 停止后再启动"
RESTART = "确认没有正在进行的录制或上传后，双击 stop-pickleball.command，再双击 start-pickleball.command 重启"
BACKUP_DATABASE = "先不要启动，把该数据库文件连同同名的 -wal、-shm 文件一起备份后再处理"
MODEL_DOWNLOAD = "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.pt"
MODULE_PROBE = """
import contextlib
import importlib.metadata
import importlib.util
import json
import sys

with contextlib.redirect_stdout(sys.stderr):
    modules = {}
    for name in sys.argv[1:]:
        try:
            modules[name] = importlib.util.find_spec(name) is not None
        except (ImportError, ValueError):
            modules[name] = False
    versions = {d.metadata["Name"]: d.version for d in importlib.metadata.distributions() if d.metadata["Name"]}
    result = {"modules": modules, "versions": versions, "cuda": False, "mps": False}
    if modules["torch"]:
        try:
            import torch
            result["cuda"] = torch.cuda.is_available()
            mps = getattr(torch.backends, "mps", None)
            result["mps"] = bool(mps and mps.is_available())
        except Exception as exc:
            result["torch_error"] = str(exc)
print(json.dumps(result))
"""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Probes:
    """集中提供会依赖设备、系统或外部进程的探测。"""

    def system(self):
        return platform.system(), platform.mac_ver()[0] or platform.release(), platform.machine()

    def which(self, name):
        return shutil.which(name)

    def run(self, command, *, timeout=5, cwd=None, env=None):
        try:
            return subprocess.run(
                command, cwd=cwd, env=env, timeout=timeout, capture_output=True, text=True,
                encoding="utf-8", errors="replace", check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return subprocess.CompletedProcess(command, 1, "", str(exc))

    def modules(self, python, backend):
        proc = self.run([python, "-B", "-c", MODULE_PROBE, *MODULES], timeout=90, cwd=backend)
        if proc.returncode != 0:
            return None
        try:
            result = json.loads(proc.stdout)
            if isinstance(result["modules"], dict) and isinstance(result["versions"], dict):
                return result
        except (ValueError, TypeError, KeyError):
            pass
        return None

    def listeners(self, port):
        """有监听但无法识别进程时返回 {None}。"""
        if lsof := self.which("lsof"):
            proc = self.run([lsof, "-nP", "-t", f"-iTCP:{port}", "-sTCP:LISTEN"])
            pids = {int(pid) for pid in proc.stdout.split() if pid.isdecimal()}
            if pids:
                return pids
        for host in ("127.0.0.1", "::1"):
            try:
                with socket.create_connection((host, port), timeout=0.3):
                    return {None}
            except OSError:
                continue
        return set()

    def children(self, pid):
        if pgrep := self.which("pgrep"):
            result = self.run([pgrep, "-P", str(pid)])
            return {int(child) for child in result.stdout.split() if child.isdecimal()}
        return set()

    def process_name(self, pid):
        if ps := self.which("ps"):
            return self.run([ps, "-o", "comm=", "-p", str(pid)]).stdout.strip()
        return ""

    def pid_alive(self, pid):
        if platform.system() == "Windows":
            if tasklist := self.which("tasklist"):
                output = self.run([tasklist, "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"]).stdout
                return f'","{pid}","' in output
            return False
        if ps := self.which("ps"):
            state = self.run([ps, "-o", "stat=", "-p", str(pid)]).stdout.strip()
            return bool(state and not state.startswith("Z"))
        return False

    def http_get(self, url):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        try:
            with opener.open(url, timeout=3) as response:
                body = response.read(4096) if url.endswith("/health") else b""
                return response.status, body
        except (OSError, ValueError, http.client.HTTPException):
            return None, b""

    def writable(self, path):
        return os.access(path, os.W_OK)

    def mounted(self, path):
        return os.path.ismount(path)

    def read_only(self, path):
        return bool(os.statvfs(path).f_flag & os.ST_RDONLY)

    def free_bytes(self, path):
        return shutil.disk_usage(path).free


def absolute_path(base, value):
    return Path(os.path.abspath(base / value))


def vite_node_supported(value):
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:\+\S+)?", value.strip())
    if not match:
        return False
    major, minor, _patch = map(int, match.groups())
    return (major == 20 and minor >= 19) or (major == 22 and minor >= 12) or major > 22


def package_name(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def parse_python_lock(path):
    return {
        package_name(name): version
        for name, version in re.findall(
            r"^([A-Za-z0-9_.-]+)==([^\s;\\]+)", path.read_text(encoding="utf-8"), re.MULTILINE
        )
    }


def python_lock_diff(pins, versions):
    installed = {package_name(name): version for name, version in versions.items()}
    missing = sorted(pins.keys() - installed.keys())
    different = sorted(name for name in pins.keys() & installed.keys() if pins[name] != installed[name])
    return missing, different


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def frontend_lock_diff(root):
    expected = read_json(root / "package-lock.json")["packages"]
    installed = read_json(root / "node_modules/.package-lock.json")["packages"]
    return sorted(
        name for name, entry in expected.items()
        if name.startswith("node_modules/")
        and not (entry.get("optional") and name not in installed)
        and (name not in installed or entry.get("version") != installed[name].get("version"))
    )


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def manifest_hashes(path):
    if not path.exists():
        return {}
    hashes = {}
    for entry in read_json(path).get("models", []):
        name = entry["path"]
        relative = Path(name)
        if relative.is_absolute() or relative.drive or ".." in relative.parts:
            raise ValueError(f"清单路径超出模型目录：{name}")
        digest = entry.get("sha256")
        if digest is not None:
            if not isinstance(digest, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", digest):
                raise ValueError(f"清单 SHA-256 无效：{name}")
            hashes[name] = digest.lower()
    return hashes


class Config:
    def __init__(self, root, env, system):
        self.root = root
        self.backend = root / "backend"
        self.env = env
        self.runtime = absolute_path(Path.cwd(), self.get("RUNTIME_DIR") or root / ".runtime")
        python_default = (
            root / ".venv/Scripts/python.exe" if system == "Windows" else self.backend / ".venv/bin/python"
        )
        self.python = absolute_path(Path.cwd(), self.get("PYTHON") or python_default)
        self.backend_port = self.port("BACKEND_PORT", 8000)
        self.frontend_port = self.port("FRONTEND_PORT", 5173)
        if self.backend_port == self.frontend_port:
            raise ValueError("后端与前端需要使用不同的端口")
        self.data_paths = {
            name: self.path(name.upper(), default, empty_uses_default=False)
            for name, default in DATA_DEFAULTS.items()
        }
        self.data_paths["analysis_control_database_path"] = self.path(
            "ANALYSIS_CONTROL_DATABASE_PATH", self.data_paths["outputs_dir"].parent / "analysis_control.sqlite3"
        )
        self.model_dir = self.path("MODEL_DIR", root / "models")
        self.match_dir = self.path(MATCH_PREFIX + "PACKAGE_DIR", root / "models/match_state")

    def get(self, name, default=None):
        return self.env.get("PICKLEBALL_" + name, default)

    def path(self, name, default, *, empty_uses_default=True):
        value = self.get(name, default)
        if empty_uses_default and not value:
            value = default
        return absolute_path(self.backend, value)

    def port(self, name, default):
        value = self.get(name) or str(default)
        if not re.fullmatch(r"[0-9]+", value) or not 1 <= int(value) <= 65535:
            raise ValueError(f"PICKLEBALL_{name} 必须是 1 至 65535 之间的端口号")
        return int(value)


def read_pid(path):
    try:
        value = int(path.read_text(encoding="utf-8").strip())
        return value if value > 0 else None
    except (OSError, ValueError):
        return None


def volume_name(path):
    match = re.match(r"^/Volumes/([^/]+)(?:/|$)", str(path))
    return match[1] if match and match[1] not in {".", ".."} else None


def database_volumes(connection):
    """统计每块外接盘上的录制条数。素材片段只登记用到的盘，不计入录制条数。"""
    volumes = collections.Counter()
    for table, fields, counted in (
        ("capture_takes", ("storage_root", "session_dir"), True),
        ("media_fragments", ("file_path",), False),
    ):
        available = {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
        columns = [name for name in fields if name in available]
        if not columns:
            continue
        conditions = " OR ".join(f"{column} LIKE '/Volumes/%'" for column in columns)
        rows = connection.execute(f"SELECT {', '.join(columns)} FROM {table} WHERE {conditions}")
        for row in rows:
            for name in {name for value in row if (name := volume_name(value))}:
                volumes[name] += int(counted)
    return volumes


class Doctor:
    def __init__(self, root, env, probes, mode):
        self.probes = probes
        self.system, self.release, self.machine = probes.system()
        self.config = Config(root, env, self.system)
        self.mode = mode
        self.checks = []
        self.decisions = {}
        self.running = False
        self.database_active = False
        self.module_result = None
        self.modules = {}
        self.versions = {}
        self.cuda = self.mps = False
        self.volumes = collections.Counter()
        self.volume_links = collections.defaultdict(set)

    def add(self, group, key, status, title, detail="", hint=""):
        self.checks.append({
            "id": key, "group": GROUPS[group], "status": status, "title": title, "detail": detail, "hint": hint,
        })

    def environment(self):
        mac = self.system == "Darwin"
        apple = self.machine in {"arm64", "aarch64"}
        name = f"macOS {self.release}（{'Apple 芯片' if apple else 'Intel 芯片'}）" if mac else (
            f"{self.system} {self.release}（{self.machine}）"
        )
        intel_tip = "Intel Mac 不支持当前的模型推理依赖，只能用基础模式" if mac and not apple else ""
        self.add(0, "system", "info", name, intel_tip)
        self.python_environment()
        self.frontend_environment()
        self.ffmpeg()

    def python_environment(self):
        config = self.config
        if not config.python.is_file():
            self.add(0, "python", "fail", "没有找到后端 Python 环境（backend/.venv）", str(config.python), INSTALL)
            return
        result = self.probes.run([config.python, "--version"])
        version = (result.stdout or result.stderr).strip()
        if result.returncode or not re.match(r"^Python 3\.11(?:\.|$)", version):
            self.add(0, "python", "fail", "后端需要 Python 3.11", version, INSTALL)
            return
        self.add(0, "python", "ok", f"后端 {version}", str(config.python))
        self.module_result = self.probes.modules(config.python, config.backend)
        if self.module_result is None:
            self.add(0, "python-dependencies", "warn", "无法确认后端依赖", hint=SYNC)
            return
        self.modules = self.module_result["modules"]
        self.versions = {package_name(name): version for name, version in self.module_result["versions"].items()}
        self.cuda = bool(self.module_result.get("cuda"))
        self.mps = bool(self.module_result.get("mps"))
        missing = self.missing_modules(CORE_MODULES)
        if missing:
            self.add(0, "python-dependencies", "fail", "后端缺少核心依赖", "、".join(missing), INSTALL)
        else:
            self.add(0, "python-dependencies", "ok", "后端核心依赖齐全")
        if not self.modules.get("jsonschema"):
            self.add(0, "jsonschema", "warn", "缺少可选依赖 jsonschema", hint=SYNC)
        self.python_lock()

    def python_lock(self):
        try:
            pins = parse_python_lock(self.config.backend / "requirements-py311.lock")
            if not pins:
                raise ValueError("没有找到锁定版本")
        except (OSError, ValueError) as exc:
            self.add(0, "python-lock-unverified", "warn", "无法读取后端依赖锁文件", str(exc), SYNC)
            return
        missing, different = python_lock_diff(pins, self.versions)
        if not missing and not different:
            self.add(0, "python-lock", "ok", "后端依赖与锁定版本一致")
            return
        notes = []
        if missing:
            notes.append("缺少 " + "、".join(missing[:5]))
        if different and len(missing) < 5:
            notes.append("版本不同 " + "、".join(different[:5 - len(missing)]))
        self.add(0, "python-lock", "warn", f"有 {len(missing) + len(different)} 处与锁定版本不同", "，".join(notes), SYNC)

    def frontend_environment(self):
        root = self.config.root
        node = self.probes.which("node")
        npm = self.probes.which("npm")
        npm_env = {**os.environ, "npm_config_logs_max": "0", "npm_config_update_notifier": "false"}
        npm_result = self.probes.run([npm, "--version"], cwd=root, env=npm_env) if npm else None
        npm_version = npm_result.stdout.strip() if npm_result and npm_result.returncode == 0 else "无法确认"
        if not node:
            self.add(0, "node", "fail", "找不到 Node.js", hint=INSTALL)
        else:
            result = self.probes.run([node, "--version"])
            version = result.stdout.strip()
            if not result.returncode and vite_node_supported(version):
                self.add(0, "node", "ok", f"Node.js {version}，npm {npm_version}")
            else:
                title = f"Node.js {version} 太旧，需要 20.19 以上（或 22.12 以上）" if version else "无法确认 Node.js 版本"
                self.add(0, "node", "fail", title, f"npm {npm_version}", INSTALL)

        vite = root / "node_modules/.bin/vite"
        if not vite.is_file() and not (self.system == "Windows" and vite.with_suffix(".cmd").is_file()):
            self.add(0, "frontend-dependencies", "fail", "前端依赖还没装", hint=INSTALL)
            return
        try:
            different = frontend_lock_diff(root)
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            self.add(0, "frontend-lock-unverified", "warn", "无法确认前端依赖是否最新", str(exc), SYNC)
            return
        if different:
            self.add(0, "frontend-lock", "warn", f"前端依赖有 {len(different)} 处与锁文件不同", "、".join(different[:5]), SYNC)
        else:
            self.add(0, "frontend-lock", "ok", "前端依赖与锁文件一致")

    def ffmpeg(self):
        ffmpeg, ffprobe = self.probes.which("ffmpeg"), self.probes.which("ffprobe")
        if not ffmpeg or not ffprobe:
            self.add(0, "ffmpeg", "warn", "找不到 FFmpeg：录制、视频合并和部分素材探测不可用",
                     hint="双击 install-pickleball.command，或运行 brew install ffmpeg")
            return
        versions = []
        for binary in (ffmpeg, ffprobe):
            output = self.probes.run([binary, "-version"]).stdout
            match = re.match(r"\w+ version (\S+)", output)
            versions.append(match[1] if match else "版本未知")
        self.add(0, "ffmpeg", "ok", f"FFmpeg {versions[0]}，ffprobe {versions[1]}")

    def ports(self):
        config = self.config
        ports = (config.backend_port, config.frontend_port)
        listeners = {port: self.probes.listeners(port) for port in ports}
        pid_files = config.runtime / "pids"
        recorded = {
            service: read_pid(pid_files / f"{service}.pid") for service in ("backend", "frontend", "analysis-worker")
        }
        live = {service: pid for service, pid in recorded.items() if pid is not None and self.probes.pid_alive(pid)}
        self.database_active = "backend" in live or "analysis-worker" in live
        if not any(listeners.values()):
            if live:
                self.add(1, "ports", "fail", "上次启动的服务没有完全运行", hint=STOP)
            else:
                self.add(1, "ports", "ok", f"端口 {ports[0]}、{ports[1]} 空闲")
            return

        owned = set()
        pending = list(live.values())
        while pending:
            pid = pending.pop()
            if pid not in owned:
                owned.add(pid)
                pending.extend(self.probes.children(pid) - owned)

        foreign = False
        for port, pids in listeners.items():
            for pid in sorted(pids - owned, key=lambda value: value or 0):
                foreign = True
                detail = "无法识别监听进程"
                if pid is not None:
                    detail = f"pid {pid}，{self.probes.process_name(pid) or '进程名未知'}"
                variable = "BACKEND" if port == config.backend_port else "FRONTEND"
                alternative = next(candidate for candidate in (port + 1, port - 1, port + 2)
                                   if 1 <= candidate <= 65535 and candidate not in ports)
                self.add(1, f"port-{port}", "fail", f"端口 {port} 被其他程序占用（{detail}）",
                         hint=f"关掉该程序，或换端口后再启动，例如 PICKLEBALL_{variable}_PORT={alternative} npm run app:start")
        if foreign:
            return

        backend_url = f"http://127.0.0.1:{ports[0]}/health"
        frontend_url = f"http://127.0.0.1:{ports[1]}/"
        backend_ok = bool(listeners[ports[0]]) and self.backend_healthy(backend_url)
        frontend_ok = bool(listeners[ports[1]]) and self.probes.http_get(frontend_url)[0] == 200
        if not (backend_ok and frontend_ok):
            self.add(1, "ports", "fail", "上次启动的服务没有完全运行", hint=STOP)
            return

        self.database_active = True
        proxy = frontend_url + "__analysis_api/health"
        proxy_ok = self.probes.http_get(proxy)[0] == 200
        worker = live.get("analysis-worker")
        worker_ok = worker is not None and self.probes.pid_alive(worker)
        address = f"http://localhost:{ports[1]}"
        if self.mode == "start" and not (proxy_ok and worker_ok):
            # 只有部分服务在运行：不报告“已在运行”，也不再启动第二份进程。
            self.add(1, "ports", "info", f"网站在运行（{address}），但不完整，这次不重复启动")
        else:
            self.running = True
            title = "网站已在运行" if self.mode == "start" else "网站正在运行"
            self.add(1, "ports", "ok", f"{title}：{address}")
        if self.mode == "report":
            self.add(1, "backend-health", "ok", "后端健康检查通过", backend_url)
            self.add(1, "frontend-health", "ok", "前端首页可以访问", frontend_url)
        if proxy_ok:
            self.add(1, "proxy-health", "ok", "前端代理健康检查通过", proxy)
        else:
            self.add(1, "proxy-health", "fail", "前端到后端的代理不通", proxy, RESTART)
        if worker_ok:
            self.add(1, "worker-health", "ok", "分析 Worker 正在运行", f"pid {worker}")
        else:
            self.add(1, "worker-health", "fail", "分析 Worker 没有在运行：新的分析任务不会执行", hint=RESTART)

    def backend_healthy(self, url):
        status, body = self.probes.http_get(url)
        try:
            return status == 200 and json.loads(body) == {"status": "ok"}
        except (ValueError, TypeError):
            return False

    def data(self):
        data = self.config.data_paths
        self.database("database", "主数据库", data["database_path"])
        if data["analysis_control_database_path"] != data["database_path"]:
            self.database("control-database", "分析控制数据库", data["analysis_control_database_path"])
        self.data_directories()
        parent = data["data_dir"]
        while not parent.exists() and parent != parent.parent:
            parent = parent.parent
        try:
            free_gb = self.probes.free_bytes(parent) / 1_000_000_000
            detail = f"{free_gb:.1f} GB"
            if free_gb < 2:
                self.add(2, "disk", "warn", f"本机磁盘只剩 {detail}：录制和分析可能失败", hint="请先清理空间")
            elif free_gb < 10:
                self.add(2, "disk", "warn", f"本机磁盘剩余 {detail}", hint="录制长视频前建议清理")
            else:
                self.add(2, "disk", "ok", f"本机磁盘剩余 {detail}")
        except OSError as exc:
            self.add(2, "disk", "warn", "无法确认磁盘剩余空间", str(exc), "在系统设置中检查储存空间")
        if self.system == "Darwin":
            self.external_volumes()

    def database(self, key, label, path):
        if not path.exists():
            self.add(2, key, "info", f"{label}首次启动时会自动创建", str(path))
            return
        try:
            if self.database_active:
                with path.open("rb") as file:
                    header = file.read(20)
                # WAL 模式的只读连接也可能创建共享文件。缺少任一文件时跳过。
                if header.startswith(b"SQLite format 3\x00") and header[18:20] == b"\x02\x02" and not all(
                    Path(str(path) + suffix).is_file() for suffix in ("-wal", "-shm")
                ):
                    # 只读连接可能新建 -wal、-shm；网站运行中宁可跳过，停止网站后的自检会检查。
                    self.add(2, key, "info", f"网站运行中，{label}这次跳过完整性检查", str(path))
                    return
            uri = path.as_uri() + ("?mode=ro" if self.database_active else "?mode=ro&immutable=1")
            with contextlib.closing(sqlite3.connect(uri, uri=True, timeout=0.5)) as connection:
                connection.execute("PRAGMA temp_store=MEMORY")
                row = connection.execute("PRAGMA quick_check").fetchone()
                if row != ("ok",):
                    detail = row[0] if row else "未收到检查结果"
                    self.add(2, key, "fail", f"{label}完整性检查没通过：{detail}", str(path), BACKUP_DATABASE)
                    return
                if self.system == "Darwin":
                    self.volumes.update(database_volumes(connection))
            self.add(2, key, "ok", f"{label}完整性检查通过（{path.stat().st_size:,} 字节）", str(path))
        except (OSError, sqlite3.Error) as exc:
            sqlite_code = getattr(exc, "sqlite_errorname", "")
            reason = str(exc)
            if sqlite_code.startswith(("SQLITE_CORRUPT", "SQLITE_NOTADB")) or (
                "not a database" in reason or "malformed" in reason
            ):
                self.add(2, key, "fail", f"{label}完整性检查没通过：{reason}", str(path), BACKUP_DATABASE)
            elif sqlite_code.startswith(("SQLITE_BUSY", "SQLITE_LOCKED")) or "locked" in reason or "busy" in reason:
                self.add(2, key, "warn", f"{label}正忙，跳过检查", reason, "稍后重新运行自检")
            else:
                self.add(2, key, "warn", f"无法打开{label}", reason, "检查数据库路径及读取权限")

    def data_directories(self):
        config = self.config
        unwritable, broken = [], set()
        paths = {config.data_paths[key] for key in DATA_DIRS}
        for path in sorted(paths):
            external = self.inspect_link(path, broken) or (self.system == "Darwin" and volume_name(path))
            if not path.exists():
                continue
            if not path.is_dir() or not self.probes.writable(path):
                unwritable.append(str(path))
            if path.is_dir() and not external:
                try:
                    for child in path.iterdir():
                        self.inspect_link(child, broken)
                except OSError as exc:
                    self.add(2, "directory-list", "warn", f"无法查看目录 {path}", str(exc), "检查目录的读取权限")
        if unwritable:
            self.add(2, "data-directories", "fail", "数据目录不可写", "、".join(unwritable), "修正目录权限或设置可写的数据路径")
        elif config.data_paths["data_dir"].exists():
            self.add(2, "data-directories", "ok", "现有数据目录可写", str(config.data_paths["data_dir"]))
        else:
            self.add(2, "data-directories", "info", "数据目录首次启动时会自动创建", str(config.data_paths["data_dir"]))
        if broken:
            self.add(2, "broken-links", "warn", "数据目录有失效的符号链接", "、".join(sorted(broken)),
                     "检查目标是否存在，或修正链接")

    def inspect_link(self, path, broken):
        if not path.is_symlink():
            return
        try:
            target = absolute_path(path.parent, path.readlink())
        except OSError:
            broken.add(str(path))
            return
        volume = volume_name(target) if self.system == "Darwin" else None
        if volume:
            self.volumes.setdefault(volume, 0)
            if not path.exists():
                self.volume_links[volume].add(str(path))
        elif not path.exists():
            broken.add(str(path))
        return volume

    def external_volumes(self):
        for key, value in self.config.env.items():
            if key.startswith("PICKLEBALL_") and (name := volume_name(value)):
                self.volumes.setdefault(name, 0)
        for name, count in sorted(self.volumes.items()):
            path = Path("/Volumes") / name
            key = f"volume-{name}"
            if not self.probes.mounted(path):
                affected = f"{count} 条录制及其分析结果暂时打不开" if count else "引用该盘的路径暂时不可用"
                self.add(2, key, "warn", f"外接盘 {name} 没有连接：{affected}",
                         hint="接上硬盘后刷新页面即可，不用重启网站")
                continue
            try:
                if self.probes.read_only(path) or not self.probes.writable(path):
                    self.add(2, key, "warn", f"外接盘 {name} 是只读的：已有结果能看，新的录制和分析结果写不进去",
                             f"数据库里有 {count} 条录制在这块盘上" if count else "", "检查外接盘格式、权限和挂载方式")
                else:
                    free = self.probes.free_bytes(path) / 1_000_000_000
                    note = f"，数据库里有 {count} 条录制在这块盘上" if count else ""
                    self.add(2, key, "ok", f"外接盘 {name} 已连接（剩余 {free:.0f} GB）{note}")
            except OSError as exc:
                self.add(2, key, "warn", f"无法确认外接盘 {name} 的状态", str(exc), "检查外接盘连接")
            if self.volume_links[name]:
                self.add(2, f"{key}-links", "warn", f"外接盘 {name} 有失效的路径链接",
                         "、".join(sorted(self.volume_links[name])), "检查盘内的目标路径或修正链接")

    def missing_modules(self, required):
        return [name for name in required if not self.modules.get(name)]

    def decide(self, name, value):
        self.decisions["PICKLEBALL_" + name] = value

    def model_checks(self):
        config = self.config
        raw_mode = config.get("ENABLE_MODEL_INFERENCE", "")
        mode = raw_mode.lower()
        if mode in {"", "auto"}:
            mode = "auto"
        elif mode in BACKEND_TRUE | {"on"}:
            mode = "required"
        elif mode in {"false", "0", "no", "off"}:
            mode = "off"
        else:
            raise ValueError("PICKLEBALL_ENABLE_MODEL_INFERENCE 应为 auto、true 或 false")
        vision = self.vision(mode)
        detector = self.detector(mode)
        enable = mode == "required" or (mode == "auto" and vision and detector is not None)
        self.decide("ENABLE_MODEL_INFERENCE", str(enable).lower() if mode == "auto" else raw_mode)
        if enable and detector is not None:
            # 后端直接使用这个值；相对名称必须改为实际找到的权重路径。
            self.decide("DEFAULT_DETECTOR_MODEL", str(detector))
        elif (explicit := config.get("DEFAULT_DETECTOR_MODEL")) is not None:
            self.decide("DEFAULT_DETECTOR_MODEL", explicit)

        match_exists = (config.match_dir / "model_package.json").is_file()
        match_enabled = config.get(MATCH_PREFIX + "ENABLED", str(match_exists).lower())
        match_device = config.get(MATCH_PREFIX + "DEVICE", "cuda:0" if self.cuda else "mps" if self.mps else "cpu")
        self.decide(MATCH_PREFIX + "ENABLED", match_enabled)
        self.decide(MATCH_PREFIX + "DEVICE", match_device)
        self.decide("COURT_LINE_DEVICE", config.get("COURT_LINE_DEVICE", "0" if self.cuda else "cpu"))
        self.decide("RTMPOSE_DEVICE", config.get("RTMPOSE_DEVICE", "cuda:0" if self.cuda else "cpu"))
        self.check_model_manifest()
        self.match_state(match_exists, match_enabled.lower() in BACKEND_TRUE, match_device)
        self.optional_detector("BALL_MODEL_PATH", "ball-model", "球检测模型", BALL_PATHS,
                               "球路分析会显示为不可用", "把球检测权重放进 models/ball/，或从旧电脑导入")
        self.optional_detector("COURT_LINE_MODEL_PATH", "court-model", "场地线模型", COURT_PATHS,
                               "自动标定不可用，可以手工点四角标定", "把场地线权重放进 models/court-line/，或从旧电脑导入",
                               explicit_required=True)
        self.pose()

    def vision(self, mode):
        missing = self.missing_modules(VISION_MODULES)
        torch_error = (self.module_result or {}).get("torch_error")
        if missing or torch_error:
            if mode == "off":
                self.add(0, "vision-dependencies", "info", "模型推理已关闭")
                return False
            status = "fail" if mode == "required" and self.module_result is not None else "warn"
            detail = "、".join(missing) if self.module_result is not None else "后端环境未能完成模块探测"
            if torch_error:
                detail = "，".join(filter(None, (detail, f"torch 无法加载：{torch_error}")))
            title = "视觉推理依赖不齐全" if self.module_result is not None else "无法确认视觉推理依赖"
            if mode == "auto":
                title += "，本次以基础模式启动，不能做新的人物分析"
            self.add(0, "vision-dependencies", status, title, detail, INSTALL)
            return False
        accelerator = "CUDA" if self.cuda else "MPS" if self.mps else "仅 CPU"
        versions = "、".join(f"{name} {self.versions.get(name, '版本未知')}" for name in VISION_MODULES)
        self.add(0, "vision-dependencies", "ok", f"视觉推理依赖齐全（{accelerator}）", versions)
        return True

    def detector(self, mode):
        config = self.config
        name = config.get("DEFAULT_DETECTOR_MODEL") or "yolo11n.pt"
        candidate = absolute_path(config.model_dir, name)
        if not candidate.is_file():
            candidate = absolute_path(config.backend, name)
        if candidate.is_file():
            self.add(3, "detector-model", "ok", "人物检测模型已找到", self.display_path(candidate))
            return candidate
        if mode == "off":
            self.add(3, "detector-model", "info", f"没有找到人物检测模型 {name}，模型推理已关闭")
        else:
            title = f"没有找到人物检测模型 {name}"
            if mode == "auto":
                title += "，本次以基础模式启动：可以录制、标定和查看已有结果，但不能做新的人物分析"
            self.add(3, "detector-model", "fail" if mode == "required" else "warn", title,
                     hint=f"把权重放进 models/，或运行 install-pickleball.command 从文件夹导入。yolo11n.pt 官方下载：{MODEL_DOWNLOAD}")
        return None

    def check_model_manifest(self):
        root = self.config.model_dir
        try:
            hashes = manifest_hashes(root / "MODEL_MANIFEST.json")
            count, mismatches = 0, []
            for name, expected in hashes.items():
                path = root / name
                if not path.is_file():
                    continue
                count += 1
                if sha256_file(path) != expected:
                    mismatches.append(name)
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            self.add(3, "model-manifest", "fail", "无法校验模型清单", str(exc), "检查 MODEL_MANIFEST.json 和本地模型文件")
            return
        if mismatches:
            self.add(3, "model-manifest", "fail", f"模型文件与清单不一致：{'、'.join(mismatches)}",
                     hint="从可信来源换回与 MODEL_MANIFEST.json 一致的模型文件")
        else:
            self.add(3, "model-manifest", "ok", f"{count} 个登记模型校验通过")

    def match_state(self, exists, enabled, device):
        config = self.config
        hint = "核对模型包、视觉依赖和推理设备，或关闭比赛状态模型"
        if not enabled:
            title = "比赛状态模型已关闭，自动切分不可用" if exists else "未部署比赛状态模型，自动切分不可用"
            self.add(3, "match-model" if exists else "match-model-missing", "info", title,
                     hint="从可信部署副本导入 models/match_state/ 完整模型包")
            return
        if not exists:
            self.add(3, "match-model-missing", "fail", "比赛状态模型包缺少 model_package.json", str(config.match_dir), hint)
            return

        proc = self.probes.run([
            config.python, "-B", config.root / "scripts/verify_match_state_model_package.py",
            "--package-dir", config.match_dir,
            "--schema", config.backend / "app/resources/match_state_model_package.schema.v1.json", "--strict",
        ], timeout=120, cwd=config.backend)
        if proc.returncode:
            output = (proc.stdout + "\n" + proc.stderr).strip()
            try:
                errors = json.loads(proc.stdout).get("errors", [])
            except (ValueError, AttributeError):
                errors = []
            detail = "；".join(errors[-4:] or output.splitlines()[-4:])
            self.add(3, "match-model", "fail", "比赛状态模型包校验失败", detail, hint)
            return

        profile = config.get(MATCH_PREFIX + "REQUIRED_PROFILE", "match_default")
        package = read_json(config.match_dir / "model_package.json")
        profiles = package.get("profiles")
        if profiles is not None and profile not in profiles:
            self.add(3, "match-model", "fail", f"比赛状态模型包不支持 profile={profile}", hint=hint)
            return
        if device != "cpu" and not (device == "mps" and self.mps) and not (
            re.fullmatch(r"cuda:\d+", device) and self.cuda
        ):
            self.add(3, "match-model", "fail", f"比赛状态模型设备 {device!r} 不可用", hint=hint)
            return
        missing = self.missing_modules(MATCH_MODULES)
        torch_error = (self.module_result or {}).get("torch_error")
        if missing or torch_error:
            status = "warn" if self.module_result is None else "fail"
            self.add(3, "match-model", status, "无法确认或缺少比赛状态模型依赖",
                     torch_error or "、".join(missing), hint)
        else:
            self.add(3, "match-model", "ok", f"比赛状态模型已就绪（设备 {device}）")

    def optional_detector(self, setting, key, label, choices, impact, hint, *, explicit_required=False):
        config = self.config
        explicit = config.get(setting)
        if explicit:
            candidates = [absolute_path(config.backend, explicit)]
        else:
            candidates = [config.model_dir / name for name in choices]
        path = next((candidate for candidate in candidates if candidate.is_file()), None)
        if path is not None:
            self.add(3, key, "ok", f"{label}已找到", self.display_path(path))
        elif explicit and explicit_required:
            self.add(3, key, "fail", f"指定的{label}不存在", str(candidates[0]), f"修正 PICKLEBALL_{setting} 或取消该设置")
        else:
            self.add(3, key, "warn", f"没有{label}：{impact}", str(candidates[0]) if explicit else "", hint)

    def pose(self):
        config = self.config
        if config.get("ENABLE_POSE_INFERENCE", "false").lower() not in BACKEND_TRUE:
            self.add(3, "pose-model", "info", "姿态推理未开启（可选）")
            return
        paths = (
            config.path("RTMPOSE_CONFIG_PATH", config.root / "models" / POSE_CONFIG),
            config.path("RTMPOSE_CHECKPOINT_PATH", config.root / "models" / POSE_CHECKPOINT),
        )
        missing = [str(path) for path in paths if not path.is_file()]
        if self.module_result is not None:
            missing.extend(self.missing_modules(POSE_MODULES))
            if torch_error := self.module_result.get("torch_error"):
                missing.append(f"torch 无法加载：{torch_error}")
        if missing:
            self.add(3, "pose-model", "fail", "姿态推理缺少配置、权重或依赖", "、".join(missing),
                     "按 models/README.md 配置 RTMPose，或关闭姿态推理")
        elif self.module_result is None:
            self.add(3, "pose-model", "warn", "无法确认姿态推理依赖", hint=SYNC)
        else:
            self.add(3, "pose-model", "ok", "姿态推理配置与依赖齐全")

    def display_path(self, path):
        try:
            return str(path.relative_to(self.config.root))
        except ValueError:
            return str(path)

    def report(self):
        self.environment()
        self.ports()
        self.data()
        self.model_checks()
        checks = sorted(self.checks, key=lambda item: GROUPS.index(item["group"]))
        summary = {status: sum(item["status"] == status for item in checks) for status in STATUSES}
        self.decide("PREFLIGHT_WARNINGS", str(summary["warn"]))
        return {
            "schema": "pickleball-doctor.v1", "mode": self.mode, "running": self.running,
            "checks": checks, "summary": summary, "decisions": self.decisions,
        }


def write_decisions(path, decisions):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as file:
            temp_path = Path(file.name)
            for key, value in decisions.items():
                if not re.fullmatch(r"PICKLEBALL_[A-Z0-9_]+", key) or "\x00" in value:
                    raise ValueError("决策文件包含无效的键或值")
                file.write(f"{key}={shlex.quote(value)}\n")
        temp_path.replace(path)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def render(report, output, *, color=False):
    colors = {"ok": 32, "warn": 33, "fail": 31, "info": 90}
    print("瞬境本机自检", file=output)
    for group in GROUPS:
        print(f"\n{group}", file=output)
        for item in report["checks"]:
            if item["group"] != group:
                continue
            status = item["status"]
            marker = f"[{STATUSES[status]}]"
            if color:
                marker = f"\033[{colors[status]}m{marker}\033[0m"
            detail = " ".join(item["detail"].splitlines())
            suffix = f"（{detail}）" if detail else ""
            title = " ".join(item["title"].splitlines())
            print(f"{marker} {title}{suffix}", file=output)
            if item["hint"] and status in {"warn", "fail"}:
                hint = " ".join(item["hint"].splitlines())
                print(f"       → 建议 {hint}", file=output)
    counts = report["summary"]
    if report["mode"] == "report":
        conclusion = f"自检完成：{counts['ok']} 项正常，{counts['warn']} 项提醒，{counts['fail']} 个错误"
    elif report["running"]:
        conclusion = "瞬境已在运行"
    elif counts["fail"]:
        conclusion = f"自检发现 {counts['fail']} 个需要先处理的问题，这次不启动"
    else:
        conclusion = f"自检通过，可以启动（{counts['warn']} 项提醒）"
    print(f"\n{conclusion}", file=output)


class ChineseParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(f"参数有误（{message}），用 --help 查看用法")


def main(argv=None, *, probes=None, env=None):
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env
    parser = ChineseParser(description="检查瞬境本机运行环境")
    parser.add_argument("--mode", choices=("report", "start"), default="report")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--decisions-file", type=Path)
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    try:
        args = parser.parse_args(argv)
        root = args.repo_root.resolve()
        if not root.is_dir():
            raise ValueError(f"仓库目录不存在：{root}")
        doctor = Doctor(root, env, probes or Probes(), args.mode)
        report = doctor.report()
        code = int(bool(report["summary"]["fail"]))
        if args.mode == "start":
            if report["running"]:
                code = 3
            elif code == 0 and not args.json:
                target = args.decisions_file or doctor.config.runtime / "preflight.env"
                write_decisions(target, report["decisions"])
    except Exception as exc:
        message = "自检无法完成：" + " ".join(str(exc).splitlines())
        if "--json" in argv:
            item = {"id": "internal-error", "group": GROUPS[0], "status": "fail", "title": message,
                    "detail": "", "hint": "检查参数后重新运行自检"}
            print(json.dumps({"schema": "pickleball-doctor.v1", "mode": None, "running": False, "checks": [item],
                              "summary": {"ok": 0, "warn": 0, "fail": 1, "info": 0}, "decisions": {}}, ensure_ascii=False))
        else:
            print(message, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        render(report, sys.stdout, color=sys.stdout.isatty() and "NO_COLOR" not in env)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
