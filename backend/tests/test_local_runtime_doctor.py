from __future__ import annotations

import importlib.util
import io
import json
import shutil
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

import pytest

from app.core.config import Settings

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/pickleball_doctor.py"
SPEC = importlib.util.spec_from_file_location("pickleball_doctor", SCRIPT)
doctor = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(doctor)


def put(path, contents=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents, encoding="utf-8")
    return path


def write_json(path, obj):
    return put(path, json.dumps(obj))


class FakeProbes:
    def __init__(self):
        self.platform = "Darwin"
        self.node_version = "v20.20.2"
        self.python_version = "Python 3.11.11"
        self.programs = {"npm", "node", "ffmpeg", "ffprobe"}
        self.port_pids = {}
        self.live_pids = set()
        self.descendants = {}
        self.names = {}
        self.http_status = {}
        self.http_requests = []
        self.mounts = set()
        self.readonly_paths = set()
        self.unwritable_paths = set()
        self.free = 13_000_000_000
        self.module_result = {
            "modules": dict.fromkeys(doctor.MODULES, True),
            "versions": {"FastAPI": "1.0", "uvicorn": "2.0", "torch": "2.13.0", "ultralytics": "8.4.115"},
            "cuda": False,
            "mps": True,
        }
        self.verification = (0, "", "")
        self.commands = []

    def system(self):
        return self.platform, "27.2", "arm64"

    def which(self, name):
        return name if name in self.programs else None

    def run(self, command, **kwargs):
        self.commands.append((command, kwargs))
        program = Path(command[0]).name
        if "--strict" in command:
            code, output, error = self.verification
        else:
            code, error = 0, ""
            output = {
                "python": self.python_version,
                "python.exe": self.python_version,
                "node": self.node_version,
                "npm": "10.8.0",
                "ffmpeg": "ffmpeg version 8.0.1 Copyright",
                "ffprobe": "ffprobe version 8.0.1 Copyright",
            }[program]
        return subprocess.CompletedProcess(command, code, output, error)

    def modules(self, python, backend):
        return self.module_result

    def listeners(self, port):
        return self.port_pids.get(port, set())

    def pid_alive(self, pid):
        return pid in self.live_pids

    def children(self, pid):
        return self.descendants.get(pid, set())

    def process_name(self, pid):
        return self.names.get(pid, "")

    def http_get(self, url):
        self.http_requests.append(url)
        return self.http_status.get(url, (None, b""))

    def mounted(self, path):
        return path in self.mounts

    def read_only(self, path):
        return path in self.readonly_paths

    def writable(self, path):
        return path not in self.unwritable_paths

    def free_bytes(self, path):
        return self.free


@pytest.fixture
def probes():
    return FakeProbes()


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "测试 仓库"
    put(root / "backend/.venv/bin/python")
    put(root / "backend/requirements-py311.lock", "fastapi==1.0\nuvicorn==2.0\n")
    put(root / "node_modules/.bin/vite")
    packages = {"node_modules/vite": {"version": "7.2.7"}}
    write_json(root / "package-lock.json", {"packages": packages})
    write_json(root / "node_modules/.package-lock.json", {"packages": packages})
    return root


def check(repo, probes, key, *, env=None):
    report = doctor.Doctor(repo, env or {}, probes, "report").report()
    return next(item for item in report["checks"] if item["id"] == key)


@pytest.mark.parametrize(("version", "supported"), [
    ("v18.19.0", False), ("v20.18.1", False), ("v21.7.0", False),
    ("v20.19.0", True), ("v22.11.9", False), ("v22.12.0", True), ("v24.1.0", True),
])
def test_node_versions(version, supported, repo, probes):
    assert doctor.vite_node_supported(version) is supported
    probes.node_version = version
    result = check(repo, probes, "node")
    assert result["status"] == ("ok" if supported else "fail")


