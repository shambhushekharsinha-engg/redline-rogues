(function(global) {
  'use strict';

  const DEFAULT_KEYBINDS = {
    interact: 'KeyE',
    reload: 'KeyR',
    meleeOrRocket: 'KeyF',
    slowMo: 'KeyQ',
    grenade: 'KeyG',
    nvg: 'KeyT',
    cameraToggle: 'KeyP',
    timeCycle: 'KeyN',
    mapToggle: 'KeyM',
    scopeToggle: 'KeyV',
    crouchToggle: 'KeyC',
    pointerLock: 'KeyL',
    diagnostics: 'F3'
  };

  const Input = {
    keys: {},
    keybinds: { ...DEFAULT_KEYBINDS },
    listeningAction: null,
    joyX: 0,
    joyY: 0,
    lookDX: 0,
    lookDY: 0,
    mouseDown: false,
    rightDown: false,
    draggingLook: false,
    lastMouseX: 0,
    lastMouseY: 0,
    pointerLocked: false,
    touchFire: false,
    touchJump: false,
    touchDrift: false,
    isTouch: false,
    gpPrevButtons: {},
    gpConnected: false,

    init(canvas, callbacks) {
      this.loadKeybinds();
      this.isTouch = ('ontouchstart' in window) || navigator.maxTouchPoints > 0;
      if (this.isTouch) {
        const tl = document.getElementById('touchLayer');
        if (tl) tl.classList.remove('hidden');
      }

      // Keyboard
      window.addEventListener('keydown', e => {
        if (e.target && (e.target.tagName === 'TEXTAREA' || e.target.tagName === 'INPUT')) return;
        const code = e.code;
        if (this.listeningAction) {
          e.preventDefault();
          if (code !== 'Escape') {
            this.setKeybind(this.listeningAction, code);
          }
          const cb = this.onRebindComplete;
          this.listeningAction = null;
          this.onRebindComplete = null;
          if (typeof cb === 'function') cb(code);
          return;
        }
        this.keys[code] = true;
        const kb = this.keybinds;
        if (code === kb.interact) callbacks.onInteract();
        if (code === kb.reload && callbacks.onReload) callbacks.onReload();
        if (code === kb.meleeOrRocket) callbacks.onMeleeOrRocket();
        if (code === kb.slowMo) callbacks.onSlowMo();
        if (code === kb.grenade) callbacks.onGrenade();
        if (code === kb.nvg) callbacks.onNVG();
        if (code === kb.cameraToggle) callbacks.onCameraToggle();
        if (code === kb.timeCycle) callbacks.onTimeCycle();
        if (code === kb.mapToggle) callbacks.onMapToggle();
        if (code === kb.scopeToggle) callbacks.onScopeToggle();
        if (code === kb.crouchToggle) callbacks.onCrouchToggle();
        if (code === kb.pointerLock) callbacks.onPointerLockToggle();
        if (code === kb.diagnostics) { e.preventDefault(); if (callbacks.onDiagnosticsToggle) callbacks.onDiagnosticsToggle(); }
        if (code === 'Escape') callbacks.onEscape();
        if (code >= 'Digit1' && code <= 'Digit6') callbacks.onWeaponSelect(parseInt(code.slice(5), 10) - 1);
      });

      // Phase 0 Fix (BUG-03): Prevent stuck keys/touch/mouse when tab loses focus or Telegram minimizes
      window.addEventListener('blur', () => this.resetAll());
      document.addEventListener('visibilitychange', () => {
        if (document.hidden) this.resetAll();
      });

      window.addEventListener('keyup', e => {
        this.keys[e.code] = false;
      });

      // Mouse Wheel weapon switch
      window.addEventListener('wheel', e => {
        if (document.querySelector('.modal:not(.hidden)')) return;
        callbacks.onWeaponStep(e.deltaY > 0 ? 1 : -1);
      }, { passive: true });

      // Pointer Lock status
      document.addEventListener('pointerlockchange', () => {
        this.pointerLocked = (document.pointerLockElement === canvas);
        const btn = document.getElementById('lockMouseBtn');
        if (btn) {
          btn.textContent = this.pointerLocked ? '🔒 AIM LOCKED [ESC]' : '🔓 LOCK AIM [L]';
          btn.classList.toggle('on', this.pointerLocked);
        }
      });

      // Mouse Look (Both Pointer Lock AND Smooth Click-Drag!)
      canvas.addEventListener('contextmenu', e => e.preventDefault());
      canvas.addEventListener('mousedown', e => {
        AudioFX.init();
        if (e.button === 0) {
          if (this.pointerLocked) {
            this.mouseDown = true;
            callbacks.onFireTap();
          } else {
            this.draggingLook = true;
            this.lastMouseX = e.clientX;
            this.lastMouseY = e.clientY;
            this.dragMoved = 0;
          }
        } else if (e.button === 2) {
          this.rightDown = true;
          this.draggingLook = true;
          this.lastMouseX = e.clientX;
          this.lastMouseY = e.clientY;
          if (this.pointerLocked) callbacks.onScopeToggle();
        }
      });

      window.addEventListener('mousemove', e => {
        if (this.pointerLocked) {
          this.lookDX += e.movementX * 0.0024;
          this.lookDY += e.movementY * 0.0020;
        } else if (this.draggingLook) {
          const dx = e.clientX - this.lastMouseX;
          const dy = e.clientY - this.lastMouseY;
          this.lastMouseX = e.clientX;
          this.lastMouseY = e.clientY;
          this.dragMoved = (this.dragMoved || 0) + Math.abs(dx) + Math.abs(dy);
          this.lookDX += dx * 0.0042;
          this.lookDY += dy * 0.0034;
        }
      });

      window.addEventListener('mouseup', e => {
        if (e.button === 0) {
          if (!this.pointerLocked && this.draggingLook && (this.dragMoved || 0) < 9) {
            callbacks.onFireTap();
          }
          this.mouseDown = false;
          this.draggingLook = false;
        } else if (e.button === 2) {
          this.rightDown = false;
          this.draggingLook = false;
        }
      });

      // Analog Virtual Joystick (Touch)
      const joyBase = document.getElementById('joyBase');
      const joyKnob = document.getElementById('joyKnob');
      let joyTouchId = null;

      if (joyBase && joyKnob) {
        const updateJoy = (clientX, clientY) => {
          const rect = joyBase.getBoundingClientRect();
          const cx = rect.left + rect.width / 2;
          const cy = rect.top + rect.height / 2;
          const maxR = rect.width * 0.42;
          let dx = clientX - cx, dy = clientY - cy;
          const dist = Math.hypot(dx, dy);
          if (dist > maxR) { dx = (dx / dist) * maxR; dy = (dy / dist) * maxR; }
          this.joyX = dx / maxR;
          this.joyY = -dy / maxR; // +1 forward
          joyKnob.style.transform = `translate(calc(-50% + ${dx}px), calc(-50% + ${dy}px))`;
        };
        joyBase.addEventListener('touchstart', e => {
          e.preventDefault(); AudioFX.init();
          const t = e.changedTouches[0];
          joyTouchId = t.identifier;
          updateJoy(t.clientX, t.clientY);
        }, { passive: false });
        joyBase.addEventListener('touchmove', e => {
          e.preventDefault();
          for (const t of e.changedTouches) {
            if (t.identifier === joyTouchId) updateJoy(t.clientX, t.clientY);
          }
        }, { passive: false });
        const resetJoy = e => {
          for (const t of e.changedTouches) {
            if (t.identifier === joyTouchId) {
              joyTouchId = null; this.joyX = 0; this.joyY = 0;
              joyKnob.style.transform = 'translate(-50%, -50%)';
            }
          }
        };
        joyBase.addEventListener('touchend', resetJoy);
        joyBase.addEventListener('touchcancel', resetJoy);
      }

      // Touch Look Pad (Right Screen Half)
      const lookPad = document.getElementById('touchLookPad');
      let lookTouchId = null, lx = 0, ly = 0;
      if (lookPad) {
        lookPad.addEventListener('touchstart', e => {
          const t = e.changedTouches[0];
          lookTouchId = t.identifier; lx = t.clientX; ly = t.clientY;
        }, { passive: true });
        lookPad.addEventListener('touchmove', e => {
          for (const t of e.changedTouches) {
            if (t.identifier === lookTouchId) {
              this.lookDX += (t.clientX - lx) * 0.0055;
              this.lookDY += (t.clientY - ly) * 0.0044;
              lx = t.clientX; ly = t.clientY;
            }
          }
        }, { passive: true });
        const endLook = e => {
          for (const t of e.changedTouches) if (t.identifier === lookTouchId) lookTouchId = null;
        };
        lookPad.addEventListener('touchend', endLook);
        lookPad.addEventListener('touchcancel', endLook);
      }

      // Touch Action Buttons
      const bindHold = (id, prop, onTap) => {
        const el = document.getElementById(id);
        if (!el) return;
        let lastTouchTs = 0;
        el.addEventListener('touchstart', e => { e.preventDefault(); lastTouchTs = performance.now(); AudioFX.init(); if (prop) this[prop] = true; if (onTap) onTap(); }, { passive: false });
        el.addEventListener('touchend', e => { e.preventDefault(); if (prop) this[prop] = false; }, { passive: false });
        el.addEventListener('touchcancel', () => { if (prop) this[prop] = false; });
        el.addEventListener('click', () => { if (performance.now() - lastTouchTs < 450) return; AudioFX.init(); if (onTap) onTap(); });
      };
      bindHold('btnTouchFire', 'touchFire', () => callbacks.onFireTap());
      bindHold('btnTouchScope', null, () => callbacks.onScopeToggle());
      bindHold('btnTouchJump', 'touchJump', null);
      bindHold('btnTouchDrift', 'touchDrift', null);
      bindHold('btnTouchAct', null, () => callbacks.onInteract());
      bindHold('btnTouchMelee', null, () => callbacks.onMeleeOrRocket());
      bindHold('btnTouchSlow', null, () => callbacks.onSlowMo());
    },

    getMoveAxis() {
      let x = this.joyX;
      let y = this.joyY;
      if (this.keys['KeyW'] || this.keys['ArrowUp']) y += 1;
      if (this.keys['KeyS'] || this.keys['ArrowDown']) y -= 1;
      if (this.keys['KeyD'] || this.keys['ArrowRight']) x += 1;
      if (this.keys['KeyA'] || this.keys['ArrowLeft']) x -= 1;
      const mag = Math.hypot(x, y);
      if (mag > 1) { x /= mag; y /= mag; }
      return { x, y };
    },

    consumeLook() {
      const dx = this.lookDX, dy = this.lookDY;
      this.lookDX = 0; this.lookDY = 0;
      return { dx, dy };
    },

    isSprintingOrDrifting() {
      return !!(this.keys['ShiftLeft'] || this.keys['ShiftRight'] || this.touchDrift);
    },

    isJumpOrNitro() {
      return !!(this.keys['Space'] || this.touchJump);
    },

    isFiring() {
      return !!(this.mouseDown || this.touchFire || this.keys['Enter']);
    },

    isChopperDescending() {
      return !!(this.keys[this.keybinds.crouchToggle || 'KeyC'] || this.touchDrift);
    },

    loadKeybinds() {
      try {
        const raw = localStorage.getItem('rr_keybinds_v1');
        if (raw) {
          const parsed = JSON.parse(raw);
          if (parsed && typeof parsed === 'object') {
            for (const k of Object.keys(DEFAULT_KEYBINDS)) {
              if (typeof parsed[k] === 'string' && parsed[k].length > 0 && parsed[k].length <= 24) {
                this.keybinds[k] = parsed[k];
              }
            }
          }
        }
      } catch (e) {}
    },

    setKeybind(action, code) {
      if (!Object.prototype.hasOwnProperty.call(DEFAULT_KEYBINDS, action)) return false;
      if (typeof code !== 'string' || !code || code.length > 24) return false;
      this.keybinds[action] = code;
      try { localStorage.setItem('rr_keybinds_v1', JSON.stringify(this.keybinds)); } catch (e) {}
      return true;
    },

    resetKeybinds() {
      this.keybinds = { ...DEFAULT_KEYBINDS };
      try { localStorage.removeItem('rr_keybinds_v1'); } catch (e) {}
    },

    startRebind(action, onComplete) {
      if (!Object.prototype.hasOwnProperty.call(DEFAULT_KEYBINDS, action)) return;
      this.listeningAction = action;
      this.onRebindComplete = onComplete || null;
    },

    formatKeyCode(code) {
      if (!code) return '?';
      if (code.startsWith('Key')) return code.slice(3);
      if (code.startsWith('Digit')) return code.slice(5);
      return code;
    },

    resetAll() {
      this.keys = {};
      this.joyX = 0;
      this.joyY = 0;
      this.lookDX = 0;
      this.lookDY = 0;
      this.mouseDown = false;
      this.rightDown = false;
      this.draggingLook = false;
      this.touchFire = false;
      this.touchJump = false;
      this.touchDrift = false;
      this.gpPrevButtons = {};
      const knob = document.getElementById('joyKnob');
      if (knob) knob.style.transform = 'translate(-50%, -50%)';
    },

    pollGamepad(dt, callbacks) {
      if (typeof navigator === 'undefined' || !navigator.getGamepads) return;
      const pads = navigator.getGamepads();
      const gp = pads && (pads[0] || pads[1] || pads[2] || pads[3]);
      if (!gp || !gp.connected) {
        this.gpConnected = false;
        return;
      }
      this.gpConnected = true;
      const dz = 0.16;
      const ax0 = Math.abs(gp.axes[0] || 0) > dz ? gp.axes[0] : 0;
      const ax1 = Math.abs(gp.axes[1] || 0) > dz ? gp.axes[1] : 0;
      const ax2 = Math.abs(gp.axes[2] || 0) > dz ? gp.axes[2] : 0;
      const ax3 = Math.abs(gp.axes[3] || 0) > dz ? gp.axes[3] : 0;
      if (ax0 !== 0 || ax1 !== 0) {
        this.joyX = ax0;
        this.joyY = ax1;
      }
      if (ax2 !== 0 || ax3 !== 0) {
        const sens = 160 * (dt || 0.016);
        this.lookDX += ax2 * sens;
        this.lookDY += ax3 * sens;
      }
      const btn = i => !!(gp.buttons[i] && gp.buttons[i].pressed);
      const justPressed = i => {
        const cur = btn(i);
        const prev = !!this.gpPrevButtons[i];
        this.gpPrevButtons[i] = cur;
        return cur && !prev;
      };
      // RT (7) -> Fire, LT (6) -> Aim/Brake, A (0) -> Jump/Drift
      this.mouseDown = btn(7) || this.mouseDown;
      this.rightDown = btn(6) || this.rightDown;
      this.touchJump = btn(0) || this.touchJump;
      if (justPressed(2) && callbacks && callbacks.onReload) callbacks.onReload();      // X
      if (justPressed(3) && callbacks && callbacks.onInteract) callbacks.onInteract();  // Y
      if (justPressed(1) && callbacks && callbacks.onMeleeOrRocket) callbacks.onMeleeOrRocket(); // B
    }
  };

  global.Input = Input;
})(window);
