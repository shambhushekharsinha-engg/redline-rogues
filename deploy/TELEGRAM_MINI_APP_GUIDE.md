# Telegram Mini App + Full Browser Dual-Launch Guide (v9.0)

Redline Rogues v9.0 requires **no native Play Store / App Store app**. Every player can choose either:
1. **📱 Telegram Mini App (Fullscreen In-Telegram):** Powered by `telegram-web-app.js` with `requestFullscreen()`, `disableVerticalSwipes()`, `enableClosingConfirmation()`, native `BackButton`, dynamic Safe-Area insets (`safeAreaInset` + `contentSafeAreaInset`), and automatic `initData` login.
2. **🌐 Complete 3D Web App in Browser (Chrome / Safari / PC):** Signed 1-tap Magic Link handoff (`POST /api/auth/browser-handoff` and Bot `🌐 Open Complete 3D Web (Browser)` button) so players can enjoy full-screen wide-viewport 60 FPS 3D gameplay with keyboard/mouse or mobile browser anytime — 100% synced to the same account.

## Enabling Native Telegram Mini App Buttons
1. Ensure your server is running over **HTTPS** (e.g., via Caddy on AWS EC2: `DOMAIN=play.yourdomain.com docker compose -f docker-compose.prod.yml up -d --build`).
2. Set `FRONTEND_URL=https://play.yourdomain.com` in `backend/.env`.
3. Restart the bot container (`docker compose -f docker-compose.prod.yml restart bot`).
   - `bot/bot.py` automatically detects `https://`, attaches the persistent **`🏎️ Play 3D`** `MenuButtonWebApp` next to the chat input, and shows **both** `[📱 Play Inside Telegram (Mini App)]` and `[🌐 Open Complete 3D Web (Browser)]` buttons on `/start`, `/play`, `/browser`, `/chapters`, `/endless`, `/ops`, and `/squad`.
4. *(Optional)* In **@BotFather → `/mybots` → Bot Settings → Menu Button / Configure Mini App**, you can upload a 640×360 preview banner and app icon for the Telegram loading screen.
