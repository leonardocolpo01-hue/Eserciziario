// Quaderno di Analisi 1 — funziona offline dopo la prima apertura
const CACHE = 'quaderno-2fb3ef4a';
const FILES = ["./", "index.html", "katex.css", "katex.min.js", "freehand.js", "manifest.webmanifest", "icon-180.png", "icon-192.png", "icon-512.png", "data/A1.json", "data/A10.json", "data/A11.json", "data/A2.json", "data/A3.json", "data/A4.json", "data/A5.json", "data/A6.json", "data/A7.json", "data/A8.json", "data/A9.json", "data/B1.json", "data/B2.json", "data/B3.json", "data/B4.json", "data/B5.json", "data/B6.json", "data/B7.json", "data/B8.json", "data/INTRO.json", "data/index.json"];
self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(FILES)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k.startsWith('quaderno-') && k !== CACHE && k !== 'quaderno-fonts').map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET') return;
  if (u.hostname.endsWith('googleapis.com') || u.hostname.endsWith('gstatic.com')) {
    e.respondWith(caches.open('quaderno-fonts').then(c => c.match(e.request).then(r => r || fetch(e.request).then(n => { c.put(e.request, n.clone()); return n; }))));
    return;
  }
  if (u.origin !== location.origin) return;
  e.respondWith(caches.match(e.request, {ignoreSearch: true}).then(r => r || fetch(e.request).then(n => {
    if (n.ok) caches.open(CACHE).then(c => c.put(e.request, n.clone()));
    return n;
  })).catch(() => caches.match('index.html')));
});
