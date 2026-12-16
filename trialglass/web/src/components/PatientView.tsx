/**
 * Dual-Audience Clinical Study Facts Observatory (`web/src/components/PatientView.tsx`).
 *
 * Modes:
 * - `Patient & Public` (Default): Harding-Center / Cochrane "Clinical Study Facts" Box with plain-English
 *   study goal comparisons, natural-frequency safety proportion bars (` per 1,000 participants`), 3 calm
 *   clinician appointment questions + 1-page PDF download, and zero raw hashes or developer enums.
 * - `Clinician & Researcher`: Unlocks the inline SVG Longitudinal Registration-to-Publication Timeline,
 *   diff-highlighted Zarin/CONSORT 5-element matrix, deterministic integer per-arm & MedDRA SAE tables,
 *   cryptographic k-anonymous shard receipt, JSON/citation export, and corpus explorer facets.
 */

import { h } from "../lib/dom_jsx.ts";
import { CatalogItem, PubAuditCard } from "../lib/shard_client.ts";
import { triggerDoctorPdfDownload } from "../lib/doctor_pdf_generator.ts";
import {
  formatReadableQuote,
  humanOutcomeLabel,
  humanOverallBannerText,
  humanSaeLabel,
  LongitudinalTimelineSvg,
  SafetyFactsVisual,
} from "./ClinicalVisuals.tsx";

export type AudienceMode = "patient" | "clinician";
export type ShowcaseCategoryId = "household_safety" | "goal_differences" | "early_updates";
export type ActiveCatalogFacet = "goal_diff" | "early_update" | "goal_match" | "sae_gap" | "top_journals";
export type CatalogFacet = "all" | ActiveCatalogFacet;
export type BadgeColor = "RED" | "YELLOW" | "GREEN";
export type CatalogBadgeFilter = "ALL" | BadgeColor;
export type CatalogSortKey = "default" | "sae_desc" | "sae_asc" | "deaths_desc" | "year_desc";

export interface PatientViewProps {
  audienceMode: AudienceMode;
  showcaseCategory: ShowcaseCategoryId;
  selectedFacets: ActiveCatalogFacet[];
  selectedBadges: BadgeColor[];
  catalogSort: CatalogSortKey;
  selectedFromTablePmid: string | null;
  factsFlashActive: boolean;
  actionFeedback: string | null;
  query: string;
  loading: boolean;
  error: string | null;
  activeCard: PubAuditCard | null;
  lastShardPrefix: string | null;
  lastNormalizedKey: string | null;
  catalog: CatalogItem[];
  catalogFilter: string;
  catalogVisibleLimit: number;
  onAudienceModeChange: (mode: AudienceMode) => void;
  onShowcaseCategoryChange: (cat: ShowcaseCategoryId) => void;
  onToggleCatalogFacet: (facet: CatalogFacet) => void;
  onToggleCatalogBadge: (badge: CatalogBadgeFilter) => void;
  onCatalogSortChange: (sortKey: CatalogSortKey) => void;
  onResetAllCatalogFilters: () => void;
  onSelectFromTable: (pmid: string) => void;
  onJumpBackToTableRow: () => void;
  onExportJson: (card: PubAuditCard) => void;
  onCopyCitation: (card: PubAuditCard) => void;
  onSearch: (q: string) => void;
  onCatalogFilterChange: (val: string) => void;
  onCatalogShowMore: () => void;
}

interface ShowcaseStudyItem {
  pmid: string;
  nctId: string;
  name: string;
  journalYear: string;
  participantsLabel: string;
  goalChip: string;
  goalTone: "green" | "yellow" | "red";
  saeChip: string;
  saeTone: "green" | "yellow" | "red";
  takeaway: string;
}

const SHOWCASE_CATEGORIES: Record<
  ShowcaseCategoryId,
  { label: string; description: string; items: ShowcaseStudyItem[] }
