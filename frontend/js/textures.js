(function(global) {
  'use strict';

  function makeCanvas(w, h) {
    const c = document.createElement('canvas');
    c.width = w; c.height = h;
    return [c, c.getContext('2d')];
  }

  function finishTex(canvas, rx, ry, isColor, maxAniso) {
    const tex = new THREE.CanvasTexture(canvas);
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
    if (rx && ry) tex.repeat.set(rx, ry);
    if (isColor) tex.encoding = THREE.sRGBEncoding;
    tex.anisotropy = Math.min(8, maxAniso || 4);
    tex.needsUpdate = true;
    return tex;
  }

  const TextureLab = {
    cache: {},
    init(renderer) {
      const aniso = renderer ? renderer.capabilities.getMaxAnisotropy() : 4;
      this.cache.asphalt = this.buildAsphalt(aniso);
      this.cache.asphaltBump = this.buildNoiseBump(256, 256, 40, aniso);
      this.cache.runway = this.buildRunway(aniso);
      this.cache.grass = this.buildBiomeTex('#2f5e2e', '#3c7335', '#234721', 42, 42, aniso);
      this.cache.desert = this.buildDesertTex(aniso);
      this.cache.snow = this.buildBiomeTex('#dce8f2', '#eef6fc', '#b7cce0', 36, 36, aniso);
      this.cache.volcano = this.buildVolcanoTex(aniso);
      this.cache.terrainBump = this.buildNoiseBump(256, 256, 55, aniso);
      this.cache.water = this.buildWaterTex(aniso);
      this.cache.glass1 = this.buildSkyscraper(0, aniso);
      this.cache.glass2 = this.buildSkyscraper(1, aniso);
      this.cache.glass3 = this.buildSkyscraper(2, aniso);
      this.cache.glassEmissive = this.buildWindowEmissive(aniso);
      this.cache.concrete = this.buildConcrete(aniso);
      this.cache.military = this.buildMilitaryWall(aniso);
      this.cache.contactShadow = this.buildContactShadow();
      this.cache.curb = this.buildCurb(aniso);
      return this.cache;
    },

    buildAsphalt(aniso) {
      const [c, ctx] = makeCanvas(512, 512);
      ctx.fillStyle = '#1f242d';
      ctx.fillRect(0, 0, 512, 512);
      // Aggregate stone grain
      for (let i = 0; i < 16000; i++) {
        const x = Math.random() * 512;
        const y = Math.random() * 512;
        const v = 22 + Math.floor(Math.random() * 34);
        ctx.fillStyle = `rgb(${v},${v + 2},${v + 6})`;
        ctx.fillRect(x, y, 2, 2);
      }
      // Subtle tire wear lanes
      ctx.fillStyle = 'rgba(10,12,16,0.22)';
      ctx.fillRect(105, 0, 58, 512);
      ctx.fillRect(349, 0, 58, 512);
      // White outer shoulder lines
      ctx.fillStyle = '#d8e1ec';
      ctx.fillRect(22, 0, 10, 512);
      ctx.fillRect(480, 0, 10, 512);
      // Double yellow center line
      ctx.fillStyle = '#eab308';
      ctx.fillRect(247, 0, 6, 512);
      ctx.fillRect(259, 0, 6, 512);
      // Dashed lane dividers
      ctx.fillStyle = 'rgba(241,245,249,0.85)';
      for (let y = 16; y < 512; y += 96) {
        ctx.fillRect(136, y, 6, 48);
        ctx.fillRect(370, y, 6, 48);
      }
      return finishTex(c, 1, 1, true, aniso);
    },

    buildCurb(aniso) {
      const [c, ctx] = makeCanvas(128, 128);
      for (let y = 0; y < 128; y += 32) {
        ctx.fillStyle = (y / 32) % 2 === 0 ? '#dc2626' : '#f8fafc';
        ctx.fillRect(0, y, 128, 32);
      }
      return finishTex(c, 1, 1, true, aniso);
    },

    buildRunway(aniso) {
      const [c, ctx] = makeCanvas(512, 512);
      ctx.fillStyle = '#383f4a';
      ctx.fillRect(0, 0, 512, 512);
      ctx.strokeStyle = 'rgba(20,24,30,0.45)';
      ctx.lineWidth = 2;
      for (let i = 0; i <= 512; i += 64) {
        ctx.beginPath(); ctx.moveTo(i, 0); ctx.lineTo(i, 512); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(0, i); ctx.lineTo(512, i); ctx.stroke();
      }
      for (let i = 0; i < 6000; i++) {
        const v = 45 + Math.floor(Math.random() * 35);
        ctx.fillStyle = `rgba(${v},${v},${v},0.4)`;
        ctx.fillRect(Math.random() * 512, Math.random() * 512, 2, 2);
      }
      ctx.fillStyle = '#f8fafc';
      for (let y = 20; y < 512; y += 96) ctx.fillRect(248, y, 16, 52);
      ctx.fillStyle = '#facc15';
      ctx.fillRect(14, 0, 8, 512);
      ctx.fillRect(490, 0, 8, 512);
      return finishTex(c, 1, 6, true, aniso);
    },

    buildBiomeTex(base, hi, lo, rx, ry, aniso) {
      const [c, ctx] = makeCanvas(512, 512);
      ctx.fillStyle = base;
      ctx.fillRect(0, 0, 512, 512);
      for (let i = 0; i < 12000; i++) {
        const x = Math.random() * 512;
        const y = Math.random() * 512;
        ctx.fillStyle = Math.random() > 0.5 ? hi : lo;
        ctx.globalAlpha = 0.25 + Math.random() * 0.35;
        ctx.fillRect(x, y, 2 + Math.random() * 5, 2 + Math.random() * 5);
      }
      ctx.globalAlpha = 1;
      return finishTex(c, rx, ry, true, aniso);
    },

    buildDesertTex(aniso) {
      const [c, ctx] = makeCanvas(512, 512);
      ctx.fillStyle = '#b97745';
      ctx.fillRect(0, 0, 512, 512);
      // Wind-swept sand ripples
      for (let y = 0; y < 512; y += 12) {
        ctx.fillStyle = y % 24 === 0 ? 'rgba(232,179,120,0.34)' : 'rgba(138,76,38,0.28)';
        ctx.beginPath();
        ctx.moveTo(0, y);
        for (let x = 0; x <= 512; x += 32) {
          ctx.lineTo(x, y + Math.sin(x * 0.03 + y * 0.08) * 5);
        }
        ctx.lineTo(512, y + 10);
        ctx.lineTo(0, y + 10);
        ctx.closePath();
        ctx.fill();
      }
      for (let i = 0; i < 7000; i++) {
        ctx.fillStyle = Math.random() > 0.5 ? 'rgba(245,204,154,0.28)' : 'rgba(105,53,26,0.28)';
        ctx.fillRect(Math.random() * 512, Math.random() * 512, 2, 2);
      }
      return finishTex(c, 32, 32, true, aniso);
    },

    buildVolcanoTex(aniso) {
      const [c, ctx] = makeCanvas(512, 512);
      ctx.fillStyle = '#262124';
      ctx.fillRect(0, 0, 512, 512);
      for (let i = 0; i < 8000; i++) {
        const v = 26 + Math.floor(Math.random() * 28);
        ctx.fillStyle = `rgb(${v + 4},${v},${v})`;
        ctx.fillRect(Math.random() * 512, Math.random() * 512, 3, 3);
      }
      // Glowing magma fissures
      ctx.strokeStyle = 'rgba(249,115,22,0.75)';
      ctx.lineWidth = 3;
      for (let i = 0; i < 7; i++) {
        ctx.beginPath();
        let x = Math.random() * 512, y = Math.random() * 512;
        ctx.moveTo(x, y);
        for (let s = 0; s < 6; s++) {
          x += (Math.random() - 0.5) * 90;
          y += (Math.random() - 0.5) * 90;
          ctx.lineTo(x, y);
        }
        ctx.stroke();
      }
      return finishTex(c, 26, 26, true, aniso);
    },

    buildWaterTex(aniso) {
      const [c, ctx] = makeCanvas(512, 512);
      ctx.fillStyle = '#0c4a6e';
      ctx.fillRect(0, 0, 512, 512);
      for (let i = 0; i < 360; i++) {
        const x = Math.random() * 512, y = Math.random() * 512;
        ctx.fillStyle = Math.random() > 0.5 ? 'rgba(56,189,248,0.22)' : 'rgba(7,40,68,0.35)';
        ctx.fillRect(x, y, 22 + Math.random() * 44, 3 + Math.random() * 4);
      }
      return finishTex(c, 48, 48, true, aniso);
    },

    buildNoiseBump(w, h, amp, aniso) {
      const [c, ctx] = makeCanvas(w, h);
      const img = ctx.createImageData(w, h);
      for (let i = 0; i < img.data.length; i += 4) {
        const v = 128 + Math.floor((Math.random() - 0.5) * amp * 2);
        img.data[i] = img.data[i + 1] = img.data[i + 2] = v;
        img.data[i + 3] = 255;
      }
      ctx.putImageData(img, 0, 0);
      return finishTex(c, 16, 16, false, aniso);
    },

    buildSkyscraper(variant, aniso) {
      const [c, ctx] = makeCanvas(256, 512);
      const palettes = [
        ['#1e293b', '#334155', '#0f172a', '#38bdf8'],
        ['#292524', '#44403c', '#1c1917', '#fbbf24'],
        ['#1e1b2e', '#312e4a', '#111827', '#818cf8']
      ];
      const [frame, panel, glass, sheen] = palettes[variant % 3];
      ctx.fillStyle = frame;
      ctx.fillRect(0, 0, 256, 512);
      const cols = 6, rows = 14;
      const cw = 256 / cols, rh = 512 / rows;
      for (let r = 0; r < rows; r++) {
        for (let col = 0; col < cols; col++) {
          const x = col * cw + 4, y = r * rh + 4, w = cw - 8, h = rh - 8;
          const grad = ctx.createLinearGradient(x, y, x + w, y + h);
          grad.addColorStop(0, glass);
          grad.addColorStop(0.55, panel);
          grad.addColorStop(1, Math.random() > 0.65 ? sheen : glass);
          ctx.fillStyle = grad;
          ctx.fillRect(x, y, w, h);
          // Subtle interior blinds
          ctx.fillStyle = 'rgba(255,255,255,0.08)';
          ctx.fillRect(x, y, w, h * 0.35);
        }
      }
      return finishTex(c, 1, 1, true, aniso);
    },

    buildWindowEmissive(aniso) {
      const [c, ctx] = makeCanvas(256, 512);
      ctx.fillStyle = '#000000';
      ctx.fillRect(0, 0, 256, 512);
      const cols = 6, rows = 14;
      const cw = 256 / cols, rh = 512 / rows;
      for (let r = 0; r < rows; r++) {
        for (let col = 0; col < cols; col++) {
          if (Math.random() > 0.48) {
            ctx.fillStyle = Math.random() > 0.35 ? '#fde68a' : '#7dd3fc';
            ctx.fillRect(col * cw + 5, r * rh + 5, cw - 10, rh - 10);
          }
        }
      }
      return finishTex(c, 1, 1, true, aniso);
    },

    buildConcrete(aniso) {
      const [c, ctx] = makeCanvas(256, 256);
      ctx.fillStyle = '#64748b';
      ctx.fillRect(0, 0, 256, 256);
      for (let i = 0; i < 4000; i++) {
        const v = 85 + Math.floor(Math.random() * 45);
        ctx.fillStyle = `rgb(${v},${v + 4},${v + 8})`;
        ctx.fillRect(Math.random() * 256, Math.random() * 256, 2, 2);
      }
      ctx.strokeStyle = 'rgba(15,23,42,0.35)';
      for (let y = 0; y < 256; y += 64) {
        ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(256, y); ctx.stroke();
      }
      return finishTex(c, 2, 2, true, aniso);
    },

    buildMilitaryWall(aniso) {
      const [c, ctx] = makeCanvas(256, 256);
      ctx.fillStyle = '#4b5548';
      ctx.fillRect(0, 0, 256, 256);
      for (let i = 0; i < 3000; i++) {
        const v = 60 + Math.floor(Math.random() * 35);
        ctx.fillStyle = `rgb(${v},${v + 6},${v - 4})`;
        ctx.fillRect(Math.random() * 256, Math.random() * 256, 2, 2);
      }
      // Yellow/black hazard stripe along base
      ctx.fillStyle = '#eab308';
      ctx.fillRect(0, 212, 256, 28);
      ctx.fillStyle = '#111827';
      for (let x = -32; x < 280; x += 32) {
        ctx.beginPath();
        ctx.moveTo(x, 212); ctx.lineTo(x + 14, 212);
        ctx.lineTo(x + 28, 240); ctx.lineTo(x + 14, 240);
        ctx.closePath(); ctx.fill();
      }
      return finishTex(c, 2, 1, true, aniso);
    },

    buildContactShadow() {
      const [c, ctx] = makeCanvas(128, 128);
      const g = ctx.createRadialGradient(64, 64, 10, 64, 64, 62);
      g.addColorStop(0, 'rgba(0,0,0,0.72)');
      g.addColorStop(0.65, 'rgba(0,0,0,0.32)');
      g.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, 128, 128);
      const tex = new THREE.CanvasTexture(c);
      tex.needsUpdate = true;
      return tex;
    },

    buildSkyTexture(preset) {
      const [c, ctx] = makeCanvas(1024, 512);
      const g = ctx.createLinearGradient(0, 0, 0, 512);
      if (preset === 'day') {
        g.addColorStop(0.0, '#0c4a8a');
        g.addColorStop(0.42, '#3898dc');
        g.addColorStop(0.54, '#bae6fd');
        g.addColorStop(0.60, '#e0f2fe');
        g.addColorStop(1.0, '#1e3a5f');
      } else if (preset === 'sunset') {
        g.addColorStop(0.0, '#1e1b4b');
        g.addColorStop(0.35, '#7c2d12');
        g.addColorStop(0.50, '#f97316');
        g.addColorStop(0.57, '#fde047');
        g.addColorStop(1.0, '#1c1917');
      } else if (preset === 'night') {
        g.addColorStop(0.0, '#020617');
        g.addColorStop(0.45, '#0b1630');
        g.addColorStop(0.55, '#1e293b');
        g.addColorStop(1.0, '#020617');
      } else { // storm
        g.addColorStop(0.0, '#0f172a');
        g.addColorStop(0.45, '#334155');
        g.addColorStop(0.56, '#475569');
        g.addColorStop(1.0, '#0f172a');
      }
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, 1024, 512);

      // Stars at night
      if (preset === 'night') {
        for (let i = 0; i < 650; i++) {
          const b = 150 + Math.floor(Math.random() * 105);
          ctx.fillStyle = `rgba(${b},${b + 10},255,${0.4 + Math.random() * 0.6})`;
          ctx.fillRect(Math.random() * 1024, Math.random() * 235, Math.random() > 0.85 ? 2 : 1, Math.random() > 0.85 ? 2 : 1);
        }
      }

      // Volumetric-style soft cloud puffs
      const cloudColor = preset === 'sunset' ? 'rgba(254,215,170,0.32)' :
                         preset === 'night'  ? 'rgba(30,41,59,0.28)' :
                         preset === 'storm'  ? 'rgba(15,23,42,0.52)' : 'rgba(255,255,255,0.42)';
      for (let i = 0; i < 55; i++) {
        const cx = Math.random() * 1024;
        const cy = 60 + Math.random() * 165;
        const rx = 45 + Math.random() * 90;
        const ry = 12 + Math.random() * 24;
        const cg = ctx.createRadialGradient(cx, cy, 4, cx, cy, rx);
        cg.addColorStop(0, cloudColor);
        cg.addColorStop(1, 'rgba(255,255,255,0)');
        ctx.fillStyle = cg;
        ctx.beginPath();
        ctx.ellipse(cx, cy, rx, ry, 0, 0, Math.PI * 2);
        ctx.fill();
      }
      const tex = new THREE.CanvasTexture(c);
      tex.encoding = THREE.sRGBEncoding;
      tex.needsUpdate = true;
      return tex;
    }
  };

  global.TextureLab = TextureLab;
})(window);
