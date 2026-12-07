# Redline Rogues v14 — Photorealistic 6km Open-World Edition

Complete, modular, zero-build 3D WebGL engine combining **GTA Open-World Freedom**, **NFS Most Wanted Long-Track Day/Sunset/Night/Storm Racing**, and **Project IGI Tactical Combat** with a **2-Year Progression Loop (50 Chapters × 3 Multi-Phase Parts × 3 Mastery Tiers)**.

## 1. Play Immediately on Your PC / Mobile (Zero Setup)
1. Extract this `.zip` file anywhere on your computer.
2. Double-click **`index.html`** — it runs directly in Chrome, Edge, or Brave (even offline via `file://` without CORS errors, because it uses classic script tags and Three.js r147 UMD).

## 2. Deploy into Your Live `redline-rogues` Repository & AWS EC2
Copy all files inside this folder into your repository's `frontend/` directory:
```bash
# On Windows (PowerShell), after extracting:
Copy-Item -Path ".\redline-rogues-v14-photoreal-openworld\*" -Destination "C:\RedLine-Rogues\redline-rogues\frontend\" -Recurse -Force

# Push to GitHub:
cd C:\RedLine-Rogues\redline-rogues
git add frontend/
git commit -m "Upgrade frontend to Redline Rogues v14 Photoreal 6km Open-World Engine"
git push origin main
```

Then SSH into your AWS EC2 server (`13.233.145.122`):
```bash
cd /opt/redline-rogues && git pull origin main
DOMAIN=redline-rogues.13.233.145.122.sslip.io docker compose -f docker-compose.prod.yml up -d --build
```

## 3. Controls Quick Reference
| Action | PC Keyboard / Mouse | Mobile / Touch |
| :--- | :--- | :--- |
| **Walk / Drive** | `W A S D` or `Arrow Keys` | Left Analog Virtual Joystick |
| **Camera Look / Aim** | Drag Mouse on screen OR press **`L`** for FPS Mouse Lock | Drag anywhere on Right half |
| **Fire Weapon** | `Left Click` (hold for full-auto) or `Enter` | `🔥` Fire Button (or Smart Auto-Fire) |
| **6x IGI Sniper Scope / ADS** | `Right Click` (in Lock mode) or **`V`** | `🎯` Scope Button |
| **Hijack / Enter Building / Sabotage** | **`E`** (when prompt appears) | `🚗` Interact Button |
| **Sprint / NFS Drift / Hold Breath** | **`Shift`** | `💨` Drift Button |
| **Jump / Nitrous / Chopper Lift** | **`Space`** | `⚡` Nitro/Jump Button |
| **Melee / Stealth Takedown / Chopper Rockets** | **`F`** | `👊` Melee Button |
| **Speed-Breaker Bullet-Time** | **`Q`** | `⏱️` Slow-Mo Button |
| **Crouch / Stealth / Chopper Descend** | **`C`** | — |
| **Frag Grenade / NVG / 1st-Person / Weather / 6km Map** | **`G`** / **`T`** / **`P`** / **`N`** / **`M`** | Top HUD Quick Pills |
