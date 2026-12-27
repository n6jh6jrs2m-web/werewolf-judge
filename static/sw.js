/**
 * Moonveil Werewolf Judge — Lightweight PWA Service Worker.
 * - Caches app shell (HTML, CSS, JS, SVG icons, manifest)
 * - Network-first for HTML navigation so updates land immediately
 * - Stale-while-revalidate for static assets
 * - NEVER caches /api/*, /ws, or /healthz
 */

const CACHE_NAME = 'moonveil-judge-v3';

const APP_SHELL = [
  '/',
  '/manifest.webmanifest',
  '/static/icon-192.svg',
  '/static/icon-512.svg',
  '/static/img/hero-bg.jpg',
  '/static/img/cards/back.jpg',
  '/static/css/tokens.css',
  '/static/css/base.css',
  '/static/css/components.css',
  '/static/js/icons.js',
  '/static/js/qr.js',
  '/static/js/audio.js',
  '/static/js/net.js',
  '/static/js/views_lobby.js',
  '/static/js/views_player.js',
  '/static/js/views_display.js',
  '/static/js/app.js',
];

function isBypassPath(pathname) {
  return (
    pathname.startsWith('/api/') ||
    pathname === '/ws' ||
    pathname.startsWith('/ws/') ||
    pathname === '/healthz' ||
    pathname === '/sw.js'
  );
}

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(CACHE_NAME)
      .then((cache) => cache.addAll(APP_SHELL).catch(() => {}))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((k) => k.startsWith('moonveil-judge-') && k !== CACHE_NAME)
            .map((k) => caches.delete(k))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;

  let url;
  try {
    url = new URL(req.url);
  } catch {
    return;
  }

  // Only handle same-origin HTTP(S) GET requests
  if (url.origin !== self.location.origin) return;
  if (isBypassPath(url.pathname)) return;

  const isHtmlNav =
    req.mode === 'navigate' ||
    (req.headers.get('accept') || '').includes('text/html') ||
    url.pathname === '/' ||
    url.pathname === '/display';

  if (isHtmlNav) {
    // Network-first for HTML so new deployments are picked up right away
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (res && res.ok) {
            const copy = res.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put('/', copy)).catch(() => {});
          }
          return res;
        })
        .catch(() => caches.match(req).then((hit) => hit || caches.match('/')))
    );
    return;
  }

  // Stale-while-revalidate for static assets (CSS, JS, SVG, manifest)
  if (url.pathname.startsWith('/static/') || url.pathname === '/manifest.webmanifest') {
    event.respondWith(
      caches.open(CACHE_NAME).then(async (cache) => {
        const cached = await cache.match(req);
        const networkPromise = fetch(req)
          .then((res) => {
            if (res && res.ok) {
              cache.put(req, res.clone()).catch(() => {});
            }
            return res;
          })
          .catch(() => cached);
        return cached || networkPromise;
      })
    );
  }
});
