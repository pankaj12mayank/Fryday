/* Fryday service worker: offline app shell + read-through API cache. */
const VERSION = "fryday-v9";
const SHELL_CACHE = `${VERSION}-shell`;
const RUNTIME_CACHE = `${VERSION}-runtime`;
const API_CACHE = `${VERSION}-api`;

// Keep this list in sync with the real module graph: tests/test_pwa_assets.py
// fails when an imported module is missing here.
const PRECACHE = [
  "/",
  "/static/index.html",
  "/static/css/fonts.css",
  "/static/css/tokens.css",
  "/static/css/components.css",
  "/static/js/theme-init.js",
  "/static/vendor/chart.umd.min.js",
  "/static/js/app.js",
  "/static/js/api.js",
  "/static/js/core.js",
  "/static/js/offline.js",
  "/static/js/command_palette.js",
  "/static/js/views/admin.js",
  "/static/js/views/admin_legacy.js",
  "/static/js/views/challenge_ui.js",
  "/static/js/views/daily_monitor.js",
  "/static/js/views/employee_dashboard.js",
  "/static/js/views/employees.js",
  "/static/js/views/hr_dashboard.js",
  "/static/js/views/hr_evaluations.js",
  "/static/js/views/hubs.js",
  "/static/js/views/monthly_eval.js",
  "/static/js/views/my_eod.js",
  "/static/js/views/overview.js",
  "/static/js/views/pmo_dashboard.js",
  "/static/js/views/pmo_evaluations.js",
  "/static/js/views/reports.js",
  "/static/js/views/tasks.js",
  "/static/js/views/team_analytics.js",
  "/static/js/views/today.js",
  "/static/js/views/uploads.js",
  "/static/fonts/plus-jakarta-sans-400.woff2",
  "/static/fonts/plus-jakarta-sans-500.woff2",
  "/static/fonts/plus-jakarta-sans-600.woff2",
  "/static/fonts/plus-jakarta-sans-700.woff2",
  "/static/fonts/plus-jakarta-sans-800.woff2",
  "/static/fonts/space-grotesk-500.woff2",
  "/static/fonts/space-grotesk-700.woff2",
  "/static/favicon.svg",
  "/static/favicon.ico",
  "/static/apple-touch-icon.png",
  "/static/icon-192.png",
  "/static/icon-512.png",
  "/static/manifest.json",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(SHELL_CACHE);
      // Cache entries one by one: a single missing file must not leave the
      // whole shell precache empty, but failures are reported, not hidden.
      const results = await Promise.allSettled(PRECACHE.map((url) => cache.add(url)));
      const failed = results.filter((result) => result.status === "rejected").length;
      if (failed) console.warn(`Fryday SW: ${failed}/${PRECACHE.length} shell files failed to precache.`);
      await self.skipWaiting();
    })()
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

self.addEventListener("message", (event) => {
  if (event.data?.type === "fryday:purge-api-cache") {
    event.waitUntil(caches.delete(API_CACHE));
  }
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

async function networkFirst(request, cacheName, fallbackPath) {
  const cache = await caches.open(cacheName);
  try {
    const response = await fetch(request);
    if (response && response.ok) {
      const copy = response.clone();
      cache
        .put(request, copy)
        .then(() => trimCache(cacheName, 40))
        .catch(() => undefined);
    }
    return response;
  } catch (err) {
    const cached = await cache.match(request);
    if (cached) return cached;
    const shell = await caches.open(SHELL_CACHE);
    const shellCached = await shell.match(request);
    if (shellCached) return shellCached;
    if (fallbackPath) {
      const shell = await caches.open(SHELL_CACHE);
      const shellHit = await shell.match(fallbackPath);
      if (shellHit) return shellHit;
    }
    throw err;
  }
}

async function handleApi(request) {
  const cache = await caches.open(API_CACHE);
  const cacheRequest = apiCacheRequest(request);
  try {
    const response = await fetch(request);
    if (response && response.ok) {
      // Clone synchronously, before the page consumes the body.
      const copy = response.clone();
      cache
        .put(cacheRequest, copy)
        .then(() => trimCache(API_CACHE, 120))
        .catch(() => undefined);
    }
    return response;
  } catch {
    const cached = await cache.match(cacheRequest);
    if (cached) return cached;
    return new Response(JSON.stringify({ detail: "You are offline and this view is not cached yet." }), {
      status: 503,
      headers: { "Content-Type": "application/json" },
    });
  }
}

async function cacheFirst(request) {
  const runtime = await caches.open(RUNTIME_CACHE);
  const shell = await caches.open(SHELL_CACHE);
  const cached = (await runtime.match(request)) || (await shell.match(request));
  const network = fetch(request)
    .then((response) => {
      if (response && response.ok) {
        runtime
          .put(request, response.clone())
          .then(() => trimCache(RUNTIME_CACHE, 80))
          .catch(() => undefined);
      }
      return response;
    })
    .catch(() => undefined);
  if (cached) return cached;
  const fresh = await network;
  if (fresh) return fresh;
  throw new Error("Asset unavailable offline");
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  if (request.mode === "navigate") {
    event.respondWith(networkFirst(request, RUNTIME_CACHE, "/"));
    return;
  }

  if (url.pathname.startsWith("/api/")) {
    // Never cache downloads or backup archives; GET reads are enough.
    if (url.pathname.endsWith("/download") || url.pathname.includes("/backups/")) return;
    event.respondWith(handleApi(request));
    return;
  }

  if (url.pathname.startsWith("/static/") || url.pathname === "/favicon.ico") {
    // Code and styles are network-first so a deploy applies on the next load;
    // images and fonts stay cache-first.
    const isCode = /\.(js|css)$/.test(url.pathname);
    event.respondWith(isCode ? networkFirst(request, RUNTIME_CACHE, null) : cacheFirst(request));
  }
});
