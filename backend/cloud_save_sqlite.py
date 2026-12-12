"""SQLite-only Phase 4 schema migration and browser-save repository.

This module deliberately does not create accounts, issue tokens, or touch backend
economy/progression fields. All mutations serialize with BEGIN IMMEDIATE.
"""
import hashlib
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from db_backend import CompatConnection, is_integrity_error, open_connection, parse_database_target


MIGRATION_DIR = Path(__file__).parent / "migrations" / "sqlite"
MIGRATION_VERSION = 1
MIGRATION_NAME = "001_phase4_cloud_save"
MIGRATION_FILE = MIGRATION_DIR / "001_phase4_cloud_save.sql"
MIGRATIONS = (
    (1, "001_phase4_cloud_save", MIGRATION_FILE),
    (2, "002_phase4_catalog_version", MIGRATION_DIR / "002_phase4_catalog_version.sql"),
    (3, "003_phase9_rate_limit_buckets", MIGRATION_DIR / "003_phase9_rate_limit_buckets.sql"),
)
# Server-managed catalog version (separate from schemaVersion) for PAINT_IDS, DAILY_TARGETS, UPGRADE_KEYS.
CATALOG_VERSION = 1

DEFAULT_SAVE: Dict[str, Any] = {
    "schemaVersion": 1,
    "cash": 3500,
    "rep": 0,
    "paintId": "crimson",
    "upgrades": {"engine": 1, "nitro": 1, "handling": 1, "armor": 1, "weapons": 1},
    "completedParts": {},
    "dailyProgress": {},
    "dailyClaimed": {},
    "passXP": 0,
    "endlessBest": 0,
}

PAINT_IDS = {
    "crimson", "cobalt", "obsidian", "pearl", "sunset", "gold",
    "emerald", "amethyst", "cyan", "rose", "bronze", "lime",
}
DAILY_TARGETS = {
    "d_drift": 4,
    "d_head": 5,
    "d_hijack": 3,
    "d_stunt": 2,
    "d_convoy": 1,
}
UPGRADE_KEYS = {"engine", "nitro", "handling", "armor", "weapons"}


class CloudSaveError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 409):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _validate_request_id(request_id: str) -> str:
    if not isinstance(request_id, str) or len(request_id) != 36:
        raise CloudSaveError("INVALID_REQUEST_ID", "request_id must be a UUID.", 400)
    try:
        parsed = uuid.UUID(request_id)
    except (ValueError, AttributeError, TypeError) as exc:
        raise CloudSaveError("INVALID_REQUEST_ID", "request_id must be a UUID.", 400) from exc
    if str(parsed) != request_id.lower():
        raise CloudSaveError("INVALID_REQUEST_ID", "request_id must use canonical UUID formatting.", 400)
    return str(parsed)


