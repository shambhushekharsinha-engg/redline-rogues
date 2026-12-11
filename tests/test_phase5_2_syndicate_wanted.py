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
from syndicate_wanted import BountyService, CombatEvidenceVerifier, SyndicateService, WantedService, validate_phase52_integrity  # noqa: E402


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
        # Unsupported incident types must fail closed without consuming gameplay_events
        with app_main.db.connect() as conn:
            conn.execute(
                "INSERT INTO gameplay_events (event_id, user_id, event_type, source_ref, created_at) VALUES (?, ?, 'campaign_clear', 'ch1_st1_p1', '2026-01-01T00:00:00Z')",
                ("camp_only_1", self.u1),
            )

        with self.assertRaises(ValueError):
            app_main.wanted_service.record_incident(self.u1, "heist_completed", "camp_only_1")
        with self.assertRaises(ValueError):
            app_main.wanted_service.record_incident(self.u1, "pvp_takedown", "camp_only_1")

        # Event remains unconsumed
        with app_main.db.connect() as conn:
            ev = conn.execute("SELECT consumed_for_wanted FROM gameplay_events WHERE event_id = 'camp_only_1'").fetchone()
            self.assertEqual(ev["consumed_for_wanted"], 0)
            # Seed wanted_records directly for decay & bounty contract tests
            now_iso = datetime.now(timezone.utc).isoformat()
            conn.execute(
                "INSERT INTO wanted_records (user_id, wanted_level, heat_points, bounty_amount, status, expires_at, updated_at) VALUES (?, 1, 35, 600, 'noticed', NULL, ?)",
                (self.u1, now_iso),
            )
            conn.execute(
                "INSERT INTO wanted_records (user_id, wanted_level, heat_points, bounty_amount, status, expires_at, updated_at) VALUES (?, 2, 45, 900, 'wanted', NULL, ?)",
                (self.u2, now_iso),
            )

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
        one_hour = datetime.now(timezone.utc) + timedelta(hours=1, minutes=5)
        with mock.patch("syndicate_wanted._utc_now", return_value=one_hour):
            w_1h = app_main.wanted_service.get_wanted_status(self.u2)
            self.assertEqual(w_1h["heat_points"], 35)
            w_1h_repeat = app_main.wanted_service.get_wanted_status(self.u2)
            self.assertEqual(w_1h_repeat["heat_points"], 35)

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

    def test_leaderboard_and_malformed_timestamp_consistency(self):
        now_iso = datetime.now(timezone.utc).isoformat()
        with app_main.db.connect() as conn:
            conn.execute(
                "INSERT INTO wanted_records (user_id, wanted_level, heat_points, bounty_amount, status, expires_at, updated_at) VALUES (?, 1, 25, 500, 'noticed', NULL, ?)",
                (self.u1, now_iso),
            )
            conn.execute(
                "INSERT INTO wanted_records (user_id, wanted_level, heat_points, bounty_amount, status, expires_at, updated_at) VALUES (?, 1, 25, 500, 'noticed', NULL, 'not-a-timestamp')",
                (self.u2,),
            )

        # Malformed timestamp recovers safely
        w_mal = app_main.wanted_service.get_wanted_status(self.u2)
        self.assertEqual(w_mal["wanted_level"], 1)

        # After 2h (-20 heat -> 5 heat -> wanted_level 0), both status and leaderboard exclude u1
        two_hours = datetime.now(timezone.utc) + timedelta(hours=2)
        with mock.patch("syndicate_wanted._utc_now", return_value=two_hours):
            self.assertEqual(app_main.wanted_service.get_wanted_status(self.u1)["wanted_level"], 0)
            lb_ids = [t["user_id"] for t in app_main.wanted_service.list_wanted()]
            self.assertNotIn(self.u1, lb_ids)

    def test_leadership_invariant_and_concurrent_transfer_serialization(self):
        syn = app_main.syndicate_service.create_syndicate(self.u1, "Lead Race", "Test")
        syn_id = syn["syndicate_id"]
        self.assertTrue(app_main.syndicate_service.verify_leadership_invariant(syn_id))

        inv2 = app_main.syndicate_service.invite_member(syn_id, self.u1, self.u2)
        app_main.syndicate_service.accept_invite(inv2["invite_id"], self.u2)
        inv3 = app_main.syndicate_service.invite_member(syn_id, self.u1, self.u3)
        app_main.syndicate_service.accept_invite(inv3["invite_id"], self.u3)

        outcomes = []
        barrier = threading.Barrier(2)

        def _try_transfer(target_id):
            barrier.wait()
            try:
                app_main.syndicate_service.transfer_leadership(syn_id, self.u1, target_id)
                outcomes.append("ok")
            except (PermissionError, ValueError):
                outcomes.append("rejected")

        t1 = threading.Thread(target=_try_transfer, args=(self.u2,))
        t2 = threading.Thread(target=_try_transfer, args=(self.u3,))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        self.assertEqual(sorted(outcomes), ["ok", "rejected"])
        self.assertTrue(app_main.syndicate_service.verify_leadership_invariant(syn_id))

    def test_exact_leaderboard_pagination_with_stale_high_bounty_records(self):
        now_dt = datetime.now(timezone.utc)
        stale_iso = (now_dt - timedelta(hours=30)).isoformat()
        fresh_iso = now_dt.isoformat()
        with app_main.db.connect() as conn:
            # 60 stale high-bounty records that have decayed to 0
            for i in range(60):
                uid = f"stale_{i:02d}"
                conn.execute("INSERT INTO users (user_id, runner_name, coins, rep_points, created_at, last_seen_at) VALUES (?, ?, 500, 0, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')", (uid, uid))
                conn.execute(
                    "INSERT INTO wanted_records (user_id, wanted_level, heat_points, bounty_amount, status, expires_at, updated_at) VALUES (?, 5, 100, 9000, 'most_wanted', NULL, ?)",
                    (uid, stale_iso),
                )
            # 3 fresh lower-bounty records (including a tie)
            for uid in ("fresh_b", "fresh_a", "fresh_top"):
                conn.execute("INSERT INTO users (user_id, runner_name, coins, rep_points, created_at, last_seen_at) VALUES (?, ?, 500, 0, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')", (uid, uid))
            conn.execute(
                "INSERT INTO wanted_records (user_id, wanted_level, heat_points, bounty_amount, status, expires_at, updated_at) VALUES ('fresh_b', 1, 25, 500, 'noticed', NULL, ?)",
                (fresh_iso,),
            )
            conn.execute(
                "INSERT INTO wanted_records (user_id, wanted_level, heat_points, bounty_amount, status, expires_at, updated_at) VALUES ('fresh_a', 1, 25, 500, 'noticed', NULL, ?)",
                (fresh_iso,),
            )
            conn.execute(
                "INSERT INTO wanted_records (user_id, wanted_level, heat_points, bounty_amount, status, expires_at, updated_at) VALUES ('fresh_top', 2, 50, 1250, 'wanted', NULL, ?)",
                (fresh_iso,),
            )

        page1 = [t["user_id"] for t in app_main.wanted_service.list_wanted(limit=2, offset=0)]
        page2 = [t["user_id"] for t in app_main.wanted_service.list_wanted(limit=2, offset=2)]
        self.assertEqual(page1, ["fresh_top", "fresh_a"])
        self.assertEqual(page2, ["fresh_b"])

    def test_leaderboard_multi_batch_over_200_records_and_offset_beyond_end(self):
        fresh_iso = datetime.now(timezone.utc).isoformat()
        with app_main.db.connect() as conn:
            for i in range(230):
                uid = f"mb_{i:03d}"
                conn.execute("INSERT INTO users (user_id, runner_name, coins, rep_points, created_at, last_seen_at) VALUES (?, ?, 500, 0, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')", (uid, uid))
                conn.execute(
                    "INSERT INTO wanted_records (user_id, wanted_level, heat_points, bounty_amount, status, expires_at, updated_at) VALUES (?, 1, 25, ?, 'noticed', NULL, ?)",
                    (uid, 500 + i, fresh_iso),
                )
        top5 = [t["user_id"] for t in app_main.wanted_service.list_wanted(limit=5, offset=0)]
        self.assertEqual(top5, ["mb_229", "mb_228", "mb_227", "mb_226", "mb_225"])
        self.assertEqual(app_main.wanted_service.list_wanted(limit=10, offset=300), [])

    def test_sqlite_leaderboard_snapshot_isolation_during_concurrent_writes(self):
        fresh_iso = datetime.now(timezone.utc).isoformat()
        with app_main.db.connect() as conn:
            for i in range(220):
                uid = f"snap_{i:03d}"
                conn.execute("INSERT INTO users (user_id, runner_name, coins, rep_points, created_at, last_seen_at) VALUES (?, ?, 500, 0, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')", (uid, uid))
                conn.execute(
                    "INSERT INTO wanted_records (user_id, wanted_level, heat_points, bounty_amount, status, expires_at, updated_at) VALUES (?, 1, 25, ?, 'noticed', NULL, ?)",
                    (uid, 500 + i, fresh_iso),
                )
            conn.execute("INSERT INTO users (user_id, runner_name, coins, rep_points, created_at, last_seen_at) VALUES ('snap_999', 'snap_999', 500, 0, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')")

        orig_connect = app_main.db.connect
        write_done = threading.Event()
        writer_errors = []
        batch_calls = {"n": 0}

        class _HookConn:
            def __init__(self, inner):
                self._inner = inner

            def __enter__(self):
                self._c = self._inner.__enter__()
                return self

            def __exit__(self, exc_type, exc, tb):
                return self._inner.__exit__(exc_type, exc, tb)

            def execute(self, sql, params=()):
                res = self._c.execute(sql, params)
                if "FROM wanted_records WHERE wanted_level > 0" in sql:
                    batch_calls["n"] += 1
                    if batch_calls["n"] == 1:
                        def _writer():
                            try:
                                with orig_connect() as wconn:
                                    wconn.execute(
                                        "INSERT INTO wanted_records (user_id, wanted_level, heat_points, bounty_amount, status, expires_at, updated_at) VALUES ('snap_999', 5, 100, 99999, 'most_wanted', NULL, ?)",
                                        (fresh_iso,),
                                    )
                            except Exception as exc:
                                writer_errors.append(exc)
                            finally:
                                write_done.set()

                        t = threading.Thread(target=_writer)
                        t.start()
                        try:
                            completed = write_done.wait(timeout=5)
                        finally:
                            t.join(timeout=5)
                        if not completed:
                            raise AssertionError("Concurrent writer thread timed out")
                        if writer_errors:
                            raise writer_errors[0]
                return res

        with mock.patch.object(app_main.db, "connect", side_effect=lambda: _HookConn(orig_connect())):
            top5 = [t["user_id"] for t in app_main.wanted_service.list_wanted(limit=5, offset=0)]
        self.assertEqual(top5, ["snap_219", "snap_218", "snap_217", "snap_216", "snap_215"])
        with orig_connect() as verify_conn:
            row = verify_conn.execute("SELECT user_id FROM wanted_records WHERE user_id = 'snap_999'").fetchone()
            self.assertIsNotNone(row)

    def test_database_check_and_unique_constraints(self):
        with self.assertRaises(Exception):
            with app_main.db.connect() as conn:
                conn.execute(
                    "INSERT INTO wanted_records (user_id, wanted_level, heat_points, bounty_amount, status, updated_at) VALUES (?, 1, -5, 100, 'noticed', '2026-01-01T00:00:00Z')",
                    (self.u1,),
                )
        with self.assertRaises(Exception):
            with app_main.db.connect() as conn:
                conn.execute(
                    "INSERT INTO bounty_contracts (contract_id, target_user_id, hunter_user_id, offered_bounty, status, created_at, expires_at) VALUES ('b_self', ?, ?, 100, 'active', '2026-01-01T00:00:00Z', '2026-01-02T00:00:00Z')",
                    (self.u1, self.u1),
                )

    def test_validate_phase52_integrity_detects_violations_without_mutating(self):
        self.assertTrue(validate_phase52_integrity(app_main.db)["ok"])
        with app_main.db.connect() as conn:
            conn.execute(
                "INSERT INTO syndicates (syndicate_id, name, name_norm, description, leader_id, status, level, reputation, member_capacity, created_at, updated_at) VALUES ('syn_broken', 'Broken', 'broken', '', ?, 'active', 1, 0, 20, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')",
                (self.u1,),
            )
        rep = validate_phase52_integrity(app_main.db)
        self.assertFalse(rep["ok"])
        self.assertIn("inconsistent_leader:syn_broken", rep["violations"])

        # Simulate legacy orphaned wanted_records row (with FK temporarily off) and verify detection without mutating
        with app_main.db.connect() as conn:
            conn.execute("PRAGMA foreign_keys = OFF")
            conn.execute(
                "INSERT INTO wanted_records (user_id, wanted_level, heat_points, bounty_amount, status, updated_at) VALUES ('ghost_user', 1, 20, 250, 'noticed', '2026-01-01T00:00:00Z')"
            )
            conn.execute("PRAGMA foreign_keys = ON")
        rep2 = validate_phase52_integrity(app_main.db)
        self.assertIn("orphaned_wanted:1", rep2["violations"])


if __name__ == "__main__":
    unittest.main()