> = {
  household_safety: {
    label: "Household-Name Drugs & Safety Context",
    description:
      "Landmark trials where the primary study goal matched pre-registration, while thousands of Serious Adverse Events recorded on ClinicalTrials.gov were not stated as numeric totals in the article abstract.",
    items: [
      {
        pmid: "37952131",
        nctId: "NCT03574597",
        name: "Semaglutide (Wegovy — SELECT Obesity CV Trial)",
        journalYear: "NEJM • 2023",
        participantsLabel: "17,604 participants",
        goalChip: "✓ Goal Matches",
        goalTone: "green",
        saeChip: "6,145 Federal SAEs • 831 Deaths",
        saeTone: "yellow",
        takeaway: "3-point MACE cardiovascular primary goal matched 2018 registration; abstract omits the 6,145-participant federal SAE count.",
      },
      {
        pmid: "41406444",
        nctId: "NCT04255433",
        name: "Tirzepatide vs. Dulaglutide (Mounjaro / Trulicity — SURPASS-CVOT)",
        journalYear: "NEJM • 2025",
        participantsLabel: "13,299 participants",
        goalChip: "✓ Goal Matches",
        goalTone: "green",
        saeChip: "4,238 Federal SAEs • 1,238 Deaths",
        saeTone: "yellow",
        takeaway: "MACE-3 cardiovascular goal matched 2020 registration; 4,238 participants with SAEs tabulated on ClinicalTrials.gov.",
      },
      {
        pmid: "26551272",
        nctId: "NCT01206062",
        name: "Intensive Blood-Pressure Control (NIH SPRINT)",
        journalYear: "NEJM • 2015",
        participantsLabel: "9,361 participants",
        goalChip: "✓ Goal Matches",
        goalTone: "green",
        saeChip: "3,529 Federal SAEs • 365 Deaths",
        saeTone: "yellow",
        takeaway: "Composite cardiovascular goal matched 2010 baseline across multi-paper follow-up; 3,529 participants had posted SAEs.",
      },
      {
        pmid: "26412456",
        nctId: "NCT01673867",
        name: "Nivolumab vs. Docetaxel (Opdivo — CheckMate 057)",
        journalYear: "NEJM • 2015",
        participantsLabel: "615 participants",
        goalChip: "✓ Goal Matches",
        goalTone: "green",
        saeChip: "348 Federal SAEs • 540 Deaths",
        saeTone: "yellow",
        takeaway: "Overall survival primary endpoint matched pre-registration; federal safety table details 348 SAE-affected participants.",
      },
    ],
  },
  goal_differences: {
    label: "Primary Study Goal Differences",
    description:
      "Verified randomized trials where the published primary endpoint measurement or follow-up horizon differed from the earliest archived pre-completion ClinicalTrials.gov record.",
    items: [
      {
        pmid: "34807241",
        nctId: "NCT04377711",
        name: "Inhaled Ciclesonide for Outpatient COVID-19",
        journalYear: "JAMA Intern Med • 2022",
        participantsLabel: "400 participants",
        goalChip: "● Goal Differs",
        goalTone: "red",
        saeChip: "10 Federal SAEs • 0 Deaths",
        saeTone: "yellow",
        takeaway: "May 2020 baseline registered Day-30 hospital admission or death; published primary endpoint evaluated time to symptom alleviation.",
      },
      {
        pmid: "26529159",
        nctId: "NCT01146873",
        name: "Pediatric HIV Efavirenz Switch (COMPare Benchmark)",
        journalYear: "JAMA • 2015",
        participantsLabel: "298 participants",
        goalChip: "● Goal Differs",
        goalTone: "red",
        saeChip: "2 Federal SAEs • 0 Deaths",
        saeTone: "yellow",
        takeaway: "2010 registry baseline specified viral rebound >1,000 copies/mL at 24 weeks; article reported >50 copies/mL at 48 weeks.",
      },
      {
        pmid: "34015342",
        nctId: "NCT03926117",
        name: "Ziltivekimab IL-6 Inhibition in CKD (RESCUE)",
        journalYear: "The Lancet • 2021",
        participantsLabel: "261 participants",
        goalChip: "● Window Differs",
        goalTone: "red",
        saeChip: "40 Federal SAEs • 1 Death",
        saeTone: "yellow",
        takeaway: "2019 pre-completion archive listed CRP inflammation at 24 weeks; published primary analysis evaluated hs-CRP at 12 weeks.",
      },
      {
        pmid: "37060545",
        nctId: "NCT03788434",
        name: "VE303 Microbiome Consortium for C. difficile",
        journalYear: "JAMA • 2023",
        participantsLabel: "78 participants",
        goalChip: "● Window Differs",
        goalTone: "red",
        saeChip: "7 Federal SAEs • 0 Deaths",
        saeTone: "yellow",
        takeaway: "2019 archive recorded Phase 3 dose selection / CDI recurrence over 24 weeks; published primary evaluated recurrence at 8 weeks.",
      },
    ],
  },
  early_updates: {
    label: "Transparent Early Updates",
    description:
      "Trials whose investigators updated the primary endpoint on ClinicalTrials.gov prior to primary completion/unblinding — showing how 118 monthly AACT archives distinguish early protocol updates from post-completion shifts.",
    items: [
      {
        pmid: "32445440",
        nctId: "NCT04280705",
        name: "Remdesivir for COVID-19 (Veklury — NIH ACTT-1)",
        journalYear: "NEJM • 2020",
        participantsLabel: "1,062 participants",
        goalChip: "▲ Updated Pre-Completion",
        goalTone: "yellow",
        saeChip: "✓ 294 SAEs Reported in Both",
        saeTone: "green",
        takeaway: "Updated April 2, 2020 prior to unblinding from Day-15 ordinal distribution to time to recovery through 28 days.",
      },
      {
        pmid: "38848477",
        nctId: "NCT05576662",
        name: "Nirmatrelvir-Ritonavir for Long COVID (Paxlovid — STOP-PASC)",
        journalYear: "JAMA Intern Med • 2024",
        participantsLabel: "155 participants",
        goalChip: "▲ Updated Pre-Completion",
        goalTone: "yellow",
        saeChip: "4 Federal SAEs • 0 Deaths",
        saeTone: "yellow",
        takeaway: "Updated in pre-completion AACT snapshot from Week-10 PROMIS Fatigue score to pooled severity of 6 Long COVID symptoms.",
      },
      {
        pmid: "41772149",
        nctId: "NCT05616013",
        name: "Bimagrumab + Semaglutide Combination for Obesity",
        journalYear: "Nature Medicine • 2026",
        participantsLabel: "501 participants",
        goalChip: "▲ Updated Pre-Completion",
        goalTone: "yellow",
        saeChip: "62 Federal SAEs • 0 Deaths",
        saeTone: "yellow",
        takeaway: "Updated prior to primary completion cutoff from Week-48 waist circumference (cm) to Week-48 body weight change.",
      },
    ],
  },
};

const TOP_JOURNAL_PATTERNS = [
  "new england journal of medicine",
  "jama",
  "lancet",
  "bmj",
  "nature medicine",
  "annals of internal medicine",
];

const OUTCOME_FACET_MAP: Record<"goal_diff" | "early_update" | "goal_match", string> = {
  goal_diff: "PRIMARY_ENDPOINT_DIFFERS_FROM_BASELINE",
  early_update: "AMENDED_PRE_COMPLETION",
  goal_match: "CONSISTENT_PRE_REGISTERED",
};

function matchesSelectedFacets(it: CatalogItem, selectedFacets: ActiveCatalogFacet[]): boolean {
  if (selectedFacets.length === 0) return true;

  // Outcome-status pills combine with OR when multiple outcome classifications are selected together
  const outcomePills = selectedFacets.filter(
    (f): f is "goal_diff" | "early_update" | "goal_match" =>
      f === "goal_diff" || f === "early_update" || f === "goal_match",
  );
  if (outcomePills.length > 0) {
    const matchesAnyOutcome = outcomePills.some((f) => it.outcome_status === OUTCOME_FACET_MAP[f]);
    if (!matchesAnyOutcome) return false;
  }

  // Orthogonal filters (SAE abstract omission, top journals) combine with AND
  if (selectedFacets.includes("sae_gap")) {
    const hasGap =
      (it.sae_status === "ABSTRACT_OMITS_NUMERIC_SAES" || it.sae_status === "ABSTRACT_OMITS_SAES_AND_WINDOW_DIFFERS") &&
      it.registry_serious_affected > 0;
    if (!hasGap) return false;
  }

  if (selectedFacets.includes("top_journals")) {
    const j = (it.journal || "").toLowerCase();
    if (!TOP_JOURNAL_PATTERNS.some((pat) => j.includes(pat))) return false;
  }

  return true;
}

