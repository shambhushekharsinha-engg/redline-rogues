# Phase 3 (`v15.3`) — World Streaming, Desktop-First Build & Packaging Plan

## 1. Phase 3 Performance Verification (Desktop Chrome)
Open `http://localhost:8080`, click **🏙️ ENTER OPEN WORLD**, and press **`F3`** (or click **`📊 DIAG`**):
- [ ] Confirm `v15.3-p3` and **`Assets: 10/10 GLB (0 fb, glb-full)`**.
- [ ] Check **`Draw Calls`**: should drop dramatically from the Phase 1/2 `~236–243` baseline down to **`~90–140`** on `ULTRA` (and even lower in `HIGH` / `FAST`) thanks to `THREE.InstancedMesh` batching of curbs, streetlamps, palms, pines, and skyscraper roof hardware.
- [ ] Check **`Chunks(250m): X/Y`** and **`ColQ: N`**: fast-travel (`[M]`) across **Harbor Metro → Red Canyon → Glacier Pass → IGI Airfield → Volcano Ring** and confirm `Chunks(250m)` updates smoothly while `VRAM geo/tex` stays completely flat (no memory creep during cross-map travel).
- [ ] Confirm **`Culled`** counts update cleanly when switching between `ULTRA`, `HIGH`, and `FAST`, and **`ColQ`** stays tiny (`0–12` local colliders checked per frame instead of scanning all 6km colliders).

## 2. Single-Codebase Packaging Strategy (Web → PC Desktop App → Play Store App)
Building the complete, polished Web version first (Phases 3 → 7) feeds **both** target platforms cleanly without maintaining separate codebases:
1. **Complete Web Version (Now — Phases 3 to 7):** Hosted over HTTPS on AWS EC2 / domain with PostgreSQL cloud saves (Phase 4), full campaign variety (Phase 5), and spatial audio/polish (Phase 6).
2. **Computer (Windows PC) Version:** Wrap the finished `frontend/` + bundled local `three.min.js` & `GLTFLoader.js` inside **Electron** or **Tauri** to ship a native standalone Windows `.exe` installer with offline startup, fullscreen toggle, and dedicated keyboard/mouse lock.
3. **Android Play Store App:** Reuse the existing `capacitor.config.json` and `deploy/PLAY_STORE_GUIDE.md` in this repo to wrap the finished web build into a signed Android App Bundle (`.aab`) for Google Play Console—with zero engine rewrite.
