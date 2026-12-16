/**
 * TrialGlass v2.0.0 Cross-Browser (Chrome + Firefox) Manifest V3 Inline Evidence Integrity Badge Injector
 * (`extension/content_badge.ts`).
 *
 * Key v2.0.0 Hardening (`C2` / `M3`):
 * 1. Routes lookups through the privileged MV3 `background.ts` service worker (`TRIALGLASS_BATCH_LOOKUP`
 *    against cached `/badge_index.json.br`), sending 0 per-page network requests, leaking 0 host-page
 *    `Origin`/`Referer` headers, and bypassing strict host-page CSP (e.g., Firefox on Wikipedia).
 * 2. Supports `ClinicalTrials.gov` Angular v2 headings (`h2.brief-title`, `[data-testid="brief-title"]`)
 *    and SPA route transitions via debounced `MutationObserver` + history navigation hooks.
 * 3. Renders badges inside Shadow DOM sibling containers outside publisher `<h1>`/`<h2>` tags so
 *    publisher CSS never distorts badges and article title copy/screen-reader semantics stay pristine.
 */

export const DEFAULT_SHARD_ORIGIN = "https://trialglass.org";
export const SHARD_ORIGIN_STORAGE_KEY = "trialglassShardOrigin";
export const AUDIENCE_MODE_STORAGE_KEY = "trialglassAudienceMode";

export type ExtensionAudienceMode = "patient" | "clinician";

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

export interface CitationTarget {
  normalizedKey: string;
  anchorElement: Element;
}

const SHADOW_BADGE_CSS = `
  :host {
    display: inline-block;
    vertical-align: middle;
    margin-left: 6px;
    line-height: 1.3;
    position: relative;
  }
  .tg-badge {
    display: inline-flex;
    align-items: center;
    gap: 0;
    padding: 0;
    border-radius: 999px;
    font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
    font-size: 11.5px;
    font-weight: 700;
    line-height: 1.3;
    text-decoration: none !important;
    border: 1px solid #cbd5e1;
    background: #ffffff;
    color: #101828 !important;
    cursor: pointer;
    box-sizing: border-box;
    overflow: hidden;
    box-shadow: 0 1px 2px rgba(16, 24, 40, 0.06);
    transition: box-shadow 0.14s ease, border-color 0.14s ease;
  }
  .tg-badge:hover {
    border-color: #155eef;
    box-shadow: 0 2px 6px rgba(21, 94, 239, 0.14);
  }
  .tg-brand-cap {
    background: #0c233c;
    color: #ffffff;
    padding: 2px 7px;
    font-weight: 800;
    letter-spacing: 0.02em;
  }
  .tg-sig-goal {
    padding: 2px 7px;
    border-right: 1px solid rgba(16, 24, 40, 0.12);
  }
  .tg-sig-sae {
    padding: 2px 8px 2px 6px;
    color: #344054;
    font-weight: 600;
    background: #f8fafc;
  }
  .tg-tone-red {
    background: #fef3f2;
    color: #912018;
  }
  .tg-tone-yellow {
    background: #fffaeb;
    color: #7a2e0e;
  }
  .tg-tone-green {
    background: #ecfdf3;
    color: #065f46;
  }
  .tg-red {
    border-color: #f04438;
  }
  .tg-yellow {
    border-color: #f79009;
  }
  .tg-green {
    border-color: #12b76a;
  }

  /* On-Page Closed-Shadow Mini Facts Box Popover */
  .tg-popover {
    position: fixed;
    z-index: 2147483640;
    width: 364px;
    max-width: calc(100vw - 24px);
    background: #ffffff;
    color: #101828;
    border: 2px solid #1d2939;
    border-radius: 10px;
    box-shadow: 0 14px 34px rgba(15, 23, 42, 0.22);
    font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
    font-size: 12.5px;
    line-height: 1.45;
    text-align: left;
    font-weight: 400;
    overflow: hidden;
  }
  .tg-popover[hidden] {
    display: none !important;
  }
  .tg-pop-head {
    background: #fbfaf7;
    border-bottom: 2px solid #1d2939;
    padding: 9px 11px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 6px;
  }
  .tg-pop-stamp {
    background: #1d2939;
    color: #ffffff;
    font-size: 10px;
    font-weight: 900;
    letter-spacing: 0.07em;
    text-transform: uppercase;
    padding: 2px 6px;
    border-radius: 3px;
  }
  .tg-pop-controls {
    display: inline-flex;
    align-items: center;
    gap: 5px;
  }
  .tg-mode-group {
    display: inline-flex;
    background: #e2e8f0;
    border-radius: 999px;
    padding: 2px;
  }
  .tg-mode-pill {
    border: none;
    background: transparent;
    color: #334155;
    font-size: 10.5px;
    font-weight: 700;
    padding: 2px 7px;
    border-radius: 999px;
    cursor: pointer;
  }
  .tg-mode-pill.active {
    background: #0c233c;
    color: #ffffff;
  }
  .tg-close-btn {
    border: none;
    background: transparent;
    color: #475467;
    font-size: 14px;
    font-weight: 800;
    cursor: pointer;
    padding: 1px 5px;
    line-height: 1;
  }
  .tg-pop-body {
    padding: 10px 12px;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .tg-pop-idrow {
    font-size: 11px;
    color: #475467;
    font-weight: 600;
  }
  .tg-pop-card {
    border: 1px solid #d5d9e2;
    border-left-width: 4px;
    border-radius: 6px;
    padding: 7px 9px;
    background: #ffffff;
  }
  .tg-rail-green { border-left-color: #079455; }
  .tg-rail-yellow { border-left-color: #dc6803; }
  .tg-rail-red { border-left-color: #d92d20; }
  .tg-pop-kicker {
    font-size: 10px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: #475467;
    margin-bottom: 2px;
  }
  .tg-pop-text {
    font-size: 12px;
    color: #101828;
    font-weight: 600;
  }
  .tg-pop-code {
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 11px;
    color: #1e293b;
    background: #f1f5f9;
    padding: 1px 4px;
    border-radius: 3px;
  }
  .tg-pop-foot {
    padding: 8px 12px 10px;
    background: #f8fafc;
    border-top: 1px solid #e2e8f0;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .tg-pop-note {
    font-size: 10.5px;
    color: #64748b;
  }
  .tg-pop-cta {
    display: block;
    text-align: center;
    background: #155eef;
    color: #ffffff !important;
    text-decoration: none !important;
    font-weight: 700;
    font-size: 12px;
    padding: 6px 10px;
    border-radius: 6px;
  }
  .tg-pop-cta:hover {
    background: #004eeb;
  }
`;

