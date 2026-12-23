"""Preview completed dual-camera jobs without starting the backend or its database services."""

import argparse
from contextlib import closing
from copy import deepcopy
from datetime import UTC, datetime
import json
from pathlib import Path
import re
import sqlite3
import sys
from tempfile import NamedTemporaryFile

if __name__ == "__main__":
    sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import read_settings  # noqa: E402
from app.services.stroke_labels import KEY, classify, video_paths  # noqa: E402


def locate(job, settings):
    if not re.fullmatch(r"job-[\w-]+", job):
        raise ValueError("Invalid job ID")
    db = settings.analysis_control_database_path or settings.database_path.with_name("analysis_control.sqlite3")
    # Immutable reads never create SQLite sidecars. Refuse a potentially stale snapshot.
    wal = Path(f"{db}-wal")
    if wal.exists() and wal.stat().st_size:
        raise RuntimeError("Control database has pending WAL data. Use a checkpointed snapshot.")
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
        row = conn.execute("SELECT payload_json FROM analysis_jobs WHERE job_id=?", (job,)).fetchone()
    if not row:
        raise ValueError("Unknown job")
    payload = json.loads(row[0])
    inputs = payload.get("jointViewInputs") or []
    if payload["status"] != "completed" or len(inputs) < 2:
        raise ValueError("Expected a completed multiview job")
    paths = video_paths(inputs, settings.resolved_uploads_dir)
    roots = {settings.resolved_outputs_dir / job}
    roots.update(Path(path).parent / "analysis" / job for path in paths.values())
    found = [root for root in roots if (root / "shot_rally_events.json").is_file()]
    if len(found) != 1:
        raise ValueError("Expected exactly one matching job directory")
    return found[0], paths


def protected(data):
    copy = deepcopy(data)
    for item in [copy, *copy["shots"]]:
        provenance = item.get("provenance", {})
        provenance.pop(KEY, None)
        if not provenance:
            item.pop("provenance", None)
    for shot in copy["shots"]:
        shot.pop("stroke_type", None)
    return json.dumps(copy, sort_keys=True)


def run(job, settings, *, output=None, write=False):
    root, paths = locate(job, settings)
    path = root / "shot_rally_events.json"
    original = path.read_bytes()
    events = json.loads(original)
    overlay = json.loads((root / "fused_player_overlay.json").read_bytes())
    if events["job_id"] != job or overlay["job_id"] != job:
        raise ValueError("Job ID mismatch")
    result = classify(events, overlay, paths, settings)
    summary = result["provenance"][KEY]
    print(summary)
    for shot in result["shots"]:
        info = shot.get("provenance", {}).get(KEY)
        label = (
            "serve"
            if shot.get("stage") == "serve" and shot.get("ownership_status") == "confirmed"
            else shot.get("stroke_type")
        )
        print(shot["contact_ms"], shot.get("hitter_player_id"), label, info or "skipped")
    if output:
        with Path(output).open("x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
    elif write:
        if summary.get("reason") or protected(json.loads(original)) != protected(result):
            raise ValueError("Classification skipped or protected fields changed")
        encoded = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
        if path.read_bytes() != original:
            raise RuntimeError("Source changed during classification")
        backup = root / datetime.now(UTC).strftime("shot_rally_events.%Y%m%dT%H%M%S%fZ.bak")
        with backup.open("xb") as stream:
            stream.write(original)
        with NamedTemporaryFile(dir=root, mode="w", encoding="utf-8", delete=False) as stream:
            stream.write(encoded)
        Path(stream.name).replace(path)
        print("Backup", backup)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--output", type=Path)
    mode.add_argument("--write", action="store_true")
    run(**vars(parser.parse_args()), settings=read_settings())
