import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

SHARED_DIR = Path(__file__).resolve().parent.parent / "shared"
CHAPTERS_DIR = SHARED_DIR / "chapters"
CATALOG_DIR = SHARED_DIR / "catalog"


class CampaignStore:
    def __init__(self):
        self.roadmap = json.loads((CHAPTERS_DIR / "roadmap.json").read_text(encoding="utf-8"))
        self.ch01_ops = json.loads((CHAPTERS_DIR / "ch01_syndicate_ops.json").read_text(encoding="utf-8"))
        self.catalog = json.loads((CATALOG_DIR / "vehicles_and_weapons.json").read_text(encoding="utf-8"))

        self.stages: Dict[tuple[int, int], Dict[str, Any]] = {}
        self.parts_index: Dict[tuple[int, int, int], Dict[str, Any]] = {}

        for stage_id in range(1, 6):
            fpath = CHAPTERS_DIR / f"ch01_stage0{stage_id}_parts.json"
            if fpath.exists():
                doc = json.loads(fpath.read_text(encoding="utf-8"))
                self.stages[(1, stage_id)] = doc
                for part in doc["parts"]:
                    self.parts_index[(1, stage_id, part["part_id"])] = part

        self.stage_ids = sorted(sid for (_, sid) in self.stages.keys())
        self.ch01_st01 = self.stages[(1, 1)]
        self.ch01_st02 = self.stages.get((1, 2))
        self.parts_by_id = {p["part_id"]: p for p in self.ch01_st01["parts"]}

        self.vehicles_by_id = {v["car_id"]: v for v in self.catalog["vehicles"]}
        self.weapons_by_id = {w["weapon_id"]: w for w in self.catalog["weapons"]}

    def get_stage(self, chapter_id: int = 1, stage_id: int = 1) -> Optional[Dict[str, Any]]:
        return self.stages.get((chapter_id, stage_id))

    def get_all_stages_ch01(self) -> List[Dict[str, Any]]:
        return [self.stages[(1, sid)] for sid in self.stage_ids]

    def get_part(self, part_id: int, chapter_id: int = 1, stage_id: int = 1) -> Optional[Dict[str, Any]]:
        return self.parts_index.get((chapter_id, stage_id, part_id))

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
