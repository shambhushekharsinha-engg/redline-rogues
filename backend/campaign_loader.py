import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

SHARED_DIR = Path(__file__).resolve().parent.parent / "shared"
CHAPTERS_DIR = SHARED_DIR / "chapters"
CATALOG_DIR = SHARED_DIR / "catalog"
WORLD_DIR = SHARED_DIR / "world"

SPEAKERS_POOL = ["Kiran", "Zoya", "Viper", "Kuro Phantom", "Inspector Dholak"]

# 12 real 3D engine mechanics implemented in frontend/js/engine_3d.js
MISSION_TWISTS = [
    ("", {}),
    ("Blackout", {"weather": "neon_night", "mechanic": "blackout"}),
    ("Storm Front", {"weather": "monsoon", "mechanic": "acid_storm"}),
    ("Ice Drift", {"mechanic": "ice_drift"}),
    ("Crosswind", {"mechanic": "wind_gust"}),
    ("EMP Pulse", {"mechanic": "emp_jammer"}),
    ("Overdrive Rings", {"mechanic": "overdrive_gates"}),
    ("Thermal Mist", {"mechanic": "thermal_fog"}),
    ("Seismic Quake", {"mechanic": "seismic_quake"}),
    ("Low-G Surge", {"mechanic": "low_gravity"}),
    ("Heat Surge", {"police": 1}),
    ("Time Attack", {"time_limit": -7, "speed_mult": 0.06}),
    ("Gridlock", {"traffic": 4}),
    ("Heavy Armor", {"enemy_speed": 0.12, "targets": 2, "mechanic": "armored_convoy"}),
]

