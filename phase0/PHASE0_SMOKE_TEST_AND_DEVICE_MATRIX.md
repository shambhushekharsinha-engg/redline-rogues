# Phase 0 — Repeatable Smoke-Test Checklist & Device Matrix

Run this checklist on **at least 1 Desktop browser** and **1 physical Android phone inside Telegram Mini App** before exiting Phase 0.

## A. Device / Browser Test Matrix (Record Real Numbers Using `📊 DIAG`)

| Device / OS | Browser / Container | Screen & DPR | Preset | Load Time (s) | Avg FPS (1 min) | Avg FPS (15 min) | Draw Calls | VRAM (Geo/Tex) | Pass / Fail | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Desktop PC (Windows) | Chrome / Edge | 1920×1080 (DPR 1.25) | ULTRA | <2s | 76.8–90.0 | _TBD_ | 243 | 1231 / 26 | PASS | 0 console errors; JS Heap 28.6–38.1 MB |
| Android Phone (Before P0.2) | Mobile Chrome (Desktop Site) | DPR 2.00 | ULTRA | _TBD_ | 7.7 (135ms) | — | 122 | 680 / 23 | FAIL (Fixed in P0.2) | Mobile HUD clipped + ULTRA default too heavy on mobile GPU |
| Android Phone (After P0.2) | Mobile Chrome (Mobile View) | DPR 0.85 | FAST (Auto) | <2s | 58.8 (17.0ms) | _TBD_ | 112 | 583 / 19 | PASS (Sky fixed in P0.3) | JS Heap 16.3 MB; ~2-3 FPS dip across presets |
| Android Phone (After P0.2) | Telegram Mini App | DPR 0.85 | FAST (Auto) | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | Re-test after Phase 0.2 hotfix |
| Android Phone (After P0.2) | Telegram Mini App | DPR 1.25 | HIGH | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | Re-test after Phase 0.2 hotfix |

## B. Repeatable Phase 0 Smoke-Test Checklist

1. **Startup & Loading**
   - [ ] Page loads cleanly with zero red errors in DevTools Console.
   - [ ] Boot progress reaches 100% and shows the 3 deployment buttons.
   - [ ] Test blocking CDN (DevTools Offline): clean error message appears instead of uncaught crash.
2. **UI & Initial Sync**
   - [ ] Weapon slot `4` (`VORTEX`) is highlighted and readout shows `VORTEX-47 CARBINE` / `36 / ∞`.
   - [ ] Tap `📊 DIAG` (or press `F3`): live FPS, ms, Draw Calls, and VRAM counters update every 250ms.
3. **Controls & Focus Stability**
   - [ ] Desktop: `WASD`, mouse drag look, `[L]` pointer lock, `1–6` weapon keys, `[P]` 1st/3rd person, `[V]` scope, `[G]` grenade.
   - [ ] Focus test: hold `W`, then Alt-Tab or open `[M]` World Map — player stops moving cleanly (no stuck input).
   - [ ] Android Touch: Left analog joystick walks/steers smoothly, right-side drag rotates camera, action buttons fire once per tap (no double-fire).
4. **Vehicles, Racing & Chopper**
   - [ ] Walk to Apex GT-R, press `[E]` / `🚗` to enter, drive, hold `Shift` to drift, press `Space` for Nitro, press `[E]` to exit cleanly.
   - [ ] Launch `Harbor–Canyon Express`, drive 2+ checkpoints, finish or switch mode — confirm no phantom `[E]` prompts remain where rivals were.
   - [ ] Enter Attack Chopper (`-28, 74`): ascend (`Space`/`⚡`), descend (`C`/`💨`), fire rocket (`F`/`🔥`), land and exit safely.
5. **Combat, Buildings & Cooldowns**
   - [ ] Walk inside Ammo-Nation Gun Shop (right of spawn) without clipping through walls; press `[E]` to refill ammo/armor.
   - [ ] Walk inside Central Gold Bank Vault, press `[E]` once → triggers 4★ SWAT + 90s cooldown; pressing `[E]` again shows cooldown toast instead of farming coins.
   - [ ] Fast-travel to IGI Airfield (`[M]` Map): shoot a guard (verify headshot multiplier + killfeed), shoot a rotating CCTV camera, shoot a red fuel barrel, climb a sniper watchtower ramp.
6. **Save, Reload & Import Validation**
   - [ ] Earn cash/rep or buy 1 garage upgrade → reload browser → confirm cash, rep, rank badge, and upgrade persist.
   - [ ] Export Save Code → paste invalid garbage (`abc123`) → confirm clean error toast without wiping save.
   - [ ] Paste valid exported Save Code → confirm state restores cleanly.
7. **15-Minute Sustained Memory Check**
   - [ ] Open `📊 DIAG`, drive + fire weapons + trigger explosions for 5–15 minutes → confirm `VRAM geo/tex` stabilizes and does not climb infinitely.

## C. Reproducible Bug Report Template
```markdown
### BUG-ID: [Short Title]
- **Device / OS / Browser:**
- **Build / Commit:**
- **Graphics Preset & Mode:**
- **Steps to Reproduce:**
  1.
  2.
- **Expected Result:**
- **Actual Result:**
- **Console / Network / Backend Log Snippet:**
- **Severity:** Blocker / High / Medium / Low
```
