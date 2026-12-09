"""Isolated restore workflow for SQLite and PostgreSQL backups."""
import sqlite3
import subprocess
from pathlib import Path
from typing import Any, Dict

from backup.manifest import validate_manifest
from db_backend import parse_database_target
from migration_integrity import collect_integrity_report


def restore_sqlite(backup_path: Path, manifest_path: Path, dest_target: str) -> Dict[str, Any]:
    manifest = validate_manifest(manifest_path, backup_path)
    if manifest["format"] != "sqlite_online":
        raise ValueError("Manifest format is not sqlite_online.")

    dialect, dest_path_str = parse_database_target(dest_target)
    if dialect != "sqlite":
        raise ValueError("restore_sqlite requires a SQLite destination.")
    dest_path = Path(dest_path_str)
    if dest_path.exists():
        raise FileExistsError("Refusing to overwrite existing SQLite database.")
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    src_conn = sqlite3.connect(f"file:{backup_path.as_posix()}?mode=ro", uri=True)
    dst_conn = sqlite3.connect(str(dest_path))
    try:
        src_conn.backup(dst_conn)
        dst_conn.commit()
        chk = dst_conn.execute("PRAGMA integrity_check").fetchone()
        if not chk or chk[0] != "ok":
            raise RuntimeError("Restored SQLite database failed PRAGMA integrity_check.")
    finally:
        dst_conn.close()
        src_conn.close()

    report = collect_integrity_report(dest_target)
    if not report["ok"]:
        raise RuntimeError("Restored SQLite database failed integrity verification.")
    return {"ok": True, "dialect": "sqlite", "manifest": manifest, "integrity_report": report}


def restore_postgres(backup_path: Path, manifest_path: Path, dest_pg_url: str) -> Dict[str, Any]:
    manifest = validate_manifest(manifest_path, backup_path)
    if manifest["format"] != "pg_custom":
        raise ValueError("Manifest format is not pg_custom.")

    dialect, _ = parse_database_target(dest_pg_url)
    if dialect != "postgres":
        raise ValueError("restore_postgres requires a PostgreSQL destination URL.")

    res = subprocess.run(
        ["pg_restore", "--clean", "--if-exists", "--no-owner", "--no-acl", f"--dbname={dest_pg_url}", str(backup_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError("pg_restore failed.")

    report = collect_integrity_report(dest_pg_url)
    if not report["ok"]:
        raise RuntimeError("Restored PostgreSQL database failed integrity verification.")
    return {"ok": True, "dialect": "postgres", "manifest": manifest, "integrity_report": report}
