/**
 * TrialGlass Zero-Server Mobile-First PWA Entrypoint (`web/src/main.tsx`).
 */

import { h, mount } from "./lib/dom_jsx.ts";
import { getAirGapAuditState, isCspAirGapSealed, sealCspAirGap } from "./lib/csp_airgap.ts";
import {
  CatalogItem,
  fetchCatalogSummary,
  lookupPubCard,
  lookupRegHistory,
  PubAuditCard,
  RegShardRecord,
} from "./lib/shard_client.ts";
import {
  hydratePdfJsRuntime,
  isPdfJsRuntimeHydrated,
  peekNctIdsBeforePdfJs,
  SlicedManuscript,
  sliceManuscriptPdf,
} from "./lib/pdf_slicer.ts";
import {
  auditSlicedManuscriptLocally,
  getWebGpuHydrationState,
  hydrateOptInWebGpuExtractor,
  MAX_WEBGPU_VRAM_MB,
  PeerReviewAuditResult,
  resetWebGpuHydrationStateForTests,
  verifyByteExactManuscriptQuote,
  WebGpuHydrationState,
} from "./lib/peer_review_gpu.ts";
import { PatientView } from "./components/PatientView.tsx";
import { PeerReviewDropzone } from "./components/PeerReviewDropzone.tsx";

interface AppState {
  activeTab: "patient" | "peer_review";
  query: string;
  loading: boolean;
  searchError: string | null;
  activeCard: PubAuditCard | null;
  lastShardPrefix: string | null;
  lastNormalizedKey: string | null;
  catalog: CatalogItem[];
  catalogFilter: string;
  catalogVisibleLimit: number;

  prProcessing: boolean;
  prSealingPending: boolean;
  prStatus: string;
  prError: string | null;
  prManualNctNotice: string | null;
  prManualNctInput: string;
  prPrefetchedByNct: Record<string, { shardPrefix: string; record: RegShardRecord | null }>;
  prSliced: SlicedManuscript | null;
  prAudit: PeerReviewAuditResult | null;
  webGpuHydration: WebGpuHydrationState;
}

const state: AppState = {
  activeTab: "patient",
  query: "PMID:26529159",
  loading: false,
  searchError: null,
  activeCard: null,
  lastShardPrefix: null,
  lastNormalizedKey: null,
  catalog: [],
  catalogFilter: "",
  catalogVisibleLimit: 100,

  prProcessing: false,
  prSealingPending: false,
  prStatus: "",
  prError: null,
  prManualNctNotice: null,
  prManualNctInput: "",
  prPrefetchedByNct: {},
  prSliced: null,
  prAudit: null,
  webGpuHydration: getWebGpuHydrationState(),
};

