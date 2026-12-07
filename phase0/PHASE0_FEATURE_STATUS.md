# Redline Rogues — Phase 0 v14 Feature Status Sheet

**Baseline Audited:** `redline-rogues-v14-photoreal-openworld.zip` (preserved untouched)
**Stabilized Branch Target:** `feature/v15-foundation` (Phase 0 fixes applied, no full rewrite)
**Audit Rule:** No feature is marked `Working (Verified)` until tested on real Desktop + Android Telegram hardware. Static/code-verified items are marked honestly below.

## 1. Feature Inventory & Honest Status

| System / Feature | v14 Raw Audit Status | Phase 0 Fix Applied? | Current Status | Notes / Known Gaps |
| :--- | :--- | :--- | :--- | :--- |
| **Boot & Three.js CDN Loader** | **Broken (Edge Case)** | Yes (BUG-01) | **Partial (Needs Hardware Test)** | Sequential CDN fallback + visible error if offline/blocked. Still depends on external CDN (bundle local Three.js in Phase 1/3). |
| **WebGL Renderer & Context Loss** | **Partial** | Yes (BUG-07) | **Partial (Needs Hardware Test)** | Added `webglcontextlost`/`restored` recovery banner; needs thermal/app-switch test on Android Telegram WebView. |
| **Service Worker (`sw.js`)** | **Placeholder** | Yes (BUG-11) | **Partial** | Now safely registers only on `https:` / `localhost`; offline startup still requires bundling Three.js locally later. |
| **Diagnostics & FPS Telemetry** | **Placeholder** | Yes (BUG-12) | **Working (Code-Verified)** | Added `[F3]` / `📊 DIAG` live overlay (FPS, ms, draw calls, triangles, VRAM geo/tex, JS heap, DPR, entities). |
| **On-Foot Movement & Camera** | **Working (Needs Test)** | Yes (BUG-03) | **Partial (Needs Hardware Test)** | Fixed stuck keys on tab blur/modal open; wall-sliding collisions & watchtower ramp heights need manual QA. |
| **Touch Controls (Android)** | **Broken (Chopper)** | Yes (BUG-03, 04) | **Partial (Needs Hardware Test)** | Fixed double-tap synthetic click & added Chopper Descend via `💨` button (`isChopperDescending()`); needs real phone check. |
| **Weapon HUD & 6 Weapons** | **Broken (Boot Desync)** | Yes (BUG-02) | **Partial (Needs Hardware Test)** | Fixed boot mismatch (slot 4 Vortex-47 now synced on init); 6 weapons + 6x scope + grenades need gameplay balance pass. |
| **Vehicles, Driving & Drift** | **Partial** | Yes (BUG-05) | **Partial (Needs Hardware Test)** | Speed-sensitive steering & drift loop exist; primitive meshes to be replaced in Phase 1, handling tuned in Phase 2. |
| **NFS Long Circuits & AI Rivals** | **Broken (Memory/Phantom)** | Yes (BUG-05) | **Partial (Needs Hardware Test)** | Fixed ended race rivals leaking in `this.vehicles` and causing phantom `[E]` interact prompts; gates now disposed. |
| **Helicopter / Aircraft Flight** | **Partial** | Yes (BUG-04) | **Partial (Needs Hardware Test)** | Touch descend wired; flight collisions against tall buildings & rocket aiming need Phase 2 polish. |
| **Bank Heist & Vault Pickups** | **Placeholder / Exploit** | Yes (BUG-08) | **Placeholder (Hardened)** | Enforced `pk.cooldown` (90s bank/vault, 60s bunker) to stop instant coin farming; full multi-stage state machine scheduled for **Phase 2**. |
| **IGI Airfield (CCTV/Alarms/AI)** | **Partial** | — | **Partial (Needs Hardware Test)** | Vision cones, rotating CCTV, alarm panels, barrels exist; patrol pathing/cover/extraction loop scheduled for **Phase 2**. |
| **50-Chapter Campaign Loop** | **Placeholder (Template)** | — | **Placeholder** | Procedural 50×3 template works mechanically, but mission variety is still combat/race templates — redesign in **Phase 5**. |
| **Particles / Tracers Memory** | **Broken (VRAM Leak)** | Yes (BUG-06) | **Working (Code-Verified)** | Added explicit `.geometry.dispose()` and `.material.dispose()` on grenade, tracer, particle, and race-gate cleanup. |
| **Local Save / Export / Import** | **Partial (Unvalidated)** | Yes (BUG-09, 10) | **Partial (Needs Hardware Test)** | Added `schemaVersion: 1`, `sanitizeSave()` clamping/NaN guard, and restored `rankBadge` on load. Cloud sync is **Phase 4**. |
| **Backend DB & CI Pipeline (v9.1)** | **Partial (SQLite only)** | Documented | **Needs Phase 0 CI Fix** | `backend/database.py` currently uses `sqlite3` even when `DATABASE_URL` is non-sqlite; `test_v7_security.py` hits `428 CAPTCHA_REQUIRED` on shared test user. |

## 2. Phase 0 Bugs Fixed in This Foundation Patch
1. **BUG-01:** Deterministic Three.js CDN fallback + explicit error UI if `window.THREE` fails or WebGL cannot initialize.
2. **BUG-02:** Weapon dock initial highlight and readout synchronized with `player.weaponIdx` (`3`, Vortex-47 Carbine) on boot.
3. **BUG-03:** `Input.resetAll()` wired to `window.blur`, `document.visibilitychange`, and modal opening to eliminate stuck movement/firing.
4. **BUG-04:** Mobile/Touch Chopper descent mapped via `Input.isChopperDescending()` (`C` on PC, `💨` on Touch) + suppressed duplicate `touchstart` + synthetic `click` double-firing.
5. **BUG-05:** `cleanupRaceEntities()` purges ended AI rivals from `this.vehicles` and disposes race gate geometries/materials.
6. **BUG-06:** Full GPU geometry & material disposal added for grenades, tracers, explosion spheres, sparks, and tire smoke.
7. **BUG-07:** Added `webglcontextlost` / `webglcontextrestored` listeners and recovery overlay.
8. **BUG-08:** Enforced building pickup cooldowns (`90s` Vault/Bank, `60s` Bunker/Intel) and ticked cooldown timers every frame.
9. **BUG-09:** Extracted `updateRankBadge()` and called it in `init()` and `importSave()` so returning players keep their rank.
10. **BUG-10:** Added `schemaVersion: 1` and `sanitizeSave()` to block NaN/out-of-range corruption in `localStorage` and imported save codes.
11. **BUG-11:** Registered `sw.js` safely only on `https:` / `localhost` (avoiding `file://` errors).
12. **BUG-12:** Implemented live FPS, frame time (ms), draw calls, triangles, VRAM counts, JS heap, and entity counts in the `[F3]` / `📊 DIAG` overlay.
