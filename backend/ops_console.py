"""Phase 9 — Production Observability, Rate Limiting & Read-Only Admin Console."""

import hashlib
import hmac
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from syndicate_wanted import INCIDENT_RULES, validate_phase52_integrity

logger = logging.getLogger("redline.phase9")
_DEV_AUDIT_KEY = b"redline-dev-audit-hmac-key-v1"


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
        cutoff_iso = _utc_iso(now_dt - timedelta(seconds=window_seconds))
        bucket_key = f"{endpoint_key}:{user_id}"
        with self.db.connect() as conn:
            cur = conn.execute(
                """INSERT INTO rate_limit_buckets (bucket_key, window_start, hit_count)
                   VALUES (?, ?, 1)
                   ON CONFLICT (bucket_key) DO UPDATE SET
                     hit_count = CASE
                       WHEN rate_limit_buckets.window_start <= ? THEN 1
                       ELSE rate_limit_buckets.hit_count + 1
                     END,
                     window_start = CASE
                       WHEN rate_limit_buckets.window_start <= ? THEN excluded.window_start
                       ELSE rate_limit_buckets.window_start
                     END
                   WHERE rate_limit_buckets.window_start <= ? OR rate_limit_buckets.hit_count < ?""",
                (bucket_key, now_iso, cutoff_iso, cutoff_iso, cutoff_iso, limit),
            )
            if cur.rowcount != 1:
                row = conn.execute("SELECT window_start FROM rate_limit_buckets WHERE bucket_key = ?", (bucket_key,)).fetchone()
                elapsed = (now_dt - _parse_iso(row["window_start"])).total_seconds() if row else 0.0
                retry_after = int(max(1, window_seconds - elapsed))
                logger.warning("rate_limit_exceeded endpoint=%s", endpoint_key)
                raise RateLimitExceededError(retry_after)
            row = conn.execute("SELECT hit_count FROM rate_limit_buckets WHERE bucket_key = ?", (bucket_key,)).fetchone()
            hits = int(row["hit_count"]) if row else 1
            return {"allowed": True, "remaining": max(0, limit - hits)}


class ObservabilityService:
    def __init__(self, db: Any, pvp_service: Any = None):
        self.db = db
        self.pvp_service = pvp_service

    def get_subsystem_health(self) -> Dict[str, Any]:
        db_status = "healthy"
        prog_status = "unavailable"
        syn_status = "unavailable"
        season_status = "unavailable"
        metrics: Dict[str, int] = {}
        try:
            with self.db.connect() as conn:
                conn.execute("SELECT 1").fetchone()
                try:
                    conn.execute("SELECT 1 FROM stage_progress LIMIT 1").fetchone()
                    conn.execute("SELECT 1 FROM completion_receipts LIMIT 1").fetchone()
                    prog_status = "healthy"
                except Exception:
                    prog_status = "unavailable"
                try:
                    metrics["active_syndicates"] = int(conn.execute("SELECT COUNT(*) AS c FROM syndicates WHERE status = 'active'").fetchone()["c"])
                    metrics["active_bounty_contracts"] = int(conn.execute("SELECT COUNT(*) AS c FROM bounty_contracts WHERE status = 'active'").fetchone()["c"])
                    syn_status = "healthy"
                except Exception:
                    syn_status = "unavailable"
                try:
                    conn.execute("SELECT 1 FROM season_progress LIMIT 1").fetchone()
                    season_status = "healthy"
                except Exception:
                    season_status = "unavailable"
                try:
                    metrics["rate_limit_buckets"] = int(conn.execute("SELECT COUNT(*) AS c FROM rate_limit_buckets").fetchone()["c"])
                except Exception:
                    pass
        except Exception:
            db_status = "unavailable"

        pvp_status = "disabled"
        if self.pvp_service is not None:
            prov_name = type(getattr(self.pvp_service, "outcome_provider", None)).__name__
            if prov_name != "DisabledPvpOutcomeProvider":
                pvp_status = "healthy"

        wanted_incidents_status = "healthy" if INCIDENT_RULES else "disabled"
        if db_status == "unavailable":
            overall = "unavailable"
        elif any(s == "unavailable" for s in (prog_status, syn_status, season_status)):
            overall = "degraded"
        else:
            overall = "healthy"
        return {
            "status": overall,
            "subsystems": {
                "database": db_status,
                "progression": prog_status,
                "syndicate_wanted": syn_status,
                "season_pass": season_status,
                "pvp_outcome_provider": pvp_status,
                "wanted_incidents": wanted_incidents_status,
            },
            "metrics": metrics,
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
        sanitized = []
        secret = (os.getenv("AUDIT_HMAC_SECRET") or os.getenv("APP_SECRET") or "").encode("utf-8")
        if not secret:
            if os.getenv("RR_ENV", "").strip().lower() == "production":
                raise RuntimeError("AUDIT_HMAC_SECRET or APP_SECRET required in production.")
            secret = _DEV_AUDIT_KEY
        for r in syn_rows:
            actor_hmac = hmac.new(secret, str(r["actor_user_id"]).encode("utf-8"), hashlib.sha256).hexdigest()[:12]
            sanitized.append({
                "activity_id": r["activity_id"],
                "syndicate_id": r["syndicate_id"],
                "actor_ref": actor_hmac,
                "activity_type": r["activity_type"],
                "rep_delta": r["rep_delta"],
                "created_at": r["created_at"],
            })
        return {"syndicate_activity": sanitized, "limit": lim, "offset": off}
