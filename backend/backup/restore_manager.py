"""Isolated restore workflow for SQLite and PostgreSQL backups."""
import sqlite3
import subprocess
from pathlib import Path
from typing import Any, Dict

from backup.manifest import restrict_file_permissions, validate_manifest
from backup.pg_utils import pg_subprocess_env
from db_backend import open_connection, parse_database_target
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
    restrict_file_permissions(dest_path, 0o600)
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

    # Fail closed if the target database contains any user schemas, relations,
    # functions/procedures, custom types, or non-default extensions.
    # Uses regex !~ '^pg_' instead of LIKE 'pg_%' so 'pgfoo' is not treated as a system schema.
    conn = open_connection(dest_pg_url)
    try:
        schema_row = conn.execute(
            "SELECT COUNT(*) AS c FROM pg_namespace "
            "WHERE nspname !~ '^pg_' AND nspname NOT IN ('information_schema', 'public')"
        ).fetchone()
        obj_row = conn.execute(
            "SELECT COUNT(*) AS c FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'"
        ).fetchone()
        proc_row = conn.execute(
            "SELECT COUNT(*) AS c FROM pg_proc p "
            "JOIN pg_namespace n ON n.oid = p.pronamespace "
            "WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'"
        ).fetchone()
        type_row = conn.execute(
            "SELECT COUNT(*) AS c FROM pg_type t "
            "JOIN pg_namespace n ON n.oid = t.typnamespace "
            "WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema' "
            "AND t.typtype IN ('c', 'e', 'd', 'r')"
        ).fetchone()
        ext_row = conn.execute(
            "SELECT COUNT(*) AS c FROM pg_extension WHERE extname <> 'plpgsql'"
        ).fetchone()
        if (
            int(schema_row["c"]) > 0
            or int(obj_row["c"]) > 0
            or int(proc_row["c"]) > 0
            or int(type_row["c"]) > 0
            or int(ext_row["c"]) > 0
        ):
            raise RuntimeError("Refusing to restore into non-empty PostgreSQL database.")
    finally:
        conn.close()

    with pg_subprocess_env(dest_pg_url) as (env, conn_args):
        try:
            res = subprocess.run(
                ["pg_restore", "--no-owner", "--no-acl", *conn_args, str(backup_path)],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
        except FileNotFoundError as exc:
            raise RuntimeError("pg_restore executable not found in PATH.") from exc
    if res.returncode not in (0, 1):
        err_snippet = (res.stderr or "").strip()[:300]
        raise RuntimeError(f"pg_restore failed (rc={res.returncode}): {err_snippet}")

    report = collect_integrity_report(dest_pg_url)
    if not report["ok"]:
        raise RuntimeError("Restored PostgreSQL database failed integrity verification.")
    return {"ok": True, "dialect": "postgres", "manifest": manifest, "integrity_report": report}
