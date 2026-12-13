/**
 * Two-Phase W3C Content-Security-Policy Post-Hydration Air-Gap (`AGENTS.md` Rule 2.3 & `T7`).
 *
 * Phase 1 (Boot & Hydration):
 *   Static HTML loads local same-origin `.mjs`/`.wasm` workers and fetches `k`-anonymous
 *   3-hex-prefix shards under `default-src 'self'; worker-src 'self' blob:; connect-src 'self' blob:;`
 *   guarded by `sw.js` Offline-Only Fetch Firewall.
 *
 * Phase 2 (Runtime Seal — `sealCspAirGap()`):
 *   Dynamically injects `<meta http-equiv="Content-Security-Policy" content="connect-src 'none'; worker-src 'none'; ...">`
 *   into `document.head` AFTER `PDF.js`'s dedicated worker (which runs under its own HTTP `Content-Security-Policy:
 *   connect-src 'none'; worker-src 'none'`) is prewarmed and BEFORE `PDF.js` parses user manuscript PDFs, locking
 *   document HTTP/WebSocket egress (`fetch`, `XMLHttpRequest`, `WebSocket`, `EventSource`, `navigator.sendBeacon`),
 *   form submissions, and new worker creation to `'none'`.
 */

export interface AirGapAuditState {
  sealed: boolean;
  sealedAtPerfNow: number | null;
  sealedAtIso: string | null;
  metaContent: string | null;
}

export const PHASE2_AIRGAP_CSP =
  "connect-src 'none'; worker-src 'none'; form-action 'none'; img-src data: blob:; media-src 'none'; font-src 'none'; object-src 'none'; frame-src 'none';";

let sealPerfNow: number | null = null;
let sealIso: string | null = null;

export function isCspAirGapSealed(): boolean {
  const meta = document.querySelector(
    'meta[http-equiv="Content-Security-Policy"][content*="connect-src \'none\'"]',
  );
  return meta !== null;
}

export function sealCspAirGap(): AirGapAuditState {
  if (!isCspAirGapSealed()) {
    const meta = document.createElement("meta");
    meta.id = "trialglass-csp-airgap-seal";
    meta.setAttribute("http-equiv", "Content-Security-Policy");
    meta.setAttribute("content", PHASE2_AIRGAP_CSP);
    document.head.appendChild(meta);
    sealPerfNow = performance.now();
    sealIso = new Date().toISOString();
    document.documentElement.dataset.cspAirgap = "sealed";
    document.documentElement.dataset.cspSealPerfMs = String(sealPerfNow);
  }
  return getAirGapAuditState();
}

export function getAirGapAuditState(): AirGapAuditState {
  const meta = document.querySelector(
    'meta[http-equiv="Content-Security-Policy"][content*="connect-src \'none\'"]',
  );
  return {
    sealed: meta !== null,
    sealedAtPerfNow: sealPerfNow,
    sealedAtIso: sealIso,
    metaContent: meta ? meta.getAttribute("content") : null,
  };
}
