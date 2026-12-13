/**
 * TrialGlass v2.0.0 Privileged MV3 Background Service Worker (`extension/background.ts`).
 *
 * Privacy & Cross-Browser Isolation Architecture (`C2` / `M3`):
 * 1. Fetches and caches a single compact badge index (`/badge_index.json.br`, ~480 KB Brotli) inside the
 *    extension's privileged background context (`service_worker` on Chrome, `background.scripts` on Firefox)
 *    under `host_permissions: ["https://trialglass.org/*"]`.
 * 2. Eliminates 100% of content-script cross-origin fetches:
 *    - Zero host-page `Origin:` or `Referer:` headers ever reach the static CDN.
 *    - Bypasses strict host-page `Content-Security-Policy` (e.g., Firefox on `*.wikipedia.org`).
 *    - Eliminates multi-bucket fetch floods on citation-dense Wikipedia / review bibliographies.
 * 3. Persists `/badge_index.json.br` in `chrome.storage.local` (24-hour TTL) + background memory and NEVER
 *    caches transient fetch failures or falls back to per-page shard fetches (`0` per-page network requests).
 */

export const DEFAULT_SHARD_ORIGIN = "https://trialglass.org";
export const SHARD_ORIGIN_STORAGE_KEY = "trialglassShardOrigin";
const BADGE_INDEX_LOCAL_CACHE_KEY = "trialglassCachedBadgeIndexV2";
const BADGE_INDEX_TTL_MS = 24 * 60 * 60 * 1000;

export interface CompactBadgeEntry {
  pmid: string;
  nct_id: string;
  overall_badge: "RED" | "YELLOW" | "GREEN";
  outcome_status: string;
  sae_status: string;
  reg_sae: number;
  reg_deaths: number;
  outcome_headline: string;
  safety_headline: string;
}

export interface BadgeIndexPayload {
  schema_version: string;
  dataset_epoch?: string;
  entries: CompactBadgeEntry[];
  keys: Record<string, number>;
}

let cachedIndexOrigin: string | null = null;
let cachedIndexPayload: BadgeIndexPayload | null = null;
let inflightIndexPromise: Promise<BadgeIndexPayload | null> | null = null;

