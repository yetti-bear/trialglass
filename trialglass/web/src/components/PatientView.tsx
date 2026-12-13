/**
 * 2:15 AM 6th-Grade Plain-Language Patient View (`MISSION_SPEC.md` §2 & Milestone 3a).
 *
 * Features:
 * - Search by `PMID`, `PMCID`, `DOI`, `NCT` ID, PubMed URL, or Consumer/Generic Drug Name
 *   via `k`-anonymous 12-bit SHA-256 prefix shard fetches (`/pub_shard/{3_hex}.json.br`).
 * - High-contrast Traffic-Light Cards (`RED` / `YELLOW` / `GREEN`) at a 6th-grade reading level.
 * - Side-by-side Verbatim Federal Registry (`ClinicalTrials.gov` + `CTTI AACT` `v_baseline`)
 *   vs. Published Paper (`PubMed/PMC`) Clinician Proof Table.
 * - 1-Tap Downloadable 1-Page "Questions for My Doctor" PDF (`%PDF-1.4`).
 * - 1-Click "Submit Verified SAP / Protocol Amendment Link" + Statutory Non-SaMD Notice.
 */

import { Fragment, h } from "../lib/dom_jsx.ts";
import { CatalogItem, PubAuditCard } from "../lib/shard_client.ts";
import { triggerDoctorPdfDownload } from "../lib/doctor_pdf_generator.ts";

export interface PatientViewProps {
  query: string;
  loading: boolean;
  error: string | null;
  activeCard: PubAuditCard | null;
  lastShardPrefix: string | null;
  lastNormalizedKey: string | null;
  catalog: CatalogItem[];
  catalogFilter: string;
  catalogVisibleLimit: number;
  onSearch: (q: string) => void;
  onCatalogFilterChange: (val: string) => void;
  onCatalogShowMore: () => void;
}

function badgeLabel(badge: "RED" | "YELLOW" | "GREEN"): string {
  if (badge === "RED") return "DISCREPANCY FLAGGED";
  if (badge === "YELLOW") return "CONTEXT / PARTIAL DIFFERENCE";
  return "ALIGNED WITH REGISTRY";
}