# 16 bespoke branching tactical intel templates dynamically bound to each chapter's Faction, Boss, Realm & Hazards!
INTEL_BEATS = [
    ("{faction} patrol schedules open a 90-second gap before {boss}'s elite wing sweeps {stage_name}.",
     "⚡ Overclock Aether Injectors (+Full Nitro)", "Aether manifolds charged to 100%!", "scout_drift", {"nitro_cores": 1},
     "💻 Spoof {faction} Traffic Grid (-20% Traffic)", "Zoya rerouted patrol convoys off your lane!", "drones_hacked", {"cipher_keys": 1}),
    ("Kiran located an unmapped service ramp bypassing {faction}'s outer roadblocks inside {realm}.",
     "🔧 Weld Ceramic Chassis Bracing (+Armor Shield)", "Ceramic hull bracing locked cleanly!", "wax_shield", {"scrap": 3},
     "📡 Jam {stage_name} Watchtower Comms (+12s Time)", "Enemy alert relays scrambled for the breach!", "clean_hotwire", {"cipher_keys": 1}),
    ("Inspector Dholak leaked a covert dispatch: {boss} rigged {stage_name} with {primary_h} traps.",
     "🏎️ Calibrate Drift Differentials (+Full Nitro)", "Grip & drift angle tuned for {primary_h}!", "scout_drift", {"nitro_cores": 2},
     "🎯 Mark Counter-Sniper Nests (+12s Aim Window)", "Zoya highlighted every {faction} sniper perch!", "scout_snipers", {"syndicate_chips": 1}),
    ("A rogue courier inside {realm} offers encrypted shortcut telemetry against {faction} for free.",
     "🔥 Load Plasma Fuel Cell (+Full Nitro)", "Exhaust pipes roar with cyan overdrive flames!", "train_intercept", {"nitro_cores": 1, "coins": 220},
     "🛡️ Divert Armored Escorts (-20% Traffic)", "Heavy convoy traffic redirected off {stage_name}!", "clean_toll_lane", {"scrap": 4}),
    ("Kuro Phantom's ghost ping warns {boss} deployed {secondary_h} countermeasures near {stage_name}.",
     "⚙️ Bolt Shock-Absorber Rollcage (+Armor & Scrap)", "Chassis reinforced against {secondary_h}!", "wax_shield", {"scrap": 5},
     "💻 Hijack Recon Drones (-20% Traffic)", "{faction} scout drones now feed false GPS!", "drones_hacked", {"cipher_keys": 1, "coins": 190}),
    ("Intercepted radio from {boss}: «{boss_quote}» Choose how Redline Rogues answers!",
     "⚡ Push Redline Overboost (+Full Nitro & Chips)", "Crew fires back at 300 km/h!", "scout_drift", {"nitro_cores": 1, "syndicate_chips": 1},
     "🎯 Counter-Hack Their Beacon (+12s Aim Time)", "Zoya turned {boss}'s broadcast into a homing lock!", "scout_snipers", {"cipher_keys": 2}),
    ("Local mechanics in {realm} hate {faction}'s heavy tolls and offer one free pit-lane upgrade.",
     "🔧 Tune Twin-Scroll Turbo (+Full Nitro)", "Boost spools twice as fast out of hairpins!", "train_intercept", {"nitro_cores": 2},
     "🛡️ Salvage Syndicate Armor Plates (+Scrap & Coins)", "Extra alloy plating welded along the doors!", "wax_shield", {"scrap": 5, "coins": 240}),
    ("Zoya cracked a {faction} cipher cache hidden underneath {stage_name}'s toll gantry.",
     "💻 Siphon Encrypted Blueprints (+Coins & Key)", "Pulled valuable schematic shards cleanly!", "clean_hotwire", {"cipher_keys": 2, "coins": 260},
     "⚡ Trigger Green-Wave Traffic Hack (-20% Traffic)", "Every traffic light along {realm} locked green!", "drones_hacked", {"nitro_cores": 2}),
    ("Emergency weather telemetry shows {primary_h} spiking across {stage_name} in three minutes.",
     "🏎️ Engage All-Weather Aero Flaps (+Full Nitro)", "Downforce locked for extreme {primary_h}!", "scout_drift", {"nitro_cores": 2},
     "📡 Calibrate Thermal NVG Scope (+12s Aim Time)", "Zero-visibility optics locked on target!", "scout_snipers", {"scrap": 4, "coins": 210}),
    ("A defector from {faction} left a dead-drop locker behind {stage_name}'s fuel depot.",
     "🔥 Risk Opening the Timed Vault (+Chips & Coins)", "Clutch grab before security shutters slammed!", "train_intercept", {"syndicate_chips": 2, "coins": 300},
     "🛡️ Grab Safe Armor Kits (+Armor Shield)", "Zero alarm—fresh hull bracing installed!", "wax_shield", {"scrap": 6}),
    ("Scout drones spotted {boss}'s personal interceptor refueling two kilometers ahead of {stage_name}.",
     "🔧 Sabotage Their Fuel Injector (-10% Boss Speed)", "Kiran slipped sand into {boss}'s reserve line!", "sabotaged_viper", {"nitro_cores": 1, "coins": 180},
     "💻 Clone Their VIP Transponder (-20% Traffic)", "Roadblock gates lift automatically ahead!", "clean_toll_lane", {"cipher_keys": 1, "syndicate_chips": 1}),
    ("Heavy {faction} gun-trucks are converging on {stage_name} from both north and south ramps.",
     "🎯 Set Up Elevated Overpass Ambush (+12s Aim Time)", "High ground secured above the convoy!", "scout_snipers", {"scrap": 4, "cipher_keys": 1},
     "⚡ Burn Through the Center Gap (+Full Nitro)", "Direct redline charge catches them off guard!", "scout_drift", {"nitro_cores": 2, "coins": 220}),
    ("Kiran patched together a makeshift EMP capacitor from salvaged {realm} parts.",
     "⚡ Discharge Capacitor on Patrol Grid (-20% Traffic)", "Half of {faction}'s patrol vans stall out!", "drones_hacked", {"coins": 260, "scrap": 3},
     "🔥 Channel Charge Into Turbo Coils (+Full Nitro)", "Instant 100% plasma Nitro charge!", "train_intercept", {"nitro_cores": 2}),
    ("{faction} locked down the checkpoint bridges leading out of {stage_name}.",
     "💻 Spoof Bridge Hydraulics (+12s Time)", "Drawbridge drops flat right in front of your bumper!", "clean_hotwire", {"cipher_keys": 1, "coins": 240},
     "🔧 Bolt Ram-Prow Bumpers (+Armor Shield)", "Ready to smash straight through roadblocks!", "wax_shield", {"scrap": 5, "syndicate_chips": 1}),
    ("Zoya uncovered a secret supply manifest linking {boss} directly to Aether-Prime's high command.",
     "📡 Upload Manifest to Underground Network (+Chips)", "Street cred explodes across all 50 Realms!", "drones_hacked", {"syndicate_chips": 2, "coins": 280},
     "🎯 Track High-Value Escort Targets (+12s Aim Time)", "Every commander in {stage_name} is now tagged!", "scout_snipers", {"cipher_keys": 2}),
    ("Final tactical prep before pushing deeper into {realm} against {faction}'s inner guard!",
     "⚡ Full Redline Overclock (+Full Nitro & Coins)", "Engine howling at 8,500 RPM—let's roll!", "scout_drift", {"nitro_cores": 2, "coins": 320},
     "🛡️ Fortify Tactical Rig (+Armor & Scrap)", "Built to outlast {boss}'s hardest wave!", "wax_shield", {"scrap": 6, "syndicate_chips": 1}),
]


