(async () => {
  const $ = id => document.getElementById(id);
  const state = {
    tab: 'story', stageId: 1, act: 1, garageSub: 'tune',
    sandboxUnlock: false, ws: null, squadCode: null,
    jugaadArmed: false, lastFailCount: 0,
  };

  const ICONS = { coins: '🪙', scrap: '⚙️', nitro_cores: '⚡', cipher_keys: '🔑', syndicate_chips: '♦️', blueprints: '📜' };
  const PORTRAIT_COLORS = {
    Kiran: ['#f59e0b', '#78350f', '🔧'], Zoya: ['#38bdf8', '#0c4a6e', '💻'],
    'Rocky Gold': ['#fbbf24', '#713f12', '👑'], 'Inspector Dholak': ['#3b82f6', '#1e3a8a', '🚔'],
    Viper: ['#ef4444', '#7f1d1d', '🐍'], 'Cyclone Rao': ['#0ea5e9', '#0c4a6e', '🌪️'],
  };

  function portraitSvg(name) {
    const [fg, bg, em] = PORTRAIT_COLORS[name] || ['#e11d48', '#4c0519', '🏎️'];
    return `<svg viewBox="0 0 64 64" width="56" height="56"><rect width="64" height="64" rx="10" fill="${bg}"/><circle cx="32" cy="26" r="14" fill="${fg}" opacity="0.25"/><text x="32" y="40" text-anchor="middle" font-size="28">${em}</text></svg>`;
  }

  function toast(msg) {
    const el = $('toast'); el.textContent = msg; el.classList.remove('hidden');
    clearTimeout(toast._t); toast._t = setTimeout(() => el.classList.add('hidden'), 2800);
  }

  function showCallout(msg) {
    const el = $('hud-callout');
    if (!el) return;
    el.textContent = msg;
    el.classList.remove('hidden');
    clearTimeout(showCallout._t);
    showCallout._t = setTimeout(() => el.classList.add('hidden'), 1300);
  }

  function fmtRewards(r) {
    return Object.entries(r || {}).filter(([, v]) => v > 0).map(([k, v]) => `+${v} ${ICONS[k] || k}`).join('  ');
  }

  function fmtCost(c) {
    const arr = Object.entries(c || {}).filter(([, v]) => v > 0).map(([k, v]) => `${v} ${ICONS[k] || k}`);
    return arr.length ? arr.join(' + ') : 'FREE';
  }

  function getEquippedCarSpec() {
    const p = window.RRAdapter.getProfile();
    const cat = window.RRAdapter.getCatalog();
    return (cat && cat.vehicles.find(v => v.car_id === p.user.equipped_car)) || { car_id: 'kestrel_gt', name: 'Kestrel GT-R', model_type: 'coupe', stats: { speed_mult: 1, armor_bonus: 0, nitro_mult: 1, drift_mult: 1 } };
  }

  function getEquippedWeaponSpec() {
    const p = window.RRAdapter.getProfile();
    const cat = window.RRAdapter.getCatalog();
    return (cat && cat.weapons.find(w => w.weapon_id === p.user.equipped_weapon)) || { weapon_id: 'ghost_pistol', name: 'Kestrel-9', stats: { damage: 1, mag_size: 6, reload_ms: 850, scope_fov: 25, aim_assist_px: 62 } };
  }

  function renderHeader() {
    const p = window.RRAdapter.getProfile();
    if (!p) return;
    const u = p.user;
    $('runner-label').innerHTML = `<strong>${u.runner_name}</strong> • ${u.home_city} • 🏆 ${u.rep_points} Rep`;
    $('sync-pill').textContent = window.RRAdapter.getMode() === 'cloud' ? '☁️ CLOUD' : '💾 LOCAL';
    $('mute-pill').textContent = window.RRAudio.isMuted() ? '🔇' : '🔊';
    $('pouch-bar').innerHTML = [
      ['coins', u.coins], ['scrap', u.scrap], ['nitro_cores', u.nitro_cores],
      ['cipher_keys', u.cipher_keys], ['syndicate_chips', u.syndicate_chips], ['blueprints', u.blueprints],
    ].map(([k, v]) => `<span class="pouch-item">${ICONS[k]} ${v}</span>`).join('');
  }

  function getDoneSet(stageId) {
    const p = window.RRAdapter.getProfile();
    return new Set((p.completed_parts || []).filter(x => (x.stage_id || 1) === stageId).map(x => x.part_id));
  }

  function getNextPartId(stageId) {
    const st = window.RRAdapter.getStage(stageId);
    const total = st ? st.total_parts : 60;
    const done = getDoneSet(stageId);
    for (let i = 1; i <= total; i++) if (!done.has(i)) return i;
    return total;
  }

  // ---------------- TAB RENDERERS ----------------
  async function renderTab() {
    renderHeader();
    const panel = $('main-panel');
    panel.classList.toggle('compact', state.tab === 'garage' && state.garageSub === 'tune');
    if (state.tab === 'story') renderStoryTab(panel);
    else if (state.tab === 'garage') renderGarageTab(panel);
    else if (state.tab === 'ops') renderOpsTab(panel);
    else if (state.tab === 'world') await renderWorldTab(panel);
    else if (state.tab === 'sync') renderSyncTab(panel);
  }

  function renderStoryTab(panel) {
    const st = window.RRAdapter.getStage(state.stageId);
    const mut = window.RRAdapter.getMutator();
    if (!st) { panel.innerHTML = '<p>Loading Chapter 1...</p>'; return; }
    const done = getDoneSet(state.stageId);
    const nextId = getNextPartId(state.stageId);
    const actParts = st.parts.filter(p => p.act === state.act);
    

    let html = `
      <div class="row" style="justify-content:space-between;margin-bottom:6px">
        <div class="act-tabs" style="margin:0;padding:0;flex:1">
          ${[
            [1, 'S1 Harbor', 60], [2, 'S2 Monsoon', 65], [3, 'S3 Neon', 60], [4, 'S4 Alpine', 60], [5, 'S5 Citadel', 60]
          ].map(([sid, lbl, tot]) => `<button class="act-tab ${state.stageId===sid?'active':''}" data-stage="${sid}">${lbl} (${getDoneSet(sid).size}/${tot})</button>`).join('')}
        </div>
        <button class="btn sm secondary" id="btn-sandbox">${state.sandboxUnlock ? '🔓 All' : '🔒 Order'}</button>
      </div>
      <div class="mutator-bar">⚡ <strong>Daily Mutator — ${mut.name}:</strong> ${mut.desc}</div>
      <div class="row" style="justify-content:space-between;margin:6px 0">
        <div class="runner-meta"><strong>${st.stage_title}</strong> • ~${st.target_duration_minutes} mins</div>
        <button class="btn sm amber" id="btn-daily-open">🎁 Daily Streak</button>
      </div>
      <div class="act-tabs">
        ${[1,2,3,4,5,6].map(a => `<button class="act-tab ${state.act===a?'active':''}" data-act="${a}">Act ${a}</button>`).join('')}
      </div>
    `;

    actParts.forEach(part => {
      const isDone = done.has(part.part_id);
      const isCur = part.part_id === nextId;
      const unlocked = state.sandboxUnlock || part.part_id <= nextId;
      const cls = isDone ? 'done' : (isCur ? 'current' : (unlocked ? '' : 'locked'));
      const tag = part.play_mode === 'HYBRID'
        ? `<span class="mode-tag hybrid">🤖 BOT+WEB</span>`
        : `<span class="mode-tag web3d">🏎️ 3D ${part.web_mode.toUpperCase()}</span>`;
      html += `
        <div class="part-card ${cls}">
          <div>
            <div class="part-title">${isDone ? '✅ ' : ''}Part ${part.part_id}: ${part.title}</div>
            <div class="part-sub">${tag} ${fmtRewards(part.rewards)}</div>
          </div>
          <button class="btn sm ${isCur ? 'amber' : (isDone ? 'secondary' : '')}" data-launch="${part.part_id}" ${unlocked ? '' : 'disabled'}>
            ${isDone ? 'Replay' : 'Play'}
          </button>
        </div>
      `;
    });

    panel.innerHTML = html;
    panel.querySelector('#btn-sandbox').onclick = () => { state.sandboxUnlock = !state.sandboxUnlock; renderTab(); };
    panel.querySelector('#btn-daily-open').onclick = () => openDailyModal();
    panel.querySelectorAll('[data-stage]').forEach(b => b.onclick = () => { state.stageId = parseInt(b.dataset.stage, 10); state.act = 1; renderTab(); });
    panel.querySelectorAll('[data-act]').forEach(b => b.onclick = () => { state.act = parseInt(b.dataset.act, 10); renderTab(); });
    panel.querySelectorAll('[data-launch]').forEach(b => b.onclick = () => launchPart(state.stageId, parseInt(b.dataset.launch, 10)));
  }

  function renderGarageTab(panel) {
    const p = window.RRAdapter.getProfile();
    const g = p.garage;
    const cat = window.RRAdapter.getCatalog();
    const subNav = `
      <div class="act-tabs">
        <button class="act-tab ${state.garageSub==='tune'?'active':''}" data-gsub="tune">🔧 Tune & Crates</button>
        <button class="act-tab ${state.garageSub==='cars'?'active':''}" data-gsub="cars">🏎️ 3D Cars (4)</button>
        <button class="act-tab ${state.garageSub==='weapons'?'active':''}" data-gsub="weapons">🔫 Armory (3)</button>
      </div>
    `;

    if (state.garageSub === 'tune') {
      const stats = [
        ['engine', 'Engine', g.engine_lv, 'nitro_cores'],
        ['nitro', 'Nitro Tank', g.nitro_lv, 'nitro_cores'],
        ['armor', 'Steel Armor', g.armor_lv, 'scrap'],
        ['tires', 'Grip Tires', g.tires_lv, 'scrap'],
        ['scope', 'Tactical Scope', g.scope_lv, 'cipher_keys'],
      ];
      const colors = ['#e11d48', '#f59e0b', '#0284c7', '#10b981', '#a855f7', '#e2e8f0', '#1e293b'];
      panel.innerHTML = subNav + `
        <div class="swatch-row">${colors.map(c => `<div class="swatch" style="background:${c}" data-col="${c}"></div>`).join('')}</div>
        <div class="grid-2">
          ${stats.map(([id, name, lv, rare]) => `
            <div class="part-card" style="flex-direction:column;align-items:stretch;gap:5px">
              <div class="part-title">${name} — Lv.${lv}</div>
              <div class="part-sub">${200*lv*lv} 🪙 + ${lv>=2?lv:1} ${ICONS[rare]}</div>
              <button class="btn sm sky" data-upg="${id}">Upgrade</button>
            </div>
          `).join('')}
          <div class="part-card" style="flex-direction:column;align-items:stretch;gap:5px;border-color:rgba(245,158,11,0.5)">
            <div class="part-title">📦 Contraband Crate</div>
            <div class="part-sub">1 🔑 • 40% Coins, 25% Scrap, 18% Nitro, 12% Chips, 5% Blueprint</div>
            <button class="btn sm amber" id="btn-crate">Open (1 🔑)</button>
          </div>
        </div>
      `;
      panel.querySelectorAll('[data-col]').forEach(s => s.onclick = async () => {
        window.RREngine3D.setCarVisual(s.dataset.col, null);
        await window.RRAdapter.updateProfile({ car_color: s.dataset.col });
        toast('Paint job sprayed!');
      });
      panel.querySelectorAll('[data-upg]').forEach(b => b.onclick = async () => {
        try {
          const res = await window.RRAdapter.upgradeStat(b.dataset.upg);
          window.RRAudio.coin(); toast(`${b.dataset.upg.toUpperCase()} Lv.${res.new_level}!`); renderTab();
        } catch (e) { toast(e.message); }
      });
      panel.querySelector('#btn-crate').onclick = async () => {
        try {
          const res = await window.RRAdapter.openCrate();
          window.RRAudio.coin(); toast(`📦 (${res.odds_pct}%): ${res.reward_label}!`); renderTab();
        } catch (e) { toast(e.message); }
      };
    } else if (state.garageSub === 'cars') {
      const owned = g.unlocked_cars || ['kestrel_gt'];
      panel.innerHTML = subNav + (cat.vehicles || []).map(v => {
        const isOwned = owned.includes(v.car_id);
        const isEq = p.user.equipped_car === v.car_id;
        return `
          <div class="part-card ${isEq?'current':(isOwned?'done':'')}">
            <div>
              <div class="part-title">${v.name} <span class="mode-tag hybrid">${v.class}</span></div>
              <div class="part-sub">${v.tagline}</div>
              <div class="part-sub">⚡ Spd x${v.stats.speed_mult} • 🛡️ +${v.stats.armor_bonus} HP • 🔥 Nitro x${v.stats.nitro_mult}</div>
            </div>
            <button class="btn sm ${isEq?'secondary':(isOwned?'emerald':'amber')}" data-car="${v.car_id}" data-act="${isOwned?'equip':'unlock'}" ${isEq?'disabled':''}>
              ${isEq ? 'Equipped' : (isOwned ? 'Equip' : fmtCost(v.cost))}
            </button>
          </div>
        `;
      }).join('');
      panel.querySelectorAll('[data-car]').forEach(b => b.onclick = async () => {
        try {
          await window.RRAdapter.carAction(b.dataset.car, b.dataset.act);
          const sp = getEquippedCarSpec();
          window.RREngine3D.setCarVisual(window.RRAdapter.getProfile().user.car_color, sp.model_type);
          window.RRAudio.coin(); toast(`Vehicle active: ${sp.name}!`); renderTab();
        } catch (e) { toast(e.message); }
      });
    } else {
      const ownedW = g.unlocked_weapons || ['ghost_pistol'];
      panel.innerHTML = subNav + (cat.weapons || []).map(w => {
        const isOwned = ownedW.includes(w.weapon_id);
        const isEq = p.user.equipped_weapon === w.weapon_id;
        return `
          <div class="part-card ${isEq?'current':(isOwned?'done':'')}">
            <div>
              <div class="part-title">${w.name} <span class="mode-tag web3d">${w.class}</span></div>
              <div class="part-sub">${w.tagline}</div>
              <div class="part-sub">💥 DMG ${w.stats.damage} • 🔫 Mag ${w.stats.mag_size} • 🔄 ${w.stats.reload_ms}ms</div>
            </div>
            <button class="btn sm ${isEq?'secondary':(isOwned?'emerald':'amber')}" data-wp="${w.weapon_id}" data-act="${isOwned?'equip':'unlock'}" ${isEq?'disabled':''}>
              ${isEq ? 'Equipped' : (isOwned ? 'Equip' : fmtCost(w.cost))}
            </button>
          </div>
        `;
      }).join('');
      panel.querySelectorAll('[data-wp]').forEach(b => b.onclick = async () => {
        try {
          await window.RRAdapter.weaponAction(b.dataset.wp, b.dataset.act);
          window.RRAudio.reload(); toast(`Weapon equipped!`); renderTab();
        } catch (e) { toast(e.message); }
      });
    }
    panel.querySelectorAll('[data-gsub]').forEach(b => b.onclick = () => { state.garageSub = b.dataset.gsub; renderTab(); });
  }

  function renderOpsTab(panel) {
    const ops = window.RRAdapter.getOps() || [];
    const rm = window.RRAdapter.getRoadmap();
    panel.innerHTML = `
      <h2>Syndicate Ops & 14-Chapter Roadmap</h2>
      <p>Repeatable 3D contracts farm Coins, Scrap, Blueprints & Rep across Chapter 1's 7-day arc.</p>
      ${ops.map(op => `
        <div class="part-card">
          <div>
            <div class="part-title">${op.title}</div>
            <div class="part-sub"><span class="mode-tag web3d">${op.web_mode.toUpperCase()}</span> ${fmtRewards(op.rewards)}</div>
          </div>
          <button class="btn sm" data-op="${op.op_id}">Launch</button>
        </div>
      `).join('')}
      <h3>Year-1+ Scaling Campaign (Ch.1 = 7d, Ch.2 = 8d, Ch.3 = 10d...)</h3>
      ${(rm ? rm.chapters : []).map(c => `
        <div class="part-card ${c.chapter===1?'current':''}">
          <div>
            <div class="part-title">Ch.${c.chapter}: ${c.title}</div>
            <div class="part-sub">${c.target_days} Days (~${c.est_hours} hrs) • ${c.biome} • Boss: ${c.boss}</div>
          </div>
          <span class="mode-tag ${c.chapter===1?'hybrid':'web3d'}">${c.chapter===1?'305 PARTS LIVE':'UPCOMING'}</span>
        </div>
      `).join('')}
    `;
    panel.querySelectorAll('[data-op]').forEach(b => b.onclick = () => {
      const op = ops.find(o => o.op_id === b.dataset.op);
      if (op) launch3DMission(op, op.title, 'Kiran', `Syndicate Op: ${op.title}. Earn extra Rare Items!`, null, null, op.op_id);
    });
  }

  async function renderWorldTab(panel) {
    const p = window.RRAdapter.getProfile();
    const cat = window.RRAdapter.getCatalog();
    const lb = await window.RRAdapter.getLeaderboard();
    const cities = [
      ['Mumbai, IN', 184], ['Delhi, IN', 152], ['Patna, IN', 94],
      ['São Paulo, BR', 129], ['Jakarta, ID', 141], ['Istanbul, TR', 88], ['Manila, PH', 112], ['Tokyo, JP', 76]
    ];
    const r = p.referrals || { code: p.user.referral_code, total_invited: 0, verified_active: 0, claimed_tiers: [] };
    panel.innerHTML = `
      <h2>Global Hub, Dual Co-Op & Crew Invites</h2>
      <div class="grid-2" style="margin-bottom:8px">
        ${cities.map(([city, online]) => `
          <div class="part-card ${p.user.home_city===city?'current':''}" style="cursor:pointer" data-city="${city}">
            <div><div class="part-title">${city}</div><div class="part-sub">🟢 ${online} Rogues</div></div>
          </div>
        `).join('')}
      </div>
      <h3>🤝 Live Dual Mode Co-Op (Driver + Gunner)</h3>
      <div class="row">
        <button class="btn sm emerald" id="btn-create-squad">Create Code</button>
        <input id="squad-input" placeholder="RR-XXXX" style="width:118px;margin:0" value="${state.squadCode || ''}" />
        <button class="btn sm sky" id="btn-join-squad">Join</button>
      </div>
      <p id="squad-status" style="margin-top:6px;color:#38bdf8">${state.squadCode ? 'Room: ' + state.squadCode : 'Pair Driver + Gunner live over WebSockets.'}</p>

      <h3>👥 Invite Crew (Anti-Farm Ladder)</h3>
      <div class="part-card" style="flex-direction:column;align-items:stretch">
        <div class="part-title">Your Code: <code style="color:#fbbf24">${r.code}</code> (${r.verified_active} verified / ${r.total_invited} invited)</div>
        <div class="part-sub">Friends verify automatically once they clear 3 Story Parts.</div>
        <div class="row" style="margin-top:6px">
          <input id="bind-ref-in" placeholder="Friend's ROGUE-XXXXX" style="width:170px;margin:0" />
          <button class="btn sm amber" id="btn-bind-ref">Link (+200 🪙)</button>
        </div>
      </div>
      ${(cat.referral_tiers || []).map(t => {
        const claimed = (r.claimed_tiers || []).includes(t.tier);
        return `
          <div class="part-card ${claimed?'done':''}">
            <div><div class="part-title">Tier ${t.tier} (${t.friends_required} Friends)</div><div class="part-sub">${t.label}</div></div>
            <button class="btn sm ${claimed?'secondary':'emerald'}" data-reftier="${t.tier}" ${claimed?'disabled':''}>${claimed?'Claimed':'Claim'}</button>
          </div>
        `;
      }).join('')}

      <h3>🏆 Global Runners & Top Cities</h3>
      ${(lb.cities || []).slice(0, 4).map((c, idx) => `
        <div class="part-card"><div class="part-title">#${idx+1} ${c.home_city}</div><div class="part-sub">Avg ${c.avg_rep} Rep • ${c.active_runners} Runners</div></div>
      `).join('')}
      ${(lb.players || []).slice(0, 5).map((pl, idx) => `
        <div class="part-card"><div class="part-title">#${idx+1} ${pl.runner_name} (${pl.home_city})</div><div class="part-sub">🏆 ${pl.rep_points} Rep</div></div>
      `).join('')}
    `;
    panel.querySelectorAll('[data-city]').forEach(c => c.onclick = async () => {
      await window.RRAdapter.updateProfile({ home_city: c.dataset.city }); toast('Hub: ' + c.dataset.city); renderTab();
    });
    panel.querySelector('#btn-create-squad').onclick = async () => {
      const code = await window.RRAdapter.createSquadCode(); state.squadCode = code; $('squad-input').value = code; connectSquad(code, 'driver');
    };
    panel.querySelector('#btn-join-squad').onclick = () => {
      const code = ($('squad-input').value || '').trim().toUpperCase(); if (!code) return toast('Enter RR-XXXX'); state.squadCode = code; connectSquad(code, 'gunner');
    };
    panel.querySelector('#btn-bind-ref').onclick = async () => {
      try { const res = await window.RRAdapter.bindReferral($('bind-ref-in').value); toast(`Linked to ${res.linked_to}! +200 Coins!`); renderTab(); }
      catch (e) { toast(e.message); }
    };
    panel.querySelectorAll('[data-reftier]').forEach(b => b.onclick = async () => {
      try { await window.RRAdapter.claimReferralTier(parseInt(b.dataset.reftier, 10)); window.RRAudio.coin(); toast('Crew Milestone Claimed!'); renderTab(); }
      catch (e) { toast(e.message); }
    });
  }

  function connectSquad(code, role) {
    const p = window.RRAdapter.getProfile();
    if (window.RRAdapter.getMode() !== 'cloud') {
      $('squad-status').textContent = `Room ${code} ready (Local Demo). Run FastAPI backend for live 2-player WebSocket sync!`;
      return;
    }
    if (state.ws) state.ws.close();
    const url = `${window.RRAdapter.getWsBase()}/ws/squad/${encodeURIComponent(code)}?runner_name=${encodeURIComponent(p.user.runner_name)}&role=${role}`;
    const ws = new WebSocket(url);
    state.ws = ws;
    ws.onmessage = ev => {
      const msg = JSON.parse(ev.data);
      if (msg.type === 'squad_state') {
        const list = msg.members.map(m => `${m.runner_name} (${m.role.toUpperCase()})`).join(' + ');
        const el = $('squad-status');
        if (el) el.textContent = `Room ${code}: ${list} ${msg.ready ? '— LIVE!' : '— Waiting...'}`;
      } else if (msg.type === 'coop_ping') {
        showCallout(`🤝 ${msg.from_name}: ${msg.text}`);
      }
    };
  }

  function renderSyncTab(panel) {
    const p = window.RRAdapter.getProfile();
    const cfg = window.RRAdapter.getConfig();
    const isCloud = window.RRAdapter.getMode() === 'cloud';
    panel.innerHTML = `
      <h2>Game Account Widget & Cloud Backup</h2>
      <p>Status: <strong>${isCloud ? 'Connected to FastAPI Cloud' : 'Local Browser Demo'}</strong> • ID: <code>${p.user.user_id.slice(0,8)}...</code></p>
      <div class="part-card" style="flex-direction:column;align-items:stretch">
        <div class="part-title">Launch Switches (Zero Ads / Free-to-Play)</div>
        <div class="part-sub">Rewarded Ads: <strong>${cfg.ads_enabled ? 'ON' : 'OFF (Until 1,000+ DAU)'}</strong> • Web Shop (UPI/PayPal): <strong>${cfg.shop_enabled ? 'ON' : 'OFF'}</strong></div>
      </div>
      <h3>Login / Register (Browser & Future Play Store Widget)</h3>
      <input id="auth-name" placeholder="Runner Name" value="${p.user.runner_name}" />
      <input id="auth-email" placeholder="Email Address" type="email" />
      <input id="auth-pass" placeholder="Password (6+ chars)" type="password" />
      <div class="row" style="margin-bottom:10px">
        <button class="btn sm emerald" id="btn-reg" ${isCloud?'':'disabled'}>Register Cloud</button>
        <button class="btn sm sky" id="btn-login" ${isCloud?'':'disabled'}>Log In</button>
      </div>
      <h3>🛡️ Anti-Autoscript Visual Security Check</h3>
      <div class="row" style="margin-bottom:10px">
        <button class="btn sm sky" id="btn-test-captcha" ${isCloud?'':'disabled'}>🛡️ Launch Visual CAPTCHA Check</button>
        <span class="runner-meta">Risk Score: <strong>${p.user.risk_score || 0}</strong></span>
      </div>
      <h3>☁️ Telegram → Browser / Play Store Backup Code</h3>
      <div class="row" style="margin-bottom:8px">
        <button class="btn sm amber" id="btn-gen-tc">Generate Transfer Code</button>
        <span id="tc-display" style="font-weight:900;color:#fbbf24"></span>
      </div>
      <div class="row">
        <input id="tc-input" placeholder="XXXX-XXXX" style="width:140px;margin:0" />
        <button class="btn sm secondary" id="btn-redeem-tc" ${isCloud?'':'disabled'}>Restore 100%</button>
      </div>
    `;
    panel.querySelector('#btn-reg').onclick = async () => {
      try { await window.RRAdapter.registerEmail($('auth-email').value, $('auth-pass').value, $('auth-name').value, p.user.home_city); toast('Cloud account registered!'); renderTab(); }
      catch (e) { toast(e.message); }
    };
    panel.querySelector('#btn-login').onclick = async () => {
      try { await window.RRAdapter.loginEmail($('auth-email').value, $('auth-pass').value); toast('Logged in!'); renderTab(); }
      catch (e) { toast(e.message); }
    };
    const capBtn = panel.querySelector('#btn-test-captcha'); if (capBtn) capBtn.onclick = () => openCaptchaModal();
    panel.querySelector('#btn-gen-tc').onclick = async () => {
      const res = await window.RRAdapter.generateTransferCode(); $('tc-display').textContent = res.transfer_code; toast(res.note);
    };
    panel.querySelector('#btn-redeem-tc').onclick = async () => {
      try { await window.RRAdapter.redeemTransferCode($('tc-input').value, $('auth-email').value, $('auth-pass').value); toast('Progress restored 100%!'); renderTab(); }
      catch (e) { toast(e.message); }
    };
  }

  
  async function openCaptchaModal(onVerified) {
    try {
      const ch = await window.RRAdapter.getCaptchaChallenge();
      const modal = $('terminal-modal');
      const card = $('terminal-card');
      card.innerHTML = `
        <div class="row" style="justify-content:space-between">
          <span class="mode-tag web3d">🛡️ ANTI-BOT HUMAN CHECK</span>
          <button class="btn sm secondary" id="cap-close">✕</button>
        </div>
        <h2 style="margin-top:6px">Syndicate Security Plate</h2>
        <p>${ch.prompt}</p>
        <img class="captcha-img" src="${ch.image_data_uri}" alt="Security Plate" />
        <div class="grid-2" id="cap-opts">
          ${ch.options.map(opt => `<button class="btn sm sky" data-capopt="${opt}">${opt}</button>`).join('')}
        </div>
        <div class="row" style="margin-top:8px">
          <input id="cap-manual" placeholder="Or type 5-char code" style="flex:1;margin:0;text-transform:uppercase" />
          <button class="btn sm amber" id="cap-submit">Verify</button>
        </div>
      `;
      modal.classList.remove('hidden');
      card.querySelector('#cap-close').onclick = () => modal.classList.add('hidden');
      const submitGuess = async guess => {
        try {
          await window.RRAdapter.verifyCaptchaChallenge(ch.challenge_id, guess);
          window.RRAudio.coin();
          toast('✅ Human verified! Anti-bot lock cleared.');
          modal.classList.add('hidden');
          renderTab();
          if (onVerified) onVerified();
        } catch (e) { toast('❌ ' + e.message); }
      };
      card.querySelectorAll('[data-capopt]').forEach(b => b.onclick = () => submitGuess(b.dataset.capopt));
      card.querySelector('#cap-submit').onclick = () => submitGuess($('cap-manual').value);
    } catch (e) { toast(e.message); }
  }

  // ---------------- DAILY CHECK-IN MODAL ----------------
  function openDailyModal() {
    const p = window.RRAdapter.getProfile();
    const cat = window.RRAdapter.getCatalog();
    const modal = $('terminal-modal');
    const card = $('terminal-card');
    card.innerHTML = `
      <div class="row" style="justify-content:space-between">
        <h2 style="margin:0">🎁 7-Day Street Check-In Streak</h2>
        <button class="btn sm secondary" id="d-close">✕</button>
      </div>
      <p>Current Streak: <strong>Day ${p.user.login_streak || 0}</strong></p>
      ${(cat.daily_streak_rewards || []).map(d => `
        <div class="part-card ${d.day <= (p.user.login_streak || 0) ? 'done' : (d.day === (p.user.login_streak || 0) + 1 ? 'current' : '')}">
          <div class="part-title">Day ${d.day}</div>
          <div class="part-sub">${d.label}</div>
        </div>
      `).join('')}
      <button class="btn amber full" id="btn-claim-daily" style="margin-top:8px">Claim Today's Reward</button>
    `;
    modal.classList.remove('hidden');
    card.querySelector('#d-close').onclick = () => modal.classList.add('hidden');
    card.querySelector('#btn-claim-daily').onclick = async () => {
      try {
        const res = await window.RRAdapter.claimDaily();
        window.RRAudio.coin();
        toast(`Day ${res.day} Claimed: ${res.label}!`);
        modal.classList.add('hidden');
        renderTab();
      } catch (e) { toast(e.message); }
    };
  }

  // ---------------- LAUNCH STORY PART (HYBRID OR WEB_3D) ----------------
  function launchPart(stageId, partId) {
    const st = window.RRAdapter.getStage(stageId);
    const part = st && st.parts.find(p => p.part_id === partId);
    if (!part) return;
    window.RRAudio.click();
    if (part.play_mode === 'HYBRID') openHybridModal(stageId, part);
    else {
      const cfg = Object.assign({ web_mode: part.web_mode }, part.mission_config || {});
      launch3DMission(cfg, `S${stageId} P${part.part_id}: ${part.title}`, part.speaker, part.dialogue, stageId, part.part_id, null, part.flag_bonus);
    }
  }

  function openHybridModal(stageId, part) {
    const st = window.RRAdapter.getStage(stageId);
    const modal = $('terminal-modal');
    const card = $('terminal-card');
    card.innerHTML = `
      <div class="row" style="justify-content:space-between">
        <span class="mode-tag hybrid">🤖 BOT+WEB • STAGE ${stageId} PART ${part.part_id}/${st.total_parts}</span>
        <button class="btn sm secondary" id="t-close">✕</button>
      </div>
      <h2 style="margin-top:8px">${part.title}</h2>
      <div class="speaker-box">
        <div class="portrait">${portraitSvg(part.speaker)}</div>
        <div>
          <strong style="color:#fbbf24">${part.speaker}</strong>
          <p style="margin:4px 0 0">${part.dialogue}</p>
          ${part.hint ? `<div style="font-size:11px;color:#38bdf8;margin-top:4px">💡 ${part.hint}</div>` : ''}
        </div>
      </div>
      <div id="t-choices">${(part.choices || []).map(c => `<button class="choice-btn" data-cid="${c.id}">▶ ${c.label}</button>`).join('')}</div>
      <div id="t-result" class="hidden" style="margin-top:10px"></div>
    `;
    modal.classList.remove('hidden');
    card.querySelector('#t-close').onclick = () => modal.classList.add('hidden');
    card.querySelectorAll('[data-cid]').forEach(btn => btn.onclick = async () => {
      btn.disabled = true;
      const res = await window.RRAdapter.completePart(stageId, part.part_id, btn.dataset.cid, 100);
      window.RRAudio.coin();
      card.querySelector('#t-choices').classList.add('hidden');
      const rBox = card.querySelector('#t-result'); rBox.classList.remove('hidden');
      const nextId = part.part_id < st.total_parts ? part.part_id + 1 : null;
      rBox.innerHTML = `
        <div class="part-card done" style="flex-direction:column;align-items:stretch">
          <div class="part-title">✅ Stage ${stageId} Part ${part.part_id} Complete! (+${res.rep_gained || 100} Rep)</div>
          <p>${res.outcome}</p>
          <div style="font-weight:800;color:#fbbf24">Loot: ${fmtRewards(res.awarded)}</div>
        </div>
        <div class="row" style="margin-top:8px">
          ${nextId ? `<button class="btn amber full" id="btn-next-part">Continue → Part ${nextId}</button>` : (stageId === 1 ? `<button class="btn emerald full" id="btn-go-s2">🌪️ Start Stage 2: Monsoon Express!</button>` : '')}
          <button class="btn secondary full" id="btn-back-hub">Back to Garage</button>
        </div>
      `;
      if (nextId) rBox.querySelector('#btn-next-part').onclick = () => {
        modal.classList.add('hidden');
        state.act = st.parts.find(x => x.part_id === nextId).act;
        renderTab(); launchPart(stageId, nextId);
      };
      const goS2 = rBox.querySelector('#btn-go-s2');
      if (goS2) goS2.onclick = () => { modal.classList.add('hidden'); state.stageId = 2; state.act = 1; renderTab(); launchPart(2, 1); };
      rBox.querySelector('#btn-back-hub').onclick = () => { modal.classList.add('hidden'); renderTab(); };
      renderHeader();
    });
  }

  async function launch3DMission(cfg, title, speaker, dialogue, stageId, partId, opId, flagBonus) {
    let runToken = null;
    if (partId) {
      try { const rt = await window.RRAdapter.startRun(stageId, partId); runToken = rt.run_token; }
      catch (e) { if (String(e.message).includes('CAPTCHA_REQUIRED')) { openCaptchaModal(() => launch3DMission(cfg, title, speaker, dialogue, stageId, partId, opId, flagBonus)); return; } }
    }
    const p = window.RRAdapter.getProfile();
    const carSpec = getEquippedCarSpec();
    const wpSpec = getEquippedWeaponSpec();
    const mut = window.RRAdapter.getMutator();
    const jugaad = state.jugaadArmed;
    state.jugaadArmed = false;

    $('topbar').classList.add('hidden');
    $('hub-shell').classList.add('hidden');
    $('bottom-nav').classList.add('hidden');
    $('hud-3d').classList.remove('hidden');

    const isShoot = cfg.web_mode === 'sniper' || cfg.web_mode === 'gunner';
    $('race-controls').classList.toggle('hidden', isShoot);
    $('shoot-controls').classList.toggle('hidden', !isShoot);
    $('reticle').classList.toggle('hidden', !isShoot);
    $('reticle-label').classList.toggle('hidden', !isShoot);
    const mr = $('mini-radar'); if (mr) mr.classList.toggle('hidden', isShoot);

    let bonusNote = '';
    if (flagBonus && p.flags && p.flags[flagBonus.flag]) bonusNote += ` [✨ ${flagBonus.text}]`;
    if (jugaad) bonusNote += ` [🔧 KIRAN'S JUGAAD BOOST ACTIVE!]`;
    $('radio-banner').innerHTML = `<strong>${speaker}:</strong> ${dialogue}${bonusNote}`;

    const callbacks = {
      onCallout: msg => {
        showCallout(msg);
        if (state.ws && state.ws.readyState === 1) state.ws.send(JSON.stringify({ type: 'coop_ping', text: msg }));
      },
      onHud: data => {
        if (data.kind === 'race') {
          $('hud-left').innerHTML = `
            <div>${title} <span style="color:#94a3b8">Q${data.q}</span></div>
            <div>⚡ ${data.kmh} km/h • ⏱ ${data.timeLeft}s • Near-Miss: ${data.nearMisses}</div>
            <div class="bar-wrap"><div class="bar-fill prog" style="width:${data.pct}%"></div></div>
          `;
          $('hud-right').innerHTML = `
            <div>❤️ ${data.hpPct}% ${data.bossLead !== null ? `• Boss: ${data.bossLead >= 0 ? '+'+data.bossLead+'m' : data.bossLead+'m'}` : ''}</div>
            <div class="bar-wrap"><div class="bar-fill" style="width:${data.hpPct}%"></div></div>
            <div class="bar-wrap"><div class="bar-fill nitro" style="width:${data.nitroPct}%"></div></div>
          `;
        } else {
          $('hud-left').innerHTML = `
            <div>${title} <span style="color:#94a3b8">Q${data.q}</span></div>
            <div>🎯 Targets: ${data.kills}/${data.total} • ⏱ ${data.timeLeft}s</div>
          `;
          $('hud-right').innerHTML = `
            <div>❤️ ${data.hpPct}% • 🔫 ${data.ammo} (${data.weapon})</div>
            <div class="bar-wrap"><div class="bar-fill" style="width:${data.hpPct}%"></div></div>
          `;
        }
      },
      onEnd: async result => {
        exit3DHud();
        if (result.won) {
          state.lastFailCount = 0;
          window.RRAudio.coin();
          let res;
          try {
            if (partId) res = await window.RRAdapter.completePart(stageId, partId, null, result.score || 100, runToken, result.telemetry || null);
            
          } catch (e) {
            if (String(e.message).includes('CAPTCHA_REQUIRED')) { openCaptchaModal(() => toast('Verified! Replay or continue your mission.')); return; }
            toast(e.message); return;
          }
          else if (opId) res = await window.RRAdapter.completeOp(opId, result.score || 100);
          const st = stageId ? window.RRAdapter.getStage(stageId) : null;
          const nextId = (st && partId < st.total_parts) ? partId + 1 : null;
          showMissionResultModal(true, title, res ? fmtRewards(res.awarded) : '', stageId, nextId, opId, cfg, speaker, dialogue);
        } else {
          state.lastFailCount += 1;
          showMissionResultModal(false, title, result.reason || 'Mission failed!', stageId, partId, opId, cfg, speaker, dialogue);
        }
      },
    };

    if (isShoot) window.RREngine3D.startShoot(cfg, p.garage, wpSpec, p.flags || {}, mut, jugaad, callbacks);
    else window.RREngine3D.startRace(cfg, p.garage, carSpec, p.flags || {}, mut, jugaad, callbacks);
  }

  function exit3DHud() {
    $('hud-3d').classList.add('hidden');
    $('topbar').classList.remove('hidden');
    $('hub-shell').classList.remove('hidden');
    $('bottom-nav').classList.remove('hidden');
    window.RREngine3D.stopMission();
    renderTab();
  }

  function showMissionResultModal(won, title, sub, stageId, nextOrRetryPartId, opId, retryCfg, speaker, dialogue) {
    const modal = $('terminal-modal');
    const card = $('terminal-card');
    card.innerHTML = `
      <h2>${won ? '🏆 MISSION CLEARED!' : '💥 MISSION FAILED'}</h2>
      <p><strong>${title}</strong></p>
      <div class="part-card ${won ? 'done' : ''}">
        <div class="part-title">${won ? 'Loot Earned: ' + sub : sub}</div>
      </div>
      ${!won ? `<div class="part-card current" style="flex-direction:column;align-items:stretch">
        <div class="part-title">🔧 Kiran's Jugaad Plan B (100 🪙)</div>
        <div class="part-sub">Grants +30% Hull Armor & +10s Extra Time for your retry!</div>
        <button class="btn sm amber" id="m-jugaad" style="margin-top:6px">Retry with Jugaad Boost (100 🪙)</button>
      </div>` : ''}
      <div class="row" style="margin-top:10px">
        ${won && nextOrRetryPartId ? `<button class="btn amber full" id="m-next">Continue → Part ${nextOrRetryPartId}</button>` : ''}
        ${!won ? `<button class="btn full" id="m-retry">🔄 Free Retry</button>` : ''}
        <button class="btn secondary full" id="m-hub">Back to Garage</button>
      </div>
    `;
    modal.classList.remove('hidden');
    if (won && nextOrRetryPartId) card.querySelector('#m-next').onclick = () => {
      modal.classList.add('hidden');
      const st = window.RRAdapter.getStage(stageId);
      state.act = st.parts.find(x => x.part_id === nextOrRetryPartId).act;
      renderTab(); launchPart(stageId, nextOrRetryPartId);
    };
    const retryFn = () => {
      modal.classList.add('hidden');
      if (nextOrRetryPartId) launchPart(stageId, nextOrRetryPartId);
      else if (retryCfg) launch3DMission(retryCfg, title, speaker, dialogue, null, null, opId);
    };
    if (!won) {
      card.querySelector('#m-retry').onclick = retryFn;
      card.querySelector('#m-jugaad').onclick = async () => {
        try { await window.RRAdapter.buyJugaad(); state.jugaadArmed = true; toast('🔧 Jugaad Boost armed!'); retryFn(); }
        catch (e) { toast(e.message); }
      };
    }
    card.querySelector('#m-hub').onclick = () => { modal.classList.add('hidden'); renderTab(); };
  }

  // Controls
  function bindHold(el, key) {
    const on = e => { e.preventDefault(); el.classList.add('active'); window.RREngine3D.setKey(key, true); if (key==='nitro') window.RRAudio.nitro(); if (key==='drift') window.RRAudio.drift(); };
    const off = e => { e.preventDefault(); el.classList.remove('active'); window.RREngine3D.setKey(key, false); };
    el.addEventListener('pointerdown', on); el.addEventListener('pointerup', off); el.addEventListener('pointercancel', off); el.addEventListener('pointerleave', off);
  }
  bindHold($('btn-left'), 'left'); bindHold($('btn-right'), 'right');
  bindHold($('btn-drift'), 'drift'); bindHold($('btn-nitro'), 'nitro');

  $('btn-fire').addEventListener('pointerdown', e => { e.preventDefault(); window.RREngine3D.fireShot(); });
  $('btn-scope').addEventListener('pointerdown', e => { e.preventDefault(); window.RREngine3D.toggleScope(); });
  $('btn-reload').addEventListener('pointerdown', e => { e.preventDefault(); window.RREngine3D.reloadWeapon(); });
  $('btn-pause').onclick = () => window.RREngine3D.setPaused(true);
  $('btn-resume').onclick = () => window.RREngine3D.setPaused(false);
  $('btn-abort').onclick = () => exit3DHud();
  $('mute-pill').onclick = () => { window.RRAudio.toggleMute(); renderHeader(); };

  document.querySelectorAll('.nav-btn').forEach(b => b.onclick = () => {
    document.querySelectorAll('.nav-btn').forEach(x => x.classList.remove('active'));
    b.classList.add('active'); state.tab = b.dataset.tab; renderTab();
  });
  $('sync-pill').onclick = () => {
    state.tab = 'sync';
    document.querySelectorAll('.nav-btn').forEach(x => x.classList.toggle('active', x.dataset.tab === 'sync'));
    renderTab();
  };

  // Boot
  const boot = await window.RRAdapter.init();
  const carSpec = getEquippedCarSpec();
  window.RREngine3D.enterGarage(boot.profile.user.car_color || '#e11d48', carSpec.model_type);
  state.stageId = boot.targetStage || (getDoneSet(1).size >= 60 ? 2 : 1);
  const nextP = getNextPartId(state.stageId);
  const stObj = window.RRAdapter.getStage(state.stageId);
  if (stObj) {
    const pObj = stObj.parts.find(x => x.part_id === nextP);
    if (pObj) state.act = pObj.act;
  }
  if (boot.squadFromUrl) { state.squadCode = boot.squadFromUrl; state.tab = 'world'; }
  renderTab();

  if (boot.targetPart) {
    toast(`Synced from Telegram Bot → Stage ${state.stageId} Part ${boot.targetPart}!`);
    setTimeout(() => launchPart(state.stageId, boot.targetPart), 450);
  }
})();