function sortCatalogItems(items: CatalogItem[], sortKey: CatalogSortKey): CatalogItem[] {
  if (sortKey === "default") return items;
  const copy = items.slice();
  if (sortKey === "sae_desc") {
    copy.sort((a, b) => (b.registry_serious_affected - a.registry_serious_affected) || (b.registry_deaths_affected - a.registry_deaths_affected));
  } else if (sortKey === "sae_asc") {
    copy.sort((a, b) => (a.registry_serious_affected - b.registry_serious_affected) || a.nct_id.localeCompare(b.nct_id));
  } else if (sortKey === "deaths_desc") {
    copy.sort((a, b) => (b.registry_deaths_affected - a.registry_deaths_affected) || (b.registry_serious_affected - a.registry_serious_affected));
  } else if (sortKey === "year_desc") {
    copy.sort((a, b) => (Number(b.pub_year || 0) - Number(a.pub_year || 0)) || (b.registry_serious_affected - a.registry_serious_affected));
  }
  return copy;
}

function readablePaperScope(scope: string): string {
  if (scope === "PRIMARY") return "Primary Trial Report";
  if (scope === "SECONDARY_SUBSTUDY") return "Secondary / Sub-Study Article";
  return scope;
}

export function PatientView(props: PatientViewProps): Node {
  const {
    audienceMode,
    showcaseCategory,
    selectedFacets,
    selectedBadges,
    catalogSort,
    selectedFromTablePmid,
    factsFlashActive,
    actionFeedback,
    query,
    loading,
    error,
    activeCard,
    lastShardPrefix,
    lastNormalizedKey,
    catalog,
    catalogFilter,
    catalogVisibleLimit,
    onAudienceModeChange,
    onShowcaseCategoryChange,
    onToggleCatalogFacet,
    onToggleCatalogBadge,
    onCatalogSortChange,
    onResetAllCatalogFilters,
    onSelectFromTable,
    onJumpBackToTableRow,
    onExportJson,
    onCopyCitation,
    onSearch,
    onCatalogFilterChange,
    onCatalogShowMore,
  } = props;

  const isClinician = audienceMode === "clinician";
  const trimmedFilter = catalogFilter.trim().toLowerCase();
  const baseFilteredCatalog = catalog.filter((it) => {
    if (selectedBadges.length > 0 && !selectedBadges.includes(it.overall_badge)) return false;
    if (!matchesSelectedFacets(it, selectedFacets)) return false;
    if (!trimmedFilter) return true;
    return (
      it.nct_id.toLowerCase().includes(trimmedFilter) ||
      it.pmid.includes(trimmedFilter) ||
      it.condition_plain.toLowerCase().includes(trimmedFilter) ||
      it.title.toLowerCase().includes(trimmedFilter) ||
      it.journal.toLowerCase().includes(trimmedFilter) ||
      it.overall_badge.toLowerCase() === trimmedFilter ||
      it.drug_aliases.some((a) => a.toLowerCase().includes(trimmedFilter))
    );
  });
  const filteredCatalog = sortCatalogItems(baseFilteredCatalog, catalogSort);
  const visibleCatalog = filteredCatalog.slice(0, catalogVisibleLimit);
  const distinctRctCount = new Set(catalog.map((it) => it.nct_id)).size || 8294;

  const activeShowcase = SHOWCASE_CATEGORIES[showcaseCategory];
  const activePmid = activeCard?.pmid ?? "";

  const handleSubmit = (ev: Event) => {
    ev.preventDefault();
    const form = ev.currentTarget as HTMLFormElement;
    const input = form.querySelector("input[name='trial_query']") as HTMLInputElement | null;
    if (input && input.value.trim()) {
      onSearch(input.value.trim());
    }
  };

  const changedSet = new Set((activeCard?.outcome_audit.changed_elements ?? []).map((x) => x.toLowerCase()));
  const baseQuoteFmt = activeCard
    ? formatReadableQuote(
        activeCard.outcome_audit.v_baseline_5elements.verbatim_quote,
        activeCard.outcome_audit.v_baseline_5elements.specific_measurement,
      )
    : null;
  const finalQuoteFmt = activeCard
    ? formatReadableQuote(
        activeCard.outcome_audit.v_final_5elements.verbatim_quote,
        activeCard.outcome_audit.v_final_5elements.specific_measurement,
      )
    : null;
  const pubQuoteFmt = activeCard
    ? formatReadableQuote(
        activeCard.outcome_audit.published_5elements.verbatim_quote,
        activeCard.outcome_audit.published_5elements.specific_measurement,
      )
    : null;

  return (
    <section className="panel" data-testid="patient-view-panel">
      {/* Search Hero + Curated Showcase Tabs */}
      <div className="hero-box">
        <div className="hero-top-row">
          <div>
            <div className="hero-kicker">
              {isClinician
                ? "2017–2026 U.S. Federal Randomized Trial Census • 118 Monthly CTTI AACT Archives"
                : "Independent Public Medical Study Facts Observatory"}
            </div>
            <h2>
              {isClinician
                ? "Longitudinal Outcome-Switching & Federal Safety-Table Lookup"
                : "Compare Published Medical Studies With Official Federal Trial Records"}
            </h2>
          </div>
          <div className="corpus-stat-strip" aria-label="Observatory census scale">
            <span><strong>{distinctRctCount.toLocaleString()}</strong> Completed RCTs</span>
            <span>&bull;</span>
            <span><strong>{(catalog.length || 12017).toLocaleString()}</strong> Linked Articles</span>
            <span>&bull;</span>
            <span><strong>0</strong> Tracking Cookies</span>
          </div>
        </div>

        <p className="subtitle">
          {isClinician
            ? (
              <span>
                Search by <strong>NCT ID</strong>, <strong>PubMed PMID / URL</strong>, <strong>DOI</strong>, or{" "}
                <strong>Drug / Intervention Alias</strong>. Lookups hash locally into a 12-bit{" "}
                <code>/pub_shard/&#123;3_hex&#125;.json.br</code> bucket so zero single-study query strings reach the CDN.
              </span>
            )
            : (
              <span>
                Enter a <strong>Medication Name</strong> (such as <em>semaglutide</em> [Wegovy], <em>tirzepatide</em>{" "}
                [Mounjaro], <em>nivolumab</em> [Opdivo], or <em>remdesivir</em> [Veklury]), a{" "}
                <strong>PubMed link / PMID</strong>, or a <strong>ClinicalTrials.gov NCT ID</strong> to see whether the
                published main goal matches the original U.S. registry plan and inspect the full federal Serious Adverse
                Event table.
              </span>
            )}
        </p>

        <form className="search-bar" onSubmit={handleSubmit}>
          <input
            type="text"
            name="trial_query"
            data-testid="patient-search-input"
            value={query}
            placeholder="Search by generic or brand drug name (semaglutide, tirzepatide, nivolumab, remdesivir), PMID, DOI, or NCT ID..."
            aria-label="Search clinical trial by drug name, PMID, DOI, or NCT ID"
          />
          <button type="submit" className="btn-primary" data-testid="patient-search-btn" disabled={loading}>
            {loading ? "Loading Study..." : "Look Up Study"}
          </button>
        </form>

        {/* Curated 3-Category Showcase */}
        <div className="showcase-wrap" data-testid="showcase-section">
          <div className="showcase-header">
            <span className="showcase-title">Featured Major-Journal Case Studies:</span>
            <div className="showcase-tabs" role="tablist" aria-label="Featured clinical trial categories">
              {(Object.keys(SHOWCASE_CATEGORIES) as ShowcaseCategoryId[]).map((catId) => (
                <button
                  type="button"
                  role="tab"
                  data-testid={`showcase-tab-${catId}`}
                  aria-selected={String(showcaseCategory === catId)}
                  className={showcaseCategory === catId ? "showcase-tab-btn active" : "showcase-tab-btn"}
                  onClick={() => onShowcaseCategoryChange(catId)}
                >
                  {SHOWCASE_CATEGORIES[catId].label}
                </button>
              ))}
            </div>
          </div>
          <p className="rationale-note" style="margin: 0 0 0.7rem;">
            {activeShowcase.description}
          </p>
          <div className="showcase-grid">
            {activeShowcase.items.map((sc) => (
              <button
                type="button"
                className={activePmid === sc.pmid ? "showcase-card selected" : "showcase-card"}
                data-testid={`showcase-card-PMID:${sc.pmid}`}
                onClick={() => onSearch(`PMID:${sc.pmid}`)}
              >
                <div>
                  <div className="sc-top">
                    <span className="sc-journal">{sc.journalYear}</span>
                    <span>{sc.participantsLabel}</span>
                  </div>
                  <div className="sc-name" style="margin-top:0.25rem;">{sc.name}</div>
                  <div className="sc-takeaway" style="margin-top:0.28rem;">{sc.takeaway}</div>
                </div>
                <div className="sc-chips">
                  <span className={`mini-badge badge-${sc.goalTone}`}>{sc.goalChip}</span>
                  <span className={`mini-badge badge-${sc.saeTone}`}>{sc.saeChip}</span>
                </div>
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Privacy / Shard Receipt Strip */}
      {lastShardPrefix && (
        <div className="privacy-receipt" data-testid="kanon-receipt">
          {isClinician
            ? (
              <span>
                <strong>k-Anonymous Shard Receipt:</strong> Key <code>{lastNormalizedKey}</code> hashed locally to prefix{" "}
                <code>/pub_shard/{lastShardPrefix}.json.br</code> (0 single-study query parameters transmitted).
              </span>
            )
            : (
              <span>
                <strong>Private Lookup Active:</strong> Your search (<code>{lastNormalizedKey}</code>) was matched inside a
                grouped static bundle (<code>{lastShardPrefix}</code>) in your browser — no server logs which condition you
                viewed.
              </span>
            )}
          <button
            type="button"
            className="btn-subtle"
            onClick={() => onAudienceModeChange(isClinician ? "patient" : "clinician")}
          >
            {isClinician ? "Switch to Plain-Language Patient View" : "Switch to Clinician & Researcher Proof"}
          </button>
        </div>
      )}

      {error && (
        <div className="alert-card badge-yellow" data-testid="search-error">
          <strong>Study Lookup Notice:</strong> {error}
        </div>
      )}

      {/* Main Clinical Study Facts Box */}
      {activeCard && (
        <div
          className={factsFlashActive ? "facts-box-shell facts-focus-flash" : "facts-box-shell"}
          data-testid="patient-audit-card"
        >
          <div className="facts-header">
            <div className="facts-super">
              <span className="facts-box-label">Clinical Study Facts</span>
              <span
                className={`badge-tag badge-${activeCard.overall_badge.toLowerCase()}`}
                data-testid="overall-traffic-badge"
              >
                {activeCard.overall_badge} &mdash; {humanOverallBannerText(activeCard)}
              </span>
            </div>
            <h3 data-testid="card-study-title">{activeCard.title}</h3>
            <p className="meta-line">
              <strong>Journal:</strong> <em>{activeCard.journal}</em> ({activeCard.pub_year}) &bull;{" "}
              <strong>Condition:</strong> {activeCard.condition_plain} &bull;{" "}
              <strong>U.S. Registry:</strong>{" "}
              <a
                href={`https://clinicaltrials.gov/study/${encodeURIComponent(activeCard.nct_id)}`}
                target="_blank"
                rel="noopener noreferrer"
                style="color: var(--brand-accent); font-weight: 700;"
              >
                <code>{activeCard.nct_id}</code>
              </a>{" "}
              &bull; <strong>PubMed:</strong>{" "}
              <a
                href={`https://pubmed.ncbi.nlm.nih.gov/${encodeURIComponent(activeCard.pmid)}/`}
                target="_blank"
                rel="noopener noreferrer"
                style="color: var(--brand-accent); font-weight: 700;"
              >
                <code>PMID:{activeCard.pmid}</code>
              </a>
              {activeCard.lead_sponsor ? ` • Sponsor: ${activeCard.lead_sponsor}` : ""}
            </p>
          </div>

          <div className="facts-action-toolbar" data-testid="facts-action-toolbar">
            <button
              type="button"
              className="btn-doctor-pdf"
              data-testid="download-doctor-pdf-btn"
              onClick={() => triggerDoctorPdfDownload(activeCard)}
            >
              Download 1-Page Doctor Questions (PDF)
            </button>
            <a
              className="btn-outline"
              data-testid="submit-sap-link"
              href={
                /^https:\/\//i.test(activeCard.patient_view_6th_grade.submit_sap_amendment_url || "")
                  ? activeCard.patient_view_6th_grade.submit_sap_amendment_url
                  : "https://github.com/yetti-bear/trialglass/issues"
              }
              target="_blank"
              rel="noopener noreferrer"
            >
              Submit Verified Protocol / SAP Link
            </a>
            {isClinician && (
              <button
                type="button"
                className="btn-outline"
                data-testid="copy-citation-btn"
                onClick={() => onCopyCitation(activeCard)}
              >
                Copy Citation
              </button>
            )}
            {isClinician && (
              <button
                type="button"
                className="btn-outline"
                data-testid="export-json-btn"
                onClick={() => onExportJson(activeCard)}
              >
                Export JSON
              </button>
            )}
            {actionFeedback && (
              <span style="font-size:0.79rem;color:var(--green-ink);font-weight:700;" data-testid="action-feedback">
                {actionFeedback}
              </span>
            )}
          </div>

          <div className="screening-disclaimer-bar">
            <span>
              <strong>Neutral Public-Record Screening:</strong> Automated comparison of archived{" "}
              <code>ClinicalTrials.gov</code> records and published text. Differences may reflect documented protocol/SAP
              updates explained in the full paper; not medical advice.
            </span>
          </div>

          <div className="facts-body">
            {/* Clinician Mode Top Visualization: Longitudinal SVG Timeline */}
            {isClinician && <LongitudinalTimelineSvg card={activeCard} />}

            {/* Core 2-Column Facts Cards (Shown in both modes; Patient mode adds plain goal box, Clinician mode adds deep tables below) */}
            <div className="traffic-grid">
              <article
                className={`traffic-card rail-${activeCard.patient_view_6th_grade.outcome_card.badge.toLowerCase()}`}
                data-testid="plain-outcome-card"
              >
                <div className="card-kicker-row">
                  <span className="card-kicker">1. Primary Study Goal Check</span>
                  <span className={`mini-badge badge-${activeCard.patient_view_6th_grade.outcome_card.badge.toLowerCase()}`}>
                    {humanOutcomeLabel(activeCard.outcome_audit.status)}
                  </span>
                </div>
                <h4>{activeCard.patient_view_6th_grade.outcome_card.headline}</h4>
                <p>{activeCard.patient_view_6th_grade.outcome_card.plain_explanation}</p>

                {!isClinician && baseQuoteFmt && pubQuoteFmt && (
                  <div className="plain-goal-compare">
                    <div className="goal-mini-row">
                      <span className="goal-mini-label">
                        Initial U.S. Federal Registry Plan ({activeCard.outcome_audit.study_first_submitted_date || "Archived"})
                      </span>
                      <span>{baseQuoteFmt.cleanText}</span>
                    </div>
                    <div className="goal-mini-row">
                      <span className="goal-mini-label">
                        Published Journal Article Main Goal ({activeCard.pub_year})
                      </span>
                      <span>{pubQuoteFmt.cleanText}</span>
                    </div>
                  </div>
                )}
              </article>

              <article
                className={`traffic-card rail-${activeCard.patient_view_6th_grade.safety_card.badge.toLowerCase()}`}
                data-testid="plain-safety-card"
              >
                <div className="card-kicker-row">
                  <span className="card-kicker">2. Official Federal Safety Table</span>
                  <span className={`mini-badge badge-${activeCard.patient_view_6th_grade.safety_card.badge.toLowerCase()}`}>
                    {humanSaeLabel(activeCard.sae_audit.status, activeCard.sae_audit.registry.total_serious_affected)}
                  </span>
                </div>
                <h4>{activeCard.patient_view_6th_grade.safety_card.headline}</h4>
                <p>{activeCard.patient_view_6th_grade.safety_card.plain_explanation}</p>
                <SafetyFactsVisual card={activeCard} showPerArm={true} />
              </article>
            </div>

            {/* Multi-paper Sibling Publications Notice */}
            {activeCard.sibling_publications.length > 1 && (
              <div className="sibling-box" data-testid="multi-paper-siblings">
                <strong>
                  Related Articles Linked to Trial {activeCard.nct_id} ({activeCard.sibling_publications.length} indexed
                  publications):
                </strong>
                <div className="quick-pills" style="margin-top:0.5rem;">
                  {activeCard.sibling_publications.map((sib) => (
                    <button
                      type="button"
                      className={sib.pmid === activeCard.pmid ? "pill-btn active" : "pill-btn"}
                      onClick={() => onSearch(`PMID:${sib.pmid}`)}
                    >
                      PMID:{sib.pmid} &mdash; {readablePaperScope(sib.paper_scope)}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {/* Patient Mode: 3-Question Doctor Discussion Guide + Clinician Mode Prompt */}
            {!isClinician && (
              <div className="doctor-questions-box" data-testid="doctor-questions-box">
                <h4>Questions to Discuss With Your Doctor</h4>
                <ul>
                  {activeCard.patient_view_6th_grade.questions_for_doctor.map((q) => (
                    <li>{q}</li>
                  ))}
                </ul>
              </div>
            )}

            {!isClinician && (
              <div
                className="privacy-receipt"
                style="background: var(--surface-warm);"
                data-testid="clinician-depth-callout"
              >
                <span>
                  <strong>Looking for technical registry proof?</strong> View the longitudinal registry timeline, CONSORT
                  5-element diff matrix, per-arm integer safety tables, and SHA-256 provenance anchors.
                </span>
                <button
                  type="button"
                  className="btn-outline"
                  data-testid="inline-switch-to-clinician-btn"
                  onClick={() => onAudienceModeChange("clinician")}
                >
                  Open Clinician &amp; Researcher Proof &rarr;
                </button>
              </div>
            )}

            {/* Clinician & Researcher Mode: Full CONSORT 5-Element Matrix + Deterministic Integer SAE Table */}
            {isClinician && (
              <div className="proof-section">
                <div className="proof-header-row">
                  <h4>Verbatim Federal Record vs. Published Article Matrix (Zarin / CONSORT 5 Elements)</h4>
                  <span className="mini-badge badge-yellow" style="font-family:var(--font-mono);">
                    {activeCard.text_tier === "FULLTEXT_PMC_JATS_XML" ? "Full-Text PMC JATS XML" : "PubMed Structured XML"}
                  </span>
                </div>
                <p className="rationale-note" data-testid="outcome-status-code">
                  Classification: <code>{activeCard.outcome_audit.status}</code> &mdash; {activeCard.outcome_audit.rationale}
                </p>
                <div className="table-scroll">
                  <table className="proof-table" data-testid="verbatim-outcome-table">
                    <thead>
                      <tr>
                        <th>CONSORT Element</th>
                        <th>
                          Pre-Completion Archive (<code>v_baseline</code>,{" "}
                          {activeCard.outcome_audit.study_first_submitted_date || "N/A"})
                        </th>
                        <th>
                          Final Registry State (<code>v_final</code>)
                        </th>
                        <th>
                          Published Paper (<code>PMID:{activeCard.pmid}</code>)
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr className={changedSet.has("domain") ? "diff-row-changed" : ""}>
                        <td>
                          <strong>1. Domain</strong>
                          {changedSet.has("domain") && <span className="diff-chip">Differs</span>}
                        </td>
                        <td>{activeCard.outcome_audit.v_baseline_5elements.domain}</td>
                        <td>{activeCard.outcome_audit.v_final_5elements.domain}</td>
                        <td>{activeCard.outcome_audit.published_5elements.domain}</td>
                      </tr>
                      <tr className={changedSet.has("specific_measurement") || changedSet.has("measurement") ? "diff-row-changed" : ""}>
                        <td>
                          <strong>2. Specific Measurement</strong>
                          {(changedSet.has("specific_measurement") || changedSet.has("measurement")) && (
                            <span className="diff-chip">Differs</span>
                          )}
                        </td>
                        <td>{activeCard.outcome_audit.v_baseline_5elements.specific_measurement}</td>
                        <td>{activeCard.outcome_audit.v_final_5elements.specific_measurement}</td>
                        <td>{activeCard.outcome_audit.published_5elements.specific_measurement}</td>
                      </tr>
                      <tr className={changedSet.has("specific_metric") || changedSet.has("metric") ? "diff-row-changed" : ""}>
                        <td>
                          <strong>3. Specific Metric</strong>
                          {(changedSet.has("specific_metric") || changedSet.has("metric")) && (
                            <span className="diff-chip">Differs</span>
                          )}
                        </td>
                        <td>{activeCard.outcome_audit.v_baseline_5elements.specific_metric}</td>
                        <td>{activeCard.outcome_audit.v_final_5elements.specific_metric}</td>
                        <td>{activeCard.outcome_audit.published_5elements.specific_metric}</td>
                      </tr>
                      <tr className={changedSet.has("aggregation_method") || changedSet.has("aggregation") ? "diff-row-changed" : ""}>
                        <td>
                          <strong>4. Aggregation</strong>
                          {(changedSet.has("aggregation_method") || changedSet.has("aggregation")) && (
                            <span className="diff-chip">Differs</span>
                          )}
                        </td>
                        <td>{activeCard.outcome_audit.v_baseline_5elements.aggregation_method}</td>
                        <td>{activeCard.outcome_audit.v_final_5elements.aggregation_method}</td>
                        <td>{activeCard.outcome_audit.published_5elements.aggregation_method}</td>
                      </tr>
                      <tr className={changedSet.has("time_point") ? "diff-row-changed" : ""}>
                        <td>
                          <strong>5. Time-Point</strong>
                          {changedSet.has("time_point") && <span className="diff-chip">Differs</span>}
                        </td>
                        <td>{activeCard.outcome_audit.v_baseline_5elements.time_point}</td>
                        <td>{activeCard.outcome_audit.v_final_5elements.time_point}</td>
                        <td>{activeCard.outcome_audit.published_5elements.time_point}</td>
                      </tr>
                      <tr>
                        <td><strong>Verbatim Anchor Quote</strong></td>
                        <td><q>{baseQuoteFmt?.cleanText}</q></td>
                        <td>
                          <q>{finalQuoteFmt?.cleanText}</q>
                          {finalQuoteFmt?.wasRawJson && (
                            <details style="margin-top:0.3rem;font-size:0.75rem;">
                              <summary style="cursor:pointer;color:var(--brand-accent);">Show raw JSON anchor</summary>
                              <code>{activeCard.outcome_audit.v_final_5elements.verbatim_quote}</code>
                            </details>
                          )}
                        </td>
                        <td><q>{pubQuoteFmt?.cleanText}</q></td>
                      </tr>
                      <tr>
                        <td><strong>Source SHA-256</strong></td>
                        <td><code>{activeCard.outcome_audit.v_baseline_5elements.source_doc_hash.slice(0, 16)}…</code></td>
                        <td><code>{activeCard.outcome_audit.v_final_5elements.source_doc_hash.slice(0, 16)}…</code></td>
                        <td><code>{activeCard.outcome_audit.published_5elements.source_doc_hash.slice(0, 16)}…</code></td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {isClinician && (
              <div className="proof-section">
                <h4>Deterministic Integer Serious Adverse Event (SAE) Accounting ({activeCard.nct_id})</h4>
                <p className="rationale-note">
                  Status: <code>{activeCard.sae_audit.status}</code> &mdash; {activeCard.sae_audit.window_comparison_note}
                </p>
                <div className="table-scroll">
                  <table className="proof-table" data-testid="integer-sae-table">
                    <thead>
                      <tr>
                        <th>Source / Study Arm</th>
                        <th>Observation Time-Frame</th>
                        <th>Denominator (At Risk)</th>
                        <th>Participants With SAEs</th>
                        <th>All-Cause Deaths</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td><strong>ClinicalTrials.gov Non-Overlapping Total ({activeCard.nct_id})</strong></td>
                        <td>{activeCard.sae_audit.registry.time_frame || "Posted registry window"}</td>
                        <td>{activeCard.sae_audit.registry.num_at_risk.toLocaleString()}</td>
                        <td><strong>{activeCard.sae_audit.registry.total_serious_affected.toLocaleString()}</strong></td>
                        <td><strong>{activeCard.sae_audit.registry.total_deaths_affected.toLocaleString()}</strong></td>
                      </tr>
                      {activeCard.sae_audit.registry.arms.map((arm) => (
                        <tr>
                          <td>
                            &nbsp;&nbsp;&bull; {arm.title}{" "}
                            {arm.is_summary_total_row ? <em>(summary row excluded from sum)</em> : null}
                          </td>
                          <td>{activeCard.sae_audit.registry.time_frame || "—"}</td>
                          <td>{arm.serious_at_risk.toLocaleString()}</td>
                          <td>{arm.serious_affected.toLocaleString()}</td>
                          <td>{arm.deaths_affected.toLocaleString()}</td>
                        </tr>
                      ))}
                      <tr>
                        <td><strong>Published Article (PMID:{activeCard.pmid})</strong></td>
                        <td>{activeCard.sae_audit.publication.time_frame || "See article text"}</td>
                        <td>
                          {activeCard.sae_audit.publication.denominator !== null
                            ? activeCard.sae_audit.publication.denominator.toLocaleString()
                            : "See quote"}
                        </td>
                        <td>
                          {activeCard.sae_audit.publication.reported_sae_total !== null
                            ? activeCard.sae_audit.publication.reported_sae_total.toLocaleString()
                            : "Not tabulated as single total"}{" "}
                          (Abstract numeric: {activeCard.sae_audit.publication.abstract_has_numeric_sae_count ? "Yes" : "No"})
                        </td>
                        <td>See article text</td>
                      </tr>
                    </tbody>
                  </table>
                </div>

                {activeCard.sae_audit.registry.top_serious_events &&
                  activeCard.sae_audit.registry.top_serious_events.length > 0 && (
                  <div style="margin-top:0.8rem;">
                    <strong style="font-size:0.82rem;color:var(--heading-ink);">
                      Top Posted MedDRA Serious Adverse Event Terms ({activeCard.nct_id}):
                    </strong>
                    <div className="quick-pills" style="margin-top:0.4rem;">
                      {activeCard.sae_audit.registry.top_serious_events.slice(0, 6).map((ev) => (
                        <span className="pill-btn" style="cursor:default;background:var(--surface-muted);color:var(--ink);border-color:var(--border);">
                          {ev.term} ({ev.organ_system}): <strong>{ev.num_affected.toLocaleString()}</strong>
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {activeCard.sae_audit.publication.verbatim_quote && (
                  <p className="quote-box">
                    <strong>Verbatim Article Safety Quote:</strong>{" "}
                    <q>{activeCard.sae_audit.publication.verbatim_quote}</q>
                  </p>
                )}
              </div>
            )}

            {isClinician && (
              <div className="doctor-questions-box" data-testid="doctor-questions-box">
                <h4>Shared Decision-Making Discussion Prompts (Patient Handout Preview)</h4>
                <ul>
                  {activeCard.patient_view_6th_grade.questions_for_doctor.map((q) => (
                    <li>{q}</li>
                  ))}
                </ul>
              </div>
            )}

            <footer className="statutory-footer" data-testid="statutory-notice">
              {activeCard.patient_view_6th_grade.statutory_notice}
            </footer>
          </div>
        </div>
      )}

      {/* Interactive 8,294-RCT Corpus Explorer */}
      <div className="catalog-section" id="census-explorer-section" data-testid="census-explorer-section">
        <div className="hero-top-row" style="margin-bottom:0.65rem;">
          <h3 style="margin:0;font-family:var(--font-serif);color:var(--heading-ink);">
            Explore the 2017–2026 U.S. Federal Trial Census ({catalog.length.toLocaleString()} Linked Publications Across{" "}
            {distinctRctCount.toLocaleString()} Completed RCTs)
          </h3>
        </div>

        <form
          className="search-bar"
          style="margin-bottom: 0.55rem;"
          onSubmit={(ev: Event) => {
            ev.preventDefault();
            const f = ev.currentTarget as HTMLFormElement;
            const inp = f.querySelector("input[name='catalog_filter']") as HTMLInputElement | null;
            onCatalogFilterChange(inp ? inp.value : "");
          }}
        >
          <input
            type="text"
            name="catalog_filter"
            data-testid="catalog-filter-input"
            value={catalogFilter}
            placeholder="Sample filter ideas: semaglutide, breast cancer, JAMA, NCT04280705, PMID:37952131, or asthma..."
            aria-label="Filter audited clinical trial catalog locally"
          />
          <button type="submit" className="btn-outline" data-testid="catalog-filter-btn">
            Filter Census
          </button>
          {(catalogFilter || selectedFacets.length > 0 || selectedBadges.length > 0 || catalogSort !== "default") && (
            <button
              type="button"
              className="btn-outline"
              data-testid="catalog-reset-all-btn"
              onClick={onResetAllCatalogFilters}
            >
              Reset Filters
            </button>
          )}
        </form>

        {/* Multi-Select Filter & Sort Pill Rows Directly Underneath the Search Bar (2nd click deactivates) */}
        <div className="catalog-pill-toolbar" data-testid="catalog-facet-chips">
          <div className="pill-group-row">
            <span className="pill-group-label">Status:</span>
            <button
              type="button"
              data-testid="badge-pill-ALL"
              aria-pressed={String(selectedBadges.length === 0)}
              className={selectedBadges.length === 0 ? "pill-btn active" : "pill-btn"}
              onClick={() => onToggleCatalogBadge("ALL")}
            >
              All Statuses
            </button>
            {(
              [
                ["RED", "● Red (Goal Differs)", "pill-dot-red"],
                ["YELLOW", "▲ Yellow (Context / SAE Gap)", "pill-dot-yellow"],
                ["GREEN", "✓ Green (Aligned)", "pill-dot-green"],
              ] as Array<[BadgeColor, string, string]>
            ).map(([bId, bLabel, extraCls]) => {
              const isSelected = selectedBadges.includes(bId);
              return (
                <button
                  type="button"
                  data-testid={`badge-pill-${bId}`}
                  aria-pressed={String(isSelected)}
                  className={`pill-btn ${extraCls} ${isSelected ? "active" : ""}`.trim()}
                  onClick={() => onToggleCatalogBadge(bId)}
                  title={isSelected ? "Click again to deactivate filter" : "Click to add status filter"}
                >
                  {bLabel}
                </button>
              );
            })}
          </div>

          <div className="pill-group-row">
            <span className="pill-group-label">Filters:</span>
            <button
              type="button"
              data-testid="facet-chip-all"
              aria-pressed={String(selectedFacets.length === 0)}
              className={selectedFacets.length === 0 ? "pill-btn active" : "pill-btn"}
              onClick={() => onToggleCatalogFacet("all")}
            >
              All Checks
            </button>
            {(
              [
                ["goal_diff", "Goal Differs From Baseline"],
                ["early_update", "Updated Pre-Completion"],
                ["goal_match", "Goal Matches Registry"],
                ["sae_gap", "Abstract Omits SAEs"],
                ["top_journals", "NEJM / JAMA / Lancet / BMJ"],
              ] as Array<[ActiveCatalogFacet, string]>
            ).map(([fId, fLabel]) => {
              const isSelected = selectedFacets.includes(fId);
              return (
                <button
                  type="button"
                  data-testid={`facet-chip-${fId}`}
                  aria-pressed={String(isSelected)}
                  className={isSelected ? "pill-btn active" : "pill-btn"}
                  onClick={() => onToggleCatalogFacet(fId)}
                  title={isSelected ? "Click again to deactivate filter" : "Click to combine filter"}
                >
                  {fLabel}
                </button>
              );
            })}
          </div>

          <div className="pill-group-row">
            <span className="pill-group-label">Sort Table:</span>
            {(
              [
                ["default", "Default Order"],
                ["sae_desc", "Highest SAEs ↓"],
                ["sae_asc", "Lowest SAEs ↑"],
                ["deaths_desc", "Most Deaths ↓"],
                ["year_desc", "Newest Year ↓"],
              ] as Array<[CatalogSortKey, string]>
            ).map(([sId, sLabel]) => {
              const isSelected = catalogSort === sId;
              return (
                <button
                  type="button"
                  data-testid={`sort-pill-${sId}`}
                  aria-pressed={String(isSelected)}
                  className={isSelected ? "pill-btn active" : "pill-btn"}
                  onClick={() => onCatalogSortChange(sId !== "default" && isSelected ? "default" : sId)}
                >
                  {sLabel}
                </button>
              );
            })}
          </div>
        </div>

        <p className="rationale-note" data-testid="catalog-pagination-summary">
          Showing <strong>{visibleCatalog.length.toLocaleString()}</strong> of{" "}
          <strong>{filteredCatalog.length.toLocaleString()}</strong> matching audited studies (click any row to jump up to its
          Clinical Study Facts Box).
        </p>

        <div className="catalog-table-viewport" data-testid="catalog-table-viewport">
          <table className="proof-table compact-table" data-testid="seed-catalog-table">
            <thead>
              <tr>
                <th>Status</th>
                <th>Registry / PMID</th>
                <th>Journal &amp; Study</th>
                <th>Primary Goal Check</th>
                <th>
                  <button
                    type="button"
                    className="sortable-th-btn"
                    data-testid="sort-col-sae"
                    title="Click to sort by Federal Registry Serious Adverse Event count"
                    onClick={() => {
                      const nextSort: CatalogSortKey =
                        catalogSort === "sae_desc" ? "sae_asc" : catalogSort === "sae_asc" ? "default" : "sae_desc";
                      onCatalogSortChange(nextSort);
                    }}
                  >
                    <span>Federal Safety Table</span>
                    <span>{catalogSort === "sae_desc" ? "↓" : catalogSort === "sae_asc" ? "↑" : "⇅"}</span>
                  </button>
                </th>
              </tr>
            </thead>
            <tbody>
              {visibleCatalog.map((item) => {
                const isRowActive = item.pmid === activePmid;
                return (
                  <tr
                    className={isRowActive ? "clickable-row active-table-row" : "clickable-row"}
                    data-row-pmid={item.pmid}
                    data-active-row={isRowActive ? "true" : "false"}
                    onClick={() => onSelectFromTable(item.pmid)}
                  >
                    <td>
                      <span className={`mini-badge badge-${item.overall_badge.toLowerCase()}`}>{item.overall_badge}</span>
                      {isRowActive && (
                        <div style="font-size:0.68rem;font-weight:800;color:var(--brand-accent);margin-top:0.2rem;">
                          Viewing &uarr;
                        </div>
                      )}
                    </td>
                    <td>
                      <code>{item.nct_id}</code>
                      <br />
                      <span style="font-size:0.76rem;color:var(--muted);">PMID:{item.pmid}</span>
                    </td>
                    <td>
                      <span style="font-size:0.78rem;color:var(--heading-ink);font-weight:700;">
                        {item.journal} ({item.pub_year})
                      </span>
                      <br />
                      <strong>{item.condition_plain}</strong> &mdash; {item.title.slice(0, 76)}
                      {item.title.length > 76 ? "…" : ""}
                    </td>
                    <td>
                      {isClinician ? <code>{item.outcome_status}</code> : humanOutcomeLabel(item.outcome_status)}
                    </td>
                    <td>
                      <strong>{item.registry_serious_affected.toLocaleString()}</strong> SAEs /{" "}
                      {item.registry_deaths_affected.toLocaleString()} deaths
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {visibleCatalog.length < filteredCatalog.length && (
          <div style="margin-top: 0.85rem; text-align: center;">
            <button
              type="button"
              className="btn-outline"
              data-testid="catalog-show-more-btn"
              onClick={() => onCatalogShowMore()}
            >
              Show 200 More Studies ({(filteredCatalog.length - visibleCatalog.length).toLocaleString()} remaining)
            </button>
          </div>
        )}
      </div>

      {/* Floating Quick-Return Button to Jump Back Down to Active Study Row in Table */}
      {activeCard && (selectedFromTablePmid === activeCard.pmid || catalog.some((c) => c.pmid === activeCard.pmid)) && (
        <button
          type="button"
          className="floating-table-return-btn"
          data-testid="floating-back-to-table-btn"
          onClick={onJumpBackToTableRow}
          title="Scroll down and highlight the active study inside the Census Table"
        >
          <span>&darr;</span>
          <span>
            {selectedFromTablePmid === activeCard.pmid
              ? `Back to ${activeCard.nct_id} in Table`
              : `Locate ${activeCard.nct_id} in Table`}
          </span>
        </button>
      )}
    </section>
  );
}
