"""Online SQLite/PostgreSQL backup and retention manager."""
import os
import sqlite3
import subprocess
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from backup.manifest import create_manifest, validate_manifest, write_manifest_atomic
from db_backend import parse_database_target
from migration_integrity import collect_integrity_report


def resolve_safe_backup_path(backup_dir: Path, filename: str) -> Path:
    if not filename or "/" in filename or "\\" in filename or ".." in filename:
        raise ValueError("Invalid backup filename.")
    base = backup_dir.resolve()
    candidate = (base / filename).resolve()
    if candidate.parent != base:
        raise ValueError("Backup path escapes backup directory.")
    if candidate.is_symlink():
        raise ValueError("Symlink backup paths are not allowed.")
    return candidate


def backup_sqlite(source_target: str, backup_dir: Path, backup_id: Optional[str] = None) -> Dict[str, Any]:
    dialect, source_path_str = parse_database_target(source_target)
    if dialect != "sqlite":
        raise ValueError("backup_sqlite requires a SQLite target.")
    source_path = Path(source_path_str)
    if not source_path.exists():
        raise FileNotFoundError("Source SQLite database does not exist.")

    backup_dir.mkdir(parents=True, exist_ok=True)
    bid = backup_id or f"sqlite-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}"
    final_path = resolve_safe_backup_path(backup_dir, f"{bid}.sqlite3")
    manifest_path = resolve_safe_backup_path(backup_dir, f"{bid}.manifest.json")
    tmp_path = final_path.with_suffix(".sqlite3.tmp")

    src_conn = sqlite3.connect(f"file:{source_path.as_posix()}?mode=ro", uri=True)
    dst_conn = sqlite3.connect(str(tmp_path))
    try:
        src_conn.backup(dst_conn)
        dst_conn.commit()
        chk = dst_conn.execute("PRAGMA integrity_check").fetchone()
        if not chk or chk[0] != "ok":
            raise RuntimeError("SQLite backup failed PRAGMA integrity_check.")
    except Exception:
        dst_conn.close()
        src_conn.close()
        if tmp_path.exists():
            tmp_path.unlink()
        raise
    dst_conn.close()
    src_conn.close()

    os.replace(tmp_path, final_path)
    report = collect_integrity_report(f"sqlite:///{final_path.as_posix()}")
    if not report["ok"]:
        final_path.unlink(missing_ok=True)
        raise RuntimeError("SQLite backup failed migration/referential integrity check.")

    manifest = create_manifest(
        backup_id=bid,
        backend="sqlite",
        backup_format="sqlite_online",
        backup_path=final_path,
        applied_migrations=report["applied_migrations"],
        tool_version=f"sqlite3-{sqlite3.sqlite_version}",
    )
    write_manifest_atomic(manifest_path, manifest)
    return {"backup_path": str(final_path), "manifest_path": str(manifest_path), "manifest": manifest}


def backup_postgres(pg_url: str, backup_dir: Path, backup_id: Optional[str] = None) -> Dict[str, Any]:
    dialect, _ = parse_database_target(pg_url)
    if dialect != "postgres":
        raise ValueError("backup_postgres requires a PostgreSQL URL.")

    backup_dir.mkdir(parents=True, exist_ok=True)
    bid = backup_id or f"pg-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}"
    final_path = resolve_safe_backup_path(backup_dir, f"{bid}.dump")
    manifest_path = resolve_safe_backup_path(backup_dir, f"{bid}.manifest.json")
    tmp_path = final_path.with_suffix(".dump.tmp")

    report = collect_integrity_report(pg_url)
    if not report["ok"]:
        raise RuntimeError("Source PostgreSQL database failed pre-backup integrity check.")

    try:
        res = subprocess.run(
            ["pg_dump", "--format=custom", "--no-owner", "--no-acl", f"--file={tmp_path}", pg_url],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0 or not tmp_path.exists() or tmp_path.stat().st_size <= 0:
            raise RuntimeError("pg_dump failed to produce a valid non-empty backup.")
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise

    os.replace(tmp_path, final_path)
    ver = subprocess.run(["pg_dump", "--version"], capture_output=True, text=True, check=False)
    tool_ver = ver.stdout.strip() if ver.returncode == 0 else "pg_dump"
    manifest = create_manifest(
        backup_id=bid,
        backend="postgres",
        backup_format="pg_custom",
        backup_path=final_path,
        applied_migrations=report["applied_migrations"],
        tool_version=tool_ver,
    )
    write_manifest_atomic(manifest_path, manifest)
    return {"backup_path": str(final_path), "manifest_path": str(manifest_path), "manifest": manifest}


def apply_retention(
    backup_dir: Path,
    *,
    max_count: int = 7,
    max_age_days: Optional[int] = None,
    confirm_delete: bool = False,
) -> Dict[str, Any]:
    if not confirm_delete:
        raise PermissionError("Destructive retention cleanup requires confirm_delete=True.")
    if max_count < 1:
        raise ValueError("max_count must be at least 1.")

    base = backup_dir.resolve()
    manifests: List[Path] = sorted(
        (p for p in base.glob("*.manifest.json") if not p.is_symlink() and p.resolve().parent == base),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if len(manifests) <= 1:
        return {"deleted": [], "kept": [m.name for m in manifests]}

    now = datetime.now(timezone.utc)
    deleted: List[str] = []
    kept: List[str] = []
    for idx, m_path in enumerate(manifests):
        ext = ".sqlite3" if (base / m_path.name.replace(".manifest.json", ".sqlite3")).exists() else ".dump"
        b_path = base / m_path.name.replace(".manifest.json", ext)
        too_many = idx >= max_count
        too_old = False
        if max_age_days is not None:
            mtime = datetime.fromtimestamp(m_path.stat().st_mtime, tz=timezone.utc)
            too_old = (now - mtime) > timedelta(days=max_age_days)

        # Never delete the only remaining valid backup
        if (too_many or too_old) and (len(manifests) - len(deleted)) > 1:
            if b_path.exists() and not b_path.is_symlink():
                b_path.unlink()
            m_path.unlink()
            deleted.append(m_path.name)
        else:
            kept.append(m_path.name)

    return {"deleted": deleted, "kept": kept}
