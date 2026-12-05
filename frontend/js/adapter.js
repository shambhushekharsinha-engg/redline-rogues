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

  function initTelegramGuards() {
    const tg = window.Telegram && window.Telegram.WebApp;
    if (!tg) return;
    try {
      if (typeof tg.disableVerticalSwipes === 'function') tg.disableVerticalSwipes();
      tg.ready();
      tg.expand();
      if (tg.isVersionAtLeast && tg.isVersionAtLeast('8.0') && typeof tg.requestFullscreen === 'function') {
        tg.requestFullscreen();
      }
    } catch {}
  }

  async function init() {
    initTelegramGuards();
    let targetStage = 1;
    let targetPart = null;
    let squadFromUrl = null;
    const params = new URLSearchParams(window.location.search);
    const magicToken = params.get('token');
    if (params.get('stage')) targetStage = parseInt(params.get('stage'), 10) || 1;
    if (params.get('part')) targetPart = parseInt(params.get('part'), 10);
    if (params.get('squad')) squadFromUrl = params.get('squad');

    try {
      const [s1, s2, s3, s4, s5, ops, rm, cat] = await Promise.all([
        fetch('/shared/chapters/ch01_stage01_parts.json').then(r => r.json()),
        fetch('/shared/chapters/ch01_stage02_parts.json').then(r => r.json()),
        fetch('/shared/chapters/ch01_stage03_parts.json').then(r => r.json()),
        fetch('/shared/chapters/ch01_stage04_parts.json').then(r => r.json()),
        fetch('/shared/chapters/ch01_stage05_parts.json').then(r => r.json()),
        fetch('/shared/chapters/ch01_syndicate_ops.json').then(r => r.json()),
        fetch('/shared/chapters/roadmap.json').then(r => r.json()),
        fetch('/shared/catalog/vehicles_and_weapons.json').then(r => r.json()),
      ]);
      stagesById = { 1: s1, 2: s2, 3: s3, 4: s4, 5: s5 };
      opsData = ops.contracts || [];
      roadmapData = rm;
      catalogData = cat;
      const dayOrd = Math.floor(Date.now() / 86400000);
      todayMutator = cat.daily_mutators[dayOrd % cat.daily_mutators.length];
    } catch (e) { console.warn('Shared JSON load fallback:', e); }

    try {
      await api('/api/health');
      mode = 'cloud';
      remoteConfig = await api('/api/config');
      if (remoteConfig.today_mutator) todayMutator = remoteConfig.today_mutator;
      catalogData = await api('/api/catalog');

      if (magicToken) {
        const res = await api('/api/auth/magic-link', { method: 'POST', body: JSON.stringify({ token: magicToken }) });
        token = res.access_token;
        localStorage.setItem(TOKEN_KEY, token);
        profile = res.profile;
        targetStage = res.target_stage || targetStage;
        targetPart = res.target_part || targetPart;
        window.history.replaceState({}, '', window.location.pathname);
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
    } catch {
      mode = 'local';
      loadLocal();
    }

    return { mode, profile, stagesById, opsData, roadmapData, catalogData, todayMutator, remoteConfig, targetStage, targetPart, squadFromUrl };
  }

  async function startRun(stageId, partId) {
    if (mode !== 'cloud') return { run_token: null, seed: Math.floor(Math.random()*999999) };
    return api('/api/run/start', { method: 'POST', body: JSON.stringify({ stage_id: stageId, part_id: partId }) });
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

  async function completePart(stageId, partId, choiceId = null, score = 0, runToken = null, telemetry = null) {
    if (mode === 'cloud') {
      const res = await api('/api/campaign/part/complete', {
        method: 'POST',
        body: JSON.stringify({ chapter_id: 1, stage_id: stageId, part_id: partId, choice_id: choiceId, score, completed_via: 'web', run_token: runToken, telemetry }),
      });
      profile = res.bundle;
      return res;
    }
    const st = stagesById[stageId];
    const part = st.parts.find(p => p.part_id === partId);
    const already = profile.completed_parts.some(p => p.stage_id === stageId && p.part_id === partId);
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
    if (!already) profile.completed_parts.push({ chapter_id: 1, stage_id: stageId, part_id: partId, choice_id: choiceId, score, completed_via: 'web' });
    if (flagSet) profile.flags[flagSet] = '1';
    saveLocal();
    return { first_clear: !already, awarded: payout, rep_gained: repGain, outcome, flag_set: flagSet, bundle: profile };
  }

  async function completeOp(opId, score = 0) {
    if (mode === 'cloud') {
      const res = await api('/api/campaign/op/complete', { method: 'POST', body: JSON.stringify({ op_id: opId, score }) });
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
    const coinCost = 200 * lv * lv;
    const rareCost = lv >= 2 ? lv : 1;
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
    init, startRun, getCaptchaChallenge, verifyCaptchaChallenge, completePart, completeOp, upgradeStat, carAction, weaponAction, claimDaily, buyJugaad,
    bindReferral, claimReferralTier, getLeaderboard, openCrate, updateProfile,
    registerEmail, loginEmail, generateTransferCode, redeemTransferCode, createSquadCode, haptic,
    getProfile: () => profile,
    getMode: () => mode,
    getStage: (sid = 1) => stagesById[sid],
    getStageIds: () => Object.keys(stagesById).map(Number).sort((a,b)=>a-b),
    getOps: () => opsData,
    getRoadmap: () => roadmapData,
    getCatalog: () => catalogData,
    getMutator: () => todayMutator,
    getConfig: () => remoteConfig,
    getWsBase: () => API_BASE.replace(/^http/, 'ws'),
  };
})();
