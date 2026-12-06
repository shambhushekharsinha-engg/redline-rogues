# Redline Rogues — Long-Term Production Roadmap

1. **Mobile & Telegram Playtesting (Weeks 1–2):**
   - Playtest the first 15 minutes on a mid-range Android phone inside Telegram and Chrome; tune touch button hit-targets, camera FOV, and 30+ FPS frame pacing.
   - Measure completion rate on Stage 1 Parts 1–10 and Open-City Heist #1.
2. **Studio 3D Asset & Three.js Migration (Weeks 3–6):**
   - Migrate `graphics_lib.js` and `engine_3d.js` from Three.js r128 to pinned r187+ (`PCFShadowMap`, updated `PMREMGenerator` cube targets) and introduce compressed `.glb` (Draco + KTX2) models for hero cars and flagship city landmarks while keeping initial download under 8 MB.
   - Layer recorded engine loops and foley SFX over the procedural WebAudio music engine.
3. **Handwritten Episodic Expansions (Ongoing):**
   - Progressively upgrade milestone Chapters (Ch. 5, 10, 20, 30, 40, 50) with bespoke multi-part dialogue arcs and custom boss encounters based on live player progression metrics.
4. **Google Play Store Launch (Android 16 / API 36):**
   - Package via Bubblewrap TWA or Capacitor AAB (`deploy/PLAY_STORE_GUIDE.md`), verify 16 KB memory page alignment before February 2027, and roll out closed testing before public launch.
5. **Live Operations & Retention Telemetry:**
   - Track Day-1, Day-7, and Day-30 retention, chapter drop-off heatmaps, and seasonal Turf War leaderboards.
