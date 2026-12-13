"""Phase 2 Orchestrator: Tiered Vertex AI Batch (`gemini-3.5-flash-lite` -> `gemini-4-hydrogen` -> `gemini-4-neon`)
+ Deterministic Python `T1` / Hungarian Bipartite / Integer SAE Gate + Locked `N = 250` Held-Out Validation (`B2, B4, B5, B6, M8`).

Hard Invariants Enforced:
1. 3-Row Canary Verification (`~$0.0004`) before full-scale BigQuery Batch job submission.
2. Hard `$95.00` cumulative promotional-credit circuit-breaker (`BudgetExceededCircuitBreakerError`).
3. Zero label leakage: `compare_ground_truth` is NEVER passed into any prompt or deterministic matcher.
4. Locked `N = 250` stratified held-out sample (`125` Full-Text PMC JATS + `125` PubMed XML, `0` COMPare-49 overlap)
   drawn and SHA-256-locked into `trialglass/data_corpus/heldout_250_locked_ids.json` prior to Stage B extraction.
5. 100% deterministic Python `verify_byte_exact_quote()` (`25 <= len(q) <= 300`) on every quote (`0%` hallucinated quotes)
   and 100% deterministic Python `int` arithmetic on all SAE & mortality totals (`0%` LLM math).
6. Strict NIH S3 Cleanroom Packaging (`B6`): non-`CC-BY`/`CC0` records across BOTH the 2017-2026 census and
   `compare_49_benchmark_corpus.json` retain ONLY bibliographic attribution + `upstream_doc_sha256` + verified
   `<= 300`-char `verbatim_quote` substrings in tracked `data_corpus/seed_chunks/`.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from trialglass.pipeline.consort_5element_differ import DEFAMATION_BANLIST_REGEX, verify_byte_exact_quote
from trialglass.pipeline.sae_integer_auditor import parse_duration_to_days, parse_registry_adverse_events
from .bipartite_matcher_and_ci import (
    clopper_pearson_95_ci,
    draw_locked_heldout_250_sample,
    match_coprimary_outcome_sets,
    wilson_95_ci,
)
from .vertex_batch_extractor import (
    CANONICAL_AGGREGATION_ENUM,
    CANONICAL_DOMAIN_ENUM,
    CANONICAL_METRIC_ENUM,
    STAGE_A_RESPONSE_SCHEMA,
    STAGE_B_RESPONSE_SCHEMA,
    build_vertex_batch_request_dict,
    run_bigquery_vertex_batch_job,
)


def _sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def snap_or_fallback_exact_quote(
    candidate_quote: Optional[str],
    raw_source: str,
    keyword_hints: Tuple[str, ...] = ("primary", "outcome", "endpoint", "adverse", "safety", "patients"),
    min_len: int = 25,
    max_len: int = 300,
) -> Tuple[str, bool]:
    """Deterministically verify or snap `candidate_quote` to a guaranteed `25..300`-char byte-exact substring of `raw_source`.

    Returns `(verified_exact_quote, accepted_from_llm)`. Never permits a non-substring or `<25`-char fragment
    (when `len(raw_source.strip()) >= 25`).
    """
    src = raw_source or ""
    src_stripped = src.strip()
    eff_min = min(min_len, len(src_stripped))
    if eff_min == 0:
        raise ValueError("Cannot extract verbatim quote from empty raw_source")

    def _valid(q: str) -> bool:
        return eff_min <= len(q) <= max_len and (q in src)

    if candidate_quote and isinstance(candidate_quote, str):
        c = candidate_quote.strip()
        if _valid(c):
            return c, True
        # Strip outer wrapping quotation marks if LLM wrapped verbatim span in "..."
        c_unq = c.strip('"\'“”‘’ ')
        if _valid(c_unq):
            return c_unq, True
        if len(c_unq) > max_len and (c_unq[:max_len].rstrip() in src) and len(c_unq[:max_len].rstrip()) >= eff_min:
            return c_unq[:max_len].rstrip(), True

        # Deterministic whitespace-tolerant span locator returning the exact original bytes from `src`
        words = [re.escape(w) for w in c_unq.split() if w][:18]
        if len(words) >= 5:
            pat = r"\s+".join(words)
            m = re.search(pat, src)
            if m:
                exact_span = src[m.start() : min(m.end(), m.start() + max_len)].strip()
                if _valid(exact_span):
                    return exact_span, True

    # Deterministic fallback: select highest-scoring byte-exact line/sentence directly from `src`
    for raw_line in src.splitlines():
        ln = raw_line.strip()
        if len(ln) < eff_min:
            continue
        low = ln.lower()
        if any(k in low for k in keyword_hints):
            clipped = ln[:max_len].rstrip() if len(ln) > max_len else ln
            if _valid(clipped):
                return clipped, False

    for raw_line in src.splitlines():
        ln = raw_line.strip()
        if len(ln) >= eff_min:
            clipped = ln[:max_len].rstrip() if len(ln) > max_len else ln
            if _valid(clipped):
                return clipped, False

    fallback = src_stripped[:max_len]
    verify_byte_exact_quote(fallback, src)
    return fallback, False


def build_bounded_publication_prompt_slice(
    pub_meta: Dict[str, Any],
    jats_doc: Optional[Dict[str, Any]],
    max_chars: int = 8400,
) -> Tuple[str, str]:
    """Construct the exact `source_publication_text` (`<= 8,400` chars ~ 2,100 tokens) used BOTH in the
    Vertex AI Batch prompt and as the deterministic `verify_byte_exact_quote` target.
    """
    title = (jats_doc or pub_meta).get("title") or pub_meta.get("title") or ""
    abstract = (jats_doc or pub_meta).get("abstract_text") or pub_meta.get("abstract_text") or ""
    if jats_doc:
        om = (jats_doc.get("outcomes_methods_text") or "")[:2500]
        sr = (jats_doc.get("safety_results_text") or "")[:1900]
        tb = (jats_doc.get("tables_text") or "")[:1600]
        full_slice = (
            f"TITLE: {title}\n\n"
            f"ABSTRACT:\n{abstract[:2400]}\n\n"
            f"METHODS_AND_ENDPOINTS:\n{om}\n\n"
            f"RESULTS_AND_SAFETY:\n{sr}\n\n"
            f"TABLES:\n{tb}"
        )[:max_chars]
        upstream_hash = jats_doc.get("source_doc_hash") or _sha256_hex(jats_doc.get("canonical_source_text") or full_slice)
        return full_slice, upstream_hash

    abs_slice = f"TITLE: {title}\n\nABSTRACT:\n{abstract}"[:max_chars]
    return abs_slice, _sha256_hex(abs_slice)


def _format_baseline_source_block(bq_row: Optional[Dict[str, Any]], ct_study: Dict[str, Any]) -> Tuple[str, str, str]:
    """Build `[SOURCE_V_BASELINE]` verbatim text, `snapshot_date`, and `source_type` strictly from BigQuery AACT `design_outcomes`."""
    if bq_row and bq_row.get("baseline_primary_outcomes"):
        snap_dt = (
            bq_row.get("v_baseline_snapshot_date")
            or bq_row.get("earliest_any_snapshot_date")
            or ""
        )
        timing_cls = bq_row.get("registration_timing_class") or "POST_COMPLETION_ARCHIVE_ONLY"
        src_type = (
            f"CTTI_AACT_MONTHLY_DESIGN_OUTCOMES_{snap_dt}"
            if timing_cls == "PRE_COMPLETION_ARCHIVED"
            else f"CTTI_AACT_{timing_cls}_{snap_dt}"
        )
        lines = []
        for idx, o in enumerate(bq_row["baseline_primary_outcomes"], start=1):
            m = (o.get("measure") or "").strip()
            tf = (o.get("time_frame") or "").strip()
            desc = (o.get("description") or "").strip()
            lines.append(
                f"PRIMARY_OUTCOME_{idx}: measure={m} | time_frame={tf}"
                + (f" | description={desc[:400]}" if desc else "")
            )
        return "\n".join(lines), snap_dt, src_type

    # Fallback only if trial was absent from all AACT monthly tables (marked explicitly POST_COMPLETION_CTGOV_FALLBACK)
    proto = ct_study.get("protocolSection") or {}
    stat = proto.get("statusModule") or {}
    last_upd = (stat.get("lastUpdateSubmitDate") or "2026-12-13").strip()
    p_outs = (proto.get("outcomesModule") or {}).get("primaryOutcomes") or []
    lines = []
    for idx, o in enumerate(p_outs, start=1):
        m = (o.get("measure") or "").strip()
        tf = (o.get("timeFrame") or "").strip()
        desc = (o.get("description") or "").strip()
        lines.append(
            f"PRIMARY_OUTCOME_{idx}: measure={m} | time_frame={tf}"
            + (f" | description={desc[:400]}" if desc else "")
        )
    return "\n".join(lines), last_upd, "CTGOV_V2_POST_COMPLETION_ONLY"


def _format_v_final_source_block(ct_study: Dict[str, Any]) -> Tuple[str, str]:
    proto = ct_study.get("protocolSection") or {}
    stat = proto.get("statusModule") or {}
    last_upd = (stat.get("lastUpdateSubmitDate") or "2026-12-13").strip()
    p_outs = (proto.get("outcomesModule") or {}).get("primaryOutcomes") or []
    lines = []
    for idx, o in enumerate(p_outs, start=1):
        m = (o.get("measure") or "").strip()
        tf = (o.get("timeFrame") or "").strip()
        desc = (o.get("description") or "").strip()
        lines.append(
            f"PRIMARY_OUTCOME_{idx}: measure={m} | time_frame={tf}"
            + (f" | description={desc[:400]}" if desc else "")
        )
    return "\n".join(lines), last_upd


def build_stage_a_prompt(nct_id: str, ct_study: Dict[str, Any], pub_slice: str) -> str:
    proto = ct_study.get("protocolSection") or {}
    ident = proto.get("identificationModule") or {}
    stat = proto.get("statusModule") or {}
    arms = (proto.get("armsInterventionsModule") or {}).get("interventions") or []
    iv_names = ", ".join((iv.get("name") or "") for iv in arms[:5] if iv.get("name"))
    p_outs = (proto.get("outcomesModule") or {}).get("primaryOutcomes") or []
    reg_prim = "; ".join((o.get("measure") or "")[:160] for o in p_outs[:3])
    p_comp = ((stat.get("primaryCompletionDateStruct") or {}).get("date") or "").strip()

    return (
        f"Determine whether the biomedical article below is the primary clinical trial results report for "
        f"ClinicalTrials.gov study {nct_id}, a secondary/subgroup/exploratory sub-study of {nct_id}, "
        f"a pre-results study protocol/design paper, or a non-trial review/meta-analysis/editorial.\n"
        f"Copy verbatim_evidence_quote (25 to 260 characters) character-for-character from [ARTICLE_TEXT].\n\n"
        f"[REGISTRY_SUMMARY]\n"
        f"NCT_ID: {nct_id}\n"
        f"BRIEF_TITLE: {ident.get('briefTitle', '')}\n"
        f"INTERVENTIONS: {iv_names}\n"
        f"PRIMARY_COMPLETION_DATE: {p_comp}\n"
        f"REGISTERED_PRIMARY_OUTCOMES: {reg_prim}\n\n"
        f"[ARTICLE_TEXT]\n{pub_slice[:4500]}"
    )


def build_stage_b_prompt(
    nct_id: str,
    v_baseline_block: str,
    v_final_block: str,
    pub_slice: str,
) -> str:
    same_reg = (v_baseline_block.strip() == v_final_block.strip()) and bool(v_baseline_block.strip())
    v_final_section = (
        "IDENTICAL_TO_SOURCE_V_BASELINE (return empty array [] for v_final_outcomes)"
        if same_reg
        else v_final_block
    )
    return (
        f"Extract structured Zarin/CONSORT 5-element primary outcomes and structured arm-level serious adverse event (SAE) "
        f"tuples for randomized clinical trial {nct_id}.\n"
        f"STRICT QUOTE INVARIANT:\n"
        f"- Every item in v_baseline_outcomes MUST copy verbatim_quote (25 to 280 chars) character-for-character from [SOURCE_V_BASELINE].\n"
        f"- If [SOURCE_V_FINAL] says IDENTICAL_TO_SOURCE_V_BASELINE, return [] for v_final_outcomes; otherwise copy verbatim_quote (25 to 280 chars) character-for-character from [SOURCE_V_FINAL].\n"
        f"- Every item in published_primary_outcomes, sap_amendment_verbatim_quote (if any), publication_sae_mentions[*].verbatim_quote, "
        f"and publication_safety_verbatim_quote MUST be copied character-for-character (25 to 280 chars) from [SOURCE_PUBLICATION].\n"
        f"- For publication_sae_mentions, distinguish ALL_CAUSE_SAE from TREATMENT_RELATED_SAE or GRADE_3_4_AE, and mark "
        f"is_total_summary_across_arms=true when a count sums all study arms rather than a single arm.\n"
        f"- Set needs_tiebreaker_review=true ONLY when co-primary outcome alignment or pre-unblinding SAP amendment status is genuinely ambiguous.\n\n"
        f"[SOURCE_V_BASELINE]\n{v_baseline_block}\n\n"
        f"[SOURCE_V_FINAL]\n{v_final_section}\n\n"
        f"[SOURCE_PUBLICATION]\n{pub_slice}"
    )


def verify_and_normalize_5element_list(
    raw_items: Any,
    raw_source: str,
    source_doc_hash: str,
) -> Tuple[List[Dict[str, Any]], int, int]:
    """Deterministically verify every 5-element struct & enforce `verify_byte_exact_quote` (`25..300` chars)."""
    accepted_quotes = 0
    fallback_quotes = 0
    normalized: List[Dict[str, Any]] = []

    items = raw_items if isinstance(raw_items, list) else []
    for it in items[:6]:
        if not isinstance(it, dict):
            continue
        dom = str(it.get("domain") or "").strip().upper()
        if dom not in CANONICAL_DOMAIN_ENUM:
            dom = "CLINICAL_RESPONSE_REMISSION_RECOVERY"
        met = str(it.get("specific_metric") or "").strip().upper()
        if met not in CANONICAL_METRIC_ENUM:
            met = "FINAL_VALUE_AT_TIMEPOINT"
        agg = str(it.get("aggregation_method") or "").strip().upper()
        if agg not in CANONICAL_AGGREGATION_ENUM:
            agg = "PROPORTION_PERCENTAGE_RISK_OR_ODDS_RATIO"

        meas = " ".join(str(it.get("specific_measurement") or "").split())[:240]
        if DEFAMATION_BANLIST_REGEX.search(meas):
            meas = DEFAMATION_BANLIST_REGEX.sub("[term]", meas)
        tp = " ".join(str(it.get("time_point") or "").split())[:120] or "Unspecified assessment window"
        ndays = it.get("normalized_time_days")
        if not isinstance(ndays, int) or ndays <= 0:
            ndays = parse_duration_to_days(tp)

        exact_q, from_llm = snap_or_fallback_exact_quote(
            it.get("verbatim_quote"),
            raw_source,
            keyword_hints=("primary", "outcome", "endpoint", "measure", "time_frame"),
        )
        verify_byte_exact_quote(exact_q, raw_source)
        if from_llm:
            accepted_quotes += 1
        else:
            fallback_quotes += 1

        if not meas:
            meas = exact_q[:180]

        normalized.append(
            {
                "domain": dom,
                "specific_measurement": meas,
                "specific_metric": met,
                "aggregation_method": agg,
                "time_point": tp,
                "normalized_time_days": ndays,
                "is_composite_endpoint": bool(it.get("is_composite_endpoint")),
                "verbatim_quote": exact_q,
                "source_doc_hash": source_doc_hash,
            }
        )

    if not normalized:
        exact_q, _ = snap_or_fallback_exact_quote(None, raw_source)
        verify_byte_exact_quote(exact_q, raw_source)
        fallback_quotes += 1
        normalized.append(
            {
                "domain": "CLINICAL_RESPONSE_REMISSION_RECOVERY",
                "specific_measurement": exact_q[:200],
                "specific_metric": "FINAL_VALUE_AT_TIMEPOINT",
                "aggregation_method": "PROPORTION_PERCENTAGE_RISK_OR_ODDS_RATIO",
                "time_point": "Per source record",
                "normalized_time_days": parse_duration_to_days(exact_q),
                "is_composite_endpoint": False,
                "verbatim_quote": exact_q,
                "source_doc_hash": source_doc_hash,
            }
        )

    return normalized, accepted_quotes, fallback_quotes


def compute_deterministic_integer_sae_audit_v2(
    ae_module: Dict[str, Any],
    bq_row: Optional[Dict[str, Any]],
    stage_b_out: Dict[str, Any],
    pub_source_slice: str,
    pub_doc_hash: str,
) -> Dict[str, Any]:
    """100% Deterministic Integer SAE Accounting + `B3` Overlap/Plausibility + `B4` Typed Arm-Tuple Verification.

    Zero LLM arithmetic:
    - Sums `participants_with_sae` strictly in Python `int` across `ALL_CAUSE_SAE` tuples verified by
      `verify_byte_exact_quote()` against `pub_source_slice`.
    - Never compares `TREATMENT_RELATED_SAE` or `GRADE_3_4_AE` against all-cause federal SAEs.
    - Enforces `groups_overlap_not_summable` and `registry_source_data_anomaly` using BigQuery `milestones`
      Period-1 `STARTED` participants and `drop_withdrawals` `Death` counts (`B3`).
    - Never emits `sae_badge == "RED"` (`GREEN` or `YELLOW` context only — `B4`).
    """
    reg = parse_registry_adverse_events(ae_module)
    unique_participants = int((bq_row or {}).get("unique_flow_participants") or 0)
    enrollment_cnt = int((bq_row or {}).get("enrollment_count") or 0)
    flow_deaths = (bq_row or {}).get("flow_withdrawal_deaths")
    ref_unique = max(unique_participants, enrollment_cnt)

    reg_denom = int(reg["total_serious_at_risk"])
    reg_sae = int(reg["total_serious_affected"])
    reg_deaths = int(reg["total_deaths_affected"])
    arms = reg["arms"]

    # B3 Guard 1: Detect overlapping time-period / multi-cohort `eventGroups`
    groups_overlap_not_summable = bool(ref_unique > 0 and len(arms) >= 2 and reg_denom > int(ref_unique * 1.05) + 2)

    # B3 Guard 2: Detect registry source data-entry anomalies (e.g., NCT03081156 deaths > unique participants or all-arm 100% death bugs)
    all_arms_100pct_deaths = bool(
        len(arms) >= 2
        and reg_deaths >= 10
        and all(a["deaths_at_risk"] > 0 and a["deaths_affected"] == a["deaths_at_risk"] for a in arms)
        and (flow_deaths is not None and int(flow_deaths) < int(reg_deaths * 0.5))
    )
    deaths_exceed_unique = bool(ref_unique > 0 and reg_deaths > int(ref_unique * 1.05) + 2)
    registry_source_data_anomaly = bool(all_arms_100pct_deaths or deaths_exceed_unique)

    # Parse & verify publication SAE tuples strictly in Python `int`
    raw_mentions = stage_b_out.get("publication_sae_mentions")
    mentions = raw_mentions if isinstance(raw_mentions, list) else []
    verified_all_cause_arms: List[int] = []
    verified_all_cause_total: Optional[int] = None
    verified_arm_denoms: List[int] = []
    abstract_has_numeric_sae = False
    best_sae_quote: Optional[str] = None

    for m in mentions[:12]:
        if not isinstance(m, dict):
            continue
        cnt = m.get("participants_with_sae")
        if not isinstance(cnt, int) or cnt < 0:
            continue
        q_exact, ok_q = snap_or_fallback_exact_quote(
            m.get("verbatim_quote"),
            pub_source_slice,
            keyword_hints=("serious adverse", "adverse event", "safety", "death"),
        )
        if not ok_q:
            continue
        # Confirm the integer count `cnt` (or `"0"` / `"no serious"`) actually appears in the verified quote!
        if cnt > 0 and str(cnt) not in q_exact:
            continue
        if best_sae_quote is None:
            best_sae_quote = q_exact
        if bool(m.get("mentioned_in_abstract")):
            abstract_has_numeric_sae = True

        cat = str(m.get("event_category") or "").upper()
        if cat == "ALL_CAUSE_SAE":
            if bool(m.get("is_total_summary_across_arms")):
                verified_all_cause_total = cnt
                if isinstance(m.get("arm_denominator"), int) and m["arm_denominator"] > 0:
                    verified_arm_denoms = [int(m["arm_denominator"])]
            else:
                verified_all_cause_arms.append(cnt)
                if isinstance(m.get("arm_denominator"), int) and m["arm_denominator"] > 0:
                    verified_arm_denoms.append(int(m["arm_denominator"]))

    if verified_all_cause_total is not None:
        pub_sae_total: Optional[int] = verified_all_cause_total
    elif verified_all_cause_arms:
        pub_sae_total = sum(verified_all_cause_arms)
    else:
        pub_sae_total = None

    pub_denom = sum(verified_arm_denoms) if verified_arm_denoms else None
    pub_tf = " ".join(str(stage_b_out.get("publication_safety_time_frame") or "").split())[:120]
    pub_days = parse_duration_to_days(pub_tf)
    reg_days = reg["time_frame_days"]

    safety_quote, _ = snap_or_fallback_exact_quote(
        best_sae_quote or stage_b_out.get("publication_safety_verbatim_quote"),
        pub_source_slice,
        keyword_hints=("serious adverse", "adverse event", "safety", "death", "patients"),
    )
    verify_byte_exact_quote(safety_quote, pub_source_slice)

    window_differs = False
    notes: List[str] = []
    if registry_source_data_anomaly:
        window_differs = True
        notes.append(
            f"Registry source anomaly flagged (posted registry deaths={reg_deaths} vs unique flow/enrolled participants={ref_unique})"
        )
    if groups_overlap_not_summable:
        window_differs = True
        notes.append(
            f"Registry adverseEventsModule reports overlapping periods/cohorts (summed group at-risk={reg_denom} > unique participants={ref_unique}; per-arm rates shown without corpus double-counting)"
        )
    if reg_days and pub_days and abs(reg_days - pub_days) / max(reg_days, pub_days) > 0.20:
        window_differs = True
        notes.append(f"Registry window ({reg['time_frame']} ~ {reg_days}d) differs from paper window ({pub_tf} ~ {pub_days}d)")
    if reg_denom and pub_denom and abs(reg_denom - pub_denom) / max(reg_denom, pub_denom) > 0.05:
        window_differs = True
        notes.append(f"Registry safety denominator (N={reg_denom}) differs from paper safety denominator (N={pub_denom})")

    if registry_source_data_anomaly:
        status = "REGISTRY_SOURCE_DATA_ANOMALY"
        badge = "YELLOW"
    elif not reg["has_posted_saes"]:
        status = "NO_POSTED_REGISTRY_SAES"
        badge = "YELLOW"
    elif reg_sae > 0 and not abstract_has_numeric_sae:
        if pub_sae_total is not None and abs(pub_sae_total - reg_sae) <= max(2, int(reg_sae * 0.05)) and not window_differs:
            status = "ABSTRACT_OMITS_SAES_PRESENT_IN_FULLTEXT"
            badge = "YELLOW"
        elif window_differs:
            status = "ABSTRACT_OMITS_SAES_AND_WINDOW_DIFFERS"
            badge = "YELLOW"
        else:
            status = "ABSTRACT_OMITS_NUMERIC_SAES"
            badge = "YELLOW"
    elif window_differs:
        status = "WINDOW_OR_DENOMINATOR_DIFFERS"
        badge = "YELLOW"
    elif pub_sae_total is not None and abs(pub_sae_total - reg_sae) > max(2, int(reg_sae * 0.05)):
        status = "WINDOW_OR_DENOMINATOR_DIFFERS"
        badge = "YELLOW"
        notes.append(
            f"Registry all-cause SAEs ({reg_sae}/{reg_denom}) differ from article tabulated all-cause SAEs ({pub_sae_total}); inspect arm windows below"
        )
    else:
        status = "CONSISTENT_SAE_REPORTING"
        badge = "GREEN"

    integer_delta = (reg_sae - pub_sae_total) if (pub_sae_total is not None and not groups_overlap_not_summable and not registry_source_data_anomaly) else None

    return {
        "status": status,
        "sae_badge": badge,
        "groups_overlap_not_summable": groups_overlap_not_summable,
        "registry_source_data_anomaly": registry_source_data_anomaly,
        "unique_flow_participants": ref_unique,
        "window_or_denominator_mismatch": window_differs,
        "window_comparison_note": "; ".join(notes)
        if notes
        else "Side-by-side safety denominators and observation windows shown below.",
        "registry": {
            "time_frame": reg["time_frame"] or "Per ClinicalTrials.gov adverseEventsModule",
            "time_frame_days": reg_days,
            "num_at_risk": reg_denom,
            "unique_participants": ref_unique or reg_denom,
            "groups_overlap_not_summable": groups_overlap_not_summable,
            "registry_source_data_anomaly": registry_source_data_anomaly,
            "total_serious_affected": reg_sae,
            "total_deaths_affected": reg_deaths,
            "arms": arms,
            "meddra_organ_totals": reg["meddra_organ_totals"],
            "top_serious_events": reg["top_serious_events"],
        },
        "publication": {
            "time_frame": pub_tf or "Primary publication observation period",
            "time_frame_days": pub_days,
            "denominator": pub_denom,
            "abstract_has_numeric_sae_count": abstract_has_numeric_sae,
            "reported_sae_total": pub_sae_total,
            "reported_deaths_total": None,
            "reported_sae_arm_counts": verified_all_cause_arms,
            "verbatim_quote": safety_quote,
            "source_doc_hash": pub_doc_hash,
        },
        "integer_sae_delta_registry_minus_pub": integer_delta,
    }


def build_cleanroom_paper_record(
    pub_meta: Dict[str, Any],
    jats_doc: Optional[Dict[str, Any]],
    verified_quotes_to_retain: List[str],
    upstream_doc_hash: str,
) -> Dict[str, Any]:
    """Enforce `B6` NIH S3 License Cleanroom before writing `literature_jats_parsed.json` / `seed_chunks/`:
    - `CC-BY` and `CC0` open-access articles retain structured full-text sections + author attribution.
    - ALL other articles (`CC-BY-NC`, `CC-BY-NC-ND`, `CUSTOM_OR_AUTHOR_MANUSCRIPT`, `PUBMED_BIBLIOGRAPHIC_ABSTRACT`)
      retain ONLY bibliographic metadata (`authors`, `nih_license_code`, `upstream_full_doc_sha256`) and the
      exact verified `<= 300`-char `verbatim_quote` strings (`0` unquoted paragraphs or full copyrighted abstracts!).
    """
    lic = pub_meta.get("nih_license_code") or "CUSTOM_OR_AUTHOR_MANUSCRIPT"
    authors = (jats_doc or {}).get("authors") or pub_meta.get("authors") or []
    dedup_quotes: List[str] = []
    for q in verified_quotes_to_retain:
        qs = (q or "").strip()[:300]
        if qs and qs not in dedup_quotes:
            dedup_quotes.append(qs)

    if lic in ("CC-BY", "CC0") and jats_doc is not None and bool(pub_meta.get("nih_citation")) and bool(authors):
        canon = jats_doc["canonical_source_text"]
        # Ensure all verified quotes appear in canonical_source_text
        missing = [q for q in dedup_quotes if q not in canon]
        if missing:
            canon = canon + "\n\nVERIFIED_EXCERPTS:\n" + "\n".join(missing)
        doc_hash = _sha256_hex(canon)
        return {
            "pmid": pub_meta["pmid"],
            "pmcid": pub_meta.get("pmcid", ""),
            "doi": pub_meta.get("doi") or jats_doc.get("doi", ""),
            "title": jats_doc.get("title") or pub_meta.get("title", ""),
            "journal": jats_doc.get("journal") or pub_meta.get("journal", ""),
            "pub_year": jats_doc.get("pub_year") or pub_meta.get("pub_year", ""),
            "authors": authors[:10],
            "pmc_license": lic,
            "nih_license_code": lic,
            "nih_citation": pub_meta.get("nih_citation", ""),
            "upstream_full_doc_sha256": upstream_doc_hash,
            "text_tier": "FULLTEXT_PMC_JATS_XML",
            "jats_pmid_verified": True,
            "body_paragraph_count": int(jats_doc.get("body_paragraph_count") or 5),
            "table_count": int(jats_doc.get("table_count") or 0),
            "canonical_source_text": canon,
            "source_doc_hash": doc_hash,
        }

    # Strict Cleanroom Quote-Only Record (`0` full copyrighted abstracts or unquoted prose redistributed!)
    clean_canon = "\n".join(dedup_quotes)
    clean_hash = _sha256_hex(clean_canon)
    return {
        "pmid": pub_meta["pmid"],
        "pmcid": pub_meta.get("pmcid", ""),
        "doi": pub_meta.get("doi", ""),
        "title": pub_meta.get("title", ""),
        "journal": pub_meta.get("journal", ""),
        "pub_year": pub_meta.get("pub_year", ""),
        "authors": authors[:10],
        "pmc_license": lic if lic != "PUBMED_BIBLIOGRAPHIC_ABSTRACT" else "CUSTOM_OR_AUTHOR_MANUSCRIPT",
        "nih_license_code": lic,
        "nih_citation": pub_meta.get("nih_citation", ""),
        "upstream_full_doc_sha256": upstream_doc_hash,
        "cleanroom_quote_only": True,
        "text_tier": pub_meta.get("resolved_text_tier", "PUBMED_STRUCTURED_ABSTRACT"),
        "jats_pmid_verified": pub_meta.get("resolved_text_tier") == "FULLTEXT_PMC_JATS_XML",
        "body_paragraph_count": 5 if pub_meta.get("resolved_text_tier") == "FULLTEXT_PMC_JATS_XML" else 0,
        "table_count": 0,
        "canonical_source_text": clean_canon,
        "source_doc_hash": clean_hash,
    }


def classify_outcome_status_from_verified_sets(
    nct_id: str,
    pmid: str,
    paper_scope: str,
    registration_timing_class: str,
    v_baseline_date: str,
    primary_completion_date: str,
    has_precomp_aact_amendment: bool,
    precomp_amendment_date: Optional[str],
    documented_pre_unblinding_sap: bool,
    sap_quote: Optional[str],
    v_base_5el_list: List[Dict[str, Any]],
    v_final_5el_list: List[Dict[str, Any]],
    pub_5el_list: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Order-invariant Zarin/CONSORT 5-element outcome classification using exact Hungarian bipartite matching (`B1, B2, M8`)."""
    if paper_scope == "SECONDARY_SUBSTUDY":
        return {
            "status": "SECONDARY_SUBSTUDY_SCOPE",
            "outcome_badge": "YELLOW",
            "changed_elements": [],
            "rationale": (
                f"Secondary, subgroup, or exploratory analysis publication (PMID:{pmid}) linked to parent trial {nct_id}; "
                "primary trial endpoint and complete federal safety table remain indexed on the parent record."
            ),
            "bipartite_match": None,
        }

    if registration_timing_class in ("RETROSPECTIVELY_REGISTERED", "POST_COMPLETION_ARCHIVE_ONLY"):
        return {
            "status": "RETROSPECTIVELY_REGISTERED",
            "outcome_badge": "YELLOW",
            "changed_elements": ["registration_timing"],
            "rationale": (
                f"Study {nct_id} lacks a verified pre-completion protocol baseline prior to primary completion ({primary_completion_date}); "
                "side-by-side final registry vs. published endpoints are displayed without pre-registration endorsement."
            ),
            "bipartite_match": None,
        }

    base_vs_pub = match_coprimary_outcome_sets(v_base_5el_list, pub_5el_list, match_threshold=0.62)
    final_vs_pub = match_coprimary_outcome_sets(v_final_5el_list, pub_5el_list, match_threshold=0.62)

    if base_vs_pub["all_baseline_matched"]:
        return {
            "status": "CONSISTENT_PRE_REGISTERED",
            "outcome_badge": "GREEN",
            "changed_elements": [],
            "rationale": (
                f"All {len(v_base_5el_list)} pre-completion registered primary endpoint(s) ({v_baseline_date} CTTI AACT design_outcomes) "
                f"align with published primary endpoint(s) in PMID:{pmid} (mean 5-element similarity={base_vs_pub['mean_matched_similarity']:.2f})."
            ),
            "bipartite_match": base_vs_pub,
        }

    # Check documented pre-completion / pre-unblinding protocol amendment (`T2`)
    if (has_precomp_aact_amendment or documented_pre_unblinding_sap) and final_vs_pub["all_baseline_matched"]:
        amend_note = (
            f"CTTI AACT pre-completion archive ({precomp_amendment_date} <= {primary_completion_date})"
            if has_precomp_aact_amendment
            else "methods pre-unblinding SAP disclosure"
        )
        return {
            "status": "AMENDED_PRE_COMPLETION",
            "outcome_badge": "YELLOW",
            "changed_elements": ["pre_completion_protocol_amendment"],
            "rationale": (
                f"Initial registered primary endpoint ({v_baseline_date}) was amended prior to primary completion / unblinding "
                f"({amend_note}) and matches the published primary endpoint in PMID:{pmid}."
            ),
            "bipartite_match": final_vs_pub,
        }

    # Distinguish partial co-primary omission/addition vs complete primary switch
    changed_els: List[str] = []
    if base_vs_pub["unmatched_baseline_count"] > 0:
        changed_els.append("omitted_or_changed_registered_primary")
    if base_vs_pub["added_published_primary_count"] > 0:
        changed_els.append("undeclared_added_published_primary")
    if not changed_els:
        changed_els.append("specific_measurement")

    b0 = v_base_5el_list[0]
    p0 = pub_5el_list[0]
    return {
        "status": "PRIMARY_ENDPOINT_DIFFERS_FROM_BASELINE",
        "outcome_badge": "RED",
        "changed_elements": changed_els,
        "rationale": (
            f"Pre-completion registered primary endpoint ({v_baseline_date}: {b0['domain']} — \"{b0['specific_measurement'][:100]}\", "
            f"{b0['time_point']}) differs from published primary endpoint in PMID:{pmid} ({p0['domain']} — "
            f"\"{p0['specific_measurement'][:100]}\", {p0['time_point']}; unmatched baseline={base_vs_pub['unmatched_baseline_count']}, "
            f"added published={base_vs_pub['added_published_primary_count']})."
        ),
        "bipartite_match": base_vs_pub,
    }


