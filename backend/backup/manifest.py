"""Backup manifest creation, atomic writing, and strict SHA-256 verification."""
import hashlib
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

SUPPORTED_FORMATS = ("sqlite_online", "pg_custom")
BACKEND_FORMAT_MAP = {
    "sqlite": "sqlite_online",
    "postgres": "pg_custom",
}
EXPECTED_MIGRATIONS = [1, 2, 3]
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def restrict_file_permissions(path: Path, mode: int = 0o600) -> None:
    if os.name == "posix" and path.exists() and not path.is_symlink():
        os.chmod(path, mode)


def create_manifest(
    *,
    backup_id: str,
    backend: str,
    backup_format: str,
    backup_path: Path,
    applied_migrations: List[int],
    tool_version: str,
    schema_version: int = 1,
) -> Dict[str, Any]:
    return {
        "backup_id": backup_id,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "backend": backend,
        "schema_version": schema_version,
        "applied_migrations": list(applied_migrations),
        "format": backup_format,
        "file_size": backup_path.stat().st_size,
        "sha256": compute_sha256(backup_path),
        "tool_version": tool_version,
        "status": "completed",
    }


def write_manifest_atomic(manifest_path: Path, manifest: Dict[str, Any]) -> None:
    tmp_path = manifest_path.with_suffix(".manifest.tmp")
    tmp_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    restrict_file_permissions(tmp_path, 0o600)
    os.replace(tmp_path, manifest_path)
    restrict_file_permissions(manifest_path, 0o600)


def validate_manifest(manifest_path: Path, backup_path: Path) -> Dict[str, Any]:
    if not manifest_path.exists() or manifest_path.is_symlink():
        raise FileNotFoundError("Backup manifest is missing or invalid.")
    if not backup_path.exists() or backup_path.is_symlink():
        raise FileNotFoundError("Backup file is missing or invalid.")

    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Malformed backup manifest.")

    required = (
        "backup_id",
        "created_at_utc",
        "backend",
        "schema_version",
        "applied_migrations",
        "format",
        "file_size",
        "sha256",
        "tool_version",
        "status",
    )
    for key in required:
        if key not in data:
            raise ValueError(f"Missing manifest field: {key}")

    if not isinstance(data["backup_id"], str) or not data["backup_id"].strip():
        raise ValueError("Invalid backup_id.")
    if not isinstance(data["created_at_utc"], str):
        raise ValueError("Invalid created_at_utc.")
    try:
        dt = datetime.fromisoformat(data["created_at_utc"])
        if dt.tzinfo is None or dt.utcoffset() != timedelta(0):
            raise ValueError("created_at_utc must be UTC (offset +00:00 / Z).")
    except Exception as exc:
        raise ValueError("Invalid created_at_utc timestamp.") from exc

    if data["backend"] not in BACKEND_FORMAT_MAP:
        raise ValueError("Unsupported backend in manifest.")
    if data["format"] not in SUPPORTED_FORMATS:
        raise ValueError(f"Unsupported backup format: {data['format']}")
    if BACKEND_FORMAT_MAP[data["backend"]] != data["format"]:
        raise ValueError("Manifest backend and format do not match.")

    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise ValueError("Unsupported schema_version in manifest.")

    migs = data["applied_migrations"]
    if (
        not isinstance(migs, list)
        or len(migs) != len(EXPECTED_MIGRATIONS)
        or not all(type(m) is int for m in migs)
        or migs != EXPECTED_MIGRATIONS
    ):
        raise ValueError("Invalid applied_migrations in manifest.")

    if type(data["file_size"]) is not int or data["file_size"] <= 0:
        raise ValueError("Invalid file_size in manifest.")

    if not isinstance(data["sha256"], str) or not _SHA256_RE.match(data["sha256"]):
        raise ValueError("Invalid sha256 in manifest.")

    if not isinstance(data["tool_version"], str) or not data["tool_version"].strip():
        raise ValueError("Invalid tool_version in manifest.")

    if data["status"] != "completed":
        raise ValueError("Backup manifest is not marked completed.")

    actual_size = backup_path.stat().st_size
    if actual_size <= 0 or actual_size != data["file_size"]:
        raise ValueError("Backup file size mismatch.")
    actual_sha = compute_sha256(backup_path)
    if actual_sha.lower() != data["sha256"].lower():
        raise ValueError("Backup SHA-256 checksum mismatch.")
    return data
