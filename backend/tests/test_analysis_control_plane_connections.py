"""控制面的每次操作都必须关闭自己的 SQLite 连接。

`with sqlite3.connect(...)` 只提交或回滚、不关闭连接；Python 3.11 的连接对象带引用环，
要等循环 GC 才释放文件句柄。分析 Worker 持续轮询队列，未关闭的连接会把从终端启动时
只有 256 的句柄上限耗尽，随后报 `unable to open database file` 并退出。
"""

from __future__ import annotations

import sqlite3

import pytest

from app.services.analysis_control_plane import AnalysisControlPlane


@pytest.fixture
def opened(monkeypatch):
    connections: list[sqlite3.Connection] = []
    real_connect = sqlite3.connect

    def connect(*args, **kwargs):
        connection = real_connect(*args, **kwargs)
        connections.append(connection)
        return connection

    monkeypatch.setattr(sqlite3, "connect", connect)
    return connections


def _job(job_id: str, **extra) -> dict:
    stamp = "2026-12-13T00:00:00+00:00"
    return {"id": job_id, "canonicalStatus": "queued", "createdAt": stamp, "queuedAt": stamp, **extra}


def _assert_all_closed(connections: list[sqlite3.Connection]) -> None:
    assert connections
    for connection in connections:
        with pytest.raises(sqlite3.ProgrammingError):
            connection.execute("SELECT 1")


def test_every_operation_closes_its_connection(opened, tmp_path):
    plane = AnalysisControlPlane(tmp_path / "analysis_control.sqlite3")
    plane.upsert(_job("job-a"))
    assert plane.insert_if_missing(_job("job-b"))
    assert not plane.insert_if_missing(_job("job-b"))
    assert plane.get("job-a")["id"] == "job-a"
    assert plane.get_cancel_state("job-a") == ("queued", None)
    assert {payload["id"] for payload in plane.list()} == {"job-a", "job-b"}
    assert plane.mutate("job-a", lambda payload: {**payload, "priority": 5})["priority"] == 5
    assert plane.mutate("job-missing", lambda payload: payload) is None
    claimed = plane.mutate_next(lambda payload: True, lambda payload: {**payload, "canonicalStatus": "running"})
    assert claimed is not None and claimed["canonicalStatus"] == "running"
    assert plane.mutate_next(lambda payload: False, lambda payload: payload) is None
    assert not plane.legacy_import_complete()
    assert plane.import_legacy([_job("job-c")]) == 1
    assert plane.delete("job-b")

    _assert_all_closed(opened)


def test_failed_mutation_rolls_back_and_still_closes(opened, tmp_path):
    plane = AnalysisControlPlane(tmp_path / "analysis_control.sqlite3")
    plane.upsert(_job("job-a"))

    def fail(payload):
        raise RuntimeError("mutator failed")

    with pytest.raises(RuntimeError, match="mutator failed"):
        plane.mutate("job-a", fail)
    with pytest.raises(RuntimeError, match="mutator failed"):
        plane.mutate_next(lambda payload: True, fail)

    _assert_all_closed(opened)
    # 写事务已回滚，锁也已释放：下一次写入立即成功，原任务保持不变。
    assert plane.get("job-a")["canonicalStatus"] == "queued"
    plane.upsert(_job("job-a", priority=3))
    assert plane.get("job-a")["priority"] == 3