def validate_save(value: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise CloudSaveError("INVALID_SAVE", "Save must be an object.", 400)
    if len(_canonical(value).encode("utf-8")) > 65536:
        raise CloudSaveError("INVALID_SAVE", "Save payload exceeds 64 KB limit.", 413)
    expected = set(DEFAULT_SAVE)
    if set(value) != expected:
        raise CloudSaveError("INVALID_SAVE", "Save fields do not match schema version 1.", 400)
    if isinstance(value["schemaVersion"], bool) or value["schemaVersion"] != 1:
        raise CloudSaveError("INVALID_SAVE", "Unsupported save schema version.", 400)

    def bounded_int(key: str, low: int, high: int) -> int:
        item = value[key]
        if isinstance(item, bool) or not isinstance(item, int) or not low <= item <= high:
            raise CloudSaveError("INVALID_SAVE", f"Invalid {key} value.", 400)
        return item

    result: Dict[str, Any] = {
        "schemaVersion": 1,
        "cash": bounded_int("cash", 0, 999_999_999),
        "rep": bounded_int("rep", 0, 999_999_999),
        "passXP": bounded_int("passXP", 0, 999_999_999),
        "endlessBest": bounded_int("endlessBest", 0, 9_999),
    }
    if not isinstance(value["paintId"], str) or value["paintId"] not in PAINT_IDS:
        raise CloudSaveError("INVALID_SAVE", "Unknown paintId.", 400)
    result["paintId"] = value["paintId"]

    upgrades = value["upgrades"]
    if not isinstance(upgrades, dict) or set(upgrades) != UPGRADE_KEYS:
        raise CloudSaveError("INVALID_SAVE", "Invalid browser upgrade fields.", 400)
    if any(isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 25 for v in upgrades.values()):
        raise CloudSaveError("INVALID_SAVE", "Browser upgrades must be levels 1 through 25.", 400)
    result["upgrades"] = dict(upgrades)

    completed = value["completedParts"]
    if not isinstance(completed, dict) or len(completed) > 150:
        raise CloudSaveError("INVALID_SAVE", "Invalid completedParts map.", 400)
    for key, stars in completed.items():
        if not isinstance(key, str) or not key.isascii() or len(key) > 8:
            raise CloudSaveError("INVALID_SAVE", "Invalid completed part key.", 400)
        pieces = key.split("_")
        if len(pieces) != 2 or not all(p.isdigit() for p in pieces):
            raise CloudSaveError("INVALID_SAVE", "Invalid completed part key.", 400)
        chapter, part = map(int, pieces)
        if not 1 <= chapter <= 50 or not 1 <= part <= 3 or key != f"{chapter}_{part}":
            raise CloudSaveError("INVALID_SAVE", "Completed part is outside the game catalog.", 400)
        if isinstance(stars, bool) or not isinstance(stars, int) or not 1 <= stars <= 3:
            raise CloudSaveError("INVALID_SAVE", "Mastery stars must be 1 through 3.", 400)
    result["completedParts"] = dict(completed)

    progress = value["dailyProgress"]
    claimed = value["dailyClaimed"]
    if not isinstance(progress, dict) or not isinstance(claimed, dict):
        raise CloudSaveError("INVALID_SAVE", "Daily fields must be objects.", 400)
    if not set(progress).issubset(DAILY_TARGETS) or not set(claimed).issubset(DAILY_TARGETS):
        raise CloudSaveError("INVALID_SAVE", "Unknown browser daily operation.", 400)
    for key, count in progress.items():
        if isinstance(count, bool) or not isinstance(count, int) or not 0 <= count <= DAILY_TARGETS[key]:
            raise CloudSaveError("INVALID_SAVE", "Invalid browser daily progress.", 400)
    if any(not isinstance(flag, bool) for flag in claimed.values()):
        raise CloudSaveError("INVALID_SAVE", "Daily claimed flags must be boolean.", 400)
    result["dailyProgress"] = dict(progress)
    result["dailyClaimed"] = dict(claimed)

    if len(_canonical(result).encode("utf-8")) > 64 * 1024:
        raise CloudSaveError("SAVE_TOO_LARGE", "Browser save exceeds 64 KiB.", 413)
    return result


def apply_sqlite_migrations(db_path: str) -> None:
    """Apply ordered SQLite/PostgreSQL migrations transactionally; safe to call repeatedly."""
    dialect, _ = parse_database_target(db_path)
    conn = open_connection(db_path, autocommit_sqlite=True)
    try:
        conn.begin_immediate()
        conn.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            applied_at TEXT NOT NULL
        )""")
        mig_dir = MIGRATION_DIR if dialect == "sqlite" else (Path(__file__).parent / "migrations" / "postgres")
        for version, name, sqlite_path in MIGRATIONS:
            path = sqlite_path if dialect == "sqlite" else (mig_dir / sqlite_path.name)
            row = conn.execute("SELECT name FROM schema_migrations WHERE version=?", (version,)).fetchone()
            if row:
                if row["name"] != name:
                    raise RuntimeError("SQLite migration version/name mismatch.")
                continue

            sql = path.read_text(encoding="utf-8")
            statement = ""
            for line in sql.splitlines(keepends=True):
                statement += line
                if sqlite3.complete_statement(statement):
                    if statement.strip():
                        conn.execute(statement)
                    statement = ""
            if statement.strip():
                raise RuntimeError("Incomplete SQL statement in Phase 4 migration.")
            conn.execute(
                "INSERT INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
                (version, name, _now()),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


class SQLiteCloudSaveStore:
    """Stage 1 cloud-save operations. Caller supplies authenticated existing user_id."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        apply_sqlite_migrations(db_path)

    def _connect(self) -> CompatConnection:
        return open_connection(self.db_path, autocommit_sqlite=True)

    @staticmethod
    def _save_dict(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "schemaVersion": row["schema_version"],
            "catalogVersion": row["catalog_version"],
            "version": row["version"],
            "cash": row["cash"],
            "rep": row["rep"],
            "paintId": row["paint_id"],
            "upgrades": json.loads(row["upgrades_json"]),
            "completedParts": json.loads(row["completed_parts_json"]),
            "dailyPeriodKind": row["daily_period_kind"],
            "dailyPeriodKey": row["daily_period_key"],
            "dailyProgress": json.loads(row["daily_progress_json"]),
            "dailyClaimed": json.loads(row["daily_claimed_json"]),
            "passXP": row["pass_xp"],
            "endlessBest": row["endless_best"],
            "trustStatus": row["trust_status"],
            "updatedAt": row["updated_at"],
        }

    def _read_save(self, conn: sqlite3.Connection, user_id: str) -> Optional[Dict[str, Any]]:
        row = conn.execute("SELECT * FROM browser_game_saves WHERE user_id=?", (user_id,)).fetchone()
        return self._save_dict(row) if row else None

    def get_browser_save(self, user_id: str) -> Optional[Dict[str, Any]]:
        conn = self._connect()
        try:
            return self._read_save(conn, user_id)
        finally:
            conn.close()

    def _replay(self, conn: sqlite3.Connection, user_id: str, request_id: str,
                operation: str, payload_hash: str) -> Optional[Dict[str, Any]]:
        row = conn.execute(
            "SELECT * FROM cloud_save_requests WHERE user_id=? AND request_id=?",
            (user_id, request_id),
        ).fetchone()
        if not row:
            return None
        if row["operation_type"] != operation or row["payload_hash"] != payload_hash:
            raise CloudSaveError("IDEMPOTENCY_KEY_REUSED", "Request ID already used for another operation or payload.")
        return {
            "idempotent_replay": True,
            "accepted_version": row["accepted_version"],
            "current_server_version": (self._read_save(conn, user_id) or {}).get("version"),
            "result": json.loads(row["result_metadata_json"]),
            "browser_save": self._read_save(conn, user_id),
        }

    def _write_request(self, conn: sqlite3.Connection, user_id: str, request_id: str,
                       operation: str, payload_hash: str, version: int, result: Dict[str, Any]) -> None:
        conn.execute(
            """INSERT INTO cloud_save_requests
               (user_id,request_id,operation_type,payload_hash,accepted_version,result_metadata_json,created_at)
               VALUES(?,?,?,?,?,?,?)""",
            (user_id, request_id, operation, payload_hash, version, _canonical(result), _now()),
        )

    def _begin(self, conn: CompatConnection, user_id: str) -> None:
        # Writer serialization is acquired before checking idempotency or save version.
        conn.begin_immediate()
        if not conn.execute("SELECT 1 FROM users WHERE user_id=?", (user_id,)).fetchone():
            raise CloudSaveError("USER_NOT_FOUND", "Authenticated user does not exist.", 404)

    def _insert_save(self, conn: sqlite3.Connection, user_id: str, save: Dict[str, Any], version: int = 1) -> None:
        conn.execute(
            """INSERT INTO browser_game_saves
               (user_id,schema_version,catalog_version,version,cash,rep,paint_id,upgrades_json,completed_parts_json,
                daily_period_kind,daily_period_key,daily_progress_json,daily_claimed_json,pass_xp,endless_best,
                trust_status,updated_at)
               VALUES(?,1,?,?,?,?,?,?,?, 'legacy_lifetime','legacy-v1',?,?,?,?,'unverified_browser',?)""",
            (user_id, CATALOG_VERSION, version, save["cash"], save["rep"], save["paintId"], _canonical(save["upgrades"]),
             _canonical(save["completedParts"]), _canonical(save["dailyProgress"]),
             _canonical(save["dailyClaimed"]), save["passXP"], save["endlessBest"], _now()),
        )

    def initialize(self, user_id: str, request_id: str) -> Dict[str, Any]:
        request_id = _validate_request_id(request_id)
        operation = "initialize"
        payload_hash = hashlib.sha256(_canonical({"operation": operation}).encode()).hexdigest()
        conn = self._connect()
        try:
            self._begin(conn, user_id)
            replay = self._replay(conn, user_id, request_id, operation, payload_hash)
            if replay:
                conn.commit()
                return replay
            existing = self._read_save(conn, user_id)
            if existing:
                raise CloudSaveError("CLOUD_SAVE_ALREADY_INITIALIZED", "A browser save already exists.")
            self._insert_save(conn, user_id, DEFAULT_SAVE)
            saved = self._read_save(conn, user_id)
            result = {"created": True}
            self._write_request(conn, user_id, request_id, operation, payload_hash, 1, result)
            conn.commit()
            return {"idempotent_replay": False, "accepted_version": 1, "current_server_version": 1,
                    "result": result, "browser_save": saved}
        except Exception as exc:
            conn.rollback()
            if is_integrity_error(exc):
                return self._resolve_integrity_race(conn, user_id, request_id, operation, payload_hash, exc)
            raise
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def import_legacy(self, user_id: str, request_id: str, save: Dict[str, Any]) -> Dict[str, Any]:
        request_id = _validate_request_id(request_id)
        save = validate_save(save)
        operation = "import"
        payload_hash = hashlib.sha256(_canonical({"operation": operation, "save": save}).encode()).hexdigest()
        conn = self._connect()
        try:
            self._begin(conn, user_id)
            replay = self._replay(conn, user_id, request_id, operation, payload_hash)
            if replay:
                conn.commit()
                return replay
            if self._read_save(conn, user_id):
                raise CloudSaveError("CLOUD_SAVE_ALREADY_INITIALIZED", "A browser save already exists.")
            self._insert_save(conn, user_id, save)
            saved = self._read_save(conn, user_id)
            result = {"created": True}
            self._write_request(conn, user_id, request_id, operation, payload_hash, 1, result)
            conn.commit()
            return {"idempotent_replay": False, "accepted_version": 1, "current_server_version": 1,
                    "result": result, "browser_save": saved}
        except Exception as exc:
            conn.rollback()
            if is_integrity_error(exc):
                return self._resolve_integrity_race(conn, user_id, request_id, operation, payload_hash, exc)
            raise
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def update_snapshot(self, user_id: str, request_id: str, expected_version: int,
                        save: Dict[str, Any]) -> Dict[str, Any]:
        request_id = _validate_request_id(request_id)
        save = validate_save(save)
        operation = "snapshot_update"
        payload_hash = hashlib.sha256(_canonical({"operation": operation, "expected_version": expected_version,
                                                  "save": save}).encode()).hexdigest()
        conn = self._connect()
        try:
            self._begin(conn, user_id)
            replay = self._replay(conn, user_id, request_id, operation, payload_hash)
            if replay:
                conn.commit()
                return replay
            current = self._read_save(conn, user_id)
            if not current:
                raise CloudSaveError("CLOUD_SAVE_NOT_INITIALIZED", "Initialize or import a browser save first.")
            if isinstance(expected_version, bool) or not isinstance(expected_version, int) or expected_version != current["version"]:
                raise CloudSaveError("STALE_VERSION", "Cloud save version is stale.")
            new_version = current["version"] + 1
            cur = conn.execute(
                """UPDATE browser_game_saves SET version=?,cash=?,rep=?,paint_id=?,upgrades_json=?,
                   completed_parts_json=?,daily_progress_json=?,daily_claimed_json=?,pass_xp=?,endless_best=?,updated_at=?
                   WHERE user_id=? AND version=?""",
                (new_version, save["cash"], save["rep"], save["paintId"], _canonical(save["upgrades"]),
                 _canonical(save["completedParts"]), _canonical(save["dailyProgress"]),
                 _canonical(save["dailyClaimed"]), save["passXP"], save["endlessBest"], _now(), user_id,
                 expected_version),
            )
            if cur.rowcount == 0:
                raise CloudSaveError("STALE_VERSION", "Concurrent update modified the cloud save.", 409)
            saved = self._read_save(conn, user_id)
            result = {"accepted_version": new_version, "snapshot_hash": hashlib.sha256(_canonical(save).encode()).hexdigest()}
            self._write_request(conn, user_id, request_id, operation, payload_hash, new_version, result)
            conn.commit()
            return {"idempotent_replay": False, "accepted_version": new_version,
                    "current_server_version": new_version, "result": result, "browser_save": saved}
        except Exception as exc:
            conn.rollback()
            if is_integrity_error(exc):
                return self._resolve_integrity_race(conn, user_id, request_id, operation, payload_hash, exc)
            raise
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _resolve_integrity_race(self, conn: CompatConnection, user_id: str, request_id: str,
                                operation: str, payload_hash: str, original: Exception) -> Dict[str, Any]:
        """After rollback, re-read the winning request so uniqueness races are API outcomes, not raw DB errors."""
        try:
            conn.begin_immediate()
            replay = self._replay(conn, user_id, request_id, operation, payload_hash)
            if replay:
                conn.commit()
                return replay
            conn.rollback()
        except CloudSaveError:
            conn.rollback()
            raise
        except Exception:
            conn.rollback()
        if is_integrity_error(original):
            raise CloudSaveError("CLOUD_SAVE_CONFLICT", "Concurrent cloud-save operation conflicted.") from original
        raise original

