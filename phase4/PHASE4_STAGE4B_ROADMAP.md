# Redline Rogues — Stage 4B Wider Project Assessment & Next Milestones

## 1. Campaign & Progression Expansion
- **Exists:** 50 chapters × 3 parts, 52-week Mastery Pass, Garage Lv.1–25, 12 paints, 6 weapons, Endless Siege.
- **Incomplete:** Browser-only `completedParts` lacks server-side anti-cheat verification (`trustStatus = unverified_browser`).
- **Missing:** Server-verified chapter/part completion tokens for browser ops.
- **Dependencies:** Stage 4A cloud-save + Stage 3B endpoints.
- **Order:** Phase 5.1.
- **Test:** Automated API + Playwright E2E progression tests.

## 2. Gameplay Systems & Mission Completeness
- **Exists:** 7-stage Bank Heist, 4-stage `OP SILENT RUNWAY`, 5-state Police AI, NFS circuits, Apache flight.
- **Incomplete:** Additional open-world heists/contracts beyond Bank & Airfield.
- **Missing:** Multi-biome syndicate contracts and dynamic wanted-heat persistence.
- **Dependencies:** `js/missions.js`.
- **Order:** Phase 5.2.
- **Test:** `phase2_gameplay_check.py` + browser playtests.

## 3. World Content, Exploration & Environment Polish
- **Exists:** 6 km × 6 km 5-biome world, 8 enterable buildings, 10 GLB starter models.
- **Incomplete:** Remaining procedural vehicles/props/buildings not yet replaced with GLBs.
- **Missing:** Additional Blender GLB packs (civilians, sedans, skyscrapers, biome landmarks).
- **Dependencies:** Phase 1 `AssetManager` + `PHASE1_BLENDER_GLB_CONVENTION.md`.
- **Order:** Phase 5.3.
- **Test:** `phase1_asset_check.py` + `📊 DIAG` `0 fb, glb-full`.

## 4. Audio, Effects & Visual Feedback
- **Exists:** Procedural Web Audio (`audio.js`), NVG/Slow-Mo overlays, tracers, explosions.
- **Incomplete:** Spatial 3D audio attenuation and richer hit/UI feedback.
- **Missing:** Distance-attenuated SFX and engine-gear shift audio polish.
- **Dependencies:** `audio.js`, `engine.js`.
- **Order:** Phase 6.1.
- **Test:** Browser audio/visual QA.

## 5. Performance & Memory Optimization
- **Exists:** 250 m × 250 m `WorldStreamer`, `InstancedMesh` batching (`11b`), LOD culling, adaptive quality.
- **Incomplete:** 15-minute sustained thermal/VRAM soak on target hardware.
- **Missing:** Geometry/texture pooling for projectiles and dynamic NPCs.
- **Dependencies:** `js/streaming.js`.
- **Order:** Phase 6.2.
- **Test:** `phase3_perf_check.py` + `📊 DIAG` soak test.

## 6. UI/UX & Mobile Browser Experience
- **Exists:** Desktop-first `ULTRA` HUD, mobile `⚙️ MENU` drawer, portrait clearance, Cloud Sync UI.
- **Incomplete:** Desktop HUD polish & keybind/settings modal.
- **Missing:** Remappable keybinds, graphics/audio sliders, and clearer cloud conflict diff preview.
- **Dependencies:** `index.html`, `style.css`, `cloud_sync.js`.
- **Order:** Phase 6.3.
- **Test:** `phase0_static_check.py` + Playwright viewport tests.

## 7. Web Beta Readiness
- **Exists:** FastAPI + Caddy HTTPS, Docker Compose, GitHub Actions CI (SQLite + PostgreSQL 16).
- **Incomplete:** Production PostgreSQL migration & env cutover (pending separate approval).
- **Missing:** Production `REFRESH_ENCRYPTION_KEYS`, `ALLOWED_ORIGINS`, and DB backup/restore runbook.
- **Dependencies:** Stage 4B sign-off + production cutover approval.
- **Order:** Phase 4C / Web Beta.
- **Test:** Staging smoke + `69+` CI tests.

## 8. Future Windows Packaging
- **Exists:** Zero-build `frontend/` + `three.min.js` / `GLTFLoader.js` + `phase3/PHASE3_DESKTOP_AND_PACKAGING_ROADMAP.md`.
- **Incomplete:** Electron/Tauri wrapper & local-bundled Three.js.
- **Missing:** `electron-builder` / Tauri config, offline `.glb` bundling, Windows Store MSIX.
- **Dependencies:** Web Beta sign-off.
- **Order:** Phase 7.1.
- **Test:** Offline Windows `.exe` launch + `0 fb, glb-full`.

## 9. Future Android Packaging
- **Exists:** `capacitor.config.json`, `deploy/PLAY_STORE_GUIDE.md`, `sw.js`.
- **Incomplete:** Signed `.aab` build & Play Console asset/privacy checklist.
- **Missing:** Capacitor sync + Android Studio release signing.
- **Dependencies:** Web Beta sign-off.
- **Order:** Phase 7.2.
- **Test:** Physical Android `.apk`/`.aab` smoke test.
