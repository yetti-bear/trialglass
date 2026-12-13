"""Deterministic Hungarian Bipartite Co-Primary Outcome Matcher & 95% Wilson Score / Clopper-Pearson CIs (`B2`, `M8`).

Zero external `scipy` dependency (100% pure Python stdlib so clean-clone offline reproduction works everywhere):
1. `solve_maximal_bipartite_matching(sim_matrix, min_score)`: Exact $O(n^3)$ Kuhn-Munkres (Hungarian) maximal bipartite
   assignment, mathematically guaranteeing 100% permutation invariance when co-primary outcomes appear in
   any order in the registry or publication (`B2`).
2. `wilson_95_ci(k, n)` and `clopper_pearson_95_ci(k, n)`: 95% Wilson score and exact Clopper-Pearson confidence intervals (`B2`).
3. `draw_locked_heldout_250_sample(...)`: Cryptographically seeded stratified out-of-sample census draw
   (`125` Full-Text PMC JATS + `125` PubMed Structured Abstracts, `0` overlap with COMPare `N = 49` dev set).
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any, Dict, List, Set, Tuple

HELDOUT_250_CRYPTO_SEED = "TRIALGLASS_V2_HELDOUT_250_STRATIFIED_SEED_20261213"

_STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "into", "over", "after",
    "before", "during", "through", "within", "between", "among", "patients",
    "participants", "subjects", "study", "trial", "group", "groups", "arm", "arms",
    "primary", "outcome", "outcomes", "endpoint", "endpoints", "measure", "measured",
    "assessed", "evaluated", "rate", "number", "percentage", "proportion", "total",
    "in", "of", "to", "at", "on", "by", "or", "as", "per", "change", "changes",
    "changed", "baseline", "mean", "median", "average", "averaged", "daily",
    "score", "scores", "value", "values", "level", "levels", "unit", "units",
}

_CLINICAL_SYNONYM_MAP = {
    "hba1c": "glycated_hemoglobin",
    "a1c": "glycated_hemoglobin",
    "hemoglobin": "hemoglobin",
    "haemoglobin": "hemoglobin",
    "os": "overall_survival",
    "pfs": "progression_free_survival",
    "dfs": "disease_free_survival",
    "efs": "event_free_survival",
    "rfs": "relapse_free_survival",
    "mace": "major_adverse_cardiovascular_events",
    "sbp": "systolic_blood_pressure",
    "dbp": "diastolic_blood_pressure",
    "bmi": "body_mass_index",
    "qol": "quality_of_life",
    "hrqol": "quality_of_life",
    "vas": "visual_analog_scale",
    "nrs": "numeric_rating_scale",
    "fev1": "forced_expiratory_volume",
    "fvc": "forced_vital_capacity",
    "egfr": "glomerular_filtration_rate",
    "lvef": "left_ventricular_ejection_fraction",
    "aki": "acute_kidney_injury",
    "lrti": "lower_respiratory_tract",
    "lrtis": "lower_respiratory_tract",
    "urti": "upper_respiratory_tract",
    "rti": "respiratory_tract",
    "rtis": "respiratory_tract",
    "nash": "hepatic_histologic_steatohepatitis",
    "nafld": "hepatic_histologic_steatohepatitis",
    "steatohepatitis": "hepatic_histologic_steatohepatitis",
    "sae": "serious_adverse_event",
    "saes": "serious_adverse_event",
    "ae": "adverse_event",
    "aes": "adverse_event",
    "death": "mortality",
    "deaths": "mortality",
    "died": "mortality",
    "survival": "mortality_survival",
    "mortality": "mortality_survival",
}


def normalize_clinical_tokens(text: str) -> Set[str]:
    low = (text or "").lower()
    low = re.sub(r"glycated\s+ha?emoglobin", "glycated_hemoglobin", low)
    low = re.sub(r"overall\s+survival", "overall_survival", low)
    low = re.sub(r"progression[- ]free\s+survival", "progression_free_survival", low)
    low = re.sub(r"disease[- ]free\s+survival", "disease_free_survival", low)
    low = re.sub(r"event[- ]free\s+survival", "event_free_survival", low)
    low = re.sub(r"systolic\s+blood\s+pressure", "systolic_blood_pressure", low)
    low = re.sub(r"lower\s+respiratory\s+tract", "lower_respiratory_tract", low)
    low = re.sub(r"hepatic|liver", "hepatic_liver", low)
    low = re.sub(r"histolog\w*", "hepatic_histologic_steatohepatitis histolog", low)
    low = re.sub(r"quality\s+of\s+life", "quality_of_life", low)
    raw_toks = re.findall(r"[a-z0-9_]{2,}", low)
    out: Set[str] = set()
    for t in raw_toks:
        if t in _STOPWORDS or t.isdigit():
            continue
        mapped = _CLINICAL_SYNONYM_MAP.get(t, t)
        for sub in mapped.split("_"):
            if not sub or sub in _STOPWORDS or sub.isdigit():
                continue
            norm_sub = sub
            if len(norm_sub) > 6 and norm_sub.endswith("tions"):
                norm_sub = norm_sub[:-1]
            elif len(norm_sub) > 5 and norm_sub.endswith("s") and not norm_sub.endswith("ss"):
                norm_sub = norm_sub[:-1]
            out.add(norm_sub)
            if len(norm_sub) >= 6:
                out.add(f"stem:{norm_sub[:5]}")
        out.add(mapped)
    return out


_WORD_NUM_MAP = {
    "one": 1.0,
    "two": 2.0,
    "three": 3.0,
    "four": 4.0,
    "five": 5.0,
    "six": 6.0,
    "seven": 7.0,
    "eight": 8.0,
    "nine": 9.0,
    "ten": 10.0,
    "twelve": 12.0,
    "eighteen": 18.0,
    "twenty-four": 24.0,
}

_UNIT_DAYS = {
    "h": 1.0 / 24.0,
    "hr": 1.0 / 24.0,
    "hrs": 1.0 / 24.0,
    "hour": 1.0 / 24.0,
    "hours": 1.0 / 24.0,
    "d": 1.0,
    "day": 1.0,
    "days": 1.0,
    "wk": 7.0,
    "wks": 7.0,
    "week": 7.0,
    "weeks": 7.0,
    "mo": 30.4375,
    "mos": 30.4375,
    "month": 30.4375,
    "months": 30.4375,
    "yr": 365.25,
    "yrs": 365.25,
    "year": 365.25,
    "years": 365.25,
}

_UNIT_TOKEN_PAT = r"(?:hours?|hrs?|h|days?|d|weeks?|wks?|wk|months?|mos?|mo|years?|yrs?|yr)"
_NUM_LIST_PAT = r"(?:\d+(?:\.\d+)?(?:\s*(?:,\s*(?:and\s+|or\s+|&\s*)?|&|[-–]|\band\b|\bor\b|\bto\b)\s*\d+(?:\.\d+)?)*)"


def _extract_nonzero_horizon_days(tp_raw: str, fallback_days: Any) -> List[float]:
    """Strip tolerances (`± 3`, `+/- 24`) and baseline anchors (`Baseline`, `Week 0`, `Day 0`, `pre-dose`),
    normalize mixed fractions (`13 1/2` -> `13.5`), and extract all explicit non-zero horizons in days.
    """
    s = (tp_raw or "").lower()
    # Normalize mixed fractions (`13 1/2 months` -> `13.5 months`, `1 1/2 years` -> `1.5 years`) before stripping
    s = re.sub(r"\b(\d+)\s+1/2\b", r"\1.5", s)
    s = re.sub(r"\b1/2(?=[-\s]+" + _UNIT_TOKEN_PAT + r"\b)", "0.5", s)
    # Strip `± N` / `+/- N` window tolerances first so `"30±3 days"` parses as `30 days`, never `3 days` (`Pass A-Final P1 #1`)
    s = re.sub(r"(?:±|\+/-|\+\s*/\s*-)\s*\d+(?:\.\d+)?", " ", s)
    s = re.sub(r"\b(?:from\s+|at\s+)?baseline\b", " ", s)
    s = re.sub(r"\bpre[- ]?dose\b", " ", s)
    s = re.sub(rf"\b(?:{_UNIT_TOKEN_PAT}|visits?)\s*0\b", " ", s)
    for w, n_val in _WORD_NUM_MAP.items():
        s = re.sub(rf"\b{re.escape(w)}(?=[-\s]+{_UNIT_TOKEN_PAT}\b)", str(int(n_val)), s)

    horizons: List[float] = []
    # Unit-led lists/ranges: e.g. `"Months 1, 3, 6 and 12"`, `"Month 3 & 6"`, `"weeks 30 and 52"`, `"weeks 5-6"`
    for m_led in re.finditer(rf"\b({_UNIT_TOKEN_PAT})\s+({_NUM_LIST_PAT})", s):
        mult = _UNIT_DAYS[m_led.group(1)]
        for num_s in re.findall(r"\d+(?:\.\d+)?", m_led.group(2)):
            v = float(num_s) * mult
            if v > 0:
                horizons.append(v)

    # Unit-trailing lists/ranges: e.g. `"1, 3, 6 and 12 months"`, `"12 and 24 weeks"`, `"12 h"`, `"30 days"`
    for m_trail in re.finditer(rf"\b({_NUM_LIST_PAT})\s*[-\s]*({_UNIT_TOKEN_PAT})\b", s):
        mult = _UNIT_DAYS[m_trail.group(2)]
        for num_s in re.findall(r"\d+(?:\.\d+)?", m_trail.group(1)):
            v = float(num_s) * mult
            if v > 0:
                horizons.append(v)

    if isinstance(fallback_days, (int, float)) and not isinstance(fallback_days, bool) and fallback_days > 0:
        horizons.append(float(fallback_days))
    return sorted({round(h, 3) for h in horizons if h > 0})


def _is_single_side_horizon_exempt(item: Dict[str, Any]) -> bool:
    dom = (item.get("domain") or "").strip().upper()
    met = (item.get("specific_metric") or "").strip().upper()
    meas_low = (item.get("specific_measurement") or "").lower()
    tp_low = (item.get("time_point") or "").lower()
    exempt_domains = {
        "ALL_CAUSE_MORTALITY_SURVIVAL",
        "DISEASE_PROGRESSION_RELAPSE_SURVIVAL",
        "COMPOSITE_MAJOR_CLINICAL_EVENTS",
        "SAFETY_TOLERABILITY_ADVERSE_EVENTS",
    }
    cum_prop_cues = (
        "up to ",
        "until ",
        "follow-up",
        "follow up",
        "study completion",
        "completion of study",
        "end of study",
        "consecutive evaluation",
        "apart",
    )
    return bool(
        met == "TIME_TO_EVENT_SURVIVAL"
        or "survival" in meas_low
        or "time to " in meas_low
        or dom in exempt_domains
        or (met == "EVENT_INCIDENCE_PROPORTION" and any(c in tp_low for c in cum_prop_cues))
    )


def is_horizon_veto_exempt(item_a: Dict[str, Any], item_b: Dict[str, Any]) -> bool:
    """Return True strictly when BOTH endpoint sides belong to event-driven survival, composite major clinical event,
    safety/adverse-event, or cumulative follow-up / response-confirmation event-incidence categories—or when either
    `EVENT_INCIDENCE_PROPORTION` side states an administrative study-completion ceiling (`100%` symmetric: `f(a, b) == f(b, a)`).
    """
    for it in (item_a, item_b):
        if (it.get("specific_metric") or "").strip().upper() == "EVENT_INCIDENCE_PROPORTION":
            tl = (it.get("time_point") or "").lower()
            if "study completion" in tl or "completion of study" in tl or "end of study" in tl:
                return True
    return _is_single_side_horizon_exempt(item_a) and _is_single_side_horizon_exempt(item_b)


def _has_antonym_analyte_conflict(meas_a: str, meas_b: str) -> bool:
    """Detect mutually distinct sibling analytes sharing a head noun (e.g. LDL vs HDL cholesterol, SBP vs DBP, OS vs PFS)."""
    la = f" {(meas_a or '').lower()} "
    lb = f" {(meas_b or '').lower()} "
    conflict_pairs = (
        (r"\bldl\b|\blow[- ]density\b", r"\bhdl\b|\bhigh[- ]density\b"),
        (r"\bsystolic\b|\bsbp\b", r"\bdiastolic\b|\bdbp\b"),
        (r"\boverall\s+survival\b|\bos\b", r"\b(?:progression|disease|event|relapse)[- ]free\s+survival\b|\b(?:pfs|dfs|efs|rfs)\b"),
    )
    for pat1, pat2 in conflict_pairs:
        a1, a2 = bool(re.search(pat1, la)), bool(re.search(pat2, la))
        b1, b2 = bool(re.search(pat1, lb)), bool(re.search(pat2, lb))
        if (a1 and not a2 and b2 and not b1) or (a2 and not a1 and b1 and not b2):
            return True
    return False


def compute_5element_pair_similarity(item_a: Dict[str, Any], item_b: Dict[str, Any]) -> float:
    """Compute symmetric clinical 5-element agreement score in `[0.0, 1.0]`."""
    dom_a = (item_a.get("domain") or "").strip().upper()
    dom_b = (item_b.get("domain") or "").strip().upper()

    # Related clinical survival/event domains receive partial credit when composite wording overlaps
    compatible_domain_pairs = {
        frozenset({"ALL_CAUSE_MORTALITY_SURVIVAL", "COMPOSITE_MAJOR_CLINICAL_EVENTS"}),
        frozenset({"DISEASE_PROGRESSION_RELAPSE_SURVIVAL", "COMPOSITE_MAJOR_CLINICAL_EVENTS"}),
        frozenset({"CLINICAL_RESPONSE_REMISSION_RECOVERY", "SYMPTOM_PAIN_FUNCTION_QOL_SCORE"}),
        frozenset({"PHYSIOLOGIC_VITAL_ORGAN_PARAMETER", "BIOMARKER_LAB_IMAGING_SURROGATE"}),
    }
    toks_a = normalize_clinical_tokens(item_a.get("specific_measurement") or "")
    toks_b = normalize_clinical_tokens(item_b.get("specific_measurement") or "")
    if toks_a and toks_b:
        inter = len(toks_a & toks_b)
        dice = (2.0 * inter) / (len(toks_a) + len(toks_b))
        containment = inter / min(len(toks_a), len(toks_b))
        meas_score = min(1.0, 0.6 * dice + 0.4 * containment)
    else:
        meas_score = 0.0

    if dom_a and dom_a == dom_b:
        dom_score = 1.0
    elif frozenset({dom_a, dom_b}) in compatible_domain_pairs or meas_score >= 0.45:
        dom_score = 0.70
    else:
        dom_score = 0.0

    days_a = item_a.get("normalized_time_days")
    days_b = item_b.get("normalized_time_days")
    tp_a = (item_a.get("time_point") or "").strip().lower()
    tp_b = (item_b.get("time_point") or "").strip().lower()
    num_a = isinstance(days_a, (int, float)) and not isinstance(days_a, bool) and days_a > 0
    num_b = isinstance(days_b, (int, float)) and not isinstance(days_b, bool) and days_b > 0
    horizons_a = _extract_nonzero_horizon_days(tp_a, days_a)
    horizons_b = _extract_nonzero_horizon_days(tp_b, days_b)
    # When an EVENT_INCIDENCE_PROPORTION time_point states an outer "up to"/"until" study window while its measurement
    # specifies a definitional landmark (e.g. SVR12 "at 12 weeks post treatment" | TP="Up to 28 weeks"), union both symmetrically
    if (item_a.get("specific_metric") or "").strip().upper() == "EVENT_INCIDENCE_PROPORTION" and ("up to " in tp_a or "until " in tp_a):
        meas_h_a = _extract_nonzero_horizon_days(item_a.get("specific_measurement") or "", None)
        if meas_h_a:
            horizons_a = sorted(set(horizons_a) | set(meas_h_a))
    if (item_b.get("specific_metric") or "").strip().upper() == "EVENT_INCIDENCE_PROPORTION" and ("up to " in tp_b or "until " in tp_b):
        meas_h_b = _extract_nonzero_horizon_days(item_b.get("specific_measurement") or "", None)
        if meas_h_b:
            horizons_b = sorted(set(horizons_b) | set(meas_h_b))
    norm_days_agree_30pct = bool(
        num_a and num_b and (abs(float(days_a) - float(days_b)) / max(float(days_a), float(days_b)) <= 0.30)
    )
    min_any_horizon_diff: float | None = (
        min(abs(ha - hb) / max(ha, hb) for ha in horizons_a for hb in horizons_b)
        if (horizons_a and horizons_b)
        else None
    )

    if num_a and num_b:
        rel_diff = abs(float(days_a) - float(days_b)) / max(float(days_a), float(days_b))
        effective_diff = min(rel_diff, min_any_horizon_diff) if min_any_horizon_diff is not None else rel_diff
        if effective_diff <= 0.15:
            time_score = 1.0
        elif effective_diff <= 0.30:
            time_score = 0.6
        else:
            time_score = 0.0
    elif min_any_horizon_diff is not None:
        if min_any_horizon_diff <= 0.15:
            time_score = 1.0
        elif min_any_horizon_diff <= 0.30:
            time_score = 0.6
        else:
            time_score = 0.0
    elif not tp_a or not tp_b or "unspecified" in tp_a or "unspecified" in tp_b or tp_a == tp_b:
        time_score = 0.85
    else:
        tp_toks_a = set(re.findall(r"[a-z0-9]+", tp_a))
        tp_toks_b = set(re.findall(r"[a-z0-9]+", tp_b))
        time_score = 1.0 if (tp_toks_a & tp_toks_b) else 0.3

    met_a = (item_a.get("specific_metric") or "").strip().upper()
    met_b = (item_b.get("specific_metric") or "").strip().upper()
    agg_a = (item_a.get("aggregation_method") or "").strip().upper()
    agg_b = (item_b.get("aggregation_method") or "").strip().upper()
    stat_score = (0.5 if met_a == met_b else 0.2) + (0.5 if agg_a == agg_b else 0.2)

    total = 0.35 * dom_score + 0.35 * meas_score + 0.20 * time_score + 0.10 * stat_score

    # Measurement floor & sibling-analyte conflict veto (e.g. HbA1c vs LDL-C, LDL vs HDL, SBP vs DBP, OS vs PFS)
    raw_meas_a = item_a.get("specific_measurement") or ""
    raw_meas_b = item_b.get("specific_measurement") or ""
    if meas_score < 0.14 or _has_antonym_analyte_conflict(raw_meas_a, raw_meas_b):
        total = min(total, 0.44)

    # Symmetric fixed-landmark >30% horizon veto (`Pass A-Final P1 #1 & #2`):
    # Never veto when `normalized_time_days` already agree within <=30% or when ANY parsed horizon on side A
    # falls within <=30% of ANY parsed horizon on side B (100% symmetric any-to-any).
    if (
        not is_horizon_veto_exempt(item_a, item_b)
        and not norm_days_agree_30pct
        and min_any_horizon_diff is not None
        and min_any_horizon_diff > 0.30
    ):
        total = min(total, 0.48)

    return round(min(1.0, max(0.0, total)), 6)


def solve_maximal_bipartite_matching(
    sim_matrix: List[List[float]],
    min_score: float = 0.0,
) -> Tuple[float, List[Tuple[int, int, float]]]:
    """Deterministic $O(n^3)$ Kuhn-Munkres (Hungarian) maximal-weight bipartite assignment.

    Cells strictly below `min_score` are zeroed prior to assignment so two sub-threshold cells never
    displace a valid `>= min_score` match. Tie-breaking is canonicalized onto an integer fixed-point
    scale (`10^6`) over padded square dimension `n = max(rows, cols)`.
    """
    m = len(sim_matrix)
    if m == 0:
        return 0.0, []
    k = len(sim_matrix[0]) if sim_matrix[0] else 0
    if k == 0:
        return 0.0, []

    n = max(m, k)
    scale = 1_000_000
    max_val = scale
    # Build 1-indexed cost matrix `cost[i][j] = max_val - round(sim * scale)`
    cost = [[max_val] * (n + 1) for _ in range(n + 1)]
    for i in range(m):
        for j in range(k):
            raw_cell = sim_matrix[i][j]
            eff_cell = raw_cell if raw_cell >= min_score else 0.0
            w = int(round(max(0.0, min(1.0, eff_cell)) * scale))
            cost[i + 1][j + 1] = max_val - w

    u = [0] * (n + 1)
    v = [0] * (n + 1)
    p = [0] * (n + 1)
    way = [0] * (n + 1)

    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = [10**15] * (n + 1)
        used = [False] * (n + 1)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta = 10**15
            j1 = 0
            for j in range(1, n + 1):
                if not used[j]:
                    cur = cost[i0][j] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j] = cur
                        way[j] = j0
                    if minv[j] < delta:
                        delta = minv[j]
                        j1 = j
            for j in range(n + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break

    pairs: List[Tuple[int, int, float]] = []
    total_sim = 0.0
    for j in range(1, k + 1):
        i = p[j]
        if 1 <= i <= m:
            raw_s = sim_matrix[i - 1][j - 1]
            s = raw_s if raw_s >= min_score else 0.0
            if min_score > 0.0 and s < min_score:
                continue
            pairs.append((i - 1, j - 1, s))
            total_sim += s
    pairs.sort(key=lambda t: (t[0], t[1]))
    return round(total_sim, 6), pairs


def match_coprimary_outcome_sets(
    baseline_outcomes: List[Dict[str, Any]],
    published_outcomes: List[Dict[str, Any]],
    match_threshold: float = 0.62,
) -> Dict[str, Any]:
    """Order-invariant comparison between pre-completion registered primary outcomes and published primary outcomes.

    Generalizable biostatistical normalization (0 hardcoded trials, 0 label access):
    1. Multi-arm contrast deduplication: ClinicalTrials.gov often repeats the same primary measure across `m` pairwise
       arm contrasts (e.g. Arm A vs Control, Arm B vs Control at identical time-point). Collapse baseline rows with
       identical domain and `compute_5element_pair_similarity >= 0.78` into one canonical primary endpoint concept.
    2. Co-registered safety table isolation: When >=1 non-safety efficacy primary is registered alongside a routine
       `SAFETY_TOLERABILITY_ADVERSE_EVENTS` primary safety row, evaluate primary-outcome switching on the efficacy
       primaries (while `sae_integer_auditor` audits the safety table deterministically).
    """
    if not baseline_outcomes or not published_outcomes:
        return {
            "all_baseline_matched": False,
            "partial_coprimary_omission": False,
            "added_undeclared_primary": len(published_outcomes) > 0,
            "unmatched_baseline_count": len(baseline_outcomes),
            "added_published_primary_count": len(published_outcomes),
            "mean_matched_similarity": 0.0,
            "matched_pairs": [],
        }

    # Canonicalize ordering on full deterministic JSON of each outcome so tie-breaks & dedup are 100% permutation-invariant!
    indexed_base_all = sorted(
        enumerate(baseline_outcomes),
        key=lambda iv: json.dumps(iv[1], sort_keys=True, ensure_ascii=False),
    )

    # Filter routine co-registered safety row ONLY when >=1 non-safety primary endpoint exists
    non_safety_base = [
        iv for iv in indexed_base_all if (iv[1].get("domain") or "").upper() != "SAFETY_TOLERABILITY_ADVERSE_EVENTS"
    ]
    active_base = non_safety_base if non_safety_base else indexed_base_all

    # Collapse multi-arm pairwise contrast duplicates of the exact same endpoint + timeframe (`similarity >= 0.78`)
    dedup_base: List[Tuple[int, Dict[str, Any]]] = []
    for orig_idx, b_obj in active_base:
        if any(
            (b_obj.get("domain") or "") == (prev_obj.get("domain") or "")
            and compute_5element_pair_similarity(b_obj, prev_obj) >= 0.78
            for _, prev_obj in dedup_base
        ):
            continue
        dedup_base.append((orig_idx, b_obj))

    indexed_pub = sorted(
        enumerate(published_outcomes),
        key=lambda jv: json.dumps(jv[1], sort_keys=True, ensure_ascii=False),
    )

    # Zero out sub-threshold cells prior to Hungarian solve so sub-threshold pairs never displace a valid >=threshold match
    sim_matrix = []
    for _, b_obj in dedup_base:
        row_vals = []
        for _, p_obj in indexed_pub:
            s_ij = compute_5element_pair_similarity(b_obj, p_obj)
            row_vals.append(s_ij if s_ij >= match_threshold else 0.0)
        sim_matrix.append(row_vals)
    _, raw_pairs = solve_maximal_bipartite_matching(sim_matrix)

    valid_matches = []
    matched_dedup_base: Set[int] = set()
    matched_pub_orig: Set[int] = set()
    for bi_sorted, pj_sorted, sim in raw_pairs:
        orig_b = dedup_base[bi_sorted][0]
        orig_p = indexed_pub[pj_sorted][0]
        if sim >= match_threshold:
            matched_dedup_base.add(bi_sorted)
            matched_pub_orig.add(orig_p)
            valid_matches.append({"baseline_idx": orig_b, "published_idx": orig_p, "similarity": sim})

    unmatched_base = len(dedup_base) - len(matched_dedup_base)
    unmatched_base_orig_indices = sorted(
        dedup_base[bi][0] for bi in range(len(dedup_base)) if bi not in matched_dedup_base
    )
    # Check whether every unmatched baseline outcome would have matched (>= match_threshold) on measurement/domain alone
    # if time_point / normalized_time_days agreed (`Pass A-Final P1 #1 Fix 4`)
    horizon_only_unmatched = False
    if unmatched_base > 0 and indexed_pub:
        all_unmatched_are_horizon_only = True
        for bi in range(len(dedup_base)):
            if bi in matched_dedup_base:
                continue
            b_obj = dedup_base[bi][1]
            found_meas_match = False
            for _, p_obj in indexed_pub:
                neutral_b = dict(b_obj, time_point="", normalized_time_days=None)
                neutral_p = dict(p_obj, time_point="", normalized_time_days=None)
                if compute_5element_pair_similarity(neutral_b, neutral_p) >= match_threshold:
                    found_meas_match = True
                    break
            if not found_meas_match:
                all_unmatched_are_horizon_only = False
                break
        horizon_only_unmatched = all_unmatched_are_horizon_only

    added_pub = max(0, len(indexed_pub) - len(matched_pub_orig))
    mean_sim = (
        round(sum(m["similarity"] for m in valid_matches) / len(valid_matches), 4)
        if valid_matches
        else 0.0
    )
    return {
        "all_baseline_matched": unmatched_base == 0 and len(dedup_base) > 0,
        "partial_coprimary_omission": len(matched_dedup_base) > 0 and unmatched_base > 0,
        "added_undeclared_primary": added_pub > 0,
        "unmatched_baseline_count": unmatched_base,
        "unmatched_baseline_indices": unmatched_base_orig_indices,
        "horizon_only_unmatched": horizon_only_unmatched,
        "added_published_primary_count": added_pub,
        "mean_matched_similarity": mean_sim,
        "matched_pairs": sorted(valid_matches, key=lambda x: x["baseline_idx"]),
    }


def wilson_95_ci(k: int, n: int, z: float = 1.959963984540054) -> Tuple[float, float]:
    """95% Wilson score confidence interval for binomial proportion `k / n`."""
    if n <= 0:
        return (0.0, 0.0)
    p = k / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)) / denom
    return (round(max(0.0, center - half), 6), round(min(1.0, center + half), 6))


def _betacf(a: float, b: float, x: float) -> float:
    max_it = 200
    eps = 3.0e-14
    fpmin = 1.0e-30
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, max_it + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def _regularized_incomplete_beta(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    front = math.exp(a * math.log(x) + b * math.log(1.0 - x) + lbeta)
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


def _beta_quantile(a: float, b: float, target_cdf: float) -> float:
    lo, hi = 0.0, 1.0
    for _ in range(64):
        mid = 0.5 * (lo + hi)
        if _regularized_incomplete_beta(a, b, mid) < target_cdf:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def clopper_pearson_95_ci(k: int, n: int, alpha: float = 0.05) -> Tuple[float, float]:
    """Exact 95% Clopper-Pearson confidence interval for binomial proportion `k / n`."""
    if n <= 0:
        return (0.0, 0.0)
    lo = 0.0 if k <= 0 else _beta_quantile(float(k), float(n - k + 1), alpha / 2.0)
    hi = 1.0 if k >= n else _beta_quantile(float(k + 1), float(n - k), 1.0 - alpha / 2.0)
    return (round(lo, 4), round(hi, 4))


def draw_locked_heldout_250_sample(
    primary_pairs: List[Dict[str, Any]],
    compare_dev_ncts: Set[str],
    compare_dev_pmids: Set[str],
) -> Dict[str, Any]:
    """Deterministically draw and SHA-256-lock `125` Full-Text JATS + `125` PubMed Abstract primary pairs."""
    jats_pool = []
    abs_pool = []
    for rec in primary_pairs:
        nct = rec["nct_id"]
        pmid = rec["pmid"]
        if nct in compare_dev_ncts or pmid in compare_dev_pmids:
            continue
        key_hash = hashlib.sha256(f"{HELDOUT_250_CRYPTO_SEED}:{nct}:{pmid}".encode("utf-8")).hexdigest()
        item = (key_hash, {"nct_id": nct, "pmid": pmid, "pmcid": rec.get("pmcid", ""), "text_tier": rec["resolved_text_tier"]})
        if rec["resolved_text_tier"] == "FULLTEXT_PMC_JATS_XML":
            jats_pool.append(item)
        else:
            abs_pool.append(item)

    jats_pool.sort(key=lambda t: t[0])
    abs_pool.sort(key=lambda t: t[0])
    if len(jats_pool) < 125 or len(abs_pool) < 125:
        raise RuntimeError(f"Insufficient pool for N=250 stratified draw: JATS={len(jats_pool)}, Abstract={len(abs_pool)}")

    selected = [x[1] for x in jats_pool[:125]] + [x[1] for x in abs_pool[:125]]
    canonical_ids = ",".join(f"{r['nct_id']}:{r['pmid']}" for r in selected)
    sample_sha256 = hashlib.sha256(canonical_ids.encode("utf-8")).hexdigest()
    return {
        "crypto_seed": HELDOUT_250_CRYPTO_SEED,
        "total_n": 250,
        "fulltext_pmc_jats_n": 125,
        "pubmed_structured_abstract_n": 125,
        "zero_compare49_dev_overlap_verified": True,
        "sample_ids_sha256": sample_sha256,
        "items": selected,
    }
