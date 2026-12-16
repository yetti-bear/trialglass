/**
 * Editorial Clinical Data Visualizations & Plain-Language Translators (`web/src/components/ClinicalVisuals.tsx`).
 *
 * Implements:
 * 1. Harding-Center / Cochrane "Drug Facts Box" Natural-Frequency Safety Proportion Bar (` per 1,000 participants` + per-arm split).
 * 2. Inline SVG Longitudinal Registration-to-Publication Timeline (`Pre-Completion Baseline -> Amendments -> Completion -> Paper`).
 * 3. Clean human-readable status labels and raw-JSON quote normalizer (zero frozen-dataset mutation).
 */

import { h } from "../lib/dom_jsx.ts";
import { PubAuditCard } from "../lib/shard_client.ts";

export function humanOutcomeLabel(status: string): string {
  switch (status) {
    case "CONSISTENT_PRE_REGISTERED":
      return "Primary Goal Matches Pre-Registration";
    case "AMENDED_PRE_COMPLETION":
      return "Updated in Registry Before Completion";
    case "PRIMARY_ENDPOINT_DIFFERS_FROM_BASELINE":
      return "Published Goal Differs From Initial Baseline";
    case "SECONDARY_SUBSTUDY_SCOPE":
      return "Secondary / Sub-Study Analysis Scope";
    case "NO_ARCHIVED_PRE_COMPLETION_BASELINE":
      return "Registered After Primary Completion Cutoff";
    default:
      return "Registry vs. Publication Outcome Comparison";
  }
}

export function humanSaeLabel(status: string, totalSae: number): string {
  switch (status) {
    case "CONSISTENT_SAE_REPORTING":
      return totalSae > 0
        ? `Safety Counts Reported (${totalSae.toLocaleString()} SAEs)`
        : "Safety Counts Reported Consistently";
    case "ABSTRACT_OMITS_NUMERIC_SAES":
      return `${totalSae.toLocaleString()} Federal SAEs (Not in Abstract)`;
    case "ABSTRACT_OMITS_SAES_AND_WINDOW_DIFFERS":
      return `${totalSae.toLocaleString()} Federal SAEs (Abstract Omits Count)`;
    case "WINDOW_OR_DENOMINATOR_DIFFERS":
      return "Follow-Up Window or Denominator Differs";
    case "NO_POSTED_REGISTRY_SAES":
      return "No Federal Safety Table Posted";
    default:
      return totalSae > 0
        ? `${totalSae.toLocaleString()} Federal Registry SAEs`
        : "Federal Safety Table Check";
  }
}

export function humanOverallBannerText(card: PubAuditCard): string {
  const oa = card.outcome_audit.status;
  const sa = card.sae_audit.status;
  if (card.overall_badge === "RED") {
    return "Primary Study Goal Differs From Earliest Pre-Completion Registry Baseline";
  }
  if (oa === "AMENDED_PRE_COMPLETION") {
    return "Primary Goal Updated Before Trial Completion";
  }
  if (oa === "CONSISTENT_PRE_REGISTERED" && (sa === "ABSTRACT_OMITS_NUMERIC_SAES" || sa === "ABSTRACT_OMITS_SAES_AND_WINDOW_DIFFERS")) {
    return "Primary Goal Matches Registry • Abstract Omits Federal SAE Count";
  }
  if (card.overall_badge === "YELLOW") {
    return "Additional Registry Context or Window Difference Noted";
  }
  return "Primary Goal & Safety Counts Align With Federal Registry";
}

