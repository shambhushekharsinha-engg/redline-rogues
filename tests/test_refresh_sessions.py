"""Stage 3C tests for refresh-token issuance, AES-256-GCM retry grace, Origin CSRF, logout-all, expiry, and PostgreSQL concurrency."""
import os
import secrets
import sys
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import main  # noqa: E402
from auth import create_magic_link_token  # noqa: E402
from db_backend import open_connection  # noqa: E402
from refresh_sessions import (  # noqa: E402
    ABSOLUTE_TTL,
    IDLE_TTL,
    RETRY_GRACE,
    RefreshSessionError,
    RefreshSessionStore,
    _hash_token,
)

TRUSTED_ORIGIN = {"Origin": "http://testserver"}


class TestRefreshSessionsStage3C(unittest.TestCase):
    def test_guest_login_sets_httponly_cookie_and_refresh_rotates(self):
        client = TestClient(main.app)
        r = client.post("/api/auth/guest")
        self.assertEqual(r.status_code, 200)
        set_cookie = r.headers.get("set-cookie", "")
        self.assertIn("rr_refresh_token=", set_cookie)
        self.assertIn("HttpOnly", set_cookie)
        self.assertIn("Path=/api/auth", set_cookie)
        self.assertIn("SameSite=lax", set_cookie)

        first_tok = client.cookies.get("rr_refresh_token")
        r_ref = client.post("/api/auth/refresh", headers=TRUSTED_ORIGIN)
        self.assertEqual(r_ref.status_code, 200, r_ref.text)
        body = r_ref.json()
        self.assertTrue(body["access_token"])
        self.assertNotEqual(first_tok, client.cookies.get("rr_refresh_token"))

        r_prof = client.get("/api/v15/profile", headers={"Authorization": f"Bearer {body['access_token']}"})
        self.assertEqual(r_prof.status_code, 200)

    def test_origin_validation_blocks_missing_and_untrusted_origins(self):
        client = TestClient(main.app)
        client.post("/api/auth/guest")
        self.assertEqual(client.post("/api/auth/refresh").status_code, 403)
        self.assertEqual(client.post("/api/auth/refresh", headers={"Origin": "https://evil.example"}).status_code, 403)
        self.assertEqual(client.post("/api/auth/logout").status_code, 403)
        self.assertEqual(client.post("/api/auth/logout", headers={"Origin": "https://evil.example"}).status_code, 403)

    def test_production_cookie_has_secure_flag(self):
        client = TestClient(main.app)
        with mock.patch.dict(os.environ, {"RR_ENV": "production"}):
            r = client.post("/api/auth/guest")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Secure", r.headers.get("set-cookie", ""))

    def test_retry_grace_aes_gcm_tamper_rejected_and_key_rotation(self):
        k1 = secrets.token_bytes(32).hex()
        k2 = secrets.token_bytes(32).hex()
        client = TestClient(main.app)
        with mock.patch.dict(os.environ, {"REFRESH_ENCRYPTION_KEYS": f"k1:{k1}", "REFRESH_ENCRYPTION_KEY_ID": "k1"}):
            client.post("/api/auth/guest")
            t1 = client.cookies.get("rr_refresh_token")
            rot1 = main.refresh_store.rotate(t1)

        # Rotate active key to k2 while keeping k1 in keyring -> k1 ciphertext still decrypts
        with mock.patch.dict(os.environ, {"REFRESH_ENCRYPTION_KEYS": f"k1:{k1},k2:{k2}", "REFRESH_ENCRYPTION_KEY_ID": "k2"}):
            rot2 = main.refresh_store.rotate(t1)
            self.assertTrue(rot2["retry_grace"])
            self.assertEqual(rot1["refresh_token"], rot2["refresh_token"])

            # Tamper with retry_ciphertext -> AES-GCM InvalidTag fails closed
            with open_connection(main.db._target) as conn:
                conn.execute(
                    "UPDATE auth_refresh_sessions SET retry_ciphertext=? WHERE refresh_token_hash=?",
                    (b"tampered-ciphertext-bytes", _hash_token(t1)),
                )
            with self.assertRaises(RefreshSessionError) as ctx:
                main.refresh_store.rotate(t1)
            self.assertEqual(ctx.exception.code, "REFRESH_RETRY_INVALID")

    def test_reuse_and_expired_rotated_token_reuse_revoke_family(self):
        client = TestClient(main.app)
        client.post("/api/auth/guest")
        t1 = client.cookies.get("rr_refresh_token")
        t2 = main.refresh_store.rotate(t1)["refresh_token"]

        # Replay t1 after both grace window AND idle expiry -> must still revoke family!
        far_future = datetime.now(timezone.utc) + IDLE_TTL + timedelta(hours=1)
        with self.assertRaises(RefreshSessionError) as ctx:
            main.refresh_store.rotate(t1, now_override=far_future)
        self.assertEqual(ctx.exception.code, "REFRESH_TOKEN_REUSED")

        with self.assertRaises(RefreshSessionError) as ctx2:
            main.refresh_store.rotate(t2)
        self.assertEqual(ctx2.exception.code, "REFRESH_TOKEN_REVOKED")

    def test_idle_and_absolute_expiry_boundaries(self):
        client = TestClient(main.app)
        client.post("/api/auth/guest")
        t1 = client.cookies.get("rr_refresh_token")
        with self.assertRaises(RefreshSessionError) as ctx1:
            main.refresh_store.rotate(t1, now_override=datetime.now(timezone.utc) + IDLE_TTL + timedelta(seconds=1))
        self.assertEqual(ctx1.exception.code, "REFRESH_TOKEN_EXPIRED")

        client2 = TestClient(main.app)
        client2.post("/api/auth/guest")
        t2 = client2.cookies.get("rr_refresh_token")
        with self.assertRaises(RefreshSessionError) as ctx2:
            main.refresh_store.rotate(t2, now_override=datetime.now(timezone.utc) + ABSOLUTE_TTL + timedelta(seconds=1))
        self.assertEqual(ctx2.exception.code, "REFRESH_TOKEN_EXPIRED")

    def test_logout_and_logout_all_revoke_sessions(self):
        client1 = TestClient(main.app)
        r1 = client1.post("/api/auth/guest")
        tok = r1.json()["access_token"]
        uid = main.verify_token(tok)["sub"]
        t_fam1 = client1.cookies.get("rr_refresh_token")

        # Issue a second session family for the same user
        t_fam2 = main.refresh_store.issue(uid, "guest")["refresh_token"]

        r_all = client1.post("/api/auth/logout-all", headers={"Authorization": f"Bearer {tok}"})
        self.assertEqual(r_all.status_code, 200)
        self.assertGreaterEqual(r_all.json()["revoked_sessions"], 2)

        with self.assertRaises(RefreshSessionError):
            main.refresh_store.rotate(t_fam1)
        with self.assertRaises(RefreshSessionError):
            main.refresh_store.rotate(t_fam2)

    def test_magic_link_and_transfer_code_issue_refresh_cookies(self):
        client = TestClient(main.app)
        r_g = client.post("/api/auth/guest")
        access = r_g.json()["access_token"]
        uid = main.verify_token(access)["sub"]

        # Magic-link flow
        c_ml = TestClient(main.app)
        ml_tok = create_magic_link_token(uid)
        r_ml = c_ml.post("/api/auth/magic-link", json={"token": ml_tok})
        self.assertEqual(r_ml.status_code, 200)
        self.assertTrue(c_ml.cookies.get("rr_refresh_token"))

        # Transfer-code redeem flow
        r_tc_gen = client.post("/api/auth/transfer-code/generate", headers={"Authorization": f"Bearer {access}"})
        self.assertEqual(r_tc_gen.status_code, 200)
        c_tc = TestClient(main.app)
        r_tc = c_tc.post("/api/auth/transfer-code/redeem", json={"code": r_tc_gen.json()["transfer_code"]})
        self.assertEqual(r_tc.status_code, 200)
        self.assertTrue(c_tc.cookies.get("rr_refresh_token"))

    def test_banned_and_deleted_user_refresh_returns_403_and_revokes_family(self):
        # Banned user
        c1 = TestClient(main.app)
        r1 = c1.post("/api/auth/guest")
        uid1 = main.verify_token(r1.json()["access_token"])["sub"]
        t1 = c1.cookies.get("rr_refresh_token")
        with main.db.connect() as conn:
            conn.execute("UPDATE users SET is_banned=1 WHERE user_id=?", (uid1,))
        r_ban = c1.post("/api/auth/refresh", headers=TRUSTED_ORIGIN)
        self.assertEqual(r_ban.status_code, 403)
        with self.assertRaises(RefreshSessionError) as ctx1:
            main.refresh_store.rotate(t1)
        self.assertEqual(ctx1.exception.code, "REFRESH_TOKEN_REVOKED")

        # Deleted user
        c2 = TestClient(main.app)
        r2 = c2.post("/api/auth/guest")
        uid2 = main.verify_token(r2.json()["access_token"])["sub"]
        t2 = c2.cookies.get("rr_refresh_token")
        with main.db.connect() as conn:
            conn.execute("DELETE FROM users WHERE user_id=?", (uid2,))
        r_del = c2.post("/api/auth/refresh", headers=TRUSTED_ORIGIN)
        self.assertIn(r_del.status_code, (401, 403))
        with self.assertRaises(RefreshSessionError):
            main.refresh_store.rotate(t2)

    def test_refresh_db_outage_during_rotate_and_lookup_returns_503_and_recovers(self):
        client = TestClient(main.app)
        client.post("/api/auth/guest")

        with mock.patch.object(main.refresh_store, "rotate", side_effect=RuntimeError("db down")):
            r_503 = client.post("/api/auth/refresh", headers=TRUSTED_ORIGIN)
            self.assertEqual(r_503.status_code, 503)
            self.assertNotIn("Traceback", r_503.text)

        # DB failure during account-status lookup after rotation -> 503, but rotated cookie is delivered & recoverable
        with mock.patch.object(main.db, "connect", side_effect=RuntimeError("lookup down")):
            r_lookup_503 = client.post("/api/auth/refresh", headers=TRUSTED_ORIGIN)
            self.assertEqual(r_lookup_503.status_code, 503)
            self.assertNotIn("access_token", r_lookup_503.text)
            self.assertIn("rr_refresh_token=", r_lookup_503.headers.get("set-cookie", ""))

        # Subsequent refresh with the delivered rotated cookie succeeds
        r_ok = client.post("/api/auth/refresh", headers=TRUSTED_ORIGIN)
        self.assertEqual(r_ok.status_code, 200)
        self.assertTrue(r_ok.json().get("access_token"))

    def test_banned_user_revoke_db_outage_returns_503_with_cookie_and_retries_to_403(self):
        client = TestClient(main.app)
        reg = client.post("/api/auth/guest")
        self.assertEqual(reg.status_code, 200)
        user_id = main.verify_token(reg.json()["access_token"])["sub"]
        with main.db.connect() as conn:
            conn.execute("UPDATE users SET is_banned=1 WHERE user_id=?", (user_id,))

        with unittest.mock.patch.object(main.refresh_store, "revoke", side_effect=RuntimeError("db down")):
            r_503 = client.post("/api/auth/refresh", headers=TRUSTED_ORIGIN)
        self.assertEqual(r_503.status_code, 503)
        self.assertNotIn("access_token", r_503.json())
        self.assertIn("rr_refresh_token=", r_503.headers.get("set-cookie", ""))

        # Subsequent retry without DB outage revokes the session and rejects with 403
        r_403 = client.post("/api/auth/refresh", headers=TRUSTED_ORIGIN)
        self.assertEqual(r_403.status_code, 403)
        self.assertNotIn("access_token", r_403.json())
        r_after = client.post("/api/auth/refresh", headers=TRUSTED_ORIGIN)
        self.assertEqual(r_after.status_code, 401)


