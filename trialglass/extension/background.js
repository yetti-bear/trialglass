(() => {
  // trialglass/extension/background.ts
  var DEFAULT_SHARD_ORIGIN = "https://trialglass.org";
  var SHARD_ORIGIN_STORAGE_KEY = "trialglassShardOrigin";
  var BADGE_INDEX_LOCAL_CACHE_KEY = "trialglassCachedBadgeIndexV2";
  var BADGE_INDEX_TTL_MS = 24 * 60 * 60 * 1e3;
  var cachedIndexOrigin = null;
  var cachedIndexPayload = null;
  var inflightIndexPromise = null;
  function sanitizeShardOrigin(rawOrigin) {
    if (!rawOrigin || typeof rawOrigin !== "string") return null;
    const trimmed = rawOrigin.trim().replace(/\/+$/, "");
    if (!/^(?:https:\/\/[a-z0-9.-]+(?::\d+)?|http:\/\/(?:localhost|127\.0\.0\.1)(?::\d+)?)(?:\/[^\s?#]*)?$/i.test(trimmed)) {
      return null;
    }
    return trimmed;
  }
  async function getConfiguredOrigin() {
    const g2 = globalThis;
    const extApi2 = g2.browser ?? g2.chrome;
    const area = extApi2?.storage?.sync ?? extApi2?.storage?.local;
    if (!area || typeof area.get !== "function") return DEFAULT_SHARD_ORIGIN;
    return new Promise((resolve) => {
      try {
        const maybePromise = area.get([
          SHARD_ORIGIN_STORAGE_KEY
        ], (res) => {
          const clean = sanitizeShardOrigin(res?.[SHARD_ORIGIN_STORAGE_KEY]);
          resolve(clean ?? DEFAULT_SHARD_ORIGIN);
        });
        if (maybePromise && typeof maybePromise.then === "function") {
          maybePromise.then((res) => {
            const clean = sanitizeShardOrigin(res?.[SHARD_ORIGIN_STORAGE_KEY]);
            resolve(clean ?? DEFAULT_SHARD_ORIGIN);
          }).catch(() => resolve(DEFAULT_SHARD_ORIGIN));
        }
      } catch {
        resolve(DEFAULT_SHARD_ORIGIN);
      }
    });
  }
  async function readPersistedBadgeIndex(origin) {
    const area = (globalThis.browser ?? globalThis.chrome)?.storage?.local;
    if (!area || typeof area.get !== "function") return null;
    return new Promise((resolve) => {
      try {
        const parseStored = (res) => {
          const entry = res?.[BADGE_INDEX_LOCAL_CACHE_KEY];
          if (entry && entry.origin === origin && typeof entry.savedAtMs === "number" && Date.now() - entry.savedAtMs < BADGE_INDEX_TTL_MS && entry.payload && Array.isArray(entry.payload.entries) && typeof entry.payload.keys === "object") {
            resolve(entry.payload);
            return;
          }
          resolve(null);
        };
        const maybePromise = area.get([
          BADGE_INDEX_LOCAL_CACHE_KEY
        ], parseStored);
        if (maybePromise && typeof maybePromise.then === "function") {
          maybePromise.then(parseStored).catch(() => resolve(null));
        }
      } catch {
        resolve(null);
      }
    });
  }
  function persistBadgeIndex(origin, payload) {
    const area = (globalThis.browser ?? globalThis.chrome)?.storage?.local;
    if (!area || typeof area.set !== "function") return;
    try {
      const maybePromise = area.set({
        [BADGE_INDEX_LOCAL_CACHE_KEY]: {
          origin,
          savedAtMs: Date.now(),
          payload
        }
      });
      if (maybePromise && typeof maybePromise.catch === "function") {
        maybePromise.catch(() => {
        });
      }
    } catch {
    }
  }
  async function loadBadgeIndex(origin) {
    if (cachedIndexOrigin === origin && cachedIndexPayload) {
      return cachedIndexPayload;
    }
    if (cachedIndexOrigin === origin && inflightIndexPromise) {
      return inflightIndexPromise;
    }
    cachedIndexOrigin = origin;
    inflightIndexPromise = (async () => {
      const persisted = await readPersistedBadgeIndex(origin);
      if (persisted) {
        cachedIndexPayload = persisted;
        inflightIndexPromise = null;
        return persisted;
      }
      try {
        const resp = await fetch(`${origin}/badge_index.json.br`, {
          credentials: "omit",
          referrerPolicy: "no-referrer"
        });
        if (!resp.ok) {
          inflightIndexPromise = null;
          return null;
        }
        const payload = await resp.json();
        if (!payload || !Array.isArray(payload.entries) || typeof payload.keys !== "object") {
          inflightIndexPromise = null;
          return null;
        }
        cachedIndexPayload = payload;
        persistBadgeIndex(origin, payload);
        inflightIndexPromise = null;
        return payload;
      } catch {
        inflightIndexPromise = null;
        return null;
      }
    })();
    return inflightIndexPromise;
  }
  async function handleBatchLookup(keys) {
    const origin = await getConfiguredOrigin();
    const matches = {};
    if (!Array.isArray(keys) || keys.length === 0) {
      return {
        shardOrigin: origin,
        matches
      };
    }
    const index = await loadBadgeIndex(origin);
    if (index) {
      for (const k of keys) {
        const idx = index.keys[k];
        if (typeof idx === "number" && index.entries[idx]) {
          matches[k] = index.entries[idx];
        }
      }
    }
    return {
      shardOrigin: origin,
      matches
    };
  }
  var g = globalThis;
  var extApi = g.browser ?? g.chrome;
  if (extApi?.storage?.onChanged?.addListener) {
    extApi.storage.onChanged.addListener((changes) => {
      if (SHARD_ORIGIN_STORAGE_KEY in changes) {
        cachedIndexOrigin = null;
        cachedIndexPayload = null;
        inflightIndexPromise = null;
        try {
          extApi?.storage?.local?.remove?.([
            BADGE_INDEX_LOCAL_CACHE_KEY
          ]);
        } catch {
        }
      }
    });
  }
  if (extApi?.runtime?.onMessage?.addListener) {
    extApi.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
      if (msg && msg.type === "TRIALGLASS_BATCH_LOOKUP" && Array.isArray(msg.keys)) {
        handleBatchLookup(msg.keys).then((res) => sendResponse(res)).catch(() => sendResponse({
          shardOrigin: DEFAULT_SHARD_ORIGIN,
          matches: {}
        }));
        return true;
      }
      return false;
    });
  }
})();
