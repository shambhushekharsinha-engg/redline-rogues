"""Isolated restore workflow for SQLite and PostgreSQL backups."""
import hashlib
import hmac
import os
import socket
import sqlite3
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlparse

from backup.manifest import restrict_file_permissions, validate_manifest
from backup.pg_utils import pg_subprocess_env
from db_backend import open_connection, parse_database_target
from migration_integrity import collect_integrity_report


class RestoreRecoveryRequiredError(RuntimeError):
    """Raised when ACL recovery cannot be verified; destination must remain isolated."""

    def __init__(
        self,
        message: str,
        *,
        database_name: str,
        primary_error: Optional[BaseException] = None,
        cleanup_error: Optional[BaseException] = None,
    ) -> None:
        super().__init__(message)
        self.database_name = database_name
        self.primary_error = primary_error
        self.cleanup_error = cleanup_error
        self.recovery_required = True


def _get_nonce_store_path() -> Path:
    explicit = os.getenv("RESTORE_AUTH_DB", "").strip()
    if explicit:
        return Path(explicit)
    data_dir = Path(os.getenv("DATA_DIR", str(Path(__file__).resolve().parent.parent)))
    return data_dir / ".restore_auth_nonces.db"


def _consume_nonce_durably(nonce: str, backup_id: str, exp_unix: int) -> None:
    store_path = _get_nonce_store_path()
    conn = None
    fd = None
    try:
        for anc in store_path.parents:
            if anc.exists() and anc.is_symlink():
                raise RuntimeError("Restore authorization store ancestor directory cannot be a symlink.")
        store_path.parent.mkdir(parents=True, exist_ok=True)
        if store_path.exists() and store_path.is_symlink():
            raise RuntimeError("Restore authorization store cannot be a symlink.")
        connect_target = str(store_path)
        if os.name == "posix" and hasattr(os, "O_NOFOLLOW"):
            fd = os.open(str(store_path), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            proc_fd = Path(f"/proc/self/fd/{fd}")
            if proc_fd.exists():
                connect_target = str(proc_fd)
        conn = sqlite3.connect(connect_target, timeout=10.0, isolation_level=None)
        restrict_file_permissions(store_path, 0o600)
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS consumed_restore_nonces ("
            "nonce TEXT PRIMARY KEY, backup_id TEXT NOT NULL, exp_unix INTEGER NOT NULL, consumed_at TEXT NOT NULL)"
        )
        conn.execute("DELETE FROM consumed_restore_nonces WHERE exp_unix < ?", (int(time.time()),))
        conn.execute(
            "INSERT INTO consumed_restore_nonces(nonce, backup_id, exp_unix, consumed_at) VALUES (?, ?, ?, ?)",
            (nonce, backup_id, exp_unix, datetime.now(timezone.utc).isoformat()),
        )
        conn.execute("COMMIT")
    except sqlite3.IntegrityError as exc:
        if conn is not None:
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
        raise RuntimeError("Restore authorization_token has already been consumed (replay rejected).") from exc
    except Exception as exc:
        if conn is not None:
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
        raise RuntimeError("Restore authorization store unavailable.") from exc
    finally:
        if conn is not None:
            conn.close()
        if fd is not None:
            os.close(fd)


def _canonical_pg_identity(pg_url: str) -> Tuple[str, int, str]:
    parsed = urlparse(pg_url)
    qs = parse_qs(parsed.query)
    for k in ("host", "port", "dbname"):
        if len(qs.get(k, [])) > 1:
            raise ValueError(f"Duplicate '{k}' query parameter in PostgreSQL URL.")
    q_host = qs.get("host", [None])[0]
    if q_host and parsed.hostname and q_host.strip().lower() != parsed.hostname.strip().lower():
        raise ValueError("Conflicting host in PostgreSQL URL.")
    raw_host = (q_host or parsed.hostname or "localhost").strip().lower()
    local_aliases = {"127.0.0.1", "::1", "[::1]", socket.gethostname().lower(), socket.getfqdn().lower()}
    if raw_host in local_aliases:
        raw_host = "localhost"
    port = int(qs.get("port", [parsed.port or 5432])[0])
    q_db = qs.get("dbname", [None])[0]
    p_db = (parsed.path or "").lstrip("/")
    if q_db and p_db and unquote(q_db) != unquote(p_db):
        raise ValueError("Conflicting dbname in PostgreSQL URL.")
    dbname = unquote(q_db or p_db)
    if not dbname:
        raise ValueError("PostgreSQL URL must include a database name.")
    return raw_host, port, dbname


def _get_restore_auth_key(key: Optional[str] = None) -> str:
    secret = (key if key is not None else os.getenv("RESTORE_AUTHORIZATION_KEY", "")).strip()
    if not secret:
        raise RuntimeError("RESTORE_AUTHORIZATION_KEY must be configured.")
    if os.getenv("RR_ENV", "development").strip().lower() == "production":
        import re
        if not re.fullmatch(r"[0-9a-fA-F]{64}", secret):
            raise RuntimeError("RESTORE_AUTHORIZATION_KEY must be 64 hexadecimal characters in production.")
    return secret


def issue_restore_authorization(
    backup_id: str,
    dest_pg_url: str,
    *,
    ttl_seconds: int = 300,
    key: Optional[str] = None,
) -> str:
    secret = _get_restore_auth_key(key)
    if ttl_seconds <= 0:
        raise ValueError("ttl_seconds must be positive.")
    host, port, dbname = _canonical_pg_identity(dest_pg_url)
    exp_unix = int(time.time()) + ttl_seconds
    nonce = uuid.uuid4().hex
    msg = f"{backup_id}:{host}:{port}:{dbname}:{exp_unix}:{nonce}".encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return f"{exp_unix}:{nonce}:{sig}"


def _verify_and_consume_authorization(token: str, backup_id: str, dest_pg_url: str) -> None:
    secret = _get_restore_auth_key()
    parts = token.split(":")
    if len(parts) != 3:
        raise RuntimeError("Malformed restore authorization_token.")
    exp_str, nonce, sig = parts
    try:
        exp_unix = int(exp_str)
    except ValueError as exc:
        raise RuntimeError("Malformed expiration in restore authorization_token.") from exc
    if time.time() > exp_unix:
        raise RuntimeError("Restore authorization_token has expired.")
    host, port, dbname = _canonical_pg_identity(dest_pg_url)
    msg = f"{backup_id}:{host}:{port}:{dbname}:{exp_unix}:{nonce}".encode("utf-8")
    expected_sig = hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        raise RuntimeError("Invalid restore authorization_token for this backup_id or destination.")
    _consume_nonce_durably(nonce, backup_id, exp_unix)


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


def restore_postgres(
    backup_path: Path,
    manifest_path: Path,
    dest_pg_url: str,
    authorization_token: str = "",
) -> Dict[str, Any]:
    manifest = validate_manifest(manifest_path, backup_path)
    if manifest["format"] != "pg_custom":
        raise ValueError("Manifest format is not pg_custom.")

    dialect, _ = parse_database_target(dest_pg_url)
    if dialect != "postgres":
        raise ValueError("restore_postgres requires a PostgreSQL destination URL.")

    # Verify single-use, non-expired cryptographic HMAC authorization.
    if not authorization_token:
        raise RuntimeError("Missing restore authorization_token.")
    _verify_and_consume_authorization(authorization_token, manifest["backup_id"], dest_pg_url)

    # Reject restoring into the configured application DATABASE_URL (including host aliases).
    app_db_url = os.getenv("DATABASE_URL", "").strip()
    if app_db_url:
        app_kind, _ = parse_database_target(app_db_url)
        if app_kind == "postgres" and _canonical_pg_identity(app_db_url) == _canonical_pg_identity(dest_pg_url):
            raise RuntimeError("Refusing to restore into the configured application DATABASE_URL.")

    # Fail closed if concurrent sessions are connected or destination contains any user objects.
    # Snapshot exact pg_database.datacl + aclexplode() before any ACL mutation, and wrap
    # the entire inspection -> pg_restore -> integrity verification in a single outer cleanup boundary.
    raw_db_name = _canonical_pg_identity(dest_pg_url)[2]
    if raw_db_name.lower() in ("postgres", "template0", "template1"):
        raise RuntimeError("Refusing to restore into system/default PostgreSQL database.")

    allowed_owner = os.getenv("RESTORE_ALLOWED_OWNER", "").strip()
    if not allowed_owner:
        raise RuntimeError("RESTORE_ALLOWED_OWNER must be explicitly configured.")
    allowed_db = os.getenv("RESTORE_ALLOWED_DB", "").strip()
    if not allowed_db:
        raise RuntimeError("RESTORE_ALLOWED_DB must be explicitly configured.")
    if raw_db_name != allowed_db:
        raise RuntimeError("Destination database does not match RESTORE_ALLOWED_DB.")
    db_name_ident = raw_db_name.replace('"', '""')

    acl_committed = False
    acl_commit_attempted = False
    revoked_public = False
    revoked_entries = []  # list of (grantor_name, grantee_name, is_grantable)
    main_exc: Optional[BaseException] = None

    conn = open_connection(dest_pg_url)
    try:
        try:
            owner_row = conn.execute(
                "SELECT d.datdba::regrole::text AS owner, current_user AS cur_user, "
                "d.datacl::text AS datacl FROM pg_database d WHERE d.datname = current_database()"
            ).fetchone()
            if not owner_row or owner_row["owner"] != allowed_owner:
                raise RuntimeError("Destination database owner does not satisfy dedicated restore policy.")

            datacl_is_null = owner_row["datacl"] is None

            if not datacl_is_null:
                acl_rows = conn.execute(
                    "SELECT rg.rolname AS grantor, "
                    "CASE WHEN a.grantee = 0 THEN '-' ELSE re.rolname END AS grantee, "
                    "a.privilege_type AS priv, a.is_grantable AS grantable "
                    "FROM pg_database d, LATERAL aclexplode(d.datacl) a "
                    "JOIN pg_roles rg ON rg.oid = a.grantor "
                    "LEFT JOIN pg_roles re ON re.oid = a.grantee "
                    "WHERE d.datname = current_database()"
                ).fetchall()
                for ar in sorted(acl_rows, key=lambda r: bool(r["grantable"])):
                    if ar["priv"] != "CONNECT":
                        continue
                    chk_g = conn.execute(
                        "SELECT pg_has_role(current_user, ?, 'SET') AS can_set",
                        (ar["grantor"],),
                    ).fetchone()
                    if not chk_g or not chk_g["can_set"]:
                        raise RuntimeError("Restore role cannot SET ROLE to original ACL grantor; refusing to mutate ACLs.")
                for ar in sorted(acl_rows, key=lambda r: bool(r["grantable"])):
                    if ar["priv"] != "CONNECT":
                        continue
                    grantor = ar["grantor"]
                    safe_grantor = grantor.replace('"', '""')
                    grantee = ar["grantee"]
                    conn.execute(f'SET ROLE "{safe_grantor}"')
                    if grantee == "-":
                        conn.execute(f'REVOKE CONNECT ON DATABASE "{db_name_ident}" FROM PUBLIC')
                    else:
                        safe_g = grantee.replace('"', '""')
                        conn.execute(f'REVOKE CONNECT ON DATABASE "{db_name_ident}" FROM "{safe_g}"')
                    conn.execute("RESET ROLE")
                    revoked_entries.append((grantor, grantee, bool(ar["grantable"])))
                if revoked_entries:
                    acl_commit_attempted = True
                    conn.commit()
                    acl_committed = True

            act_row = conn.execute(
                "SELECT COUNT(*) AS c FROM pg_stat_activity "
                "WHERE datname = current_database() AND pid <> pg_backend_pid()"
            ).fetchone()
            if int(act_row["c"]) > 0:
                raise RuntimeError("Refusing restore: concurrent sessions are connected to destination database.")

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
                    ["pg_restore", "--single-transaction", "--no-owner", "--no-acl", *conn_args, str(backup_path)],
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
            except FileNotFoundError as exc:
                raise RuntimeError("pg_restore executable not found in PATH.") from exc
        if res.returncode != 0:
            err_snippet = (res.stderr or "").strip()[:300]
            raise RuntimeError(f"pg_restore failed (rc={res.returncode}): {err_snippet}")

        report = collect_integrity_report(dest_pg_url)
        if not report["ok"]:
            raise RuntimeError("Restored PostgreSQL database failed integrity verification.")
        result_payload = {"ok": True, "dialect": "postgres", "manifest": manifest, "integrity_report": report}
    except Exception as exc:
        main_exc = exc
        raise
    finally:
        if acl_committed or acl_commit_attempted:
            try:
                acl_conn = open_connection(dest_pg_url)
                try:
                    cur_rows = acl_conn.execute(
                        "SELECT rg.rolname AS grantor, "
                        "CASE WHEN a.grantee = 0 THEN '-' ELSE re.rolname END AS grantee, "
                        "a.privilege_type AS priv, a.is_grantable AS grantable "
                        "FROM pg_database d, LATERAL aclexplode(d.datacl) a "
                        "JOIN pg_roles rg ON rg.oid = a.grantor "
                        "LEFT JOIN pg_roles re ON re.oid = a.grantee "
                        "WHERE d.datname = current_database()"
                    ).fetchall()
                    present = {
                        (r["grantor"], r["grantee"], bool(r["grantable"]))
                        for r in cur_rows if r["priv"] == "CONNECT"
                    }
                    for grantor, grantee, grantable in reversed(revoked_entries):
                        if (grantor, grantee, grantable) in present:
                            continue
                        safe_grantor = grantor.replace('"', '""')
                        opt = " WITH GRANT OPTION" if grantable else ""
                        acl_conn.execute(f'SET ROLE "{safe_grantor}"')
                        if grantee == "-":
                            acl_conn.execute(f'GRANT CONNECT ON DATABASE "{db_name_ident}" TO PUBLIC{opt}')
                        else:
                            safe_g = grantee.replace('"', '""')
                            acl_conn.execute(f'GRANT CONNECT ON DATABASE "{db_name_ident}" TO "{safe_g}"{opt}')
                        acl_conn.execute("RESET ROLE")
                    acl_conn.commit()
                    verify_rows = acl_conn.execute(
                        "SELECT rg.rolname AS grantor, "
                        "CASE WHEN a.grantee = 0 THEN '-' ELSE re.rolname END AS grantee, "
                        "a.privilege_type AS priv, a.is_grantable AS grantable "
                        "FROM pg_database d, LATERAL aclexplode(d.datacl) a "
                        "JOIN pg_roles rg ON rg.oid = a.grantor "
                        "LEFT JOIN pg_roles re ON re.oid = a.grantee "
                        "WHERE d.datname = current_database()"
                    ).fetchall()
                    post_present = {
                        (r["grantor"], r["grantee"], bool(r["grantable"]))
                        for r in verify_rows if r["priv"] == "CONNECT"
                    }
                    if post_present != set(revoked_entries):
                        raise RuntimeError("ACL reconciliation mismatch: final CONNECT ACL differs from original snapshot.")
                finally:
                    acl_conn.close()
            except Exception as cleanup_exc:
                if main_exc is not None:
                    raise RestoreRecoveryRequiredError(
                        f"RECOVERY_REQUIRED on '{raw_db_name}': ACL recovery incomplete; keep isolated from normal traffic. "
                        f"Restore failed ({main_exc}) AND ACL cleanup failed ({cleanup_exc}).",
                        database_name=raw_db_name,
                        primary_error=main_exc,
                        cleanup_error=cleanup_exc,
                    ) from cleanup_exc
                raise RestoreRecoveryRequiredError(
                    f"RECOVERY_REQUIRED on '{raw_db_name}': ACL recovery incomplete; keep isolated from normal traffic. "
                    f"Restore succeeded but ACL cleanup failed: {cleanup_exc}",
                    database_name=raw_db_name,
                    cleanup_error=cleanup_exc,
                ) from cleanup_exc

    return result_payload
