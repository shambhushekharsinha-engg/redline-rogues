# Redline Rogues v9.0 — Dual Web + Telegram Mini App, 50-Chapter Deep World & 4-Hr/Day Endgame

## Telegram Mini App + Full Browser Dual-Launch
- Added official `telegram-web-app.js` SDK in `frontend/index.html` with Bot API 8.0+ `requestFullscreen()`, `disableVerticalSwipes()`, `enableClosingConfirmation()`, dynamic `safeAreaInset` + `contentSafeAreaInset` CSS variables, native `BackButton`, and automatic `initData` cloud auth.
- Added `POST /api/auth/browser-handoff` + topbar `🌐 WEB` button inside Telegram Mini App so players can switch to Chrome/Safari full-browser 3D at any moment with 100% synced progress.
- Upgraded `bot/bot.py` with `WebAppInfo`, persistent `MenuButtonWebApp`, dual `[📱 Mini App]` + `[🌐 Full Browser]` buttons everywhere, and full 50-chapter commands (`/browser`, `/chapters`, `/dailyops`, `/season`, `/endless`).
- Upgraded `bot/ui_cards.py` HD cards to show live Chapter 1–50, 10,105-part Saga progress, Garage Power `/250`, Lv.50 stat bars, 20 Cars, and 15 Weapons.

## 50-Chapter Differentiation & 4-Hr/Day (1–2 Year) Depth
- Expanded Chapters 2–50 to **8 unique stages × 25 parts** (**397 Stages • 10,105 Playable Parts**), **50 unique Enemy Factions**, **50 custom Boss Quotes**, **16 dynamic tactical intel templates**, and **3 Difficulty Mastery Tiers** (`Standard`, `Blacklist Hard`, `Sovereign Mythic` = **30,315 mastery objectives**).
- Added **2 new real 3D mechanics** (`seismic_quake` falling magma boulders + tremors, `low_gravity` orbital thruster jumps) + **Dual-Hazard mode** + Desert Sandstorm & Jungle Spore particles (total **12 real 3D mechanics**).
- Added **♾️ Endless Redline Highway**, **♾️ Endless Tactical Siege** (with anti-cheat run tokens & Endless Leaderboards), **📋 6 Daily Operations**, **20 Vehicles**, **15 Weapons**, **Lv.50 Garage Cap**, and **In-Game Settings Drawer** (Graphics, Music/SFX, Aim Sensitivity, Invert-Y, Fullscreen).
