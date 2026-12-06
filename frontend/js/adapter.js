window.RRAdapter = (() => {
  const LS_KEY = 'redline_rogues_local_v2';
  const TOKEN_KEY = 'redline_rogues_jwt';
  const API_BASE = window.location.origin.startsWith('http') ? window.location.origin : 'http://localhost:8000';

  let mode = 'local';
  let token = localStorage.getItem(TOKEN_KEY) || null;
  let profile = null;
  let stagesById = {};
  let opsData = [];
  let roadmapData = null;
  let catalogData = null;
  let openCityData = null;
  let heistsData = [];
  let year1Saga = null;
  let chaptersCache = {};
  let todayMutator = { id: 'monsoon_overdrive', name: 'Monsoon Overdrive', desc: '+25% Nitro recharge rate!', effect: 'fast_nitro' };
  let remoteConfig = { ads_enabled: false, shop_enabled: false };

  function defaultLocalProfile() {
    return {
      user: {
        user_id: 'local-' + Math.random().toString(36).slice(2, 10),
        runner_name: 'StreetRogue',
        home_city: 'Mumbai, IN',
        country_code: 'IN',
        coins: 300,
        scrap: 4,
        nitro_cores: 1,
        cipher_keys: 1,
        syndicate_chips: 0,
        blueprints: 0,
        rep_points: 0,
        equipped_car: 'kestrel_gt',
        equipped_weapon: 'ghost_pistol',
        car_color: '#e11d48',
        referral_code: 'ROGUE-' + Math.random().toString(36).slice(2, 7).toUpperCase(),
        login_streak: 0,
        last_daily_claim: null,
      },
      garage: {
        engine_lv: 1, nitro_lv: 1, armor_lv: 1, tires_lv: 1, scope_lv: 1,
        unlocked_cars: ['kestrel_gt'],
        unlocked_weapons: ['ghost_pistol'],
      },
      completed_parts: [],
      flags: {},
      identities: [{ provider: 'local_guest', provider_user_id: 'browser' }],
      discoveries: [],
      heist_clears: [],
      season_claims: [],
      captured_districts: [],
      referrals: { code: 'ROGUE-LOCAL', total_invited: 0, verified_active: 0, claimed_tiers: [] },
    };
  }

  function saveLocal() { if (profile) localStorage.setItem(LS_KEY, JSON.stringify(profile)); }
  function loadLocal() {
    try {
      const raw = localStorage.getItem(LS_KEY);
      profile = raw ? JSON.parse(raw) : defaultLocalProfile();
      if (!profile.garage.unlocked_weapons) profile.garage.unlocked_weapons = ['ghost_pistol'];
      if (!profile.user.equipped_weapon) profile.user.equipped_weapon = 'ghost_pistol';
      if (!profile.discoveries) profile.discoveries = [];
      if (!profile.heist_clears) profile.heist_clears = [];
      if (!profile.season_claims) profile.season_claims = [];
      if (!profile.captured_districts) profile.captured_districts = [];
      if (!profile.referrals) profile.referrals = { code: profile.user.referral_code || 'ROGUE-LOCAL', total_invited: 0, verified_active: 0, claimed_tiers: [] };
    } catch { profile = defaultLocalProfile(); }
    saveLocal();
  }

  async function api(path, opts = {}) {
    const headers = Object.assign({ 'Content-Type': 'application/json' }, opts.headers || {});
    if (token) headers['Authorization'] = 'Bearer ' + token;
    const res = await fetch(API_BASE + path, Object.assign({}, opts, { headers }));
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || 'API Error ' + res.status);
    return data;
  }

  let inTelegramMiniApp = false;
  let tgBackCallback = null;

  function applyTgSafeAreas(tg) {
    try {
      const sa = tg.safeAreaInset || {};
      const csa = tg.contentSafeAreaInset || {};
      const topPx = (sa.top || 0) + (csa.top || 0);
      const botPx = (sa.bottom || 0) + (csa.bottom || 0);
      document.documentElement.style.setProperty('--tg-top-pad', `${topPx}px`);
      document.documentElement.style.setProperty('--tg-bottom-pad', `${botPx}px`);
    } catch {}
  }

  function initTelegramGuards() {
    const tg = window.Telegram && window.Telegram.WebApp;
    if (!tg || !tg.initData) return;
    inTelegramMiniApp = true;
    try {
      tg.ready();
      tg.expand();
      if (typeof tg.disableVerticalSwipes === 'function') tg.disableVerticalSwipes();
      if (typeof tg.enableClosingConfirmation === 'function') tg.enableClosingConfirmation();
      if (typeof tg.setHeaderColor === 'function') tg.setHeaderColor('#0b0f17');
      if (typeof tg.setBackgroundColor === 'function') tg.setBackgroundColor('#0b0f17');
      if (tg.isVersionAtLeast && tg.isVersionAtLeast('8.0') && typeof tg.requestFullscreen === 'function') {
        tg.requestFullscreen();
      }
      applyTgSafeAreas(tg);
      if (typeof tg.onEvent === 'function') {
        tg.onEvent('safeAreaChanged', () => applyTgSafeAreas(tg));
        tg.onEvent('contentSafeAreaChanged', () => applyTgSafeAreas(tg));
        tg.onEvent('viewportChanged', () => applyTgSafeAreas(tg));
      }
      if (tg.BackButton) {
        tg.BackButton.onClick(() => { if (tgBackCallback) tgBackCallback(); });
      }
    } catch {}
  }

  function setTgBackHandler(fn) {
    tgBackCallback = fn || null;
    const tg = window.Telegram && window.Telegram.WebApp;
    if (!tg || !tg.BackButton) return;
    try { if (fn) tg.BackButton.show(); else tg.BackButton.hide(); } catch {}
  }

  async function openInFullBrowser(chapterId = 1, stageId = 1, partId = 1) {
    let targetUrl = API_BASE + `/?chapter=${chapterId}&stage=${stageId}&part=${partId}`;
    if (mode === 'cloud') {
      try {
        const res = await api('/api/auth/browser-handoff', {
          method: 'POST',
          body: JSON.stringify({ chapter_id: chapterId, stage_id: stageId, part_id: partId }),
        });
        targetUrl = res.full_url && res.full_url.startsWith('http') ? res.full_url : (API_BASE + res.relative_url);
      } catch {}
    }
    const tg = window.Telegram && window.Telegram.WebApp;
    if (tg && typeof tg.openLink === 'function') {
      tg.openLink(targetUrl, { try_instant_view: false });
    } else {
      window.open(targetUrl, '_blank', 'noopener');
    }
    return targetUrl;
  }

  async function init() {
    initTelegramGuards();
    let targetChapter = 1;
    let targetStage = 1;
    let targetPart = null;
    let squadFromUrl = null;
    let heistFromUrl = null;
    let endlessFromUrl = null;
    const params = new URLSearchParams(window.location.search);
    const magicToken = params.get('token');
    if (params.get('chapter')) targetChapter = parseInt(params.get('chapter'), 10) || 1;
    if (params.get('stage')) targetStage = parseInt(params.get('stage'), 10) || 1;
    if (params.get('part')) targetPart = parseInt(params.get('part'), 10);
    if (params.get('squad')) squadFromUrl = params.get('squad');
    if (params.get('heist')) heistFromUrl = params.get('heist');
    if (params.get('endless')) endlessFromUrl = params.get('endless');

    try {
      const [s1, s2, s3, s4, s5, ops, rm, cat, city, heistsDoc, sagaDoc] = await Promise.all([
        fetch('/shared/chapters/ch01_stage01_parts.json').then(r => r.json()),
        fetch('/shared/chapters/ch01_stage02_parts.json').then(r => r.json()),
        fetch('/shared/chapters/ch01_stage03_parts.json').then(r => r.json()),
        fetch('/shared/chapters/ch01_stage04_parts.json').then(r => r.json()),
        fetch('/shared/chapters/ch01_stage05_parts.json').then(r => r.json()),
        fetch('/shared/chapters/ch01_syndicate_ops.json').then(r => r.json()),
        fetch('/shared/chapters/roadmap.json').then(r => r.json()),
        fetch('/shared/catalog/vehicles_and_weapons.json').then(r => r.json()),
        fetch('/shared/world/open_city_map.json').then(r => r.json()),
        fetch('/shared/world/adventure_heists.json').then(r => r.json()),
        fetch('/shared/chapters/year1_saga.json').then(r => r.json()),
      ]);
      stagesById = { 1: s1, 2: s2, 3: s3, 4: s4, 5: s5 };
      opsData = ops.contracts || [];
      roadmapData = rm;
      catalogData = cat;
      openCityData = city;
      heistsData = (heistsDoc && heistsDoc.heists) ? heistsDoc.heists : [];
      year1Saga = sagaDoc || null;
      chaptersCache[1] = { 1: s1, 2: s2, 3: s3, 4: s4, 5: s5 };
      const dayOrd = Math.floor(Date.now() / 86400000);
      todayMutator = cat.daily_mutators[dayOrd % cat.daily_mutators.length];
    } catch (e) { console.warn('Shared JSON load fallback:', e); }

    try {
      await api('/api/health');
      mode = 'cloud';
      remoteConfig = await api('/api/config');
      if (remoteConfig.today_mutator) todayMutator = remoteConfig.today_mutator;
      catalogData = await api('/api/catalog');

      const tgInitData = window.Telegram && window.Telegram.WebApp && window.Telegram.WebApp.initData;
      if (magicToken) {
        const res = await api('/api/auth/magic-link', { method: 'POST', body: JSON.stringify({ token: magicToken }) });
        token = res.access_token;
        localStorage.setItem(TOKEN_KEY, token);
        profile = res.profile;
        targetChapter = res.target_chapter || targetChapter;
        targetStage = res.target_stage || targetStage;
        targetPart = res.target_part || targetPart;
        window.history.replaceState({}, '', window.location.pathname);
      } else if (tgInitData) {
        try {
          const res = await api('/api/auth/telegram', { method: 'POST', body: JSON.stringify({ init_data: tgInitData }) });
          token = res.access_token;
          localStorage.setItem(TOKEN_KEY, token);
          profile = res.profile;
        } catch {
          if (token) { try { profile = await api('/api/me'); } catch { token = null; localStorage.removeItem(TOKEN_KEY); } }
        }
      } else if (token) {
        try { profile = await api('/api/me'); }
        catch { token = null; localStorage.removeItem(TOKEN_KEY); }
      }

      if (!token) {
        const res = await api('/api/auth/guest', { method: 'POST' });
        token = res.access_token;
        localStorage.setItem(TOKEN_KEY, token);
        profile = res.profile;
      }

      const stAll = await api('/api/campaign/ch01/stages');
      stAll.stages.forEach(s => { stagesById[s.stage_id] = s; });
      opsData = stAll.syndicate_ops;
      if (stAll.today_mutator) todayMutator = stAll.today_mutator;
      roadmapData = await api('/api/campaign/roadmap');
      openCityData = await api('/api/world/city');
      const hCloud = await api('/api/world/heists');
      heistsData = hCloud.heists || [];
      year1Saga = await api('/api/campaign/saga');
      chaptersCache[1] = Object.assign({}, stagesById);
    } catch {
      mode = 'local';
      loadLocal();
    }

    return { mode, profile, stagesById, opsData, roadmapData, catalogData, todayMutator, remoteConfig, targetChapter, targetStage, targetPart, squadFromUrl, heistFromUrl, endlessFromUrl };
  }

  async function startRun(stageId, partId, chapterId = 1) {
    if (mode !== 'cloud') return { run_token: null, seed: Math.floor(Math.random()*999999) };
    return api('/api/run/start', { method: 'POST', body: JSON.stringify({ chapter_id: chapterId, stage_id: stageId, part_id: partId }) });
  }

  async function getCaptchaChallenge() {
    if (mode !== 'cloud') throw new Error('Start FastAPI backend for live server-rendered Visual CAPTCHA.');
    return api('/api/antibot/challenge');
  }

  async function verifyCaptchaChallenge(challengeId, answer) {
    const res = await api('/api/antibot/verify', { method: 'POST', body: JSON.stringify({ challenge_id: challengeId, answer }) });
    if (res.profile) profile = res.profile;
    return res;
  }

  async function completePart(stageId, partId, choiceId = null, score = 0, runToken = null, telemetry = null, chapterId = 1, difficulty = 'standard') {
    if (mode === 'cloud') {
      const res = await api('/api/campaign/part/complete', {
        method: 'POST',
        body: JSON.stringify({ chapter_id: chapterId, stage_id: stageId, part_id: partId, choice_id: choiceId, score, completed_via: 'web', difficulty, run_token: runToken, telemetry }),
      });
      profile = res.bundle;
      return res;
    }
    const st = (chaptersCache[chapterId] && chaptersCache[chapterId][stageId]) || stagesById[stageId];
    const part = st.parts.find(p => p.part_id === partId);
    const already = profile.completed_parts.some(p => (p.chapter_id || 1) === chapterId && p.stage_id === stageId && p.part_id === partId);
    const rewards = Object.assign({}, part.rewards || {});
    let outcome = 'Part cleared!';
    let flagSet = null;
    if (part.play_mode === 'HYBRID' && part.choices) {
      const ch = part.choices.find(c => c.id === choiceId) || part.choices[0];
      outcome = ch.outcome || outcome;
      flagSet = ch.flag || null;
      if (ch.bonus) Object.entries(ch.bonus).forEach(([k, v]) => { rewards[k] = (rewards[k] || 0) + v; });
    }
    const payout = already ? { coins: Math.max(35, Math.floor((rewards.coins || 100) * 0.25)) } : rewards;
    Object.entries(payout).forEach(([k, v]) => { profile.user[k] = (profile.user[k] || 0) + v; });
    const repGain = Math.round((already ? 15 : (stageId === 2 ? 120 : 100)) * (todayMutator.effect === 'bonus_rep' ? 1.5 : 1));
    profile.user.rep_points += repGain;
    if (!already) profile.completed_parts.push({ chapter_id: chapterId, stage_id: stageId, part_id: partId, choice_id: choiceId, score, completed_via: 'web' });
    if (flagSet) profile.flags[flagSet] = '1';
    saveLocal();
    return { first_clear: !already, awarded: payout, rep_gained: repGain, outcome, flag_set: flagSet, bundle: profile };
  }

  
  function _localBuildChapter(chapterId) {
    if (chaptersCache[chapterId]) return chaptersCache[chapterId];
    const ch = (year1Saga && year1Saga.chapters || []).find(c => c.chapter_id === chapterId);
    if (!ch) return stagesById;
    const stNames = ch.stage_names || ['Perimeter Recon', 'Aether Relay Raid', 'High-Heat Convoy', 'Shadow Fortress Siege', 'Realm Boss Showdown'];
    const mech = ch.signature_mechanic || 'time_attack';
    const map = {};
    const nStages = ch.stages || 8;
    for (let sid = 1; sid <= nStages; sid++) {
      const stName = stNames[sid - 1] || `Sector ${sid}`;
      const parts = [];
      const sc = 1 + (chapterId - 1) * 0.16 + (sid - 1) * 0.045;
      for (let pid = 1; pid <= 25; pid++) {
        const act = Math.min(5, Math.floor((pid - 1) / 5) + 1);
        const isBoss = pid === 25 && sid === nStages;
        if (pid % 5 === 1) {
          parts.push({
            part_id: pid, act, title: `${stName} — Intel Op ${act}`, play_mode: 'HYBRID', web_mode: 'story', speaker: 'Zoya',
            dialogue: `[${ch.arc_name || 'Saga'} • ${ch.realm}] ${ch.theme || ''}`,
            hint: `Hazard: ${mech.replace(/_/g, ' ').toUpperCase()}`,
            choices: [
              { id: 'a', label: '⚡ Overclock Aether Injectors', outcome: 'Full Nitro charged!', flag: 'scout_drift', bonus: { nitro_cores: 1 } },
              { id: 'b', label: '💻 Spoof Traffic Grid', outcome: 'Traffic cleared -20%!', flag: 'drones_hacked', bonus: { cipher_keys: 1 } },
            ],
            rewards: { coins: Math.round(260 * sc), scrap: 2 + Math.floor(chapterId / 4) },
          });
        } else {
          const wmode = isBoss ? 'boss_race' : ['race', 'sniper', 'gunner'][(chapterId + pid + sid) % 3];
          parts.push({
            part_id: pid, act, title: isBoss ? `👑 CH.${chapterId} BOSS: ${ch.boss}` : `${stName} — ${wmode.toUpperCase()} Op ${pid}`,
            play_mode: 'WEB_3D', web_mode: wmode, speaker: 'Kiran', dialogue: `Ch.${chapterId} ${ch.title} (${ch.realm}) • ${stName}`,
            mission_config: { biome: ch.biome, weather: ch.weather, mechanic: isBoss ? 'boss_gauntlet' : mech, distance: 1950 + Math.min(3200, chapterId * 65) + pid * 32, time_limit: 64, traffic: Math.min(22, 10 + Math.floor(chapterId / 4)), police: Math.min(5, 1 + Math.floor(chapterId / 8)), targets: Math.min(18, 6 + Math.floor(chapterId / 5)), boss_name: isBoss ? ch.boss : null, boss_color: ch.boss_color },
            rewards: { coins: Math.round((isBoss ? 1600 : 360) * sc), scrap: 3 + Math.floor(chapterId / 4), blueprints: isBoss ? 2 : 0 },
          });
        }
      }
      map[sid] = { chapter_id: chapterId, stage_id: sid, stage_title: `Ch.${chapterId} S${sid}: ${stName} (${ch.realm})`, total_parts: 25, parts };
    }
    chaptersCache[chapterId] = map;
    return map;
  }

  async function loadChapter(chapterId) {
    if (chaptersCache[chapterId]) return chaptersCache[chapterId];
    if (mode === 'cloud') {
      const res = await api(`/api/campaign/chapter/${chapterId}`);
      const map = {};
      (res.stages || []).forEach(s => { map[s.stage_id] = s; });
      chaptersCache[chapterId] = map;
      return map;
    }
    return _localBuildChapter(chapterId);
  }

  async function claimSeasonWeek(week) {
    if (mode === 'cloud') {
      const res = await api('/api/season/claim', { method: 'POST', body: JSON.stringify({ week }) });
      if (res.bundle) profile = res.bundle;
      return res;
    }
    const spec = (catalogData.season_pass_52w || []).find(w => w.week === week);
    if (!spec) throw new Error('Unknown week');
    if ((profile.user.rep_points || 0) < spec.rep_required) throw new Error(`Need ${spec.rep_required} Rep`);
    if (!profile.season_claims) profile.season_claims = [];
    if (profile.season_claims.includes(week)) throw new Error('Already claimed');
    profile.season_claims.push(week);
    Object.entries(spec.rewards).forEach(([k, v]) => { profile.user[k] = (profile.user[k] || 0) + v; });
    saveLocal();
    return { week, title: spec.title, awarded: spec.rewards, bundle: profile };
  }

  async function claimTurfTribute() {
    if (mode === 'cloud') {
      const res = await api('/api/world/turf/tribute', { method: 'POST' });
      if (res.bundle) profile = res.bundle;
      return res;
    }
    const caps = profile.captured_districts || [];
    if (!caps.length) throw new Error('Capture at least 1 District (seal a Rift or clear a Heist) first!');
    const rew = { coins: caps.length * 220, scrap: caps.length * 2, nitro_cores: Math.max(1, Math.floor(caps.length / 2)) };
    Object.entries(rew).forEach(([k, v]) => { profile.user[k] = (profile.user[k] || 0) + v; });
    saveLocal();
    return { districts_paid: caps.length, awarded: rew, bundle: profile };
  }

  async function startLiveWorldEvent(eventKind, districtId = '') {
    if (mode !== 'cloud') return { ok: true, event_token: null };
    try {
      const res = await api('/api/world/live-event/start', { method: 'POST', body: JSON.stringify({ event_kind: eventKind, district_id: districtId }) });
      return Object.assign({ ok: true }, res);
    } catch (e) {
      return { ok: false, event_token: null, cooldown: String(e.message || '').toLowerCase().includes('cool'), detail: e.message || 'Unavailable' };
    }
  }

  async function completeLiveWorldEvent(eventKind, districtId = '', eventToken = '') {
    if (mode === 'cloud') {
      const res = await api('/api/world/live-event/complete', { method: 'POST', body: JSON.stringify({ event_kind: eventKind, district_id: districtId, event_token: eventToken || '' }) });
      if (res.bundle) profile = res.bundle;
      return res;
    }
    const map = { rift_surge: { coins: 600, nitro_cores: 2, blueprints: 1 }, vault_convoy: { coins: 800, syndicate_chips: 2, scrap: 5 }, street_drag: { coins: 500, cipher_keys: 1, nitro_cores: 1 } };
    const rew = map[eventKind] || { coins: 400 };
    Object.entries(rew).forEach(([k, v]) => { profile.user[k] = (profile.user[k] || 0) + v; });
    profile.user.rep_points += 220;
    if (districtId && eventKind === 'rift_surge') {
      if (!profile.captured_districts) profile.captured_districts = [];
      if (!profile.captured_districts.includes(districtId)) profile.captured_districts.push(districtId);
    }
    saveLocal();
    return { event_kind: eventKind, awarded: rew, bundle: profile };
  }

  async function startHeist(heistId) {
    if (mode !== 'cloud') return { run_token: null };
    return api('/api/world/heist/start', { method: 'POST', body: JSON.stringify({ heist_id: heistId }) });
  }

  async function completeHeist(heistId, elapsedSec, runToken = null, telemetry = null) {
    if (mode === 'cloud') {
      const res = await api('/api/world/heist/complete', {
        method: 'POST',
        body: JSON.stringify({ heist_id: heistId, elapsed_sec: elapsedSec, run_token: runToken, telemetry }),
      });
      if (res.bundle) profile = res.bundle;
      return res;
    }
    const h = heistsData.find(x => x.heist_id === heistId);
    if (!profile.heist_clears) profile.heist_clears = [];
      if (!profile.season_claims) profile.season_claims = [];
      if (!profile.captured_districts) profile.captured_districts = [];
    const existing = profile.heist_clears.find(x => x.heist_id === heistId);
    const first = !existing;
    if (first) profile.heist_clears.push({ heist_id: heistId, best_time_sec: elapsedSec, clears_count: 1 });
    else existing.clears_count += 1;
    const payout = first ? h.rewards : { coins: Math.max(300, Math.floor((h.rewards.coins || 1000) * 0.4)), scrap: 2 };
    Object.entries(payout).forEach(([k, v]) => { profile.user[k] = (profile.user[k] || 0) + v; });
    profile.user.rep_points += first ? 500 : 150;
    saveLocal();
    return { first_clear: first, awarded: payout, rep_gained: first ? 500 : 150, bundle: profile };
  }

  async function discoverWorldItem(discoveryId, kind = 'stash') {
    if (mode === 'cloud') {
      const res = await api('/api/world/discover', { method: 'POST', body: JSON.stringify({ discovery_id: discoveryId, kind }) });
      if (res.bundle) profile = res.bundle;
      return res;
    }
    if (!profile.discoveries) profile.discoveries = [];
      if (!profile.heist_clears) profile.heist_clears = [];
      if (!profile.season_claims) profile.season_claims = [];
      if (!profile.captured_districts) profile.captured_districts = [];
    if (profile.discoveries.includes(discoveryId)) return { first_time: false, awarded: {}, bundle: profile };
    const item = (openCityData.stashes || []).find(s => s.id === discoveryId) || (openCityData.stunt_ramps || []).find(r => r.id === discoveryId);
    if (!item) return { first_time: false, awarded: {}, bundle: profile };
    profile.discoveries.push(discoveryId);
    Object.entries(item.rewards || {}).forEach(([k, v]) => { profile.user[k] = (profile.user[k] || 0) + v; });
    profile.user.rep_points += 125;
    saveLocal();
    return { first_time: true, awarded: item.rewards, bundle: profile };
  }

  async function startOp(opId) {
    if (mode !== 'cloud') return { run_token: null };
    return api('/api/campaign/op/start', { method: 'POST', body: JSON.stringify({ op_id: opId }) });
  }

  async function completeOp(opId, score = 0, runToken = null, telemetry = null) {
    if (mode === 'cloud') {
      const res = await api('/api/campaign/op/complete', { method: 'POST', body: JSON.stringify({ op_id: opId, score, run_token: runToken || '', telemetry }) });
      profile = res.bundle;
      return res;
    }
    const op = opsData.find(o => o.op_id === opId);
    Object.entries(op.rewards).forEach(([k, v]) => { profile.user[k] = (profile.user[k] || 0) + v; });
    profile.user.rep_points += todayMutator.effect === 'bonus_rep' ? 225 : 150;
    saveLocal();
    return { awarded: op.rewards, bundle: profile };
  }

  async function upgradeStat(stat) {
    if (mode === 'cloud') {
      const res = await api('/api/garage/upgrade', { method: 'POST', body: JSON.stringify({ stat }) });
      profile = res.bundle;
      return res;
    }
    const map = { engine: ['engine_lv', 'nitro_cores'], nitro: ['nitro_lv', 'nitro_cores'], armor: ['armor_lv', 'scrap'], tires: ['tires_lv', 'scrap'], scope: ['scope_lv', 'cipher_keys'] };
    const [col, rare] = map[stat];
    const lv = profile.garage[col];
    if (lv >= 50) throw new Error('Stat already at max level 50');
    const coinCost = lv <= 10 ? (200 * lv * lv) : (20000 + (lv - 10) * 4200);
    const rareCost = lv <= 10 ? (lv >= 2 ? lv : 1) : (10 + Math.floor((lv - 10) / 2));
    if (profile.user.coins < coinCost) throw new Error(`Need ${coinCost} Coins`);
    if (profile.user[rare] < rareCost) throw new Error(`Need ${rareCost} ${rare}`);
    profile.user.coins -= coinCost;
    profile.user[rare] -= rareCost;
    profile.garage[col] = lv + 1;
    saveLocal();
    return { stat, new_level: lv + 1, bundle: profile };
  }

  async function carAction(carId, action = 'unlock') {
    if (mode === 'cloud') {
      const res = await api('/api/garage/car', { method: 'POST', body: JSON.stringify({ car_id: carId, action }) });
      profile = res.bundle;
      return res;
    }
    const spec = catalogData.vehicles.find(v => v.car_id === carId);
    const unlocked = profile.garage.unlocked_cars;
    if (action === 'equip' || unlocked.includes(carId)) {
      if (!unlocked.includes(carId)) throw new Error('Car not unlocked');
      profile.user.equipped_car = carId;
      profile.user.car_color = spec.default_color;
      saveLocal();
      return { equipped_car: carId, bundle: profile };
    }
    for (const [k, v] of Object.entries(spec.cost || {})) {
      if (v > 0 && (profile.user[k] || 0) < v) throw new Error(`Need ${v} ${k}`);
    }
    for (const [k, v] of Object.entries(spec.cost || {})) {
      if (v > 0) profile.user[k] -= v;
    }
    unlocked.push(carId);
    profile.user.equipped_car = carId;
    profile.user.car_color = spec.default_color;
    saveLocal();
    return { unlocked_car: carId, equipped_car: carId, bundle: profile };
  }

  async function weaponAction(weaponId, action = 'unlock') {
    if (mode === 'cloud') {
      const res = await api('/api/armory/weapon', { method: 'POST', body: JSON.stringify({ weapon_id: weaponId, action }) });
      profile = res.bundle;
      return res;
    }
    const spec = catalogData.weapons.find(w => w.weapon_id === weaponId);
    const unlocked = profile.garage.unlocked_weapons;
    if (action === 'equip' || unlocked.includes(weaponId)) {
      if (!unlocked.includes(weaponId)) throw new Error('Weapon not unlocked');
      profile.user.equipped_weapon = weaponId;
      saveLocal();
      return { equipped_weapon: weaponId, bundle: profile };
    }
    for (const [k, v] of Object.entries(spec.cost || {})) {
      if (v > 0 && (profile.user[k] || 0) < v) throw new Error(`Need ${v} ${k}`);
    }
    for (const [k, v] of Object.entries(spec.cost || {})) {
      if (v > 0) profile.user[k] -= v;
    }
    unlocked.push(weaponId);
    profile.user.equipped_weapon = weaponId;
    saveLocal();
    return { unlocked_weapon: weaponId, equipped_weapon: weaponId, bundle: profile };
  }

  async function claimDaily() {
    if (mode === 'cloud') {
      const res = await api('/api/daily/claim', { method: 'POST' });
      profile = res.bundle;
      return res;
    }
    const today = new Date().toISOString().slice(0, 10);
    if (profile.user.last_daily_claim === today) throw new Error('Daily check-in already claimed today!');
    const day = (profile.user.login_streak % 7) + 1;
    const entry = catalogData.daily_streak_rewards[day - 1];
    Object.entries(entry.rewards).forEach(([k, v]) => { profile.user[k] = (profile.user[k] || 0) + v; });
    profile.user.login_streak = day;
    profile.user.last_daily_claim = today;
    profile.user.rep_points += 75;
    saveLocal();
    return { day, label: entry.label, awarded: entry.rewards, bundle: profile };
  }

  async function buyJugaad() {
    if (mode === 'cloud') {
      const res = await api('/api/jugaad/boost', { method: 'POST' });
      profile = res.bundle;
      return res;
    }
    if (profile.user.coins < 100) throw new Error('Need 100 Coins for Kiran\'s Jugaad Boost');
    profile.user.coins -= 100;
    saveLocal();
    return { boost_active: true, bundle: profile };
  }

  async function bindReferral(refCode) {
    if (mode !== 'cloud') throw new Error('Start FastAPI backend to link Crew Referral Codes.');
    const res = await api('/api/referral/bind', { method: 'POST', body: JSON.stringify({ referral_code: refCode }) });
    profile = res.bundle;
    return res;
  }

  async function claimReferralTier(tier) {
    if (mode !== 'cloud') throw new Error('Start FastAPI backend to claim Crew Referral Tiers.');
    const res = await api('/api/referral/claim', { method: 'POST', body: JSON.stringify({ tier }) });
    profile = res.bundle;
    return res;
  }

  async function getLeaderboard() {
    if (mode === 'cloud') return api('/api/leaderboard');
    return {
      players: [
        { runner_name: profile.user.runner_name, home_city: profile.user.home_city, rep_points: profile.user.rep_points, equipped_car: profile.user.equipped_car },
        { runner_name: 'DriftKing_IN', home_city: 'Mumbai, IN', rep_points: 4820, equipped_car: 'monsoon_interceptor' },
        { runner_name: 'RioGhost', home_city: 'São Paulo, BR', rep_points: 4410, equipped_car: 'spectre_apex' },
        { runner_name: 'JakartaNitro', home_city: 'Jakarta, ID', rep_points: 3980, equipped_car: 'nomad_4x4' },
      ],
      cities: [
        { home_city: 'Mumbai, IN', active_runners: 184, avg_rep: 1420 },
        { home_city: 'Jakarta, ID', active_runners: 141, avg_rep: 1380 },
        { home_city: 'São Paulo, BR', active_runners: 129, avg_rep: 1350 },
        { home_city: 'Patna, IN', active_runners: 94, avg_rep: 1310 },
      ],
    };
  }

  async function openCrate() {
    if (mode === 'cloud') {
      const res = await api('/api/crate/open', { method: 'POST' });
      profile = res.bundle;
      return res;
    }
    if (profile.user.cipher_keys < 1) throw new Error('Need 1 Cipher Key');
    profile.user.cipher_keys -= 1;
    const roll = Math.random();
    let res = { label: '450 Gold Coins', rewards: { coins: 450 }, odds_pct: 40 };
    if (roll > 0.95) res = { label: '1 Rare Blueprint + 500 Coins', rewards: { blueprints: 1, coins: 500 }, odds_pct: 5 };
    else if (roll > 0.83) res = { label: '2 Syndicate Chips', rewards: { syndicate_chips: 2 }, odds_pct: 12 };
    else if (roll > 0.65) res = { label: '2 Nitro Cores + 200 Coins', rewards: { nitro_cores: 2, coins: 200 }, odds_pct: 18 };
    else if (roll > 0.40) res = { label: '5 Alloy Scrap + 150 Coins', rewards: { scrap: 5, coins: 150 }, odds_pct: 25 };
    Object.entries(res.rewards).forEach(([k, v]) => { profile.user[k] = (profile.user[k] || 0) + v; });
    saveLocal();
    return { reward_label: res.label, odds_pct: res.odds_pct, awarded: res.rewards, bundle: profile };
  }

  async function updateProfile(patch) {
    if (mode === 'cloud') { profile = await api('/api/me', { method: 'PATCH', body: JSON.stringify(patch) }); return profile; }
    Object.assign(profile.user, patch);
    saveLocal();
    return profile;
  }

  async function registerEmail(email, password, runnerName, homeCity, refCode) {
    const res = await api('/api/auth/register', { method: 'POST', body: JSON.stringify({ email, password, runner_name: runnerName, home_city: homeCity, referral_code: refCode || null }) });
    token = res.access_token; localStorage.setItem(TOKEN_KEY, token); profile = res.profile;
    return profile;
  }

  async function loginEmail(email, password) {
    const res = await api('/api/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) });
    token = res.access_token; localStorage.setItem(TOKEN_KEY, token); profile = res.profile;
    return profile;
  }

  async function generateTransferCode() {
    if (mode !== 'cloud') return { transfer_code: 'DEMO-8842', note: 'Start FastAPI backend for live cloud transfer codes.' };
    return api('/api/auth/transfer-code/generate', { method: 'POST' });
  }

  async function redeemTransferCode(code, email, password) {
    const res = await api('/api/auth/transfer-code/redeem', { method: 'POST', body: JSON.stringify({ code, email: email || null, password: password || null }) });
    token = res.access_token; localStorage.setItem(TOKEN_KEY, token); profile = res.profile;
    return profile;
  }

  async function createSquadCode() {
    if (mode === 'cloud') return (await api('/api/squad/create', { method: 'POST' })).room_code;
    return 'RR-' + Math.random().toString(36).slice(2, 6).toUpperCase();
  }


  async function getDailyOps() {
    if (mode === 'cloud') return api('/api/daily-ops');
    const ops = (catalogData && catalogData.daily_operations) || [];
    return { date: new Date().toISOString().slice(0, 10), operations: ops.map(o => Object.assign({ progress: 0, ready: false, claimed: false }, o)) };
  }

  async function claimDailyOp(opKey) {
    if (mode !== 'cloud') throw new Error('Connect FastAPI backend to claim Daily Ops!');
    const res = await api('/api/daily-ops/claim', { method: 'POST', body: JSON.stringify({ op_key: opKey }) });
    if (res.bundle) profile = res.bundle;
    return res;
  }

  async function startEndless(modeKind = 'endless_race') {
    if (mode !== 'cloud') return { run_token: null };
    return api('/api/endless/start', { method: 'POST', body: JSON.stringify({ mode_kind: modeKind }) });
  }

  async function completeEndless(modeKind, metricValue, score, runToken = null, telemetry = null) {
    if (mode === 'cloud') {
      const res = await api('/api/endless/complete', {
        method: 'POST',
        body: JSON.stringify({ mode_kind: modeKind, metric_value: metricValue, score, run_token: runToken || '', telemetry }),
      });
      if (res.bundle) profile = res.bundle;
      return res;
    }
    const rew = { coins: 350 + Math.min(2000, Math.floor(metricValue * 0.2)), scrap: 4 };
    Object.entries(rew).forEach(([k, v]) => { profile.user[k] = (profile.user[k] || 0) + v; });
    profile.user.rep_points += 180;
    saveLocal();
    return { mode_kind: modeKind, metric_value: metricValue, new_record: true, awarded: rew, rep_gained: 180, bundle: profile };
  }

  async function getEndlessLeaderboard() {
    if (mode === 'cloud') return api('/api/endless/leaderboard');
    return { endless_race: [], endless_siege: [] };
  }

  function haptic(style = 'light') {
    try {
      if (window.Telegram && window.Telegram.WebApp && window.Telegram.WebApp.HapticFeedback) {
        window.Telegram.WebApp.HapticFeedback.impactOccurred(style);
      } else if (navigator.vibrate) {
        navigator.vibrate(style === 'heavy' ? 40 : 15);
      }
    } catch {}
  }

  return {
    init, startRun, startOp, getCaptchaChallenge, openInFullBrowser, setTgBackHandler, getDailyOps, claimDailyOp, startEndless, completeEndless, getEndlessLeaderboard, isTelegramMiniApp: () => inTelegramMiniApp, verifyCaptchaChallenge, completePart, completeOp, discoverWorldItem, startHeist, completeHeist, loadChapter, claimSeasonWeek, claimTurfTribute, completeLiveWorldEvent, startLiveWorldEvent, upgradeStat, carAction, weaponAction, claimDaily, buyJugaad,
    bindReferral, claimReferralTier, getLeaderboard, openCrate, updateProfile,
    registerEmail, loginEmail, generateTransferCode, redeemTransferCode, createSquadCode, haptic,
    getProfile: () => profile,
    getMode: () => mode,
    getStage: (sid = 1, cid = 1) => (chaptersCache[cid] && chaptersCache[cid][sid]) || stagesById[sid],
    getSaga: () => year1Saga,
    getStageIds: () => Object.keys(stagesById).map(Number).sort((a,b)=>a-b),
    getOps: () => opsData,
    getRoadmap: () => roadmapData,
    getCatalog: () => catalogData,
    getOpenCity: () => openCityData,
    getHeists: () => heistsData,
    getMutator: () => todayMutator,
    getConfig: () => remoteConfig,
    getWsBase: () => API_BASE.replace(/^http/, 'ws'),
    getToken: () => token,
  };
})();
