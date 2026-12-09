"""Centralized server-authoritative campaign progression eligibility service."""

from typing import Any, Dict, Optional, Tuple


def check_mission_eligibility(
    db: Any,
    campaign: Any,
    bundle: Dict[str, Any],
    chapter_id: int,
    stage_id: int,
    part_id: int,
) -> Tuple[bool, Optional[str], Optional[str], Optional[Dict[str, Any]]]:
    """Validate chapter, stage, and part existence and unlock prerequisites.

    Uses canonical server-side ``stage_progress`` records and user stats,
    never browser-submitted completion maps or unverified cloud saves.

    Returns ``(ok, error_code, detail, part_meta)``.
    """
    ch_meta = campaign.chapters_by_id.get(chapter_id)
    if not ch_meta:
        return False, "UNKNOWN_CHAPTER", "Unknown chapter (1..50)", None

    st_meta = campaign.get_stage(chapter_id, stage_id)
    if not st_meta:
        return False, "UNKNOWN_STAGE", "Unknown stage", None

    part = campaign.get_part(part_id, chapter_id, stage_id)
    if not part:
        return False, "UNKNOWN_PART", "Unknown stage/part", None

    user_id = bundle["user"]["user_id"]

    # Chapter unlock gate (Chapter 1 is always unlocked)
    if chapter_id > 1:
        g_pow = db.get_garage_power(bundle)
        u_rep = int(bundle["user"].get("rep_points", 0))
        req_pow = int(ch_meta.get("min_garage_power", 5))
        req_rep = int(ch_meta.get("min_rep", 0))
        if g_pow < req_pow and u_rep < req_rep:
            return (
                False,
                "CHAPTER_LOCKED",
                f"Chapter {chapter_id} locked: Reach Garage Power {req_pow} (you have {g_pow}) or {req_rep} Rep (you have {u_rep}).",
                None,
            )

    # Query canonical server-side stage_progress for this chapter
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT stage_id, part_id FROM stage_progress WHERE user_id = ? AND chapter_id = ?",
            (user_id, chapter_id),
        ).fetchall()

    completed_by_stage: Dict[int, set[int]] = {}
    for row in rows:
        sid = int(row["stage_id"])
        pid = int(row["part_id"])
        completed_by_stage.setdefault(sid, set()).add(pid)

    # Legitimate replay of an already-completed part is always allowed
    if part_id in completed_by_stage.get(stage_id, set()):
        return True, None, None, part

    # Stage unlock gate: previous stage in the same chapter must exist and be completed
    if stage_id > 1:
        prev_stage = campaign.get_stage(chapter_id, stage_id - 1)
        if not prev_stage:
            return False, "STAGE_LOCKED", f"Stage {chapter_id}.{stage_id} locked: prerequisite stage missing.", None
        prev_total = int(prev_stage.get("total_parts", len(prev_stage.get("parts", []))))
        prev_done = len(completed_by_stage.get(stage_id - 1, set()))
        if prev_done < prev_total:
            return (
                False,
                "STAGE_LOCKED",
                f"Stage {chapter_id}.{stage_id} locked: complete Stage {chapter_id}.{stage_id - 1} first ({prev_done}/{prev_total} parts).",
                None,
            )

    # Part unlock gate: previous part in the same stage must be completed
    if part_id > 1:
        if (part_id - 1) not in completed_by_stage.get(stage_id, set()):
            return (
                False,
                "PART_LOCKED",
                f"Part {chapter_id}.{stage_id}.{part_id} locked: complete Part {chapter_id}.{stage_id}.{part_id - 1} first.",
                None,
            )

    return True, None, None, part