export function PatientView(props: PatientViewProps): Node {
  const {
    query,
    loading,
    error,
    activeCard,
    lastShardPrefix,
    lastNormalizedKey,
    catalog,
    catalogFilter,
    catalogVisibleLimit,
    onSearch,
    onCatalogFilterChange,
    onCatalogShowMore,
  } = props;

  const trimmedFilter = catalogFilter.trim().toLowerCase();
  const filteredCatalog = trimmedFilter
    ? catalog.filter(
        (it) =>
          it.nct_id.toLowerCase().includes(trimmedFilter) ||
          it.pmid.includes(trimmedFilter) ||
          it.condition_plain.toLowerCase().includes(trimmedFilter) ||
          it.title.toLowerCase().includes(trimmedFilter) ||
          it.overall_badge.toLowerCase() === trimmedFilter ||
          it.drug_aliases.some((a) => a.toLowerCase().includes(trimmedFilter)),
      )
    : catalog;
  const visibleCatalog = filteredCatalog.slice(0, catalogVisibleLimit);
  const distinctRctCount = new Set(catalog.map((it) => it.nct_id)).size || catalog.length;

  const quickExamples: Array<{ label: string; q: string }> = [
    { label: "Pediatric HIV Efavirenz (NCT01146873 — Endpoint Discrepancy)", q: "PMID:26529159" },
    { label: "ACTT-1 Remdesivir (NCT04280705 — Pre-Unblinding SAP)", q: "remdesivir" },
    { label: "Opdivo / Nivolumab (CheckMate 057)", q: "Opdivo" },
    { label: "SPRINT Blood Pressure (Multi-Paper NCT01206062)", q: "PMID:26551272" },
    { label: "SPRINT Brain MRI Sub-Study (T3 Scope)", q: "PMID:42614618" },
    { label: "GAS Infant Anesthesia (NCT00756600)", q: "PMID:26507180" },
  ];

  const handleSubmit = (ev: Event) => {
    ev.preventDefault();
    const form = ev.currentTarget as HTMLFormElement;
    const input = form.querySelector("input[name='trial_query']") as HTMLInputElement | null;
    if (input && input.value.trim()) {
      onSearch(input.value.trim());
    }
  };

  return (
    <section className="panel" data-testid="patient-view-panel">
      <div className="hero-box">
        <h2>Plain-Language Study &amp; Federal Safety Check</h2>
        <p className="subtitle">
          Paste a <strong>Drug Name</strong> (e.g., <em>Opdivo</em>, <em>remdesivir</em>, <em>Vraylar</em>),{" "}
          <strong>PubMed PMID / link</strong>, <strong>DOI</strong>, or <strong>NCT ID</strong>. Queries fetch a{" "}
          <code>k</code>-anonymous 3-hex-prefix static shard so no server sees which condition you looked up.
        </p>

        <form className="search-bar" onSubmit={handleSubmit}>
          <input
            type="text"
            name="trial_query"
            data-testid="patient-search-input"
            value={query}
            placeholder="Try: Opdivo, remdesivir, PMID:26529159, NCT04280705, or paste a PubMed URL..."
            aria-label="Search clinical trial by drug name, PMID, DOI, or NCT ID"
          />
          <button type="submit" className="btn-primary" data-testid="patient-search-btn" disabled={loading}>
            {loading ? "Checking Shard..." : "Check Study"}
          </button>
        </form>

        <div className="quick-pills" aria-label="Verified real clinical trial examples">
          {quickExamples.map((ex) => (
            <button
              type="button"
              className="pill-btn"
              data-testid={`quick-pill-${ex.q}`}
              onClick={() => onSearch(ex.q)}
            >
              {ex.label}
            </button>
          ))}
        </div>
      </div>

      {lastShardPrefix && (
        <div className="privacy-receipt" data-testid="kanon-receipt">
          <span>
            <strong>k-Anonymous Shard Receipt:</strong> Key <code>{lastNormalizedKey}</code> hashed locally to prefix{" "}
            <code>/pub_shard/{lastShardPrefix}.json.br</code> (0 single-study query parameters transmitted).
          </span>
        </div>
      )}

      {error && (
        <div className="alert-card badge-yellow" data-testid="search-error">
          <strong>Not in current seed shard:</strong> {error}
        </div>
      )}

      {activeCard && (
        <div className="audit-result" data-testid="patient-audit-card">
          <div className={`overall-banner badge-${activeCard.overall_badge.toLowerCase()}`}>
            <div>
              <span className="badge-tag" data-testid="overall-traffic-badge">
                {activeCard.overall_badge} — {badgeLabel(activeCard.overall_badge)}
              </span>
              <h3 data-testid="card-study-title">{activeCard.title}</h3>
              <p className="meta-line">
                <strong>Federal Registry:</strong> <code>{activeCard.nct_id}</code> &bull;{" "}
                <strong>PubMed:</strong> <code>PMID:{activeCard.pmid}</code>{" "}
                ({activeCard.pmcid ? activeCard.pmcid : "PubMed XML"}) &bull;{" "}
                <strong>Journal:</strong> {activeCard.journal} ({activeCard.pub_year}) &bull;{" "}
                <strong>Condition:</strong> {activeCard.condition_plain}
              </p>
            </div>
            <div className="banner-actions">
              <button
                type="button"
                className="btn-doctor-pdf"
                data-testid="download-doctor-pdf-btn"
                onClick={() => triggerDoctorPdfDownload(activeCard)}
              >
                Download 1-Page Questions for My Doctor (PDF)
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
                Submit Verified SAP / Protocol Amendment Link
              </a>
            </div>
          </div>

          {/* 1-Tap 6th-Grade Traffic-Light Cards */}
          <div className="traffic-grid">
            <article
              className={`traffic-card badge-${activeCard.patient_view_6th_grade.outcome_card.badge.toLowerCase()}`}
              data-testid="plain-outcome-card"
            >
              <div className="card-kicker">
                Study Goal Check ({activeCard.patient_view_6th_grade.outcome_card.badge})
              </div>
              <h4>{activeCard.patient_view_6th_grade.outcome_card.headline}</h4>
              <p>{activeCard.patient_view_6th_grade.outcome_card.plain_explanation}</p>
            </article>

            <article
              className={`traffic-card badge-${activeCard.patient_view_6th_grade.safety_card.badge.toLowerCase()}`}
              data-testid="plain-safety-card"
            >
              <div className="card-kicker">
                Official Safety Table Check ({activeCard.patient_view_6th_grade.safety_card.badge})
              </div>
              <h4>{activeCard.patient_view_6th_grade.safety_card.headline}</h4>
              <p>{activeCard.patient_view_6th_grade.safety_card.plain_explanation}</p>
            </article>
          </div>

          {/* Calm 3-Question Sheet Preview */}
          <div className="doctor-questions-box" data-testid="doctor-questions-box">
            <h4>Three Calm Questions for Your Clinician Appointment</h4>
            <ul>
              {activeCard.patient_view_6th_grade.questions_for_doctor.map((q) => (
                <li>{q}</li>
              ))}
            </ul>
          </div>

          {/* Multi-paper T3 Sibling Links if >1 linked PMID */}
          {activeCard.sibling_publications.length > 1 && (
            <div className="sibling-box" data-testid="multi-paper-siblings">
              <strong>Multi-Paper Trial Notice ({activeCard.nct_id} has {activeCard.sibling_publications.length} linked articles):</strong>
              <div className="quick-pills">
                {activeCard.sibling_publications.map((sib) => (
                  <button
                    type="button"
                    className="pill-btn"
                    onClick={() => onSearch(`PMID:${sib.pmid}`)}
                  >
                    PMID:{sib.pmid} ({sib.paper_scope})
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Verbatim Side-by-Side Federal Registry vs. Published Paper Proof Table */}
          <div className="proof-section">
            <h4>Verbatim Federal Record vs. Published Article Proof Table (CONSORT 5 Elements)</h4>
            <p className="rationale-note" data-testid="outcome-status-code">
              Classification: <code>{activeCard.outcome_audit.status}</code> — {activeCard.outcome_audit.rationale}
            </p>
            <div className="table-scroll">
              <table className="proof-table" data-testid="verbatim-outcome-table">
                <thead>
                  <tr>
                    <th>CONSORT Element</th>
                    <th>
                      Archived Pre-Completion Baseline (<code>v_baseline</code>, submitted{" "}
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
                  <tr>
                    <td><strong>1. Domain</strong></td>
                    <td>{activeCard.outcome_audit.v_baseline_5elements.domain}</td>
                    <td>{activeCard.outcome_audit.v_final_5elements.domain}</td>
                    <td>{activeCard.outcome_audit.published_5elements.domain}</td>
                  </tr>
                  <tr>
                    <td><strong>2. Measurement</strong></td>
                    <td>{activeCard.outcome_audit.v_baseline_5elements.specific_measurement}</td>
                    <td>{activeCard.outcome_audit.v_final_5elements.specific_measurement}</td>
                    <td>{activeCard.outcome_audit.published_5elements.specific_measurement}</td>
                  </tr>
                  <tr>
                    <td><strong>3. Metric</strong></td>
                    <td>{activeCard.outcome_audit.v_baseline_5elements.specific_metric}</td>
                    <td>{activeCard.outcome_audit.v_final_5elements.specific_metric}</td>
                    <td>{activeCard.outcome_audit.published_5elements.specific_metric}</td>
                  </tr>
                  <tr>
                    <td><strong>4. Aggregation</strong></td>
                    <td>{activeCard.outcome_audit.v_baseline_5elements.aggregation_method}</td>
                    <td>{activeCard.outcome_audit.v_final_5elements.aggregation_method}</td>
                    <td>{activeCard.outcome_audit.published_5elements.aggregation_method}</td>
                  </tr>
                  <tr>
                    <td><strong>5. Time-Point</strong></td>
                    <td>{activeCard.outcome_audit.v_baseline_5elements.time_point}</td>
                    <td>{activeCard.outcome_audit.v_final_5elements.time_point}</td>
                    <td>{activeCard.outcome_audit.published_5elements.time_point}</td>
                  </tr>
                  <tr>
                    <td><strong>Byte-Exact Verbatim Quote</strong></td>
                    <td><q>{activeCard.outcome_audit.v_baseline_5elements.verbatim_quote}</q></td>
                    <td><q>{activeCard.outcome_audit.v_final_5elements.verbatim_quote}</q></td>
                    <td><q>{activeCard.outcome_audit.published_5elements.verbatim_quote}</q></td>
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

          {/* Deterministic Integer Serious Adverse Event Table */}
          <div className="proof-section">
            <h4>Deterministic Integer Serious Adverse Event (SAE) Comparison ({activeCard.nct_id})</h4>
            <p className="rationale-note">
              Status: <code>{activeCard.sae_audit.status}</code> — {activeCard.sae_audit.window_comparison_note}
            </p>
            <div className="table-scroll">
              <table className="proof-table" data-testid="integer-sae-table">
                <thead>
                  <tr>
                    <th>Source / Arm</th>
                    <th>Observation Time-Frame</th>
                    <th>Denominator (At Risk)</th>
                    <th>Serious Adverse Events</th>
                    <th>Deaths Recorded</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td><strong>ClinicalTrials.gov Total ({activeCard.nct_id})</strong></td>
                    <td>{activeCard.sae_audit.registry.time_frame}</td>
                    <td>{activeCard.sae_audit.registry.num_at_risk}</td>
                    <td><strong>{activeCard.sae_audit.registry.total_serious_affected}</strong></td>
                    <td><strong>{activeCard.sae_audit.registry.total_deaths_affected}</strong></td>
                  </tr>
                  {activeCard.sae_audit.registry.arms.map((arm) => (
                    <tr>
                      <td>&nbsp;&nbsp;&bull; Registry Arm: {arm.title}</td>
                      <td>{activeCard.sae_audit.registry.time_frame}</td>
                      <td>{arm.serious_at_risk}</td>
                      <td>{arm.serious_affected}</td>
                      <td>{arm.deaths_affected}</td>
                    </tr>
                  ))}
                  <tr>
                    <td><strong>Published Paper (PMID:{activeCard.pmid})</strong></td>
                    <td>{activeCard.sae_audit.publication.time_frame}</td>
                    <td>{activeCard.sae_audit.publication.denominator ?? "See quote"}</td>
                    <td>
                      {activeCard.sae_audit.publication.reported_sae_total ?? "Not tabulated as single total"} (Abstract numeric:{" "}
                      {activeCard.sae_audit.publication.abstract_has_numeric_sae_count ? "Yes" : "No"})
                    </td>
                    <td>See article text</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p className="quote-box">
              <strong>Verbatim Article Safety Quote:</strong>{" "}
              <q>{activeCard.sae_audit.publication.verbatim_quote}</q>
            </p>
          </div>

          <footer className="statutory-footer" data-testid="statutory-notice">
            {activeCard.patient_view_6th_grade.statutory_notice}
          </footer>
        </div>
      )}

      {/* Browse Corpus Table (Paginated for 10,000+ RCT scale) */}
      <div className="catalog-section">
        <h3>
          Audited Real Clinical Trial Corpus ({catalog.length.toLocaleString()} Audited Publications Across{" "}
          {distinctRctCount.toLocaleString()} Completed RCTs)
        </h3>
        <form
          className="search-bar"
          style="margin-bottom: 0.75rem;"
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
            placeholder="Filter 10,000+ trial catalog locally by condition, drug, NCT ID, PMID, or RED/YELLOW/GREEN..."
            aria-label="Filter audited clinical trial catalog locally"
          />
          <button type="submit" className="btn-outline" data-testid="catalog-filter-btn">
            Filter Table
          </button>
          {catalogFilter && (
            <button
              type="button"
              className="btn-outline"
              onClick={() => onCatalogFilterChange("")}
            >
              Clear
            </button>
          )}
        </form>
        <p className="rationale-note" data-testid="catalog-pagination-summary">
          Showing <strong>{visibleCatalog.length.toLocaleString()}</strong> of{" "}
          <strong>{filteredCatalog.length.toLocaleString()}</strong> matching audited studies (100% local in-memory filter).
        </p>
        <div className="table-scroll">
          <table className="proof-table compact-table" data-testid="seed-catalog-table">
            <thead>
              <tr>
                <th>Badge</th>
                <th>NCT ID</th>
                <th>PMID</th>
                <th>Study / Condition</th>
                <th>Outcome Audit</th>
                <th>Registry SAEs / Deaths</th>
              </tr>
            </thead>
            <tbody>
              {visibleCatalog.map((item) => (
                <tr className="clickable-row" onClick={() => onSearch(`PMID:${item.pmid}`)}>
                  <td>
                    <span className={`mini-badge badge-${item.overall_badge.toLowerCase()}`}>{item.overall_badge}</span>
                  </td>
                  <td><code>{item.nct_id}</code></td>
                  <td><code>{item.pmid}</code></td>
                  <td>
                    <strong>{item.condition_plain}</strong> — {item.title.slice(0, 72)}…
                  </td>
                  <td><code>{item.outcome_status}</code></td>
                  <td>
                    {item.registry_serious_affected} SAEs / {item.registry_deaths_affected} deaths
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {visibleCatalog.length < filteredCatalog.length && (
          <div style="margin-top: 0.75rem; text-align: center;">
            <button
              type="button"
              className="btn-outline"
              data-testid="catalog-show-more-btn"
              onClick={() => onCatalogShowMore()}
            >
              Show 200 More Trials ({(filteredCatalog.length - visibleCatalog.length).toLocaleString()} remaining)
            </button>
          </div>
        )}
      </div>
    </section>
  );
}
