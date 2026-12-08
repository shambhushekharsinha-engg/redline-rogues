"""Stage 3C tests for refresh-token issuance, rotation, retry grace, reuse detection, and revocation."""
import sys
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import main  # noqa: E402
from refresh_sessions import RETRY_GRACE, RefreshSessionError  # noqa: E402


class TestRefreshSessionsStage3C(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(main.app)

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
        self.assertTrue(first_tok)

        r_ref = client.post("/api/auth/refresh")
        self.assertEqual(r_ref.status_code, 200, r_ref.text)
        body = r_ref.json()
        self.assertTrue(body["access_token"])
        second_tok = client.cookies.get("rr_refresh_token")
        self.assertNotEqual(first_tok, second_tok)

        # New access token works on authenticated endpoint
        r_prof = client.get("/api/v15/profile", headers={"Authorization": f"Bearer {body['access_token']}"})
        self.assertEqual(r_prof.status_code, 200)

    def test_retry_within_grace_period_returns_same_rotated_token(self):
        client = TestClient(main.app)
        r = client.post("/api/auth/guest")
        self.assertEqual(r.status_code, 200)
        t1 = client.cookies.get("rr_refresh_token")

        rot1 = main.refresh_store.rotate(t1)
        rot2 = main.refresh_store.rotate(t1)
        self.assertTrue(rot2["retry_grace"])
        self.assertEqual(rot1["refresh_token"], rot2["refresh_token"])

    def test_reuse_after_grace_period_revokes_entire_family(self):
        client = TestClient(main.app)
        r = client.post("/api/auth/guest")
        self.assertEqual(r.status_code, 200)
        t1 = client.cookies.get("rr_refresh_token")

        rot1 = main.refresh_store.rotate(t1)
        t2 = rot1["refresh_token"]

        # Replay t1 after grace window expires -> revokes family
        future = datetime.now(timezone.utc) + RETRY_GRACE + timedelta(seconds=5)
        with self.assertRaises(RefreshSessionError) as ctx:
            main.refresh_store.rotate(t1, now_override=future)
        self.assertEqual(ctx.exception.code, "REFRESH_TOKEN_REUSED")

        # Latest token t2 in the same family must now also be revoked
        with self.assertRaises(RefreshSessionError) as ctx2:
            main.refresh_store.rotate(t2)
        self.assertEqual(ctx2.exception.code, "REFRESH_TOKEN_REVOKED")

    def test_logout_revokes_session_and_rejects_subsequent_refresh(self):
        client = TestClient(main.app)
        r = client.post("/api/auth/guest")
        self.assertEqual(r.status_code, 200)
        t1 = client.cookies.get("rr_refresh_token")

        r_out = client.post("/api/auth/logout")
        self.assertEqual(r_out.status_code, 200)
        self.assertTrue(r_out.json()["ok"])

        # Subsequent refresh fails (cookie cleared, and token itself is revoked)
        self.assertEqual(client.post("/api/auth/refresh").status_code, 401)
        with self.assertRaises(RefreshSessionError) as ctx:
            main.refresh_store.rotate(t1)
        self.assertEqual(ctx.exception.code, "REFRESH_TOKEN_REVOKED")


if __name__ == "__main__":
    unittest.main()
