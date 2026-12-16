/**
 * TrialGlass Zero-Server Mobile-First Dual-Audience Observatory Entrypoint (`web/src/main.tsx`).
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
import {
  ActiveCatalogFacet,
  AudienceMode,
  BadgeColor,
  CatalogBadgeFilter,
  CatalogFacet,
  CatalogSortKey,
  PatientView,
  ShowcaseCategoryId,
} from "./components/PatientView.tsx";
import { PeerReviewDropzone } from "./components/PeerReviewDropzone.tsx";

interface AppState {
  activeTab: "patient" | "peer_review";
  audienceMode: AudienceMode;
  theme: "light" | "dark";
  showcaseCategory: ShowcaseCategoryId;
  selectedFacets: ActiveCatalogFacet[];
  selectedBadges: BadgeColor[];
  catalogSort: CatalogSortKey;
  selectedFromTablePmid: string | null;
  factsFlashActive: boolean;
  resetTableScrollOnNextRender: boolean;
  actionFeedback: string | null;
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

const DEFAULT_SHOWCASE_QUERY = "PMID:37952131"; // Wegovy / Semaglutide SELECT (NEJM 2023)

const state: AppState = {
  activeTab: "patient",
  audienceMode: "patient",
  theme: "light",
  showcaseCategory: "household_safety",
  selectedFacets: [],
  selectedBadges: [],
  catalogSort: "default",
  selectedFromTablePmid: null,
  factsFlashActive: false,
  resetTableScrollOnNextRender: false,
  actionFeedback: null,
  query: DEFAULT_SHOWCASE_QUERY,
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

function syncAudienceModeInHash(nextMode: AudienceMode): void {
  state.audienceMode = nextMode;
  try {
    if (globalThis.history?.replaceState) {
      const hashRaw = (globalThis.location.hash || "").replace(/^#\/?/, "");
      const params = new URLSearchParams(hashRaw);
      if (params.has("q") || params.has("tab") || nextMode === "clinician") {
        params.set("mode", nextMode);
        const serialized = params.toString();
        globalThis.history.replaceState(
          null,
          "",
          `${globalThis.location.pathname}${globalThis.location.search}${serialized ? `#${serialized}` : ""}`,
        );
      }
    }
  } catch {
    // Ignore history state restrictions in sandboxed contexts
  }
  renderApp();
}

function handleExportAuditJson(card: PubAuditCard): void {
  try {
    const blob = new Blob([JSON.stringify(card, null, 2)], { type: "application/json;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `TrialGlass_${card.nct_id}_PMID_${card.pmid}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    state.actionFeedback = `Exported ${card.nct_id} JSON`;
    renderApp();
  } catch {
    state.actionFeedback = "Export unavailable in current browser context";
    renderApp();
  }
}

async function handleCopyCitation(card: PubAuditCard): Promise<void> {
  const summary =
    `TrialGlass Public-Record Comparison: ${card.title} (${card.journal} ${card.pub_year}; PMID:${card.pmid}; ${card.nct_id}). ` +
    `Outcome status: ${card.outcome_audit.status}. Federal safety table: ${card.sae_audit.registry.total_serious_affected} participants with SAEs / ` +
    `${card.sae_audit.registry.num_at_risk} at risk (${card.sae_audit.registry.total_deaths_affected} deaths). https://trialglass.org/#q=PMID:${card.pmid}&mode=clinician`;
  try {
    await navigator.clipboard.writeText(summary);
    state.actionFeedback = "Copied citation & summary to clipboard";
  } catch {
    state.actionFeedback = `Share link: https://trialglass.org/#q=PMID:${card.pmid}&mode=clinician`;
  }
  renderApp();
}

function applyDocumentTheme(nextTheme: "light" | "dark"): void {
  state.theme = nextTheme;
  if (typeof document !== "undefined" && document.documentElement) {
    document.documentElement.setAttribute("data-theme", nextTheme);
  }
}

function measureStickyHeaderOffsetPx(): number {
  if (typeof document === "undefined") return 20;
  const navEl = document.querySelector(".top-nav") as HTMLElement | null;
  if (!navEl) return 20;
  const computed = globalThis.getComputedStyle?.(navEl);
  if (computed && computed.position !== "sticky" && computed.position !== "fixed") {
    return 16;
  }
  const h = Math.ceil(navEl.getBoundingClientRect().height);
  const offset = h > 0 ? h + 16 : 96;
  document.documentElement?.style.setProperty("--sticky-nav-offset", `${offset}px`);
  return offset;
}

async function handleSelectStudyFromTable(pmid: string): Promise<void> {
  state.selectedFromTablePmid = pmid;
  await runPatientSearch(`PMID:${pmid}`);
  state.factsFlashActive = true;
  renderApp();

  // Measure live sticky top-nav height AFTER DOM commit so wrapped multi-row mobile/foldable headers never clip the Study Facts Box
  const scrollFactsIntoClearView = () => {
    const factsEl = document.querySelector('[data-testid="patient-audit-card"]') as HTMLElement | null;
    if (!factsEl) return;
    const offsetPx = measureStickyHeaderOffsetPx();
    const rect = factsEl.getBoundingClientRect();
    const targetY = Math.max(0, globalThis.scrollY + rect.top - offsetPx);
    globalThis.scrollTo({ top: targetY, behavior: "smooth" });
  };

  if (typeof globalThis.requestAnimationFrame === "function") {
    globalThis.requestAnimationFrame(() => scrollFactsIntoClearView());
  } else {
    scrollFactsIntoClearView();
  }

  setTimeout(() => {
    if (state.factsFlashActive) {
      state.factsFlashActive = false;
      renderApp();
    }
  }, 1150);
}

function handleJumpBackToTableRow(): void {
  const activePmid = state.activeCard?.pmid;
  if (!activePmid) return;

  // Check if activePmid is already rendered in the visible table; if filtered out, clear filters or expand limit so it's visible
  let rowEl = document.querySelector(`[data-row-pmid="${activePmid}"]`) as HTMLElement | null;
  if (!rowEl) {
    const idxInAll = state.catalog.findIndex((c) => c.pmid === activePmid);
    if (idxInAll >= 0) {
      state.selectedBadges = [];
      state.selectedFacets = [];
      state.catalogFilter = "";
      state.catalogSort = "default";
      if (idxInAll >= state.catalogVisibleLimit) {
        state.catalogVisibleLimit = idxInAll + 50;
      }
      renderApp();
      rowEl = document.querySelector(`[data-row-pmid="${activePmid}"]`) as HTMLElement | null;
    }
  }

  const sectionEl = document.getElementById("census-explorer-section");
  if (sectionEl) {
    const offsetPx = measureStickyHeaderOffsetPx();
    const sRect = sectionEl.getBoundingClientRect();
    const targetPageY = Math.max(0, globalThis.scrollY + sRect.top - offsetPx);
    globalThis.scrollTo({ top: targetPageY, behavior: "smooth" });
  }

  const viewportEl = document.querySelector(".catalog-table-viewport") as HTMLElement | null;
  if (viewportEl && rowEl) {
    const targetScrollTop = Math.max(0, rowEl.offsetTop - viewportEl.clientHeight / 2 + rowEl.offsetHeight / 2);
    viewportEl.scrollTo({ top: targetScrollTop, behavior: "smooth" });
  }
}

function renderApp(): void {
  const root = document.getElementById("app");
  if (!root) return;

  const prevViewport = root.querySelector(".catalog-table-viewport") as HTMLElement | null;
  const savedTableScrollTop = state.resetTableScrollOnNextRender ? 0 : (prevViewport ? prevViewport.scrollTop : null);
  state.resetTableScrollOnNextRender = false;

  applyDocumentTheme(state.theme);
  const airGap = getAirGapAuditState();
  const isClinician = state.audienceMode === "clinician";

  const view = (
    <div className="app-shell" data-audience-mode={state.audienceMode}>
      <header className="top-nav">
        <div className="top-nav-inner">
          <div className="brand">
            <span className="brand-mark">TG</span>
            <div>
              <h1>TrialGlass&trade;</h1>
              <p>
                {isClinician
                  ? "Longitudinal ClinicalTrials.gov / AACT Outcome & Deterministic SAE Observatory"
                  : "Plain-Language Clinical Study Facts & Official U.S. Federal Safety Records"}
              </p>
            </div>
          </div>

          <div className="header-controls">
            <div
              className="audience-switch"
              role="group"
              aria-label="Select reading audience mode"
              data-testid="audience-mode-switch"
            >
              <span className="audience-label">View:</span>
              <button
                type="button"
                data-testid="mode-btn-patient"
                aria-pressed={String(state.audienceMode === "patient")}
                className={state.audienceMode === "patient" ? "mode-btn active" : "mode-btn"}
                onClick={() => syncAudienceModeInHash("patient")}
              >
                Patient &amp; Public
              </button>
              <button
                type="button"
                data-testid="mode-btn-clinician"
                aria-pressed={String(state.audienceMode === "clinician")}
                className={state.audienceMode === "clinician" ? "mode-btn active" : "mode-btn"}
                onClick={() => syncAudienceModeInHash("clinician")}
              >
                Clinician &amp; Researcher
              </button>
            </div>

            <button
              type="button"
              data-testid="theme-toggle-btn"
              aria-pressed={String(state.theme === "dark")}
              aria-label={state.theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
              className="theme-toggle-btn"
              onClick={() => {
                applyDocumentTheme(state.theme === "dark" ? "light" : "dark");
                renderApp();
              }}
            >
              {state.theme === "dark" ? "☀️ Light" : "🌙 Dark"}
            </button>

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
                Published Studies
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
                Peer-Review PDF Check
              </button>
            </nav>
          </div>
        </div>
      </header>

      <main className="main-container">
        {state.activeTab === "patient"
          ? (
            <PatientView
              audienceMode={state.audienceMode}
              showcaseCategory={state.showcaseCategory}
              selectedFacets={state.selectedFacets}
              selectedBadges={state.selectedBadges}
              catalogSort={state.catalogSort}
              selectedFromTablePmid={state.selectedFromTablePmid}
              factsFlashActive={state.factsFlashActive}
              actionFeedback={state.actionFeedback}
              query={state.query}
              loading={state.loading}
              error={state.searchError}
              activeCard={state.activeCard}
              lastShardPrefix={state.lastShardPrefix}
              lastNormalizedKey={state.lastNormalizedKey}
              catalog={state.catalog}
              catalogFilter={state.catalogFilter}
              catalogVisibleLimit={state.catalogVisibleLimit}
              onAudienceModeChange={(m) => syncAudienceModeInHash(m)}
              onShowcaseCategoryChange={(cat) => {
                state.showcaseCategory = cat;
                renderApp();
              }}
              onToggleCatalogFacet={(facet) => {
                if (facet === "all") {
                  state.selectedFacets = [];
                } else if (state.selectedFacets.includes(facet)) {
                  state.selectedFacets = state.selectedFacets.filter((f) => f !== facet);
                } else {
                  state.selectedFacets = [...state.selectedFacets, facet];
                }
                state.catalogVisibleLimit = 100;
                state.resetTableScrollOnNextRender = true;
                renderApp();
              }}
              onToggleCatalogBadge={(badge) => {
                if (badge === "ALL") {
                  state.selectedBadges = [];
                } else if (state.selectedBadges.includes(badge)) {
                  state.selectedBadges = state.selectedBadges.filter((b) => b !== badge);
                } else {
                  state.selectedBadges = [...state.selectedBadges, badge];
                }
                state.catalogVisibleLimit = 100;
                state.resetTableScrollOnNextRender = true;
                renderApp();
              }}
              onCatalogSortChange={(sortKey) => {
                state.catalogSort = sortKey;
                state.catalogVisibleLimit = 100;
                state.resetTableScrollOnNextRender = true;
                renderApp();
              }}
              onResetAllCatalogFilters={() => {
                state.selectedBadges = [];
                state.selectedFacets = [];
                state.catalogSort = "default";
                state.catalogFilter = "";
                state.catalogVisibleLimit = 100;
                state.resetTableScrollOnNextRender = true;
                renderApp();
              }}
              onSelectFromTable={(pmid) => void handleSelectStudyFromTable(pmid)}
              onJumpBackToTableRow={() => handleJumpBackToTableRow()}
              onExportJson={(card) => handleExportAuditJson(card)}
              onCopyCitation={(card) => void handleCopyCitation(card)}
              onSearch={(q: string) => void runPatientSearch(q)}
              onCatalogFilterChange={(val: string) => {
                state.catalogFilter = val;
                state.catalogVisibleLimit = 100;
                state.resetTableScrollOnNextRender = true;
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
              audienceMode={state.audienceMode}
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
        style="max-width: 1220px; margin: 1.5rem auto 2.25rem; padding: 0.9rem 1.35rem; text-align: center;"
      >
        <div>
          <strong>TrialGlass&trade;</strong> &mdash; Created &amp; Authored by <strong>Jordan R.D. Yettick</strong> &bull;{" "}
          Software: <code>AGPL-3.0-only</code> (Commercial Dual-License Reserved) &bull;{" "}
          Dataset: <code>CC-BY-NC-4.0</code> &bull;{" "}
          <a href="/downloads/trialglass-mv3-v2.0.0.zip" style="color: inherit;">Browser Extension (.zip)</a> &bull;{" "}
          <a href="/privacy" style="color: inherit;">Privacy Policy</a> &bull;{" "}
          <a href="https://github.com/yetti-bear/trialglass" target="_blank" rel="noopener noreferrer" style="color: inherit;">
            GitHub
          </a>
        </div>
        <div style="margin-top: 0.35rem; font-size: 0.75rem; color: var(--muted);">
          Third-party medication names are the property of their respective owners and are referenced solely for nominative
          identification of public clinical-trial records; TrialGlass&trade; is independent and unaffiliated with any
          pharmaceutical sponsor.
        </div>
      </footer>
    </div>
  );

  mount(root, view);
  measureStickyHeaderOffsetPx();
  if (savedTableScrollTop !== null && savedTableScrollTop > 0) {
    const nextViewport = root.querySelector(".catalog-table-viewport") as HTMLElement | null;
    if (nextViewport) {
      nextViewport.scrollTop = savedTableScrollTop;
    }
  }
}

async function runPatientSearch(rawQuery: string): Promise<void> {
  state.query = rawQuery;
  state.loading = true;
  state.searchError = null;
  state.actionFeedback = null;
  renderApp();

  try {
    const res = await lookupPubCard(rawQuery);
    state.lastNormalizedKey = res.normalizedKey;
    state.lastShardPrefix = res.shardPrefix;
    if (res.card) {
      state.activeCard = res.card;
    } else {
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
        state.searchError = state.audienceMode === "clinician"
          ? `No trial card matched "${rawQuery}" in shard /pub_shard/${res.shardPrefix}.json.br.`
          : `No completed trial in the 2017–2026 U.S. Federal Census matched "${rawQuery}". Try a drug name (e.g., Semaglutide, Tirzepatide, Opdivo), NCT ID, or PubMed PMID.`;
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
    await hydratePdfJsRuntime();
    if (state.prSealingPending) {
      state.prSealingPending = false;
      sealCspAirGap();
    }

    const buf = await file.arrayBuffer();
    const pdfBytes = new Uint8Array(buf);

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

    state.prStatus = "Step 3/4: Injecting dynamic <meta Content-Security-Policy connect-src 'none'; worker-src 'none'> air-gap lock...";
    sealCspAirGap();
    renderApp();

    state.prStatus = "Step 4/4: Running air-gapped PDF.js section-slicer (<=1,500 tokens) & local CONSORT 5-element diff...";
    renderApp();

    const sliced = await sliceManuscriptPdf(pdfBytes, 1500);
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

  if ("serviceWorker" in navigator) {
    try {
      await navigator.serviceWorker.register("/sw.js", { scope: "/" });
    } catch {
      // Non-HTTPS or file context fallback
    }
  }

  const hashRaw = (globalThis.location.hash || "").replace(/^#\/?/, "");
  const hashParams = new URLSearchParams(hashRaw);
  const searchParams = new URLSearchParams(globalThis.location.search);
  const requestedTab = hashParams.get("tab") ?? searchParams.get("tab");
  const requestedQuery = hashParams.get("q");
  const requestedMode = hashParams.get("mode");
  if (requestedMode === "clinician" || requestedMode === "patient") {
    state.audienceMode = requestedMode;
  }
  const requestedTheme = hashParams.get("theme");
  if (requestedTheme === "dark" || requestedTheme === "light") {
    applyDocumentTheme(requestedTheme);
  }

  if (searchParams.has("q") && globalThis.history?.replaceState) {
    searchParams.delete("q");
    const qs = searchParams.toString();
    globalThis.history.replaceState(null, "", `${globalThis.location.pathname}${qs ? `?${qs}` : ""}${globalThis.location.hash}`);
  }

  globalThis.addEventListener?.("hashchange", () => {
    const nextHash = new URLSearchParams((globalThis.location.hash || "").replace(/^#\/?/, ""));
    const nextMode = nextHash.get("mode");
    if ((nextMode === "clinician" || nextMode === "patient") && nextMode !== state.audienceMode) {
      state.audienceMode = nextMode;
      renderApp();
    }
    const hq = nextHash.get("q");
    if (hq && hq !== state.query) {
      state.activeTab = "patient";
      void runPatientSearch(hq);
    }
  });

  globalThis.addEventListener?.("resize", () => {
    measureStickyHeaderOffsetPx();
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