export function formatReadableQuote(rawQuote: string | null | undefined, fallbackMeasure?: string): {
  cleanText: string;
  wasRawJson: boolean;
} {
  const trimmed = (rawQuote ?? "").trim();
  if (!trimmed) {
    return { cleanText: fallbackMeasure || "—", wasRawJson: false };
  }
  if (trimmed.startsWith("{") && trimmed.includes('"protocolSection"')) {
    return {
      cleanText: fallbackMeasure && fallbackMeasure.trim()
        ? `${fallbackMeasure} (archived from structured ClinicalTrials.gov JSON record)`
        : "Structured ClinicalTrials.gov protocol/results JSON record anchor",
      wasRawJson: true,
    };
  }
  return {
    cleanText: trimmed
      .replace(/^ARCHIVED_PRIMARY_\d+:\s*/i, "")
      .replace(/^PRIMARY_OUTCOME_\d+:\s*/i, "")
      .replace(/^measure=/i, ""),
    wasRawJson: false,
  };
}

export function SafetyFactsVisual(props: { card: PubAuditCard; showPerArm: boolean }): Node {
  const { card, showPerArm } = props;
  const reg = card.sae_audit.registry;
  const atRisk = reg.num_at_risk;
  const serious = reg.total_serious_affected;
  const deaths = reg.total_deaths_affected;

  if (!atRisk || atRisk <= 0 || card.sae_audit.status === "NO_POSTED_REGISTRY_SAES") {
    return (
      <div className="safety-visual-box" data-testid="harding-safety-visual">
        <p className="rationale-note" style="margin:0;">
          No summable participant denominator or Serious Adverse Event table is posted in the public{" "}
          <code>ClinicalTrials.gov</code> results section for <code>{card.nct_id}</code>.
        </p>
      </div>
    );
  }

  const pct = Math.min(100, Math.max(0, (serious / atRisk) * 100));
  const perThousand = Math.round((serious / atRisk) * 1000);
  const nonSummaryArms = (reg.arms || []).filter((a) => !a.is_summary_total_row && a.serious_at_risk > 0);

  return (
    <div className="safety-visual-box" data-testid="harding-safety-visual">
      <div className="freq-headline">
        <span>
          <strong>{serious.toLocaleString()}</strong> of <strong>{atRisk.toLocaleString()}</strong> participants (
          <strong>{pct.toFixed(1)}%</strong> &bull; <strong>{perThousand} per 1,000</strong>)
        </span>
        <span>
          All-cause deaths recorded: <strong>{deaths.toLocaleString()}</strong>
        </span>
      </div>
      <div
        className="freq-bar-track"
        role="img"
        aria-label={`${pct.toFixed(1)} percent of trial participants experienced a serious adverse event in the federal safety table`}
      >
        <div className="freq-bar-fill" style={`width: ${Math.max(pct > 0 ? 1.5 : 0, pct).toFixed(1)}%;`} />
      </div>
      <div style="display:flex;flex-wrap:wrap;justify-content:space-between;gap:0.35rem 1rem;font-size:0.76rem;color:var(--muted);margin-top:0.35rem;">
        <span>
          Abstract states numeric SAE count:{" "}
          <strong>{card.sae_audit.publication.abstract_has_numeric_sae_count ? "Yes" : "No"}</strong>
        </span>
        {reg.time_frame && <span>Registry window: {reg.time_frame.slice(0, 56)}</span>}
      </div>

      {showPerArm && nonSummaryArms.length > 0 && nonSummaryArms.length <= 5 && (
        <div className="arm-bars-list">
          {nonSummaryArms.slice(0, 4).map((arm) => {
            const armPct = arm.serious_at_risk > 0 ? Math.min(100, (arm.serious_affected / arm.serious_at_risk) * 100) : 0;
            return (
              <div className="arm-bar-row">
                <div className="arm-bar-meta">
                  <span>{arm.title.slice(0, 48)}</span>
                  <span>
                    <strong>{arm.serious_affected.toLocaleString()}</strong> / {arm.serious_at_risk.toLocaleString()} (
                    {armPct.toFixed(1)}%)
                  </span>
                </div>
                <div className="arm-bar-track">
                  <div className="arm-bar-fill" style={`width: ${Math.max(armPct > 0 ? 1.5 : 0, armPct).toFixed(1)}%;`} />
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

function formatShortJournal(journal: string): string {
  const j = (journal || "").trim();
  const low = j.toLowerCase();
  if (low.includes("new england journal of medicine")) return "NEJM";
  if (low === "lancet (london, england)" || low === "the lancet") return "The Lancet";
  if (low.includes("jama internal medicine")) return "JAMA Intern Med";
  if (low.includes("jama network open")) return "JAMA Netw Open";
  if (j.length <= 28) return j;
  const cut = j.slice(0, 27);
  const lastSpace = cut.lastIndexOf(" ");
  return `${(lastSpace > 12 ? cut.slice(0, lastSpace) : cut).trimEnd()}…`;
}

export function LongitudinalTimelineSvg(props: { card: PubAuditCard }): Node {
  const { card } = props;
  const oa = card.outcome_audit;
  const baseDate = oa.study_first_submitted_date || "Archived Baseline";
  const amendDate = oa.documented_amendment_date || (oa.status === "AMENDED_PRE_COMPLETION" ? "Pre-Completion Update" : null);
  const compDate = oa.primary_completion_date || "Completion Cutoff";
  const pubLabel = `${formatShortJournal(card.journal)} (${card.pub_year || "Pub"})`;

  const strokeColor =
    oa.outcome_badge === "RED" ? "#d92d20" : oa.outcome_badge === "YELLOW" ? "#dc6803" : "#079455";

  const nodes: Array<{ x: number; title: string; date: string; color: string }> = amendDate
    ? [
        { x: 95, title: "1. Initial Baseline", date: baseDate, color: "var(--timeline-base-node, #0c233c)" },
        { x: 290, title: "2. Pre-Completion Update", date: amendDate, color: "#f59e0b" },
        { x: 485, title: "3. Primary Completion", date: compDate, color: "#3b82f6" },
        { x: 670, title: "4. Published Article", date: pubLabel, color: strokeColor },
      ]
    : [
        { x: 115, title: "1. Pre-Completion Baseline", date: baseDate, color: "var(--timeline-base-node, #0c233c)" },
        { x: 385, title: "2. Primary Completion", date: compDate, color: "#3b82f6" },
        { x: 655, title: "3. Published Article", date: pubLabel, color: strokeColor },
      ];

  const firstX = nodes[0].x;
  const lastX = nodes[nodes.length - 1].x;

  return (
    <div className="timeline-card" data-testid="longitudinal-timeline-card">
      <div className="timeline-card-header">
        <h4>Longitudinal Federal Registry-to-Publication Trajectory ({card.nct_id})</h4>
        <span className={`badge-tag badge-${oa.outcome_badge.toLowerCase()}`}>
          {humanOutcomeLabel(oa.status)}
        </span>
      </div>
      <svg
        className="timeline-svg"
        viewBox="0 0 760 104"
        role="img"
        aria-label={`Longitudinal clinical trial timeline for ${card.nct_id}`}
      >
        <line x1={firstX} y1="44" x2={lastX} y2="44" stroke="var(--timeline-track, #cbd5e1)" stroke-width="4" stroke-linecap="round" />
        <line
          x1={nodes[nodes.length - 2].x}
          y1="44"
          x2={lastX}
          y2="44"
          stroke={strokeColor}
          stroke-width="4"
          stroke-linecap="round"
        />
        {nodes.map((nd) => (
          <g>
            <circle cx={String(nd.x)} cy="44" r="9" fill="var(--surface)" stroke={nd.color} stroke-width="4" />
            <text
              x={String(nd.x)}
              y="22"
              text-anchor="middle"
              fill="var(--ink)"
              font-size="11.5"
              font-weight="700"
            >
              {nd.title}
            </text>
            <text
              x={String(nd.x)}
              y="74"
              text-anchor="middle"
              fill="var(--muted)"
              font-size="11"
            >
              {nd.date}
            </text>
          </g>
        ))}
      </svg>
    </div>
  );
}
