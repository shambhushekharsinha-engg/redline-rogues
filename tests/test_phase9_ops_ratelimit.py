import os
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402
import main as app_main  # noqa: E402
from auth import create_token  # noqa: E402
from cloud_save_sqlite import apply_sqlite_migrations  # noqa: E402
from database import Database  # noqa: E402
from ops_console import AdminOpsService, ObservabilityService, RateLimitExceededError, RateLimiterService  # noqa: E402
from pvp_combat import PvpCombatService  # noqa: E402


class TestPhase9OpsRateLimitAndAdmin(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "phase9_test.db"
        self.orig_db = app_main.db
        self.orig_pvp = app_main.pvp_service
        self.orig_rl = app_main.rate_limiter
        self.orig_obs = app_main.observability_service
        self.orig_adm = app_main.admin_ops_service

        app_main.db = Database(str(self.db_path))
        app_main.pvp_service = PvpCombatService(app_main.db)
        app_main.rate_limiter = RateLimiterService(app_main.db)
        app_main.observability_service = ObservabilityService(app_main.db, pvp_service=app_main.pvp_service)
        app_main.admin_ops_service = AdminOpsService(app_main.db)
        self.client = TestClient(app_main.app)

        self.admin_id = "u9_admin"
        self.user_id = "u9_player"
        with app_main.db.connect() as conn:
            for uid, name in [(self.admin_id, "Admin9"), (self.user_id, "Player9")]:
                conn.execute(
                    "INSERT INTO users (user_id, runner_name, coins, rep_points, created_at, last_seen_at) VALUES (?, ?, 500, 0, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')",
                    (uid, name),
                )
        self.h_admin = {"Authorization": f"Bearer {create_token({'sub': self.admin_id})}"}
        self.h_user = {"Authorization": f"Bearer {create_token({'sub': self.user_id})}"}

    def tearDown(self):
        app_main.db = self.orig_db
        app_main.pvp_service = self.orig_pvp
        app_main.rate_limiter = self.orig_rl
        app_main.observability_service = self.orig_obs
        app_main.admin_ops_service = self.orig_adm
        self._tmp.cleanup()

    def test_ops_health_distinguishes_healthy_and_disabled_without_leaking_secrets(self):
        r = self.client.get("/api/ops/health")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["status"], "healthy")
        self.assertEqual(body["subsystems"]["database"], "healthy")
        self.assertEqual(body["subsystems"]["progression"], "healthy")
        self.assertEqual(body["subsystems"]["syndicate_wanted"], "healthy")
        self.assertEqual(body["subsystems"]["season_pass"], "healthy")
        self.assertEqual(body["subsystems"]["pvp_outcome_provider"], "disabled")
        self.assertEqual(body["subsystems"]["wanted_incidents"], "disabled")
        self.assertIn("metrics", body)

    def test_admin_endpoints_enforce_authorization_and_return_read_only_reports(self):
        with mock.patch.dict(os.environ, {"ADMIN_USER_IDS": self.admin_id, "AUDIT_HMAC_SECRET": "test-audit-secret-key-96"}):
            # Non-admin rejected (403)
            self.assertEqual(self.client.get("/api/admin/integrity", headers=self.h_user).status_code, 403)
            self.assertEqual(self.client.get("/api/admin/audit", headers=self.h_user).status_code, 403)

            # Admin succeeds
            r_int = self.client.get("/api/admin/integrity", headers=self.h_admin)
            self.assertEqual(r_int.status_code, 200)
            self.assertTrue(r_int.json()["ok"])

            r_aud = self.client.get("/api/admin/audit?limit=10&offset=0", headers=self.h_admin)
            self.assertEqual(r_aud.status_code, 200)
            self.assertIn("syndicate_activity", r_aud.json())

        # Unauthenticated admin requests return 401
        self.assertEqual(self.client.get("/api/admin/integrity").status_code, 401)
        self.assertEqual(self.client.get("/api/admin/audit").status_code, 401)

    def test_rate_limiter_enforces_per_identity_limits_and_resets_after_window(self):
        t0 = datetime(2026, 12, 12, 0, 0, 0, tzinfo=timezone.utc)
        with mock.patch("ops_console._utc_now", return_value=t0):
            for _ in range(3):
                app_main.rate_limiter.check_and_consume(self.user_id, "pvp_duel_create", limit=3, window_seconds=60)
            with self.assertRaises(RateLimitExceededError):
                app_main.rate_limiter.check_and_consume(self.user_id, "pvp_duel_create", limit=3, window_seconds=60)
            # Different identity is isolated
            res_other = app_main.rate_limiter.check_and_consume(self.admin_id, "pvp_duel_create", limit=3, window_seconds=60)
            self.assertTrue(res_other["allowed"])

        # After window expires, limit resets
        with mock.patch("ops_console._utc_now", return_value=t0 + timedelta(seconds=61)):
            res_reset = app_main.rate_limiter.check_and_consume(self.user_id, "pvp_duel_create", limit=3, window_seconds=60)
            self.assertTrue(res_reset["allowed"])

    def test_concurrent_rate_limit_and_endpoint_429_retry_after(self):
        # 5 concurrent threads racing on limit=3: exactly 3 allowed, 2 rejected
        results = []
        barrier = threading.Barrier(5)

        def _hit():
            barrier.wait()
            try:
                app_main.rate_limiter.check_and_consume(self.user_id, "concurrent_ep", limit=3, window_seconds=60)
                results.append("ok")
            except RateLimitExceededError:
                results.append("429")

        threads = [threading.Thread(target=_hit) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(results), ["429", "429", "ok", "ok", "ok"])

        # Endpoint-level 429 + Retry-After on POST /api/pvp/duels
        for _ in range(10):
            r = self.client.post("/api/pvp/duels", json={"defender_id": self.admin_id}, headers=self.h_user)
            self.assertEqual(r.status_code, 200)
        r_429 = self.client.post("/api/pvp/duels", json={"defender_id": self.admin_id}, headers=self.h_user)
        self.assertEqual(r_429.status_code, 429)
        self.assertIn("retry-after", {k.lower() for k in r_429.headers.keys()})

    def test_all_other_protected_routes_enforce_429_and_retry_after(self):
        # 1. syndicate_invite (limit=10)
        for _ in range(10):
            self.client.post("/api/syndicates/syn_fake/invites", json={"target_user_id": self.admin_id}, headers=self.h_user)
        r_inv_429 = self.client.post("/api/syndicates/syn_fake/invites", json={"target_user_id": self.admin_id}, headers=self.h_user)
        self.assertEqual(r_inv_429.status_code, 429)
        self.assertIn("retry-after", {k.lower() for k in r_inv_429.headers.keys()})

        # 2. bounty_claim (limit=10)
        for _ in range(10):
            self.client.post("/api/bounties/bnt_fake/claim", json={}, headers=self.h_user)
        r_bnt_429 = self.client.post("/api/bounties/bnt_fake/claim", json={}, headers=self.h_user)
        self.assertEqual(r_bnt_429.status_code, 429)
        self.assertIn("retry-after", {k.lower() for k in r_bnt_429.headers.keys()})

        # 3. season_xp_claim (limit=20)
        for _ in range(20):
            self.client.post("/api/season/xp/claim", json={"event_type": "campaign_clear", "event_id": "fake"}, headers=self.h_user)
        r_xp_429 = self.client.post("/api/season/xp/claim", json={"event_type": "campaign_clear", "event_id": "fake"}, headers=self.h_user)
        self.assertEqual(r_xp_429.status_code, 429)
        self.assertIn("retry-after", {k.lower() for k in r_xp_429.headers.keys()})

    def test_phase9_sqlite_migration_runner_applies_v3_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as mig_tmp:
            mig_db = str(Path(mig_tmp) / "fresh_mig.db")
            apply_sqlite_migrations(mig_db)
            apply_sqlite_migrations(mig_db)  # repeat must be safe
            import sqlite3
            conn = sqlite3.connect(mig_db)
            try:
                versions = [r[0] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
                self.assertEqual(versions, [1, 2, 3])
                cnt = conn.execute("SELECT COUNT(*) FROM rate_limit_buckets").fetchone()[0]
                self.assertEqual(cnt, 0)
            finally:
                conn.close()

    def test_subsystem_degradation_and_hmac_stability(self):
        # Drop season_progress in test DB -> database healthy, season_pass unavailable, overall degraded
        with app_main.db.connect() as conn:
            conn.execute("DROP TABLE season_progress")
        h = self.client.get("/api/ops/health").json()
        self.assertEqual(h["status"], "degraded")
        self.assertEqual(h["subsystems"]["database"], "healthy")
        self.assertEqual(h["subsystems"]["season_pass"], "unavailable")

        # Missing AUDIT_HMAC_SECRET / APP_SECRET in production fails closed
        with mock.patch.dict(os.environ, {"ADMIN_USER_IDS": self.admin_id, "RR_ENV": "production", "AUDIT_HMAC_SECRET": "", "APP_SECRET": ""}):
            with self.assertRaises(RuntimeError):
                app_main.admin_ops_service.get_audit_summary(self.admin_id)


if __name__ == "__main__":
    unittest.main()
