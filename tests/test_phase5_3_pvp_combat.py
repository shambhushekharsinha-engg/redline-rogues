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
from pvp_combat import PvpCombatOutcomeProvider, PvpCombatService, ServerPvpCombatEvidenceVerifier  # noqa: E402


class _FakeTrustedOutcomeProvider(PvpCombatOutcomeProvider):
    def get_verified_winner(self, duel_id: str, challenger_id: str, defender_id: str):
        return challenger_id
from syndicate_wanted import BountyService, SyndicateService, WantedService  # noqa: E402


class TestPhase53PvpCombatAndBountySettlement(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "phase53_test.db"
        self.orig_db = app_main.db
        self.orig_pvp = app_main.pvp_service
        self.orig_wan = app_main.wanted_service
        self.orig_bnt = app_main.bounty_service

        app_main.db = Database(str(self.db_path))
        app_main.pvp_service = PvpCombatService(app_main.db)
        app_main.wanted_service = WantedService(app_main.db)
        app_main.bounty_service = BountyService(app_main.db, app_main.wanted_service, combat_verifier=ServerPvpCombatEvidenceVerifier(app_main.db))
        self.client = TestClient(app_main.app)

        self.hunter = "pvp_hunter_53"
        self.target = "pvp_target_53"
        self.outsider = "pvp_outsider_53"
        with app_main.db.connect() as conn:
            for uid, name in [(self.hunter, "Hunter53"), (self.target, "Target53"), (self.outsider, "Outsider53")]:
                conn.execute(
                    "INSERT INTO users (user_id, runner_name, coins, rep_points, created_at, last_seen_at) VALUES (?, ?, 500, 0, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')",
                    (uid, name),
                )
            conn.execute(
                "INSERT INTO wanted_records (user_id, wanted_level, heat_points, bounty_amount, status, expires_at, updated_at) VALUES (?, 2, 50, 1250, 'wanted', NULL, ?)",
                (self.target, datetime.now(timezone.utc).isoformat()),
            )
        self.h_hunter = {"Authorization": f"Bearer {create_token({'sub': self.hunter})}"}
        self.h_target = {"Authorization": f"Bearer {create_token({'sub': self.target})}"}
        self.h_outsider = {"Authorization": f"Bearer {create_token({'sub': self.outsider})}"}

    def tearDown(self):
        app_main.db = self.orig_db
        app_main.pvp_service = self.orig_pvp
        app_main.wanted_service = self.orig_wan
        app_main.bounty_service = self.orig_bnt
        self._tmp.cleanup()

    def test_pvp_duel_lifecycle_and_verified_bounty_settlement(self):
        # Self-duel rejected
        self.assertEqual(self.client.post("/api/pvp/duels", json={"defender_id": self.hunter}, headers=self.h_hunter).status_code, 400)

        # Hunter accepts bounty contract on target
        cid = self.client.post("/api/bounties/accept", json={"target_user_id": self.target}, headers=self.h_hunter).json()["contract_id"]

        # Create duel
        r_duel = self.client.post("/api/pvp/duels", json={"defender_id": self.target}, headers=self.h_hunter)
        self.assertEqual(r_duel.status_code, 200)
        duel_id = r_duel.json()["duel_id"]

        # Outsider cannot accept, view, or resolve
        self.assertEqual(self.client.get(f"/api/pvp/duels/{duel_id}", headers=self.h_outsider).status_code, 403)
        self.assertEqual(self.client.post(f"/api/pvp/duels/{duel_id}/accept", headers=self.h_outsider).status_code, 403)
        self.assertEqual(self.client.post(f"/api/pvp/duels/{duel_id}/accept", headers=self.h_target).status_code, 200)
        self.assertEqual(self.client.post(f"/api/pvp/duels/{duel_id}/resolve", headers=self.h_outsider).status_code, 403)

        # Disabled default outcome provider rejects resolution (403)
        self.assertEqual(self.client.post(f"/api/pvp/duels/{duel_id}/resolve", headers=self.h_hunter).status_code, 403)

        # Trusted server-side outcome provider resolves duel and generates evidence_ref
        app_main.pvp_service.outcome_provider = _FakeTrustedOutcomeProvider()
        r_res = self.client.post(f"/api/pvp/duels/{duel_id}/resolve", headers=self.h_hunter)
        self.assertEqual(r_res.status_code, 200)
        ev_ref = r_res.json()["evidence_ref"]

        # Forged evidence still rejected (403)
        self.assertEqual(self.client.post(f"/api/bounties/{cid}/claim", json={"combat_evidence": "pvp_verified_fake"}, headers=self.h_hunter).status_code, 403)

        # Genuine server-issued evidence settles bounty atomically
        r_claim = self.client.post(f"/api/bounties/{cid}/claim", json={"combat_evidence": ev_ref}, headers=self.h_hunter)
        self.assertEqual(r_claim.status_code, 200)
        self.assertEqual(r_claim.json()["payout_coins"], 1250)

    def test_duel_expiring_during_outcome_provider_cannot_complete_or_settle(self):
        duel_id = self.client.post("/api/pvp/duels", json={"defender_id": self.target, "ttl_minutes": 5}, headers=self.h_hunter).json()["duel_id"]
        self.assertEqual(self.client.post(f"/api/pvp/duels/{duel_id}/accept", headers=self.h_target).status_code, 200)

        clock = {"now": datetime.now(timezone.utc)}

        class _ExpiringProvider(PvpCombatOutcomeProvider):
            def get_verified_winner(self, d_id, ch_id, def_id):
                clock["now"] = clock["now"] + timedelta(minutes=10)
                return ch_id

        app_main.pvp_service.outcome_provider = _ExpiringProvider()
        with mock.patch("pvp_combat._utc_now", side_effect=lambda: clock["now"]):
            r_res = self.client.post(f"/api/pvp/duels/{duel_id}/resolve", headers=self.h_hunter)
            self.assertEqual(r_res.status_code, 400)

        with app_main.db.connect() as conn:
            row = conn.execute("SELECT status, evidence_ref FROM pvp_duels WHERE duel_id = ?", (duel_id,)).fetchone()
            self.assertEqual(row["status"], "expired")
            self.assertIsNone(row["evidence_ref"])


if __name__ == "__main__":
    unittest.main()