function renderApp(): void {
  const root = document.getElementById("app");
  if (!root) return;

  const airGap = getAirGapAuditState();

  const view = (
    <div className="app-shell">
      <header className="top-nav">
        <div className="brand">
          <span className="brand-mark">TG</span>
          <div>
            <h1>TrialGlass&trade;</h1>
            <p>Global Clinical-Trial Outcome-Switching &amp; Serious-Adverse-Event Counter-Protocol</p>
          </div>
        </div>
        <nav className="tab-switcher" role="tablist">
          <button
            type="button"
            role="tab"
            data-testid="tab-patient-view"
            aria-selected={String(state.activeTab === "patient")}
            className={state.activeTab === "patient" ? "tab-btn active" : "tab-btn"}
            onClick={() => {
              state.activeTab = "patient";
              renderApp();
            }}
          >
            Plain-Language Patient &amp; Clinician View
          </button>
          <button
            type="button"
            role="tab"
            data-testid="tab-peer-review"
            aria-selected={String(state.activeTab === "peer_review")}
            className={state.activeTab === "peer_review" ? "tab-btn active" : "tab-btn"}
            onClick={() => {
              state.activeTab = "peer_review";
              void hydratePdfJsRuntime();
              renderApp();
            }}
          >
            Air-Gapped Local Peer-Review PDF Tab
          </button>
        </nav>
      </header>

      <main className="main-container">
        {state.activeTab === "patient"
          ? (
            <PatientView
              query={state.query}
              loading={state.loading}
              error={state.searchError}
              activeCard={state.activeCard}
              lastShardPrefix={state.lastShardPrefix}
              lastNormalizedKey={state.lastNormalizedKey}
              catalog={state.catalog}
              catalogFilter={state.catalogFilter}
              catalogVisibleLimit={state.catalogVisibleLimit}
              onSearch={(q: string) => void runPatientSearch(q)}
              onCatalogFilterChange={(val: string) => {
                state.catalogFilter = val;
                state.catalogVisibleLimit = 100;
                renderApp();
              }}
              onCatalogShowMore={() => {
                state.catalogVisibleLimit += 200;
                renderApp();
              }}
            />
          )
          : (
            <PeerReviewDropzone
              processing={state.prProcessing}
              sealingPending={state.prSealingPending}
              statusMessage={state.prStatus}
              airGap={airGap}
              webGpuHydration={state.webGpuHydration}
              manualNctInput={state.prManualNctInput}
              manualNctNotice={state.prManualNctNotice}
              prefetchedNcts={Object.keys(state.prPrefetchedByNct)}
              sliced={state.prSliced}
              audit={state.prAudit}
              error={state.prError}
              onManualNctInputChange={(val: string) => {
                state.prManualNctInput = val;
              }}
              onPrefetchManualNct={() => void handlePrefetchManualNct()}
              onSelectRenderedNct={(nctId: string) => void handleSelectRenderedNct(nctId)}
              onDropPdfFile={(file: File) => void handlePeerReviewPdf(file)}
              onManualSealNow={() => {
                if (isPdfJsRuntimeHydrated()) {
                  sealCspAirGap();
                  renderApp();
                } else {
                  state.prSealingPending = true;
                  renderApp();
                  void hydratePdfJsRuntime()
                    .catch((err) => {
                      state.prError = err instanceof Error ? err.message : String(err);
                    })
                    .finally(() => {
                      state.prSealingPending = false;
                      sealCspAirGap();
                      renderApp();
                    });
                }
              }}
              onOptInWebGpuHydrate={() => void handleOptInWebGpuHydrate()}
            />
          )}
      </main>
      <footer
        className="statutory-footer"
        data-testid="creator-license-footer"
        style="max-width: 1120px; margin: 1.5rem auto 2rem; padding: 0.75rem 1.25rem; text-align: center;"
      >
        <strong>TrialGlass&trade;</strong> &mdash; Created &amp; Authored by <strong>Jordan R.D. Yettick</strong> &bull;{" "}
        Code: <code>AGPL-3.0-only</code> (Commercial Dual-License Reserved) &bull;{" "}
        Dataset: <code>CC-BY-NC-4.0</code> &bull;{" "}
        <a href="/privacy" style="color: inherit;">Privacy Policy</a> &bull;{" "}
        <a href="https://github.com/yetti-bear/trialglass" target="_blank" rel="noopener noreferrer" style="color: inherit;">
          GitHub
        </a>
      </footer>
    </div>
  );

  mount(root, view);
}

async function runPatientSearch(rawQuery: string): Promise<void> {
  state.query = rawQuery;
  state.loading = true;
  state.searchError = null;
  renderApp();

  try {
    const res = await lookupPubCard(rawQuery);
    state.lastNormalizedKey = res.normalizedKey;
    state.lastShardPrefix = res.shardPrefix;
    if (res.card) {
      state.activeCard = res.card;
    } else {
      // Fallback fuzzy match against locally loaded catalog_summary if user typed partial drug/condition phrase
      const lowQ = rawQuery.trim().toLowerCase();
      const fuzzy = state.catalog.find(
        (it) =>
          it.condition_plain.toLowerCase().includes(lowQ) ||
          it.title.toLowerCase().includes(lowQ) ||
          it.drug_aliases.some((a) => a.toLowerCase().includes(lowQ)),
      );
      if (fuzzy) {
        const res2 = await lookupPubCard(`PMID:${fuzzy.pmid}`);
        state.lastNormalizedKey = res2.normalizedKey;
        state.lastShardPrefix = res2.shardPrefix;
        state.activeCard = res2.card;
      } else {
        state.activeCard = null;
        state.searchError = `No trial card matched "${rawQuery}" in shard /pub_shard/${res.shardPrefix}.json.br.`;
      }
    }
  } catch (err) {
    state.searchError = err instanceof Error ? err.message : String(err);
  } finally {
    state.loading = false;
    renderApp();
  }
}

async function handleOptInWebGpuHydrate(): Promise<void> {
  state.prError = null;
  state.webGpuHydration = { ...getWebGpuHydrationState(), optedIn: true, status: "HYDRATING_PHASE1" };
  renderApp();
  try {
    state.webGpuHydration = await hydrateOptInWebGpuExtractor();
  } catch (err) {
    state.prError = err instanceof Error ? err.message : String(err);
    state.webGpuHydration = getWebGpuHydrationState();
  } finally {
    renderApp();
  }
}

function parseExplicitNct(raw: string): string | null {
  const m = (raw || "").trim().match(/\b(NCT\d{8})\b/i);
  return m ? m[1].toUpperCase() : null;
}

