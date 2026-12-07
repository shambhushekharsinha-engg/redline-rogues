# Phase 2 (`v15.2`) — Core Gameplay Loops QA Checklist

Complete all checks below on Desktop Chrome and Android Chrome / Telegram Mini App before closing Phase 2:

## 1. Multi-Stage Central Gold Bank Heist
- [ ] Launch via `📋 DAILY → 🏦 MULTI-STAGE CENTRAL GOLD BANK HEIST` (or walk inside Bank Vault): confirm **0 coins** are awarded at start.
- [ ] Walk/drive through all 7 sequential states:
  1. `REACH_BANK` → Yellow Sky-Beam leads to Central Gold Bank.
  2. `ENTER_BANK` → Step through open doorway into lobby.
  3. `DISABLE_SECURITY` → Press `[E]` at blue Security Terminal; verify 4s live progress bar completes (walking away cancels cleanly).
  4. `ACCESS_VAULT` → Press `[E]` at orange Vault Door; verify 5.5s drill progress bar + security guards alert.
  5. `COLLECT_LOOT` → Press `[E]` at gold bar stack; verify **4★ SWAT Lockdown** triggers without instant coin payout yet.
  6. `ESCAPE_BANK` → Fight past SWAT & exit bank (`>36m`).
  7. `EVADE_POLICE` → Outrun police until `🔍 POLICE SEARCHING` finishes OR drive into **Spray-n-Pay** → confirm **🏆 BANK HEIST COMPLETE (+4,500 🪙)**, 90s Bank cooldown activates, and reward cannot be claimed twice.
- [ ] **Fail State Check:** Let SWAT eliminate you mid-heist → confirm **💀 BANK HEIST FAILED** banner with **0 🪙 awarded**, clean respawn at Safehouse, and **🔄 RETRY MISSION** restarts cleanly.

## 2. Project IGI Stealth-Extraction Operation (`OP SILENT RUNWAY`)
- [ ] Launch from Boot Screen **`🎯 IGI AIRFIELD OPS`** (or `📋 DAILY → 🎯 OP SILENT RUNWAY`).
- [ ] Verify all 4 stages: `INFILTRATE` → `SABOTAGE_SECURITY` (shoot 2 CCTV cameras OR sabotage 1 Red Alarm Panel) → `HACK_MAINFRAME` (4.5s inside IGI Command Bunker) → `EXTRACT` (hold 3s at green Helipad Extraction Zone OR lift off >14m in the Apache Strike Chopper).
- [ ] Verify **Ghost Stealth Bonus** (`+1,200 🪙`) is awarded if alarms were never tripped, and omitted if CCTV/alarm triggered.

## 3. Police AI State Machine (`CLEAR → DETECTED → PURSUIT → SEARCH → ESCAPED`)
- [ ] Verify `#policeStatusPill` transitions cleanly: flashing red/blue `🚨 PURSUIT` when spotted → amber `🔍 POLICE SEARCHING • Xs` when `>108m` out of sight → green `✅ POLICE EVADED` when timer hits 0.
- [ ] Verify 4★+ deploys the orbiting **Police Pursuit Chopper**.

## 4. Vehicle Handling & Physics
- [ ] Verify dedicated braking stops smoothly before engaging reverse, `Shift` drift slides predictably and recovers on release, and glancing building impacts preserve momentum without dead-stopping.