@unittest.skipUnless(os.getenv("TEST_POSTGRES_URL"), "TEST_POSTGRES_URL not set; skipping live PostgreSQL refresh tests")
class TestPostgresRefreshSessions(unittest.TestCase):
    def setUp(self):
        from database import Database
        self.pg_url = os.environ["TEST_POSTGRES_URL"]
        self.db = Database(self.pg_url)
        self.store = RefreshSessionStore(self.pg_url)
        self.user_id = f"pg_ref_{uuid.uuid4().hex[:12]}"
        now = "2026-01-01T00:00:00Z"
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO users(user_id, runner_name, coins, rep_points, created_at, last_seen_at) VALUES(?,?,0,0,?,?) ON CONFLICT (user_id) DO NOTHING",
                (self.user_id, f"PgRef-{self.user_id[:6]}", now, now),
            )

    def test_concurrent_postgres_refresh_returns_same_replacement_token(self):
        t1 = self.store.issue(self.user_id, "guest")["refresh_token"]

        def do_rotate(_):
            return self.store.rotate(t1)["refresh_token"]

        with ThreadPoolExecutor(max_workers=2) as pool:
            tokens = list(pool.map(do_rotate, (1, 2)))
        self.assertEqual(len(tokens), 2)
        self.assertEqual(tokens[0], tokens[1])
        self.assertNotEqual(tokens[0], t1)


if __name__ == "__main__":
    unittest.main()
