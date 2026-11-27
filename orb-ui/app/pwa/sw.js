// Ramalah PWA service worker — SOURCE copy (served as /pwa-sw.js, see public/pwa-sw.js).
// Offline shell only: caches the /pwa page + icon so the page opens when
// the laptop is asleep. Chat is never cached and never works offline —
// the page says so honestly instead of faking a reply.
const CACHE = 'zaky-pwa-v1';
const SHELL = ['/pwa', '/pwa-icon.svg', '/manifest.webmanifest'];
self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).catch(() => {}));
  self.skipWaiting();
});
self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))));
  self.clients.claim();
});
self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url);
  if (url.pathname.startsWith('/api/')) return; // never cache API calls
  if (e.request.method !== 'GET') return;
  e.respondWith(
    fetch(e.request).then((res) => {
      const copy = res.clone();
      caches.open(CACHE).then((c) => c.put(e.request, copy)).catch(() => {});
      return res;
    }).catch(() => caches.match(e.request).then((hit) => hit || caches.match('/pwa')))
  );
});
