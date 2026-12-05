import hashlib
import hmac
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from auth import (
    create_magic_link_token,
    create_token,
    generate_transfer_code,
    hash_password,
    verify_password,
    verify_telegram_init_data,
    verify_token,
)
from campaign_loader import CampaignStore
from database import Database


class TestRedlineRoguesV2(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.db = Database(db_path=self.tmp.name)
        self.campaign = CampaignStore()

    def tearDown(self):
        for suffix in ("", "-wal", "-shm"):
            p = self.tmp.name + suffix
            if os.path.exists(p):
                os.unlink(p)

    def test_stage1_and_stage2_125_parts_and_zero_dollars(self):
        self.assertEqual(self.campaign.ch01_st01["total_parts"], 60)
        self.assertEqual(self.campaign.ch01_st02["total_parts"], 65)
        self.assertEqual(len(self.campaign.parts_index), 305)
        for fname in ["ch01_stage01_parts.json", "ch01_stage02_parts.json", "ch01_syndicate_ops.json"]:
            raw = (ROOT / "shared" / "chapters" / fname).read_text(encoding="utf-8")
            self.assertNotIn("$", raw, f"{fname} must not contain dollar currency")
        cat_raw = (ROOT / "shared" / "catalog" / "vehicles_and_weapons.json").read_text(encoding="utf-8")
        self.assertNotIn("$", cat_raw)

    def test_auth_password_jwt_and_telegram_hmac(self):
        h = hash_password("turbo1234")
        self.assertTrue(verify_password("turbo1234", h))
        self.assertFalse(verify_password("wrong", h))

        tok = create_token({"sub": "u-1"}, ttl_seconds=60)
        self.assertEqual(verify_token(tok)["sub"], "u-1")

        bot_token = "123456:TEST_BOT_TOKEN"
        user_json = json.dumps({"id": 999111, "first_name": "Shambhu"}, separators=(",", ":"))
        auth_date = str(int(time.time()))
        dcs = f"auth_date={auth_date}\nuser={user_json}"
        sk = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
        sig = hmac.new(sk, dcs.encode(), hashlib.sha256).hexdigest()
        init_data = urlencode({"auth_date": auth_date, "user": user_json, "hash": sig})
        parsed = verify_telegram_init_data(init_data, bot_token)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["user"]["id"], 999111)

    def test_stage1_and_stage2_sync_and_magic_link(self):
        bundle = self.db.create_user("Shambhu", "telegram", "tg_1001")
        uid = bundle["user"]["user_id"]

        # Complete Stage 1 Part 3 in Bot
        rew1, flg1, _ = self.campaign.resolve_part_rewards(3, "b", 1, 1)
        r1 = self.db.record_part_completion(uid, 1, 1, 3, rew1, "b", flg1, completed_via="bot")
        self.assertTrue(r1["first_clear"])
        self.assertEqual(r1["bundle"]["flags"].get("clean_hotwire"), "1")

        # Complete Stage 2 Part 1 in Web
        rew2, flg2, _ = self.campaign.resolve_part_rewards(1, "a", 1, 2)
        r2 = self.db.record_part_completion(uid, 1, 2, 1, rew2, "a", flg2, completed_via="web", rep_multiplier=1.5)
        self.assertTrue(r2["first_clear"])
        self.assertEqual(r2["rep_gained"], 180)
        self.assertEqual(r2["bundle"]["flags"].get("wax_shield"), "1")

        # Magic link supports both stage and part
        magic = create_magic_link_token(uid, target_part=10, target_stage=2)
        payload = verify_token(magic)
        self.assertEqual(payload["stage"], 2)
        self.assertEqual(payload["part"], 10)

    def test_vehicle_and_weapon_unlock_and_equip(self):
        bundle = self.db.create_user("Racer", "email", "racer@example.com")
        uid = bundle["user"]["user_id"]
        # Fund user with Coins, Blueprints, Scrap, Chips
        self.db.apply_rewards(uid, {"coins": 5000, "blueprints": 10, "scrap": 20, "syndicate_chips": 10}, "test_grant")

        car_spec = self.campaign.vehicles_by_id["monsoon_interceptor"]
        res_car = self.db.unlock_or_equip_car(uid, car_spec, "unlock")
        self.assertEqual(res_car["equipped_car"], "monsoon_interceptor")
        self.assertIn("monsoon_interceptor", res_car["bundle"]["garage"]["unlocked_cars"])

        w_spec = self.campaign.weapons_by_id["longshot_mk4"]
        res_w = self.db.unlock_or_equip_weapon(uid, w_spec, "unlock")
        self.assertEqual(res_w["equipped_weapon"], "longshot_mk4")
        self.assertIn("longshot_mk4", res_w["bundle"]["garage"]["unlocked_weapons"])

        # Re-equip starter car cleanly without recharging
        coins_before = res_w["bundle"]["user"]["coins"]
        res_eq = self.db.unlock_or_equip_car(uid, self.campaign.vehicles_by_id["kestrel_gt"], "equip")
        self.assertEqual(res_eq["equipped_car"], "kestrel_gt")
        self.assertEqual(res_eq["bundle"]["user"]["coins"], coins_before)

    def test_daily_streak_consecutive_and_double_claim_block(self):
        bundle = self.db.create_user("DailyPlayer", "guest", "g1")
        uid = bundle["user"]["user_id"]
        table = self.campaign.catalog["daily_streak_rewards"]

        d1 = self.db.claim_daily_streak(uid, table, today_override="2026-12-01")
        self.assertEqual(d1["day"], 1)
        with self.assertRaises(ValueError):
            self.db.claim_daily_streak(uid, table, today_override="2026-12-01")

        d2 = self.db.claim_daily_streak(uid, table, today_override="2026-12-02")
        self.assertEqual(d2["day"], 2)

        # Skipping a day resets to Day 1
        d_reset = self.db.claim_daily_streak(uid, table, today_override="2026-12-05")
        self.assertEqual(d_reset["day"], 1)

    def test_referral_anti_farm_verification_and_tier_claim(self):
        referrer = self.db.create_user("Captain", "telegram", "tg_ref_1")
        ref_id = referrer["user"]["user_id"]
        ref_code = referrer["user"]["referral_code"]

        friend = self.db.create_user("Newbie", "telegram", "tg_ref_2", referral_code_used=ref_code)
        friend_id = friend["user"]["user_id"]

        # Before friend clears 3 parts, verified_active MUST be 0 (anti-farm)
        tier1 = self.campaign.catalog["referral_tiers"][0]
        with self.assertRaises(ValueError):
            self.db.claim_referral_tier(ref_id, tier1)

        # Friend clears 3 parts -> automatically verifies!
        for pid in (1, 2, 3):
            self.db.record_part_completion(friend_id, 1, 1, pid, {"coins": 100})

        claim = self.db.claim_referral_tier(ref_id, tier1)
        self.assertEqual(claim["tier"], 1)
        self.assertEqual(claim["awarded"]["coins"], 500)
        # Cannot claim Tier 1 twice
        with self.assertRaises(ValueError):
            self.db.claim_referral_tier(ref_id, tier1)

    def test_jugaad_boost_and_crate_and_transfer_code(self):
        bundle = self.db.create_user("Survivor", "telegram", "tg_55")
        uid = bundle["user"]["user_id"]
        j = self.db.buy_jugaad_boost(uid)
        self.assertTrue(j["boost_active"])
        self.assertEqual(j["bundle"]["user"]["coins"], 200)

        crate = self.db.open_contraband_crate(uid, 0.99)
        self.assertEqual(crate["reward_id"], "blueprint_jackpot")

        code, exp = generate_transfer_code()
        self.db.save_transfer_code(uid, code, exp)
        self.assertEqual(self.db.redeem_transfer_code(code), uid)
        self.assertIsNone(self.db.redeem_transfer_code(code))

    def test_monetag_deduplication_and_leaderboard_cities(self):
        cfg = self.db.get_remote_config()
        self.assertFalse(cfg["ads_enabled"])
        self.assertFalse(cfg["shop_enabled"])

        u1 = self.db.create_user("MumbaiKing", "email", "m@ex.com", home_city="Mumbai, IN")
        uid = u1["user"]["user_id"]
        r1 = self.db.record_monetag_reward("ymid_v2_1", uid, "bonus_crate", "valued", "impression", "123")
        self.assertTrue(r1["credited"])
        r2 = self.db.record_monetag_reward("ymid_v2_1", uid, "bonus_crate", "valued", "click", "123")
        self.assertFalse(r2["credited"])

        lb = self.db.get_leaderboard()
        self.assertGreaterEqual(len(lb["players"]), 1)
        self.assertGreaterEqual(len(lb["cities"]), 1)



    def test_v3_rbac_sudo_admin_caps_and_audit_log(self):
        env_sudos = {"900001"}
        self.db.create_user("OwnerShambhu", "telegram", "900001")
        self.db.create_user("ModHelper", "telegram", "900002")
        self.db.create_user("PlayerOne", "telegram", "900003")

        self.assertEqual(self.db.resolve_role("900001", env_sudos), "sudo")
        self.assertEqual(self.db.resolve_role("900002", env_sudos), "user")

        # Sudo promotes Admin
        self.db.set_role_by_tg_id("900002", "admin", "900001")
        self.assertEqual(self.db.resolve_role("900002", env_sudos), "admin")

        # Admin partial rights: can gift <= 1000 coins, CANNOT gift 5000, CANNOT deduct
        res_ok = self.db.staff_adjust_currency("900003", "coins", 500, "900002", "admin", "admin_gift")
        self.assertEqual(res_ok["applied"]["coins"], 500)
        with self.assertRaises(ValueError):
            self.db.staff_adjust_currency("900003", "coins", 5000, "900002", "admin", "admin_gift")
        with self.assertRaises(ValueError):
            self.db.staff_adjust_currency("900003", "coins", -100, "900002", "admin", "admin_deduct")

        # Sudo full rights: unlimited grant & deduct + setstage + shadowban hides from leaderboard
        res_sudo = self.db.staff_adjust_currency("900003", "coins", 10000, "900001", "sudo", "sudo_grant")
        self.assertEqual(res_sudo["applied"]["coins"], 10000)
        self.db.staff_adjust_currency("900003", "coins", -2000, "900001", "sudo", "sudo_deduct")
        jumped = self.db.sudo_set_stage_progress("900003", 2, 5, "900001")
        self.assertEqual(len(jumped["completed_parts"]), 65)

        self.db.shadowban_user("900003", True, "900001")
        lb = self.db.get_leaderboard()
        self.assertNotIn("PlayerOne", [p["runner_name"] for p in lb["players"]])

        # Audit log recorded staff actions
        logs = self.db.get_audit_logs(10)
        self.assertGreaterEqual(len(logs), 4)

    def test_v3_pillow_ui_cards_render_all_8_pngs(self):
        sys.path.insert(0, str(ROOT / "bot"))
        import ui_cards
        b = self.db.create_user("CardTester", "telegram", "888777")
        car = self.campaign.vehicles_by_id["spectre_apex"]
        wp = self.campaign.weapons_by_id["longshot_mk4"]
        p1 = self.campaign.get_part(1, 1, 1)
        pngs = [
            ui_cards.render_home_card(b, 1, p1, 10, 60, self.campaign.get_today_mutator(), "sudo"),
            ui_cards.render_profile_card(b, car, wp, "admin"),
            ui_cards.render_garage_card(b, car, wp),
            ui_cards.render_mission_card(1, p1),
            ui_cards.render_leaderboard_card(self.db.get_leaderboard()),
            ui_cards.render_daily_card(4, self.campaign.catalog["daily_streak_rewards"]),
            ui_cards.render_crate_card(3, "2 Syndicate Chips"),
            ui_cards.render_staff_panel_card(self.db.get_global_stats(), "sudo"),
        ]
        for buf in pngs:
            raw = buf.getvalue()
            self.assertTrue(raw.startswith(b"\x89PNG"), "Output must be a valid PNG image")
            self.assertGreater(len(raw), 5000)



    def test_v4_all_5_stages_305_parts_and_zero_dollars(self):
        self.assertEqual(self.campaign.stage_ids, [1, 2, 3, 4, 5])
        self.assertEqual(len(self.campaign.parts_index), 305)
        for sid in range(1, 6):
            raw = (ROOT / "shared" / "chapters" / f"ch01_stage0{sid}_parts.json").read_text(encoding="utf-8")
            self.assertNotIn("$", raw, f"Stage {sid} leaked dollar sign!")

    def test_v4_antibot_run_token_replay_and_autoscript_detection(self):
        import anti_bot
        b = self.db.create_user("AutoScriptTester", "email", "bot@example.com")
        uid = b["user"]["user_id"]

        # Issue valid signed run token & verify replay protection
        rt = anti_bot.issue_run_token(uid, 1, 6, "race")
        ok, _, data = anti_bot.verify_run_token(rt["run_token"], uid, 1, 6)
        self.assertTrue(ok)
        self.assertTrue(self.db.consume_run_nonce(data["nonce"], uid, 1, 6))
        self.assertFalse(self.db.consume_run_nonce(data["nonce"], uid, 1, 6), "Nonce replay must be rejected!")

        # 1. Speed-hack (3000m race cleared in 3 seconds) MUST be caught
        aud_speed = anti_bot.audit_run_telemetry("race", {"distance": 3000}, 3.0, {"input_count": 20, "input_intervals_ms": [120, 240, 180, 310, 150, 290]})
        self.assertFalse(aud_speed["ok"])

        # 2. Robotic constant-interval auto-clicker (100ms, 100ms, 100ms...) MUST be caught
        aud_robot = anti_bot.audit_run_telemetry("sniper", {"targets": 6}, 22.0, {"input_count": 12, "input_intervals_ms": [100, 100, 101, 100, 100, 100, 100]})
        self.assertFalse(aud_robot["ok"])

        # 3. Natural human variable inputs + realistic duration MUST pass cleanly
        aud_human = anti_bot.audit_run_telemetry("race", {"distance": 1600}, 34.0, {"input_count": 18, "input_intervals_ms": [210, 540, 185, 790, 310, 460, 145], "client_elapsed_sec": 33.8})
        self.assertTrue(aud_human["ok"])

    def test_v4_visual_captcha_generation_fail_and_unlock(self):
        import anti_bot
        b = self.db.create_user("HumanPlayer", "telegram", "777001")
        uid = b["user"]["user_id"]
        self.db.set_captcha_required("777001", True, "900001")
        self.assertEqual(self.db.get_user_bundle(uid)["user"]["captcha_required"], 1)

        cap = anti_bot.generate_visual_captcha(difficulty=2)
        self.assertTrue(cap["png_bytes"].startswith(b"\x89PNG"))
        self.assertIn(cap["answer"], cap["options"])
        self.assertEqual(len(cap["options"]), 4)
        self.db.save_captcha_challenge(uid, cap["challenge_id"], cap["answer"], cap["options"], 90)

        # Wrong guess fails & increments risk
        wrong = [o for o in cap["options"] if o != cap["answer"]][0]
        r_bad = self.db.verify_captcha_challenge(uid, cap["challenge_id"], wrong)
        self.assertFalse(r_bad["verified"])

        # Correct guess clears captcha_required lock
        r_ok = self.db.verify_captcha_challenge(uid, cap["challenge_id"], cap["answer"])
        self.assertTrue(r_ok["verified"])
        self.assertEqual(self.db.get_user_bundle(uid)["user"]["captcha_required"], 0)

    def test_v4_hd_1200x660_ui_cards_resolution(self):
        sys.path.insert(0, str(ROOT / "bot"))
        import ui_cards, io
        from PIL import Image
        b = self.db.create_user("HDCardTester", "telegram", "777002")
        p1 = self.campaign.get_part(1, 1, 1)
        png = ui_cards.render_home_card(b, 1, p1, 12, 60, self.campaign.get_today_mutator(), "sudo")
        im = Image.open(io.BytesIO(png.getvalue()))
        self.assertEqual(im.size, (1200, 660))


if __name__ == "__main__":
    unittest.main()