def test_default_paths_match_backend_settings(repo):
    config = doctor.Config(repo, {}, "Darwin")
    settings = Settings()
    for name in doctor.DATA_DEFAULTS:
        assert config.data_paths[name] == repo / "backend" / getattr(settings, name)
    assert config.data_paths["analysis_control_database_path"] == repo / "backend/data/analysis_control.sqlite3"
    assert config.python == repo / "backend/.venv/bin/python"
    assert doctor.Config(repo, {}, "Windows").python == repo / ".venv/Scripts/python.exe"


def test_relative_overrides_are_based_on_backend(repo):
    config = doctor.Config(repo, {
        "PICKLEBALL_OUTPUTS_DIR": "../历史数据/分析",
        "PICKLEBALL_UPLOADS_DIR": "data/用户上传",
        "PICKLEBALL_DATA_DIR": "../外接数据",
    }, "Darwin")
    assert config.data_paths["uploads_dir"] == repo / "backend/data/用户上传"
    assert config.data_paths["analysis_control_database_path"] == repo / "历史数据/analysis_control.sqlite3"
    assert config.data_paths["database_path"] == repo / "backend/data/app.sqlite3"


def test_python_lock_diff(repo, probes):
    lock = put(repo / "backend/requirements-py311.lock", (
        "# pinned\nTyping_Inspection==0.4.0 \\\n"
        "    --hash=sha256:abc\nFastAPI==1.2\njsonschema==5.0\n"
    ))
    pins = doctor.parse_python_lock(lock)
    assert pins == {"typing-inspection": "0.4.0", "fastapi": "1.2", "jsonschema": "5.0"}
    versions = {"typing.inspection": "0.4.0", "fastAPI": "1.5"}
    assert doctor.python_lock_diff(pins, versions) == (["jsonschema"], ["fastapi"])
    probes.module_result["versions"] = versions
    result = check(repo, probes, "python-lock")
    assert result["status"] == "warn"
    assert "2 处" in result["title"]
    assert "缺少 jsonschema" in result["detail"]
    assert "版本不同 fastapi" in result["detail"]
    assert "typing-inspection" not in result["detail"]
    probes.module_result["versions"] = pins
    assert check(repo, probes, "python-lock")["status"] == "ok"


def test_frontend_lock(repo, probes):
    packages = {
        "": {"version": "1"},
        "node_modules/vite": {"version": "7.0.0"},
        "node_modules/example": {"version": "2.0.0"},
        "node_modules/optional": {"version": "0.1.0", "optional": True},
    }
    write_json(repo / "package-lock.json", {"packages": packages})
    hidden = repo / "node_modules/.package-lock.json"
    write_json(hidden, {"packages": {
        "node_modules/vite": {"version": "6.0.0"}, "node_modules/optional": {"version": "0.1.0"},
    }})
    assert doctor.frontend_lock_diff(repo) == ["node_modules/example", "node_modules/vite"]
    assert check(repo, probes, "frontend-lock")["status"] == "warn"
    write_json(hidden, {"packages": {key: packages[key] for key in ("node_modules/vite", "node_modules/example")}})
    assert doctor.frontend_lock_diff(repo) == []
    assert check(repo, probes, "frontend-lock")["status"] == "ok"
    hidden.unlink()
    assert check(repo, probes, "frontend-lock-unverified")["status"] == "warn"


def test_missing_core_and_optional_dependencies(repo, probes):
    probes.module_result["modules"]["sqlalchemy"] = False
    probes.module_result["modules"]["jsonschema"] = False
    result = check(repo, probes, "python-dependencies")
    assert result["status"] == "fail"
    assert "sqlalchemy" in result["detail"]
    assert check(repo, probes, "jsonschema")["status"] == "warn"
    probes.module_result = None
    assert check(repo, probes, "python-dependencies")["status"] == "warn"


