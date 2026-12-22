const CACHE_PREFIX = 'otaku-zone-';
const CACHE_NAME = 'otaku-zone-v2';

const APP_SHELL = [
  '/',
  '/index.html',
  '/manifest.json',
  '/firebase-config.js',
  '/css/style.css',
  '/js/app.js',
  '/assets/favicon-64.png',
  '/assets/icon-192.png',
  '/assets/icon-512.png',
  '/assets/logo-dark.webp',
  '/assets/logo-light.webp',
];

function offlineResponse() {
  return new Response('Offline and not cached', {
    status: 503,
    statusText: 'Service Unavailable',
    headers: { 'Content-Type': 'text/plain; charset=utf-8' },
  });
}

// The feed uses a timestamp query parameter only to bypass intermediary HTTP
// caches. It is not part of the identity of the underlying JSON resource.
function cacheKeyForRequest(request) {
  const url = new URL(request.url);
  if (url.pathname.startsWith('/data/') && url.pathname.endsWith('.json')) {
    url.searchParams.delete('t');
  }
  return url.href;
}

self.addEventListener('install', (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE_NAME);
    const results = await Promise.allSettled(
      APP_SHELL.map((url) => cache.add(url))
    );

    // The HTML shell is essential; optional assets can be fetched later.
    const shell = await cache.match('/index.html');
    if (!shell) {
      const failed = results.findIndex((result) => result.status === 'rejected');
      throw new Error(`App shell install failed (asset index: ${failed})`);
    }

    await self.skipWaiting();
  })());
});

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(
      keys
        .filter((key) => key.startsWith(CACHE_PREFIX) && key !== CACHE_NAME)
        .map((key) => caches.delete(key))
    );
    await self.clients.claim();
  })());
});

async function networkFirst(request) {
  const cacheKey = cacheKeyForRequest(request);
  try {
    const response = await fetch(request);
    if (response && response.ok && response.type === 'basic') {
      try {
        const cache = await caches.open(CACHE_NAME);
        await cache.put(cacheKey, response.clone());
      } catch {
        // A cache write failure must not discard a successful network response.
      }
    }
    return response;
  } catch {
    try {
      const cache = await caches.open(CACHE_NAME);
      const cached = await cache.match(cacheKey);
      if (cached) return cached;
      if (request.mode === 'navigate') {
        const shell = await cache.match('/index.html');
        if (shell) return shell;
      }
    } catch {
      // Fall through to a clear offline response.
    }
    return offlineResponse();
  }
}

function staleWhileRevalidate(request, event) {
  const cachedPromise = caches.open(CACHE_NAME)
    .then((cache) => cache.match(request));

  // Fetch independently of Cache Storage: a cache-open failure must not block
  // a perfectly good online response.
  const networkPromise = fetch(request).then(async (response) => {
    if (response && response.ok && response.type === 'basic') {
      try {
        const cache = await caches.open(CACHE_NAME);
        await cache.put(request, response.clone());
      } catch {
        // Keep the network response even if storage is unavailable.
      }
    }
    return response;
  });

  // Keep the refresh alive even when a cached response is returned immediately.
  event.waitUntil(networkPromise.then(() => undefined, () => undefined));

  return cachedPromise
    .then((cached) => cached || networkPromise)
    .catch(() => networkPromise)
    .catch(() => offlineResponse());
}

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET') return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  const isHtml = request.mode === 'navigate' || url.pathname.endsWith('.html');
  const isData = url.pathname.startsWith('/data/') && url.pathname.endsWith('.json');

  if (isHtml || isData) {
    event.respondWith(networkFirst(request));
  } else {
    event.respondWith(staleWhileRevalidate(request, event));
  }
});
