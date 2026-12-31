/* Service Worker for Patrick's Game Guides Hub (Walkthrough Offline Pack) */
const OFFLINE_CACHE = 'guide-offline-v1';

self.addEventListener('install', () => {
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((k) => k.startsWith('guide-offline-') && k !== OFFLINE_CACHE)
          .map((k) => caches.delete(k))
      )
    ).then(() => self.clients.claim())
  );
});

self.addEventListener('message', (event) => {
  const data = event.data || {};
  if (data.type === 'SKIP_WAITING') {
    self.skipWaiting();
  } else if (data.type === 'CLEAR_OFFLINE_CACHE') {
    event.waitUntil(
      caches.keys().then((keys) =>
        Promise.all(keys.filter((k) => k.startsWith('guide-offline-')).map((k) => caches.delete(k)))
      )
    );
  }
});

function isWalkthroughApi(pathname) {
  if (pathname === '/api/bootstrap') return true;
  return /^\/api\/games\/[a-z0-9_-]+(?:\/(?:stages\/[a-zA-Z0-9_-]+|dossier))?$/.test(pathname);
}

function isWalkthroughAsset(pathname) {
  if (pathname === '/manifest.webmanifest') return true;
  if (pathname.startsWith('/static/')) return true;
  return /^\/content\/[a-z0-9_-]+\/(?:assets|media)\/[^/]+$/.test(pathname);
}

async function fetchWithTimeout(request, timeoutMs = 3500) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    return await fetch(request, { signal: ctrl.signal });
  } finally {
    clearTimeout(timer);
  }
}

async function withOfflineHeader(resp) {
  const headers = new Headers(resp.headers);
  headers.set('X-Offline-Cache', '1');
  const buf = await resp.arrayBuffer();
  return new Response(buf, {
    status: resp.status,
    statusText: resp.statusText,
    headers,
  });
}

async function handleNavigate(request) {
  const cache = await caches.open(OFFLINE_CACHE);
  try {
    const resp = await fetchWithTimeout(request, 3500);
    // Respect live server auth redirects or errors when online
    if (resp.redirected || resp.status === 401 || resp.status === 303 || resp.status === 403) {
      return resp;
    }
    if (resp.status >= 500) {
      throw new Error('server_error');
    }
    if (resp.ok) {
      const existing = await cache.match('/');
      if (existing) {
        cache.put('/', resp.clone()).catch(() => {});
      }
    }
    return resp;
  } catch (_) {
    const cached = await cache.match('/');
    if (cached) return cached;
    return new Response(
      '<!DOCTYPE html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
      + '<title>离线模式 - Patrick 的冒险手札</title>'
      + '<body style="font-family:-apple-system,BlinkMacSystemFont,sans-serif;background:#f6f1e7;color:#27221b;padding:36px 20px;text-align:center;">'
      + '<h2>当前处于离线状态</h2><p style="color:#6d6457;max-width:360px;margin:12px auto;line-height:1.6;">尚未在本机缓存攻略离线包。请在连网后登录本站，点击首页「离线手札包」一键缓存全部攻略，登机后即可免联网打开。</p>'
      + '</body></html>',
      { status: 503, headers: { 'Content-Type': 'text/html; charset=utf-8' } }
    );
  }
}

async function handleWalkthroughApi(request, pathname) {
  const cache = await caches.open(OFFLINE_CACHE);
  try {
    const resp = await fetchWithTimeout(request, 3500);
    if (resp.status === 401 || resp.status === 403 || resp.status === 303 || resp.redirected) {
      return resp;
    }
    if (resp.status >= 500) {
      throw new Error('server_error');
    }
    if (resp.ok) {
      const existing = await cache.match(pathname);
      if (existing) {
        cache.put(pathname, resp.clone()).catch(() => {});
      }
    }
    return resp;
  } catch (_) {
    const cached = await cache.match(pathname);
    if (cached) {
      return withOfflineHeader(cached);
    }
    return new Response(
      JSON.stringify({ error: 'offline_not_cached', offline: true }),
      { status: 503, headers: { 'Content-Type': 'application/json; charset=utf-8', 'X-Offline-Cache': 'miss' } }
    );
  }
}

async function handleWalkthroughAsset(request) {
  const cache = await caches.open(OFFLINE_CACHE);
  const exact = await cache.match(request);
  if (exact) return exact;
  try {
    return await fetch(request);
  } catch (_) {
    const loose = await cache.match(request, { ignoreSearch: true });
    if (loose) return loose;
    return new Response('', { status: 503 });
  }
}

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET') return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  const p = url.pathname;
  // Never intercept auth, sync writes, video streams/range requests, or library endpoints
  if (
    p === '/login' ||
    p === '/login-bg.webp' ||
    p === '/login-bg.mp4' ||
    p === '/healthz' ||
    p === '/sw.js' ||
    p.endsWith('.mp4') ||
    p.endsWith('.webm') ||
    request.headers.has('range') ||
    p.startsWith('/api/login') ||
    p.startsWith('/api/logout') ||
    p.startsWith('/api/progress/') ||
    p.startsWith('/api/library') ||
    p.startsWith('/library-') ||
    p.startsWith('/ps-plus-covers/')
  ) {
    return;
  }

  if (request.mode === 'navigate' || p === '/' || p === '/index.html') {
    event.respondWith(handleNavigate(request));
    return;
  }

  if (isWalkthroughApi(p)) {
    event.respondWith(handleWalkthroughApi(request, p));
    return;
  }

  if (isWalkthroughAsset(p)) {
    event.respondWith(handleWalkthroughAsset(request));
  }
});
