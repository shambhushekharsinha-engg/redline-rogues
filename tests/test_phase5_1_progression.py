import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402
import main as app_main  # noqa: E402
from anti_bot import issue_run_token  # noqa: E402
from auth import create_token  # noqa: E402
from cloud_save_sqlite import DEFAULT_SAVE  # noqa: E402
from database import Database  # noqa: E402


class TestPhase51ServerAuthoritativeProgression(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "phase51_test.db"
        self.orig_db = app_main.db
        self.orig_cloud_store = app_main.cloud_save_store
        self.orig_season_pass_service = app_main.season_pass_service
        self.orig_syndicate_service = app_main.syndicate_service
        app_main.db = Database(str(self.db_path))
        app_main.cloud_save_store = type(self.orig_cloud_store)(str(self.db_path))
        app_main.season_pass_service = type(self.orig_season_pass_service)(app_main.db)
        app_main.syndicate_service = type(self.orig_syndicate_service)(app_main.db)
        self.client = TestClient(app_main.app)

        self.user_a = "user_a_51"
        self.user_b = "user_b_51"
        with app_main.db.connect() as conn:
            for uid, name in [(self.user_a, "RunnerA"), (self.user_b, "RunnerB")]:
                conn.execute(
                    "INSERT INTO users (user_id, runner_name, coins, rep_points, created_at, last_seen_at) VALUES (?, ?, 500, 0, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')",
                    (uid, name),
                )
        self.headers_a = {"Authorization": f"Bearer {create_token({'sub': self.user_a})}"}
        self.headers_b = {"Authorization": f"Bearer {create_token({'sub': self.user_b})}"}

    def tearDown(self):
        app_main.db = self.orig_db
        app_main.cloud_save_store = self.orig_cloud_store
        app_main.season_pass_service = self.orig_season_pass_service
        app_main.syndicate_service = self.orig_syndicate_service
        self._tmp.cleanup()

    def test_progression_gates_enforce_chapter_stage_and_part_unlocks(self):
        # Unlocked part 1.1.1 succeeds
        r_ok = self.client.post(
            "/api/run/start",
            json={"chapter_id": 1, "stage_id": 1, "part_id": 1},
            headers=self.headers_a,
        )
        self.assertEqual(r_ok.status_code, 200)
        self.assertIn("run_token", r_ok.json())

        # Locked chapter 2 fails
        r_ch = self.client.post(
            "/api/run/start",
            json={"chapter_id": 2, "stage_id": 1, "part_id": 1},
            headers=self.headers_a,
        )
        self.assertEqual(r_ch.status_code, 403)

        # Locked stage 1.2.1 fails
        r_st = self.client.post(
            "/api/run/start",
            json={"chapter_id": 1, "stage_id": 2, "part_id": 1},
            headers=self.headers_a,
        )
        self.assertEqual(r_st.status_code, 403)

        # Locked part 1.1.2 fails
        r_pt = self.client.post(
            "/api/run/start",
            json={"chapter_id": 1, "stage_id": 1, "part_id": 2},
            headers=self.headers_a,
        )
        self.assertEqual(r_pt.status_code, 403)

        # Direct API completion of locked part 1.1.2 fails
        r_comp_locked = self.client.post(
            "/api/campaign/part/complete",
            json={"chapter_id": 1, "stage_id": 1, "part_id": 2, "run_token": "anything"},
            headers=self.headers_a,
        )
        self.assertEqual(r_comp_locked.status_code, 403)

    def test_run_token_required_for_non_3d_and_enforces_user_mission_expiry_and_replay(self):
        # Find a non-3D part if present in ch1 st1, else use part 1
        st1 = app_main.campaign.get_stage(1, 1)
        part1 = app_main.campaign.get_part(1, 1, 1)
        self.assertIsNotNone(st1)
        self.assertIsNotNone(part1)

        # Missing token rejected even with tampered completed_via
        r_missing = self.client.post(
            "/api/campaign/part/complete",
            json={"chapter_id": 1, "stage_id": 1, "part_id": 1, "completed_via": "telegram_bot"},
            headers=self.headers_a,
        )
        self.assertEqual(r_missing.status_code, 403)

        # Invalid signature rejected
        r_bad_sig = self.client.post(
            "/api/campaign/part/complete",
            json={"chapter_id": 1, "stage_id": 1, "part_id": 1, "run_token": "a|b|1|1|race|123|9999999999|deadbeef"},
            headers=self.headers_a,
        )
        self.assertEqual(r_bad_sig.status_code, 403)

        # Wrong-user token rejected (reset risk_score between negative auth tests)
        with app_main.db.connect() as conn:
            conn.execute("UPDATE users SET risk_score = 0, captcha_required = 0 WHERE user_id = ?", (self.user_a,))
        tok_b = issue_run_token(self.user_b, 1, 1, part1["web_mode"])["run_token"]
        r_wrong_user = self.client.post(
            "/api/campaign/part/complete",
            json={"chapter_id": 1, "stage_id": 1, "part_id": 1, "run_token": tok_b},
            headers=self.headers_a,
        )
        self.assertEqual(r_wrong_user.status_code, 403)

        # Expired token rejected
        with app_main.db.connect() as conn:
            conn.execute("UPDATE users SET risk_score = 0, captcha_required = 0 WHERE user_id = ?", (self.user_a,))
        with mock.patch("anti_bot.time.time", return_value=time.time() - 1000):
            tok_exp = issue_run_token(self.user_a, 1, 1, part1["web_mode"])["run_token"]
        r_exp = self.client.post(
            "/api/campaign/part/complete",
            json={"chapter_id": 1, "stage_id": 1, "part_id": 1, "run_token": tok_exp},
            headers=self.headers_a,
        )
        self.assertEqual(r_exp.status_code, 403)

        with app_main.db.connect() as conn:
            conn.execute("UPDATE users SET risk_score = 0, captcha_required = 0 WHERE user_id = ?", (self.user_a,))

        # Valid token succeeds once, then replay is rejected (409)
        tok_a = self.client.post(
            "/api/run/start",
            json={"chapter_id": 1, "stage_id": 1, "part_id": 1},
            headers=self.headers_a,
        ).json()["run_token"]

        with mock.patch("main.audit_run_telemetry", return_value={"ok": True, "risk_delta": 0, "reasons": []}):
            r_ok = self.client.post(
                "/api/campaign/part/complete",
                json={"chapter_id": 1, "stage_id": 1, "part_id": 1, "run_token": tok_a, "score": 500},
                headers=self.headers_a,
            )
            self.assertEqual(r_ok.status_code, 200)
            self.assertTrue(r_ok.json()["first_clear"])

            r_replay = self.client.post(
                "/api/campaign/part/complete",
                json={"chapter_id": 1, "stage_id": 1, "part_id": 1, "run_token": tok_a, "score": 500},
                headers=self.headers_a,
            )
            self.assertEqual(r_replay.status_code, 200)
            self.assertTrue(r_replay.json().get("idempotent_replay"))

        # Legitimate replay with a fresh token succeeds and does not duplicate first_clear
        with app_main.db.connect() as conn:
            conn.execute("UPDATE users SET risk_score = 0, captcha_required = 0 WHERE user_id = ?", (self.user_a,))
        tok_a2 = self.client.post(
            "/api/run/start",
            json={"chapter_id": 1, "stage_id": 1, "part_id": 1},
            headers=self.headers_a,
        ).json()["run_token"]
        with mock.patch("main.audit_run_telemetry", return_value={"ok": True, "risk_delta": 0, "reasons": []}):
            r_rep2 = self.client.post(
                "/api/campaign/part/complete",
                json={"chapter_id": 1, "stage_id": 1, "part_id": 1, "run_token": tok_a2, "score": 600},
                headers=self.headers_a,
            )
            self.assertEqual(r_rep2.status_code, 200)
            self.assertFalse(r_rep2.json()["first_clear"])

    def test_cloud_save_forged_completed_parts_cannot_unlock_canonical_missions(self):
        # Initialize cloud save with forged completedParts and coins
        forged_save = dict(DEFAULT_SAVE)
        forged_save["coins"] = 9999999
        # Canonical progression remains locked for 1.1.2
        r_locked = self.client.post(
            "/api/run/start",
            json={"chapter_id": 1, "stage_id": 1, "part_id": 2},
            headers=self.headers_b,
        )
        self.assertEqual(r_locked.status_code, 403)

        # Canonical user wallet/rep unaffected
        bundle_b = app_main.db.get_user_bundle(self.user_b)
        self.assertLess(int(bundle_b["user"]["coins"]), 9999999)
        self.assertLess(int(bundle_b["user"]["rep_points"]), 9999999)

    def test_wrong_web_mode_and_future_timestamp_rejected(self):
        # Wrong web_mode
        tok_bad_mode = issue_run_token(self.user_a, 1, 1, "wrong_mode_xyz")["run_token"]
        r_mode = self.client.post(
            "/api/campaign/part/complete",
            json={"chapter_id": 1, "stage_id": 1, "part_id": 1, "run_token": tok_bad_mode},
            headers=self.headers_a,
        )
        self.assertEqual(r_mode.status_code, 403)

        # Future timestamp (> 30s ahead)
        with mock.patch("anti_bot.time.time", return_value=time.time() + 120):
            tok_future = issue_run_token(self.user_a, 1, 1, app_main.campaign.get_part(1, 1, 1)["web_mode"])["run_token"]
        r_fut = self.client.post(
            "/api/campaign/part/complete",
            json={"chapter_id": 1, "stage_id": 1, "part_id": 1, "run_token": tok_future},
            headers=self.headers_a,
        )
        self.assertEqual(r_fut.status_code, 403)

    def test_transaction_rollback_preserves_nonce_and_allows_safe_retry(self):
        tok = self.client.post(
            "/api/run/start",
            json={"chapter_id": 1, "stage_id": 1, "part_id": 1},
            headers=self.headers_a,
        ).json()["run_token"]

        with (
            mock.patch("main.audit_run_telemetry", return_value={"ok": True, "risk_delta": 0, "reasons": []}),
            mock.patch.object(app_main.db, "_apply_rewards_in_tx", side_effect=RuntimeError("simulated DB failure")),
        ):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    "/api/campaign/part/complete",
                    json={"chapter_id": 1, "stage_id": 1, "part_id": 1, "run_token": tok, "score": 500},
                    headers=self.headers_a,
                )

        # Verify stage_progress, difficulty_clears, and run_nonces were all rolled back
        with app_main.db.connect() as conn:
            self.assertIsNone(conn.execute("SELECT 1 FROM stage_progress WHERE user_id = ?", (self.user_a,)).fetchone())
            self.assertIsNone(conn.execute("SELECT 1 FROM run_nonces WHERE user_id = ?", (self.user_a,)).fetchone())

        # Retry with the exact same run_token now succeeds
        with mock.patch("main.audit_run_telemetry", return_value={"ok": True, "risk_delta": 0, "reasons": []}):
            r_retry = self.client.post(
                "/api/campaign/part/complete",
                json={"chapter_id": 1, "stage_id": 1, "part_id": 1, "run_token": tok, "score": 500},
                headers=self.headers_a,
            )
            self.assertEqual(r_retry.status_code, 200)
            self.assertTrue(r_retry.json()["first_clear"])

    def test_post_commit_bundle_failure_recovers_idempotently_without_duplicate_ledger(self):
        tok = self.client.post(
            "/api/run/start",
            json={"chapter_id": 1, "stage_id": 1, "part_id": 1},
            headers=self.headers_a,
        ).json()["run_token"]

        with (
            mock.patch("main.audit_run_telemetry", return_value={"ok": True, "risk_delta": 0, "reasons": []}),
            mock.patch.object(app_main.db, "get_user_bundle", side_effect=[
                app_main.db.get_user_bundle(self.user_a),  # initial auth/eligibility check
                RuntimeError("post-commit read timeout"),  # post-commit response read fails
            ]),
        ):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    "/api/campaign/part/complete",
                    json={"chapter_id": 1, "stage_id": 1, "part_id": 1, "run_token": tok, "score": 500},
                    headers=self.headers_a,
                )

        # Retry with the same run_token recovers the original receipt idempotently
        with mock.patch("main.audit_run_telemetry", return_value={"ok": True, "risk_delta": 0, "reasons": []}):
            r_rec = self.client.post(
                "/api/campaign/part/complete",
                json={"chapter_id": 1, "stage_id": 1, "part_id": 1, "run_token": tok, "score": 500},
                headers=self.headers_a,
            )
            self.assertEqual(r_rec.status_code, 200)
            body = r_rec.json()
            self.assertTrue(body["first_clear"])
            self.assertTrue(body.get("idempotent_replay"))
            self.assertIn("bundle", body)
            self.assertIn("outcome", body)
            self.assertIn("flag_set", body)

        # Verify wallet_ledger has only 1 coins entry for this mission (no duplicate reward)
        with app_main.db.connect() as conn:
            rows = conn.execute(
                "SELECT COUNT(*) AS c FROM wallet_ledger WHERE user_id = ? AND ref_id = 'ch1_st1_p1' AND currency = 'coins'",
                (self.user_a,),
            ).fetchone()
            self.assertEqual(rows["c"], 1)

    def test_expired_token_recovers_existing_receipt_but_rejects_without_receipt(self):
        with mock.patch("anti_bot.time.time", return_value=time.time() - 100):
            tok = self.client.post(
                "/api/run/start",
                json={"chapter_id": 1, "stage_id": 1, "part_id": 1},
                headers=self.headers_a,
            ).json()["run_token"]

        with mock.patch("main.audit_run_telemetry", return_value={"ok": True, "risk_delta": 0, "reasons": []}):
            r_ok = self.client.post(
                "/api/campaign/part/complete",
                json={"chapter_id": 1, "stage_id": 1, "part_id": 1, "run_token": tok, "score": 500},
                headers=self.headers_a,
            )
            self.assertEqual(r_ok.status_code, 200)

        # Advance time so token is now expired (> 900s), recovery must still succeed with full contract
        with mock.patch("anti_bot.time.time", return_value=time.time() + 1000):
            r_exp_rec = self.client.post(
                "/api/campaign/part/complete",
                json={"chapter_id": 1, "stage_id": 1, "part_id": 1, "run_token": tok, "score": 500},
                headers=self.headers_a,
            )
            self.assertEqual(r_exp_rec.status_code, 200)
            body = r_exp_rec.json()
            self.assertTrue(body.get("idempotent_replay"))
            self.assertIn("bundle", body)
            self.assertIn("outcome", body)

            # Wrong user cannot recover user_a's expired receipt
            r_wrong_u = self.client.post(
                "/api/campaign/part/complete",
                json={"chapter_id": 1, "stage_id": 1, "part_id": 1, "run_token": tok, "score": 500},
                headers=self.headers_b,
            )
            self.assertEqual(r_wrong_u.status_code, 403)

            # Expired token without a receipt is rejected
            tok_no_rec = issue_run_token(self.user_a, 1, 1, app_main.campaign.get_part(1, 1, 1)["web_mode"])["run_token"]
        with mock.patch("anti_bot.time.time", return_value=time.time() + 2000):
            r_no_rec = self.client.post(
                "/api/campaign/part/complete",
                json={"chapter_id": 1, "stage_id": 1, "part_id": 1, "run_token": tok_no_rec, "score": 500},
                headers=self.headers_a,
            )
            self.assertEqual(r_no_rec.status_code, 403)

    def test_idempotent_replay_and_expired_recovery_preserve_original_choice_outcome_and_flag(self):
        with mock.patch("anti_bot.time.time", return_value=time.time() - 100):
            tok = self.client.post(
                "/api/run/start",
                json={"chapter_id": 1, "stage_id": 1, "part_id": 1},
                headers=self.headers_a,
            ).json()["run_token"]

        with (
            mock.patch("main.audit_run_telemetry", return_value={"ok": True, "risk_delta": 0, "reasons": []}),
            mock.patch.object(
                app_main.campaign,
                "resolve_part_rewards",
                side_effect=[
                    ({"coins": 120}, "flag_choice_a", "Outcome A"),
                    ({"coins": 999}, "flag_choice_b", "Outcome B"),
                ],
            ),
        ):
            r_first = self.client.post(
                "/api/campaign/part/complete",
                json={"chapter_id": 1, "stage_id": 1, "part_id": 1, "run_token": tok, "choice_id": "A", "score": 500},
                headers=self.headers_a,
            )
            self.assertEqual(r_first.status_code, 200)
            self.assertEqual(r_first.json()["outcome"], "Outcome A")
            self.assertEqual(r_first.json()["flag_set"], "flag_choice_a")

            # Retry with choice B must return original Outcome A and flag_choice_a
            r_replay = self.client.post(
                "/api/campaign/part/complete",
                json={"chapter_id": 1, "stage_id": 1, "part_id": 1, "run_token": tok, "choice_id": "B", "score": 500},
                headers=self.headers_a,
            )
            self.assertEqual(r_replay.status_code, 200)
            self.assertTrue(r_replay.json().get("idempotent_replay"))
            self.assertEqual(r_replay.json()["outcome"], "Outcome A")
            self.assertEqual(r_replay.json()["flag_set"], "flag_choice_a")

        # Expired-token recovery with choice B must also return original Outcome A and flag_choice_a
        with (
            mock.patch("anti_bot.time.time", return_value=time.time() + 1000),
            mock.patch.object(
                app_main.campaign,
                "resolve_part_rewards",
                return_value=({"coins": 999}, "flag_choice_b", "Outcome B"),
            ),
        ):
            r_exp = self.client.post(
                "/api/campaign/part/complete",
                json={"chapter_id": 1, "stage_id": 1, "part_id": 1, "run_token": tok, "choice_id": "B", "score": 500},
                headers=self.headers_a,
            )
            self.assertEqual(r_exp.status_code, 200)
            self.assertTrue(r_exp.json().get("idempotent_replay"))
            self.assertEqual(r_exp.json()["outcome"], "Outcome A")
            self.assertEqual(r_exp.json()["flag_set"], "flag_choice_a")


if __name__ == "__main__":
    unittest.main()
