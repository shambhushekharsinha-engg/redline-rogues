(function(global) {
  'use strict';
  const AudioFX = {
    ctx: null,
    enabled: true,
    engineOsc: null,
    engineGain: null,
    sirenOsc: null,
    sirenGain: null,
    sirenPhase: 0,

    init() {
      if (this.ctx) {
        if (this.ctx.state === 'suspended') this.ctx.resume().catch(() => {});
        return;
      }
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return;
      try {
        this.ctx = new AC();
        // Continuous engine hum
        this.engineOsc = this.ctx.createOscillator();
        const filt = this.ctx.createBiquadFilter();
        filt.type = 'lowpass';
        filt.frequency.value = 320;
        this.engineGain = this.ctx.createGain();
        this.engineGain.gain.value = 0.0001;
        this.engineOsc.type = 'sawtooth';
        this.engineOsc.frequency.value = 55;
        this.engineOsc.connect(filt);
        filt.connect(this.engineGain);
        this.engineGain.connect(this.ctx.destination);
        this.engineOsc.start();

        // Police siren
        this.sirenOsc = this.ctx.createOscillator();
        this.sirenGain = this.ctx.createGain();
        this.sirenOsc.type = 'triangle';
        this.sirenOsc.frequency.value = 660;
        this.sirenGain.gain.value = 0.0001;
        this.sirenOsc.connect(this.sirenGain);
        this.sirenGain.connect(this.ctx.destination);
        this.sirenOsc.start();
      } catch (e) {
        this.ctx = null;
      }
    },

    updateEngine(inVehicle, speedKmh, isNitro, isChopper, wantedStars, dt) {
      if (!this.ctx || !this.engineOsc || !this.engineGain) return;
      const now = this.ctx.currentTime;
      if (!this.enabled || !inVehicle) {
        this.engineGain.gain.setTargetAtTime(0.0001, now, 0.08);
      } else {
        const baseFreq = isChopper ? 38 + Math.min(45, speedKmh * 0.2) : 48 + Math.min(220, speedKmh * 0.72) + (isNitro ? 48 : 0);
        this.engineOsc.frequency.setTargetAtTime(baseFreq, now, 0.05);
        this.engineGain.gain.setTargetAtTime(isNitro ? 0.065 : 0.038, now, 0.06);
      }
      if (this.sirenOsc && this.sirenGain) {
        if (!this.enabled || wantedStars <= 0) {
          this.sirenGain.gain.setTargetAtTime(0.0001, now, 0.1);
        } else {
          this.sirenPhase += dt * (wantedStars >= 3 ? 4.8 : 3.2);
          const f = 620 + Math.sin(this.sirenPhase) * 240;
          this.sirenOsc.frequency.setTargetAtTime(f, now, 0.03);
          this.sirenGain.gain.setTargetAtTime(0.018, now, 0.1);
        }
      }
    },

    playNoise(duration, freq, vol, type) {
      if (!this.enabled) return;
      this.init();
      if (!this.ctx) return;
      const now = this.ctx.currentTime;
      const len = Math.max(1, Math.floor(this.ctx.sampleRate * duration));
      const buf = this.ctx.createBuffer(1, len, this.ctx.sampleRate);
      const data = buf.getChannelData(0);
      for (let i = 0; i < len; i++) data[i] = (Math.random() * 2 - 1) * Math.exp(-i / (len * 0.35));
      const src = this.ctx.createBufferSource();
      src.buffer = buf;
      const filt = this.ctx.createBiquadFilter();
      filt.type = type || 'bandpass';
      filt.frequency.value = freq || 1200;
      const gain = this.ctx.createGain();
      gain.gain.setValueAtTime(vol || 0.2, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + duration);
      src.connect(filt);
      filt.connect(gain);
      gain.connect(this.ctx.destination);
      src.start(now);
    },

    playTone(freq1, freq2, duration, vol, wave) {
      if (!this.enabled) return;
      this.init();
      if (!this.ctx) return;
      const now = this.ctx.currentTime;
      const osc = this.ctx.createOscillator();
      const gain = this.ctx.createGain();
      osc.type = wave || 'sine';
      osc.frequency.setValueAtTime(freq1, now);
      osc.frequency.exponentialRampToValueAtTime(Math.max(20, freq2), now + duration);
      gain.gain.setValueAtTime(vol || 0.12, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + duration);
      osc.connect(gain);
      gain.connect(this.ctx.destination);
      osc.start(now);
      osc.stop(now + duration + 0.02);
    },

    gunshot(weaponIdx) {
      if (weaponIdx === 0) { this.playNoise(0.09, 600, 0.15, 'highpass'); return; }
      if (weaponIdx === 1) { this.playNoise(0.07, 2600, 0.12, 'bandpass'); this.playTone(420, 120, 0.06, 0.08, 'triangle'); return; } // Silenced USP
      if (weaponIdx === 2) { this.playNoise(0.24, 520, 0.32, 'lowpass'); this.playTone(150, 42, 0.18, 0.2, 'sawtooth'); return; } // SPAS-12
      if (weaponIdx === 3) { this.playNoise(0.11, 1400, 0.22, 'bandpass'); this.playTone(240, 75, 0.08, 0.11, 'square'); return; } // Carbine
      if (weaponIdx === 4) { this.playNoise(0.32, 950, 0.35, 'bandpass'); this.playTone(320, 48, 0.26, 0.24, 'sawtooth'); return; } // Sniper crack
      if (weaponIdx === 5) { this.playNoise(0.45, 280, 0.35, 'lowpass'); this.playTone(190, 55, 0.35, 0.2, 'sawtooth'); return; } // RPG launch
    },

    explosion() {
      this.playNoise(0.65, 190, 0.45, 'lowpass');
      this.playTone(110, 26, 0.55, 0.35, 'sawtooth');
    },

    hit(headshot) {
      this.playTone(headshot ? 1240 : 740, headshot ? 1860 : 520, 0.09, 0.14, 'triangle');
    },

    pickup() {
      this.playTone(540, 1080, 0.16, 0.12, 'sine');
    },

    checkpoint() {
      this.playTone(620, 980, 0.18, 0.13, 'triangle');
    },

    driftScreech() {
      this.playNoise(0.09, 2400, 0.055, 'bandpass');
    }
  };
  global.AudioFX = AudioFX;
})(window);
