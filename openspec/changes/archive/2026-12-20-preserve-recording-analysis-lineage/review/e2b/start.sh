#!/bin/bash
set -euo pipefail
umask 077
[[ $# -eq 1 || ( $# -eq 2 && $2 == --worker ) ]] || { echo "usage: bash start.sh T [--worker]" >&2; exit 2; }
here=$(cd "$(dirname "$0")" && pwd -P)
# 后端 Python：优先用 E2B_PYTHON；否则依次找本仓库和上两级主仓库（worktree 放在 主仓库/.runtime/ 下）的 venv
repo=$(cd "$here/../../../../.." && pwd -P)
python=${E2B_PYTHON:-}
if [[ -z "$python" ]]; then
  for candidate in "$repo/backend/.venv/bin/python" "$repo/../../backend/.venv/bin/python"; do
    if [[ -x "$candidate" ]]; then python=$candidate; break; fi
  done
fi
[[ -n "$python" ]] || { echo "set E2B_PYTHON to the backend Python" >&2; exit 2; }
T=$(cd "$1" && pwd -P)
shift
cd "$here"
exec "$python" -B - "$T" "$@" <<'PY'
import contextlib
import hashlib
import http.client
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
from fixtures import configure, REPO

root = Path(sys.argv[1]).resolve(strict=True)
runtime = root / "runtime"
if (runtime / "fixture-root").read_text() != str(root) or runtime.is_symlink():
    raise SystemExit("Use the root printed by fixtures.py")
if any(p.is_symlink() for p in root.rglob("*")) or not (root / "data/analysis_control.sqlite3").is_file():
    raise SystemExit("Unsafe or incomplete fixture")
configure(root, "--worker" in sys.argv)
os.environ.pop("PYTHONPATH", None)
os.environ["VITE_ANALYSIS_API_URL"] = "/__analysis_api"
# Choose only high ports, reserving both until just before exec. Strict binds, no retries on other ports.
with contextlib.ExitStack() as stack:
    ports = []
    for _ in range(100):
        port = 30000 + secrets.randbelow(30000)
        if port in {8000, 5173, 8100, 5273, 8200, 5373}:
            continue
        probe = stack.enter_context(socket.socket())
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            continue
        ports.append(port)
        if len(ports) == 2:
            break
    backend, frontend = ports
os.environ["PICKLEBALL_API_PROXY_TARGET"] = f"http://127.0.0.1:{backend}"
env = runtime / "e2b.env"
processes = []

def launch(name, args, cwd, port, stream):
    with (runtime / (name + ".log")).open("ab") as log:
        process = subprocess.Popen([*args, "--host", "127.0.0.1", "--port", str(port)],
            cwd=cwd, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    processes.append(process)
    for key, value in [("PID", process.pid), ("PORT", port)]:
        print(f"{name}_{key}={value}", file=stream, flush=True)

with env.open("x") as stream:
    try:
        launch("BACKEND", [sys.executable, "-m", "uvicorn", "app.main:app", "--app-dir", str(REPO / "backend")],
               root, backend, stream)
        launch("VITE", ["node", str(REPO / "node_modules/vite/bin/vite.js"), "--strictPort"], REPO, frontend, stream)
        for _ in range(90):
            if any(p.poll() is not None for p in processes):
                raise RuntimeError("Startup failed, inspect runtime/*.log")
            conn = http.client.HTTPConnection("127.0.0.1", frontend, timeout=2)
            try:
                conn.request("GET", "/__analysis_api/api/analysis/jobs/job-conflict")
                response = conn.getresponse()
                if response.status == 200 and b"job-conflict" in response.read():
                    break
            except (OSError, http.client.HTTPException):
                pass
            finally:
                conn.close()
            time.sleep(1)
        else:
            raise RuntimeError("Proxy readiness timeout")
        for name, process in zip(("BACKEND", "VITE"), processes):
            if process.poll() is not None:
                raise RuntimeError("Child exited before readiness")
            # 固定 C 区域设置：Python 会把子进程的 LC_CTYPE 强制成 UTF-8，而 stop.sh 在 shell 里运行，
            # 两边 ps 对中文路径的输出不同，哈希就对不上。两边都用 LC_ALL=C 才能比对。
            identity = subprocess.check_output(["ps", "-ww", "-p", str(process.pid), "-o", "lstart=,command="],
                                               env={**os.environ, "LC_ALL": "C"})
            print(f"{name}_IDENTITY={hashlib.sha256(identity).hexdigest()}", file=stream)
        print(f"BASE=http://127.0.0.1:{frontend}", file=stream)
        print(f"BASE=http://127.0.0.1:{frontend}")
    except BaseException:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
        for process in processes:
            process.wait(timeout=20)
        env.rename(runtime / f"failed-{time.time_ns()}.env")
        raise
PY