def test_database_missing_normal_and_corrupt(repo, probes):
    assert check(repo, probes, "database")["status"] == "info"
    db = repo / "backend/data/测试 # % app.sqlite3"
    db.parent.mkdir()
    env = {"PICKLEBALL_DATABASE_PATH": "data/测试 # % app.sqlite3"}
    with closing(sqlite3.connect(db)) as connection:
        connection.execute("CREATE TABLE demo (id INTEGER)")
    assert check(repo, probes, "database", env=env)["status"] == "ok"
    assert check(repo, probes, "control-database", env=env)["status"] == "info"
    db.write_bytes(b"not a SQLite database - " * 10)
    result = check(repo, probes, "database", env=env)
    assert result["status"] == "fail"
    assert "-wal" in result["hint"] and "-shm" in result["hint"]


def create_wal_database(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        connection.execute("CREATE TABLE demo (id INTEGER)")


@pytest.mark.parametrize("running", [False, True])
def test_wal_check_does_not_create_sidecars(repo, probes, running, monkeypatch):
    db = repo / "backend/data/app.sqlite3"
    create_wal_database(db)
    if running:
        running_services(repo, probes)
    real_connect = sqlite3.connect
    uris = []

    def capture(database, **kwargs):
        uris.append(database)
        return real_connect(database, **kwargs)

    monkeypatch.setattr(doctor.sqlite3, "connect", capture)
    assert {path.name for path in db.parent.iterdir()} == {"app.sqlite3"}
    result = check(repo, probes, "database")
    assert result["status"] == ("info" if running else "ok")
    assert uris == ([] if running else [db.as_uri() + "?mode=ro&immutable=1"])
    assert {path.name for path in db.parent.iterdir()} == {"app.sqlite3"}


def test_active_wal_database_reads_committed_wal(repo, probes, monkeypatch):
    running_services(repo, probes)
    db = repo / "backend/data/app.sqlite3"
    create_wal_database(db)
    real_connect = sqlite3.connect
    uris = []

    def capture(database, **kwargs):
        uris.append(database)
        return real_connect(database, **kwargs)

    with closing(real_connect(db)) as writer:
        writer.execute("CREATE TABLE capture_takes (storage_root TEXT, session_dir TEXT)")
        writer.execute("INSERT INTO capture_takes VALUES ('/Volumes/LiveDisk/takes', NULL)")
        writer.commit()
        monkeypatch.setattr(doctor.sqlite3, "connect", capture)
        result = check(repo, probes, "volume-LiveDisk")
        assert result["status"] == "warn"
        assert "1 条" in result["title"]
    assert uris == [db.as_uri() + "?mode=ro"]


@pytest.mark.parametrize(("mounted", "read_only", "status"), [
    (False, False, "warn"), (True, False, "ok"), (True, True, "warn"),
])
def test_macos_external_volumes(repo, probes, mounted, read_only, status):
    db = repo / "backend/data/app.sqlite3"
    db.parent.mkdir()
    with closing(sqlite3.connect(db)) as connection, connection:
        connection.execute("CREATE TABLE capture_takes (storage_root TEXT, session_dir TEXT)")
        connection.execute("CREATE TABLE media_fragments (file_path TEXT)")
        connection.executemany("INSERT INTO capture_takes VALUES (?, ?)", [
            ("/Volumes/FakeDisk/captures", "/Volumes/FakeDisk/captures/take"),
            (None, "/Volumes/FakeDisk/captures/second"),
            ("/tmp/take", None),
        ])
        connection.execute("INSERT INTO media_fragments VALUES ('/Volumes/FakeDisk/video')")
    disk = Path("/Volumes/FakeDisk")
    if mounted:
        probes.mounts.add(disk)
    if read_only:
        probes.readonly_paths.add(disk)
    result = check(repo, probes, "volume-FakeDisk")
    assert result["status"] == status
    assert "2 条" in result["title"] + result["detail"]
    assert ("只读" in result["title"]) is read_only


def test_external_paths_from_config_and_links(repo, probes):
    path = repo / "backend/data/recordings"
    path.mkdir(parents=True)
    (path / "链接").symlink_to("/Volumes/TestLink/captures")
    env = {"PICKLEBALL_UPLOADS_DIR": "/Volumes/TestSetting/uploads"}
    assert check(repo, probes, "volume-TestLink", env=env)["status"] == "warn"
    assert check(repo, probes, "volume-TestSetting", env=env)["status"] == "warn"


def test_external_table_absent_or_unsupported_os(repo, probes):
    db = repo / "backend/data/app.sqlite3"
    create_wal_database(db)
    assert check(repo, probes, "database")["status"] == "ok"
    with closing(sqlite3.connect(db)) as connection, connection:
        connection.execute("CREATE TABLE capture_takes (session_dir TEXT)")
        connection.execute("INSERT INTO capture_takes VALUES ('/Volumes/TestDisk/foo')")
    assert check(repo, probes, "volume-TestDisk")["status"] == "warn"
    probes.platform = "Linux"
    output = doctor.Doctor(repo, {}, probes, "report").report()
    assert not any(item["id"].startswith("volume-") for item in output["checks"])


def running_services(repo, probes):
    for role, pid in (("backend", 101), ("frontend", 103), ("analysis-worker", 104)):
        put(repo / ".runtime/pids" / f"{role}.pid", str(pid))
    probes.live_pids = {101, 102, 103, 104, 105}
    probes.descendants = {101: {105}, 105: {102}}
    probes.port_pids = {8000: {102}, 5173: {103}}
    probes.http_status = {
        "http://127.0.0.1:8000/health": (200, b'{"status":"ok"}'),
        "http://127.0.0.1:5173/": (200, b""),
        "http://127.0.0.1:5173/__analysis_api/health": (200, b""),
    }


def test_idle_and_running_ports(repo, probes, capsys):
    assert check(repo, probes, "ports")["status"] == "ok"
    running_services(repo, probes)
    report = doctor.Doctor(repo, {}, probes, "report").report()
    assert report["running"] is True
    assert {item["id"] for item in report["checks"] if item["group"] == "端口与运行状态"} == {
        "ports", "backend-health", "frontend-health", "proxy-health", "worker-health",
    }
    file = repo / ".runtime/preflight.env"
    probes.http_requests.clear()
    ret = doctor.main(["--repo-root", str(repo), "--mode", "start", "--decisions-file", str(file)], probes=probes, env={})
    assert ret == 3
    assert "已在运行" in capsys.readouterr().out
    assert not file.exists()
    assert "http://127.0.0.1:5173/__analysis_api/health" in probes.http_requests


@pytest.mark.parametrize("broken", ["worker", "proxy"])
def test_start_with_partly_running_site_does_not_claim_running(repo, probes, capsys, broken):
    running_services(repo, probes)
    if broken == "worker":
        probes.live_pids.discard(104)
    else:
        probes.http_status.pop("http://127.0.0.1:5173/__analysis_api/health")
    file = repo / ".runtime/preflight.env"
    ret = doctor.main(["--repo-root", str(repo), "--mode", "start", "--decisions-file", str(file)], probes=probes, env={})
    output = capsys.readouterr().out
    assert ret == 1
    assert "不完整" in output and "已在运行" not in output
    assert ("分析 Worker 没有在运行" if broken == "worker" else "代理不通") in output
    assert "录制或上传" in output
    assert not file.exists()


def test_volume_used_only_by_media_fragments_has_no_recording_count(repo, probes):
    db = repo / "backend/data/app.sqlite3"
    db.parent.mkdir(parents=True)
    with closing(sqlite3.connect(db)) as connection, connection:
        connection.execute("CREATE TABLE media_fragments (file_path TEXT)")
        connection.execute("INSERT INTO media_fragments VALUES ('/Volumes/ClipDisk/video.mp4')")
    result = check(repo, probes, "volume-ClipDisk")
    assert result["status"] == "warn" and "引用该盘的路径暂时不可用" in result["title"]
    probes.mounts.add(Path("/Volumes/ClipDisk"))
    result = check(repo, probes, "volume-ClipDisk")
    assert result["status"] == "ok" and "条录制" not in result["title"]


def test_unhealthy_own_and_foreign_listener(repo, probes):
    running_services(repo, probes)
    probes.http_status.pop("http://127.0.0.1:5173/")
    result = check(repo, probes, "ports")
    assert result["status"] == "fail" and "没有完全运行" in result["title"]
    probes.port_pids[8000].add(1234)
    probes.names[1234] = "other-server"
    result = check(repo, probes, "port-8000")
    assert result["status"] == "fail"
    assert "pid 1234，other-server" in result["title"]
    assert "PICKLEBALL_BACKEND_PORT=8001" in result["hint"]


def test_report_missing_worker_and_proxy(repo, probes):
    running_services(repo, probes)
    probes.live_pids.discard(104)
    probes.http_status.pop("http://127.0.0.1:5173/__analysis_api/health")
    assert check(repo, probes, "worker-health")["status"] == "fail"
    assert check(repo, probes, "proxy-health")["status"] == "fail"


def test_detector_auto_mode_and_backend_fallback(repo, probes):
    report = doctor.Doctor(repo, {}, probes, "report").report()
    result = next(item for item in report["checks"] if item["id"] == "detector-model")
    assert result["status"] == "warn" and "基础模式" in result["title"]
    assert report["decisions"]["PICKLEBALL_ENABLE_MODEL_INFERENCE"] == "false"

    detector_path = put(repo / "backend/yolo11n.pt")
    report = doctor.Doctor(repo, {}, probes, "report").report()
    assert report["decisions"]["PICKLEBALL_ENABLE_MODEL_INFERENCE"] == "true"
    assert report["decisions"]["PICKLEBALL_DEFAULT_DETECTOR_MODEL"] == str(detector_path)
    root_weight = put(repo / "models/yolo11n.pt")
    report = doctor.Doctor(repo, {"PICKLEBALL_ENABLE_MODEL_INFERENCE": "auto"}, probes, "report").report()
    assert report["decisions"]["PICKLEBALL_DEFAULT_DETECTOR_MODEL"] == str(root_weight)
    probes.module_result["modules"]["torch"] = False
    report = doctor.Doctor(repo, {}, probes, "report").report()
    assert report["decisions"]["PICKLEBALL_ENABLE_MODEL_INFERENCE"] == "false"


def test_explicit_model_settings_and_manifest_mismatch(repo, probes):
    toggles = {
        "PICKLEBALL_ENABLE_MODEL_INFERENCE": "on",
        "PICKLEBALL_COURT_LINE_DEVICE": "mps",
        "PICKLEBALL_RTMPOSE_DEVICE": "cuda:7",
        "PICKLEBALL_MATCH_STATE_SEGMENTATION_ENABLED": "0",
        "PICKLEBALL_MATCH_STATE_SEGMENTATION_DEVICE": "cpu",
    }
    for key, value in toggles.items():
        report = doctor.Doctor(repo, toggles, probes, "report").report()
        assert report["decisions"][key] == value
    assert check(repo, probes, "detector-model", env=toggles)["status"] == "fail"
    path = put(repo / "models/court-line/best.pt", "invalid weight")
    write_json(repo / "models/MODEL_MANIFEST.json", {
        "models": [{"path": "court-line/best.pt", "sha256": "0" * 64}],
    })
    assert path.exists()
    assert "court-line/best.pt" in check(repo, probes, "model-manifest")["title"]
    assert check(repo, probes, "model-manifest")["status"] == "fail"


def test_match_model_checks_verifier_and_devices(repo, probes):
    put(repo / "models/match_state/model_package.json", "{}")
    assert "mps" in check(repo, probes, "match-model")["title"]
    verify_command, options = next(call for call in probes.commands if "--strict" in call[0])
    assert Path(verify_command[0]) == repo / "backend/.venv/bin/python"
    assert Path(verify_command[2]) == repo / "scripts/verify_match_state_model_package.py"
    assert options["timeout"] == 120
    result = check(repo, probes, "match-model", env={"PICKLEBALL_MATCH_STATE_SEGMENTATION_DEVICE": "cuda:0"})
    assert result["status"] == "fail" and "设备" in result["title"]
    probes.verification = (1, '{"errors": ["缺少权重"]}', "")
    assert "缺少权重" in check(repo, probes, "match-model")["detail"]


def test_pose_and_explicit_court_require_files(repo, probes):
    assert check(repo, probes, "pose-model")["status"] == "info"
    env = {"PICKLEBALL_ENABLE_POSE_INFERENCE": "true", "PICKLEBALL_COURT_LINE_MODEL_PATH": "../missing.pt"}
    assert check(repo, probes, "pose-model", env=env)["status"] == "fail"
    assert check(repo, probes, "court-model", env=env)["status"] == "fail"


def test_decisions_round_trip_and_start_fail(repo, probes, capsys):
    file = repo / ".runtime/决策 文件.env"
    value = "中文 空格 '双单双引号\" $VAR `uname` $(touch unexpected)"
    env = {"PICKLEBALL_COURT_LINE_DEVICE": value}
    args = ["--repo-root", str(repo), "--mode", "start", "--decisions-file", str(file)]
    assert doctor.main(args, probes=probes, env=env) == 0
    bash = shutil.which("bash")
    result = subprocess.run(
        [bash, "-c", 'source "$1"; printf "%s" "$PICKLEBALL_COURT_LINE_DEVICE"', "bash", str(file)],
        cwd=repo, check=True, capture_output=True, text=True,
    )
    assert result.stdout == value
    assert not (repo / "unexpected").exists()
    assert "自检通过，可以启动" in capsys.readouterr().out
    file.unlink()
    assert doctor.main(args, probes=probes, env={"PICKLEBALL_ENABLE_MODEL_INFERENCE": "true"}) == 1
    assert not file.exists()
    assert "这次不启动" in capsys.readouterr().out


def test_report_and_json_are_read_only(repo, probes, capsys):
    create_wal_database(repo / "backend/data/app.sqlite3")
    files = {path.relative_to(repo) for path in repo.rglob("*")}
    args = ["--repo-root", str(repo), "--decisions-file", str(repo / "newdir/result.env")]
    assert doctor.main(args, probes=probes, env={}) == 0
    result = capsys.readouterr().out
    assert "瞬境本机自检" in result and "自检完成：" in result
    assert "\x1b[" not in result
    for mode in ("report", "start"):
        assert doctor.main([*args, "--mode", mode, "--json"], probes=probes, env={}) == 0
        data = json.loads(capsys.readouterr().out)
        assert data["schema"] == "pickleball-doctor.v1"
        assert data["mode"] == mode
        assert data["decisions"]["PICKLEBALL_PREFLIGHT_WARNINGS"] == str(data["summary"]["warn"])
    assert {path.relative_to(repo) for path in repo.rglob("*")} == files


def test_no_color_in_terminal_and_argument_errors(repo, probes, monkeypatch, capsys):
    class Terminal(io.StringIO):
        def isatty(self):
            return True

    stream = Terminal()
    with monkeypatch.context() as patch:
        patch.setattr(doctor.sys, "stdout", stream)
        assert doctor.main(["--repo-root", str(repo)], probes=probes, env={"NO_COLOR": ""}) == 0
        assert "\x1b[" not in stream.getvalue()
        assert doctor.main(["--repo-root", str(repo)], probes=probes, env={}) == 0
        assert "\x1b[" in stream.getvalue()
    assert doctor.main(["--mode", "invalid"], probes=probes, env={}) == 2
    assert "参数有误" in capsys.readouterr().err
    assert doctor.main(["--not-an-option", "--json"], probes=probes, env={}) == 2
    assert json.loads(capsys.readouterr().out)["schema"] == "pickleball-doctor.v1"
