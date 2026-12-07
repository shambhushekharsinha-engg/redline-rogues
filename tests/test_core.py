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
        self.assertEqual(sum(1 for (c, _, _) in self.campaign.parts_index if c == 1), 305)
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
        self.assertEqual(sum(1 for (c, _, _) in self.campaign.parts_index if c == 1), 305)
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



    def test_v5_open_city_map_and_stash_deduplication(self):
        city = self.campaign.open_city
        self.assertEqual(len(city["districts"]), 8)
        self.assertEqual(len(city["stashes"]), 12)
        self.assertEqual(len(city["stunt_ramps"]), 3)
        raw = (ROOT / "shared" / "world" / "open_city_map.json").read_text(encoding="utf-8")
        self.assertNotIn("$", raw)

        b = self.db.create_user("Explorer", "telegram", "555001")
        uid = b["user"]["user_id"]
        st = city["stashes"][0]
        r1 = self.db.record_freeroam_discovery(uid, st["id"], "stash", st["rewards"])
        self.assertTrue(r1["first_time"])
        self.assertIn(st["id"], r1["bundle"]["discoveries"])
        # Looting same stash twice must not double-credit
        r2 = self.db.record_freeroam_discovery(uid, st["id"], "stash", st["rewards"])
        self.assertFalse(r2["first_time"])
        self.assertEqual(r2["awarded"], {})

    def test_v5_frontend_js_brace_and_syntax_sanity(self):
        js_dir = ROOT / "frontend" / "js"
        pairs = {")": "(", "]": "[", "}": "{"}
        js_files = sorted(js_dir.glob("*.js"))
        self.assertGreaterEqual(len(js_files), 5, "Expected modular frontend JS files")
        for fp in js_files:
            fn = fp.name
            src = fp.read_text(encoding="utf-8")
            self.assertGreater(len(src), 1500)
            stack, modes = [], ["code"]
            i, n = 0, len(src)
            in_str = None
            in_line = in_block = False
            while i < n:
                ch, nxt = src[i], (src[i + 1] if i + 1 < n else "")
                if ch == "\n":
                    in_line = False; i += 1; continue
                if in_line:
                    i += 1; continue
                if in_block:
                    if ch == "*" and nxt == "/":
                        in_block = False; i += 2; continue
                    i += 1; continue
                if in_str:
                    if ch == "\\":
                        i += 2; continue
                    if ch == in_str:
                        in_str = None
                    i += 1; continue
                if modes[-1] == "tpl":
                    if ch == "\\":
                        i += 2; continue
                    if ch == "`":
                        modes.pop(); i += 1; continue
                    if ch == "$" and nxt == "{":
                        modes.append("code"); stack.append("${"); i += 2; continue
                    i += 1; continue
                if ch == "/" and nxt == "/":
                    in_line = True; i += 2; continue
                if ch == "/" and nxt == "*":
                    in_block = True; i += 2; continue
                if ch in ("'", '"'):
                    in_str = ch; i += 1; continue
                if ch == "`":
                    modes.append("tpl"); i += 1; continue
                if ch in "([{":
                    stack.append(ch)
                elif ch in ")]}":
                    if ch == "}" and stack and stack[-1] == "${":
                        stack.pop(); modes.pop(); i += 1; continue
                    self.assertTrue(stack and stack[-1] == pairs[ch], f"Unmatched {ch} in {fn}")
                    stack.pop()
                i += 1
            self.assertEqual(stack, [], f"Unclosed brackets in {fn}")
            self.assertEqual(modes, ["code"], f"Unclosed template literal in {fn}")



    def test_v6_five_adventure_heists_catalog_and_completion_anti_farm(self):
        heists = self.campaign.adventure_heists["heists"]
        self.assertEqual(len(heists), 10)
        raw = (ROOT / "shared" / "world" / "adventure_heists.json").read_text(encoding="utf-8")
        self.assertNotIn("$", raw)
        # Verify progressive difficulty & terminal counts across all 5 heists
        self.assertGreater(heists[-1]["guards_count"], heists[0]["guards_count"])
        self.assertGreater(len(heists[-1]["terminals"]), len(heists[0]["terminals"]))

        b = self.db.create_user("HeistMaster", "telegram", "666001")
        uid = b["user"]["user_id"]
        h1 = heists[0]
        r1 = self.db.record_heist_completion(uid, h1["heist_id"], 385, h1["rewards"], rep_multiplier=1.0)
        self.assertTrue(r1["first_clear"])
        self.assertEqual(r1["awarded"]["blueprints"], 1)
        self.assertEqual(len(r1["bundle"]["heist_clears"]), 1)

        # Replay awards reduced Coins + Scrap only (no infinite Blueprint farming!)
        r2 = self.db.record_heist_completion(uid, h1["heist_id"], 310, h1["rewards"], rep_multiplier=1.0)
        self.assertFalse(r2["first_clear"])
        self.assertNotIn("blueprints", r2["awarded"])
        self.assertEqual(r2["bundle"]["heist_clears"][0]["best_time_sec"], 310)
        self.assertEqual(r2["bundle"]["heist_clears"][0]["clears_count"], 2)

    def test_v6_heist_run_token_signing_and_replay_block(self):
        import anti_bot
        b = self.db.create_user("HeistBotCheck", "email", "hc@example.com")
        uid = b["user"]["user_id"]
        rt = anti_bot.issue_run_token(uid, 1, 901, "adventure_heist")
        ok, _, data = anti_bot.verify_run_token(rt["run_token"], uid, 1, 901)
        self.assertTrue(ok)
        self.assertTrue(self.db.consume_run_nonce(data["nonce"], uid, 1, 901))
        self.assertFalse(self.db.consume_run_nonce(data["nonce"], uid, 1, 901))



    def test_v9_50_chapters_397_stages_10105_parts_factions_and_zero_dollars(self):
        self.assertEqual(len(self.campaign.chapter_ids), 50)
        self.assertEqual(len(self.campaign.stages), 397)
        self.assertEqual(len(self.campaign.parts_index), 10105)
        self.assertEqual(len(self.campaign.vehicles_by_id), 20)
        self.assertEqual(len(self.campaign.weapons_by_id), 15)
        self.assertEqual(len(self.campaign.season_pass_by_week), 104)
        self.assertEqual(len(self.campaign.daily_ops_by_key), 6)
        raw_saga = (ROOT / "shared" / "chapters" / "year1_saga.json").read_text(encoding="utf-8")
        self.assertNotIn("$", raw_saga)
        # Verify all 50 chapters have unique factions & boss quotes
        factions = {c["faction"] for c in self.campaign.year1_saga["chapters"]}
        quotes = {c["boss_quote"] for c in self.campaign.year1_saga["chapters"]}
        self.assertEqual(len(factions), 50)
        self.assertEqual(len(quotes), 50)
        # Verify Chapter 50 Stage 8 Part 25 Grand Finale Boss exists and scales Power/Rep
        ch50_boss = self.campaign.get_part(25, chapter_id=50, stage_id=8)
        self.assertIsNotNone(ch50_boss)
        self.assertIn("Eternal Director", ch50_boss["title"])
        self.assertGreater(self.campaign.chapters_by_id[50]["min_garage_power"], self.campaign.chapters_by_id[10]["min_garage_power"])
        self.assertGreater(self.campaign.chapters_by_id[50]["min_rep"], self.campaign.chapters_by_id[25]["min_rep"])

    def test_v9_difficulty_tiers_daily_ops_endless_lv50_and_telegram_miniapp(self):
        b = self.db.create_user("V9Veteran", "telegram", "909090")
        uid = b["user"]["user_id"]
        # Difficulty tier mastery clears (Standard -> Blacklist Hard -> Sovereign Mythic)
        r_std = self.db.record_part_completion(uid, 1, 1, 1, {"coins": 200}, difficulty="standard", reward_multiplier=1.0)
        r_blk = self.db.record_part_completion(uid, 1, 1, 1, {"coins": 200}, difficulty="blacklist", reward_multiplier=1.5, rep_multiplier=1.5)
        self.assertEqual(r_std["awarded"]["coins"], 200)
        self.assertEqual(r_blk["awarded"]["coins"], 300)
        self.assertEqual(len(r_blk["bundle"]["difficulty_clears"]), 2)
        # Daily Operations progress & claim
        ops_all = self.campaign.catalog["daily_operations"]
        st = self.db.get_daily_ops_status(uid, ops_all)
        hard_op = next(x for x in st["operations"] if x["op_key"] == "daily_hard_clear")
        self.assertTrue(hard_op["ready"])
        claimed = self.db.claim_daily_op(uid, hard_op, ops_all)
        self.assertEqual(claimed["rep_gained"], 200)
        with self.assertRaises(ValueError):
            self.db.claim_daily_op(uid, hard_op, ops_all)
        # Endless Highway & Siege runs + leaderboard
        er = self.db.record_endless_run(uid, "endless_race", 4200, 5100)
        self.assertTrue(er["new_record"])
        self.assertEqual(er["bundle"]["endless_best"]["endless_race"], 4200)
        elb = self.db.get_endless_leaderboard()
        self.assertEqual(len(elb["endless_race"]), 1)
        # Garage Lv.50 upgrade curve works past Lv.25 cleanly
        self.db.apply_rewards(uid, {"coins": 5000000, "nitro_cores": 2000}, "lv50_seed")
        for _ in range(30):
            r_up = self.db.upgrade_garage_stat(uid, "engine")
        self.assertEqual(r_up["new_level"], 31)
        # Verify Telegram Mini App SDK & Dual-Launch Bot support
        idx_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
        self.assertIn("telegram.org/js/telegram-web-app.js", idx_html)
        bot_src = (ROOT / "bot" / "bot.py").read_text(encoding="utf-8")
        for token in ("WebAppInfo", "MenuButtonWebApp", "dual_launch_rows", "cmd_browser", "cmd_chapters", "cmd_endless"):
            self.assertIn(token, bot_src)
        sw_src = (ROOT / "frontend" / "sw.js").read_text(encoding="utf-8")
        self.assertRegex(sw_src, r"redline-rogues-v(9|14|15)-shell")
        app_path = ROOT / "frontend" / "js" / "app.js"
        eng_path = ROOT / "frontend" / "js" / "engine.js"
        if app_path.exists():
            app_src = app_path.read_text(encoding="utf-8")
            self.assertNotIn("stageId < 5 ?", app_src)
            self.assertIn("getStage(state.stageId, state.chapterId)", app_src)
        else:
            self.assertTrue(eng_path.exists(), "Expected frontend/js/engine.js for v14/v15 frontend")
            eng_src = eng_path.read_text(encoding="utf-8")
            self.assertIn("launchChapterPart", eng_src)
            self.assertIn("sanitizeSave", eng_src)

    def test_v8_syndicate_op_cooldown_garage_lv25_and_playstore_kit(self):
        b = self.db.create_user("OpTester", "telegram", "800001")
        uid = b["user"]["user_id"]
        self.assertEqual(self.db.get_garage_power(b), 5)
        self.assertIsNone(self.db.seconds_since_last_op(uid, "op_midnight_dash"))
        res = self.db.record_syndicate_op_completion(uid, "op_midnight_dash", {"coins": 420, "scrap": 3}, score=900, rep_delta=150)
        self.assertEqual(res["awarded"]["coins"], 420)
        since = self.db.seconds_since_last_op(uid, "op_midnight_dash")
        self.assertIsNotNone(since)
        self.assertLess(since, 5.0)
        # Verify Garage upgrades now scale past Lv.10 (up to Lv.25)
        self.db.apply_rewards(uid, {"coins": 2000000, "nitro_cores": 500}, "lv25_seed")
        for _ in range(11):
            r_up = self.db.upgrade_garage_stat(uid, "engine")
        self.assertEqual(r_up["new_level"], 12)
        # Verify Play Store PWA & Capacitor files + hardened .gitignore exist
        for rel in ["frontend/manifest.json", "frontend/sw.js", "capacitor.config.json", "deploy/PLAY_STORE_GUIDE.md"]:
            self.assertTrue((ROOT / rel).exists(), f"Missing {rel}")
        gi = (ROOT / ".gitignore").read_text(encoding="utf-8")
        for pat in ("*.pem", "*.key", "secrets/", "private/", "*.env"):
            self.assertIn(pat, gi)

    def test_v7_season_pass_52_weeks_rep_gate_and_claim(self):
        b = self.db.create_user("SeasonGrinder", "telegram", "700001")
        uid = b["user"]["user_id"]
        wk1 = self.campaign.season_pass_by_week[1]
        # Insufficient Rep must fail
        with self.assertRaises(ValueError):
            self.db.claim_season_pass_week(uid, wk1)
        # Grant 600 Rep and claim Week 1 cleanly
        self.db.apply_rewards(uid, {"coins": 100}, "rep_seed", rep_delta=600)
        res = self.db.claim_season_pass_week(uid, wk1)
        self.assertEqual(res["week"], 1)
        self.assertIn(1, res["bundle"]["season_claims"])
        # Double claim must fail
        with self.assertRaises(ValueError):
            self.db.claim_season_pass_week(uid, wk1)

    def test_v7_live_world_event_rift_turf_capture_and_daily_tribute(self):
        b = self.db.create_user("RiftHunter", "telegram", "700002")
        uid = b["user"]["user_id"]
        # Cannot claim tribute before capturing any district
        with self.assertRaises(ValueError):
            self.db.claim_turf_tribute(uid, today_override="2026-12-06")
        # Seal an Aether Rift in Pier 14 -> awards Blueprint + captures turf!
        ev = self.db.record_live_world_event(uid, "rift_surge", "d_pier14")
        self.assertTrue(ev["newly_captured"])
        self.assertEqual(ev["awarded"]["blueprints"], 1)
        self.assertIn("d_pier14", ev["bundle"]["captured_districts"])
        # Collect daily Turf Tribute once, second attempt same day must fail
        trib = self.db.claim_turf_tribute(uid, today_override="2026-12-06")
        self.assertEqual(trib["districts_paid"], 1)
        with self.assertRaises(ValueError):
            self.db.claim_turf_tribute(uid, today_override="2026-12-06")

    def test_v7_github_and_aws_deployment_files_present(self):
        for rel in [
            ".gitignore",
            "Dockerfile",
            "bot/Dockerfile",
            "docker-compose.yml",
            "docker-compose.prod.yml",
            "Caddyfile",
            "backend/.env.example",
            ".github/workflows/ci.yml",
            "deploy/AWS_GITHUB_DEPLOY.md",
        ]:
            self.assertTrue((ROOT / rel).exists(), f"Missing production deploy file: {rel}")


if __name__ == "__main__":
    unittest.main()
