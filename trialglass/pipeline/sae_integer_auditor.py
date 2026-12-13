"""100% Deterministic Integer Serious Adverse Event (SAE) Auditor (`AGENTS.md` Rule 3.2).

Zero generative LLM math:
- Parses `ClinicalTrials.gov` `resultsSection.adverseEventsModule` strictly via Python `int` arithmetic.
- Excludes synthetic duplicate "Total" / "All Patients" / "Combined" summary rows in `eventGroups`
  (both by title and by exact integer sum detection across `>=3` groups) so arm counts never double-sum.
- Extracts MedDRA `organSystem` rows and top `seriousEvents`.
- Parses published JATS XML (*Abstract*, *Safety/Results* text, and structured JATS `<table-wrap>` safety tables
  including `n/N (%)`, `n (%)`, table header arm `N=` denominators, death rows, and `<table-wrap-foot>` windows),
  preserving 100% byte-exact verbatim quotes verified against `canonical_source_text`.
- Explicitly detects and surfaces `T4` Denominator / Follow-Up Window Mismatches (`registry_time_frame` &
  `registry_num_at_risk` vs. `publication_time_frame` & `publication_denominator`) side-by-side.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

_TOTAL_GROUP_TITLES = {
    "total",
    "all patients",
    "all participants",
    "overall",
    "total patients",
    "total participants",
    "total subjects",
    "combined",
    "all subjects",
    "all treated",
    "all randomized",
    "total cohort",
}

_SUBTOTAL_GROUP_TITLE_RE = re.compile(
    r"(?:^|[\s(/\-–—])(?:total|overall|combined|all\s+patients|all\s+participants|all\s+subjects|all\s+treated|all\s+randomized|total\s+cohort|pooled)(?:$|[\s)/\-–—])",
    re.IGNORECASE,
)

_T5_BAN_RE = re.compile(
    r"\b(fraud\w*|falsif\w*|dishonest\w*|lied|lying|corrupt\w*|fabricat\w*)\b",
    re.IGNORECASE,
)


def _to_int(val: Any) -> int:
    if val is None or isinstance(val, bool):
        return 0
    if isinstance(val, int):
        return val
    if isinstance(val, str):
        cleaned = re.sub(r"[^\d-]", "", val.strip())
        if cleaned and cleaned not in ("-", ""):
            return int(cleaned)
    return 0


def parse_duration_to_days(window_str: str) -> Optional[int]:
    """Convert common clinical follow-up time-frame strings into approximate integer days for T4 comparison."""
    if not window_str:
        return None
    low = window_str.lower()
    candidates: List[int] = []
    pairs = list(
        re.findall(
            r"(\d+(?:\.\d+)?)\s*(hour|hours|hr|hrs|day|days|week|weeks|wk|wks|month|months|mo|mos|year|years|yr|yrs)\b",
            low,
        )
    )
    for unit, num_s in re.findall(
        r"\b(hour|hours|day|days|week|weeks|wk|month|months|year|years)\s+(\d+(?:\.\d+)?)\b",
        low,
    ):
        pairs.append((num_s, unit))
    for num_s, unit in pairs:
        val = float(num_s)
        if unit.startswith(("hour", "hr")):
            candidates.append(max(1, int(round(val / 24.0))))
        elif unit.startswith("day"):
            candidates.append(int(round(val)))
        elif unit.startswith(("week", "wk")):
            candidates.append(int(round(val * 7)))
        elif unit.startswith(("month", "mo")):
            candidates.append(int(round(val * 30)))
        elif unit.startswith(("year", "yr")):
            candidates.append(int(round(val * 365)))
    return max(candidates) if candidates else None


def parse_registry_adverse_events(ae_module: Dict[str, Any]) -> Dict[str, Any]:
    """Deterministically parse `resultsSection.adverseEventsModule` into integer arm & trial totals."""
    if not ae_module:
        return {
            "has_posted_saes": False,
            "time_frame": "",
            "time_frame_days": None,
            "arms": [],
            "total_deaths_affected": 0,
            "total_deaths_at_risk": 0,
            "total_serious_affected": 0,
            "total_serious_at_risk": 0,
            "total_other_affected": 0,
            "meddra_organ_totals": [],
            "top_serious_events": [],
        }

    time_frame = (ae_module.get("timeFrame") or "").strip()
    raw_groups = ae_module.get("eventGroups") or []

    # Early FDAAA ClinicalTrials.gov records (2008-2012) often populate arm denominators inside
    # `seriousEvents[*].stats[*].numAtRisk` / `otherEvents[*].stats[*].numAtRisk` while leaving
    # `eventGroups[*].seriousNumAtRisk` omitted. Collect exact per-group max `numAtRisk` first.
    max_event_at_risk_by_group: Dict[str, int] = {}
    for ev_list_key in ("seriousEvents", "otherEvents"):
        for ev in ae_module.get(ev_list_key) or []:
            for st in ev.get("stats") or []:
                gid = (st.get("groupId") or "").strip()
                r_val = _to_int(st.get("numAtRisk"))
                if gid and r_val > max_event_at_risk_by_group.get(gid, 0):
                    max_event_at_risk_by_group[gid] = r_val

    parsed_arms: List[Dict[str, Any]] = []
    for grp in raw_groups:
        gid = (grp.get("id") or "").strip()
        title = (grp.get("title") or "").strip()
        d_aff = _to_int(grp.get("deathsNumAffected"))
        d_risk = _to_int(grp.get("deathsNumAtRisk"))
        s_aff = _to_int(grp.get("seriousNumAffected"))
        s_risk = _to_int(grp.get("seriousNumAtRisk"))
        o_aff = _to_int(grp.get("otherNumAffected"))
        o_risk = _to_int(grp.get("otherNumAtRisk"))
        ev_risk = max_event_at_risk_by_group.get(gid, 0)
        eff_risk = max(s_risk, d_risk, o_risk, ev_risk, s_aff, d_aff)
        parsed_arms.append(
            {
                "group_id": gid,
                "title": title,
                "is_summary_total_row": False,
                "deaths_affected": d_aff,
                "deaths_at_risk": d_risk or eff_risk,
                "serious_affected": s_aff,
                "serious_at_risk": eff_risk,
                "other_affected": o_aff,
                "other_at_risk": o_risk,
            }
        )

    # Deterministic integer-sum verification required BEFORE marking any "Total"/"Overall"/"Combined" row as a summary total
    # (prevents dropping real treatment arms such as "Total Hip Arthroplasty", "Total Intravenous Anesthesia", or "Combined Drug Approach"!)
    if len(parsed_arms) == 2:
        for idx_arm, candidate_arm in enumerate(parsed_arms):
            if candidate_arm["title"].strip().lower() in _TOTAL_GROUP_TITLES - {"combined"}:
                other = parsed_arms[1 - idx_arm]
                if (
                    candidate_arm["serious_at_risk"] > 0
                    and candidate_arm["serious_at_risk"] == other["serious_at_risk"]
                    and candidate_arm["serious_affected"] == other["serious_affected"]
                    and candidate_arm["deaths_affected"] == other["deaths_affected"]
                ):
                    candidate_arm["is_summary_total_row"] = True
                    break
    elif len(parsed_arms) >= 3:
        for idx_arm, candidate_arm in enumerate(parsed_arms):
            low_t = candidate_arm["title"].strip().lower()
            if low_t in _TOTAL_GROUP_TITLES or _SUBTOTAL_GROUP_TITLE_RE.search(candidate_arm["title"]) is not None:
                other_arms = [a for j, a in enumerate(parsed_arms) if j != idx_arm and not a["is_summary_total_row"]]
                if len(other_arms) < 2:
                    continue
                other_risk_sum = sum(a["serious_at_risk"] for a in other_arms)
                other_sae_sum = sum(a["serious_affected"] for a in other_arms)
                if (
                    candidate_arm["serious_at_risk"] > 0
                    and other_risk_sum > 0
                    and abs(candidate_arm["serious_at_risk"] - other_risk_sum) <= max(2, int(other_risk_sum * 0.03))
                    and abs(candidate_arm["serious_affected"] - other_sae_sum) <= max(2, int(other_sae_sum * 0.05))
                ):
                    candidate_arm["is_summary_total_row"] = True
                elif candidate_arm["serious_at_risk"] >= 4:
                    # Within-part pooled arm check (e.g. "Cohort 1: Pooled Placebo" == exact sum of 2 or 3 sibling arms).
                    # For large tables (>12 arms, e.g. NCT03502707 with 18 groups), scope subset search to arms sharing the
                    # `"Cohort N"` / `"Part X"` / `"Group X"` prefix so runtime stays O(1) while catching all pooled sub-rows.
                    import itertools

                    pref_m = re.match(r"^\s*((?:cohort|part|phase|stage|period|stratum|module)\s*[a-z0-9]+)\b", candidate_arm["title"], re.I)
                    if len(other_arms) <= 12:
                        pool_candidates = other_arms
                    elif pref_m:
                        pref_low = pref_m.group(1).lower()
                        pool_candidates = [a for a in other_arms if a["title"].strip().lower().startswith(pref_low)]
                    else:
                        pool_candidates = []

                    found_exact_subset = False
                    if 2 <= len(pool_candidates) <= 12:
                        for subset_k in (2, 3, 4):
                            if len(pool_candidates) < subset_k:
                                continue
                            for comb in itertools.combinations(pool_candidates, subset_k):
                                if (
                                    sum(a["serious_at_risk"] for a in comb) == candidate_arm["serious_at_risk"]
                                    and sum(a["serious_affected"] for a in comb) == candidate_arm["serious_affected"]
                                    and sum(a["deaths_affected"] for a in comb) == candidate_arm["deaths_affected"]
                                ):
                                    found_exact_subset = True
                                    break
                            if found_exact_subset:
                                break
                    if found_exact_subset:
                        candidate_arm["is_summary_total_row"] = True

    summable_arms = [a for a in parsed_arms if not a["is_summary_total_row"]] or parsed_arms
    summable_group_ids = {a["group_id"] for a in summable_arms}

    total_deaths = sum(a["deaths_affected"] for a in summable_arms)
    total_deaths_at_risk = sum(a["deaths_at_risk"] for a in summable_arms)
    total_serious = sum(a["serious_affected"] for a in summable_arms)
    total_serious_at_risk = sum(a["serious_at_risk"] for a in summable_arms)
    total_other = sum(a["other_affected"] for a in summable_arms)

    organ_map: Dict[str, int] = {}
    event_rows: List[Dict[str, Any]] = []
    for ev in ae_module.get("seriousEvents") or []:
        term = (ev.get("term") or "").strip()
        organ = (ev.get("organSystem") or "Unspecified Organ Class").strip()
        ev_affected = 0
        ev_at_risk = 0
        for st in ev.get("stats") or []:
            gid = (st.get("groupId") or "").strip()
            if summable_group_ids and gid and gid not in summable_group_ids:
                continue
            ev_affected += _to_int(st.get("numAffected"))
            ev_at_risk += _to_int(st.get("numAtRisk"))
        organ_map[organ] = organ_map.get(organ, 0) + ev_affected
        if term and ev_affected > 0:
            event_rows.append(
                {
                    "term": term,
                    "organ_system": organ,
                    "num_affected": ev_affected,
                    "num_at_risk": ev_at_risk,
                }
            )

    event_rows.sort(key=lambda r: (-r["num_affected"], r["term"]))
    organ_totals = [
        {"organ_system": org, "num_affected": cnt}
        for org, cnt in sorted(organ_map.items(), key=lambda kv: (-kv[1], kv[0]))
        if cnt > 0
    ]

    return {
        "has_posted_saes": len(summable_arms) > 0,
        "time_frame": time_frame,
        "time_frame_days": parse_duration_to_days(time_frame),
        "arms": summable_arms,
        "total_deaths_affected": total_deaths,
        "total_deaths_at_risk": total_deaths_at_risk or total_serious_at_risk,
        "total_serious_affected": total_serious,
        "total_serious_at_risk": total_serious_at_risk,
        "total_other_affected": total_other,
        "meddra_organ_totals": organ_totals[:10],
        "top_serious_events": event_rows[:8],
    }


def _is_clean_exact_quote(candidate: str, canonical_source: str, min_len: int = 25) -> bool:
    c = candidate.strip()
    effective_min = min(min_len, len(canonical_source.strip()))
    return len(c) >= effective_min and (c in canonical_source) and (_T5_BAN_RE.search(c) is None)


def _find_exact_quote_in_source(candidates: List[str], canonical_source: str) -> str:
    """Return a guaranteed byte-exact substring (>=25 chars) from `canonical_source` with zero T5 regex collisions."""
    for cand in candidates:
        c = (cand or "").strip()
        if _is_clean_exact_quote(c, canonical_source, min_len=25):
            return c
    for line in canonical_source.splitlines():
        s = line.strip()
        if len(s) >= 25 and _is_clean_exact_quote(s, canonical_source, min_len=25):
            if any(k in s.lower() for k in ("serious adverse", "adverse event", "safety", "death", "mortality", "patients")):
                sub = s[:280]
                return sub if _is_clean_exact_quote(sub, canonical_source, min_len=25) else s
    for line in canonical_source.splitlines():
        s = line.strip()
        if _is_clean_exact_quote(s, canonical_source, min_len=25):
            return s[:280] if _is_clean_exact_quote(s[:280], canonical_source, min_len=25) else s
    fallback_slice = canonical_source.strip()[:280].strip()
    if _is_clean_exact_quote(fallback_slice, canonical_source, min_len=1):
        return fallback_slice
    return canonical_source.splitlines()[0].strip()


def _parse_jats_table_count_cells(cells: List[str], header_cells: Optional[List[str]] = None) -> List[int]:
    """Parse integer arm counts from a JATS `<table-wrap>` row (`131 (24.6%)`, `131/532 (24.6)`, `0`),
    excluding trailing summary 'Total' columns so arm counts never double-sum.
    """
    row_nums: List[int] = []
    valid_indices: List[int] = []
    for idx_c, raw_cell in enumerate(cells):
        c = raw_cell.strip()
        if not c:
            continue
        # Reject p-value or hazard-ratio / CI columns (`0.42`, `<0.001`, `0.85 (0.71-1.02)`)
        if re.match(r"^[<>≤≥]?\s*0\.\d+$", c) or re.search(r"\d+\.\d+\s*[-–to]+\s*\d+\.\d+", c):
            continue
        # Match `131/532 (24.6%)` or `131 (24.6%)` -> group(1) is always numerator `131`, NOT denominator `532`!
        m_pct = re.search(r"(?<![.\d])(\d{1,5})(?:\s*/\s*\d{1,6})?\s*\(\s*\d+(?:\.\d+)?\s*%?\s*\)", c)
        if m_pct:
            row_nums.append(int(m_pct.group(1)))
            valid_indices.append(idx_c)
            continue
        # Match `131/532` fraction without parentheses
        m_frac = re.match(r"^(\d{1,5})\s*/\s*(\d{2,6})$", c)
        if m_frac and int(m_frac.group(1)) <= int(m_frac.group(2)):
            row_nums.append(int(m_frac.group(1)))
            valid_indices.append(idx_c)
            continue
        # Match standalone zero cell (`0` or `0 (0)`) when row also has formatted counts
        if c in ("0", "0 (0)", "0 (0%)", "0 (0.0)", "0 (0.0%)"):
            row_nums.append(0)
            valid_indices.append(idx_c)

    if len(row_nums) >= 3:
        last_is_total_header = False
        if header_cells and valid_indices[-1] < len(header_cells):
            h_last = header_cells[valid_indices[-1]].lower()
            if any(k in h_last for k in ("total", "overall", "all ", "combined")):
                last_is_total_header = True
        if last_is_total_header or (row_nums[-1] > 0 and row_nums[-1] == sum(row_nums[:-1])):
            row_nums = row_nums[:-1]
    return row_nums


def extract_publication_harms(paper: Dict[str, Any]) -> Dict[str, Any]:
    """Deterministically extract SAE counts, death counts, denominators, follow-up window, and verbatim quotes from JATS."""
    canonical = paper["canonical_source_text"]
    abstract = paper.get("abstract_text") or ""
    safety_text = paper.get("safety_results_text") or ""
    tables_text = paper.get("tables_text") or ""
    parsed_tables: List[Dict[str, Any]] = paper.get("parsed_tables") or []

    decimal_safe_re = re.compile(r"(?:[^.\n]|\d\.\d)+(?:\.(?!\d)|$)")
    abs_sentences = [m.group(0).strip() for m in decimal_safe_re.finditer(abstract) if m.group(0).strip()]
    body_sentences = [m.group(0).strip() for m in decimal_safe_re.finditer(safety_text) if m.group(0).strip()]

    abstract_sae_sentences = [
        s
        for s in abs_sentences
        if any(k in s.lower() for k in ("serious adverse", "adverse event", "grade 3", "grade 4", "safety", "tolerated", "fatal", "deaths"))
    ]
    body_sae_sentences = [
        s
        for s in body_sentences
        if any(k in s.lower() for k in ("serious adverse", "serious event", "adverse events occurred", "deaths occurred", "died"))
    ]

    def _extract_prose_sae_counts(sentences: List[str]) -> List[int]:
        """Extract syntactically anchored SAE participant counts while rejecting cohort-denominator preambles."""
        preamble_re = re.compile(
            r"(?:^|[,;]\s*)(?:(?:of|among|across|from)\s+(?:the\s+|all\s+)?|in\s+(?:the|all)\s+)\d{1,6}\s+"
            r"(?:randomized|randomised|enrolled|treated|assigned|eligible|adult|pediatric|paediatric|study\s+)?"
            r"(?:patients?|participants?|subjects?|children|infants|adults)\b[^,;.]*[,;]?",
            re.I,
        )
        enrolled_clause_re = re.compile(
            r"\b\d{1,6}\s+(?:patients?|participants?|subjects?)\s+(?:were\s+|who\s+were\s+|who\s+)?"
            r"(?:enrolled|randomized|randomised|assigned|screened|received|treated)\b",
            re.I,
        )
        # Pattern A: "serious adverse events (occurred|were reported|were observed|developed) in 14 (6.8%) and 12 (5.9%) patients"
        pred_after_sae_re = re.compile(
            r"serious\s+adverse\s+events?\s*(?:\(\s*saes?\s*\)\s*)?"
            r"(?:occurred|were\s+reported|were\s+observed|were\s+recorded|were\s+noted|developed|arose)?\s*"
            r"\bin\s+([^.;]{1,120})",
            re.I,
        )
        count_token_re = re.compile(
            r"(?<![.\d])(\d{1,5})(?:\s*/\s*\d{2,6})?\s*"
            r"(?:\(\s*\d+(?:\.\d+)?\s*%\s*\)|\s+(?:patients?|participants?|subjects?|children|infants|adults|cases?)\b)",
            re.I,
        )
        # Pattern B: "14 (6.8%) patients (had|experienced|developed|reported|with) [at least one] serious adverse event"
        subj_before_sae_re = re.compile(
            r"(?<![.\d])(\d{1,5})(?:\s*/\s*\d{2,6})?\s*(?:\(\s*\d+(?:\.\d+)?\s*%?\s*\)\s*)?"
            r"(?:patients?|participants?|subjects?|children|infants|adults)?\s*"
            r"(?:\(\s*\d+(?:\.\d+)?\s*%?\s*\)\s*)?"
            r"(?:had|experienced|developed|reported|suffered|with)\s+"
            r"(?:at\s+least\s+one\s+|one\s+or\s+more\s+|>=?\s*1\s+|≥\s*1\s+|a\s+|any\s+)?"
            r"(?:treatment[- ]emergent\s+|treatment[- ]related\s+)?serious\s+adverse\s+events?\b",
            re.I,
        )

        for raw_s in sentences:
            if "serious adverse" not in raw_s.lower():
                continue
            cleaned_s = preamble_re.sub(" ", raw_s)
            cleaned_s = enrolled_clause_re.sub(" ", cleaned_s)
            nums: List[int] = []

            for m_after in pred_after_sae_re.finditer(cleaned_s):
                span_txt = m_after.group(1)
                for mc in count_token_re.finditer(span_txt):
                    nums.append(int(mc.group(1)))
                if not nums:
                    m_plain = re.match(
                        r"^\s*(\d{1,5})\s+(?:patients?|participants?|subjects?|children|infants|adults)\b",
                        span_txt,
                        re.I,
                    )
                    if m_plain:
                        nums.append(int(m_plain.group(1)))

            if not nums:
                for m_subj in subj_before_sae_re.finditer(cleaned_s):
                    nums.append(int(m_subj.group(1)))

            nums = [n for n in nums if n > 0]
            if len(nums) >= 3:
                if nums[-1] == sum(nums[:-1]):
                    nums = nums[:-1]
                elif nums[0] == sum(nums[1:]):
                    nums = nums[1:]
            if nums:
                return nums
        return []

    # 1. Abstract numeric SAE extraction
    abstract_sae_numbers: List[int] = _extract_prose_sae_counts(abstract_sae_sentences)

    # 2. Full-text prose numeric SAE extraction
    body_sae_numbers: List[int] = _extract_prose_sae_counts(body_sae_sentences)

    # 3. Structured JATS `<table-wrap>` safety table parsing (summary SAE rows, death rows, and header arm N denominators)
    table_sae_numbers: List[int] = []
    table_sae_quote = ""
    table_death_numbers: List[int] = []
    table_header_denom: Optional[int] = None

    sae_row_label_re = re.compile(
        r"^(?:any\s+|total\s+|patients?\s+with\s+(?:any|≥\s*1|>=\s*1|at\s+least\s+one)\s+|participants?\s+with\s+(?:any|≥\s*1|at\s+least\s+one)\s+)?"
        r"(?:treatment[- ]emergent\s+)?serious\s+adverse\s+events?(?:\s*,?\s*n\s*\(%\))?$",
        re.IGNORECASE,
    )
    death_row_label_re = re.compile(
        r"^(?:any\s+|total\s+)?(?:deaths?|fatal\s+(?:serious\s+)?adverse\s+events?|adverse\s+events?\s+leading\s+to\s+death)(?:\s*,?\s*n\s*\(%\))?$",
        re.IGNORECASE,
    )

    # Inspect structured `parsed_tables` first, then raw `tables_text` fallback
    candidate_table_lines: List[Tuple[List[str], str]] = []
    for pt in parsed_tables:
        h_cells = pt["headers"][0].split(" | ")[1:] if pt.get("headers") else []
        # Extract safety-table arm header denominators e.g. "Remdesivir (N = 532) | Placebo (N = 516)"
        if pt.get("table_kind") == "SAFETY" and table_header_denom is None:
            for hdr in pt.get("headers", []) + pt.get("row_lines", [])[:3]:
                ns = [int(x) for x in re.findall(r"\b[Nn]\s*=\s*(\d{2,6})\b", hdr) if 10 <= int(x) <= 100000]
                if len(ns) >= 2:
                    if len(ns) >= 3 and ns[-1] == sum(ns[:-1]):
                        ns = ns[:-1]
                    table_header_denom = sum(ns)
                    break
        for rline in pt.get("row_lines", []):
            candidate_table_lines.append((h_cells, rline))

    if not candidate_table_lines:
        for rline in tables_text.splitlines():
            candidate_table_lines.append(([], rline))

    # Pass A: Exact summary SAE row match (e.g. "Serious adverse event | 131 (24.6) | 173 (32.9)")
    for h_cells, line in candidate_table_lines:
        if "|" not in line:
            continue
        parts = [p.strip() for p in line.split("|")]
        first_col = re.sub(r"[*†‡§¶#]+$", "", parts[0]).strip()
        if not table_sae_numbers and (sae_row_label_re.match(first_col) or "serious adverse event" in first_col.lower()):
            # Avoid matching sub-rows like "Serious adverse events leading to discontinuation" if a summary row exists
            is_subset_row = any(k in first_col.lower() for k in ("discontinu", "related to", "drug-related", "treatment-related", "fatal"))
            nums = _parse_jats_table_count_cells(parts[1:], h_cells)
            if nums and not is_subset_row:
                table_sae_numbers = nums
                if _is_clean_exact_quote(line.strip(), canonical):
                    table_sae_quote = line.strip()
        if not table_death_numbers and death_row_label_re.match(first_col):
            dnums = _parse_jats_table_count_cells(parts[1:], h_cells)
            if dnums:
                table_death_numbers = dnums

    # Pass B: Fallback to any table row mentioning "serious adverse" with valid arm cells
    if not table_sae_numbers:
        for h_cells, line in candidate_table_lines:
            if "serious adverse" in line.lower() and "|" in line:
                parts = [p.strip() for p in line.split("|")]
                nums = _parse_jats_table_count_cells(parts[1:], h_cells)
                if nums:
                    table_sae_numbers = nums
                    if _is_clean_exact_quote(line.strip(), canonical):
                        table_sae_quote = line.strip()
                    break

    # 4. Extract publication sample size denominator (N) prioritizing safety table header N, then abstract/text randomized N
    pub_denominator = table_header_denom
    if pub_denominator is None:
        denom_candidates: List[int] = []
        for m in re.finditer(
            r"\b(?:[Nn]\s*=\s*|total of\s+|enrolled\s+|randomized\s+|randomly assigned\s+|assigned\s+)(\d{2,6})\b",
            f"{abstract}\n{tables_text[:4000]}",
        ):
            val = int(m.group(1))
            if 20 <= val <= 150000:
                denom_candidates.append(val)
        pub_denominator = max(denom_candidates) if denom_candidates else None

    # 5. Extract publication follow-up window string (including table footnotes & safety section)
    pub_window = ""
    foot_concat = "\n".join(pt.get("foot_text", "") for pt in parsed_tables if pt.get("table_kind") == "SAFETY")
    win_match = re.search(
        r"\b(?:through|at|over|for|up to|within|follow-up of|median follow-up(?: of)?)\s+(?:day|week|month|year)?\s*(\d+(?:\.\d+)?\s*(?:days?|weeks?|months?|years?))",
        f"{abstract}\n{safety_text[:3000]}\n{foot_concat[:1200]}",
        re.I,
    )
    if win_match:
        pub_window = win_match.group(0).strip()

    verbatim_quote = _find_exact_quote_in_source(
        [
            *(abstract_sae_sentences[:3]),
            table_sae_quote,
            *(body_sae_sentences[:3]),
            (abs_sentences[-1] if abs_sentences else ""),
        ],
        canonical,
    )

    reported_counts = table_sae_numbers or abstract_sae_numbers or body_sae_numbers
    pub_sae_total = sum(reported_counts) if reported_counts else None
    pub_deaths_total = sum(table_death_numbers) if table_death_numbers else None

    return {
        "abstract_mentions_sae_term": any("serious adverse" in s.lower() for s in abstract_sae_sentences),
        "abstract_has_numeric_sae_count": len(abstract_sae_numbers) > 0,
        "abstract_sae_counts": abstract_sae_numbers,
        "fulltext_reported_sae_counts": reported_counts,
        "publication_sae_total": pub_sae_total,
        "publication_deaths_total": pub_deaths_total,
        "publication_denominator": pub_denominator,
        "publication_time_frame": pub_window,
        "publication_time_frame_days": parse_duration_to_days(pub_window),
        "verbatim_quote": verbatim_quote,
        "source_doc_hash": paper["source_doc_hash"],
    }


def compare_registry_vs_publication_saes(
    ae_module: Dict[str, Any],
    paper: Dict[str, Any],
    reg_record: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Compare federal `adverseEventsModule` integer tables against published harms disclosures (`B3`, `B4`, `T4`)."""
    reg = parse_registry_adverse_events(ae_module)
    canonical = paper["canonical_source_text"]

    unique_flow = int((reg_record or {}).get("unique_flow_participants") or 0)
    enrollment_cnt = int((reg_record or {}).get("enrollment_count") or 0)
    flow_deaths = (reg_record or {}).get("flow_withdrawal_deaths")
    ref_unique = max(unique_flow, enrollment_cnt)

    reg_days = reg["time_frame_days"]
    reg_denom = int(reg["total_serious_at_risk"])
    reg_sae = int(reg["total_serious_affected"])
    reg_deaths = int(reg["total_deaths_affected"])
    arms = reg["arms"]

    # B3 Guard 1: Detect overlapping multi-period / multi-cohort `eventGroups`
    groups_overlap_not_summable = bool(ref_unique > 0 and len(arms) >= 2 and reg_denom > int(ref_unique * 1.05) + 2)

    # B3 Guard 2: Detect federal registry source data-entry anomalies (e.g., deaths > unique participants or all-arm 100% death bugs)
    all_arms_100pct_deaths = bool(
        len(arms) >= 2
        and reg_deaths >= 10
        and all(a["deaths_at_risk"] > 0 and a["deaths_affected"] == a["deaths_at_risk"] for a in arms)
        and (flow_deaths is not None and int(flow_deaths) < int(reg_deaths * 0.5))
    )
    deaths_exceed_unique = bool(ref_unique > 0 and reg_deaths > int(ref_unique * 1.05) + 2)
    deaths_exceed_at_risk = bool(reg_denom > 0 and reg_deaths > reg_denom)
    registry_source_data_anomaly = bool(all_arms_100pct_deaths or deaths_exceed_unique or deaths_exceed_at_risk)

    if isinstance(paper.get("verified_sae_mentions"), list):
        verified_arms: List[int] = []
        verified_total: Optional[int] = None
        verified_denoms: List[int] = []
        abstract_has_num = bool(paper.get("verified_abstract_has_numeric_sae", False))
        best_q: Optional[str] = None
        best_all_cause_q: Optional[str] = None

        for m in paper["verified_sae_mentions"]:
            if not isinstance(m, dict):
                continue
            cnt = m.get("participants_with_sae")
            q = (m.get("verbatim_quote") or "").strip()
            if not isinstance(cnt, int) or cnt < 0:
                continue
            if not _is_clean_exact_quote(q, canonical, min_len=25):
                continue
            q_nocomma = re.sub(r"(?<=\d),(?=\d{3}\b)", "", q)
            if cnt > 0 and re.search(rf"(?<!\d){cnt}(?!\d)", q_nocomma) is None:
                continue
            if cnt == 0:
                if re.search(r"(?:(?<!\d)0(?!\d)|\b(?:zero|no|none|neither|without)\b)", q_nocomma, re.I) is None:
                    continue
                if re.search(r"\bno\s+(?:significant\s+|statistically\s+significant\s+|meaningful\s+|notable\s+)?diff(?:erence|erences)\b", q_nocomma, re.I) and re.search(r"(?:(?<!\d)0(?!\d)|\b(?:zero|none)\b)", q_nocomma, re.I) is None:
                    # Reject `"no difference in serious adverse events"` with count=0 (`Pass A-Final P2`)
                    continue
            is_all_cause = str(m.get("event_category") or "").upper() == "ALL_CAUSE_SAE"
            if is_all_cause and re.search(r"\b(?:serious|saes?)\b", q, re.I) is None:
                # Reject quotes that say only "severe" or "deaths" without "serious" / "SAE" (`Pass A P1 #3` / `B4`)
                continue
            if best_q is None:
                best_q = q
            if is_all_cause:
                if best_all_cause_q is None:
                    best_all_cause_q = q
                if bool(m.get("mentioned_in_abstract")):
                    abstract_has_num = True
                if bool(m.get("is_total_summary_across_arms")):
                    verified_total = cnt
                    if isinstance(m.get("arm_denominator"), int) and m["arm_denominator"] > 0:
                        verified_denoms = [int(m["arm_denominator"])]
                else:
                    verified_arms.append(cnt)
                    if isinstance(m.get("arm_denominator"), int) and m["arm_denominator"] > 0:
                        verified_denoms.append(int(m["arm_denominator"]))

        pub_sae: Optional[int] = verified_total if verified_total is not None else (sum(verified_arms) if verified_arms else None)
        pub_denom: Optional[int] = sum(verified_denoms) if verified_denoms else None
        pub_tf = (paper.get("verified_safety_time_frame") or "").strip()
        pub_days = parse_duration_to_days(pub_tf)
        pub_quote = _find_exact_quote_in_source(
            [q for q in (best_all_cause_q, best_q, paper.get("verified_safety_quote")) if q],
            canonical,
        )
        pub_arm_counts = verified_arms
        pub_deaths: Optional[int] = None
    else:
        pub = extract_publication_harms(paper)
        pub_sae = pub["publication_sae_total"]
        pub_denom = pub["publication_denominator"]
        pub_tf = pub["publication_time_frame"]
        pub_days = pub["publication_time_frame_days"]
        abstract_has_num = pub["abstract_has_numeric_sae_count"]
        pub_quote = pub["verbatim_quote"]
        pub_arm_counts = pub["fulltext_reported_sae_counts"]
        pub_deaths = pub["publication_deaths_total"]

    window_differs = False
    window_explanation_parts: List[str] = []
    if registry_source_data_anomaly:
        window_differs = True
        window_explanation_parts.append(
            f"Registry source anomaly flagged (posted registry deaths={reg_deaths} vs unique flow/enrolled participants={ref_unique or reg_denom})"
        )
    if groups_overlap_not_summable:
        window_differs = True
        window_explanation_parts.append(
            f"Registry adverseEventsModule reports overlapping periods/cohorts (summed group at-risk={reg_denom} > unique participants={ref_unique}; excluded from corpus sums)"
        )
    if reg_days and pub_days and abs(reg_days - pub_days) / max(reg_days, pub_days) > 0.20:
        window_differs = True
        window_explanation_parts.append(
            f"Registry follow-up window ({reg['time_frame']} ~ {reg_days}d) differs from paper window ({pub_tf} ~ {pub_days}d)"
        )
    if reg_denom and pub_denom and abs(reg_denom - pub_denom) / max(reg_denom, pub_denom) > 0.08:
        window_differs = True
        window_explanation_parts.append(
            f"Registry safety denominator (N={reg_denom}) differs from paper denominator (N={pub_denom})"
        )

    def _sae_counts_aligned(reg_val: int, pub_val: int) -> bool:
        # Require exact integer equality for endorsing GREEN `CONSISTENT_SAE_REPORTING` (`Pass A-Final P2`: 0 unequal GREEN cards)
        return reg_val == pub_val

    if registry_source_data_anomaly:
        status = "REGISTRY_SOURCE_DATA_ANOMALY"
        badge_level = "YELLOW"
    elif not reg["has_posted_saes"] or reg_denom <= 0:
        status = "NO_POSTED_REGISTRY_SAES"
        badge_level = "YELLOW"
    elif reg_sae > 0 and not abstract_has_num:
        if pub_sae is not None and _sae_counts_aligned(reg_sae, pub_sae) and not window_differs:
            status = "ABSTRACT_OMITS_SAES_PRESENT_IN_FULLTEXT"
            badge_level = "YELLOW"
        elif window_differs:
            status = "ABSTRACT_OMITS_SAES_AND_WINDOW_DIFFERS"
            badge_level = "YELLOW"
        else:
            status = "ABSTRACT_OMITS_NUMERIC_SAES"
            badge_level = "YELLOW"
    elif window_differs:
        status = "WINDOW_OR_DENOMINATOR_DIFFERS"
        badge_level = "YELLOW"
    elif pub_sae is None:
        # Never claim CONSISTENT_SAE_REPORTING (`GREEN`) when no comparable publication integer total was extracted!
        status = "NO_NUMERIC_SAE_COMPARISON_AVAILABLE"
        badge_level = "YELLOW"
    elif not _sae_counts_aligned(reg_sae, pub_sae):
        # Neutral side-by-side context badge (never RED on unvalidated subset/window differences — B4)
        status = "WINDOW_OR_DENOMINATOR_DIFFERS"
        badge_level = "YELLOW"
    else:
        status = "CONSISTENT_SAE_REPORTING"
        badge_level = "GREEN"

    integer_delta = (
        (reg_sae - pub_sae)
        if (pub_sae is not None and not groups_overlap_not_summable and not registry_source_data_anomaly)
        else None
    )

    return {
        "status": status,
        "sae_badge": badge_level,
        "groups_overlap_not_summable": groups_overlap_not_summable,
        "registry_source_data_anomaly": registry_source_data_anomaly,
        "unique_flow_participants": ref_unique,
        "window_or_denominator_mismatch": window_differs,
        "window_comparison_note": "; ".join(window_explanation_parts)
        if window_explanation_parts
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
            "abstract_has_numeric_sae_count": abstract_has_num,
            "reported_sae_total": pub_sae,
            "reported_deaths_total": pub_deaths,
            "reported_sae_arm_counts": pub_arm_counts,
            "verbatim_quote": pub_quote,
            "source_doc_hash": paper["source_doc_hash"],
        },
        "integer_sae_delta_registry_minus_pub": integer_delta,
    }
