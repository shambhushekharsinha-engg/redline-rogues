"""Stage 3B tests for /api/v15/profile cloud-save endpoints."""
import os
import sys
import unittest
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import main  # noqa: E402
from cloud_save_sqlite import DEFAULT_SAVE  # noqa: E402


class TestCloudSaveApiStage3B(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(main.app)

    def _mint_guest(self):
        r = self.client.post("/api/auth/guest", json={"runner_name": f"Cloud-{uuid.uuid4().hex[:6]}"})
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        tok = data.get("access_token") or data["token"]
        uid = main.verify_token(tok)["sub"]
        return uid, {"Authorization": f"Bearer {tok}"}

    def test_auth_required_and_invalid_token_rejected(self):
        for method, path, body in (
            ("GET", "/api/v15/profile", None),
            ("POST", "/api/v15/profile/initialize", {"request_id": str(uuid.uuid4())}),
            ("POST", "/api/v15/profile/import-legacy", {"request_id": str(uuid.uuid4()), "browser_save": dict(DEFAULT_SAVE)}),
            ("PUT", "/api/v15/profile/browser-save", {"request_id": str(uuid.uuid4()), "expected_version": 1, "browser_save": dict(DEFAULT_SAVE)}),
        ):
            r_missing = self.client.request(method, path, json=body)
            self.assertEqual(r_missing.status_code, 401)
            r_bad = self.client.request(method, path, json=body, headers={"Authorization": "Bearer invalid.jwt.token"})
            self.assertEqual(r_bad.status_code, 401)

    def test_get_profile_returns_null_without_auto_initializing(self):
        uid, headers = self._mint_guest()
        r = self.client.get("/api/v15/profile", headers=headers)
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["profile"]["user_id"], uid)
        self.assertIsNone(body["browser_save"])

    def test_initialize_idempotent_retry_and_conflict(self):
        _, headers = self._mint_guest()
        rid = str(uuid.uuid4())
        r1 = self.client.post("/api/v15/profile/initialize", json={"request_id": rid}, headers=headers)
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()["accepted_version"], 1)
        self.assertEqual(r1.json()["browser_save"]["trustStatus"], "unverified_browser")

        r2 = self.client.post("/api/v15/profile/initialize", json={"request_id": rid}, headers=headers)
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(r2.json()["idempotent_replay"])

        r_conflict = self.client.post(
            "/api/v15/profile/import-legacy",
            json={"request_id": rid, "browser_save": dict(DEFAULT_SAVE)},
            headers=headers,
        )
        self.assertEqual(r_conflict.status_code, 409)

    def test_legacy_import_validation_and_no_silent_overwrite(self):
        _, headers = self._mint_guest()
        bad_save = dict(DEFAULT_SAVE)
        bad_save["cash"] = -50
        r_bad = self.client.post(
            "/api/v15/profile/import-legacy",
            json={"request_id": str(uuid.uuid4()), "browser_save": bad_save},
            headers=headers,
        )
        self.assertEqual(r_bad.status_code, 400)

        legacy = dict(DEFAULT_SAVE)
        legacy["cash"] = 8800
        r_ok = self.client.post(
            "/api/v15/profile/import-legacy",
            json={"request_id": str(uuid.uuid4()), "browser_save": legacy},
            headers=headers,
        )
        self.assertEqual(r_ok.status_code, 200)
        self.assertEqual(r_ok.json()["browser_save"]["cash"], 8800)

        # Second import must not silently overwrite existing save
        r_dup = self.client.post(
            "/api/v15/profile/import-legacy",
            json={"request_id": str(uuid.uuid4()), "browser_save": dict(DEFAULT_SAVE)},
            headers=headers,
        )
        self.assertEqual(r_dup.status_code, 409)

    def test_snapshot_update_optimistic_concurrency_and_user_isolation(self):
        _, headers_a = self._mint_guest()
        _, headers_b = self._mint_guest()

        self.client.post("/api/v15/profile/initialize", json={"request_id": str(uuid.uuid4())}, headers=headers_a)
        prof_before = self.client.get("/api/v15/profile", headers=headers_a).json()["profile"]

        upd = dict(DEFAULT_SAVE)
        upd["cash"] = 12345
        r_upd = self.client.put(
            "/api/v15/profile/browser-save",
            json={"request_id": str(uuid.uuid4()), "expected_version": 1, "browser_save": upd},
            headers=headers_a,
        )
        self.assertEqual(r_upd.status_code, 200)
        self.assertEqual(r_upd.json()["accepted_version"], 2)
        self.assertEqual(r_upd.json()["browser_save"]["trustStatus"], "unverified_browser")

        # Stale version -> 409
        r_stale = self.client.put(
            "/api/v15/profile/browser-save",
            json={"request_id": str(uuid.uuid4()), "expected_version": 1, "browser_save": upd},
            headers=headers_a,
        )
        self.assertEqual(r_stale.status_code, 409)

        # User B remains isolated (no save) and backend coins/rep_points untouched
        self.assertIsNone(self.client.get("/api/v15/profile", headers=headers_b).json()["browser_save"])
        prof_after = self.client.get("/api/v15/profile", headers=headers_a).json()["profile"]
        self.assertEqual(prof_before["coins"], prof_after["coins"])
        self.assertEqual(prof_before["rep_points"], prof_after["rep_points"])

    def test_oversized_payload_rejected_and_db_unavailable_returns_503(self):
        from unittest import mock
        _, headers = self._mint_guest()
        huge = dict(DEFAULT_SAVE)
        huge["completedParts"] = {f"1_{i}": 3 for i in range(10000)}
        r_big = self.client.post(
            "/api/v15/profile/import-legacy",
            json={"request_id": str(uuid.uuid4()), "browser_save": huge},
            headers=headers,
        )
        self.assertEqual(r_big.status_code, 413)

        with mock.patch.object(main.cloud_save_store, "initialize", side_effect=RuntimeError("db down")):
            r_503 = self.client.post(
                "/api/v15/profile/initialize",
                json={"request_id": str(uuid.uuid4())},
                headers=headers,
            )
            self.assertEqual(r_503.status_code, 503)
            self.assertNotIn("Traceback", r_503.text)

        with mock.patch.object(main.cloud_save_store, "import_legacy", side_effect=RuntimeError("db down")):
            r_imp_503 = self.client.post(
                "/api/v15/profile/import-legacy",
                json={"request_id": str(uuid.uuid4()), "browser_save": dict(DEFAULT_SAVE)},
                headers=headers,
            )
            self.assertEqual(r_imp_503.status_code, 503)
            self.assertNotIn("Traceback", r_imp_503.text)

        with mock.patch.object(main.cloud_save_store, "update_snapshot", side_effect=RuntimeError("db down")):
            r_upd_503 = self.client.put(
                "/api/v15/profile/browser-save",
                json={"request_id": str(uuid.uuid4()), "expected_version": 1, "browser_save": dict(DEFAULT_SAVE)},
                headers=headers,
            )
            self.assertEqual(r_upd_503.status_code, 503)
            self.assertNotIn("Traceback", r_upd_503.text)


if __name__ == "__main__":
    unittest.main()
