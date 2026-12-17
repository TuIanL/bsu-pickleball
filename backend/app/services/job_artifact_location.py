"""Freeze and re-open Job namespaces, independently of node manifests."""
from __future__ import annotations

import ctypes
import json
import os
import plistlib
import re
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from functools import lru_cache
from pathlib import Path, PureWindowsPath
from threading import Lock

from app.analysis_runtime.hashing import AnalysisRuntimeError, digest
from app.services.analysis_job_record import TrustedArtifactLocation, decode_record


class LocationUnavailable(AnalysisRuntimeError):
    def __init__(self):
        super().__init__("location_unavailable", "分析产物位置不可用，请检查原存储卷")


_volumes = {}
_volume_lock = Lock()
_jobs = {}
_job_lock = Lock()


def _windows_volume_query(function: str, value: str) -> str:
    from ctypes import wintypes

    query = getattr(ctypes.WinDLL("kernel32", use_last_error=True), function)
    query.argtypes = (wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD)
    query.restype = wintypes.BOOL
    buffer = ctypes.create_unicode_buffer(32768)
    if not query(value, buffer, len(buffer)) or not buffer.value:
        raise LocationUnavailable()
    return buffer.value


def _windows_guid(mount: str) -> str:
    name = _windows_volume_query("GetVolumeNameForVolumeMountPointW", mount)
    if not re.fullmatch(r"\\\\\?\\Volume\{[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\}\\", name, re.I):
        raise LocationUnavailable()
    return "guid:" + name


def _mac_uuid(mount: Path, device: int) -> str:
    info = plistlib.loads(subprocess.check_output(
        ["/usr/sbin/diskutil", "info", "-plist", str(mount)], timeout=30,
        stderr=subprocess.DEVNULL))
    if (info.get("MountPoint") == str(mount) and info.get("VolumeUUID")
            and mount.is_mount() and mount.stat().st_dev == device):
        return "uuid:" + info["VolumeUUID"]
    raise LocationUnavailable()


def _cached_identity(mount, device, query):
    with _volume_lock:
        key = (mount, device)
        cached = _volumes.get(key)
        if cached and time.monotonic() < cached[0]:
            return cached[1]
        for old in list(_volumes):
            if old[0] == mount:
                del _volumes[old]
        identity = query()
        _volumes[key] = time.monotonic() + 60, identity
        return identity


def volume_identity(root: Path) -> str:
    try:
        if sys.platform == "win32":
            mount = _windows_volume_query("GetVolumePathNameW", str(root))
            return _cached_identity(mount, None, lambda: _windows_guid(mount))
        mount = next(p for p in (root, *root.parents) if p.is_mount())
        if root.is_relative_to("/Volumes") and not mount.is_relative_to("/Volumes"):
            raise LocationUnavailable()
        device = mount.stat().st_dev
        if mount == Path("/") or (sys.platform == "darwin" and mount == Path("/System/Volumes/Data")):
            return "system"
        if sys.platform == "darwin":
            return _cached_identity(mount, device, lambda: _mac_uuid(mount, device))
    except Exception as exc:
        raise LocationUnavailable() from exc
    raise LocationUnavailable()


def invalidate_job(job_id):
    with _job_lock:
        for key in list(_jobs):
            if key[1] == job_id:
                del _jobs[key]


def _stamp(path):
    try:
        stat = path.stat()
    except FileNotFoundError:
        return None
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def _revision(path):
    return _stamp(path), _stamp(Path(str(path) + "-wal"))


def _take_path(settings, source):
    db_path = settings.resolve_path(settings.database_path)
    return _registered_root(db_path, source, _revision(db_path))


@lru_cache(maxsize=512)
def _registered_root(db_path, source, revision):
    with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as db:
        row = db.execute(
            "SELECT session_dir,storage_root FROM capture_takes WHERE id=? "
            "AND source_session_type=? AND source_session_id=?",
            (source.captureTakeId, source.sessionType, source.sessionId),
        ).fetchone()
    if row is None:
        raise LocationUnavailable()
    return row


def safe_windows_component(value: str) -> bool:
    if sys.platform != "win32":
        return True
    return (not any(char in value for char in '<>:"/\\|?*') and not value.endswith((" ", "."))
            and not PureWindowsPath(value).is_reserved())