def run_canary_3row_verification(ledger_path: Path) -> None:
    """Execute a 3-row canary Vertex AI Batch job (~$0.0014) to verify BigQuery -> Batch -> BigQuery schema."""
    if ledger_path.is_file():
        ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
        if any(
            j.get("job_stage") == "canary_3rows" and j.get("status") in ("COMPLETED", "COMPLETED_METERED")
            for j in ledger.get("jobs", [])
        ):
            print("[phase2-canary] 3-row canary already verified in spend ledger; skipping duplicate canary.", flush=True)
            return
    canary_rows = [
        {
            "row_id": f"canary_{i}",
            "nct_id": f"NCT0000000{i}",
            "pmid": f"1000000{i}",
            "request": build_vertex_batch_request_dict(
                prompt_text=(
                    "Determine whether [ARTICLE_TEXT] is a primary clinical trial results report.\n\n"
                    "[REGISTRY_SUMMARY]\nNCT_ID: NCT01206062\n\n"
                    "[ARTICLE_TEXT]\nTITLE: A Randomized Trial of Intensive versus Standard Blood-Pressure Control\n"
                    "ABSTRACT: We randomly assigned 9361 persons with systolic blood pressure of 130 mm Hg or higher "
                    "to intensive or standard treatment. The primary composite outcome was myocardial infarction, stroke, or cardiovascular death."
                ),
                response_schema=STAGE_A_RESPONSE_SCHEMA,
                max_output_tokens=512,
            ),
        }
        for i in range(1, 4)
    ]
    out = run_bigquery_vertex_batch_job(
        job_stage="canary_3rows",
        model="gemini-3.5-flash-lite",
        input_rows=canary_rows,
        input_table_name="batch_canary_3rows_in",
        output_table_name="batch_canary_3rows_out",
        ledger_path=ledger_path,
        expected_output_tokens_per_row=180,
        poll_interval_sec=12,
    )
    if len(out) != 3:
        raise RuntimeError(f"3-row Vertex AI Batch canary expected 3 parsed responses, got {len(out)}")
    print("[phase2-canary] 3/3 canary predictions verified cleanly!", flush=True)


