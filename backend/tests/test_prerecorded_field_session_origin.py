"""PB-034：导入场次的派生来源与删除保护；普通采集场次行为不变。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import app.camera.session_service as recording_service_module
from app.camera.camera_registry import CAMERAS
from app.camera.session_service import SESSIONS
from app.core import config
from app.database import Base, get_engine, get_session_factory, init_db, reset_database_state
from app.main import app
from app.models.capture_take import CaptureTake


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PICKLEBALL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("PICKLEBALL_DATABASE_PATH", str(tmp_path / "data" / "test.sqlite3"))
    monkeypatch.setenv("PICKLEBALL_CAMERAS_DIR", str(tmp_path / "data" / "cameras"))
    config.get_settings.cache_clear()
    reset_database_state()
    init_db()
    CAMERAS.clear()
    SESSIONS.clear()
    monkeypatch.setattr(recording_service_module, "_ACTIVE_CAMERA", None)
    monkeypatch.setattr(recording_service_module, "_ACTIVE_SESSION_ID", None)

    yield TestClient(app, raise_server_exceptions=False)

    Base.metadata.drop_all(bind=get_engine())
    reset_database_state()
    config.get_settings.cache_clear()
    CAMERAS.clear()
    SESSIONS.clear()


def _create_field_session(client: TestClient, title: str) -> dict:
    response = client.post(
        "/api/field-sessions",
        json={"title": title, "capture_mode": "match", "match_format": "doubles", "camera_setup": "dual"},
    )
    assert response.status_code == 201
    return response.json()


def _add_take(field_session_id: str, source_type: str, source_id: str) -> str:
    from app.services.capture_take_service import create_capture_take

    db = get_session_factory()()
    try:
        take = create_capture_take(
            db,
            field_session_id=field_session_id,
            capture_mode="dual",
            source_session_type=source_type,
            source_session_id=source_id,
        )
        db.commit()
        return take.id
    finally:
        db.close()


def _origins(client: TestClient) -> dict[str, str]:
    response = client.get("/api/field-sessions")
    assert response.status_code == 200
    return {item["id"]: item["origin"] for item in response.json()}


def test_origin_is_derived_from_take_sources(client):
    empty = _create_field_session(client, "新建采集任务")
    capture = _create_field_session(client, "同步录制")
    imported = _create_field_session(client, "导入")
    mixed = _create_field_session(client, "混合")
    _add_take(capture["id"], "sync_recording", "sync-1")
    _add_take(imported["id"], "prerecorded", "k" * 64)
    _add_take(mixed["id"], "sync_recording", "sync-2")
    _add_take(mixed["id"], "prerecorded", "m" * 64)

    assert empty["origin"] == "capture"
    origins = _origins(client)
    assert origins[empty["id"]] == "capture"
    assert origins[capture["id"]] == "capture"
    assert origins[imported["id"]] == "prerecorded_import"
    assert origins[mixed["id"]] == "capture"

    detail = client.get(f"/api/field-sessions/{imported['id']}")
    assert detail.status_code == 200
    assert detail.json()["origin"] == "prerecorded_import"
    patched = client.patch(f"/api/field-sessions/{imported['id']}", json={"notes": "备注"})
    assert patched.status_code == 200
    assert patched.json()["origin"] == "prerecorded_import"


def test_delete_field_session_with_imported_take_is_blocked(client):
    imported = _create_field_session(client, "导入")
    take_id = _add_take(imported["id"], "prerecorded", "d" * 64)

    response = client.delete(f"/api/field-sessions/{imported['id']}")

    assert response.status_code == 409
    assert "导入" in response.json()["detail"]
    assert client.get(f"/api/field-sessions/{imported['id']}").status_code == 200
    db = get_session_factory()()
    try:
        assert db.query(CaptureTake).filter(CaptureTake.id == take_id).first() is not None
    finally:
        db.close()


def test_delete_empty_capture_field_session_still_works(client):
    empty = _create_field_session(client, "空任务")

    response = client.delete(f"/api/field-sessions/{empty['id']}")

    assert response.status_code == 200
    assert response.json()["status"] == "deleted"
    assert client.get(f"/api/field-sessions/{empty['id']}").status_code == 404
