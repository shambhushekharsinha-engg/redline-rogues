(function(global) {
  'use strict';

  const WORLD_SIZE = 6000;
  const HALF_WORLD = 3000;

  const BIOMES = [
    { id: 'harbor',  name: 'Harbor Bay Metro',      center: { x: 0,     z: 0 },     color: '#38bdf8', desc: 'Neon skyscrapers, coastal expressways, Gold Bank & street tuners' },
    { id: 'canyon',  name: 'Red Canyon Autobahn',   center: { x: -1650, z: -1350 }, color: '#f97316', desc: 'Sweeping red-rock desert highways, stunt canyons & outpost armory' },
    { id: 'glacier', name: 'Alpine Glacier Pass',   center: { x: 1550,  z: -1550 }, color: '#e0f2fe', desc: 'Snow-capped touge hairpins, pine forests & radar observatory' },
    { id: 'volcano', name: 'Volcanic Caldera Ring', center: { x: 1500,  z: 1450 },  color: '#ef4444', desc: 'Basalt lava ridges, industrial refineries & Blacklist death-ring' },
    { id: 'citadel', name: 'IGI Airfield & Citadel',center: { x: -1500, z: 1450 },  color: '#22c55e', desc: '500m fortified military airfield, watchtowers, CCTV & Syndicate Vault' }
  ];

  const WEAPONS = [
    { id: 0, name: 'COMBAT KNIFE',     short: 'KNIFE',  dmg: 45,  headMult: 2.0, rate: 0.36, range: 4.5,  mag: 999, spread: 0.0,   silenced: true,  auto: false, explosive: false, pellets: 1, reloadTime: 0.0,  soundRadius: 5 },
    { id: 1, name: 'SILENCED USP-45',  short: 'USP-S',  dmg: 32,  headMult: 2.6, rate: 0.22, range: 140,  mag: 15,  spread: 0.008, silenced: true,  auto: false, explosive: false, pellets: 1, reloadTime: 1.15, soundRadius: 14 },
    { id: 2, name: 'SPAS-12 SHOTGUN',  short: 'SPAS12', dmg: 18,  headMult: 1.8, rate: 0.68, range: 52,   mag: 8,   spread: 0.055, silenced: false, auto: false, explosive: false, pellets: 7, reloadTime: 1.85, soundRadius: 90 },
    { id: 3, name: 'VORTEX-47 CARBINE',short: 'VORTEX', dmg: 26,  headMult: 2.2, rate: 0.10, range: 210,  mag: 36,  spread: 0.015, silenced: false, auto: true,  explosive: false, pellets: 1, reloadTime: 1.55, soundRadius: 85 },
    { id: 4, name: 'L96A1 6x SNIPER',  short: 'SNIPER', dmg: 105, headMult: 3.0, rate: 1.05, range: 520,  mag: 6,   spread: 0.001, silenced: true,  auto: false, explosive: false, pellets: 1, reloadTime: 2.15, soundRadius: 22, scoped: true },
    { id: 5, name: 'HYDRA RPG-7',      short: 'RPG-7',  dmg: 220, headMult: 1.0, rate: 1.55, range: 320,  mag: 3,   spread: 0.005, silenced: false, auto: false, explosive: true,  pellets: 1, reloadTime: 2.45, soundRadius: 135 }
  ];

  const PAINTS = [
    { id: 'crimson',  name: 'Redline Red',    hex: 0xdc2626, css: '#dc2626' },
    { id: 'cobalt',   name: 'Cobalt GT',      hex: 0x2563eb, css: '#2563eb' },
    { id: 'obsidian', name: 'Stealth Carbon', hex: 0x18181b, css: '#18181b' },
    { id: 'pearl',    name: 'Glacier Pearl',  hex: 0xf1f5f9, css: '#cbd5e1' },
    { id: 'sunset',   name: 'McLaren Orange', hex: 0xf97316, css: '#f97316' },
    { id: 'gold',     name: 'Syndicate Gold', hex: 0xeab308, css: '#eab308' },
    { id: 'emerald',  name: 'Viper Emerald',  hex: 0x10b981, css: '#10b981' },
    { id: 'amethyst', name: 'Midnight Violet',hex: 0x7c3aed, css: '#7c3aed' },
    { id: 'cyan',     name: 'Aether Cyan',    hex: 0x06b6d4, css: '#06b6d4' },
    { id: 'rose',     name: 'Tokyo Rose',     hex: 0xe11d48, css: '#e11d48' },
    { id: 'bronze',   name: 'Canyon Bronze',  hex: 0xb45309, css: '#b45309' },
    { id: 'lime',     name: 'Acid Nitro',     hex: 0x84cc16, css: '#84cc16' }
  ];

  // 8 Walk-in Enterable Buildings across the 6km World
  const ENTERABLE_BUILDINGS = [
    { id: 'gunshop',    name: 'AMMO-NATION GUN SHOP',    x: 68,    z: -42,   w: 24, h: 9,  d: 20, color: 0xf97316, action: 'armory',  biome: 'harbor',  desc: 'Full tactical ammo, armor & grenade refill' },
    { id: 'safehouse',  name: 'ROGUE DOWNTOWN SAFEHOUSE',x: -72,   z: -42,   w: 26, h: 10, d: 22, color: 0x38bdf8, action: 'heal',    biome: 'harbor',  desc: 'Full HP restore, cloud save & rest' },
    { id: 'bank',       name: 'CENTRAL GOLD BANK VAULT', x: 148,   z: 118,   w: 34, h: 13, d: 28, color: 0xfacc15, action: 'heist',   biome: 'harbor',  desc: 'Crack the vault for +4,000 coins & 4★ SWAT chase' },
    { id: 'spraypay',   name: 'SPRAY-N-PAY AUTO TUNER',  x: -145,  z: 115,   w: 28, h: 10, d: 26, color: 0x22c55e, action: 'spray',   biome: 'harbor',  desc: 'Instantly clear Police Heat, repair & repaint car' },
    { id: 'canyon_arm', name: 'CANYON OUTPOST ARMORY',   x: -1620, z: -1320, w: 26, h: 9,  d: 22, color: 0xea580c, action: 'armory',  biome: 'canyon',  desc: 'Desert sniper cache & armor depot' },
    { id: 'glacier_ob', name: 'GLACIER RADAR STATION',   x: 1560,  z: -1520, w: 28, h: 11, d: 24, color: 0x0ea5e9, action: 'intel',   biome: 'glacier', desc: 'Satellite recon terminal & medbay' },
    { id: 'igi_bunker', name: 'IGI COMMAND BUNKER',      x: -1460, z: 1320,  w: 32, h: 10, d: 26, color: 0x16a34a, action: 'bunker',  biome: 'citadel', desc: 'Disable Airfield Alarm & loot heavy weapons' },
    { id: 'citadel_vt', name: 'AETHER SYNDICATE VAULT',  x: 1520,  z: 1420,  w: 32, h: 12, d: 26, color: 0xef4444, action: 'vault',   biome: 'volcano', desc: 'High-value Volcanic Syndicate reserve' }
  ];

  // 4 Long Multi-Kilometer Paved NFS Most Wanted Circuits
  const RACE_TRACKS = [
    {
      id: 'harbor_canyon',
      name: 'Harbor–Canyon Express (5.4 km)',
      weather: 'sunset',
      reward: 2200,
      points: [
        [0, 120], [0, -240], [-360, -520], [-880, -760], [-1420, -1080],
        [-1880, -1420], [-2080, -1020], [-1640, -640], [-1080, -320],
        [-520, 40], [-220, 240], [0, 120]
      ]
    },
    {
      id: 'glacier_touge',
      name: 'Midnight Glacier Touge (6.2 km)',
      weather: 'night',
      reward: 2800,
      points: [
        [240, -160], [640, -520], [1080, -960], [1540, -1380], [2020, -1720],
        [2180, -1240], [1760, -820], [1340, -540], [920, -180], [520, 120], [240, -160]
      ]
    },
    {
      id: 'volcano_blacklist',
      name: 'Volcanic Caldera Blacklist (7.0 km)',
      weather: 'storm',
      reward: 3500,
      points: [
        [220, 240], [680, 560], [1180, 920], [1680, 1260], [2160, 1680],
        [1940, 2120], [1360, 1980], [880, 1540], [460, 1080], [140, 620], [220, 240]
      ]
    },
    {
      id: 'world_cannonball',
      name: 'World Perimeter Cannonball (11.8 km)',
      weather: 'day',
      reward: 6500,
      points: [
        [0, -240], [-950, -880], [-1920, -1480], [-2100, -300], [-1850, 980],
        [-1180, 1820], [-120, 1950], [1120, 1860], [2050, 1380], [2140, 120],
        [1880, -1320], [880, -1680], [0, -980], [0, -240]
      ]
    }
  ];

  // Vehicle Catalog
  const VEHICLE_SPECS = [
    { type: 'hypercar',    name: 'APEX GT-R V12',       topSpeed: 315, accel: 46, handling: 2.9, hp: 160, color: 0xdc2626, isChopper: false },
    { type: 'interceptor', name: 'VORTEX MUSCLE V8',    topSpeed: 280, accel: 42, handling: 2.6, hp: 200, color: 0xf97316, isChopper: false },
    { type: 'superbike',   name: 'KAWASAKI HAYABUSA-X', topSpeed: 330, accel: 54, handling: 3.5, hp: 110, color: 0x06b6d4, isChopper: false },
    { type: 'police',      name: 'METRO INTERCEPTOR',   topSpeed: 295, accel: 45, handling: 2.8, hp: 190, color: 0x1e293b, isChopper: false, isPolice: true },
    { type: 'suv',         name: 'SWAT ARMORED ENFORCER',topSpeed: 235, accel: 34, handling: 2.2, hp: 360, color: 0x334155, isChopper: false },
    { type: 'convoy',      name: 'SYNDICATE GOLD CONVOY',topSpeed: 205, accel: 28, handling: 1.9, hp: 420, color: 0xeab308, isChopper: false },
    { type: 'chopper',     name: 'APACHE STRIKE CHOPPER',topSpeed: 270, accel: 44, handling: 2.4, hp: 340, color: 0x365314, isChopper: true }
  ];

  // Generate 50 Structured Chapters x 3 Parts (150 Operations x 3 Mastery Tiers = 450 Stars)
  const BOSS_NAMES = [
    'Razor Vane', 'Kira Voss', 'Dante Flux', 'Sgt. Krane', 'Nyx Sterling',
    'Viktor Kade', 'Zara Volt', 'Col. Draven', 'Axel Drift', 'Mireille Noir',
    'Jax Hollow', 'Viper Chen', 'Ronan Blaze', 'Elena Frost', 'Sable Thorne',
    'Major Steele', 'Kairo Blitz', 'Nadia Cross', 'Titus Iron', 'Lyra Chrome',
    'Cobra Riaz', 'Hector Slate', 'Sora Hayashi', 'Bane Vex', 'Onyx Mercer',
    'General Voss', 'Rico Nitro', 'Valkyrie', 'Maddox Ray', 'Kaelen Storm',
    'Siren Pulse', 'Gideon Ash', 'Taro Drift', 'Raven Locke', 'Vandal IX',
    'Baron Caldera', 'Nova Kestrel', 'Darius Pike', 'Yuki Zero', 'Spectre-7',
    'Warden Rook', 'Vespera', 'Torque Khan', 'Aegis Prime', 'Obsidian King',
    'Solaris Rex', 'Apex Ghost', 'Crimson Zero', 'Director Vance', 'THE REDLINE EMPEROR'
  ];

  const CHAPTER_THEMES = [
    'Midnight Signal', 'Dockyard Breakout', 'Neon Crossfire', 'Harbor Interceptor', 'Vault Blueprints',
    'Skyline Pursuit', 'Pier Ambush', 'Blackout Express', 'Metro Lockdown', 'Harbor Kingpin',
    'Red Dust Recon', 'Canyon Convoy', 'Mesa Sniper Nest', 'Sandstorm Drift', 'Outpost Sabotage',
    'Gorge Run', 'Solar Freight', 'Highway Heat', 'Scorpion Line', 'Canyon Warlord',
    'Frostbite Entry', 'Pine Ridge Watch', 'Glacier Touge', 'Frozen Frequency', 'Avalanche Escape',
    'Subzero Breach', 'Ice Lake Drag', 'Radar Blackout', 'Summit Raid', 'Whiteout Sovereign',
    'Obsidian Gate', 'Lava Ring Sprint', 'Refinery Meltdown', 'Ash Cloud Snipers', 'Magma Convoy',
    'Thermal Siege', 'Sulphur Drift', 'Crater Vault', 'Inferno Gauntlet', 'Caldera Tyrant',
    'Airfield Perimeter', 'Control Tower', 'Hangar 09 Breach', 'Chopper Hijack', 'Radar Dome',
    'Runway Zero', 'Citadel Outer Wall', 'Syndicate Bunker', 'Global Cannonball', 'Endgame Redline'
  ];

  const CHAPTERS = [];
  for (let i = 0; i < 50; i++) {
    const biomeIdx = Math.floor(i / 10);
    const biome = BIOMES[biomeIdx];
    const track = RACE_TRACKS[biomeIdx % RACE_TRACKS.length];
    const weathers = ['day', 'sunset', 'night', 'storm'];
    const weather = weathers[i % 4];
    const boss = BOSS_NAMES[i];
    CHAPTERS.push({
      id: i + 1,
      title: `CH.${String(i + 1).padStart(2, '0')} — ${CHAPTER_THEMES[i]}`,
      biomeId: biome.id,
      biomeName: biome.name,
      boss: boss,
      weather: weather,
      parts: [
        {
          part: 1,
          kind: 'igi',
          label: 'P1: IGI Stealth Recon',
          desc: `Infiltrate ${biome.name}, neutralize ${4 + Math.floor(i / 6)} tactical hostiles & disable security.`,
          targetKills: 4 + Math.floor(i / 6),
          reward: 900 + i * 75
        },
        {
          part: 2,
          kind: 'gta',
          label: 'P2: GTA Heist / Convoy Assault',
          desc: `Eliminate ${boss}'s armored squad (${5 + Math.floor(i / 5)} hostiles) & survive high-heat pursuit.`,
          targetKills: 5 + Math.floor(i / 5),
          reward: 1300 + i * 95
        },
        {
          part: 3,
          kind: 'nfs',
          label: `P3: NFS Boss Race vs ${boss}`,
          desc: `Beat ${boss} on ${track.name} (${weather.toUpperCase()}).`,
          trackId: track.id,
          reward: 1800 + i * 120
        }
      ]
    });
  }

  const DAILY_OPS = [
    { id: 'd_drift',   title: 'NFS Drift Master',     desc: 'Earn 4 drift boost streaks on highway circuits', target: 4, reward: 1200 },
    { id: 'd_head',    title: 'Project IGI Marksman', desc: 'Score 5 precision Headshots on hostiles',        target: 5, reward: 1500 },
    { id: 'd_hijack',  title: 'Grand Theft Rogue',    desc: 'Hijack 3 vehicles across the 6km world',         target: 3, reward: 1000 },
    { id: 'd_stunt',   title: 'Airborne Legend',      desc: 'Launch off 2 Stunt Mega-Ramps',                  target: 2, reward: 1100 },
    { id: 'd_convoy',  title: 'Syndicate Interceptor',desc: 'Destroy or rob a Cash Convoy / Bank Vault',      target: 1, reward: 2500 }
  ];

  const SYNDICATE_CONTRACTS = [
    {
      id: 'contract_harbor_purge',
      title: 'Harbor Pier Purge',
      biome: 'harbor',
      targetKills: 6,
      secondary: { type: 'headshots', target: 2, bonus: 650, label: 'Score 2+ Headshots' },
      reward: 1800,
      spawn: { x: 110, z: -85 },
      checkpoint: { x: 68, z: -42 }
    },
    {
      id: 'contract_canyon_ambush',
      title: 'Canyon Convoy Ambush',
      biome: 'canyon',
      targetKills: 8,
      secondary: { type: 'no_death', target: 1, bonus: 850, label: 'Zero Downed States' },
      reward: 2400,
      spawn: { x: -1620, z: -1320 },
      checkpoint: { x: -1600, z: -1300 }
    },
    {
      id: 'contract_citadel_blackout',
      title: 'Citadel Blackout',
      biome: 'citadel',
      targetKills: 10,
      secondary: { type: 'silenced_kills', target: 4, bonus: 1100, label: '4+ Silenced Eliminations' },
      reward: 3200,
      spawn: { x: -1460, z: 1320 },
      checkpoint: { x: -1480, z: 1350 }
    }
  ];

  global.GameData = {
    WORLD_SIZE, HALF_WORLD, BIOMES, WEAPONS, PAINTS,
    ENTERABLE_BUILDINGS, RACE_TRACKS, VEHICLE_SPECS, CHAPTERS, DAILY_OPS,
    SYNDICATE_CONTRACTS
  };
})(window);
