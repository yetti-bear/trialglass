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
  }
  .tg-badge {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 2px 8px;
    border-radius: 999px;
    font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
    font-size: 11.5px;
    font-weight: 700;
    line-height: 1.35;
    text-decoration: none !important;
    border: 1px solid;
    cursor: pointer;
    box-sizing: border-box;
  }
  .tg-red {
    background: #fef3f2;
    color: #912018 !important;
    border-color: #f04438;
  }
  .tg-yellow {
    background: #fffaeb;
    color: #7a2e0e !important;
    border-color: #f79009;
  }
  .tg-green {
    background: #ecfdf3;
    color: #05603a !important;
    border-color: #12b76a;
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

function mountShadowBadge(
  anchorElement: Element,
  entry: CompactBadgeEntry,
  renderElapsedMs: number,
  baseUrl: string,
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
  badge.className = `tg-badge tg-${level}`;
  badge.setAttribute("data-testid", "trialglass-extension-badge");
  badge.setAttribute("data-nct-id", entry.nct_id);
  badge.setAttribute("data-pmid", entry.pmid);
  badge.setAttribute("data-badge-level", entry.overall_badge);
  badge.setAttribute("data-trialglass-render-ms", renderElapsedMs.toFixed(2));
  badge.href = `${baseUrl}/#q=PMID:${encodeURIComponent(entry.pmid)}`;
  badge.target = "_blank";
  badge.rel = "noopener noreferrer";

  const dot = entry.overall_badge === "RED" ? "●" : entry.overall_badge === "YELLOW" ? "▲" : "✓";
  badge.textContent = `${dot} TrialGlass ${entry.overall_badge}: ${entry.nct_id} (${entry.outcome_status} | Reg SAEs: ${entry.reg_sae}, Deaths: ${entry.reg_deaths})`;
  badge.title = `${entry.outcome_headline} | ${entry.safety_headline} (Educational public-record display; not medical advice)`;

  shadow.appendChild(styleEl);
  shadow.appendChild(badge);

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
    mountShadowBadge(gt.anchorElement, entry, renderMs, shardOrigin);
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
      if (SHARD_ORIGIN_STORAGE_KEY in changes) {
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
