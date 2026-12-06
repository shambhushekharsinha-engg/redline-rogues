# REDLINE ROGUES v9.0 — 50-Chapter 3D Web App + Telegram Mini App & Bot Grand Saga

**REDLINE ROGUES** is a cross-platform **3D WebGL (Three.js) + FastAPI WebSocket + Telegram Mini App & Bot** action-adventure game engineered for **1–2 years of sustained play (including 4 hrs/day hardcore play)** — running completely on Web and Telegram with **zero native app required**.

## Dual-Platform Experience (Your Choice Every Session)
- **📱 Native Fullscreen Telegram Mini App:** Official `telegram-web-app.js` SDK with Bot API 8.0+ `requestFullscreen()`, `disableVerticalSwipes()`, `enableClosingConfirmation()`, dynamic Safe-Area padding, native `BackButton`, persistent `MenuButtonWebApp`, and automatic `initData` sign-in.
- **🌐 Complete 3D Web Browser Mode:** Every Telegram command (`/start`, `/play`, `/browser`, `/chapters`, `/endless`, `/ops`, `/squad`) and the in-game `🌐 WEB` button offer a 1-tap signed Magic Link to open the full desktop/mobile browser 3D experience with 100% live cloud sync.
- **🤖 Full-Parity Telegram Bot (`bot/bot.py`):** 1200×660 HD Pillow UI cards, 50-chapter navigator (`/chapters`), 104-Week Mastery Pass (`/season`), 6 Daily Operations (`/dailyops`), Endless Modes (`/endless`), Sudo/Admin RBAC, and visual CAPTCHA verification.

## 1–2 Year Content Depth (4 Hours/Day Engineered)
- **50 Bespoke Chapters across 5 Grand Story Arcs (`397 Stages • 10,105 Playable Parts`):**
  - **50 Unique Enemy Factions**, **50 Unique Chapter Bosses & Custom Taunts**, **8 Unique Stages per Chapter** (Ch.2–50) + **305 Handcrafted Chapter 1 Parts**.
  - **3 Mastery Difficulty Tiers (`Standard` → `Blacklist Hard 1.5×` → `Sovereign Mythic 2.25×`):** **30,315 distinct Star-Mastery objectives** with Dual-Hazard escalation.
- **12 Distinct 3D Biomes & 12 Real Engine Mechanics:**
  - *Ice Drift inertia, Crosswind gusts, EMP Nitro jammers, Highway Overdrive Boost Rings, Blackout headlights, Thermal Fog NVG, Acid/Monsoon storm lightning, Armored Juggernaut convoys, Seismic Quake magma boulders, Low-Gravity orbital thruster jumps, Time Attack,* and *Boss Gauntlets*.
- **Infinite Endgame & Daily Loops:**
  - **♾️ Endless Redline Highway** (Heat 1→10, +14s checkpoints every 1.2km) & **♾️ Endless Tactical Siege** (infinite escalating Juggernaut waves) with global Endless Leaderboards.
  - **📋 6 Rotating Daily Operations**, **104-Week (2-Year) Free Mastery Pass**, **10 Grand Open-City Heists**, **8-District Turf Control**, **20 3D Vehicles**, **15 Tactical Weapons**, and **Lv.1–Lv.50 Garage Tuning** (Power Rating 5 → 250).

## Quick Start
```powershell
pip install -r backend/requirements-dev.txt -r bot/requirements.txt
python -m unittest discover -s tests -v
cd backend
uvicorn main:app --reload --port 8000
```
See `deploy/AWS_GITHUB_DEPLOY.md` for AWS EC2 + Caddy Auto-HTTPS hosting and `deploy/TELEGRAM_MINI_APP_GUIDE.md` for Telegram Mini App setup.
