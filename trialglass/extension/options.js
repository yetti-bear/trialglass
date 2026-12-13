(() => {
  // trialglass/extension/options.ts
  var DEFAULT_ORIGIN = "https://trialglass.org";
  var STORAGE_KEY = "trialglassShardOrigin";
  function validateOrigin(raw) {
    const cleaned = raw.trim().replace(/\/+$/, "");
    if (!/^(?:https:\/\/[a-z0-9.-]+(?::\d+)?|http:\/\/(?:localhost|127\.0\.0\.1)(?::\d+)?)(?:\/[^\s?#]*)?$/i.test(cleaned)) {
      return null;
    }
    return cleaned;
  }
  function getStorageArea() {
    const g = globalThis;
    const extApi = g.browser ?? g.chrome;
    const area = extApi?.storage?.sync ?? extApi?.storage?.local;
    if (area && typeof area.get === "function" && typeof area.set === "function") {
      return {
        get: (key) => new Promise((resolve) => {
          try {
            const p = area.get([
              key
            ], (res) => {
              resolve(res?.[key] ?? null);
            });
            if (p && typeof p.then === "function") {
              p.then((res) => resolve(res?.[key] ?? null)).catch(() => resolve(null));
            }
          } catch {
            resolve(null);
          }
        }),
        set: (key, val) => new Promise((resolve) => {
          try {
            const p = area.set({
              [key]: val
            }, () => resolve());
            if (p && typeof p.then === "function") {
              p.then(() => resolve()).catch(() => resolve());
            }
          } catch {
            resolve();
          }
        })
      };
    }
    let volatileFallback = null;
    return {
      get: (key) => Promise.resolve(g.__TRIALGLASS_EXT_TEST_STORAGE__?.[key] ?? volatileFallback),
      set: (key, val) => {
        volatileFallback = val;
        g.__TRIALGLASS_EXT_TEST_STORAGE__ = {
          ...g.__TRIALGLASS_EXT_TEST_STORAGE__ ?? {},
          [key]: val
        };
        return Promise.resolve();
      }
    };
  }
  async function initOptionsUi() {
    const input = document.getElementById("shard-origin-input");
    const saveBtn = document.getElementById("save-origin-btn");
    const resetBtn = document.getElementById("reset-origin-btn");
    const statusEl = document.getElementById("origin-status");
    if (!input || !saveBtn || !resetBtn || !statusEl) return;
    const storage = getStorageArea();
    const current = await storage.get(STORAGE_KEY) ?? DEFAULT_ORIGIN;
    input.value = current;
    const showStatus = (msg, isError = false) => {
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
})();
