const CACHE_NAME = 'redline-rogues-v15-shell';
const ASSETS = [
  './',
  './index.html',
  './css/style.css',
  './assets/manifest.json',
  './js/audio.js',
  './js/textures.js',
  './js/asset_loader.js',
  './js/data.js',
  './js/streaming.js',
  './js/world.js',
  './js/entities.js',
  './js/controls.js',
  './js/missions.js',
  './js/cloud_sync.js',
  './js/engine.js'
];
self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE_NAME).then(c => c.addAll(ASSETS)).catch(() => {}));
  self.skipWaiting();
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE_NAME).map(k => caches.delete(k)))));
  self.clients.claim();
});
self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET' || e.request.url.includes('/api/')) return;
  e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));
});
