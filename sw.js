/* Пульс Альт — service worker (PWA). Кеширует оболочку приложения.
   Работает под GitHub Pages: scope = /-pulse-alt/.           */
const CACHE = 'pulsealt-v1';
const SHELL = [
  '/-pulse-alt/',
  '/-pulse-alt/app/',
  '/-pulse-alt/app_icon_v2_256.png'
];

self.addEventListener('install', function (event) {
  event.waitUntil(
    caches.open(CACHE).then(function (cache) {
      return cache.addAll(SHELL).catch(function (e) {
        // Продолжаем, даже если часть из снапшота не закешировалась
        console.warn('SW shell partial', e);
      });
    }).then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener('activate', function (event) {
  event.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.filter(function (k) { return k !== CACHE; }).map(function (k) { return caches.delete(k); }));
    }).then(function () { return self.clients.claim(); })
  );
});

self.addEventListener('fetch', function (event) {
  const url = new URL(event.request.url);
  // Не кешируем POST и API-запросы к бэкенду.
  if (event.request.method !== 'GET' || url.pathname.indexOf('/api/') !== -1) return;
  // Network-first для оболочки, cache-first для остального.
  event.respondWith(
    fetch(event.request).then(function (resp) {
      const copy = resp.clone();
      caches.open(CACHE).then(function (c) { return c.put(event.request, copy); }).catch(function () {});
      return resp;
    }).catch(function () {
      return caches.match(event.request).then(function (hit) {
        return hit || caches.match('/-pulse-alt/app/');
      });
    })
  );
});