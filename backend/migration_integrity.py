"""Strictly read-only pre-migration and post-migration data integrity validation utilities.

Uses open_connection() directly so it never invokes Database.init_db() or
modifies schema, migration records, or row data. Reports aggregate counts and
integrity results without exposing credentials, tokens, emails, or user IDs.
"""
from typing import Any, Dict, List

from db_backend import open_connection, parse_database_target

EXPECTED_MIGRATIONS: List[int] = [1, 2, 3]
TRACKED_TABLES = (
    "users",
    "browser_game_saves",
    "cloud_save_requests",
    "auth_refresh_sessions",
)


def collect_integrity_report(db_target: str) -> Dict[str, Any]:
    dialect, _ = parse_database_target(db_target)
    conn = open_connection(db_target)
    try:
        counts: Dict[str, int] = {}
        for tbl in TRACKED_TABLES:
            counts[tbl] = int(conn.execute(f"SELECT COUNT(*) AS c FROM {tbl}").fetchone()["c"])

        orphan_saves = int(conn.execute(
            "SELECT COUNT(*) AS c FROM browser_game_saves s "
            "LEFT JOIN users u ON u.user_id = s.user_id WHERE u.user_id IS NULL"
        ).fetchone()["c"])
        orphan_requests = int(conn.execute(
            "SELECT COUNT(*) AS c FROM cloud_save_requests r "
            "LEFT JOIN users u ON u.user_id = r.user_id WHERE u.user_id IS NULL"
        ).fetchone()["c"])
        orphan_sessions = int(conn.execute(
            "SELECT COUNT(*) AS c FROM auth_refresh_sessions a "
            "LEFT JOIN users u ON u.user_id = a.user_id WHERE u.user_id IS NULL"
        ).fetchone()["c"])
        broken_replacements = int(conn.execute(
            "SELECT COUNT(*) AS c FROM auth_refresh_sessions a "
            "LEFT JOIN auth_refresh_sessions b ON b.session_id = a.replaced_by_session_id "
            "WHERE a.replaced_by_session_id IS NOT NULL AND b.session_id IS NULL"
        ).fetchone()["c"])
        invalid_save_versions = int(conn.execute(
            "SELECT COUNT(*) AS c FROM browser_game_saves WHERE version < 1 OR schema_version != 1"
        ).fetchone()["c"])

        mig_rows = conn.execute("SELECT version FROM schema_migrations ORDER BY version ASC").fetchall()
        applied_migrations = [int(r["version"]) for r in mig_rows]
    finally:
        conn.close()

    migrations_ok = applied_migrations == EXPECTED_MIGRATIONS
    ok = (
        migrations_ok
        and orphan_saves == 0
        and orphan_requests == 0
        and orphan_sessions == 0
        and broken_replacements == 0
        and invalid_save_versions == 0
    )
    return {
        "dialect": dialect,
        "ok": ok,
        "counts": counts,
        "integrity": {
            "orphan_saves": orphan_saves,
            "orphan_requests": orphan_requests,
            "orphan_sessions": orphan_sessions,
            "broken_session_replacements": broken_replacements,
            "invalid_save_versions": invalid_save_versions,
            "migrations_ok": migrations_ok,
        },
        "applied_migrations": applied_migrations,
    }


def _is_nonneg_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool) and val >= 0


def _is_valid_applied_migrations(val: Any) -> bool:
    return (
        isinstance(val, list)
        and len(val) == len(EXPECTED_MIGRATIONS)
        and all(type(item) is int for item in val)
        and val == EXPECTED_MIGRATIONS
    )


INTEGRITY_NUMERIC_FIELDS = (
    "orphan_saves",
    "orphan_requests",
    "orphan_sessions",
    "broken_session_replacements",
    "invalid_save_versions",
)


def compare_integrity_reports(pre: Any, post: Any) -> Dict[str, Any]:
    mismatches: List[str] = []
    for label, rep in (("pre", pre), ("post", post)):
        if not isinstance(rep, dict):
            mismatches.append(f"malformed_report:{label}")
            continue
        if rep.get("ok") is not True:
            mismatches.append(f"{label}_report_failed")
        if not _is_valid_applied_migrations(rep.get("applied_migrations")):
            mismatches.append(f"invalid_migrations:{label}:{rep.get('applied_migrations')}")

        counts = rep.get("counts")
        if not isinstance(counts, dict):
            mismatches.append(f"missing_counts:{label}")
        else:
            for tbl in TRACKED_TABLES:
                if tbl not in counts:
                    mismatches.append(f"missing_table_count:{label}:{tbl}")
                elif not _is_nonneg_int(counts[tbl]):
                    mismatches.append(f"invalid_table_count:{label}:{tbl}")

        integrity = rep.get("integrity")
        if not isinstance(integrity, dict):
            mismatches.append(f"missing_integrity:{label}")
        else:
            for field in INTEGRITY_NUMERIC_FIELDS:
                if field not in integrity:
                    mismatches.append(f"missing_integrity_field:{label}:{field}")
                elif not _is_nonneg_int(integrity[field]) or integrity[field] != 0:
                    mismatches.append(f"integrity_violation:{label}:{field}")
            if "migrations_ok" not in integrity:
                mismatches.append(f"missing_integrity_field:{label}:migrations_ok")
            elif integrity["migrations_ok"] is not True:
                mismatches.append(f"integrity_violation:{label}:migrations_ok")

    if isinstance(pre, dict) and isinstance(post, dict):
        pre_counts = pre.get("counts") if isinstance(pre.get("counts"), dict) else {}
        post_counts = post.get("counts") if isinstance(post.get("counts"), dict) else {}
        for key in TRACKED_TABLES:
            if _is_nonneg_int(pre_counts.get(key)) and _is_nonneg_int(post_counts.get(key)):
                if pre_counts[key] != post_counts[key]:
                    mismatches.append(f"count_mismatch:{key}:{pre_counts[key]}->{post_counts[key]}")

    return {"ok": len(mismatches) == 0, "mismatches": mismatches}
