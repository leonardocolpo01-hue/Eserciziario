// Quaderno — funziona offline dopo la prima apertura.
// L'app è in cache con una versione; i dati delle materie si aggiornano in sottofondo.
const VERSION = '__VERSION__';
const CORE = 'quaderno-core-' + VERSION;
const DATA = 'quaderno-data';
const FILES = ['./', 'index.html', 'katex.css', 'katex.min.js', 'freehand.js', 'marked.js', 'manifest.webmanifest', 'icon-180.png', 'icon-192.png', 'icon-512.png', 'materie/index.json'];

self.addEventListener('install', e => {
  // cache: 'reload' = scarica sempre i file nuovi dal sito, mai una copia vecchia rimasta nel browser
  e.waitUntil(caches.open(CORE).then(c => c.addAll(FILES.map(f => new Request(f, {cache: 'reload'})))).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k.startsWith('quaderno-') && k !== CORE && k !== DATA && k !== 'quaderno-fonts' && k !== 'quaderno-pdfjs').map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const req = e.request; if (req.method !== 'GET') return;
  const u = new URL(req.url);
  if (u.hostname.endsWith('googleapis.com') || u.hostname.endsWith('gstatic.com')) {
    e.respondWith(caches.open('quaderno-fonts').then(c => c.match(req).then(r => r || fetch(req).then(n => { c.put(req, n.clone()); return n; }))));
    return;
  }
  if (u.origin !== location.origin) return;
  if (u.pathname.includes('/pdfjs/')) {   // visualizzatore PDF: scaricato la prima volta che apri un PDF, poi resta offline
    e.respondWith(caches.open('quaderno-pdfjs').then(c => c.match(req).then(r => r || fetch(req).then(n => { if (n.ok) c.put(req, n.clone()); return n; }))));
    return;
  }
  if (u.pathname.endsWith('.enc') || u.pathname.includes('/pdf/')) return;   // PDF del corso: sempre dal sito, mai copie vecchie   // PDF cifrati: si scaricano una volta e l'app li tiene già, inutile duplicarli in cache
  const isData = u.pathname.includes('/materie/');
  const isPage = req.mode === 'navigate' || u.pathname.endsWith('/') || u.pathname.endsWith('index.html');
  if (isPage) {   // la pagina dell'app: prima la versione nuova dal sito (se c'è rete entro 4 s), la copia salvata solo offline
    e.respondWith((async () => {
      const c = await caches.open(CORE);
      try {
        const n = await Promise.race([fetch(req, {cache: 'no-store'}), new Promise((_, rej) => setTimeout(() => rej(new Error('lento')), 4000))]);
        if (n && n.ok) { c.put('index.html', n.clone()); return n; }
      } catch (err) {}
      return (await c.match('index.html')) || (await caches.match(req, {ignoreSearch: true})) || fetch(req);
    })());
    return;
  }
  if (!isData) {   // app: prima la cache della versione
    e.respondWith(caches.match(req, {ignoreSearch: true}).then(r => r || fetch(req)).catch(() => caches.match('index.html')));
    return;
  }
  // dati delle materie: risposta subito dalla cache, aggiornamento in sottofondo
  e.respondWith(caches.open(DATA).then(async c => {
    const hit = await c.match(req, {ignoreSearch: true});
    const net = fetch(req).then(n => { if (n.ok) c.put(req, n.clone()); return n; }).catch(() => null);
    if (hit) { e.waitUntil(net); return hit; }
    return (await net) || new Response('{}', {status: 503, headers: {'Content-Type': 'application/json'}});
  }));
});
