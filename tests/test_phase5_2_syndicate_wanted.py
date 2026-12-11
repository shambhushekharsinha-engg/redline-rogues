import sys
import tempfile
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
from database import Database  # noqa: E402
from syndicate_wanted import BountyService, SyndicateService, WantedService  # noqa: E402


class TestPhase52SyndicateAndWanted(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "phase52_test.db"
        self.orig_db = app_main.db
        self.orig_syn = app_main.syndicate_service
        self.orig_wan = app_main.wanted_service
        self.orig_bnt = app_main.bounty_service

        app_main.db = Database(str(self.db_path))
        app_main.syndicate_service = SyndicateService(app_main.db)
        app_main.wanted_service = WantedService(app_main.db)
        app_main.bounty_service = BountyService(app_main.db, app_main.wanted_service)
        self.client = TestClient(app_main.app)

        self.u1 = "u52_leader"
        self.u2 = "u52_member"
        self.u3 = "u52_hunter"
        with app_main.db.connect() as conn:
            for uid, name in [(self.u1, "Leader52"), (self.u2, "Member52"), (self.u3, "Hunter52")]:
                conn.execute(
                    "INSERT INTO users (user_id, runner_name, coins, rep_points, created_at, last_seen_at) VALUES (?, ?, 500, 0, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')",
                    (uid, name),
                )
        self.h1 = {"Authorization": f"Bearer {create_token({'sub': self.u1})}"}
        self.h2 = {"Authorization": f"Bearer {create_token({'sub': self.u2})}"}
        self.h3 = {"Authorization": f"Bearer {create_token({'sub': self.u3})}"}

    def tearDown(self):
        app_main.db = self.orig_db
        app_main.syndicate_service = self.orig_syn
        app_main.wanted_service = self.orig_wan
        app_main.bounty_service = self.orig_bnt
        self._tmp.cleanup()

    def test_syndicate_lifecycle_permissions_leadership_and_contributions(self):
        # Create syndicate
        r_syn = self.client.post("/api/syndicates", json={"name": "Apex Crew", "description": "Test"}, headers=self.h1)
        self.assertEqual(r_syn.status_code, 200)
        syn_id = r_syn.json()["syndicate_id"]

        # Duplicate name (case-insensitive) rejected
        r_dup = self.client.post("/api/syndicates", json={"name": "  apex   crew "}, headers=self.h2)
        self.assertEqual(r_dup.status_code, 400)

        # Invite u2 and accept
        r_inv = self.client.post(f"/api/syndicates/{syn_id}/invites", json={"target_user_id": self.u2}, headers=self.h1)
        self.assertEqual(r_inv.status_code, 200)
        inv_id = r_inv.json()["invite_id"]

        r_acc = self.client.post(f"/api/syndicates/invites/{inv_id}/accept", headers=self.h2)
        self.assertEqual(r_acc.status_code, 200)

        # Leader cannot leave without transferring leadership
        r_leave_fail = self.client.post(f"/api/syndicates/{syn_id}/leave", headers=self.h1)
        self.assertEqual(r_leave_fail.status_code, 400)

        # Member cannot kick leader
        r_kick_fail = self.client.post(f"/api/syndicates/{syn_id}/members/{self.u1}/kick", headers=self.h2)
        self.assertEqual(r_kick_fail.status_code, 403)

        # Transfer leadership to u2
        r_tr = self.client.post(f"/api/syndicates/{syn_id}/leadership/transfer", json={"new_leader_id": self.u2}, headers=self.h1)
        self.assertEqual(r_tr.status_code, 200)
        self.assertEqual(r_tr.json()["leader_id"], self.u2)

        # Contribution & level calculation + idempotency
        c1 = app_main.syndicate_service.record_contribution(self.u2, 600, "heist_assist", "idem_1")
        self.assertEqual(c1["level"], 2)
        c_dup = app_main.syndicate_service.record_contribution(self.u2, 600, "heist_assist", "idem_1")
        self.assertIsNone(c_dup)

    def test_wanted_incidents_decay_and_bounty_settlement(self):
        # Record server-authoritative incident
        st = app_main.wanted_service.record_incident(self.u1, "heist_completed", "inc_ref_1")
        self.assertGreaterEqual(st["wanted_level"], 1)
        self.assertGreater(st["bounty_amount"], 0)

        # Duplicate incident ref_id is ignored safely
        st2 = app_main.wanted_service.record_incident(self.u1, "heist_completed", "inc_ref_1")
        self.assertEqual(st2["heat_points"], st["heat_points"])

        # Self-bounty rejected
        r_self = self.client.post("/api/bounties/accept", json={"target_user_id": self.u1}, headers=self.h1)
        self.assertEqual(r_self.status_code, 400)

        # Hunter u3 accepts contract
        r_acc = self.client.post("/api/bounties/accept", json={"target_user_id": self.u1}, headers=self.h3)
        self.assertEqual(r_acc.status_code, 200)
        cid = r_acc.json()["contract_id"]

        # Duplicate active contract rejected
        r_dup = self.client.post("/api/bounties/accept", json={"target_user_id": self.u1}, headers=self.h3)
        self.assertEqual(r_dup.status_code, 400)

        # Claim without verified combat evidence is gated (400)
        r_gated = self.client.post(f"/api/bounties/{cid}/claim", json={}, headers=self.h3)
        self.assertEqual(r_gated.status_code, 400)

        # Claim with verified combat evidence succeeds atomically + idempotent replay
        r_claim = self.client.post(f"/api/bounties/{cid}/claim", json={"combat_evidence": "pvp_verified_match_99"}, headers=self.h3)
        self.assertEqual(r_claim.status_code, 200)
        self.assertFalse(r_claim.json()["idempotent_replay"])

        r_replay = self.client.post(f"/api/bounties/{cid}/claim", json={"combat_evidence": "pvp_verified_match_99"}, headers=self.h3)
        self.assertEqual(r_replay.status_code, 200)
        self.assertTrue(r_replay.json()["idempotent_replay"])

        # Wanted status cleared
        w_after = self.client.get("/api/wanted/me", headers=self.h1).json()
        self.assertEqual(w_after["wanted_level"], 0)

        # Deterministic UTC decay
        app_main.wanted_service.record_incident(self.u2, "pvp_takedown", "inc_ref_decay")
        future = datetime.now(timezone.utc) + timedelta(hours=30)
        with mock.patch("syndicate_wanted._utc_now", return_value=future):
            w_decayed = app_main.wanted_service.get_wanted_status(self.u2)
            self.assertEqual(w_decayed["wanted_level"], 0)


if __name__ == "__main__":
    unittest.main()