def _namespace(storage, job_id, source, registration=None, frozen=None):
    from app.services.recording_source_service import read_session

    if (not job_id or job_id in (".", "..") or Path(job_id).name != job_id
            or "\\" in job_id or not safe_windows_component(job_id)):
        raise LocationUnavailable()
    take_key = f"take:{source.captureTakeId}"
    session_key = f"session:{source.sessionType}:{source.sessionId}"
    selected = frozen.storageId if frozen else None
    directory = allowed = None
    if source.captureTakeId and selected in (None, take_key):
        directory, allowed = ((registration.take_dir, registration.storage_root) if registration
                              else _take_path(storage.settings, source))
        if directory:
            selected = take_key
        elif selected:
            raise LocationUnavailable()
    if source.sessionId and selected in (None, session_key):
        if registration:
            data = registration.session
        else:
            current = read_session(source.sessionId)
            if not current or current[0] != source.sessionType:
                raise LocationUnavailable()
            data = current[1]
        directory = data.get("session_dir") or data.get("output_dir")
        allowed = data.get("storage_root")
        if directory:
            selected = session_key
        elif selected:
            raise LocationUnavailable()
    if directory:
        root = Path(directory)
        key = "analysis/" + job_id
    elif selected in (None, "outputs"):
        selected, root, key, allowed = "outputs", storage.outputs_dir, job_id, None
    else:
        raise LocationUnavailable()
    if (not root.is_absolute() or ".." in root.parts or root.is_symlink()
            or not root.is_dir() or not os.access(root, os.R_OK | os.X_OK)):
        raise LocationUnavailable()
    root = root.resolve(strict=True)
    if allowed and (not Path(allowed).is_absolute() or not root.is_relative_to(Path(allowed).resolve(strict=True))):
        raise LocationUnavailable()
    if registration and (registration.session_id != source.sessionId or registration.session_type != source.sessionType
                         or registration.take_id != source.captureTakeId):
        raise LocationUnavailable()
    path = storage._safe_join(root, key)
    if path != root / key or (path.exists() and not path.is_dir()) or (path.parent.exists() and not path.parent.is_dir()):
        raise LocationUnavailable()
    location = TrustedArtifactLocation(
        storageId=selected, jobId=job_id, relativeKey=key, sourceFingerprint=source.fingerprint,
        rootDigest=digest([selected, str(root), allowed]), volumeId=volume_identity(root),
    )
    if frozen and location != frozen:
        raise LocationUnavailable()
    return location, path


def namespace(*args, **kwargs):
    try:
        return _namespace(*args, **kwargs)
    except Exception as exc:
        raise LocationUnavailable() from exc


def persisted_root(storage, job_id):
    """Use a read-only connection, never instantiate JobStore (DDL/import) on reads."""
    settings = storage.settings
    configured = getattr(settings, "analysis_control_database_path", None)
    control = settings.resolve_path(configured) if configured else storage.outputs_dir.parent / "analysis_control.sqlite3"
    try:
        key = (control, job_id)
        revision = _revision(control)
        with _job_lock:
            cached = _jobs.get(key)
            if cached and cached[0] == revision:
                job = cached[1]
            else:
                job = _read_location(storage, control, job_id)
                if job is None:
                    return None
                if revision[0] and revision == _revision(control):
                    if len(_jobs) >= 512:
                        _jobs.pop(next(iter(_jobs)))
                    _jobs[key] = revision, job
        return namespace(storage, job_id, job.recordingSourceSnapshot, frozen=job.trustedArtifactLocation)[1]
    except Exception as exc:
        raise LocationUnavailable() from exc



def _read_location(storage, control, job_id):
    if not control.is_file():
        if storage.job_json_path(job_id).is_file():
            payload = storage.read_json(storage.job_json_path(job_id))
        else:
            return None
    else:
        with closing(sqlite3.connect(control.as_uri() + "?mode=ro", uri=True)) as db:
            row = db.execute("SELECT payload_json FROM analysis_jobs WHERE job_id=?", (job_id,)).fetchone()
        if not row:
            return None
        payload = json.loads(row[0])
    if not any(payload.get(k) is not None for k in ("recordingSourceSnapshot", "trustedArtifactLocation", "invalidLineage")):
        return None
    job = decode_record(payload)
    if (job.invalidLineage or job.id != job_id or not job.trustedArtifactLocation
            or not job.recordingSourceSnapshot):
        raise LocationUnavailable()
    return job
