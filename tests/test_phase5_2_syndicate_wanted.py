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
from database import Database  # noqa: E402
from syndicate_wanted import BountyService, CombatEvidenceVerifier, SyndicateService, WantedService  # noqa: E402


class _FakeTrustedCombatVerifier(CombatEvidenceVerifier):
    def __init__(self, valid_evidence: str):
        self.valid_evidence = valid_evidence

    def verify(self, evidence_ref, hunter_user_id, target_user_id, contract_id) -> bool:
        return evidence_ref == self.valid_evidence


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

        # Non-member u3 cannot view private member list or activity (403)
        self.assertEqual(self.client.get(f"/api/syndicates/{syn_id}/members", headers=self.h3).status_code, 403)
        self.assertEqual(self.client.get(f"/api/syndicates/{syn_id}/activity", headers=self.h3).status_code, 403)

        # Active member u2 can view member list and activity (200)
        self.assertEqual(self.client.get(f"/api/syndicates/{syn_id}/members", headers=self.h2).status_code, 200)
        self.assertEqual(self.client.get(f"/api/syndicates/{syn_id}/activity", headers=self.h2).status_code, 200)

        # Trusted contribution & level calculation + idempotency + unknown event rejection
        with self.assertRaises(ValueError):
            app_main.syndicate_service.record_trusted_contribution(self.u2, "arbitrary_client_event", "idem_bad")
        with self.assertRaises(PermissionError):
            app_main.syndicate_service.record_trusted_contribution(self.u2, "campaign_clear", "forged_event_id")
        with app_main.db.connect() as conn:
            conn.execute(
                "INSERT INTO gameplay_events (event_id, user_id, event_type, source_ref, created_at) VALUES (?, ?, 'campaign_clear', 'ch1_st1_p1', '2026-01-01T00:00:00Z')",
                ("idem_1", self.u2),
            )
        # Reusing a 'campaign_clear' event as unsupported 'syndicate_op' or by another user must be rejected
        with self.assertRaises(ValueError):
            app_main.syndicate_service.record_trusted_contribution(self.u2, "syndicate_op", "idem_1")
        with self.assertRaises(PermissionError):
            app_main.syndicate_service.record_trusted_contribution(self.u1, "campaign_clear", "idem_1")

        c1 = app_main.syndicate_service.record_trusted_contribution(self.u2, "campaign_clear", "idem_1")
        self.assertEqual(c1["reputation"], 50)
        c_dup = app_main.syndicate_service.record_trusted_contribution(self.u2, "campaign_clear", "idem_1")
        self.assertIsNone(c_dup)

    def test_wanted_incidents_decay_and_bounty_settlement(self):
        # Fabricated incident ref_id rejected
        with self.assertRaises(PermissionError):
            app_main.wanted_service.record_incident(self.u1, "heist_completed", "forged_inc_1")

        # Seed genuine typed gameplay_events for u1 and u2, plus a campaign_clear event that must NOT authorize heist_completed
        with app_main.db.connect() as conn:
            conn.execute(
                "INSERT INTO gameplay_events (event_id, user_id, event_type, source_ref, created_at) VALUES (?, ?, 'campaign_clear', 'ch1_st1_p1', '2026-01-01T00:00:00Z')",
                ("camp_only_1", self.u1),
            )
            conn.execute(
                "INSERT INTO gameplay_events (event_id, user_id, event_type, source_ref, created_at) VALUES (?, ?, 'heist_completed', 'heist_1', '2026-01-01T00:00:00Z')",
                ("inc_ref_1", self.u1),
            )
            conn.execute(
                "INSERT INTO gameplay_events (event_id, user_id, event_type, source_ref, created_at) VALUES (?, ?, 'pvp_takedown', 'pvp_1', '2026-01-01T00:00:00Z')",
                ("inc_ref_decay", self.u2),
            )

        with self.assertRaises(PermissionError):
            app_main.wanted_service.record_incident(self.u1, "heist_completed", "camp_only_1")
        with self.assertRaises(PermissionError):
            app_main.wanted_service.record_incident(self.u1, "pvp_takedown", "camp_only_1")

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

        # Claim with forged 'pvp_verified_' string is rejected by DisabledCombatEvidenceVerifier (403)
        r_gated = self.client.post(f"/api/bounties/{cid}/claim", json={"combat_evidence": "pvp_verified_forged"}, headers=self.h3)
        self.assertEqual(r_gated.status_code, 403)

        # Claim with trusted CombatEvidenceVerifier succeeds atomically + idempotent replay
        app_main.bounty_service.combat_verifier = _FakeTrustedCombatVerifier("trusted_match_99")
        r_claim = self.client.post(f"/api/bounties/{cid}/claim", json={"combat_evidence": "trusted_match_99"}, headers=self.h3)
        self.assertEqual(r_claim.status_code, 200)
        self.assertFalse(r_claim.json()["idempotent_replay"])

        r_replay = self.client.post(f"/api/bounties/{cid}/claim", json={"combat_evidence": "trusted_match_99"}, headers=self.h3)
        self.assertEqual(r_replay.status_code, 200)
        self.assertTrue(r_replay.json()["idempotent_replay"])

        # Wanted status cleared
        w_after = self.client.get("/api/wanted/me", headers=self.h1).json()
        self.assertEqual(w_after["wanted_level"], 0)

        # Deterministic gradual UTC decay: +1h -> -10 heat, repeated call in same hour does not accelerate, +30h -> 0
        st_u2 = app_main.wanted_service.record_incident(self.u2, "pvp_takedown", "inc_ref_decay")
        one_hour = datetime.now(timezone.utc) + timedelta(hours=1, minutes=5)
        with mock.patch("syndicate_wanted._utc_now", return_value=one_hour):
            w_1h = app_main.wanted_service.get_wanted_status(self.u2)
            self.assertEqual(w_1h["heat_points"], st_u2["heat_points"] - 10)
            w_1h_repeat = app_main.wanted_service.get_wanted_status(self.u2)
            self.assertEqual(w_1h_repeat["heat_points"], st_u2["heat_points"] - 10)

        future = datetime.now(timezone.utc) + timedelta(hours=30)
        with mock.patch("syndicate_wanted._utc_now", return_value=future):
            w_decayed = app_main.wanted_service.get_wanted_status(self.u2)
            self.assertEqual(w_decayed["wanted_level"], 0)
            self.assertEqual(w_decayed["heat_points"], 0)

    def test_expiry_persists_and_capacity_race_is_serialized(self):
        syn = app_main.syndicate_service.create_syndicate(self.u1, "Cap Race", "Test")
        syn_id = syn["syndicate_id"]
        with app_main.db.connect() as conn:
            conn.execute("UPDATE syndicates SET member_capacity = 2 WHERE syndicate_id = ?", (syn_id,))

        inv2 = app_main.syndicate_service.invite_member(syn_id, self.u1, self.u2)
        inv3 = app_main.syndicate_service.invite_member(syn_id, self.u1, self.u3)

        results = []
        barrier = threading.Barrier(2)

        def _try_accept(inv_id, uid):
            barrier.wait()
            try:
                app_main.syndicate_service.accept_invite(inv_id, uid)
                results.append("ok")
            except ValueError:
                results.append("full")

        t1 = threading.Thread(target=_try_accept, args=(inv2["invite_id"], self.u2))
        t2 = threading.Thread(target=_try_accept, args=(inv3["invite_id"], self.u3))
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        self.assertEqual(sorted(results), ["full", "ok"])

        # Expired invitation persists as 'expired'
        with app_main.db.connect() as conn:
            conn.execute(
                "INSERT INTO users (user_id, runner_name, coins, rep_points, created_at, last_seen_at) VALUES ('u52_exp', 'Exp52', 500, 0, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')"
            )
            conn.execute("UPDATE syndicates SET member_capacity = 5 WHERE syndicate_id = ?", (syn_id,))
        inv_exp = app_main.syndicate_service.invite_member(syn_id, self.u1, "u52_exp", ttl_hours=1)
        with mock.patch("syndicate_wanted._utc_now", return_value=datetime.now(timezone.utc) + timedelta(hours=5)):
            with self.assertRaises(ValueError):
                app_main.syndicate_service.accept_invite(inv_exp["invite_id"], "u52_exp")
        with app_main.db.connect() as conn:
            row = conn.execute("SELECT status FROM syndicate_invites WHERE invite_id = ?", (inv_exp["invite_id"],)).fetchone()
            self.assertEqual(row["status"], "expired")

    def test_no_membership_preserves_event_for_later_syndicate_contribution(self):
        with app_main.db.connect() as conn:
            conn.execute(
                "INSERT INTO gameplay_events (event_id, user_id, event_type, source_ref, created_at) VALUES (?, ?, 'campaign_clear', 'ch1_st1_p1', '2026-01-01T00:00:00Z')",
                ("ev_nomem_1", self.u3),
            )
        # No active membership -> returns None and leaves event unconsumed
        self.assertIsNone(app_main.syndicate_service.record_trusted_contribution(self.u3, "campaign_clear", "ev_nomem_1"))
        with app_main.db.connect() as conn:
            ev = conn.execute("SELECT consumed_for_syndicate FROM gameplay_events WHERE event_id = 'ev_nomem_1'").fetchone()
            self.assertEqual(ev["consumed_for_syndicate"], 0)

        # User creates a syndicate and reuses the unconsumed event
        app_main.syndicate_service.create_syndicate(self.u3, "Solo Syndicate", "Test")
        res = app_main.syndicate_service.record_trusted_contribution(self.u3, "campaign_clear", "ev_nomem_1")
        self.assertEqual(res["reputation"], 50)
        # Replay does not award duplicate reputation
        self.assertIsNone(app_main.syndicate_service.record_trusted_contribution(self.u3, "campaign_clear", "ev_nomem_1"))


if __name__ == "__main__":
    unittest.main()
