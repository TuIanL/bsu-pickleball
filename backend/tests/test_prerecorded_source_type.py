"""PB-034：CaptureTake 来源类型 ``prerecorded`` 不需要 DDL 即可存取。"""

from __future__ import annotations

from uuid import uuid4

import sqlalchemy as sa

from app.database import get_session_factory, init_db
from app.models.capture_take import CaptureTake, SourceSessionType
from app.schemas.field_session import FieldSessionCreate
from app.services.capture_take_service import create_capture_take, get_capture_take_by_source
from app.services.field_session_service import create_field_session


def _new_field_session(db):
    return create_field_session(
        db,
        FieldSessionCreate(title="import", capture_mode="match", match_format="doubles", camera_setup="dual"),
    )


def test_prerecorded_value_fits_existing_column_without_check_constraint():
    init_db()
    db = get_session_factory()()
    try:
        bind = db.get_bind()
        columns = {column["name"]: column for column in sa.inspect(bind).get_columns("capture_takes")}
        length = getattr(columns["source_session_type"]["type"], "length", None)
        assert length is None or len("prerecorded") <= length
        checks = sa.inspect(bind).get_check_constraints("capture_takes")
        assert not any("source_session_type" in str(item.get("sqltext", "")) for item in checks)
    finally:
        db.close()


def test_prerecorded_take_round_trip_and_lookup_by_source():
    init_db()
    db = get_session_factory()()
    try:
        fs = _new_field_session(db)
        import_key = uuid4().hex + uuid4().hex
        take = create_capture_take(
            db,
            field_session_id=fs.id,
            capture_mode="dual",
            source_session_type="prerecorded",
            source_session_id=import_key,
        )
        db.commit()
        take_id = take.id
    finally:
        db.close()

    db = get_session_factory()()
    try:
        reloaded = db.query(CaptureTake).filter(CaptureTake.id == take_id).one()
        assert reloaded.source_session_type is SourceSessionType.prerecorded
        assert reloaded.source_session_type.value == "prerecorded"
        found = get_capture_take_by_source(db, "prerecorded", import_key)
        assert found is not None and found.id == take_id
        assert get_capture_take_by_source(db, "sync_recording", import_key) is None
    finally:
        db.close()


def test_prerecorded_source_is_unique_per_import_key():
    init_db()
    db = get_session_factory()()
    try:
        fs = _new_field_session(db)
        import_key = uuid4().hex + uuid4().hex
        create_capture_take(
            db, field_session_id=fs.id, capture_mode="dual", source_session_type="prerecorded", source_session_id=import_key
        )
        db.commit()
        duplicate_raised = False
        try:
            create_capture_take(
                db,
                field_session_id=fs.id,
                capture_mode="dual",
                source_session_type="prerecorded",
                source_session_id=import_key,
            )
            db.commit()
        except sa.exc.IntegrityError:
            duplicate_raised = True
            db.rollback()
        assert duplicate_raised
    finally:
        db.close()
