"""Pre-migration and post-migration data integrity validation utilities.

Reports aggregate counts and referential/constraint integrity results without
exposing credentials, tokens, emails, or user IDs.
"""
from typing import Any, Dict, List

from database import Database


def collect_integrity_report(db_target: str) -> Dict[str, Any]:
    db = Database(db_target)
    with db.connect() as conn:
        users_count = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
        saves_count = conn.execute("SELECT COUNT(*) AS c FROM browser_game_saves").fetchone()["c"]
        requests_count = conn.execute("SELECT COUNT(*) AS c FROM cloud_save_requests").fetchone()["c"]
        sessions_count = conn.execute("SELECT COUNT(*) AS c FROM auth_refresh_sessions").fetchone()["c"]

        orphan_saves = conn.execute(
            "SELECT COUNT(*) AS c FROM browser_game_saves s "
            "LEFT JOIN users u ON u.user_id = s.user_id WHERE u.user_id IS NULL"
        ).fetchone()["c"]
        orphan_requests = conn.execute(
            "SELECT COUNT(*) AS c FROM cloud_save_requests r "
            "LEFT JOIN users u ON u.user_id = r.user_id WHERE u.user_id IS NULL"
        ).fetchone()["c"]
        orphan_sessions = conn.execute(
            "SELECT COUNT(*) AS c FROM auth_refresh_sessions a "
            "LEFT JOIN users u ON u.user_id = a.user_id WHERE u.user_id IS NULL"
        ).fetchone()["c"]
        broken_replacements = conn.execute(
            "SELECT COUNT(*) AS c FROM auth_refresh_sessions a "
            "LEFT JOIN auth_refresh_sessions b ON b.session_id = a.replaced_by_session_id "
            "WHERE a.replaced_by_session_id IS NOT NULL AND b.session_id IS NULL"
        ).fetchone()["c"]
        invalid_save_versions = conn.execute(
            "SELECT COUNT(*) AS c FROM browser_game_saves WHERE version < 1 OR schema_version != 1"
        ).fetchone()["c"]

        mig_rows = conn.execute("SELECT version FROM schema_migrations ORDER BY version ASC").fetchall()
        applied_migrations = [r["version"] for r in mig_rows]

    ok = (
        orphan_saves == 0
        and orphan_requests == 0
        and orphan_sessions == 0
        and broken_replacements == 0
        and invalid_save_versions == 0
    )
    return {
        "dialect": db.dialect,
        "ok": ok,
        "counts": {
            "users": users_count,
            "browser_game_saves": saves_count,
            "cloud_save_requests": requests_count,
            "auth_refresh_sessions": sessions_count,
        },
        "integrity": {
            "orphan_saves": orphan_saves,
            "orphan_requests": orphan_requests,
            "orphan_sessions": orphan_sessions,
            "broken_session_replacements": broken_replacements,
            "invalid_save_versions": invalid_save_versions,
        },
        "applied_migrations": applied_migrations,
    }


def compare_integrity_reports(pre: Dict[str, Any], post: Dict[str, Any]) -> Dict[str, Any]:
    mismatches: List[str] = []
    for key in ("users", "browser_game_saves", "cloud_save_requests", "auth_refresh_sessions"):
        if pre["counts"].get(key) != post["counts"].get(key):
            mismatches.append(f"count_mismatch:{key}:{pre['counts'].get(key)}->{post['counts'].get(key)}")
    if not post.get("ok"):
        for k, v in post.get("integrity", {}).items():
            if v != 0:
                mismatches.append(f"integrity_violation:{k}:{v}")
    return {"ok": len(mismatches) == 0, "mismatches": mismatches}
