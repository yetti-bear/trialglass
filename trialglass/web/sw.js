/**
 * TrialGlass Offline-Only Service Worker Fetch Firewall (`AGENTS.md` Rule 2.3 Phase 1).
 *
 * 1. Hard-blocks (`403`) any page/worker fetch intercepted by the Service Worker targeting an external origin
 *    (`url.origin !== self.location.origin`), blocking application-level cross-origin leaks (note: browser/CDN
 *    transport-layer headers such as Cloudflare zone `NEL`/`Report-To` operate outside Service Worker scope, as
 *    disclosed in `/privacy`).
 * 2. Build-stamped `CACHE_NAME` (`build_pages_dist.py` injects exact content hash) deletes all stale
 *    `trialglass-airgap-*` caches on `activate` and scopes all `cache.match` lookups strictly to `CACHE_NAME` (`B10`).
 * 3. Uses Network-First with offline `CACHE_NAME` fallback (`/` shell) for HTML documents and `catalog_summary.json.br`,
 *    and Cache-First within `CACHE_NAME` for immutable hashed `/assets/*` and `?e=<dataset_epoch>` `.json.br` shards.
 */

const CACHE_NAME = "trialglass-airgap-dev";
const CORE_SHELL = [
  "/",
  "/manifest.webmanifest",
  "/assets/app.bundle.js",
  "/assets/pdf.min.mjs",
  "/assets/pdf.worker.min.mjs",
];

const NETWORK_FIRST_PATHS = new Set([
  "/",
  "/index.html",
  "/privacy",
  "/privacy.html",
  "/catalog_summary.json.br",
  "/manifest.webmanifest",
]);

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(CORE_SHELL)).then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((key) => key.startsWith("trialglass-airgap-") && key !== CACHE_NAME)
          .map((staleKey) => caches.delete(staleKey)),
      ),
    ).then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const reqUrl = new URL(event.request.url);

  // Hard Fetch Firewall: strictly forbid any cross-origin egress!
  if (reqUrl.origin !== self.location.origin) {
    event.respondWith(
      new Response("Blocked by TrialGlass Service Worker Same-Origin Fetch Firewall", {
        status: 403,
        statusText: "AirGapFirewallBlocked",
      }),
    );
    return;
  }

  if (event.request.method !== "GET") {
    return;
  }

  const isHtmlNavigation = event.request.mode === "navigate" || NETWORK_FIRST_PATHS.has(reqUrl.pathname);

  if (isHtmlNavigation) {
    event.respondWith(
      fetch(event.request)
        .then((networkResp) => {
          if (networkResp && networkResp.status === 200 && !networkResp.redirected) {
            const clone = networkResp.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(event.request, clone));
          }
          return networkResp;
        })
        .catch(async () => {
          const cache = await caches.open(CACHE_NAME);
          const exact = await cache.match(event.request);
          if (exact) return exact;
          return (await cache.match("/")) || Response.error();
        }),
    );
    return;
  }

  // Peer-review `/reg_shard/` buckets stay exclusively in volatile JS RAM (`Pass B1 P2`: never persisted in CacheStorage)
  if (reqUrl.pathname.startsWith("/reg_shard/")) {
    event.respondWith(fetch(event.request));
    return;
  }

  event.respondWith(
    caches.open(CACHE_NAME).then(async (cache) => {
      const cached = await cache.match(event.request);
      if (cached) return cached;
      const networkResp = await fetch(event.request);
      if (networkResp && networkResp.status === 200 && !networkResp.redirected) {
        cache.put(event.request, networkResp.clone());
      }
      return networkResp;
    }),
  );
});
