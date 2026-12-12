"""Phase 9 — Production Observability, Rate Limiting & Read-Only Admin Console."""

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from syndicate_wanted import INCIDENT_RULES, validate_phase52_integrity

logger = logging.getLogger("redline.phase9")


class RateLimitExceededError(Exception):
    def __init__(self, retry_after_sec: int):
        self.retry_after_sec = max(1, int(retry_after_sec))
        super().__init__(f"Rate limit exceeded. Retry after {self.retry_after_sec}s.")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_iso(dt: datetime) -> str:
    return dt.isoformat()


def _parse_iso(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class RateLimiterService:
    def __init__(self, db: Any):
        self.db = db

    def check_and_consume(self, user_id: str, endpoint_key: str, limit: int = 10, window_seconds: int = 60) -> Dict[str, Any]:
        now_dt = _utc_now()
        now_iso = _utc_iso(now_dt)
        bucket_key = f"{endpoint_key}:{user_id}"
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT window_start, hit_count FROM rate_limit_buckets WHERE bucket_key = ?",
                (bucket_key,),
            ).fetchone()
            if not row:
                conn.execute(
                    "INSERT INTO rate_limit_buckets (bucket_key, window_start, hit_count) VALUES (?, ?, 1)",
                    (bucket_key, now_iso),
                )
                return {"allowed": True, "remaining": max(0, limit - 1)}

            win_start = _parse_iso(row["window_start"])
            elapsed = (now_dt - win_start).total_seconds()
            if elapsed >= window_seconds:
                conn.execute(
                    "UPDATE rate_limit_buckets SET window_start = ?, hit_count = 1 WHERE bucket_key = ?",
                    (now_iso, bucket_key),
                )
                return {"allowed": True, "remaining": max(0, limit - 1)}

            cur_hits = int(row["hit_count"])
            if cur_hits >= limit:
                retry_after = int(max(1, window_seconds - elapsed))
                logger.warning("rate_limit_exceeded endpoint=%s user_id=%s", endpoint_key, user_id)
                raise RateLimitExceededError(retry_after)

            conn.execute(
                "UPDATE rate_limit_buckets SET hit_count = hit_count + 1 WHERE bucket_key = ?",
                (bucket_key,),
            )
            return {"allowed": True, "remaining": max(0, limit - (cur_hits + 1))}


class ObservabilityService:
    def __init__(self, db: Any, pvp_service: Any = None):
        self.db = db
        self.pvp_service = pvp_service

    def get_subsystem_health(self) -> Dict[str, Any]:
        db_status = "healthy"
        try:
            with self.db.connect() as conn:
                conn.execute("SELECT 1").fetchone()
        except Exception:
            db_status = "unavailable"

        pvp_status = "disabled"
        if self.pvp_service is not None:
            prov_name = type(getattr(self.pvp_service, "outcome_provider", None)).__name__
            if prov_name != "DisabledPvpOutcomeProvider":
                pvp_status = "healthy"

        wanted_incidents_status = "healthy" if INCIDENT_RULES else "disabled"
        overall = "healthy" if db_status == "healthy" else "unavailable"
        return {
            "status": overall,
            "subsystems": {
                "database": db_status,
                "pvp_outcome_provider": pvp_status,
                "wanted_incidents": wanted_incidents_status,
            },
        }


class AdminOpsService:
    def __init__(self, db: Any):
        self.db = db

    def require_admin(self, user_id: str) -> None:
        raw = os.getenv("ADMIN_USER_IDS", "")
        admins = {x.strip() for x in raw.split(",") if x.strip()}
        if user_id not in admins:
            raise PermissionError("Admin privileges required.")

    def get_integrity_report(self, admin_user_id: str) -> Dict[str, Any]:
        self.require_admin(admin_user_id)
        return validate_phase52_integrity(self.db)

    def get_audit_summary(self, admin_user_id: str, limit: int = 50, offset: int = 0) -> Dict[str, Any]:
        self.require_admin(admin_user_id)
        lim = max(1, min(100, limit))
        off = max(0, offset)
        with self.db.connect() as conn:
            syn_rows = conn.execute(
                """SELECT activity_id, syndicate_id, actor_user_id, activity_type, rep_delta, created_at
                   FROM syndicate_activity ORDER BY created_at DESC LIMIT ? OFFSET ?""",
                (lim, off),
            ).fetchall()
        return {"syndicate_activity": [dict(r) for r in syn_rows], "limit": lim, "offset": off}