async function handlePrefetchManualNct(): Promise<void> {
  state.prError = null;
  const nct = parseExplicitNct(state.prManualNctInput);
  if (!nct) {
    state.prError = "Enter a valid 11-character ClinicalTrials.gov ID (e.g., NCT04280705) before prefetching.";
    renderApp();
    return;
  }
  if (isCspAirGapSealed()) {
    state.prError = "Phase-2 connect-src 'none' is already sealed; reload tab to prefetch a new 3-hex bucket.";
    renderApp();
    return;
  }
  try {
    const lookup = await lookupRegHistory(nct);
    state.prPrefetchedByNct[nct] = { shardPrefix: lookup.shardPrefix, record: lookup.record };
    state.prStatus = `Prefetched 12-bit prefix bucket /reg_shard/${lookup.shardPrefix}.json.br for ${nct} in volatile RAM.`;
  } catch (err) {
    state.prError = err instanceof Error ? err.message : String(err);
  } finally {
    renderApp();
  }
}

async function handleSelectRenderedNct(nctId: string): Promise<void> {
  if (!state.prSliced) return;
  state.prManualNctNotice = null;
  let shardPrefix: string | null = null;
  let regRecord: RegShardRecord | null = null;
  let airGapBlockedShardFetch = false;
  const pre = state.prPrefetchedByNct[nctId];
  if (pre) {
    shardPrefix = pre.shardPrefix;
    regRecord = pre.record;
  } else {
    try {
      const cached = await lookupRegHistory(nctId);
      shardPrefix = cached.shardPrefix;
      regRecord = cached.record;
    } catch {
      airGapBlockedShardFetch = true;
    }
  }
  state.prAudit = await auditSlicedManuscriptLocally(
    state.prSliced,
    nctId,
    shardPrefix,
    regRecord,
    airGapBlockedShardFetch,
  );
  renderApp();
}

async function handlePeerReviewPdf(file: File): Promise<void> {
  state.prProcessing = true;
  state.prError = null;
  state.prManualNctNotice = null;
  state.prSliced = null;
  state.prAudit = null;
  state.prStatus = "Step 1/4: Hydrating local PDF.js Web Worker from same-origin...";
  renderApp();

  try {
    // Phase 1: Ensure local PDF.js worker is hydrated in RAM prior to CSP network lock
    await hydratePdfJsRuntime();
    if (state.prSealingPending) {
      state.prSealingPending = false;
      sealCspAirGap();
    }

    const buf = await file.arrayBuffer();
    const pdfBytes = new Uint8Array(buf);

    // Step 2: Pre-PDF.js pure-RAM candidate stream peek + optional reviewer-entered NCT -> prefetch /reg_shard/{3_hex}.json.br
    state.prStatus = "Step 2/4: Scanning local ArrayBuffer for candidate NCT IDs & prefetching 12-bit /reg_shard/{3_hex}...";
    renderApp();

    const manualNct = parseExplicitNct(state.prManualNctInput);
    const peekedNcts = await peekNctIdsBeforePdfJs(pdfBytes);
    const candidatesToPrefetch = Array.from(
      new Set([manualNct, ...peekedNcts.slice(0, 4)].filter((x): x is string => Boolean(x))),
    );

    for (const candNct of candidatesToPrefetch) {
      if (state.prPrefetchedByNct[candNct]) continue;
      if (!isCspAirGapSealed()) {
        const lookup = await lookupRegHistory(candNct);
        state.prPrefetchedByNct[candNct] = { shardPrefix: lookup.shardPrefix, record: lookup.record };
      } else {
        try {
          const lookup = await lookupRegHistory(candNct);
          state.prPrefetchedByNct[candNct] = { shardPrefix: lookup.shardPrefix, record: lookup.record };
        } catch {
          // Blocked by existing Phase-2 seal; handled post-slice if candNct is actually rendered
        }
      }
    }

    // Step 3: Phase 2 Runtime Air-Gap Seal — MUST run strictly BEFORE PDF.js parses manuscript pages!
    state.prStatus = "Step 3/4: Injecting dynamic <meta Content-Security-Policy connect-src 'none'; worker-src 'none'> air-gap lock...";
    sealCspAirGap();
    renderApp();

    // Step 4: Run PDF.js deterministic section-slicer (<=1,500 tokens) & local 5-element diff under connect-src 'none'
    state.prStatus = "Step 4/4: Running air-gapped PDF.js section-slicer (<=1,500 tokens) & local CONSORT 5-element diff...";
    renderApp();

    const sliced = await sliceManuscriptPdf(pdfBytes, 1500);
    // Security Invariant (`Pass B P1 #5`): NEVER trust an unrendered `peekedNcts` stream over `PDF.js` rendered `sliced.nctIds`!
    // Unreferenced decoy PDF streams (`BT (NCT...) Tj ET`) are absent from `sliced.nctIds` and are therefore ignored.
    let resolvedNct: string | null = null;
    if (manualNct && (sliced.nctIds.length === 0 || sliced.nctIds.includes(manualNct))) {
      resolvedNct = manualNct;
    } else if (sliced.nctIds.length > 0) {
      resolvedNct = sliced.nctIds[0];
      if (manualNct && !sliced.nctIds.includes(manualNct)) {
        state.prManualNctNotice = `Entered pre-seal ID ${manualNct} was not found in rendered PDF text; auditing rendered ${resolvedNct} instead.`;
      }
    }

    let shardPrefix: string | null = null;
    let regRecord: RegShardRecord | null = null;
    let airGapBlockedShardFetch = false;

    if (resolvedNct) {
      const pre = state.prPrefetchedByNct[resolvedNct];
      if (pre) {
        shardPrefix = pre.shardPrefix;
        regRecord = pre.record;
      } else {
        try {
          const cachedLookup = await lookupRegHistory(resolvedNct);
          shardPrefix = cachedLookup.shardPrefix;
          regRecord = cachedLookup.record;
        } catch {
          airGapBlockedShardFetch = true;
        }
      }
    }

    const audit = await auditSlicedManuscriptLocally(
      sliced,
      resolvedNct,
      shardPrefix,
      regRecord,
      airGapBlockedShardFetch,
    );

    state.prSliced = sliced;
    state.prAudit = audit;
    state.webGpuHydration = getWebGpuHydrationState();
    state.prStatus = "Complete — 0 manuscript PDF bytes uploaded; registry lookup used 12-bit prefix bucket.";
  } catch (err) {
    state.prError = err instanceof Error ? err.message : String(err);
    state.prStatus = "";
  } finally {
    state.prProcessing = false;
    renderApp();
  }
}

