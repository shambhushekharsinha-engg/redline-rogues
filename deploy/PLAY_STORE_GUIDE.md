# Packaging REDLINE ROGUES v8.0 for Google Play Store (2026 Compliant)

## Current 2026 Google Play Technical Requirements
- **Target API Level:** Must target **Android 16 (API level 36)** or higher (enforced since August 31, 2026).
- **Format:** Must upload a signed **Android App Bundle (`.aab`)** enrolled in Play App Signing.
- **64-bit & 16 KB Memory Pages:** Any bundled native libraries must support `arm64-v8a` and **16 KB page alignment** (enforced February 1, 2027 — Android Gradle Plugin 8.5.1+ and NDK r28+ align automatically).
- **HTTPS Domain Required:** Both Trusted Web Activity (TWA) and Capacitor production builds require a live `https://` backend URL (configured via Caddy on AWS EC2).

---

## Option A: Fastest Path — Trusted Web Activity (Bubblewrap CLI)
Because `frontend/manifest.json` and `frontend/sw.js` are already included, you can wrap your live HTTPS game into a tiny (<2 MB) Play Store `.aab` with Bubblewrap:
```bash
npm i -g @bubblewrap/cli
bubblewrap init --manifest=https://your-domain.com/manifest.json
# Verify targetSdkVersion = 36 in app/build.gradle
bubblewrap build
```
Upload `app-release-bundle.aab` to Google Play Console and host your `.well-known/assetlinks.json` on your domain to remove the browser address bar.

## Option B: Offline-Bundled Android App — Capacitor
`capacitor.config.json` is preconfigured at the repository root:
```bash
npm init -y
npm i @capacitor/core @capacitor/cli @capacitor/android
npx cap add android
npx cap sync android
npx cap open android
```
In Android Studio, set `compileSdk = 36` and `targetSdk = 36` in `android/variables.gradle`, configure your release keystore, and run **Build → Generate Signed Bundle / APK → Android App Bundle (`.aab`)**.