def _apply_twist(cfg: Dict[str, Any], ch_id: int, stage: int, pid: int) -> str:
    name, delta = MISSION_TWISTS[(ch_id * 13 + stage * 7 + pid * 3) % len(MISSION_TWISTS)]
    for k, v in delta.items():
        if isinstance(v, str):
            cfg[k] = v
        elif isinstance(v, int):
            cfg[k] = int(cfg.get(k, 0)) + v
        else:
            cfg[k] = round(float(cfg.get(k, 1.0)) + v, 2)
    cfg["police"] = min(5, max(1, int(cfg.get("police", 1))))
    cfg["speed_mult"] = round(min(2.25, float(cfg.get("speed_mult", 1.0))), 2)
    cfg["time_limit"] = max(40, int(cfg.get("time_limit", 58)))
    cfg["twist"] = name
    return name


def _generate_chapter_stage(ch_meta: Dict[str, Any], stage_in_chapter: int) -> Dict[str, Any]:
    ch_id = int(ch_meta["chapter_id"])
    total_st = int(ch_meta.get("stages", 8))
    global_stage = 5 + (ch_id - 2) * 8 + stage_in_chapter
    st_names = ch_meta.get("stage_names") or [f"Sector {i}" for i in range(1, total_st + 1)]
    stage_name = st_names[min(len(st_names) - 1, stage_in_chapter - 1)]
    sig_mech = ch_meta.get("signature_mechanic", "time_attack")
    sec_mech = ch_meta.get("secondary_mechanic", "wind_gust")
    faction = ch_meta.get("faction", f"{ch_meta['title']} Syndicate")
    boss_quote = ch_meta.get("boss_quote", "Nobody leaves this realm alive!")
    arc_id = int(ch_meta.get("arc_id", ((ch_id - 1) // 10) + 1))

    parts = []
    scale = 1.0 + (ch_id - 1) * 0.16 + (stage_in_chapter - 1) * 0.04

    for pid in range(1, 26):
        act = min(5, ((pid - 1) // 5) + 1)
        is_ch_boss = (pid == 25 and stage_in_chapter == total_st)
        is_stage_boss = (pid == 25 and stage_in_chapter < total_st)
        is_mid_boss = (pid == 15)

        if pid % 5 == 1:
            spk = SPEAKERS_POOL[(ch_id * 5 + stage_in_chapter * 3 + pid) % len(SPEAKERS_POOL)]
            beat = INTEL_BEATS[(ch_id * 3 + stage_in_chapter * 2 + act) % len(INTEL_BEATS)]
            fmt_kw = dict(
                boss=ch_meta["boss"], boss_quote=boss_quote, faction=faction,
                stage_name=stage_name, realm=ch_meta["realm"],
                primary_h=sig_mech.replace("_", " ").upper(),
                secondary_h=sec_mech.replace("_", " ").upper(),
            )
            dlg_line = beat[0].format(**fmt_kw)
            parts.append({
                "part_id": pid,
                "act": act,
                "act_title": f"Act {act}: {stage_name}",
                "title": f"{stage_name} — Tactical Intel {act}",
                "play_mode": "HYBRID",
                "web_mode": "story",
                "speaker": spk,
                "dialogue": f"[{ch_meta['arc_name']} • {faction}] {dlg_line}",
                "hint": f"Hazards: {fmt_kw['primary_h']}" + (f" + {fmt_kw['secondary_h']}" if stage_in_chapter >= 5 else ""),
                "choices": [
                    {"id": "a", "label": beat[1].format(**fmt_kw), "outcome": beat[2].format(**fmt_kw), "flag": beat[3], "bonus": dict(beat[4])},
                    {"id": "b", "label": beat[5].format(**fmt_kw), "outcome": beat[6].format(**fmt_kw), "flag": beat[7], "bonus": dict(beat[8])},
                ],
                "rewards": {"coins": int(280 * scale), "scrap": 2 + (ch_id // 4)},
            })
        else:
            mode_cycle = ["race", "sniper", "gunner", "race"]
            wmode = "boss_race" if (is_ch_boss or is_stage_boss or is_mid_boss) else mode_cycle[(ch_id + pid + stage_in_chapter) % len(mode_cycle)]
            cfg: Dict[str, Any] = {
                "biome": ch_meta["biome"],
                "weather": ch_meta["weather"],
                "mechanic": sig_mech,
                "secondary_mechanic": sec_mech if (stage_in_chapter >= 5 or ch_id >= 25) else "",
                "chapter_id": ch_id,
                "arc_id": arc_id,
                "speed_mult": round(min(2.15, 1.04 + (ch_id - 1) * 0.02 + stage_in_chapter * 0.014), 2),
                "distance": int(2000 + min(3400, ch_id * 65) + stage_in_chapter * 85 + pid * 28),
                "time_limit": int(max(48, 66 + (ch_id // 3))),
                "traffic": min(24, 10 + (ch_id // 4) + (stage_in_chapter // 2)),
                "police": min(5, 1 + (ch_id // 8) + (1 if stage_in_chapter >= 5 else 0)),
                "targets": min(20, 6 + (ch_id // 5) + (stage_in_chapter // 2)),
                "enemy_speed": round(min(2.5, 1.15 + ch_id * 0.024 + stage_in_chapter * 0.035), 2),
                "heavy_bonus": arc_id - 1 + (1 if stage_in_chapter >= 6 else 0),
                "counter_snipers": ch_id >= 2 or pid >= 6,
            }
            twist = "" if (is_ch_boss or is_stage_boss) else _apply_twist(cfg, ch_id, stage_in_chapter, pid)
            if is_ch_boss or is_stage_boss or is_mid_boss:
                cfg["boss_name"] = ch_meta["boss"] if is_ch_boss else (f"{faction} Commander" if is_stage_boss else f"{faction} Ace")
                cfg["boss_color"] = ch_meta["boss_color"]
                if is_ch_boss:
                    cfg["mechanic"] = "boss_gauntlet"
                    cfg["secondary_mechanic"] = sig_mech

            rew: Dict[str, int] = {"coins": int((380 if not is_ch_boss else 2200) * scale), "scrap": 3 + (ch_id // 4)}
            if pid % 5 == 0:
                rew["nitro_cores"] = 1 + (ch_id // 8)
            if pid % 10 == 0:
                rew["cipher_keys"] = 1 + (ch_id // 10)
            if is_ch_boss or is_stage_boss:
                rew["blueprints"] = (3 + (arc_id // 2)) if is_ch_boss else 1
                rew["syndicate_chips"] = (4 + (arc_id // 2)) if is_ch_boss else 2
            elif is_mid_boss:
                rew["syndicate_chips"] = 1

            dlg_txt = (
                f"{ch_meta['boss']}: «{boss_quote}»"
                if is_ch_boss
                else f"Ch.{ch_id} {ch_meta['title']} ({faction}) • {stage_name}: {ch_meta['theme']}"
            )
            parts.append({
                "part_id": pid,
                "act": act,
                "act_title": f"Act {act}: {stage_name}",
                "title": (
                    f"👑 CH.{ch_id} BOSS: {ch_meta['boss']}"
                    if is_ch_boss
                    else (
                        f"⚔️ Stage {stage_in_chapter} Boss: {stage_name}"
                        if is_stage_boss
                        else (
                            f"🔥 Vanguard Duel: {stage_name}"
                            if is_mid_boss
                            else f"{stage_name} — {wmode.upper()} Op {pid}" + (f" · {twist}" if twist else "")
                        )
                    )
                ),
                "play_mode": "WEB_3D",
                "web_mode": wmode,
                "speaker": ch_meta["boss"] if is_ch_boss else ("Kiran" if wmode in ("race", "boss_race") else "Zoya"),
                "dialogue": dlg_txt,
                "mission_config": cfg,
                "rewards": rew,
            })

    return {
        "chapter_id": ch_id,
        "stage_id": stage_in_chapter,
        "global_stage_id": global_stage,
        "stage_title": f"Ch.{ch_id} S{stage_in_chapter}: {stage_name} ({ch_meta['realm']})",
        "faction": faction,
        "signature_mechanic": sig_mech,
        "secondary_mechanic": sec_mech,
        "total_parts": len(parts),
        "parts": parts,
    }


class CampaignStore:
    def __init__(self):
        self.roadmap = json.loads((CHAPTERS_DIR / "roadmap.json").read_text(encoding="utf-8"))
        self.ch01_ops = json.loads((CHAPTERS_DIR / "ch01_syndicate_ops.json").read_text(encoding="utf-8"))
        self.ops_by_id = {c["op_id"]: (idx + 1, c) for idx, c in enumerate(self.ch01_ops["contracts"])}
        self.catalog = json.loads((CATALOG_DIR / "vehicles_and_weapons.json").read_text(encoding="utf-8"))
        self.open_city = json.loads((WORLD_DIR / "open_city_map.json").read_text(encoding="utf-8"))
        self.stashes_by_id = {s["id"]: s for s in self.open_city["stashes"]}
        self.ramps_by_id = {r["id"]: r for r in self.open_city["stunt_ramps"]}
        self.districts_by_id = {d["id"]: d for d in self.open_city["districts"]}
        self.adventure_heists = json.loads((WORLD_DIR / "adventure_heists.json").read_text(encoding="utf-8"))
        self.heists_by_id = {h["heist_id"]: h for h in self.adventure_heists["heists"]}
        self.year1_saga = json.loads((CHAPTERS_DIR / "year1_saga.json").read_text(encoding="utf-8"))
        self.chapters_by_id = {c["chapter_id"]: c for c in self.year1_saga["chapters"]}
        self.difficulty_tiers = {d["id"]: d for d in self.year1_saga.get("difficulty_tiers", [])}

        self.stages: Dict[tuple[int, int], Dict[str, Any]] = {}
        self.parts_index: Dict[tuple[int, int, int], Dict[str, Any]] = {}

        # Load Handcrafted Chapter 1 (Stages 1..5 = 305 bespoke parts)
        for stage_id in range(1, 6):
            fpath = CHAPTERS_DIR / f"ch01_stage0{stage_id}_parts.json"
            if fpath.exists():
                doc = json.loads(fpath.read_text(encoding="utf-8"))
                self.stages[(1, stage_id)] = doc
                for part in doc["parts"]:
                    self.parts_index[(1, stage_id, part["part_id"])] = part

        # Build Chapters 2..50 (49 * 8 = 392 Stages -> 397 Total Stages, 10,105 Playable Parts!)
        for ch_meta in self.year1_saga["chapters"]:
            cid = ch_meta["chapter_id"]
            if cid == 1:
                continue
            n_stages = int(ch_meta.get("stages", 8))
            for sid in range(1, n_stages + 1):
                doc = _generate_chapter_stage(ch_meta, sid)
                self.stages[(cid, sid)] = doc
                for part in doc["parts"]:
                    self.parts_index[(cid, sid, part["part_id"])] = part

        self.stage_ids = [1, 2, 3, 4, 5]
        self.chapter_ids = sorted(self.chapters_by_id.keys())
        self.ch01_st01 = self.stages[(1, 1)]
        self.ch01_st02 = self.stages.get((1, 2))
        self.parts_by_id = {p["part_id"]: p for p in self.ch01_st01["parts"]}

        self.vehicles_by_id = {v["car_id"]: v for v in self.catalog["vehicles"]}
        self.weapons_by_id = {w["weapon_id"]: w for w in self.catalog["weapons"]}
        self.season_pass_by_week = {w["week"]: w for w in self.catalog.get("season_pass_52w", [])}
        self.daily_ops_by_key = {o["op_key"]: o for o in self.catalog.get("daily_operations", [])}

    def get_stage_count(self, chapter_id: int = 1) -> int:
        ch = self.chapters_by_id.get(chapter_id)
        return int(ch.get("stages", 5 if chapter_id == 1 else 8)) if ch else 5

    def get_stage(self, chapter_id: int = 1, stage_id: int = 1) -> Optional[Dict[str, Any]]:
        return self.stages.get((chapter_id, stage_id))

    def get_chapter_stages(self, chapter_id: int = 1) -> List[Dict[str, Any]]:
        n_st = self.get_stage_count(chapter_id)
        return [self.stages[(chapter_id, sid)] for sid in range(1, n_st + 1) if (chapter_id, sid) in self.stages]

    def get_all_stages_ch01(self) -> List[Dict[str, Any]]:
        return self.get_chapter_stages(1)

    def get_part(self, part_id: int, chapter_id: int = 1, stage_id: int = 1) -> Optional[Dict[str, Any]]:
        return self.parts_index.get((chapter_id, stage_id, part_id))

    def get_difficulty_spec(self, difficulty: str = "standard") -> Dict[str, Any]:
        return self.difficulty_tiers.get(difficulty, {"id": "standard", "name": "Standard", "reward_mult": 1.0, "rep_mult": 1.0})

    def get_next_part_id(self, completed_part_ids: List[int], chapter_id: int = 1, stage_id: int = 1) -> int:
        st = self.get_stage(chapter_id, stage_id)
        if not st:
            return 1
        done = set(completed_part_ids)
        for pid in range(1, st["total_parts"] + 1):
            if pid not in done:
                return pid
        return st["total_parts"]

    def resolve_part_rewards(
        self, part_id: int, choice_id: Optional[str] = None, chapter_id: int = 1, stage_id: int = 1
    ) -> tuple[Dict[str, int], Optional[str], Optional[str]]:
        part = self.get_part(part_id, chapter_id, stage_id)
        if not part:
            raise ValueError(f"Unknown part {chapter_id}.{stage_id}.{part_id}")
        rewards = dict(part.get("rewards", {}))
        flag_key = None
        outcome_text = "Part completed!"
        if part["play_mode"] == "HYBRID" and part.get("choices"):
            selected = next((c for c in part["choices"] if c["id"] == choice_id), part["choices"][0])
            outcome_text = selected.get("outcome", outcome_text)
            flag_key = selected.get("flag")
            for k, v in selected.get("bonus", {}).items():
                rewards[k] = rewards.get(k, 0) + int(v)
        return rewards, flag_key, outcome_text

    def get_today_mutator(self) -> Dict[str, Any]:
        mutators = self.catalog["daily_mutators"]
        day_ordinal = datetime.now(timezone.utc).date().toordinal()
        return mutators[day_ordinal % len(mutators)]
