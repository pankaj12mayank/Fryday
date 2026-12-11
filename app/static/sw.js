/* Fryday service worker: offline app shell + read-through API cache. */
const VERSION = "fryday-v7";
const SHELL_CACHE = `${VERSION}-shell`;
const API_CACHE = `${VERSION}-api`;
const SHELL = [
  "/",
  "/static/index.html",
  "/static/css/fonts.css",
  "/static/css/tokens.css",
  "/static/css/components.css",
  "/static/js/app.js",
  "/static/js/core.js",
  "/static/js/api.js",
  "/static/js/offline.js",
  "/static/js/theme-init.js",
  "/static/favicon.svg",
  "/static/manifest.json",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(SHELL_CACHE)
      .then((cache) => cache.addAll(SHELL))
      .catch(() => undefined)
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((key) => !key.startsWith(VERSION)).map((key) => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

function tokenKey(request) {
  const auth = request.headers.get("authorization") || "anonymous";
  let hash = 5381;
  for (let i = 0; i < auth.length; i += 1) hash = ((hash << 5) + hash + auth.charCodeAt(i)) >>> 0;
  return hash.toString(36);
}

function apiCacheRequest(request) {
  const url = new URL(request.url);
  url.searchParams.set("__fryday_user", tokenKey(request));
  return new Request(url.toString(), { method: "GET" });
}

async function trimCache(name, maxEntries) {
  const cache = await caches.open(name);
  const keys = await cache.keys();
  if (keys.length > maxEntries) {
    await Promise.all(keys.slice(0, keys.length - maxEntries).map((key) => cache.delete(key)));
  }
}

async function networkFirst(request, cacheName, fallback) {
  const cache = await caches.open(cacheName);
  try {
    const response = await fetch(request);
    if (response && response.ok) {
      cache.put(request, response.clone()).then(() => trimCache(cacheName, cacheName === API_CACHE ? 120 : 60));
    }
    return response;
  } catch (err) {
    const cached = await cache.match(request);
    if (cached) return cached;
    if (fallback) {
      const shell = await caches.open(SHELL_CACHE);
      const shellHit = await shell.match(fallback);
      if (shellHit) return shellHit;
    }
    throw err;
  }
}

async function cacheFirst(request) {
  const cache = await caches.open(SHELL_CACHE);
  const cached = await cache.match(request);
  if (cached) {
    fetch(request)
      .then((response) => {
        if (response && response.ok) cache.put(request, response.clone());
      })
      .catch(() => undefined);
    return cached;
  }
  const response = await fetch(request);
  if (response && response.ok && new URL(request.url).origin === self.location.origin) {
    cache.put(request, response.clone());
  }
  return response;
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  if (request.mode === "navigate") {
    event.respondWith(networkFirst(request, SHELL_CACHE, "/"));
    return;
  }

  if (url.pathname.startsWith("/api/")) {
    // Never cache auth mutations or streaming downloads; GET reads are enough.
    if (url.pathname.endsWith("/download") || url.pathname.includes("/backups/")) return;
    const cacheRequest = apiCacheRequest(request);
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response && response.ok) {
            caches.open(API_CACHE).then((cache) => {
              cache.put(cacheRequest, response.clone()).then(() => trimCache(API_CACHE, 120));
            });
          }
          return response;
        })
        .catch(async () => {
          const cache = await caches.open(API_CACHE);
          const cached = await cache.match(cacheRequest);
          if (cached) return cached;
          return new Response(JSON.stringify({ detail: "You are offline and this view is not cached yet." }), {
            status: 503,
            headers: { "Content-Type": "application/json" },
          });
        })
    );
    return;
  }

  if (url.pathname.startsWith("/static/") || url.pathname === "/favicon.ico") {
    // Code and styles are network-first so a deploy applies on the next load;
    // the cache still keeps the app working offline. Images/fonts stay cache-first.
    const isCode = /\.(js|css)$/.test(url.pathname);
    event.respondWith(isCode ? networkFirst(request, SHELL_CACHE) : cacheFirst(request));
  }
});
