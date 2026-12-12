import sys
import tempfile
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402
import main as app_main  # noqa: E402
from auth import create_token  # noqa: E402
from database import Database  # noqa: E402
from season_prestige import SeasonPassService, SeasonPrestigeService  # noqa: E402
from syndicate_wanted import SyndicateService  # noqa: E402


class TestPhase54And55SeasonPrestige(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "phase5455_test.db"
        self.orig_db = app_main.db
        self.orig_syn = app_main.syndicate_service
        self.orig_prestige = app_main.season_prestige_service
        self.orig_season = app_main.season_pass_service

        app_main.db = Database(str(self.db_path))
        app_main.syndicate_service = SyndicateService(app_main.db)
        app_main.season_prestige_service = SeasonPrestigeService(app_main.db)
        app_main.season_pass_service = SeasonPassService(app_main.db)
        self.client = TestClient(app_main.app)

        self.u1 = "u54_leader"
        self.u2 = "u54_outsider"
        with app_main.db.connect() as conn:
            for uid, name in [(self.u1, "Leader54"), (self.u2, "Outsider54")]:
                conn.execute(
                    "INSERT INTO users (user_id, runner_name, coins, rep_points, created_at, last_seen_at) VALUES (?, ?, 500, 0, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')",
                    (uid, name),
                )
        self.h1 = {"Authorization": f"Bearer {create_token({'sub': self.u1})}"}
        self.h2 = {"Authorization": f"Bearer {create_token({'sub': self.u2})}"}

    def tearDown(self):
        app_main.db = self.orig_db
        app_main.syndicate_service = self.orig_syn
        app_main.season_prestige_service = self.orig_prestige
        app_main.season_pass_service = self.orig_season
        self._tmp.cleanup()

    def test_syndicate_leaderboard_and_milestone_claims(self):
        syn = self.client.post("/api/syndicates", json={"name": "Prestige Crew"}, headers=self.h1).json()
        syn_id = syn["syndicate_id"]

        # Level 1 syndicate cannot claim level 2 milestone
        self.assertEqual(self.client.post(f"/api/syndicates/{syn_id}/milestones/2/claim", headers=self.h1).status_code, 400)

        # Promote syndicate to level 2
        with app_main.db.connect() as conn:
            conn.execute("UPDATE syndicates SET level = 2, reputation = 500 WHERE syndicate_id = ?", (syn_id,))

        # Outsider cannot claim
        self.assertEqual(self.client.post(f"/api/syndicates/{syn_id}/milestones/2/claim", headers=self.h2).status_code, 403)

        # Active member claims once + idempotent replay
        r1 = self.client.post(f"/api/syndicates/{syn_id}/milestones/2/claim", headers=self.h1)
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()["payout_coins"], 500)
        self.assertFalse(r1.json()["idempotent_replay"])

        r2 = self.client.post(f"/api/syndicates/{syn_id}/milestones/2/claim", headers=self.h1)
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(r2.json()["idempotent_replay"])

        # Leaderboard returns Prestige Crew
        lb = self.client.get("/api/syndicates/leaderboard", headers=self.h1).json()["syndicates"]
        self.assertEqual(lb[0]["syndicate_id"], syn_id)

    def test_season_pass_xp_requires_verified_gameplay_event_and_is_idempotent(self):
        # Forged event rejected (403)
        self.assertEqual(
            self.client.post("/api/season/xp/claim", json={"event_type": "campaign_clear", "event_id": "forged_ev"}, headers=self.h1).status_code,
            403,
        )

        # Seed genuine campaign_clear event
        with app_main.db.connect() as conn:
            conn.execute(
                "INSERT INTO gameplay_events (event_id, user_id, event_type, source_ref, created_at) VALUES ('ev_s55_1', ?, 'campaign_clear', 'ch1_st1_p1', '2026-01-01T00:00:00Z')",
                (self.u1,),
            )

        r_xp = self.client.post("/api/season/xp/claim", json={"event_type": "campaign_clear", "event_id": "ev_s55_1"}, headers=self.h1)
        self.assertEqual(r_xp.status_code, 200)
        self.assertEqual(r_xp.json()["season_xp"], 100)
        self.assertFalse(r_xp.json()["idempotent_replay"])

        # Replay returns same XP without double-awarding
        r_rep = self.client.post("/api/season/xp/claim", json={"event_type": "campaign_clear", "event_id": "ev_s55_1"}, headers=self.h1)
        self.assertEqual(r_rep.status_code, 200)
        self.assertEqual(r_rep.json()["season_xp"], 100)
        self.assertTrue(r_rep.json()["idempotent_replay"])


if __name__ == "__main__":
    unittest.main()