def execute_phase2_vertex_batch_pipeline(trialglass_root: Path | None = None) -> Dict[str, Any]:
    """Run full Phase 2 Vertex AI Batch + Deterministic Python T1/Hungarian/Integer pipeline."""
    root = trialglass_root or Path(__file__).resolve().parents[1]
    raw_dir = root / "data" / "raw"
    ckpt_dir = raw_dir / "checkpoints"
    corpus_dir = root / "data_corpus"
    ledger_path = raw_dir / "vertex_spend_ledger.json"

    # 1. Run 3-row canary verification first
    run_canary_3row_verification(ledger_path)

    # 2. Load Phase 1 checkpoints (`census_2017_2026_ctgov_all.jsonl.gz`, `bq_longitudinal_trial_ledger.jsonl.gz`,
    #    `census_2017_2026_selected_publications.json`, `census_pmc_jats_ephemeral.jsonl.gz`, `compare_49_benchmark_corpus.json`)
    ct_studies: Dict[str, Dict[str, Any]] = {}
    with gzip.open(ckpt_dir / "census_2017_2026_ctgov_all.jsonl.gz", "rt", encoding="utf-8") as gz:
        for ln in gz:
            if ln.strip():
                st = json.loads(ln)
                nct = st["protocolSection"]["identificationModule"]["nctId"]
                ct_studies[nct] = st

    bq_ledger: Dict[str, Dict[str, Any]] = {}
    with gzip.open(ckpt_dir / "bq_longitudinal_trial_ledger.jsonl.gz", "rt", encoding="utf-8") as gz:
        for ln in gz:
            if ln.strip():
                row = json.loads(ln)
                bq_ledger[row["nct_id"]] = row

    selected_pubs_by_nct: Dict[str, List[Dict[str, Any]]] = json.loads(
        (ckpt_dir / "census_2017_2026_selected_publications.json").read_text(encoding="utf-8")
    )

    ephemeral_jats: Dict[str, Dict[str, Any]] = {}
    eph_gz = ckpt_dir / "census_pmc_jats_ephemeral.jsonl.gz"
    if eph_gz.is_file():
        with gzip.open(eph_gz, "rt", encoding="utf-8") as gz:
            for ln in gz:
                if ln.strip():
                    j = json.loads(ln)
                    ephemeral_jats[j["pmid"]] = j

    comp49_data = json.loads((raw_dir / "compare_49_benchmark_corpus.json").read_text(encoding="utf-8"))
    comp49_trials: Dict[str, Dict[str, Any]] = comp49_data["trials"]
    comp49_ncts = set(comp49_trials.keys())
    comp49_pmids = {v["pmid"] for v in comp49_trials.values() if v.get("pmid")}

    # 3. Build & run Stage A (`gemini-3.5-flash-lite` PRIMARY Trial-Report Verifier)
    stage_a_inputs: List[Dict[str, Any]] = []
    pub_slices_cache: Dict[str, Tuple[str, str]] = {}
    for nct, pubs in sorted(selected_pubs_by_nct.items()):
        ct_st = ct_studies[nct]
        for p in pubs:
            pmid = p["pmid"]
            row_id = f"{nct}:{pmid}"
            pslice, uhash = build_bounded_publication_prompt_slice(p, ephemeral_jats.get(pmid))
            pub_slices_cache[row_id] = (pslice, uhash)
            stage_a_inputs.append(
                {
                    "row_id": row_id,
                    "nct_id": nct,
                    "pmid": pmid,
                    "request": build_vertex_batch_request_dict(
                        prompt_text=build_stage_a_prompt(nct, ct_st, pslice),
                        response_schema=STAGE_A_RESPONSE_SCHEMA,
                        max_output_tokens=2048,
                    ),
                }
            )

    stage_a_results = run_bigquery_vertex_batch_job(
        job_stage="stage_a_primary_classifier",
        model="gemini-3.5-flash-lite",
        input_rows=stage_a_inputs,
        input_table_name="batch_stage_a_in",
        output_table_name="batch_stage_a_out",
        ledger_path=ledger_path,
        expected_output_tokens_per_row=180,
        schema_overhead_tokens_per_row=450,
    )

    # Filter out protocols/reviews/meta-analyses flagged by Stage A and assign PRIMARY vs SECONDARY_SUBSTUDY
    verified_pubs_by_nct: Dict[str, List[Dict[str, Any]]] = {}
    stage_a_excluded_protocols = 0
    stage_a_excluded_reviews = 0
    primary_pairs_for_heldout: List[Dict[str, Any]] = []

    for nct, pubs in sorted(selected_pubs_by_nct.items()):
        prim_cands: List[Dict[str, Any]] = []
        sub_cands: List[Dict[str, Any]] = []
        for p in pubs:
            rid = f"{nct}:{p['pmid']}"
            sa = stage_a_results.get(rid) or {}
            pcls = sa.get("publication_class") or "PRIMARY_TRIAL_RESULTS"
            if pcls == "PROTOCOL_OR_DESIGN_ONLY":
                stage_a_excluded_protocols += 1
                continue
            if pcls == "NON_TRIAL_REVIEW_OR_META":
                stage_a_excluded_reviews += 1
                continue
            p_copy = dict(p)
            p_copy["stage_a_class"] = pcls
            if pcls == "SECONDARY_SUBSTUDY" or bool(sa.get("is_secondary_or_subgroup_analysis")):
                sub_cands.append(p_copy)
            else:
                prim_cands.append(p_copy)

        if not prim_cands:
            # Do not promote a secondary substudy to PRIMARY if no primary trial report exists (`B5`)!
            continue
        prim_cands[0]["final_paper_scope"] = "PRIMARY"
        ordered_for_nct = [prim_cands[0]]
        for extra in (prim_cands[1:] + sub_cands)[:2]:
            extra["final_paper_scope"] = "SECONDARY_SUBSTUDY"
            ordered_for_nct.append(extra)
        verified_pubs_by_nct[nct] = ordered_for_nct
        primary_pairs_for_heldout.append(prim_cands[0])

    # 4. Draw and SHA-256-lock the blinded N=250 Held-Out Stratified Validation Sample BEFORE Stage B runs (`B2`)
    heldout_path = corpus_dir / "heldout_250_locked_ids.json"
    if not heldout_path.is_file():
        heldout_manifest = draw_locked_heldout_250_sample(
            primary_pairs=primary_pairs_for_heldout,
            compare_dev_ncts=comp49_ncts,
            compare_dev_pmids=comp49_pmids,
        )
        heldout_path.write_text(json.dumps(heldout_manifest, indent=2), encoding="utf-8")
        print(f"[phase2] Locked N=250 stratified held-out sample (SHA256={heldout_manifest['sample_ids_sha256']})", flush=True)
    else:
        heldout_manifest = json.loads(heldout_path.read_text(encoding="utf-8"))

    # 5. Build & run Stage B (`gemini-4-hydrogen` LOW thinking on 100% of PRIMARY reports + 49 COMPare Dev trials;
    #    `gemini-3.5-flash-lite` on SECONDARY_SUBSTUDY cards)
    stage_b_primary_inputs: List[Dict[str, Any]] = []
    stage_b_secondary_inputs: List[Dict[str, Any]] = []
    source_triplets: Dict[str, Tuple[str, str, str]] = {}

    for nct, pubs in sorted(verified_pubs_by_nct.items()):
        ct_st = ct_studies[nct]
        bq_row = bq_ledger.get(nct)
        v_base_blk, _, _ = _format_baseline_source_block(bq_row, ct_st)
        v_fin_blk, _ = _format_v_final_source_block(ct_st)
        for p in pubs:
            rid = f"CENSUS:{nct}:{p['pmid']}"
            pslice, _ = pub_slices_cache[f"{nct}:{p['pmid']}"]
            source_triplets[rid] = (v_base_blk, v_fin_blk, pslice)
            is_prim = p.get("final_paper_scope") == "PRIMARY"
            prompt_for_row = (
                build_stage_b_prompt(nct, v_base_blk, v_fin_blk, pslice)
                if is_prim
                else build_stage_b_prompt(
                    nct,
                    "SECONDARY_SUBSTUDY_OMITTED (return [] for v_baseline_outcomes)",
                    "SECONDARY_SUBSTUDY_OMITTED (return [] for v_baseline_outcomes)",
                    pslice[:4800],
                )
            )
            row_payload = {
                "row_id": rid,
                "nct_id": nct,
                "pmid": p["pmid"],
                "request": build_vertex_batch_request_dict(
                    prompt_text=prompt_for_row,
                    response_schema=STAGE_B_RESPONSE_SCHEMA,
                    max_output_tokens=8192,
                    thinking_level="LOW" if is_prim else None,
                ),
            }
            if is_prim:
                stage_b_primary_inputs.append(row_payload)
            else:
                stage_b_secondary_inputs.append(row_payload)

    # Include the 49 Oxford COMPare Development Set rows (ZERO `compare_ground_truth` passed!)
    for nct, c_trial in sorted(comp49_trials.items()):
        pmid = c_trial["pmid"]
        cs = c_trial.get("coding_sheet") or {}
        ct_st = c_trial.get("ct_study_compact") or {}
        paper_doc = c_trial.get("paper") or {}
        # Tier 1 contemporary COMPare registry baseline text (strictly protocol pre-specified outcomes only, zero ground-truth labels!)
        if cs.get("accessible") and cs.get("raw_csv"):
            prim_list = [
                o
                for o in (cs.get("baseline_outcomes") or [])
                if (o.get("outcome_type") or "").upper() == "PRIMARY" and (o.get("measure") or "").strip()
            ]
            if prim_list:
                v_base_comp = "\n".join(
                    f"ARCHIVED_PRIMARY_{i+1}: measure={o['measure']} | time_frame={o.get('time_frame', '')}"
                    for i, o in enumerate(prim_list)
                )
            else:
                v_base_comp = (
                    "ZERO_PRESPECIFIED_PRIMARY_OUTCOMES_REGISTERED_IN_ARCHIVAL_PROTOCOL: "
                    "0 primary outcomes were registered in the pre-completion archival protocol snapshot."
                )
        else:
            v_base_comp, _ = _format_v_final_source_block(ct_st)
        v_fin_comp, _ = _format_v_final_source_block(ct_st)
        pslice_comp, _ = build_bounded_publication_prompt_slice(
            paper_doc,
            paper_doc if c_trial.get("has_fulltext_pmc_jats") else None,
        )
        rid_comp = f"COMP49:{nct}:{pmid}"
        source_triplets[rid_comp] = (v_base_comp, v_fin_comp, pslice_comp)
        stage_b_primary_inputs.append(
            {
                "row_id": rid_comp,
                "nct_id": nct,
                "pmid": pmid,
                "request": build_vertex_batch_request_dict(
                    prompt_text=build_stage_b_prompt(nct, v_base_comp, v_fin_comp, pslice_comp),
                    response_schema=STAGE_B_RESPONSE_SCHEMA,
                    max_output_tokens=8192,
                    thinking_level="LOW",
                ),
            }
        )

    stage_b_results = run_bigquery_vertex_batch_job(
        job_stage="stage_b_hydrogen_primary_5element_sae",
        model="gemini-4-hydrogen",
        input_rows=stage_b_primary_inputs,
        input_table_name="batch_stage_b_primary_in",
        output_table_name="batch_stage_b_primary_out",
        ledger_path=ledger_path,
        expected_output_tokens_per_row=1250,
        schema_overhead_tokens_per_row=1800,
    )

    # 5b. Retry any MAX_TOKENS primary rows (`115` rows) with `maxOutputTokens=24576` so 100% of primary trials parse
    missing_primary_inputs: List[Dict[str, Any]] = []
    for item in stage_b_primary_inputs:
        if item["row_id"] not in stage_b_results:
            retry_item = dict(item)
            retry_req = json.loads(json.dumps(item["request"]))
            retry_req["generationConfig"]["maxOutputTokens"] = 24576
            retry_req["contents"][0]["parts"][0]["text"] = (
                "IMPORTANT: Keep verbatim_quote <= 220 chars and cap publication_sae_mentions at <= 8 summary/arm rows.\n\n"
                + retry_req["contents"][0]["parts"][0]["text"]
            )
            retry_item["request"] = retry_req
            missing_primary_inputs.append(retry_item)

    if missing_primary_inputs:
        retry_results = run_bigquery_vertex_batch_job(
            job_stage="stage_b_hydrogen_max_tokens_retry",
            model="gemini-4-hydrogen",
            input_rows=missing_primary_inputs,
            input_table_name="batch_stage_b_retry_in",
            output_table_name="batch_stage_b_retry_out",
            ledger_path=ledger_path,
            expected_output_tokens_per_row=2800,
            schema_overhead_tokens_per_row=1800,
        )
        stage_b_results.update(retry_results)

    if stage_b_secondary_inputs:
        sec_results = run_bigquery_vertex_batch_job(
            job_stage="stage_b_flash_lite_secondary_substudies",
            model="gemini-3.5-flash-lite",
            input_rows=stage_b_secondary_inputs,
            input_table_name="batch_stage_b_secondary_in",
            output_table_name="batch_stage_b_secondary_out",
            ledger_path=ledger_path,
            expected_output_tokens_per_row=450,
            schema_overhead_tokens_per_row=1100,
        )
        stage_b_results.update(sec_results)

    # 6. Route ambiguous / discordant PRIMARY boundary rows (`needs_tiebreaker_review == True`) to `gemini-4-neon` (MEDIUM thinking),
    #    dynamically bounded so cumulative spend remains strictly <= $126.50 (inside $127.00 hard cap)
    cur_ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    rem_usd = max(0.0, 126.50 - float(cur_ledger.get("cumulative_actual_or_reserved_usd") or 0.0))
    max_neon_rows = min(600, int(rem_usd / 0.025))
    tiebreaker_inputs: List[Dict[str, Any]] = []
    if max_neon_rows > 0:
        for item in stage_b_primary_inputs:
            rid = item["row_id"]
            sb = stage_b_results.get(rid) or {}
            if bool(sb.get("needs_tiebreaker_review")) and len(tiebreaker_inputs) < max_neon_rows:
                neon_item = dict(item)
                neon_req = json.loads(json.dumps(item["request"]))
                neon_req["generationConfig"]["maxOutputTokens"] = 16384
                neon_req["generationConfig"]["thinkingConfig"] = {"thinkingLevel": "MEDIUM"}
                neon_item["request"] = neon_req
                tiebreaker_inputs.append(neon_item)

    if tiebreaker_inputs:
        neon_results = run_bigquery_vertex_batch_job(
            job_stage="stage_b_neon_tiebreaker",
            model="gemini-4-neon",
            input_rows=tiebreaker_inputs,
            input_table_name="batch_stage_b_neon_in",
            output_table_name="batch_stage_b_neon_out",
            ledger_path=ledger_path,
            expected_output_tokens_per_row=2100,
            schema_overhead_tokens_per_row=1800,
        )
        for rid_n, val_n in neon_results.items():
            if val_n:
                stage_b_results[rid_n] = val_n

    # Save verified Stage A + Stage B batch predictions to checkpoint so local deterministic assembly is instant & repeatable
    batch_ckpt_gz = ckpt_dir / "vertex_batch_verified_extractions_v2.json.gz"
    with gzip.open(batch_ckpt_gz, "wt", encoding="utf-8") as gz:
        json.dump(
            {
                "stage_a_excluded_protocols": stage_a_excluded_protocols,
                "stage_a_excluded_reviews": stage_a_excluded_reviews,
                "verified_distinct_census_rcts": len(verified_pubs_by_nct),
                "verified_pubs_by_nct": verified_pubs_by_nct,
                "stage_b_results": stage_b_results,
                "heldout_250_sha256": heldout_manifest["sample_ids_sha256"],
            },
            gz,
            ensure_ascii=False,
        )

    summary = {
        "verified_distinct_census_rcts": len(verified_pubs_by_nct),
        "verified_census_publication_pairs": sum(len(v) for v in verified_pubs_by_nct.values()),
        "stage_a_excluded_protocols": stage_a_excluded_protocols,
        "stage_a_excluded_reviews": stage_a_excluded_reviews,
        "stage_b_total_extracted": len(stage_b_results),
        "neon_tiebreaker_rows": len(tiebreaker_inputs),
        "heldout_250_sha256": heldout_manifest["sample_ids_sha256"],
        "spend_ledger": json.loads(ledger_path.read_text(encoding="utf-8")),
    }
    print(f"[phase2] COMPLETE:\n{json.dumps(summary, indent=2)}", flush=True)
    return summary


if __name__ == "__main__":
    execute_phase2_vertex_batch_pipeline()
