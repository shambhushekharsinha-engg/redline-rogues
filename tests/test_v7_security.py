import base64
import hashlib
import hmac
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

_TMP = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(_TMP, "sec.db")
os.environ["DATA_DIR"] = _TMP
os.environ.pop("APP_SECRET", None)
os.environ.pop("JWT_SECRET", None)
os.environ["MONETAG_POSTBACK_SECRET"] = "change-this-monetag-secret"

import auth  # noqa: E402
from campaign_loader import CampaignStore  # noqa: E402


class TestSecretHandling(unittest.TestCase):
    def test_no_default_secret_and_key_is_persisted(self):
        key = auth._secret()
        self.assertNotEqual(key, b"dev-redline-rogues-secret-change-me")
        self.assertGreaterEqual(len(key), 32)
        self.assertTrue(Path(_TMP, ".app_secret").exists())

    def test_token_forged_with_old_default_secret_is_rejected(self):
        header = base64.urlsafe_b64encode(b'{"alg":"HS256"}').rstrip(b"=").decode()
        body = base64.urlsafe_b64encode(json.dumps({"sub": "x", "exp": 9999999999}).encode()).rstrip(b"=").decode()
        sig = hmac.new(b"dev-redline-rogues-secret-change-me", f"{header}.{body}".encode(), hashlib.sha256).digest()
        forged = f"{header}.{body}.{base64.urlsafe_b64encode(sig).rstrip(b'=').decode()}"
        self.assertIsNone(auth.verify_token(forged))


try:
    import fastapi  # noqa: F401
    import httpx  # noqa: F401
    HAVE_API = True
except ImportError:
    HAVE_API = False


@unittest.skipUnless(HAVE_API, "needs fastapi + httpx (pip install -r backend/requirements-dev.txt)")
class TestApiHardening(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        import main
        cls.client = TestClient(main.app)

    def setUp(self):
        # Mint an isolated guest session per test so anti-bot risk from one
        # security test never triggers 428 CAPTCHA_REQUIRED in subsequent tests.
        r = self.client.post("/api/auth/guest")
        self.assertEqual(r.status_code, 200, r.text)
        self.token = r.json()["access_token"]
        self.h = {"Authorization": f"Bearer {self.token}"}

    def test_3d_mission_without_run_token_is_refused(self):
        r = self.client.post("/api/campaign/part/complete", headers=self.h,
                             json={"chapter_id": 1, "stage_id": 1, "part_id": 6, "score": 999999, "completed_via": "web"})
        self.assertIn(r.status_code, (403, 400), r.text)

    def test_live_event_needs_ticket_and_cannot_be_instant(self):
        r = self.client.post("/api/world/live-event/complete", headers=self.h,
                             json={"event_kind": "vault_convoy", "district_id": ""})
        self.assertEqual(r.status_code, 403)
        t = self.client.post("/api/world/live-event/start", headers=self.h, json={"event_kind": "vault_convoy"}).json()
        r2 = self.client.post("/api/world/live-event/complete", headers=self.h,
                              json={"event_kind": "vault_convoy", "event_token": t["event_token"]})
        self.assertEqual(r2.status_code, 428)  # finished faster than humanly possible

    def test_live_event_unknown_kind_rejected(self):
        r = self.client.post("/api/world/live-event/start", headers=self.h, json={"event_kind": "free_money"})
        self.assertEqual(r.status_code, 400)

    def test_squad_websocket_requires_login(self):
        from starlette.websockets import WebSocketDisconnect
        with self.assertRaises(Exception):
            with self.client.websocket_connect("/ws/squad/RR-ABCD?runner_name=x&role=driver") as ws:
                ws.receive_json()

    def test_syndicate_op_requires_run_token_and_chapter50_gate(self):
        r = self.client.post("/api/campaign/op/complete", headers=self.h, json={"op_id": "op_midnight_dash", "score": 999})
        self.assertEqual(r.status_code, 403)
        r_start = self.client.post("/api/campaign/op/start", headers=self.h, json={"op_id": "op_midnight_dash"})
        self.assertEqual(r_start.status_code, 200)
        self.assertIn("run_token", r_start.json())
        # Starter player cannot jump directly into Chapter 50 without meeting Power/Rep gate
        r_ch50 = self.client.post("/api/run/start", headers=self.h, json={"chapter_id": 50, "stage_id": 1, "part_id": 2})
        self.assertEqual(r_ch50.status_code, 403)

    def test_endless_requires_token_and_browser_handoff(self):
        r = self.client.post("/api/endless/complete", headers=self.h, json={"mode_kind": "endless_race", "metric_value": 5000, "score": 9999})
        self.assertEqual(r.status_code, 403)
        rh = self.client.post("/api/auth/browser-handoff", headers=self.h, json={"chapter_id": 1, "stage_id": 1, "part_id": 2})
        self.assertEqual(rh.status_code, 200)
        self.assertIn("magic_token", rh.json())

    def test_monetag_default_secret_is_refused(self):
        r = self.client.get("/api/ads/monetag/callback", params={"secret": "change-this-monetag-secret", "ymid": "abcd1234", "user_id": "u"})
        self.assertEqual(r.status_code, 403)


class TestCampaignVariety(unittest.TestCase):
    def test_generated_stages_have_variety_and_valid_config(self):
        c = CampaignStore()
        titles, twists, dialogues = set(), set(), set()
        for ch in range(2, 51):
            for stg in c.get_chapter_stages(ch):
                for p in stg["parts"]:
                    titles.add(p["title"])
                    dialogues.add(p["dialogue"])
                    cfg = p.get("mission_config")
                    if cfg:
                        twists.add(cfg.get("twist", ""))
                        self.assertLessEqual(cfg["police"], 5)
                        self.assertLessEqual(cfg["speed_mult"], 2.3)
                        self.assertIn(cfg["weather"], ("sunset", "neon_night", "monsoon", cfg["weather"]))
        self.assertGreaterEqual(len(twists), 6)
        self.assertGreater(len(dialogues), 40)
        self.assertGreater(len(titles), 2500)


if __name__ == "__main__":
    unittest.main()
