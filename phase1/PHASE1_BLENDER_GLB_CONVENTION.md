# Redline Rogues — Phase 1 Blender / glTF 2.0 (`.glb`) Asset Convention Spec

This document defines the exact scale, coordinate, pivot, node-naming, PBR material, and mobile performance budgets for all 3D models in Redline Rogues (`v15.1+`). Any Blender-authored or CC0/licensed `.glb` exported to this spec can be dropped directly into `frontend/assets/models/` without editing engine JavaScript.

---

## 1. Units, Coordinate System & Pivot Rules

| Rule | Standard | Why It Matters |
| :--- | :--- | :--- |
| **Scale** | `1.0 unit = 1.0 meter` (`Apply Scale` in Blender: `Ctrl+A → Scale`) | Prevents giant/tiny cars and mismatched collision boxes |
| **Up Axis** | `+Y` Up (glTF 2.0 default; enable `+Y Up` in Blender glTF Exporter) | Matches Three.js world vertical axis |
| **Forward Axis** | `+Z` Forward (Cars, Characters, Choppers) / `-Z` Forward (First-Person Weapons) | Matches driving yaw (`Math.sin(yaw), Math.cos(yaw)`) and camera FP space |
| **Origin / Pivot** | Ground contact center at `(0, 0, 0)` (`min.y ≈ 0.00m`) | Tires and boots rest flat on asphalt without floating or sinking |
| **Export Format** | Binary glTF 2.0 (`.glb`), embedded textures (PNG/WebP/JPEG), normals exported | Single HTTP request per asset; fast parsing on Android WebView |

---

## 2. Required Node Hierarchy & Naming Contract

Name your Blender objects/empties exactly as listed below so `EntityFactory` and `AssetManager` bind animations, paint, headlights, sirens, rotors, and headshot hitboxes automatically:

### Ground Vehicles (`assets/models/vehicles/*.glb`)
* `body_paint` — Mesh or parent node whose material is dynamically cloned & tinted by Garage clearcoat paints (leave Police/Chopper untinted unless intended).
* `wheel_fl`, `wheel_fr`, `wheel_rl`, `wheel_rr` — Individual wheel pivots centered at wheel axle (`Y ≈ 0.40m`); engine rotates these around local `+X`.
* `headlight_l`, `headlight_r` — Front light positions where volumetric night cones attach.
* `taillight` — Rear LED strip mesh (emissive intensity boosts when braking/drifting).
* `exhaust_l`, `exhaust_r` — Rear exhaust tips where plasma Nitro flames spawn.
* `siren_l`, `siren_r` *(Police vehicles only)* — Alternating flashing red/blue lightbar meshes.

### Aircraft / Choppers (`assets/models/vehicles/apache_chopper.glb`)
* `body_paint` — Primary airframe hull.
* `rotor_main` — Centered on top mast; spins continuously around local `+Y`.
* `rotor_tail` — Centered on tail fin hub; spins continuously around local `+X`.

### Characters & NPCs (`assets/models/characters/*.glb`)
* `rig` — Root container scaled during stealth crouch.
* `head` — Head/helmet node; all child meshes are auto-tagged `userData.isHead = true` for `2.5x–3.0x` headshot detection.
* `torso` — Upper body / tactical plate carrier.
* `leg_l`, `leg_r` — Pivoted at hip (`Y ≈ 0.84m`); swing forward/back during walk & sprint cycles.
* `arm_l`, `arm_r` — Pivoted at shoulder (`Y ≈ 1.46m`); `arm_r` holds third-person weapon.

### First-Person Weapons (`assets/models/weapons/*.glb`)
* `weapon_root` — Positioned in camera local space (`-Z` points downrange).
* `muzzle_point` — Empty/node at barrel tip where muzzle flash attaches.
* `optic_dot` — Holographic red-dot sight reticle.

---

## 3. PBR Materials & Mobile Performance Budgets (Android Telegram WebView)

| Asset Category | Triangle Budget (Target / Hard Cap) | Max Texture Size | Max Materials | Shadow Policy |
| :--- | :--- | :--- | :--- | :--- |
| **Hero Vehicles** | `800–6,000` / `12,000` tris | `1024 × 1024` | `4–6` | Cast + Receive (`HIGH`/`ULTRA`), Off (`FAST`) |
| **Characters / NPCs** | `800–3,500` / `6,000` tris | `512 × 512` | `3–5` | Cast + Receive (`HIGH`/`ULTRA`), Off (`FAST`) |
| **First-Person Weapons** | `200–2,500` / `4,000` tris | `512 × 512` | `3–4` | Shadows Disabled |
| **Environment Props** | `100–800` / `1,500` tris | `512 × 512` | `2–3` | Shared geometry across clones |

* **Material Workflow:** Use Blender `Principled BSDF` mapped to glTF `pbrMetallicRoughness` (`Base Color`, `Metallic`, `Roughness`, optional `Normal`, optional `Emissive`). Avoid unbaked Blender procedural shader nodes.
* **Geometry Sharing:** `AssetManager.instantiate()` clones the scene graph while **sharing `BufferGeometry`** across all spawned cars, guards, barrels, and streetlamps so mobile VRAM stays flat.

---

## 4. Drop-In Replacement Workflow (Swapping Starter GLBs for Final Blender Models)
1. Export your Blender model as `.glb` (`Include: Selected Objects`, `Transform: +Y Up`, `Geometry: Apply Modifiers + Normals`, `Compression: Off` until Draco decoder is added in Phase 3).
2. Overwrite the target file in `frontend/assets/models/<category>/<id>.glb` (or add a new entry to `frontend/assets/manifest.json`).
3. Log the source and license in `frontend/assets/LICENSES.md`.
4. Run the automated binary & node validator before committing:
   ```powershell
   python phase1/scripts/phase1_asset_check.py frontend
   ```
5. Open the build over HTTP (`python -m http.server 8080`), toggle **`📊 DIAG`**, and confirm `Assets: 10/10 GLB (0 fb, glb-full)` with FPS meeting the Phase 0/1 device matrix.