function sanitizeShardOrigin(rawOrigin: string | null | undefined): string | null {
  if (!rawOrigin || typeof rawOrigin !== "string") return null;
  const trimmed = rawOrigin.trim().replace(/\/+$/, "");
  if (
    !/^(?:https:\/\/[a-z0-9.-]+(?::\d+)?|http:\/\/(?:localhost|127\.0\.0\.1)(?::\d+)?)(?:\/[^\s?#]*)?$/i.test(trimmed)
  ) {
    return null;
  }
  return trimmed;
}

async function getConfiguredOrigin(): Promise<string> {
  // deno-lint-ignore no-explicit-any
  const g = globalThis as any;
  const extApi = g.browser ?? g.chrome;
  const area = extApi?.storage?.sync ?? extApi?.storage?.local;
  if (!area || typeof area.get !== "function") return DEFAULT_SHARD_ORIGIN;
  return new Promise((resolve) => {
    try {
      const maybePromise = area.get([SHARD_ORIGIN_STORAGE_KEY], (res: Record<string, unknown>) => {
        const clean = sanitizeShardOrigin(res?.[SHARD_ORIGIN_STORAGE_KEY] as string | undefined);
        resolve(clean ?? DEFAULT_SHARD_ORIGIN);
      });
      if (maybePromise && typeof maybePromise.then === "function") {
        maybePromise
          .then((res: Record<string, unknown>) => {
            const clean = sanitizeShardOrigin(res?.[SHARD_ORIGIN_STORAGE_KEY] as string | undefined);
            resolve(clean ?? DEFAULT_SHARD_ORIGIN);
          })
          .catch(() => resolve(DEFAULT_SHARD_ORIGIN));
      }
    } catch {
      resolve(DEFAULT_SHARD_ORIGIN);
    }
  });
}

async function readPersistedBadgeIndex(origin: string): Promise<BadgeIndexPayload | null> {
  // deno-lint-ignore no-explicit-any
  const area = ((globalThis as any).browser ?? (globalThis as any).chrome)?.storage?.local;
  if (!area || typeof area.get !== "function") return null;
  return new Promise((resolve) => {
    try {
      const parseStored = (res: Record<string, unknown>) => {
        const entry = res?.[BADGE_INDEX_LOCAL_CACHE_KEY] as
          | { origin?: string; savedAtMs?: number; payload?: BadgeIndexPayload }
          | undefined;
        if (
          entry &&
          entry.origin === origin &&
          typeof entry.savedAtMs === "number" &&
          Date.now() - entry.savedAtMs < BADGE_INDEX_TTL_MS &&
          entry.payload &&
          Array.isArray(entry.payload.entries) &&
          typeof entry.payload.keys === "object"
        ) {
          resolve(entry.payload);
          return;
        }
        resolve(null);
      };
      const maybePromise = area.get([BADGE_INDEX_LOCAL_CACHE_KEY], parseStored);
      if (maybePromise && typeof maybePromise.then === "function") {
        maybePromise.then(parseStored).catch(() => resolve(null));
      }
    } catch {
      resolve(null);
    }
  });
}

function persistBadgeIndex(origin: string, payload: BadgeIndexPayload): void {
  // deno-lint-ignore no-explicit-any
  const area = ((globalThis as any).browser ?? (globalThis as any).chrome)?.storage?.local;
  if (!area || typeof area.set !== "function") return;
  try {
    const maybePromise = area.set({
      [BADGE_INDEX_LOCAL_CACHE_KEY]: { origin, savedAtMs: Date.now(), payload },
    });
    if (maybePromise && typeof maybePromise.catch === "function") {
      maybePromise.catch(() => {});
    }
  } catch {
    // Ignore storage quota limits; in-memory `cachedIndexPayload` still serves the session
  }
}

async function loadBadgeIndex(origin: string): Promise<BadgeIndexPayload | null> {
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
        referrerPolicy: "no-referrer",
      });
      if (!resp.ok) {
        inflightIndexPromise = null;
        return null;
      }
      const payload = (await resp.json()) as BadgeIndexPayload;
      if (!payload || !Array.isArray(payload.entries) || typeof payload.keys !== "object") {
        inflightIndexPromise = null;
        return null;
      }
      cachedIndexPayload = payload;
      persistBadgeIndex(origin, payload);
      inflightIndexPromise = null;
      return payload;
    } catch {
      // Never cache transient network failures (`Pass B P2`)
      inflightIndexPromise = null;
      return null;
    }
  })();
  return inflightIndexPromise;
}

export async function handleBatchLookup(keys: string[]): Promise<{
  shardOrigin: string;
  matches: Record<string, CompactBadgeEntry>;
}> {
  const origin = await getConfiguredOrigin();
  const matches: Record<string, CompactBadgeEntry> = {};
  if (!Array.isArray(keys) || keys.length === 0) {
    return { shardOrigin: origin, matches };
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
  return { shardOrigin: origin, matches };
}

// Register MV3 runtime message & storage listeners
// deno-lint-ignore no-explicit-any
const g = globalThis as any;
const extApi = g.browser ?? g.chrome;

if (extApi?.storage?.onChanged?.addListener) {
  extApi.storage.onChanged.addListener((changes: Record<string, unknown>) => {
    if (SHARD_ORIGIN_STORAGE_KEY in changes) {
      cachedIndexOrigin = null;
      cachedIndexPayload = null;
      inflightIndexPromise = null;
      try {
        extApi?.storage?.local?.remove?.([BADGE_INDEX_LOCAL_CACHE_KEY]);
      } catch {
        // Ignore storage removal errors
      }
    }
  });
}

if (extApi?.runtime?.onMessage?.addListener) {
  extApi.runtime.onMessage.addListener(
    (
      msg: { type?: string; keys?: string[] },
      _sender: unknown,
      sendResponse: (resp: unknown) => void,
    ) => {
      if (msg && msg.type === "TRIALGLASS_BATCH_LOOKUP" && Array.isArray(msg.keys)) {
        handleBatchLookup(msg.keys)
          .then((res) => sendResponse(res))
          .catch(() => sendResponse({ shardOrigin: DEFAULT_SHARD_ORIGIN, matches: {} }));
        return true; // Keep message channel open for async response
      }
      return false;
    },
  );
}
