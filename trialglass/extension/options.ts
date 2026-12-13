/**
 * TrialGlass MV3 Extension Options & Action Popup Controller (`extension/options.ts`).
 * Persists custom static shard origin URL (`https://trialglass.org`, R2 mirror, or localhost)
 * across Chrome (`chrome.storage`) and Firefox (`browser.storage`) with zero inline scripts.
 */

const DEFAULT_ORIGIN = "https://trialglass.org";
const STORAGE_KEY = "trialglassShardOrigin";

function validateOrigin(raw: string): string | null {
  const cleaned = raw.trim().replace(/\/+$/, "");
  if (
    !/^(?:https:\/\/[a-z0-9.-]+(?::\d+)?|http:\/\/(?:localhost|127\.0\.0\.1)(?::\d+)?)(?:\/[^\s?#]*)?$/i.test(cleaned)
  ) {
    return null;
  }
  return cleaned;
}

function getStorageArea(): {
  get: (key: string) => Promise<string | null>;
  set: (key: string, val: string) => Promise<void>;
} {
  // deno-lint-ignore no-explicit-any
  const g = globalThis as any;
  const extApi = g.browser ?? g.chrome;
  const area = extApi?.storage?.sync ?? extApi?.storage?.local;
  if (area && typeof area.get === "function" && typeof area.set === "function") {
    return {
      get: (key: string) =>
        new Promise((resolve) => {
          try {
            const p = area.get([key], (res: Record<string, unknown>) => {
              resolve((res?.[key] as string) ?? null);
            });
            if (p && typeof p.then === "function") {
              p.then((res: Record<string, unknown>) => resolve((res?.[key] as string) ?? null)).catch(() =>
                resolve(null)
              );
            }
          } catch {
            resolve(null);
          }
        }),
      set: (key: string, val: string) =>
        new Promise((resolve) => {
          try {
            const p = area.set({ [key]: val }, () => resolve());
            if (p && typeof p.then === "function") {
              p.then(() => resolve()).catch(() => resolve());
            }
          } catch {
            resolve();
          }
        }),
    };
  }
  // Fallback for standalone DOM testing inside Playwright without background service worker context
  let volatileFallback: string | null = null;
  return {
    get: (key: string) => Promise.resolve(g.__TRIALGLASS_EXT_TEST_STORAGE__?.[key] ?? volatileFallback),
    set: (key: string, val: string) => {
      volatileFallback = val;
      g.__TRIALGLASS_EXT_TEST_STORAGE__ = { ...(g.__TRIALGLASS_EXT_TEST_STORAGE__ ?? {}), [key]: val };
      return Promise.resolve();
    },
  };
}

async function initOptionsUi(): Promise<void> {
  const input = document.getElementById("shard-origin-input") as HTMLInputElement | null;
  const saveBtn = document.getElementById("save-origin-btn") as HTMLButtonElement | null;
  const resetBtn = document.getElementById("reset-origin-btn") as HTMLButtonElement | null;
  const statusEl = document.getElementById("origin-status") as HTMLElement | null;
  if (!input || !saveBtn || !resetBtn || !statusEl) return;

  const storage = getStorageArea();
  const current = (await storage.get(STORAGE_KEY)) ?? DEFAULT_ORIGIN;
  input.value = current;

  const showStatus = (msg: string, isError = false) => {
    statusEl.textContent = msg;
    statusEl.className = isError ? "status err" : "status";
  };

  saveBtn.addEventListener("click", async () => {
    const valid = validateOrigin(input.value);
    if (!valid) {
      showStatus("Enter a valid https:// shard origin URL (or http://localhost for local testing).", true);
      return;
    }
    input.value = valid;
    await storage.set(STORAGE_KEY, valid);
    showStatus(`Saved active shard origin: ${valid}`);
  });

  resetBtn.addEventListener("click", async () => {
    input.value = DEFAULT_ORIGIN;
    await storage.set(STORAGE_KEY, DEFAULT_ORIGIN);
    showStatus(`Reset to default shard origin: ${DEFAULT_ORIGIN}`);
  });
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => void initOptionsUi());
  } else {
    void initOptionsUi();
  }
}
