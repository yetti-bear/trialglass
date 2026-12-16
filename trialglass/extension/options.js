(() => {
  // trialglass/extension/options.ts
  var DEFAULT_ORIGIN = "https://trialglass.org";
  var STORAGE_KEY = "trialglassShardOrigin";
  var MODE_STORAGE_KEY = "trialglassAudienceMode";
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
    const mem = {};
    return {
      get: (key) => Promise.resolve(g.__TRIALGLASS_EXT_TEST_STORAGE__?.[key] ?? mem[key] ?? null),
      set: (key, val) => {
        mem[key] = val;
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
    const modeSelect = document.getElementById("default-mode-select");
    const saveBtn = document.getElementById("save-origin-btn");
    const resetBtn = document.getElementById("reset-origin-btn");
    const statusEl = document.getElementById("origin-status");
    if (!input || !saveBtn || !resetBtn || !statusEl) return;
    const storage = getStorageArea();
    const current = await storage.get(STORAGE_KEY) ?? DEFAULT_ORIGIN;
    const currentMode = await storage.get(MODE_STORAGE_KEY) === "clinician" ? "clinician" : "patient";
    input.value = current;
    if (modeSelect) {
      modeSelect.value = currentMode;
    }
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
      const chosenMode = modeSelect?.value === "clinician" ? "clinician" : "patient";
      input.value = valid;
      await storage.set(STORAGE_KEY, valid);
      await storage.set(MODE_STORAGE_KEY, chosenMode);
      showStatus(`Saved active shard origin: ${valid} (${chosenMode} mode)`);
    });
    resetBtn.addEventListener("click", async () => {
      input.value = DEFAULT_ORIGIN;
      if (modeSelect) modeSelect.value = "patient";
      await storage.set(STORAGE_KEY, DEFAULT_ORIGIN);
      await storage.set(MODE_STORAGE_KEY, "patient");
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
