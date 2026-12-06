window.RRAudio = (() => {
  let ctx = null;
  let muted = false;
  let musicEnabled = true;
  let engOsc = null;
  let engGain = null;
  let musicTimer = null;
  let musicStep = 0;
  let musicMode = null;

  function ensure() {
    if (muted) return null;
    if (!ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) ctx = new AC();
    }
    if (ctx && ctx.state === 'suspended') ctx.resume().catch(() => {});
    return ctx;
  }

  function tone(freq, dur, type = 'sawtooth', vol = 0.08, endFreq = null) {
    const c = ensure();
    if (!c) return;
    const o = c.createOscillator();
    const g = c.createGain();
    o.type = type;
    o.frequency.setValueAtTime(freq, c.currentTime);
    if (endFreq) o.frequency.exponentialRampToValueAtTime(endFreq, c.currentTime + dur);
    g.gain.setValueAtTime(vol, c.currentTime);
    g.gain.exponentialRampToValueAtTime(0.001, c.currentTime + dur);
    o.connect(g); g.connect(c.destination);
    o.start(); o.stop(c.currentTime + dur);
  }

  function noise(dur = 0.14, vol = 0.12) {
    const c = ensure();
    if (!c) return;
    const buf = c.createBuffer(1, Math.floor(c.sampleRate * dur), c.sampleRate);
    const data = buf.getChannelData(0);
    for (let i = 0; i < data.length; i++) data[i] = (Math.random() * 2 - 1) * Math.exp(-i / (data.length * 0.35));
    const src = c.createBufferSource();
    src.buffer = buf;
    const g = c.createGain();
    g.gain.setValueAtTime(vol, c.currentTime);
    src.connect(g); g.connect(c.destination);
    src.start();
  }

  // ---- Dynamic Synthwave / Tactical Action Music Sequencer ----
  const SCALES = {
    race: { bpm: 132, bass: [55, 55, 65.4, 73.4, 55, 55, 82.4, 73.4], arp: [220, 261.6, 329.6, 392, 440, 392, 329.6, 261.6] },
    boss: { bpm: 146, bass: [49, 49, 58.3, 65.4, 49, 58.3, 73.4, 65.4], arp: [196, 233.1, 293.7, 349.2, 392, 349.2, 293.7, 233.1] },
    stealth: { bpm: 98, bass: [46.2, 0, 46.2, 0, 51.9, 0, 41.2, 0], arp: [185, 0, 220, 0, 0, 277.2, 0, 185] },
    city: { bpm: 112, bass: [65.4, 65.4, 73.4, 82.4, 61.7, 61.7, 73.4, 65.4], arp: [261.6, 329.6, 392, 493.9, 440, 392, 329.6, 293.7] },
  };

  function stopMusic() {
    if (musicTimer) { clearInterval(musicTimer); musicTimer = null; }
    musicMode = null;
  }

  function startMusic(style = 'race') {
    stopMusic();
    musicMode = style;
    if (muted || !musicEnabled) return;
    const pat = SCALES[style] || SCALES.race;
    const stepMs = Math.round((60000 / pat.bpm) / 2);
    musicStep = 0;
    musicTimer = setInterval(() => {
      if (muted || !musicEnabled) return;
      const c = ensure();
      if (!c) return;
      const idx = musicStep % pat.bass.length;
      const bFreq = pat.bass[idx];
      const aFreq = pat.arp[(musicStep * 2) % pat.arp.length];
      if (bFreq > 0) tone(bFreq, 0.14, 'sawtooth', style === 'stealth' ? 0.022 : 0.032, bFreq * 0.96);
      if (aFreq > 0 && (style !== 'stealth' || musicStep % 2 === 0)) {
        tone(aFreq, 0.11, style === 'boss' ? 'square' : 'triangle', 0.016);
      }
      if (style !== 'stealth' && musicStep % 2 === 1) noise(0.035, 0.014);
      if ((style === 'race' || style === 'boss') && musicStep % 4 === 0) tone(92, 0.09, 'sine', 0.055, 34);
      musicStep += 1;
    }, stepMs);
  }

  function startEngine() {
    const c = ensure();
    if (!c || engOsc) return;
    engOsc = c.createOscillator();
    engGain = c.createGain();
    engOsc.type = 'sawtooth';
    engOsc.frequency.value = 62;
    engGain.gain.value = 0.026;
    const filter = c.createBiquadFilter();
    filter.type = 'lowpass';
    filter.frequency.value = 260;
    engOsc.connect(filter); filter.connect(engGain); engGain.connect(c.destination);
    engOsc.start();
  }

  function setEngineRpm(speedRatio, boosting = false) {
    if (!engOsc || !ctx || muted) return;
    const base = 54 + Math.min(1.8, speedRatio) * 85 + (boosting ? 38 : 0);
    engOsc.frequency.setTargetAtTime(base, ctx.currentTime, 0.08);
    if (engGain) engGain.gain.setTargetAtTime(boosting ? 0.042 : 0.024, ctx.currentTime, 0.08);
  }

  function stopEngine() {
    if (engOsc) {
      try { engOsc.stop(); } catch {}
      engOsc.disconnect(); engOsc = null; engGain = null;
    }
  }

  return {
    toggleMute() {
      muted = !muted;
      if (muted) { stopEngine(); if (musicTimer) { clearInterval(musicTimer); musicTimer = null; } }
      else if (musicMode && musicEnabled) startMusic(musicMode);
      return muted;
    },
    toggleMusic() {
      musicEnabled = !musicEnabled;
      if (!musicEnabled && musicTimer) { clearInterval(musicTimer); musicTimer = null; }
      else if (musicEnabled && musicMode && !muted) startMusic(musicMode);
      return musicEnabled;
    },
    isMuted() { return muted; },
    isMusicOn() { return musicEnabled; },
    startMusic, stopMusic,
    startEngine, setEngineRpm, stopEngine,
    shot(heavy = false) { noise(heavy ? 0.16 : 0.10, heavy ? 0.22 : 0.16); tone(heavy ? 120 : 185, 0.1, 'square', 0.1, 45); },
    boom() { noise(0.38, 0.28); tone(95, 0.38, 'sawtooth', 0.16, 26); },
    thunder() { noise(0.55, 0.14); tone(65, 0.55, 'triangle', 0.1, 24); },
    hit() { tone(880, 0.07, 'triangle', 0.12, 1320); },
    coin() { tone(740, 0.08, 'sine', 0.1, 1120); setTimeout(() => tone(1120, 0.12, 'sine', 0.1, 1480), 70); },
    nitro() { noise(0.22, 0.11); tone(220, 0.25, 'sawtooth', 0.08, 620); },
    drift() { noise(0.12, 0.06); tone(460, 0.12, 'triangle', 0.03, 520); },
    crash() { noise(0.24, 0.22); tone(120, 0.18, 'square', 0.12, 42); },
    emp() { tone(420, 0.32, 'sawtooth', 0.11, 55); },
    click() { tone(520, 0.04, 'triangle', 0.06, 420); },
    reload() { tone(360, 0.06, 'square', 0.05, 520); setTimeout(() => tone(640, 0.07, 'square', 0.06, 820), 180); },
  };
})();