let activeDomObserver: MutationObserver | null = null;
const unmatchedKeysForHref = new Set<string>();
let trackedHrefForUnmatched = "";

function isExtensionContextAlive(): boolean {
  // deno-lint-ignore no-explicit-any
  const g = globalThis as any;
  const extApi = g.browser ?? g.chrome;
  return Boolean(extApi?.runtime?.id && typeof extApi.runtime.sendMessage === "function");
}

function disconnectOrphanedObserver(): void {
  if (activeDomObserver) {
    activeDomObserver.disconnect();
    activeDomObserver = null;
  }
}

export function sanitizeShardOrigin(rawOrigin: string | null | undefined): string | null {
  if (!rawOrigin || typeof rawOrigin !== "string") return null;
  const trimmed = rawOrigin.trim().replace(/\/+$/, "");
  if (
    !/^(?:https:\/\/[a-z0-9.-]+(?::\d+)?|http:\/\/(?:localhost|127\.0\.0\.1)(?::\d+)?)(?:\/[^\s?#]*)?$/i.test(trimmed)
  ) {
    return null;
  }
  return trimmed;
}

function getWebExtStorageArea(): {
  get: (keys: string[]) => Promise<Record<string, unknown>>;
} | null {
  // deno-lint-ignore no-explicit-any
  const g = globalThis as any;
  const extApi = g.browser ?? g.chrome;
  if (!extApi || !extApi.storage) return null;
  const area = extApi.storage.sync ?? extApi.storage.local;
  if (!area || typeof area.get !== "function") return null;
  return {
    get: (keys: string[]) =>
      new Promise((resolve) => {
        try {
          const maybePromise = area.get(keys, (res: Record<string, unknown>) => {
            resolve(res ?? {});
          });
          if (maybePromise && typeof maybePromise.then === "function") {
            maybePromise.then((res: Record<string, unknown>) => resolve(res ?? {})).catch(() => resolve({}));
          }
        } catch {
          resolve({});
        }
      }),
  };
}

export async function resolveShardBaseUrl(_doc: Document = document): Promise<string> {
  const storage = getWebExtStorageArea();
  if (storage) {
    const stored = await storage.get([SHARD_ORIGIN_STORAGE_KEY]);
    const configured = sanitizeShardOrigin(stored[SHARD_ORIGIN_STORAGE_KEY] as string | undefined);
    if (configured) return configured;
  }
  return DEFAULT_SHARD_ORIGIN;
}

export async function sha256Prefix3(normalizedKey: string): Promise<string> {
  const bytes = new TextEncoder().encode(normalizedKey);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  const arr = new Uint8Array(digest);
  return (arr[0].toString(16).padStart(2, "0") + arr[1].toString(16).padStart(2, "0")).slice(0, 3);
}

export function normalizeExtractedDoi(raw: string | null | undefined): string | null {
  if (!raw) return null;
  let s = raw.trim();
  try {
    s = decodeURIComponent(s);
  } catch {
    // Keep raw string if malformed percent-encoding
  }
  s = s.replace(/^https?:\/\/(?:dx\.)?doi\.org\//i, "").replace(/^doi:\s*/i, "").trim();
  const m = s.match(/(10\.\d{4,9}\/[^\s?#"<>]+)/i);
  if (!m) return null;
  let doi = m[1].replace(/[.,;]+$/, "");
  const opens = (doi.match(/\(/g) ?? []).length;
  const closes = (doi.match(/\)/g) ?? []).length;
  if (closes > opens && doi.endsWith(")")) {
    doi = doi.slice(0, -1);
  }
  doi = doi.replace(/\/(?:full|fulltext|abstract|abs|pdf|epdf|html|supplemental)$/i, "");
  if (doi.startsWith("10.1101/")) {
    doi = doi.replace(/v\d+$/i, "");
  }
  return doi.length >= 8 ? doi.toLowerCase() : null;
}

function findPrimaryArticleHeading(doc: Document, allowBareH1: boolean = true): Element | null {
  const selectors = [
    "h1.heading-title",
    "h1.content-title",
    "h2.brief-title", // ClinicalTrials.gov Angular v2 study title (`M3`)
    "[data-testid='brief-title']", // ClinicalTrials.gov Angular v2 data-testid
    "ctg-study-overview h1",
    "ctg-study-overview h2",
    "h1.m-article-header__title", // NEJM
    "h1.article-header__title", // Lancet / ACP Annals / AHA / ASCO
    "h1.meta-article-title", // JAMA Network
    "h1.c-article-title", // Nature / Springer / BMC
    "h1.wi-article-title", // Oxford Academic
    "h1.citation__title", // Wiley
    "h1#page-title", // BMJ / medRxiv / bioRxiv
    "h1#screen-reader-main-title", // ScienceDirect
    "h1#artTitle", // PLOS Medicine
    "article h1",
    "main h1",
  ];
  if (allowBareH1) selectors.push("h1");
  for (const sel of selectors) {
    const found = doc.querySelector(sel);
    if (found) return found;
  }
  return null;
}

function extractArticleHeaderIdentifier(doc: Document, url: URL): string | null {
  for (const metaSel of [
    'meta[name="citation_pmid"]',
    'meta[name="ncbi_pmid"]',
    'meta[property="citation_pmid"]',
  ]) {
    const val = doc.querySelector(metaSel)?.getAttribute("content")?.trim();
    if (val && /^\d{5,10}$/.test(val)) {
      return `PMID:${val}`;
    }
  }

  const metaPmc = doc.querySelector('meta[name="citation_pmcid"]')?.getAttribute("content")?.trim();
  if (metaPmc && /^PMC\d{5,10}$/i.test(metaPmc)) {
    return `PMCID:${metaPmc.toUpperCase()}`;
  }

  const doiMetaSelectors = [
    'meta[name="citation_doi"]',
    'meta[name="prism.doi"]',
    'meta[name="PRISM.doi"]',
    'meta[name="dc.identifier"]',
    'meta[name="DC.Identifier"]',
    'meta[name="dc.Identifier"]',
    'meta[name="dc.identifier.doi"]',
    'meta[name="bepress_citation_doi"]',
    'meta[scheme="doi"]',
    'meta[property="og:url"]',
  ];
  for (const sel of doiMetaSelectors) {
    for (const el of Array.from(doc.querySelectorAll(sel))) {
      const doi = normalizeExtractedDoi(el.getAttribute("content"));
      if (doi) return `DOI:${doi}`;
    }
  }

  const dataDoiEl = doc.querySelector("[data-article-doi], article[data-doi], main[data-doi]");
  if (dataDoiEl) {
    const rawAttr = dataDoiEl.getAttribute("data-article-doi") ?? dataDoiEl.getAttribute("data-doi");
    const doi = normalizeExtractedDoi(rawAttr);
    if (doi) return `DOI:${doi}`;
  }

  const headerDoiLink = doc.querySelector<HTMLAnchorElement>(
    'a.citation__doi, .article-header a[href*="doi.org/10."], .meta-citation a[href*="doi.org/10."], a.doi-link[href*="doi.org/10."], a.id-link[href*="doi.org/10."]',
  );
  if (headerDoiLink) {
    const doi = normalizeExtractedDoi(headerDoiLink.getAttribute("href"));
    if (doi) return `DOI:${doi}`;
  }

  const pathDoi = normalizeExtractedDoi(url.pathname);
  // Require at least `<article><h1>`, `<main><h1>`, or a publisher-specific heading class when relying solely on `url.pathname`
  // so Cloudflare 403 `"Just a moment..."` challenge interstitials with a bare `<h1>` are never badged (`Pass B2-Signoff P2`)!
  if (pathDoi && findPrimaryArticleHeading(doc, false) !== null) return `DOI:${pathDoi}`;

  return null;
}

function extractIdentifierFromCitationNode(container: Element): string | null {
  const attrDoi = normalizeExtractedDoi(container.getAttribute("data-doi"));
  if (attrDoi) return `DOI:${attrDoi}`;

  const pmLink = container.querySelector<HTMLAnchorElement>('a[href*="pubmed.ncbi.nlm.nih.gov/"], a[href*="/pubmed/"]');
  if (pmLink) {
    const href = pmLink.getAttribute("href") ?? "";
    const m = href.match(/(?:pubmed\.ncbi\.nlm\.nih\.gov|\/pubmed)\/(\d{5,10})/);
    if (m) return `PMID:${m[1]}`;
  }

  const pmcLink = container.querySelector<HTMLAnchorElement>('a[href*="PMC"]');
  if (pmcLink) {
    const m = (pmcLink.getAttribute("href") ?? "").match(/(PMC\d{5,10})/i);
    if (m) return `PMCID:${m[1].toUpperCase()}`;
  }

  const doiLink = container.querySelector<HTMLAnchorElement>('a[href*="doi.org/10."], a[href*="/doi/10."], a[href*="/doi/full/10."]');
  if (doiLink) {
    const doi = normalizeExtractedDoi(doiLink.getAttribute("href"));
    if (doi) return `DOI:${doi}`;
  }

  const nctLink = container.querySelector<HTMLAnchorElement>('a[href*="clinicaltrials.gov/"]');
  if (nctLink) {
    const m = (nctLink.getAttribute("href") ?? "").match(/(NCT\d{8})/i);
    if (m) return `NCT:${m[1].toUpperCase()}`;
  }

  return null;
}

function anchorAlreadyHasBadge(el: Element): boolean {
  if (el.getAttribute("data-trialglass-badged") === "1") return true;
  if (el.querySelector(".trialglass-inline-badge")) return true;
  const next = el.nextElementSibling;
  if (next && next.classList.contains("trialglass-badge-host")) return true;
  return false;
}

export function extractTargetsFromDom(doc: Document = document, locHref: string = location.href): CitationTarget[] {
  const targets: CitationTarget[] = [];
  const seenElements = new Set<Element>();

  const addTarget = (normalizedKey: string, el: Element | null) => {
    if (!el || seenElements.has(el) || anchorAlreadyHasBadge(el)) return;
    seenElements.add(el);
    targets.push({ normalizedKey, anchorElement: el });
  };

  const url = new URL(locHref, "https://pubmed.ncbi.nlm.nih.gov");
  const host = url.hostname.toLowerCase();

  // 1. PubMed (`pubmed.ncbi.nlm.nih.gov`)
  if (host.includes("pubmed.ncbi.nlm.nih.gov")) {
    const pathPmid = url.pathname.match(/^\/(\d{5,10})\/?$/);
    const metaPmid = doc.querySelector('meta[name="citation_pmid"]')?.getAttribute("content")?.trim();
    const singlePmid = pathPmid?.[1] ?? metaPmid;
    if (singlePmid && /^\d{5,10}$/.test(singlePmid)) {
      addTarget(`PMID:${singlePmid}`, findPrimaryArticleHeading(doc));
    }

    for (const link of Array.from(doc.querySelectorAll("a.docsum-title, .docsum-content a[href]"))) {
      const attrId = link.getAttribute("data-article-id")?.trim();
      const hrefMatch = link.getAttribute("href")?.match(/\/(\d{5,10})\/?/);
      const pmid = attrId ?? hrefMatch?.[1];
      if (pmid && /^\d{5,10}$/.test(pmid)) {
        addTarget(`PMID:${pmid}`, link);
      }
    }
    return targets;
  }

  // 2. PubMed Central (`pmc.ncbi.nlm.nih.gov` / `ncbi.nlm.nih.gov/pmc`) & Europe PMC (`europepmc.org`)
  if (
    host.includes("pmc.ncbi.nlm.nih.gov") ||
    url.pathname.toLowerCase().includes("/pmc/articles/") ||
    host.includes("europepmc.org")
  ) {
    const pmcMatch = url.pathname.match(/(PMC\d{5,10})/i);
    const epmcMedMatch = url.pathname.match(/\/article\/MED\/(\d{5,10})/i);
    const metaPmid = doc.querySelector('meta[name="citation_pmid"]')?.getAttribute("content")?.trim();
    const heading = findPrimaryArticleHeading(doc);
    if (pmcMatch) {
      addTarget(`PMCID:${pmcMatch[1].toUpperCase()}`, heading);
    } else if (epmcMedMatch) {
      addTarget(`PMID:${epmcMedMatch[1]}`, heading);
    } else if (metaPmid && /^\d{5,10}$/.test(metaPmid)) {
      addTarget(`PMID:${metaPmid}`, heading);
    }

    for (const link of Array.from(doc.querySelectorAll('a.resultLink[href], .results-list-item a[href*="/article/"]'))) {
      const href = link.getAttribute("href") ?? "";
      const mMed = href.match(/\/article\/MED\/(\d{5,10})/i);
      const mPmc = href.match(/(PMC\d{5,10})/i);
      if (mMed) addTarget(`PMID:${mMed[1]}`, link);
      else if (mPmc) addTarget(`PMCID:${mPmc[1].toUpperCase()}`, link);
    }
    return targets;
  }

  // 3. ClinicalTrials.gov (`clinicaltrials.gov`)
  if (host.includes("clinicaltrials.gov")) {
    const nctPath = url.pathname.match(/(NCT\d{8})/i);
    const pageNct = nctPath ? nctPath[1].toUpperCase() : null;
    if (pageNct) {
      addTarget(`NCT:${pageNct}`, findPrimaryArticleHeading(doc));
    }
    for (const link of Array.from(doc.querySelectorAll('a[href*="/study/NCT"], a[href*="/show/NCT"]'))) {
      const rawHref = link.getAttribute("href") ?? "";
      const m = rawHref.match(/(NCT\d{8})/i);
      if (!m) continue;
      const linkNct = m[1].toUpperCase();
      // Skip same-study navigation tabs (`/study/NCT...?tab=...`) and sidebar anchors (`/study/NCT...#...`) (`Pass B2-Signoff P1`)!
      if (pageNct && linkNct === pageNct) continue;
      if (/[?#]/.test(rawHref) && (/\btab=/i.test(rawHref) || rawHref.includes("#"))) continue;
      addTarget(`NCT:${linkNct}`, link);
    }
    return targets;
  }

  // 4. Google Scholar (`scholar.google.com`)
  if (host.includes("scholar.google.")) {
    for (const card of Array.from(doc.querySelectorAll(".gs_r, .gs_ri"))) {
      const titleHeading = card.querySelector("h3.gs_rt");
      if (!titleHeading || seenElements.has(titleHeading)) continue;
      let resolvedKey: string | null = null;
      for (const a of Array.from(card.querySelectorAll<HTMLAnchorElement>("a[href]"))) {
        const href = a.getAttribute("href") ?? "";
        const pm = href.match(/pubmed\.ncbi\.nlm\.nih\.gov\/(\d{5,10})/);
        if (pm) {
          resolvedKey = `PMID:${pm[1]}`;
          break;
        }
        const pmc = href.match(/(PMC\d{5,10})/i);
        if (pmc) {
          resolvedKey = `PMCID:${pmc[1].toUpperCase()}`;
          break;
        }
        const doi = normalizeExtractedDoi(href);
        if (doi) {
          resolvedKey = `DOI:${doi}`;
          break;
        }
      }
      if (!resolvedKey) {
        const txtNct = card.textContent?.match(/\b(NCT\d{8})\b/i);
        if (txtNct) resolvedKey = `NCT:${txtNct[1].toUpperCase()}`;
      }
      if (resolvedKey) {
        addTarget(resolvedKey, titleHeading);
      }
    }
    return targets;
  }

  // 5. Major Medical Journals
  if (!host.includes("wikipedia.org")) {
    const headerKey = extractArticleHeaderIdentifier(doc, url);
    if (headerKey) {
      addTarget(headerKey, findPrimaryArticleHeading(doc));
    }
  }

  // 6. Wikipedia Medical Footnotes (`*.wikipedia.org`) & Cross-Journal Reference Bibliographies
  const refSelector = [
    "li[id^='cite_note']",
    ".reference-text",
    "cite.citation",
    "li.c-article-references__item",
    "li[data-doi]",
    ".references__item",
    ".ref-list li",
    ".citation-content",
  ].join(", ");

  for (const container of Array.from(doc.querySelectorAll(refSelector))) {
    const outerLi = container.closest("li[id^='cite_note'], li.c-article-references__item, li[data-doi], .references__item");
    if (outerLi && outerLi !== container) continue;
    const key = extractIdentifierFromCitationNode(container);
    if (key) {
      addTarget(key, container);
    }
  }

  return targets;
}

async function queryPrivilegedBackgroundOnly(
  keys: string[],
  fallbackOrigin: string,
): Promise<{ shardOrigin: string; matches: Record<string, CompactBadgeEntry> }> {
  // Security & Privacy Invariant (`Pass B P1 #3`): Content scripts MUST NEVER call `fetch()` from the host page!
  // If the extension context was invalidated/orphaned after reload or update (`!runtime?.id`), disconnect cleanly with 0 network requests.
  if (!isExtensionContextAlive()) {
    disconnectOrphanedObserver();
    return { shardOrigin: fallbackOrigin, matches: {} };
  }
  // deno-lint-ignore no-explicit-any
  const g = globalThis as any;
  const extApi = g.browser ?? g.chrome;

  const bgResp = await new Promise<{ shardOrigin?: string; matches?: Record<string, CompactBadgeEntry> } | null>(
    (resolve) => {
      try {
        const maybePromise = extApi.runtime.sendMessage(
          { type: "TRIALGLASS_BATCH_LOOKUP", keys },
          (resp: { shardOrigin?: string; matches?: Record<string, CompactBadgeEntry> }) => {
            if (extApi.runtime?.lastError) {
              resolve(null);
              return;
            }
            resolve(resp ?? null);
          },
        );
        if (maybePromise && typeof maybePromise.then === "function") {
          maybePromise
            .then((resp: { shardOrigin?: string; matches?: Record<string, CompactBadgeEntry> }) => resolve(resp ?? null))
            .catch(() => resolve(null));
        }
      } catch {
        disconnectOrphanedObserver();
        resolve(null);
      }
    },
  );
  if (bgResp && bgResp.matches) {
    return {
      shardOrigin: sanitizeShardOrigin(bgResp.shardOrigin) ?? fallbackOrigin,
      matches: bgResp.matches,
    };
  }
  return { shardOrigin: fallbackOrigin, matches: {} };
}

let activeOpenPopoverClose: (() => void) | null = null;

function formatPillGoalSegment(status: string): { text: string; tone: "green" | "yellow" | "red" } {
  switch (status) {
    case "CONSISTENT_PRE_REGISTERED":
      return { text: "✓ Goal Matches", tone: "green" };
    case "AMENDED_PRE_COMPLETION":
      return { text: "▲ Updated Early", tone: "yellow" };
    case "PRIMARY_ENDPOINT_DIFFERS_FROM_BASELINE":
      return { text: "● Goal Differs", tone: "red" };
    case "SECONDARY_SUBSTUDY_SCOPE":
      return { text: "Sub-Study", tone: "yellow" };
    case "NO_ARCHIVED_PRE_COMPLETION_BASELINE":
      return { text: "▲ Post-Cutoff Reg.", tone: "yellow" };
    default:
      return { text: "Registry Check", tone: "yellow" };
  }
}

function formatPillSaeSegment(entry: CompactBadgeEntry): string {
  if (entry.sae_status === "NO_POSTED_REGISTRY_SAES") {
    return "No Safety Table";
  }
  return `${Number(entry.reg_sae || 0).toLocaleString()} Registry SAEs`;
}

async function resolveDefaultAudienceMode(): Promise<ExtensionAudienceMode> {
  const storage = getWebExtStorageArea();
  if (storage) {
    const stored = await storage.get([AUDIENCE_MODE_STORAGE_KEY]);
    if (stored[AUDIENCE_MODE_STORAGE_KEY] === "clinician") return "clinician";
  }
  return "patient";
}

function mountShadowBadge(
  anchorElement: Element,
  entry: CompactBadgeEntry,
  renderElapsedMs: number,
  baseUrl: string,
  defaultAudienceMode: ExtensionAudienceMode = "patient",
): void {
  const host = document.createElement("span");
  host.className = "trialglass-inline-badge trialglass-badge-host";
  host.setAttribute("data-testid", "trialglass-extension-badge-host");
  // Closed Shadow DOM (`Pass B P1 #4`): untrusted host-page scripts cannot inspect or tamper with `host.shadowRoot`
  // or read any user-configured custom mirror URL (`Pass B P2`).
  const shadow = host.attachShadow({ mode: "closed" });

  const styleEl = document.createElement("style");
  styleEl.textContent = SHADOW_BADGE_CSS;

  const badge = document.createElement("a");
  const level = entry.overall_badge.toLowerCase();
  const goalSeg = formatPillGoalSegment(entry.outcome_status);
  const saeSegText = formatPillSaeSegment(entry);

  const buildTargetHref = (mode: ExtensionAudienceMode): string =>
    `${baseUrl}/#q=PMID:${encodeURIComponent(entry.pmid)}${mode === "clinician" ? "&mode=clinician" : ""}`;

  badge.className = `tg-badge tg-${level}`;
  badge.setAttribute("data-testid", "trialglass-extension-badge");
  badge.setAttribute("data-nct-id", entry.nct_id);
  badge.setAttribute("data-pmid", entry.pmid);
  badge.setAttribute("data-badge-level", entry.overall_badge);
  badge.setAttribute("data-trialglass-render-ms", renderElapsedMs.toFixed(2));
  badge.href = buildTargetHref(defaultAudienceMode);
  badge.target = "_blank";
  badge.rel = "noopener noreferrer";
  badge.setAttribute("aria-expanded", "false");

  const brandSpan = document.createElement("span");
  brandSpan.className = "tg-brand-cap";
  brandSpan.textContent = "TrialGlass";

  const goalSpan = document.createElement("span");
  goalSpan.className = `tg-sig-goal tg-tone-${goalSeg.tone}`;
  goalSpan.textContent = goalSeg.text;

  const saeSpan = document.createElement("span");
  saeSpan.className = "tg-sig-sae";
  saeSpan.textContent = saeSegText;

  badge.appendChild(brandSpan);
  badge.appendChild(goalSpan);
  badge.appendChild(saeSpan);
  badge.title = `${entry.outcome_headline} | ${entry.safety_headline} — Click to preview Clinical Study Facts`;

  // Closed-Shadow On-Page Mini Facts Box Popover
  const popover = document.createElement("div");
  popover.className = "tg-popover";
  popover.setAttribute("data-testid", "trialglass-extension-popover");
  popover.setAttribute("role", "dialog");
  popover.setAttribute("aria-label", `TrialGlass Study Facts preview for ${entry.nct_id}`);
  popover.hidden = true;

  let popoverMode: ExtensionAudienceMode = defaultAudienceMode;

  const renderPopoverContents = () => {
    popover.replaceChildren();

    const head = document.createElement("div");
    head.className = "tg-pop-head";

    const stamp = document.createElement("span");
    stamp.className = "tg-pop-stamp";
    stamp.textContent = "Clinical Study Facts";

    const controls = document.createElement("div");
    controls.className = "tg-pop-controls";

    const modeGroup = document.createElement("div");
    modeGroup.className = "tg-mode-group";

    const btnPatient = document.createElement("button");
    btnPatient.type = "button";
    btnPatient.setAttribute("data-testid", "tg-popover-mode-patient");
    btnPatient.className = popoverMode === "patient" ? "tg-mode-pill active" : "tg-mode-pill";
    btnPatient.textContent = "Patient";
    btnPatient.addEventListener("click", (ev) => {
      ev.stopPropagation();
      popoverMode = "patient";
      renderPopoverContents();
    });

    const btnClinician = document.createElement("button");
    btnClinician.type = "button";
    btnClinician.setAttribute("data-testid", "tg-popover-mode-clinician");
    btnClinician.className = popoverMode === "clinician" ? "tg-mode-pill active" : "tg-mode-pill";
    btnClinician.textContent = "Clinician";
    btnClinician.addEventListener("click", (ev) => {
      ev.stopPropagation();
      popoverMode = "clinician";
      renderPopoverContents();
    });

    modeGroup.appendChild(btnPatient);
    modeGroup.appendChild(btnClinician);

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "tg-close-btn";
    closeBtn.setAttribute("data-testid", "tg-popover-close");
    closeBtn.setAttribute("aria-label", "Close preview");
    closeBtn.textContent = "✕";
    closeBtn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      closePopover();
    });

    controls.appendChild(modeGroup);
    controls.appendChild(closeBtn);
    head.appendChild(stamp);
    head.appendChild(controls);

    const body = document.createElement("div");
    body.className = "tg-pop-body";

    const idRow = document.createElement("div");
    idRow.className = "tg-pop-idrow";
    idRow.textContent = `U.S. Registry: ${entry.nct_id} • PubMed: PMID:${entry.pmid}`;
    body.appendChild(idRow);

    const goalCard = document.createElement("div");
    goalCard.className = `tg-pop-card tg-rail-${goalSeg.tone}`;
    const gk = document.createElement("div");
    gk.className = "tg-pop-kicker";
    gk.textContent = popoverMode === "clinician" ? "1. Zarin / CONSORT Primary Outcome Screen" : "1. Main Study Goal Check";
    const gt = document.createElement("div");
    gt.className = "tg-pop-text";
    gt.textContent = entry.outcome_headline || goalSeg.text;
    goalCard.appendChild(gk);
    goalCard.appendChild(gt);
    if (popoverMode === "clinician") {
      const gc = document.createElement("div");
      gc.style.marginTop = "4px";
      const codeEl = document.createElement("span");
      codeEl.className = "tg-pop-code";
      codeEl.textContent = entry.outcome_status;
      gc.appendChild(codeEl);
      goalCard.appendChild(gc);
    }
    body.appendChild(goalCard);

    const saeTone = entry.sae_status === "CONSISTENT_SAE_REPORTING" ? "green" : "yellow";
    const saeCard = document.createElement("div");
    saeCard.className = `tg-pop-card tg-rail-${saeTone}`;
    const sk = document.createElement("div");
    sk.className = "tg-pop-kicker";
    sk.textContent = popoverMode === "clinician"
      ? "2. Federal AdverseEventsModule Integer Counts"
      : "2. Official U.S. Federal Safety Table";
    const st = document.createElement("div");
    st.className = "tg-pop-text";
    st.textContent = entry.sae_status === "NO_POSTED_REGISTRY_SAES"
      ? "No numeric Serious Adverse Event table posted on ClinicalTrials.gov."
      : `${Number(entry.reg_sae || 0).toLocaleString()} participants with Serious Adverse Events • ${Number(entry.reg_deaths || 0).toLocaleString()} all-cause deaths recorded.`;
    saeCard.appendChild(sk);
    saeCard.appendChild(st);
    if (popoverMode === "clinician") {
      const sc = document.createElement("div");
      sc.style.marginTop = "4px";
      const codeEl = document.createElement("span");
      codeEl.className = "tg-pop-code";
      codeEl.textContent = entry.sae_status;
      sc.appendChild(codeEl);
      saeCard.appendChild(sc);
    } else if (entry.safety_headline) {
      const sh = document.createElement("div");
      sh.style.marginTop = "3px";
      sh.style.fontSize = "11.5px";
      sh.style.color = "#475467";
      sh.textContent = entry.safety_headline;
      saeCard.appendChild(sh);
    }
    body.appendChild(saeCard);

    const foot = document.createElement("div");
    foot.className = "tg-pop-foot";
    const note = document.createElement("div");
    note.className = "tg-pop-note";
    note.textContent = "Automated public-record comparison; differences may reflect documented protocol updates. Not medical advice.";

    const cta = document.createElement("a");
    cta.className = "tg-pop-cta";
    cta.setAttribute("data-testid", "tg-popover-open-full");
    cta.href = buildTargetHref(popoverMode);
    cta.target = "_blank";
    cta.rel = "noopener noreferrer";
    cta.textContent = popoverMode === "clinician"
      ? "Open 5-Element Proof & Timeline on TrialGlass.org →"
      : "Open Full Study Facts & Doctor PDF on TrialGlass.org →";

    foot.appendChild(note);
    foot.appendChild(cta);

    popover.appendChild(head);
    popover.appendChild(body);
    popover.appendChild(foot);
  };

  const positionPopover = () => {
    const rect = badge.getBoundingClientRect();
    const popWidth = Math.min(364, Math.max(260, globalThis.innerWidth - 24));
    let left = rect.left;
    if (left + popWidth > globalThis.innerWidth - 12) {
      left = Math.max(12, globalThis.innerWidth - popWidth - 12);
    }
    let top = rect.bottom + 6;
    if (top + 280 > globalThis.innerHeight && rect.top > 290) {
      top = Math.max(12, rect.top - 275);
    }
    popover.style.left = `${Math.round(left)}px`;
    popover.style.top = `${Math.round(top)}px`;
  };

  const onDocClickOutside = (ev: MouseEvent) => {
    if (ev.target !== host) {
      closePopover();
    }
  };

  const onDocKeyDown = (ev: KeyboardEvent) => {
    if (ev.key === "Escape") {
      closePopover();
    }
  };

  const closePopover = () => {
    if (popover.hidden) return;
    popover.hidden = true;
    badge.setAttribute("aria-expanded", "false");
    document.removeEventListener("click", onDocClickOutside);
    document.removeEventListener("keydown", onDocKeyDown);
    if (activeOpenPopoverClose === closePopover) {
      activeOpenPopoverClose = null;
    }
  };

  const openPopover = () => {
    if (activeOpenPopoverClose && activeOpenPopoverClose !== closePopover) {
      activeOpenPopoverClose();
    }
    renderPopoverContents();
    popover.hidden = false;
    positionPopover();
    badge.setAttribute("aria-expanded", "true");
    activeOpenPopoverClose = closePopover;
    setTimeout(() => {
      document.addEventListener("click", onDocClickOutside);
      document.addEventListener("keydown", onDocKeyDown);
    }, 0);
  };

  badge.addEventListener("click", (ev: MouseEvent) => {
    if (ev.button === 0 && !ev.metaKey && !ev.ctrlKey && !ev.shiftKey && !ev.altKey) {
      ev.preventDefault();
      ev.stopPropagation();
      if (popover.hidden) {
        openPopover();
      } else {
        closePopover();
      }
    }
  });

  popover.addEventListener("click", (ev: MouseEvent) => {
    ev.stopPropagation();
  });

  shadow.appendChild(styleEl);
  shadow.appendChild(badge);
  shadow.appendChild(popover);

  anchorElement.setAttribute("data-trialglass-badged", "1");
  // Place sibling container outside `<h1>`/`<h2>`/`<h3>` headings so article title copy & screen-reader headings stay clean (`M3`)
  const tag = anchorElement.tagName.toUpperCase();
  if ((tag === "H1" || tag === "H2" || tag === "H3" || tag === "A") && anchorElement.parentElement) {
    anchorElement.insertAdjacentElement("afterend", host);
  } else {
    anchorElement.appendChild(host);
  }
}

export function clearInjectedBadges(doc: Document = document): void {
  doc.querySelectorAll(".trialglass-inline-badge, .trialglass-badge-host").forEach((el) => el.remove());
  doc.querySelectorAll("[data-trialglass-badged]").forEach((el) => el.removeAttribute("data-trialglass-badged"));
  unmatchedKeysForHref.clear();
}

export async function scanAndInjectBadges(): Promise<{
  shardOrigin: string;
  targetsFound: number;
  badgesInjected: number;
  domAndRenderMs: number;
  totalWithFetchMs: number;
}> {
  if (!isExtensionContextAlive()) {
    disconnectOrphanedObserver();
    return {
      shardOrigin: DEFAULT_SHARD_ORIGIN,
      targetsFound: 0,
      badgesInjected: 0,
      domAndRenderMs: 0,
      totalWithFetchMs: 0,
    };
  }
  const fallbackUrl = await resolveShardBaseUrl(document);
  const defaultMode = await resolveDefaultAudienceMode();
  const t0 = performance.now();
  if (location.href !== trackedHrefForUnmatched) {
    trackedHrefForUnmatched = location.href;
    unmatchedKeysForHref.clear();
  }
  // Clean up any stale `[data-trialglass-badged]` flags if external scripts cleared `.trialglass-inline-badge` hosts
  document.querySelectorAll("[data-trialglass-badged]").forEach((el) => {
    const hasChild = !!el.querySelector(".trialglass-inline-badge");
    const hasNext = !!el.nextElementSibling?.classList.contains("trialglass-badge-host");
    if (!hasChild && !hasNext) {
      el.removeAttribute("data-trialglass-badged");
    }
  });

  const startHref = location.href;
  const targets = extractTargetsFromDom(document, startHref).filter(
    (t) => !anchorAlreadyHasBadge(t.anchorElement) && !unmatchedKeysForHref.has(t.normalizedKey),
  );
  if (targets.length === 0) {
    const dt = performance.now() - t0;
    return { shardOrigin: fallbackUrl, targetsFound: 0, badgesInjected: 0, domAndRenderMs: dt, totalWithFetchMs: dt };
  }

  const uniqueKeys = Array.from(new Set(targets.map((t) => t.normalizedKey)));
  const domScanElapsed = performance.now() - t0;

  const { shardOrigin, matches } = await queryPrivilegedBackgroundOnly(uniqueKeys, fallbackUrl);
  // Drop stale response if SPA navigated to a different URL while awaiting background worker (`Pass B2-Signoff P2`)
  if (location.href !== startHref) {
    const dt = performance.now() - t0;
    return { shardOrigin, targetsFound: targets.length, badgesInjected: 0, domAndRenderMs: domScanElapsed, totalWithFetchMs: dt };
  }
  for (const k of uniqueKeys) {
    if (!matches[k]) unmatchedKeysForHref.add(k);
  }

  const tRenderStart = performance.now();
  let injected = 0;
  for (const gt of targets) {
    const entry = matches[gt.normalizedKey];
    if (!entry || anchorAlreadyHasBadge(gt.anchorElement)) continue;
    const renderMs = domScanElapsed + (performance.now() - tRenderStart);
    mountShadowBadge(gt.anchorElement, entry, renderMs, shardOrigin, defaultMode);
    injected++;
  }
  const domAndRenderMs = domScanElapsed + (performance.now() - tRenderStart);
  const totalWithFetchMs = performance.now() - t0;

  return {
    shardOrigin,
    targetsFound: targets.length,
    badgesInjected: injected,
    domAndRenderMs,
    totalWithFetchMs,
  };
}

// Auto-run & observe SPA route/DOM mutations strictly inside the isolated content-script world
if (typeof document !== "undefined" && document.documentElement) {
  // deno-lint-ignore no-explicit-any
  const g = globalThis as any;
  const extApi = g.browser ?? g.chrome;

  if (extApi?.storage?.onChanged?.addListener) {
    extApi.storage.onChanged.addListener((changes: Record<string, unknown>) => {
      if (SHARD_ORIGIN_STORAGE_KEY in changes || AUDIENCE_MODE_STORAGE_KEY in changes) {
        clearInjectedBadges(document);
        void scanAndInjectBadges();
      }
    });
  }

  // Trailing-throttled SPA / dynamic DOM observer (never starves under continuous churn; disconnects if orphaned — Pass B P2)
  let scanTimer: ReturnType<typeof setTimeout> | null = null;
  let windowFirstQueuedAt: number | null = null;
  let lastHref = location.href;
  const runScheduledScan = () => {
    scanTimer = null;
    windowFirstQueuedAt = null;
    if (!isExtensionContextAlive()) {
      disconnectOrphanedObserver();
      return;
    }
    if (location.href !== lastHref) {
      lastHref = location.href;
      clearInjectedBadges(document);
    }
    void scanAndInjectBadges();
  };
  const scheduleRescan = () => {
    if (!isExtensionContextAlive()) {
      disconnectOrphanedObserver();
      return;
    }
    const now = performance.now();
    if (windowFirstQueuedAt === null) windowFirstQueuedAt = now;
    if (now - windowFirstQueuedAt >= 600) {
      if (scanTimer !== null) clearTimeout(scanTimer);
      runScheduledScan();
      return;
    }
    if (scanTimer !== null) clearTimeout(scanTimer);
    scanTimer = setTimeout(runScheduledScan, 180);
  };

  if (typeof MutationObserver !== "undefined" && document.body && isExtensionContextAlive()) {
    activeDomObserver = new MutationObserver((mutations) => {
      for (const m of mutations) {
        for (const n of Array.from(m.addedNodes)) {
          if (n instanceof Element && !n.classList.contains("trialglass-badge-host")) {
            scheduleRescan();
            return;
          }
        }
      }
    });
    activeDomObserver.observe(document.body, { childList: true, subtree: true });
  }
  globalThis.addEventListener?.("popstate", scheduleRescan);
  globalThis.addEventListener?.("hashchange", scheduleRescan);

  void scanAndInjectBadges();
}
