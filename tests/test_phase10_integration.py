import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402
import main as app_main  # noqa: E402
from auth import create_token  # noqa: E402
from database import Database  # noqa: E402
from season_prestige import SeasonPassService, SeasonPrestigeService  # noqa: E402
from syndicate_wanted import SyndicateService  # noqa: E402


class TestPhase10CrossSystemIntegration(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "phase10_test.db"
        self.orig_db = app_main.db
        self.orig_syn = app_main.syndicate_service
        self.orig_season = app_main.season_pass_service

        app_main.db = Database(str(self.db_path))
        app_main.syndicate_service = SyndicateService(app_main.db)
        app_main.season_pass_service = SeasonPassService(app_main.db)
        self.client = TestClient(app_main.app)

        self.u1 = "u10_player"
        with app_main.db.connect() as conn:
            conn.execute(
                "INSERT INTO users (user_id, runner_name, coins, rep_points, created_at, last_seen_at) VALUES (?, 'Runner10', 500, 0, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')",
                (self.u1,),
            )
        self.h1 = {"Authorization": f"Bearer {create_token({'sub': self.u1})}"}

    def tearDown(self):
        app_main.db = self.orig_db
        app_main.syndicate_service = self.orig_syn
        app_main.season_pass_service = self.orig_season
        self._tmp.cleanup()

    def test_campaign_completion_integrates_season_pass_and_syndicate_contribution(self):
        # Player creates a syndicate
        syn = self.client.post("/api/syndicates", json={"name": "Phase10 Crew"}, headers=self.h1).json()
        syn_id = syn["syndicate_id"]

        # Player starts and completes mission 1.1.1
        tok = self.client.post(
            "/api/run/start",
            json={"chapter_id": 1, "stage_id": 1, "part_id": 1},
            headers=self.h1,
        ).json()["run_token"]

        with mock.patch("main.audit_run_telemetry", return_value={"ok": True, "risk_delta": 0, "reasons": []}):
            r_comp = self.client.post(
                "/api/campaign/part/complete",
                json={"chapter_id": 1, "stage_id": 1, "part_id": 1, "run_token": tok, "score": 500},
                headers=self.h1,
            )
        self.assertEqual(r_comp.status_code, 200)
        body = r_comp.json()
        self.assertTrue(body["first_clear"])
        self.assertEqual(body["season_progress"]["season_xp"], 100)
        self.assertEqual(body["syndicate_contribution"]["syndicate_id"], syn_id)
        self.assertEqual(body["syndicate_contribution"]["reputation"], 50)

        # Replay with same token does not duplicate Season XP or Syndicate Reputation
        with mock.patch("main.audit_run_telemetry", return_value={"ok": True, "risk_delta": 0, "reasons": []}):
            r_rep = self.client.post(
                "/api/campaign/part/complete",
                json={"chapter_id": 1, "stage_id": 1, "part_id": 1, "run_token": tok, "score": 500},
                headers=self.h1,
            )
        self.assertEqual(r_rep.status_code, 200)
        self.assertTrue(r_rep.json().get("idempotent_replay"))
        self.assertEqual(self.client.get("/api/season/progress", headers=self.h1).json()["season_xp"], 100)
        self.assertEqual(self.client.get(f"/api/syndicates/{syn_id}", headers=self.h1).json()["reputation"], 50)


if __name__ == "__main__":
    unittest.main()
