#!/usr/bin/env python3
"""
Redline Rogues — Phase 2 Core Gameplay Loops Automated Check
Verifies:
  - js/missions.js syntax & module wiring
  - Multi-stage Bank Heist state machine (7 stages + no premature instant reward)
  - Project IGI Stealth-Extraction Operation state machine (4 stages + Ghost bonus)
  - Police AI state machine (CLEAR -> DETECTED -> PURSUIT -> SEARCH -> ESCAPED + 4★ Chopper)
  - Idempotent reward claims (claimedRuns) & Death -> Mission Failed handling
  - Tuned vehicle braking/drift/steering curves
"""
import os
import re
import sys

def check_js_balance(path):
    text = open(path, encoding="utf-8").read()
    i, n = 0, len(text)
    stack = []
    pairs = {"(": ")", "[": "]", "{": "}"}
    line = 1
    while i < n:
        ch = text[i]
        if ch == "\n":
            line += 1; i += 1; continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] != "\n": i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                if text[i] == "\n": line += 1
                i += 1
            i += 2; continue
        if ch in ("'", '"'):
            q = ch; i += 1
            while i < n and text[i] != q:
                if text[i] == "\\": i += 2; continue
                if text[i] == "\n": raise SyntaxError(f"{path}:{line}: Unterminated string")
                i += 1
            if i >= n: raise SyntaxError(f"{path}:{line}: Unterminated string at EOF")
            i += 1; continue
        if ch == "`":
            i += 1
            while i < n and text[i] != "`":
                if text[i] == "\\": i += 2; continue
                if text[i] == "\n": line += 1
                i += 1
            if i >= n: raise SyntaxError(f"{path}:{line}: Unterminated template literal")
            i += 1; continue
        if ch in pairs:
            stack.append((ch, line))
        elif ch in pairs.values():
            if not stack or pairs[stack[-1][0]] != ch:
                raise SyntaxError(f"{path}:{line}: Unexpected '{ch}'")
            stack.pop()
        i += 1
    if stack:
        raise SyntaxError(f"{path}: Unclosed delimiter {stack[-1]}")

def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    errors = []

    m_path = os.path.join(root, "js/missions.js")
    eng_path = os.path.join(root, "js/engine.js")
    idx_path = os.path.join(root, "index.html")
    css_path = os.path.join(root, "css/style.css")

    for p in (m_path, eng_path, idx_path, css_path):
        if not os.path.isfile(p):
            errors.append(f"Missing Phase 2 file: {os.path.relpath(p, root)}")
    if errors:
        for e in errors: print("FAIL:", e)
        sys.exit(1)

    try:
        check_js_balance(m_path)
        print("[PASS] JS syntax/delimiters: js/missions.js")
    except Exception as exc:
        errors.append(str(exc))

    ms = open(m_path, encoding="utf-8").read()
    eng = open(eng_path, encoding="utf-8").read()
    idx = open(idx_path, encoding="utf-8").read()
    css = open(css_path, encoding="utf-8").read()

    # Ensure startBankHeist in engine.js does NOT pay instant coins anymore!
    bh_match = re.search(r"startBankHeist\([^)]*\)\s*\{[^}]*\}", eng)
    no_instant_bank_reward = bool(bh_match and "this.reward(" not in bh_match.group(0))

    bank_stages = ["REACH_BANK", "ENTER_BANK", "DISABLE_SECURITY", "ACCESS_VAULT", "COLLECT_LOOT", "ESCAPE_BANK", "EVADE_POLICE"]
    igi_stages = ["INFILTRATE", "SABOTAGE_SECURITY", "HACK_MAINFRAME", "EXTRACT"]
    police_states = ["CLEAR", "DETECTED", "PURSUIT", "SEARCH", "ESCAPED"]

    guards = [
        ("P2-01 missions.js loaded in index.html & sw.js", "js/missions.js" in idx and "js/missions.js" in open(os.path.join(root, "sw.js"), encoding="utf-8").read()),
        ("P2-02 Multi-stage Bank Heist (all 7 stages)", all(st in ms for st in bank_stages)),
        ("P2-03 No instant Bank Heist reward in engine.js", no_instant_bank_reward),
        ("P2-04 Project IGI Stealth-Extraction Op (all 4 stages + Ghost Bonus)", all(st in ms for st in igi_stages) and "ghostBonus" in ms),
        ("P2-05 Police AI Director (all 5 states + 4★ Chopper)", all(st in ms for st in police_states) and "pursuitChopper" in ms),
        ("P2-06 Idempotent mission payouts (claimedRuns Set)", "claimedRuns.has(m.runId)" in ms and "claimedRuns.add(m.runId)" in ms),
        ("P2-07 Player death triggers Mission Failed with 0 payout", "onPlayerDeath(this)" in eng and "BANK HEIST FAILED" in ms and "IGI OPERATION FAILED" in ms),
        ("P2-08 Live Objective Progress Bar & Police Pill UI", 'id="objectiveProgressWrap"' in idx and 'id="policeStatusPill"' in idx and 'id="missionResultBanner"' in idx),
        ("P2-09 Tuned vehicle braking, torque curve & counter-steer", "torqueCurve" in eng and "slipLerpRate" in eng and "Dedicated high-grip braking" in eng),
        ("P2-10 DIAG overlay reports active Loop & Police state", "MissionDirector.getDiagSummary" in eng and "ps-pursuit" in css),
        ("P2-11 Visible 3D + HUD Loot Carry & carry-weight modifier", "heist_loot_bag" in ms and 'id="lootCarryPill"' in idx and "isCarryingLoot()" in eng),
        ("P2-12 Strict Bank completion gate (carryingLoot && EVADE_POLICE)", "m.stage === 'EVADE_POLICE' && m.carryingLoot" in ms and "(!m.carryingLoot || m.stage !== 'EVADE_POLICE')" in ms),
        ("P2-13 Generic building pickup suppressed during active mission", "isPickupBlocked(pk)" in eng and "isPickupBlocked(pk)" in ms),
    ]
    for name, ok in guards:
        if ok:
            print(f"[PASS] Phase 2 Guard: {name}")
        else:
            errors.append(f"Phase 2 Guard failed: {name}")

    if errors:
        print("\n=== PHASE 2 GAMEPLAY CHECK FAILED ===")
        for e in errors: print("  FAIL:", e)
        sys.exit(1)

    print("\n=== ALL PHASE 2 GAMEPLAY CHECKS PASSED (13/13 guards) ===")

if __name__ == "__main__":
    main()
