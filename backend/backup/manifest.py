"""Backup manifest creation, atomic writing, and SHA-256 verification."""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

SUPPORTED_FORMATS = ("sqlite_online", "pg_custom")


def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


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
    os.replace(tmp_path, manifest_path)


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
        "applied_migrations",
        "format",
        "file_size",
        "sha256",
        "status",
    )
    for key in required:
        if key not in data:
            raise ValueError(f"Missing manifest field: {key}")
    if data["status"] != "completed":
        raise ValueError("Backup manifest is not marked completed.")
    if data["format"] not in SUPPORTED_FORMATS:
        raise ValueError(f"Unsupported backup format: {data['format']}")
    actual_size = backup_path.stat().st_size
    if actual_size <= 0 or actual_size != data["file_size"]:
        raise ValueError("Backup file size mismatch.")
    actual_sha = compute_sha256(backup_path)
    if actual_sha != data["sha256"]:
        raise ValueError("Backup SHA-256 checksum mismatch.")
    return data