async function bootstrap(): Promise<void> {
  // Expose deterministic WebGPU pre-hydration & quote-verification hooks for browser inspection & Playwright verification
  // deno-lint-ignore no-explicit-any
  (globalThis as any).__TrialGlassWebGpuApi = {
    MAX_WEBGPU_VRAM_MB,
    getWebGpuHydrationState,
    hydrateOptInWebGpuExtractor: async (...args: Parameters<typeof hydrateOptInWebGpuExtractor>) => {
      const next = await hydrateOptInWebGpuExtractor(...args);
      state.webGpuHydration = next;
      renderApp();
      return next;
    },
    verifyByteExactManuscriptQuote,
    resetWebGpuHydrationStateForTests: () => {
      resetWebGpuHydrationStateForTests();
      state.webGpuHydration = getWebGpuHydrationState();
      renderApp();
    },
  };

  // Register Offline-Only Service Worker Fetch Firewall (`AGENTS.md` Rule 2.3 Phase 1)
  if ("serviceWorker" in navigator) {
    try {
      await navigator.serviceWorker.register("/sw.js", { scope: "/" });
    } catch {
      // Non-HTTPS or file context fallback
    }
  }

  // Enforce privacy-preserving URL hash fragments ONLY (`#q=PMID:...` / `#tab=peer-review`) so trial queries NEVER enter HTTP request URLs (`Pass B P2`).
  const hashRaw = (globalThis.location.hash || "").replace(/^#\/?/, "");
  const hashParams = new URLSearchParams(hashRaw);
  const searchParams = new URLSearchParams(globalThis.location.search);
  const requestedTab = hashParams.get("tab") ?? searchParams.get("tab");
  const requestedQuery = hashParams.get("q");

  if (searchParams.has("q") && globalThis.history?.replaceState) {
    searchParams.delete("q");
    const qs = searchParams.toString();
    globalThis.history.replaceState(null, "", `${globalThis.location.pathname}${qs ? `?${qs}` : ""}${globalThis.location.hash}`);
  }

  globalThis.addEventListener?.("hashchange", () => {
    const nextHash = new URLSearchParams((globalThis.location.hash || "").replace(/^#\/?/, ""));
    const hq = nextHash.get("q");
    if (hq && hq !== state.query) {
      state.activeTab = "patient";
      void runPatientSearch(hq);
    }
  });

  if (requestedTab === "peer-review" || requestedTab === "peer_review") {
    state.activeTab = "peer_review";
    await hydratePdfJsRuntime();
    renderApp();
    return;
  }

  renderApp();
  state.catalog = await fetchCatalogSummary();
  await runPatientSearch(requestedQuery ?? state.query);
}

void bootstrap();
