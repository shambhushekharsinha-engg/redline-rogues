(function(global) {
  'use strict';

  function clamp01(v) {
    const n = Number(v);
    if (!Number.isFinite(n)) return 0;
    return Math.max(0, Math.min(1, n));
  }

  const GEAR_THRESHOLDS = [0, 32, 68, 110, 158];

  const AudioFX = {
    ctx: null,
    enabled: true,
    masterGain: null,
    sfxGain: null,
    engineGainBus: null,
    ambientGainBus: null,
    engineOsc: null,
    engineGain: null,
    sirenOsc: null,
    sirenGain: null,
    sirenPhase: 0,
    currentGear: 1,
    gearShiftCooldown: 0,
    listenerPos: { x: 0, y: 1.7, z: 0, yaw: 0 },
    volumes: {
      master: 0.85,
      sfx: 0.9,
      engine: 0.75,
      ambient: 0.65
    },

    init() {
      if (this.ctx) {
        if (this.ctx.state === 'suspended') this.ctx.resume().catch(() => {});
        return;
      }
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return;
      try {
        this.ctx = new AC();
        this.masterGain = this.ctx.createGain();
        this.masterGain.gain.value = this.enabled ? this.volumes.master : 0.0001;
        this.masterGain.connect(this.ctx.destination);

        this.sfxGain = this.ctx.createGain();
        this.sfxGain.gain.value = this.volumes.sfx;
        this.sfxGain.connect(this.masterGain);

        this.engineGainBus = this.ctx.createGain();
        this.engineGainBus.gain.value = this.volumes.engine;
        this.engineGainBus.connect(this.masterGain);

        this.ambientGainBus = this.ctx.createGain();
        this.ambientGainBus.gain.value = this.volumes.ambient;
        this.ambientGainBus.connect(this.masterGain);

        // Continuous engine hum
        this.engineOsc = this.ctx.createOscillator();
        const filt = this.ctx.createBiquadFilter();
        filt.type = 'lowpass';
        filt.frequency.value = 340;
        this.engineGain = this.ctx.createGain();
        this.engineGain.gain.value = 0.0001;
        this.engineOsc.type = 'sawtooth';
        this.engineOsc.frequency.value = 55;
        this.engineOsc.connect(filt);
        filt.connect(this.engineGain);
        this.engineGain.connect(this.engineGainBus);
        this.engineOsc.start();

        // Police siren
        this.sirenOsc = this.ctx.createOscillator();
        this.sirenGain = this.ctx.createGain();
        this.sirenOsc.type = 'triangle';
        this.sirenOsc.frequency.value = 660;
        this.sirenGain.gain.value = 0.0001;
        this.sirenOsc.connect(this.sirenGain);
        this.sirenGain.connect(this.ambientGainBus);
        this.sirenOsc.start();
      } catch (e) {
        this.ctx = null;
      }
    },

    setEnabled(enabled) {
      this.enabled = !!enabled;
      if (this.ctx && this.masterGain) {
        const now = this.ctx.currentTime;
        this.masterGain.gain.setTargetAtTime(this.enabled ? this.volumes.master : 0.0001, now, 0.04);
      }
    },

    setVolume(channel, value) {
      const v = clamp01(value);
      if (!Object.prototype.hasOwnProperty.call(this.volumes, channel)) return;
      this.volumes[channel] = v;
      if (!this.ctx) return;
      const now = this.ctx.currentTime;
      if (channel === 'master' && this.masterGain) {
        this.masterGain.gain.setTargetAtTime(this.enabled ? v : 0.0001, now, 0.04);
      } else if (channel === 'sfx' && this.sfxGain) {
        this.sfxGain.gain.setTargetAtTime(v, now, 0.04);
      } else if (channel === 'engine' && this.engineGainBus) {
        this.engineGainBus.gain.setTargetAtTime(v, now, 0.04);
      } else if (channel === 'ambient' && this.ambientGainBus) {
        this.ambientGainBus.gain.setTargetAtTime(v, now, 0.04);
      }
    },

    getVolume(channel) {
      return Object.prototype.hasOwnProperty.call(this.volumes, channel) ? this.volumes[channel] : 1;
    },

    updateListener(x, y, z, yaw) {
      this.listenerPos.x = Number(x) || 0;
      this.listenerPos.y = Number(y) || 0;
      this.listenerPos.z = Number(z) || 0;
      this.listenerPos.yaw = Number(yaw) || 0;
      if (!this.ctx || !this.ctx.listener) return;
      const l = this.ctx.listener;
      const now = this.ctx.currentTime;
      try {
        if (l.positionX) {
          l.positionX.setTargetAtTime(this.listenerPos.x, now, 0.03);
          l.positionY.setTargetAtTime(this.listenerPos.y, now, 0.03);
          l.positionZ.setTargetAtTime(this.listenerPos.z, now, 0.03);
          const fx = -Math.sin(this.listenerPos.yaw);
          const fz = -Math.cos(this.listenerPos.yaw);
          l.forwardX.setTargetAtTime(fx, now, 0.03);
          l.forwardY.setTargetAtTime(0, now, 0.03);
          l.forwardZ.setTargetAtTime(fz, now, 0.03);
          l.upX.setTargetAtTime(0, now, 0.03);
          l.upY.setTargetAtTime(1, now, 0.03);
          l.upZ.setTargetAtTime(0, now, 0.03);
        } else if (l.setPosition) {
          l.setPosition(this.listenerPos.x, this.listenerPos.y, this.listenerPos.z);
        }
      } catch (e) {}
    },

    computeAttenuation(pos, maxDist = 160) {
      if (!pos) return 1;
      const dx = (pos.x || 0) - this.listenerPos.x;
      const dy = ((pos.y != null ? pos.y : this.listenerPos.y) - this.listenerPos.y);
      const dz = (pos.z || 0) - this.listenerPos.z;
      const dist = Math.hypot(dx, dy, dz);
      if (dist >= maxDist) return 0;
      if (dist <= 6) return 1;
      return Math.max(0.02, 1 - (dist - 6) / (maxDist - 6));
    },

    createSpatialPanner(pos) {
      if (!this.ctx || typeof this.ctx.createPanner !== 'function' || !pos) return null;
      try {
        const panner = this.ctx.createPanner();
        panner.panningModel = 'HRTF';
        panner.distanceModel = 'inverse';
        panner.refDistance = 8;
        panner.maxDistance = 160;
        panner.rolloffFactor = 1.35;
        const px = pos.x || 0;
        const py = pos.y != null ? pos.y : 1.5;
        const pz = pos.z || 0;
        if (panner.positionX) {
          panner.positionX.value = px;
          panner.positionY.value = py;
          panner.positionZ.value = pz;
        } else if (panner.setPosition) {
          panner.setPosition(px, py, pz);
        }
        return panner;
      } catch (e) {
        return null;
      }
    },

    playGearShift(upshift) {
      if (!this.enabled || !this.ctx || !this.engineGainBus) return;
      const now = this.ctx.currentTime;
      const osc = this.ctx.createOscillator();
      const gain = this.ctx.createGain();
      osc.type = 'triangle';
      osc.frequency.setValueAtTime(upshift ? 180 : 240, now);
      osc.frequency.exponentialRampToValueAtTime(upshift ? 95 : 150, now + 0.08);
      gain.gain.setValueAtTime(0.045, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.09);
      osc.connect(gain);
      gain.connect(this.engineGainBus);
      osc.start(now);
      osc.stop(now + 0.1);
    },

    updateEngine(inVehicle, speedKmh, isNitro, isChopper, wantedStars, dt) {
      if (!this.ctx || !this.engineOsc || !this.engineGain) return;
      const now = this.ctx.currentTime;
      if (this.gearShiftCooldown > 0) this.gearShiftCooldown = Math.max(0, this.gearShiftCooldown - (dt || 0.016));
      if (!this.enabled || !inVehicle) {
        this.engineGain.gain.setTargetAtTime(0.0001, now, 0.08);
        this.currentGear = 1;
      } else {
        let baseFreq;
        if (isChopper) {
          baseFreq = 38 + Math.min(45, speedKmh * 0.2);
        } else {
          let gear = 1;
          for (let g = GEAR_THRESHOLDS.length - 1; g >= 0; g--) {
            if (speedKmh >= GEAR_THRESHOLDS[g]) { gear = g + 1; break; }
          }
          if (gear !== this.currentGear && this.gearShiftCooldown <= 0) {
            this.playGearShift(gear > this.currentGear);
            this.currentGear = gear;
            this.gearShiftCooldown = 0.28;
          }
          const gearFloor = GEAR_THRESHOLDS[this.currentGear - 1] || 0;
          const gearSpan = (GEAR_THRESHOLDS[this.currentGear] || 220) - gearFloor;
          const rpmRatio = Math.max(0, Math.min(1, (speedKmh - gearFloor) / Math.max(20, gearSpan)));
          baseFreq = 48 + rpmRatio * 135 + (this.currentGear - 1) * 12 + (isNitro ? 42 : 0);
        }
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

    playNoise(duration, freq, vol, type, pos) {
      if (!this.enabled) return;
      this.init();
      if (!this.ctx) return;
      const atten = pos ? this.computeAttenuation(pos) : 1;
      if (atten <= 0.01) return;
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
      gain.gain.setValueAtTime((vol || 0.2) * atten, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + duration);
      src.connect(filt);
      filt.connect(gain);
      const dest = this.sfxGain || this.ctx.destination;
      const panner = pos ? this.createSpatialPanner(pos) : null;
      if (panner) {
        gain.connect(panner);
        panner.connect(dest);
      } else {
        gain.connect(dest);
      }
      src.start(now);
    },

    playTone(freq1, freq2, duration, vol, wave, pos) {
      if (!this.enabled) return;
      this.init();
      if (!this.ctx) return;
      const atten = pos ? this.computeAttenuation(pos) : 1;
      if (atten <= 0.01) return;
      const now = this.ctx.currentTime;
      const osc = this.ctx.createOscillator();
      const gain = this.ctx.createGain();
      osc.type = wave || 'sine';
      osc.frequency.setValueAtTime(freq1, now);
      osc.frequency.exponentialRampToValueAtTime(Math.max(20, freq2), now + duration);
      gain.gain.setValueAtTime((vol || 0.12) * atten, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + duration);
      osc.connect(gain);
      const dest = this.sfxGain || this.ctx.destination;
      const panner = pos ? this.createSpatialPanner(pos) : null;
      if (panner) {
        gain.connect(panner);
        panner.connect(dest);
      } else {
        gain.connect(dest);
      }
      osc.start(now);
      osc.stop(now + duration + 0.02);
    },

    gunshot(weaponIdx, pos) {
      if (weaponIdx === 0) { this.playNoise(0.09, 600, 0.15, 'highpass', pos); return; }
      if (weaponIdx === 1) { this.playNoise(0.07, 2600, 0.12, 'bandpass', pos); this.playTone(420, 120, 0.06, 0.08, 'triangle', pos); return; }
      if (weaponIdx === 2) { this.playNoise(0.24, 520, 0.32, 'lowpass', pos); this.playTone(150, 42, 0.18, 0.2, 'sawtooth', pos); return; }
      if (weaponIdx === 3) { this.playNoise(0.11, 1400, 0.22, 'bandpass', pos); this.playTone(240, 75, 0.08, 0.11, 'square', pos); return; }
      if (weaponIdx === 4) { this.playNoise(0.32, 950, 0.35, 'bandpass', pos); this.playTone(320, 48, 0.26, 0.24, 'sawtooth', pos); return; }
      if (weaponIdx === 5) { this.playNoise(0.45, 280, 0.35, 'lowpass', pos); this.playTone(190, 55, 0.35, 0.2, 'sawtooth', pos); return; }
    },

    playSpatialGunshot(pos, weaponIdx) {
      this.gunshot(weaponIdx, pos);
    },

    explosion(pos) {
      this.playNoise(0.65, 190, 0.45, 'lowpass', pos);
      this.playTone(110, 26, 0.55, 0.35, 'sawtooth', pos);
    },

    playSpatialExplosion(pos) {
      this.explosion(pos);
    },

    hit(headshot) {
      this.playTone(headshot ? 1240 : 740, headshot ? 1860 : 520, 0.09, 0.14, 'triangle');
      if (headshot) {
        this.playTone(1760, 2240, 0.06, 0.09, 'sine');
      }
    },

    pickup() {
      this.playTone(540, 1080, 0.16, 0.12, 'sine');
    },

    checkpoint() {
      this.playTone(620, 980, 0.18, 0.13, 'triangle');
    },

    driftScreech() {
      this.playNoise(0.09, 2400, 0.055, 'bandpass');
    },

    uiClick() {
      this.playTone(680, 440, 0.04, 0.06, 'sine');
    },

    uiSuccess() {
      this.playTone(520, 880, 0.12, 0.09, 'triangle');
    },

    uiError() {
      this.playTone(260, 140, 0.16, 0.11, 'sawtooth');
    },

    dispose() {
      try {
        if (this.engineOsc) { this.engineOsc.stop(); this.engineOsc.disconnect(); }
        if (this.sirenOsc) { this.sirenOsc.stop(); this.sirenOsc.disconnect(); }
        if (this.ctx && typeof this.ctx.close === 'function') this.ctx.close().catch(() => {});
      } catch (e) {}
      this.engineOsc = null;
      this.engineGain = null;
      this.sirenOsc = null;
      this.sirenGain = null;
      this.masterGain = null;
      this.sfxGain = null;
      this.engineGainBus = null;
      this.ambientGainBus = null;
      this.ctx = null;
    }
  };

  global.AudioFX = AudioFX;
})(window);
