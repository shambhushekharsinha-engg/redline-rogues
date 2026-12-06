(async () => {
  const $ = id => document.getElementById(id);
  function detectGfx() {
    try {
      const ua = navigator.userAgent || '';
      const mobile = /Android|iPhone|iPad|iPod|Mobile/i.test(ua) || (navigator.maxTouchPoints > 1 && innerWidth < 900);
      const mem = navigator.deviceMemory || 4, cores = navigator.hardwareConcurrency || 4;
      if (mobile && (mem <= 3 || cores <= 4)) return 'med';
      if (mobile) return 'high';
    } catch {}
    return 'ultra';
  }
  const state = {
    tab: 'story', arcId: 1, chapterId: 1, stageId: 1, act: 1, difficulty: 'standard', garageSub: 'tune', aimSens: 1.0, invertY: false, worldWs: null, globalRifts: 0,
    sandboxUnlock: false, ws: null, squadCode: null,
    jugaadArmed: false, lastFailCount: 0,
    gfxPreset: detectGfx(), freeWeatherIdx: 0, liveTicket: null,
  };

  const WEATHERS = ['sunset', 'neon_night', 'monsoon'];
  const GFX_ORDER = ['ultra', 'high', 'med'];
  const ICONS = { coins: '🪙', scrap: '⚙️', nitro_cores: '⚡', cipher_keys: '🔑', syndicate_chips: '♦️', blueprints: '📜' };
  const PORTRAIT_COLORS = {
    Kiran: ['#f59e0b', '#78350f', '🔧'], Zoya: ['#38bdf8', '#0c4a6e', '💻'],
    'Rocky Gold': ['#fbbf24', '#713f12', '👑'], 'Inspector Dholak': ['#3b82f6', '#1e3a8a', '🚔'],
    Viper: ['#ef4444', '#7f1d1d', '🐍'], 'Cyclone Rao': ['#0ea5e9', '#0c4a6e', '🌪️'],
    'Kuro Phantom': ['#a855f7', '#3b0764', '👾'], 'Iron Baron': ['#ea580c', '#431407', '⚙️'],
    'The Director': ['#f43f5e', '#4c0519', '🕶️'],
  };

  function portraitSvg(name) {
    const [fg, bg, em] = PORTRAIT_COLORS[name] || ['#e11d48', '#4c0519', '🏎️'];
    return `<svg viewBox="0 0 64 64" width="56" height="56"><rect width="64" height="64" rx="10" fill="${bg}"/><circle cx="32" cy="26" r="14" fill="${fg}" opacity="0.25"/><text x="32" y="40" text-anchor="middle" font-size="28">${em}</text></svg>`;
  }

  function toast(msg) {
    const el = $('toast'); el.textContent = msg; el.classList.remove('hidden');
    clearTimeout(toast._t); toast._t = setTimeout(() => el.classList.add('hidden'), 3000);
  }

  function showCallout(msg) {
    const el = $('hud-callout');
    if (!el) return;
    el.textContent = msg; el.classList.remove('hidden');
    clearTimeout(showCallout._t);
    showCallout._t = setTimeout(() => el.classList.add('hidden'), 1550);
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
    return (cat && cat.weapons.find(w => w.weapon_id === p.user.equipped_weapon)) || { weapon_id: 'ghost_pistol', name: 'Kestrel-9', stats: { damage: 1, mag_size: 6, reload_ms: 850, scope_fov: 25, aim_assist_px: 32 } };
  }

  function renderHeader() {
    const p = window.RRAdapter.getProfile();
    if (!p) return;
    const u = p.user;
    $('runner-label').innerHTML = `<strong>${u.runner_name}</strong> • ${u.home_city} • 🏆 ${u.rep_points} Rep`;
    $('sync-pill').textContent = window.RRAdapter.getMode() === 'cloud' ? '☁️ CLOUD' : '💾 LOCAL';
    $('gfx-pill').textContent = `✨ ${state.gfxPreset.toUpperCase()}`;
    $('mute-pill').textContent = window.RRAudio.isMuted() ? '🔇' : '🔊';
    const mp = $('music-pill'); if (mp && window.RRAudio.isMusicOn) mp.textContent = window.RRAudio.isMusicOn() ? '🎵' : '🔕';
    const bp = $('browser-pill'); if (bp && window.RRAdapter.isTelegramMiniApp) bp.classList.toggle('hidden', !window.RRAdapter.isTelegramMiniApp());
    $('pouch-bar').innerHTML = [
      ['coins', u.coins], ['scrap', u.scrap], ['nitro_cores', u.nitro_cores],
      ['cipher_keys', u.cipher_keys], ['syndicate_chips', u.syndicate_chips], ['blueprints', u.blueprints],
    ].map(([k, v]) => `<span class="pouch-item">${ICONS[k]} ${v}</span>`).join('');
  }

  function getDoneSet(stageId, chapterId = state.chapterId) {
    const p = window.RRAdapter.getProfile();
    return new Set((p.completed_parts || []).filter(x => (x.chapter_id || 1) === chapterId && (x.stage_id || 1) === stageId).map(x => x.part_id));
  }

  function getNextPartId(stageId, chapterId = state.chapterId) {
    const st = window.RRAdapter.getStage(stageId, chapterId);
    const total = st ? st.total_parts : 20;
    const done = getDoneSet(stageId, chapterId);
    for (let i = 1; i <= total; i++) if (!done.has(i)) return i;
    return total;
  }

  // ---------------- TAB RENDERERS ----------------
  async function renderTab() {
    renderHeader();
    const panel = $('main-panel');
    panel.classList.toggle('compact', state.tab === 'garage' && state.garageSub === 'tune');
    if (state.tab === 'story') renderStoryTab(panel);
    else if (state.tab === 'freeroam') renderFreeRoamHub(panel);
    else if (state.tab === 'garage') renderGarageTab(panel);
    else if (state.tab === 'world') await renderWorldTab(panel);
    else if (state.tab === 'sync') renderSyncTab(panel);
  }

  function renderStoryTab(panel) {
    const saga = window.RRAdapter.getSaga();
    const p = window.RRAdapter.getProfile();
    const g = p.garage || {};
    const gPower = (g.engine_lv||1) + (g.nitro_lv||1) + (g.armor_lv||1) + (g.tires_lv||1) + (g.scope_lv||1);
    const chList = (saga && saga.chapters) || [{ chapter_id: 1, arc_id: 1, title: 'Harbor Bay Syndicate', realm: 'Coastal Neon Metro', boss: 'The Director', min_garage_power: 5, min_rep: 0, signature_mechanic: 'time_attack' }];
    const curCh = chList.find(c => c.chapter_id === state.chapterId) || chList[0];
    state.arcId = curCh.arc_id || Math.ceil(state.chapterId / 10);
    const arcChapters = chList.filter(c => (c.arc_id || Math.ceil(c.chapter_id / 10)) === state.arcId);
    const st = window.RRAdapter.getStage(state.stageId, state.chapterId);
    const mut = window.RRAdapter.getMutator();
    if (!st) {
      panel.innerHTML = '<p>Loading Chapter ' + state.chapterId + ' Realm...</p>';
      window.RRAdapter.loadChapter(state.chapterId).then(() => renderTab());
      return;
    }
    const done = getDoneSet(state.stageId, state.chapterId);
    const nextId = getNextPartId(state.stageId, state.chapterId);
    const actParts = st.parts.filter(p => p.act === state.act);
    const maxAct = state.chapterId === 1 ? 6 : 5;
    const chUnlocked = state.chapterId === 1 || gPower >= (curCh.min_garage_power || 5) || (p.user.rep_points || 0) >= (curCh.min_rep || 0);
    const hazLabel = (curCh.signature_mechanic || 'standard').replace(/_/g, ' ').toUpperCase();

    let html = `
      <div class="act-tabs" style="margin-bottom:4px">
        ${[1, 2, 3, 4, 5].map(aid => `<button class="act-tab ${state.arcId===aid?'active':''}" data-arc="${aid}">Arc ${aid} (Ch.${(aid-1)*10+1}–${aid*10})</button>`).join('')}
      </div>
      <div class="act-tabs" style="margin-bottom:5px">
        ${arcChapters.map(c => {
          const ok = c.chapter_id === 1 || gPower >= (c.min_garage_power || 5) || (p.user.rep_points || 0) >= (c.min_rep || 0);
          return `<button class="act-tab ${state.chapterId===c.chapter_id?'active':''}" data-chapter="${c.chapter_id}">${ok ? '' : '🔒 '}Ch.${c.chapter_id}: ${c.title.split(' ')[0]}</button>`;
        }).join('')}
      </div>
      <div class="row" style="justify-content:space-between;margin-bottom:6px">
        <div class="act-tabs" style="margin:0;padding:0;flex:1">
          ${Array.from({length: curCh.stages || (state.chapterId === 1 ? 5 : 8)}, (_, i) => i + 1).map(sid => {
            const sObj = window.RRAdapter.getStage(sid, state.chapterId);
            const tot = sObj ? sObj.total_parts : (state.chapterId === 1 ? 60 : 25);
            return `<button class="act-tab ${state.stageId===sid?'active':''}" data-stage="${sid}">S${sid} (${getDoneSet(sid, state.chapterId).size}/${tot})</button>`;
          }).join('')}
        </div>
        <button class="btn sm secondary" id="btn-sandbox">${state.sandboxUnlock ? '🔓 All' : '🔒 Order'}</button>
      </div>
      <div class="mutator-bar">⚡ <strong>Ch.${curCh.chapter_id}: ${curCh.title}</strong> (${curCh.realm}) • Hazard: <strong>${hazLabel}</strong> • Boss: <strong>${curCh.boss}</strong>${chUnlocked ? '' : ` • 🔒 Req: Power ${curCh.min_garage_power} (have ${gPower}) or ${curCh.min_rep} Rep`}</div>
      <div class="row" style="justify-content:space-between;margin:6px 0;gap:5px">
        <div class="row" style="gap:4px">
          ${[['standard','⭐ Standard'],['blacklist','🔥 Blacklist 1.5x'],['sovereign','👑 Sovereign 2.25x']].map(([did, lbl]) => `<button class="diff-pill ${state.difficulty===did?'active '+did:''}" data-diff="${did}">${lbl}</button>`).join('')}
        </div>
        <div class="row" style="gap:5px">
          <button class="btn sm sky" id="btn-dailyops-open">📋 Daily Ops</button>
          <button class="btn sm sky" id="btn-season-open">🏆 104W</button>
          <button class="btn sm amber" id="btn-daily-open">🎁 Streak</button>
        </div>
      </div>
      <div class="runner-meta" style="margin-bottom:5px"><strong>${st.stage_title}</strong>${curCh.faction ? ` • Faction: <strong>${curCh.faction}</strong>` : ''} • ${mut.name}</div>
      <div class="act-tabs">
        ${Array.from({length: maxAct}, (_, idx) => idx + 1).map(a => `<button class="act-tab ${state.act===a?'active':''}" data-act="${a}">Act ${a}</button>`).join('')}
      </div>
    `;

    actParts.forEach(part => {
      const isDone = done.has(part.part_id);
      const isCur = part.part_id === nextId;
      const unlocked = state.sandboxUnlock || part.part_id <= nextId;
      const cls = isDone ? 'done' : (isCur ? 'current' : (unlocked ? '' : 'locked'));
      const tag = part.play_mode === 'HYBRID'
        ? `<span class="mode-tag hybrid">🤖 BOT+WEB</span>`
        : `<span class="mode-tag web3d">🔥 3D ${part.web_mode.toUpperCase()}</span>`;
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
    panel.querySelector('#btn-season-open').onclick = () => openSeasonPassModal();
    panel.querySelectorAll('[data-arc]').forEach(b => b.onclick = async () => { state.arcId = parseInt(b.dataset.arc, 10); state.chapterId = (state.arcId - 1) * 10 + 1; state.stageId = 1; state.act = 1; await window.RRAdapter.loadChapter(state.chapterId); renderTab(); });
    panel.querySelectorAll('[data-chapter]').forEach(b => b.onclick = async () => { state.chapterId = parseInt(b.dataset.chapter, 10); state.stageId = 1; state.act = 1; await window.RRAdapter.loadChapter(state.chapterId); renderTab(); });
    const dopsBtn = panel.querySelector('#btn-dailyops-open'); if (dopsBtn) dopsBtn.onclick = () => openDailyOpsModal();
    panel.querySelectorAll('[data-diff]').forEach(b => b.onclick = () => { state.difficulty = b.dataset.diff; renderTab(); });
    panel.querySelectorAll('[data-stage]').forEach(b => b.onclick = () => { state.stageId = parseInt(b.dataset.stage, 10); state.act = 1; renderTab(); });
    panel.querySelectorAll('[data-act]').forEach(b => b.onclick = () => { state.act = parseInt(b.dataset.act, 10); renderTab(); });
    panel.querySelectorAll('[data-launch]').forEach(b => b.onclick = () => launchPart(state.stageId, parseInt(b.dataset.launch, 10), state.chapterId));
  }

  function renderFreeRoamHub(panel) {
    const city = window.RRAdapter.getOpenCity();
    const ops = window.RRAdapter.getOps() || [];
    const p = window.RRAdapter.getProfile();
    const disc = new Set(p.discoveries || []);
    const foundCount = (city ? city.stashes : []).filter(s => disc.has(s.id)).length;
    const totalStashes = city ? city.stashes.length : 12;

    panel.innerHTML = `
      <div class="row" style="justify-content:space-between;margin-bottom:6px">
        <div>
          <h2 style="margin:0">🏙️ ${city ? city.city_name : 'Harbor Bay Metro'} (GTA Free-Roam)</h2>
          <div class="runner-meta">360° Drivable + On-Foot Exploration • Stashes Looted: <strong>${foundCount}/${totalStashes}</strong></div>
        </div>
        <button class="btn emerald" id="btn-enter-city">🚗 Enter Open City</button>
      </div>
      <div class="act-tabs" style="margin-bottom:8px">
        ${(city ? city.weather_presets : []).map((w, idx) => `
          <button class="act-tab ${state.freeWeatherIdx===idx?'active':''}" data-widx="${idx}">${w.label}</button>
        `).join('')}
      </div>
      <div class="part-card done" style="margin-bottom:8px">
        <div>
          <div class="part-title">🏰 Aether-Harbor Turf Control: <strong>${(p.captured_districts || []).length}/8 Districts</strong></div>
          <div class="part-sub">Capture districts by sealing 🌀 Aether Rifts or clearing Grand Heists for daily passive Loot!</div>
        </div>
        <button class="btn sm emerald" id="btn-turf-tribute">Collect Tribute</button>
      </div>
      <h3>🎯 10 Grand Adventure Heists (Open-City Drive → Tactical Breach → High-Heat Escape!)</h3>
      ${(window.RRAdapter.getHeists() || []).map(h => {
        const clr = (p.heist_clears || []).some(c => c.heist_id === h.heist_id);
        return `
          <div class="part-card ${clr ? 'done' : 'current'}" style="align-items:flex-start">
            <div>
              <div class="part-title">${clr ? '✅ ' : '🔥 '}${h.name}</div>
              <div class="part-sub"><span class="mode-tag web3d">${h.difficulty}</span> ~${h.est_minutes}m • ${h.guards_count} Guards • ${h.terminals.length} Relays • ${'★'.repeat(h.escape_stars)} Escape</div>
              <div class="part-sub">${fmtRewards(h.rewards)}</div>
            </div>
            <button class="btn sm amber" data-heist="${h.heist_id}">${clr ? 'Replay' : 'Start'}</button>
          </div>
        `;
      }).join('')}
      <h3>8 Explorable Districts (Tap to Spawn Directly!)</h3>
      <div class="grid-2" style="margin-bottom:10px">
        ${(city ? city.districts : []).map(d => `
          <div class="part-card" style="flex-direction:column;align-items:stretch;gap:4px;border-left:3px solid ${d.color}">
            <div class="part-title">${d.name}</div>
            <div class="part-sub">${d.desc}</div>
            <button class="btn sm secondary" data-spawn="${d.id}">Spawn Here</button>
          </div>
        `).join('')}
      </div>
      <h3>♾️ Endless Mastery Modes (Unlimited 1–2 Year Grind & Leaderboards)</h3>
      <div class="grid-2" style="margin-bottom:10px">
        <div class="part-card current" style="flex-direction:column;align-items:stretch;gap:5px">
          <div class="part-title">🛣️ Endless Redline Highway</div>
          <div class="part-sub">Best: <strong>${(p.endless_best && p.endless_best.endless_race) || 0}m</strong> • Heat 1→10 • +14s every 1.2km</div>
          <button class="btn sm amber" id="btn-endless-race">⚡ Launch Highway</button>
        </div>
        <div class="part-card current" style="flex-direction:column;align-items:stretch;gap:5px">
          <div class="part-title">🎯 Endless Tactical Siege</div>
          <div class="part-sub">Best: <strong>${(p.endless_best && p.endless_best.endless_siege) || 0} Waves</strong> • Infinite Juggernaut Waves</div>
          <button class="btn sm sky" id="btn-endless-siege">🔥 Launch Siege</button>
        </div>
      </div>
      <h3>🔥 Hardcore Repeatable Syndicate Ops</h3>
      ${ops.map(op => `
        <div class="part-card">
          <div>
            <div class="part-title">${op.title}</div>
            <div class="part-sub"><span class="mode-tag web3d">${op.web_mode.toUpperCase()}</span> ${fmtRewards(op.rewards)}</div>
          </div>
          <button class="btn sm" data-op="${op.op_id}">Launch</button>
        </div>
      `).join('')}
    `;
    panel.querySelector('#btn-enter-city').onclick = () => launchFreeRoam(null);
    const erBtn = panel.querySelector('#btn-endless-race'); if (erBtn) erBtn.onclick = () => launchEndlessMode('endless_race');
    const esBtn = panel.querySelector('#btn-endless-siege'); if (esBtn) esBtn.onclick = () => launchEndlessMode('endless_siege');
    const ttBtn = panel.querySelector('#btn-turf-tribute'); if (ttBtn) ttBtn.onclick = async () => { try { const r = await window.RRAdapter.claimTurfTribute(); window.RRAudio.coin(); toast(`🏰 Tribute from ${r.districts_paid} District(s): ${fmtRewards(r.awarded)}!`); renderTab(); } catch (e) { toast(e.message); } };
    panel.querySelectorAll('[data-widx]').forEach(b => b.onclick = () => { state.freeWeatherIdx = parseInt(b.dataset.widx, 10); renderTab(); });
    panel.querySelectorAll('[data-heist]').forEach(b => b.onclick = () => launchAdventureHeist(b.dataset.heist));
    panel.querySelectorAll('[data-spawn]').forEach(b => b.onclick = () => launchFreeRoam(b.dataset.spawn));
    panel.querySelectorAll('[data-op]').forEach(b => b.onclick = () => {
      const op = ops.find(o => o.op_id === b.dataset.op);
      if (op) launch3DMission(op, op.title, 'Kiran', `Hardcore Syndicate Op: ${op.title}. Earn rare items!`, null, null, op.op_id);
    });
  }

  function renderGarageTab(panel) {
    const p = window.RRAdapter.getProfile();
    const g = p.garage;
    const cat = window.RRAdapter.getCatalog();
    const subNav = `
      <div class="act-tabs">
        <button class="act-tab ${state.garageSub==='tune'?'active':''}" data-gsub="tune">🔧 Tune & Crates</button>
        <button class="act-tab ${state.garageSub==='cars'?'active':''}" data-gsub="cars">🏎️ 3D Cars (20)</button>
        <button class="act-tab ${state.garageSub==='weapons'?'active':''}" data-gsub="weapons">🔫 Armory (15)</button>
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
              <div class="part-sub">${lv<=10 ? (200*lv*lv) : (20000+(lv-10)*4200)} 🪙 + ${lv<=10 ? (lv>=2?lv:1) : (10+Math.floor((lv-10)/2))} ${ICONS[rare]}</div>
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
        toast('Clearcoat paint sprayed!');
      });
      panel.querySelectorAll('[data-upg]').forEach(b => b.onclick = async () => {
        try { const res = await window.RRAdapter.upgradeStat(b.dataset.upg); window.RRAudio.coin(); toast(`${b.dataset.upg.toUpperCase()} Lv.${res.new_level}!`); renderTab(); }
        catch (e) { toast(e.message); }
      });
      panel.querySelector('#btn-crate').onclick = async () => {
        try { const res = await window.RRAdapter.openCrate(); window.RRAudio.coin(); toast(`📦 (${res.odds_pct}%): ${res.reward_label}!`); renderTab(); }
        catch (e) { toast(e.message); }
      };
    } else if (state.garageSub === 'cars') {
      const owned = g.unlocked_cars || ['kestrel_gt'];
      panel.innerHTML = subNav + (cat.vehicles || []).map(v => {
        const isOwned = owned.includes(v.car_id), isEq = p.user.equipped_car === v.car_id;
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
        const isOwned = ownedW.includes(w.weapon_id), isEq = p.user.equipped_weapon === w.weapon_id;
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
        try { await window.RRAdapter.weaponAction(b.dataset.wp, b.dataset.act); window.RRAudio.reload(); toast('Weapon equipped!'); renderTab(); }
        catch (e) { toast(e.message); }
      });
    }
    panel.querySelectorAll('[data-gsub]').forEach(b => b.onclick = () => { state.garageSub = b.dataset.gsub; renderTab(); });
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
    const url = `${window.RRAdapter.getWsBase()}/ws/squad/${encodeURIComponent(code)}?runner_name=${encodeURIComponent(p.user.runner_name)}&role=${role}&token=${encodeURIComponent(window.RRAdapter.getToken() || '')}`;
    const ws = new WebSocket(url);
    state.ws = ws;
    ws.onmessage = ev => {
      const msg = JSON.parse(ev.data);
      if (msg.type === 'squad_state') {
        const list = msg.members.map(m => `${m.runner_name} (${m.role.toUpperCase()})`).join(' + ');
        const el = $('squad-status');
        if (el) el.textContent = `Room ${code}: ${list} ${msg.ready ? '— LIVE!' : '— Waiting...'}`;
      } else if (msg.type === 'coop_ping') showCallout(`🤝 ${msg.from_name}: ${msg.text}`);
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
      <h3>🌐 Dual-Platform Experience (Telegram Mini App + Full Web Browser)</h3>
      <div class="part-card current" style="flex-direction:column;align-items:stretch;gap:6px;margin-bottom:10px">
        <div class="part-title">Enjoy Fullscreen 3D in Chrome / Safari / PC Browser</div>
        <div class="part-sub">Your progress, coins, 50 chapters, and garage sync 100% live between Telegram Bot, Telegram Mini App, and your Full Web Browser.</div>
        <button class="btn sm emerald" id="btn-open-full-browser">🌐 Open Complete 3D Game in Full Browser</button>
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
    const obBtn = panel.querySelector('#btn-open-full-browser'); if (obBtn) obBtn.onclick = () => { window.RRAdapter.openInFullBrowser(state.chapterId, state.stageId, getNextPartId(state.stageId, state.chapterId)); toast('Opening complete 3D Web App in Browser...'); };
    panel.querySelector('#btn-gen-tc').onclick = async () => {
      const res = await window.RRAdapter.generateTransferCode(); $('tc-display').textContent = res.transfer_code; toast(res.note);
    };
    panel.querySelector('#btn-redeem-tc').onclick = async () => {
      try { await window.RRAdapter.redeemTransferCode($('tc-input').value, $('auth-email').value, $('auth-pass').value); toast('Progress restored 100%!'); renderTab(); }
      catch (e) { toast(e.message); }
    };
  }

  // ---------------- MODALS: CAPTCHA, DAILY, GPS WARP ----------------
  async function openCaptchaModal(onVerified) {
    try {
      const ch = await window.RRAdapter.getCaptchaChallenge();
      const modal = $('terminal-modal'); const card = $('terminal-card');
      card.innerHTML = `
        <div class="row" style="justify-content:space-between">
          <span class="mode-tag web3d">🛡️ ANTI-BOT HUMAN CHECK</span>
          <button class="btn sm secondary" id="cap-close">✕</button>
        </div>
        <h2 style="margin-top:6px">Syndicate Security Plate</h2>
        <p>${ch.prompt}</p>
        <img class="captcha-img" src="${ch.image_data_uri}" alt="Security Plate" />
        <div class="grid-2">${ch.options.map(opt => `<button class="btn sm sky" data-capopt="${opt}">${opt}</button>`).join('')}</div>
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
          window.RRAudio.coin(); toast('✅ Human verified! Anti-bot lock cleared.');
          modal.classList.add('hidden'); renderTab();
          if (onVerified) onVerified();
        } catch (e) { toast('❌ ' + e.message); }
      };
      card.querySelectorAll('[data-capopt]').forEach(b => b.onclick = () => submitGuess(b.dataset.capopt));
      card.querySelector('#cap-submit').onclick = () => submitGuess($('cap-manual').value);
    } catch (e) { toast(e.message); }
  }

  
  function openSeasonPassModal() {
    const p = window.RRAdapter.getProfile();
    const cat = window.RRAdapter.getCatalog();
    const pass = (cat && cat.season_pass_52w) || [];
    const claimed = new Set(p.season_claims || []);
    const rep = p.user.rep_points || 0;
    const modal = $('terminal-modal'); const card = $('terminal-card');
    card.innerHTML = `
      <div class="row" style="justify-content:space-between">
        <h2 style="margin:0">🏆 104-Week 2-Year Free Mastery Pass</h2>
        <button class="btn sm secondary" id="sp-close">✕</button>
      </div>
      <p>Your Rep: <strong>🏆 ${rep}</strong> • Unlocked Weeks: <strong>${pass.filter(w => rep >= w.rep_required).length}/${pass.length}</strong> (100% Free Mastery Ladder)</p>
      <div style="max-height:55dvh;overflow-y:auto">
        ${pass.map(w => {
          const isClaimed = claimed.has(w.week);
          const canClaim = !isClaimed && rep >= w.rep_required;
          return `
            <div class="part-card ${isClaimed ? 'done' : (canClaim ? 'current' : '')}">
              <div>
                <div class="part-title">Week ${w.week}: ${w.title}</div>
                <div class="part-sub">Req: 🏆 ${w.rep_required} Rep • ${fmtRewards(w.rewards)}</div>
              </div>
              <button class="btn sm ${isClaimed ? 'secondary' : (canClaim ? 'amber' : 'secondary')}" data-spwk="${w.week}" ${canClaim ? '' : 'disabled'}>
                ${isClaimed ? 'Claimed' : (canClaim ? 'Claim' : 'Locked')}
              </button>
            </div>
          `;
        }).join('')}
      </div>
    `;
    modal.classList.remove('hidden');
    card.querySelector('#sp-close').onclick = () => modal.classList.add('hidden');
    card.querySelectorAll('[data-spwk]').forEach(b => b.onclick = async () => {
      try {
        const res = await window.RRAdapter.claimSeasonWeek(parseInt(b.dataset.spwk, 10));
        window.RRAudio.coin();
        toast(`🏆 Week ${res.week} (${res.title}) Claimed: ${fmtRewards(res.awarded)}!`);
        openSeasonPassModal(); renderHeader();
      } catch (e) { toast(e.message); }
    });
  }

  function connectLiveWorldTicker() {
    if (window.RRAdapter.getMode() !== 'cloud') return;
    try {
      const ws = new WebSocket(`${window.RRAdapter.getWsBase()}/ws/world`);
      state.worldWs = ws;
      ws.onmessage = ev => {
        const msg = JSON.parse(ev.data);
        if (msg.type === 'world_broadcast' && msg.text) {
          showCallout(msg.text);
          toast(msg.text);
        }
      };
    } catch {}
  }


  async function openDailyOpsModal() {
    const modal = $('terminal-modal'); const card = $('terminal-card');
    card.innerHTML = '<p>Loading Daily Operations...</p>';
    modal.classList.remove('hidden');
    if (window.RRAdapter.setTgBackHandler) window.RRAdapter.setTgBackHandler(() => { modal.classList.add('hidden'); window.RRAdapter.setTgBackHandler(null); });
    try {
      const data = await window.RRAdapter.getDailyOps();
      card.innerHTML = `
        <div class="row" style="justify-content:space-between">
          <h2 style="margin:0">📋 Daily Operations (${data.date})</h2>
          <button class="btn sm secondary" id="do-close">✕</button>
        </div>
        <p>Complete rotating daily goals for bonus Coins, Blueprints, Chips & +200 Rep each!</p>
        ${(data.operations || []).map(op => `
          <div class="part-card ${op.claimed ? 'done' : (op.ready ? 'current' : '')}">
            <div>
              <div class="part-title">${op.claimed ? '✅ ' : ''}${op.title} (${op.progress}/${op.target})</div>
              <div class="part-sub">${op.desc}</div>
              <div class="part-sub" style="color:#fbbf24">${fmtRewards(op.rewards)}</div>
            </div>
            <button class="btn sm ${op.ready ? 'amber' : 'secondary'}" data-claimop="${op.op_key}" ${op.ready ? '' : 'disabled'}>
              ${op.claimed ? 'Done' : (op.ready ? 'Claim' : 'In Prog')}
            </button>
          </div>
        `).join('')}
      `;
      card.querySelector('#do-close').onclick = () => { modal.classList.add('hidden'); if (window.RRAdapter.setTgBackHandler) window.RRAdapter.setTgBackHandler(null); };
      card.querySelectorAll('[data-claimop]').forEach(b => b.onclick = async () => {
        try {
          const res = await window.RRAdapter.claimDailyOp(b.dataset.claimop);
          window.RRAudio.coin();
          toast(`📋 Daily Op Claimed: ${fmtRewards(res.awarded)} (+200 Rep)!`);
          openDailyOpsModal(); renderHeader();
        } catch (e) { toast(e.message); }
      });
    } catch (e) { toast(e.message); modal.classList.add('hidden'); }
  }

  function openSettingsModal() {
    const modal = $('terminal-modal'); const card = $('terminal-card');
    modal.classList.remove('hidden');
    if (window.RRAdapter.setTgBackHandler) window.RRAdapter.setTgBackHandler(() => { modal.classList.add('hidden'); window.RRAdapter.setTgBackHandler(null); });
    card.innerHTML = `
      <div class="row" style="justify-content:space-between">
        <h2 style="margin:0">⚙️ Graphics, Audio & Controls</h2>
        <button class="btn sm secondary" id="set-close">✕</button>
      </div>
      <div class="part-card" style="margin-top:8px">
        <div class="part-title">3D Graphics Preset</div>
        <button class="btn sm sky" id="set-gfx">✨ ${state.gfxPreset.toUpperCase()}</button>
      </div>
      <div class="part-card">
        <div class="part-title">Dynamic Music / Sound FX</div>
        <div class="row">
          <button class="btn sm secondary" id="set-music">${window.RRAudio.isMusicOn && window.RRAudio.isMusicOn() ? '🎵 Music ON' : '🔕 Music OFF'}</button>
          <button class="btn sm secondary" id="set-mute">${window.RRAudio.isMuted() ? '🔇 SFX OFF' : '🔊 SFX ON'}</button>
        </div>
      </div>
      <div class="part-card" style="flex-direction:column;align-items:stretch">
        <div class="part-title">Aim Sensitivity: <span id="sens-val">${state.aimSens.toFixed(1)}x</span></div>
        <input type="range" id="set-sens" min="0.5" max="2.0" step="0.1" value="${state.aimSens}" />
        <label style="font-size:12px;display:flex;align-items:center;gap:6px"><input type="checkbox" id="set-inv" style="width:auto;margin:0" ${state.invertY ? 'checked' : ''} /> Invert Y-Axis Aim</label>
      </div>
      <div class="row" style="margin-top:8px">
        <button class="btn emerald full" id="set-browser">🌐 Open Complete 3D in Full Browser</button>
        <button class="btn secondary full" id="set-fs">⛶ Toggle Browser Fullscreen</button>
      </div>
    `;
    card.querySelector('#set-close').onclick = () => { modal.classList.add('hidden'); if (window.RRAdapter.setTgBackHandler) window.RRAdapter.setTgBackHandler(null); };
    card.querySelector('#set-gfx').onclick = () => {
      state.gfxPreset = GFX_ORDER[(GFX_ORDER.indexOf(state.gfxPreset) + 1) % GFX_ORDER.length];
      window.RREngine3D.setGraphicsPreset(state.gfxPreset); renderHeader(); openSettingsModal();
    };
    card.querySelector('#set-music').onclick = () => { if (window.RRAudio.toggleMusic) window.RRAudio.toggleMusic(); renderHeader(); openSettingsModal(); };
    card.querySelector('#set-mute').onclick = () => { window.RRAudio.toggleMute(); renderHeader(); openSettingsModal(); };
    card.querySelector('#set-sens').oninput = e => {
      state.aimSens = parseFloat(e.target.value);
      $('sens-val').textContent = state.aimSens.toFixed(1) + 'x';
      if (window.RREngine3D.setControlSettings) window.RREngine3D.setControlSettings({ aimSens: state.aimSens, invertY: state.invertY });
    };
    card.querySelector('#set-inv').onchange = e => {
      state.invertY = !!e.target.checked;
      if (window.RREngine3D.setControlSettings) window.RREngine3D.setControlSettings({ aimSens: state.aimSens, invertY: state.invertY });
    };
    card.querySelector('#set-browser').onclick = () => {
      window.RRAdapter.openInFullBrowser(state.chapterId, state.stageId, getNextPartId(state.stageId, state.chapterId));
      toast('Opening complete 3D Web App in Browser...');
    };
    card.querySelector('#set-fs').onclick = () => {
      try { if (!document.fullscreenElement) document.documentElement.requestFullscreen(); else document.exitFullscreen(); } catch {}
    };
  }

  async function launchEndlessMode(modeKind) {
    let runToken = null;
    try { const rt = await window.RRAdapter.startEndless(modeKind); runToken = rt.run_token; }
    catch (e) { if (String(e.message).includes('CAPTCHA_REQUIRED')) { openCaptchaModal(() => launchEndlessMode(modeKind)); return; } toast(e.message); return; }

    const p = window.RRAdapter.getProfile();
    const carSpec = getEquippedCarSpec();
    const wpSpec = getEquippedWeaponSpec();
    const mut = window.RRAdapter.getMutator();
    const isRace = modeKind === 'endless_race';
    enter3DHudShell(isRace ? 'race' : 'shoot');
    if (window.RRAdapter.setTgBackHandler) window.RRAdapter.setTgBackHandler(() => exit3DHud());

    const title = isRace ? '♾️ ENDLESS REDLINE HIGHWAY' : '♾️ ENDLESS TACTICAL SIEGE';
    $('radio-banner').innerHTML = isRace
      ? '<strong>Kiran:</strong> Infinite Redline Highway! Hit every 1.2km checkpoint for +14s & +15 HP. Survive Heat 1→10!'
      : '<strong>Zoya:</strong> Infinite Syndicate Siege! Clear waves for +18s & +24 HP. Use Cover (C), NVG (N) & Headshots!';

    const cfg = isRace
      ? { web_mode: 'race', endless: true, biome: 'neon_city', weather: 'storm', mechanic: 'overdrive_gates', secondary_mechanic: 'wind_gust', speed_mult: 1.25, traffic: 15, police: 4, difficulty: state.difficulty }
      : { web_mode: 'sniper', endless: true, biome: 'harbor_night', weather: 'neon_night', mechanic: 'armored_convoy', targets: 7, time_limit: 55, enemy_speed: 1.35, counter_snipers: true, difficulty: state.difficulty };

    const callbacks = {
      onCallout: msg => showCallout(msg),
      onHud: data => {
        if (data.kind === 'race') {
          $('hud-left').innerHTML = `<div>${title} <span style="color:#f59e0b">HEAT ${data.heatLevel}</span></div><div>⚡ ${data.kmh} km/h • ⏱ ${data.timeLeft}s</div>`;
          $('hud-right').innerHTML = `<div>❤️ ${data.hpPct}% • ⚡ ${data.nitroPct}%</div><div class="bar-wrap"><div class="bar-fill" style="width:${data.hpPct}%"></div></div>`;
        } else {
          $('hud-left').innerHTML = `<div>${title} • <strong>WAVE ${data.wave}</strong></div><div>🎯 Left: ${data.aliveLeft} • 💀 HS: ${data.headshots} • ⏱ ${data.timeLeft}s</div>`;
          $('hud-right').innerHTML = `<div>❤️ ${data.hpPct}% • 🔫 ${data.ammo}</div><div class="bar-wrap"><div class="bar-fill" style="width:${data.hpPct}%"></div></div>`;
        }
      },
      onEnd: async result => {
        exit3DHud();
        try {
          const res = await window.RRAdapter.completeEndless(modeKind, result.metricValue || 0, result.score || 0, runToken, result.telemetry || null);
          const unit = isRace ? `${result.metricValue}m` : `${result.metricValue} Waves`;
          showMissionResultModal(true, `${title} (${unit}${res.new_record ? ' — NEW RECORD!' : ''})`, `${fmtRewards(res.awarded)} (+${res.rep_gained} Rep)`, null, null, null, null, 'Kiran', '');
        } catch (e) { toast(e.message); }
      },
    };
    if (isRace) window.RREngine3D.startRace(cfg, p.garage, carSpec, p.flags || {}, mut, false, callbacks, 10);
    else window.RREngine3D.startShoot(cfg, p.garage, wpSpec, p.flags || {}, mut, false, callbacks, 10);
  }

  function openDailyModal() {
    const p = window.RRAdapter.getProfile(); const cat = window.RRAdapter.getCatalog();
    const modal = $('terminal-modal'); const card = $('terminal-card');
    card.innerHTML = `
      <div class="row" style="justify-content:space-between">
        <h2 style="margin:0">🎁 7-Day Street Check-In Streak</h2>
        <button class="btn sm secondary" id="d-close">✕</button>
      </div>
      <p>Current Streak: <strong>Day ${p.user.login_streak || 0}</strong></p>
      ${(cat.daily_streak_rewards || []).map(d => `
        <div class="part-card ${d.day <= (p.user.login_streak || 0) ? 'done' : (d.day === (p.user.login_streak || 0) + 1 ? 'current' : '')}">
          <div class="part-title">Day ${d.day}</div><div class="part-sub">${d.label}</div>
        </div>
      `).join('')}
      <button class="btn amber full" id="btn-claim-daily" style="margin-top:8px">Claim Today's Reward</button>
    `;
    modal.classList.remove('hidden');
    card.querySelector('#d-close').onclick = () => modal.classList.add('hidden');
    card.querySelector('#btn-claim-daily').onclick = async () => {
      try { const res = await window.RRAdapter.claimDaily(); window.RRAudio.coin(); toast(`Day ${res.day} Claimed: ${res.label}!`); modal.classList.add('hidden'); renderTab(); }
      catch (e) { toast(e.message); }
    };
  }

  function openWarpModal() {
    const city = window.RRAdapter.getOpenCity();
    if (!city) return;
    const modal = $('terminal-modal'); const card = $('terminal-card');
    card.innerHTML = `
      <div class="row" style="justify-content:space-between">
        <h2 style="margin:0">📍 Harbor Bay GPS Fast-Travel</h2>
        <button class="btn sm secondary" id="w-close">✕</button>
      </div>
      <div class="grid-2" style="margin-top:8px">
        ${city.districts.map(d => `<button class="btn sm secondary" style="border-left:3px solid ${d.color}" data-warp="${d.id}">${d.name}</button>`).join('')}
      </div>
    `;
    modal.classList.remove('hidden');
    card.querySelector('#w-close').onclick = () => modal.classList.add('hidden');
    card.querySelectorAll('[data-warp]').forEach(b => b.onclick = () => {
      modal.classList.add('hidden');
      window.RREngine3D.teleportFreeRoamDistrict(b.dataset.warp);
    });
  }

  // ---------------- LAUNCHERS: STORY, HARDCORE 3D, GTA FREE-ROAM ----------------
  function launchPart(stageId, partId, chapterId = state.chapterId) {
    const st = window.RRAdapter.getStage(stageId, chapterId);
    const part = st && st.parts.find(p => p.part_id === partId);
    if (!part) return;
    window.RRAudio.click();
    if (part.play_mode === 'HYBRID') openHybridModal(stageId, part, chapterId);
    else {
      const cfg = Object.assign({ web_mode: part.web_mode, difficulty: state.difficulty }, part.mission_config || {});
      launch3DMission(cfg, `Ch.${chapterId} S${stageId} P${part.part_id}: ${part.title}`, part.speaker, part.dialogue, stageId, part.part_id, null, part.flag_bonus, chapterId);
    }
  }

  function openHybridModal(stageId, part, chapterId = state.chapterId) {
    const st = window.RRAdapter.getStage(stageId, chapterId);
    const modal = $('terminal-modal'); const card = $('terminal-card');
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
      modal.classList.add('hidden');
      const isShoot = (part.part_id % 2 === 0);
      const actionPart = Object.assign({}, part, {
        mode: 'WEB_3D',
        web_mode: isShoot ? 'sniper' : 'race',
        choice_id: btn.dataset.cid,
        web_config: Object.assign({
          biome: isShoot ? 'harbor_night' : 'coastal_highway',
          distance: 1400 + stageId * 250,
          time_limit: 55,
          traffic: 8 + stageId,
          police: 2,
          targets: 5 + (stageId % 3),
        }, part.web_config || {}),
      });
      launch3DMission(stageId, actionPart, chapterId);
    });
    card.querySelectorAll('[data-cid-legacy]').forEach(btn => btn.onclick = async () => {
      try {
        const res = await window.RRAdapter.completePart(stageId, part.part_id, btn.dataset.cid, 100, null, null, chapterId, state.difficulty);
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
            ${nextId ? `<button class="btn amber full" id="btn-next-part">Continue → Part ${nextId}</button>` : (stageId < (chapterId === 1 ? 5 : 8) ? `<button class="btn emerald full" id="btn-go-nextst">🔥 Start Stage ${stageId + 1}!</button>` : '')}
            <button class="btn secondary full" id="btn-back-hub">Back to Garage</button>
          </div>
        `;
        if (nextId) rBox.querySelector('#btn-next-part').onclick = () => {
          modal.classList.add('hidden');
          state.act = st.parts.find(x => x.part_id === nextId).act;
          renderTab(); launchPart(stageId, nextId, chapterId);
        };
        const goNext = rBox.querySelector('#btn-go-nextst');
        if (goNext) goNext.onclick = () => { modal.classList.add('hidden'); state.stageId = stageId + 1; state.act = 1; renderTab(); launchPart(state.stageId, 1, chapterId); };
        rBox.querySelector('#btn-back-hub').onclick = () => { modal.classList.add('hidden'); renderTab(); };
        renderHeader();
      } catch (e) {
        if (String(e.message).includes('CAPTCHA_REQUIRED')) { modal.classList.add('hidden'); openCaptchaModal(() => openHybridModal(stageId, part)); }
        else { toast(e.message); btn.disabled = false; }
      }
    });
  }

  function enter3DHudShell(hudMode) {
    $('topbar').classList.add('hidden');
    $('hub-shell').classList.add('hidden');
    $('bottom-nav').classList.add('hidden');
    $('hud-3d').classList.remove('hidden');

    $('race-controls').classList.toggle('hidden', hudMode !== 'race');
    $('shoot-controls').classList.toggle('hidden', hudMode !== 'shoot');
    $('freeroam-controls').classList.toggle('hidden', hudMode !== 'freeroam');
    $('reticle').classList.toggle('hidden', hudMode !== 'shoot');
    $('reticle-label').classList.toggle('hidden', hudMode !== 'shoot');
    const mr = $('mini-radar'); if (mr) mr.classList.toggle('hidden', hudMode === 'shoot');
  }

  async function launch3DMission(cfg, title, speaker, dialogue, stageId, partId, opId, flagBonus, chapterId = state.chapterId) {
    let runToken = null;
    if (partId) {
      try { const rt = await window.RRAdapter.startRun(stageId, partId, chapterId); runToken = rt.run_token; }
      catch (e) {
        if (String(e.message).includes('CAPTCHA_REQUIRED')) { openCaptchaModal(() => launch3DMission(cfg, title, speaker, dialogue, stageId, partId, opId, flagBonus, chapterId)); return; }
        toast(e.message); return;
      }
    } else if (opId) {
      try { const rt = await window.RRAdapter.startOp(opId); runToken = rt.run_token; }
      catch (e) {
        if (String(e.message).includes('CAPTCHA_REQUIRED')) { openCaptchaModal(() => launch3DMission(cfg, title, speaker, dialogue, stageId, partId, opId, flagBonus, chapterId)); return; }
        toast(e.message); return;
      }
    }
    const p = window.RRAdapter.getProfile();
    const carSpec = getEquippedCarSpec();
    const wpSpec = getEquippedWeaponSpec();
    const mut = window.RRAdapter.getMutator();
    const jugaad = state.jugaadArmed; state.jugaadArmed = false;

    const isShoot = cfg.web_mode === 'sniper' || cfg.web_mode === 'gunner';
    enter3DHudShell(isShoot ? 'shoot' : 'race');

    let bonusNote = '';
    if (flagBonus && p.flags && p.flags[flagBonus.flag]) bonusNote += ` [✨ ${flagBonus.text}]`;
    if (jugaad) bonusNote += ` [🔧 JUGAAD BOOST]`;
    $('radio-banner').innerHTML = `<strong>${speaker}:</strong> ${dialogue}${bonusNote}`;

    const callbacks = {
      onCallout: msg => {
        showCallout(msg);
        if (state.ws && state.ws.readyState === 1) state.ws.send(JSON.stringify({ type: 'coop_ping', text: msg }));
      },
      onHud: data => {
        if (data.kind === 'race') {
          $('hud-left').innerHTML = `
            <div>${title} <span style="color:#f59e0b">HEAT ${data.heatLevel}</span></div>
            <div>⚡ ${data.kmh} km/h • <strong>G${data.gear}</strong> (${data.rpm} RPM) • ⏱ ${data.timeLeft}s</div>
            <div class="bar-wrap"><div class="bar-fill prog" style="width:${data.pct}%"></div></div>
          `;
          $('hud-right').innerHTML = `
            <div>❤️ ${data.hpPct}% ${data.overheated ? '• 🔥OVERHEAT' : ''} ${data.bossLead !== null ? `• Boss ${data.bossLead >= 0 ? '+'+data.bossLead+'m' : data.bossLead+'m'}` : ''}</div>
            <div class="bar-wrap"><div class="bar-fill" style="width:${data.hpPct}%"></div></div>
            <div class="bar-wrap"><div class="bar-fill nitro" style="width:${data.nitroPct}%"></div></div>
          `;
        } else {
          $('hud-left').innerHTML = `
            <div>${title} • <strong>WAVE ${data.wave}/${data.maxWaves}</strong></div>
            <div>🎯 Left: ${data.aliveLeft} • 💀 HS: ${data.headshots} • ⏱ ${data.timeLeft}s</div>
            <div class="bar-wrap"><div class="bar-fill" style="width:${data.alarmPct}%;background:#ef4444"></div></div>
          `;
          $('hud-right').innerHTML = `
            <div>❤️ ${data.hpPct}% • 🔫 ${data.ammo} • 🫁 ${data.breathPct}%</div>
            <div class="bar-wrap"><div class="bar-fill" style="width:${data.hpPct}%"></div></div>
          `;
        }
      },
      onEnd: async result => {
        exit3DHud();
        if (result.won) {
          state.lastFailCount = 0;
          window.RRAudio.coin();
          let res = null;
          try {
            if (partId) {
              res = await window.RRAdapter.completePart(stageId, partId, null, result.score || 100, runToken, result.telemetry || null, chapterId, state.difficulty);
            } else if (opId) {
              res = await window.RRAdapter.completeOp(opId, result.score || 100, runToken, result.telemetry || null);
            }
          } catch (e) {
            if (String(e.message).includes('CAPTCHA_REQUIRED')) { openCaptchaModal(() => toast('Verified! Continue your mission.')); return; }
            toast(e.message); return;
          }
          const st = stageId ? window.RRAdapter.getStage(stageId, chapterId) : null;
          const nextId = (st && partId < st.total_parts) ? partId + 1 : null;
          showMissionResultModal(true, title, res ? fmtRewards(res.awarded) : '', stageId, nextId, opId, cfg, speaker, dialogue, chapterId);
        } else {
          state.lastFailCount += 1;
          showMissionResultModal(false, title, result.reason || 'Mission failed!', stageId, partId, opId, cfg, speaker, dialogue, chapterId);
        }
      },
    };

    const stNum = ((chapterId || 1) - 1) * 5 + (stageId || 1);
    if (isShoot) window.RREngine3D.startShoot(cfg, p.garage, wpSpec, p.flags || {}, mut, jugaad, callbacks, stNum);
    else window.RREngine3D.startRace(cfg, p.garage, carSpec, p.flags || {}, mut, jugaad, callbacks, stNum);
  }

  
  async function launchAdventureHeist(heistId) {
    const city = window.RRAdapter.getOpenCity();
    const heists = window.RRAdapter.getHeists() || [];
    const h = heists.find(x => x.heist_id === heistId);
    if (!city || !h) return toast('Adventure Heist data loading...');
    let runToken = null;
    try {
      const rt = await window.RRAdapter.startHeist(h.heist_id);
      runToken = rt.run_token;
    } catch (e) {
      if (String(e.message).includes('CAPTCHA_REQUIRED')) { openCaptchaModal(() => launchAdventureHeist(heistId)); return; }
    }
    const p = window.RRAdapter.getProfile();
    const carSpec = getEquippedCarSpec();
    const wpSpec = getEquippedWeaponSpec();

    enter3DHudShell('freeroam');
    $('radio-banner').innerHTML = `<strong>🎯 ${h.name}:</strong> ${h.briefing}`;

    window.RREngine3D.startFreeRoam(city, p.discoveries || [], carSpec, wpSpec, h.weather || 'sunset', {
      onCallout: msg => showCallout(msg),
      onWorldEvent: async (kind, item) => {
        try {
          const res = await window.RRAdapter.discoverWorldItem(item.id, kind);
          if (res.first_time) toast(`🎁 ${item.name}: ${fmtRewards(res.awarded)} (+125 Rep)!`);
        } catch {}
      },
      onHud: data => {
        const stars = data.wantedStars > 0 ? `<span style="color:#f59e0b">${'★'.repeat(data.wantedStars)}${'☆'.repeat(5-data.wantedStars)}</span>` : '<span style="color:#10b981">STEALTH</span>';
        $('hud-left').innerHTML = `
          <div style="color:#38bdf8">${data.heistObjective || h.name}</div>
          <div>${data.onFoot ? '🚶 ON FOOT' : `⚡ ${data.kmh} km/h`} • ⏱ ${data.heistTimeLeft}s • 📍 ${data.district}</div>
        `;
        $('hud-right').innerHTML = `
          <div>❤️ ${data.hpPct}% • ${stars}</div>
          <div class="bar-wrap"><div class="bar-fill" style="width:${data.hpPct}%"></div></div>
        `;
      },
      onHeistEnd: async result => {
        exit3DHud();
        if (result.won) {
          try {
            const res = await window.RRAdapter.completeHeist(h.heist_id, result.elapsedSec || 60, runToken, result.telemetry || null);
            showMissionResultModal(true, `GRAND HEIST: ${h.name}`, `${fmtRewards(res.awarded)} (+${res.rep_gained} Rep • Cleared in ${result.elapsedSec}s)`, null, null, null, null, 'Kiran', '');
          } catch (e) {
            if (String(e.message).includes('CAPTCHA_REQUIRED')) { openCaptchaModal(() => toast('Verified! Retry your heist cleanly.')); return; }
            toast(e.message);
          }
        } else {
          const modal = $('terminal-modal'); const card = $('terminal-card');
          card.innerHTML = `
            <h2>💥 GRAND HEIST FAILED</h2>
            <p><strong>${h.name}</strong></p>
            <div class="part-card"><div class="part-title">${result.reason}</div></div>
            <div class="row" style="margin-top:10px">
              <button class="btn amber full" id="h-retry">🔄 Retry Grand Heist</button>
              <button class="btn secondary full" id="h-hub">Back to Garage</button>
            </div>
          `;
          modal.classList.remove('hidden');
          card.querySelector('#h-retry').onclick = () => { modal.classList.add('hidden'); launchAdventureHeist(heistId); };
          card.querySelector('#h-hub').onclick = () => { modal.classList.add('hidden'); renderTab(); };
        }
      },
    }, h);
  }

  function launchFreeRoam(spawnDistrictId) {
    const city = window.RRAdapter.getOpenCity();
    if (!city) return toast('Open City map loading...');
    const p = window.RRAdapter.getProfile();
    const carSpec = getEquippedCarSpec();
    const wpSpec = getEquippedWeaponSpec();
    const wId = WEATHERS[state.freeWeatherIdx % WEATHERS.length];

    enter3DHudShell('freeroam');
    $('radio-banner').innerHTML = `<strong>Harbor Bay Open City:</strong> Drive 360° (WASD / Touch), press <strong>E / EXIT</strong> to walk & shoot on foot, hit ramps, loot 12 glowing Stashes & use <strong>Chacha's Green Spray Bay</strong> to clear Wanted Stars!`;

    window.RREngine3D.startFreeRoam(city, p.discoveries || [], carSpec, wpSpec, wId, {
      onCallout: msg => showCallout(msg),
      onWorldEvent: async (kind, item) => {
        try {
          if (kind === 'live_spawn') {
            const t = await window.RRAdapter.startLiveWorldEvent(item.event_kind, item.district_id || '');
            if (t.ok) {
              state.liveTicket = { kind: item.event_kind, token: t.event_token };
            } else {
              state.liveTicket = null;
              toast(t.cooldown ? '⏳ Live Event cooling down — practice run (no loot until cooldown ends).' : `⚠️ ${t.detail}`);
            }
          } else if (kind === 'live_event') {
            const tk = state.liveTicket && state.liveTicket.kind === item.event_kind ? state.liveTicket.token : '';
            state.liveTicket = null;
            if (window.RRAdapter.getMode() === 'cloud' && !tk) {
              toast('⏳ Cooldown practice event finished — wait a moment before next rewarded Live Event.');
              return;
            }
            const res = await window.RRAdapter.completeLiveWorldEvent(item.event_kind, item.district_id || '', tk);
            toast(`🌀 LIVE EVENT CLEARED: ${fmtRewards(res.awarded)} (+220 Rep)!`);
          } else {
            const res = await window.RRAdapter.discoverWorldItem(item.id, kind);
            if (res.first_time) toast(`🎁 ${item.name}: ${fmtRewards(res.awarded)} (+125 Rep)!`);
          }
        } catch (e) {
          if (String(e.message || '').includes('CAPTCHA_REQUIRED')) openCaptchaModal(() => toast('Verified!'));
          else if (e && e.message) toast(`⚠️ ${e.message}`);
        }
      },
      onHud: data => {
        const stars = data.wantedStars > 0 ? `<span style="color:#f59e0b">${'★'.repeat(data.wantedStars)}${'☆'.repeat(5-data.wantedStars)}</span>` : '<span style="color:#10b981">CLEAN</span>';
        $('hud-left').innerHTML = `
          <div>${data.heistObjective ? `<span style="color:#c084fc">${data.heistObjective}</span>` : `📍 ${data.district}`}</div>
          <div>${data.onFoot ? '🚶 ON FOOT' : `⚡ ${data.kmh} km/h`} • 💰 Stashes: ${data.stashesFound}/${data.stashesTotal}</div>
        `;
        $('hud-right').innerHTML = `
          <div>❤️ ${data.hpPct}% • ${stars}</div>
          <div class="bar-wrap"><div class="bar-fill" style="width:${data.hpPct}%"></div></div>
        `;
      },
    });
    if (spawnDistrictId) window.RREngine3D.teleportFreeRoamDistrict(spawnDistrictId);
  }

  function exit3DHud() {
    $('hud-3d').classList.add('hidden');
    $('topbar').classList.remove('hidden');
    $('hub-shell').classList.remove('hidden');
    $('bottom-nav').classList.remove('hidden');
    window.RREngine3D.stopMission();
    if (window.RRAdapter.setTgBackHandler) window.RRAdapter.setTgBackHandler(null);
    renderTab();
  }

  function showMissionResultModal(won, title, sub, stageId, nextOrRetryPartId, opId, retryCfg, speaker, dialogue, chapterId = state.chapterId) {
    const modal = $('terminal-modal'); const card = $('terminal-card');
    card.innerHTML = `
      <h2>${String(opId || '').startsWith('endless_') ? '🏁 ENDLESS RUN ENDED!' : (won ? '🏆 MISSION CLEARED!' : '💥 MISSION FAILED')}</h2>
      <p><strong>${title}</strong></p>
      <div class="part-card ${won ? 'done' : ''}"><div class="part-title">${won ? 'Loot Earned: ' + sub : sub}</div></div>
      ${!won ? `<div class="part-card current" style="flex-direction:column;align-items:stretch">
        <div class="part-title">🔧 Kiran's Jugaad Plan B (100 🪙)</div>
        <div class="part-sub">+30% Hull Armor & +15s Extra Time for your hardcore retry!</div>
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
      const st = window.RRAdapter.getStage(stageId, chapterId);
      if (st) { const np = st.parts.find(x => x.part_id === nextOrRetryPartId); if (np) state.act = np.act; }
      renderTab(); launchPart(stageId, nextOrRetryPartId, chapterId);
    };
    const retryFn = () => {
      modal.classList.add('hidden');
      if (nextOrRetryPartId) launchPart(stageId, nextOrRetryPartId, chapterId);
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

  // ---------------- BIND ALL CONTROLS ----------------
  function bindHold(el, key) {
    if (!el) return;
    const on = e => { e.preventDefault(); el.classList.add('active'); window.RREngine3D.setKey(key, true); if (key==='nitro') window.RRAudio.nitro(); if (key==='drift') window.RRAudio.drift(); };
    const off = e => { e.preventDefault(); el.classList.remove('active'); window.RREngine3D.setKey(key, false); };
    el.addEventListener('pointerdown', on); el.addEventListener('pointerup', off); el.addEventListener('pointercancel', off); el.addEventListener('pointerleave', off);
  }
  bindHold($('btn-left'), 'left'); bindHold($('btn-right'), 'right');
  bindHold($('btn-brake'), 'down'); bindHold($('btn-drift'), 'drift'); bindHold($('btn-nitro'), 'nitro');
  let coverToggled = false;
  $('btn-cover').onclick = () => {
    coverToggled = !coverToggled;
    $('btn-cover').classList.toggle('active', coverToggled);
    window.RREngine3D.setKey('cover', coverToggled);
  };
  bindHold($('btn-breath'), 'breath');
  // Free-roam touch controls
  bindHold($('fr-left'), 'left'); bindHold($('fr-right'), 'right');
  bindHold($('fr-gas'), 'up'); bindHold($('fr-rev'), 'down'); bindHold($('fr-nitro'), 'nitro');

  $('btn-fire').addEventListener('pointerdown', e => { e.preventDefault(); window.RREngine3D.fireShot(); });
  $('btn-scope').addEventListener('pointerdown', e => { e.preventDefault(); window.RREngine3D.toggleScope(); });
  $('btn-reload').addEventListener('pointerdown', e => { e.preventDefault(); window.RREngine3D.reloadWeapon(); });
  const nvgBtn = $('btn-nvg'); if (nvgBtn) nvgBtn.addEventListener('pointerdown', e => { e.preventDefault(); window.RREngine3D.toggleNightVision(); });
  $('fr-exit').addEventListener('pointerdown', e => { e.preventDefault(); window.RREngine3D.toggleFreeRoamVehicle(); });
  $('fr-shoot').addEventListener('pointerdown', e => { e.preventDefault(); window.RREngine3D.fireShot(); });
  $('fr-warp').onclick = () => openWarpModal();
  const frEv = $('fr-event'); if (frEv) frEv.onclick = () => window.RREngine3D.triggerLiveEvent(null);
  $('fr-sky').onclick = () => window.RREngine3D.toggleDayNightCycle();

  $('btn-pause').onclick = () => window.RREngine3D.setPaused(true);
  $('btn-resume').onclick = () => window.RREngine3D.setPaused(false);
  $('btn-abort').onclick = () => exit3DHud();
  $('mute-pill').onclick = () => { window.RRAudio.toggleMute(); renderHeader(); };
  const musBtn = $('music-pill'); if (musBtn) musBtn.onclick = () => { if (window.RRAudio.toggleMusic) window.RRAudio.toggleMusic(); renderHeader(); };
  const setBtn = $('settings-pill'); if (setBtn) setBtn.onclick = () => openSettingsModal();
  const brBtn = $('browser-pill'); if (brBtn) brBtn.onclick = () => { window.RRAdapter.openInFullBrowser(state.chapterId, state.stageId, getNextPartId(state.stageId, state.chapterId)); toast('Opening complete 3D Web in Browser...'); };
  $('gfx-pill').onclick = () => {
    state.gfxPreset = GFX_ORDER[(GFX_ORDER.indexOf(state.gfxPreset) + 1) % GFX_ORDER.length];
    window.RREngine3D.setGraphicsPreset(state.gfxPreset);
    toast(`Graphics preset: ${state.gfxPreset.toUpperCase()}`);
    renderHeader();
  };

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
  window.RREngine3D.setGraphicsPreset(state.gfxPreset);
  window.RREngine3D.enterGarage(boot.profile.user.car_color || '#e11d48', carSpec.model_type);
  state.chapterId = boot.targetChapter || 1;
  state.arcId = Math.ceil(state.chapterId / 10);
  if (state.chapterId > 1) await window.RRAdapter.loadChapter(state.chapterId);
  state.stageId = boot.targetStage || 1;
  const nextP = getNextPartId(state.stageId, state.chapterId);
  const stObj = window.RRAdapter.getStage(state.stageId, state.chapterId);
  if (stObj) {
    const pObj = stObj.parts.find(x => x.part_id === nextP);
    if (pObj) state.act = pObj.act;
  }
  if (boot.squadFromUrl) { state.squadCode = boot.squadFromUrl; state.tab = 'world'; }
  renderTab();
  connectLiveWorldTicker();

  if (boot.endlessFromUrl) {
    toast('Launching Endless Mode...');
    setTimeout(() => launchEndlessMode(boot.endlessFromUrl), 500);
  } else if (boot.heistFromUrl) {
    toast('Synced from Telegram Bot → Launching Grand Adventure Heist!');
    setTimeout(() => launchAdventureHeist(boot.heistFromUrl), 500);
  } else if (boot.targetPart) {
    toast(`Synced from Telegram Bot → Ch.${state.chapterId} S${state.stageId} P${boot.targetPart}!`);
    setTimeout(() => launchPart(state.stageId, boot.targetPart, state.chapterId), 450);
  }
})();
