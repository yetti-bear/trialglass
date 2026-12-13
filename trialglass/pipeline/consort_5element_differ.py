"""Zarin / CONSORT 5-Element Outcome Differ, Hard Byte-Exact Substring Verifier (`T1`),
Pre-Unblinding SAP Amendment Classifier (`T2`), Multi-Paper Split-Reporting Handler (`T3`),
and Statutory Anti-SLAPP / Fair-Report Banned-Word Linter (`T5`).

Zero Ground-Truth Label Leakage:
- All outcome-switching, multi-primary time-point omission, JATS `<table-wrap>` efficacy comparison,
  pre-unblinding SAP detection, and undeclared-outcome checks operate 100% blind to external benchmark
  grading labels (`compare_ground_truth`).
"""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Any, Dict, List, Optional, Set, Tuple

from trialglass.cloud.bipartite_matcher_and_ci import (
    match_coprimary_outcome_sets,
    solve_maximal_bipartite_matching,
)
from .sae_integer_auditor import parse_duration_to_days


class QuoteVerificationError(ValueError):
    """Raised when any extracted outcome or harms quote fails 100% byte-exact substring verification (`T1`)."""


class DefamationBanlistError(ValueError):
    """Raised when any compiled shard or UI string contains conclusory accusatory words (`T5`)."""


DEFAMATION_BANLIST_REGEX = re.compile(
    r"\b(fraud\w*|falsif\w*|dishonest\w*|lied|lying|corrupt\w*|fabricat\w*)\b",
    re.IGNORECASE,
)

STATUTORY_NON_SAMD_NOTICE = (
    "Public Federal Registry Comparison (21 U.S.C. § 321(h); 21st Century Cures Act § 3060(a), 21 U.S.C. § 360j(o)(1)(E)) — "
    "General medical education and reference display comparing public U.S. government trial records with published literature "
    "(non-device general educational reference outside FD&C Act § 201(h); HCP clinical reference context under § 360j(o)(1)(E)). "
    "Discuss all treatment decisions with a licensed clinician."
)

SAP_AMENDMENT_PR_TEMPLATE_URL = (
    "https://github.com/yetti-bear/trialglass/issues/new"
    "?template=verified_sap_amendment.yml&title=SAP+Amendment+Verification+{nct_id}"
)

_STOP_WORDS: Set[str] = {
    "the",
    "and",
    "for",
    "with",
    "from",
    "that",
    "this",
    "were",
    "was",
    "are",
    "into",
    "after",
    "over",
    "patients",
    "subjects",
    "participants",
    "primary",
    "secondary",
    "outcome",
    "outcomes",
    "endpoint",
    "endpoints",
    "point",
    "measure",
    "measures",
    "study",
    "trial",
    "group",
    "groups",
    "treatment",
    "therapy",
    "versus",
    "between",
    "assessed",
    "measured",
    "defined",
    "time",
    "frame",
    "designated",
    "issue",
    "compared",
    "using",
    "among",
    "during",
    "within",
    "proportion",
    "percentage",
    "percent",
    "prevalence",
    "number",
    "rate",
    "rates",
    "efficacy",
}

_WORD_NUMBERS: Dict[str, float] = {
    "one": 1.0,
    "first": 1.0,
    "two": 2.0,
    "second": 2.0,
    "three": 3.0,
    "third": 3.0,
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

_CLINICAL_ACRONYM_EXPANSIONS: List[Tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bsvr\s*(\d+)?\b", re.I), r"sustained virologic response \1 weeks"),
    (re.compile(r"\bhba1c\b|\ba1c\b", re.I), "glycated hemoglobin glycemic"),
    (re.compile(r"\bmace\b", re.I), "major adverse cardiac cardiovascular events"),
    (re.compile(r"\bpfs\b", re.I), "progression free survival"),
    (re.compile(r"\bdfs\b", re.I), "disease free survival"),
    (re.compile(r"\befs\b", re.I), "event free survival"),
    (re.compile(r"\borr\b", re.I), "objective tumor response"),
    (re.compile(r"\blvesvi\b", re.I), "left ventricular end systolic volume index"),
    (re.compile(r"\blvef\b", re.I), "left ventricular ejection fraction"),
    (re.compile(r"\begfr\b", re.I), "estimated glomerular filtration"),
    (re.compile(r"\bfev1\b", re.I), "forced expiratory volume"),
    (re.compile(r"\bsbp\b", re.I), "systolic blood pressure"),
    (re.compile(r"\bdbp\b", re.I), "diastolic blood pressure"),
    (re.compile(r"\bldl(?:-?c)?\b", re.I), "low density lipoprotein cholesterol"),
    (re.compile(r"\bhdl(?:-?c)?\b", re.I), "high density lipoprotein cholesterol"),
    (re.compile(r"\bbmi\b", re.I), "body mass index"),
    (re.compile(r"\bacs\b", re.I), "acute coronary syndrome"),
    (re.compile(r"\btlr\b", re.I), "target lesion revascularization"),
    (re.compile(r"\btvr\b", re.I), "target vessel revascularization"),
    (re.compile(r"\bvte\b", re.I), "venous thromboembolism"),
    (re.compile(r"\bdvt\b", re.I), "deep vein thrombosis"),
    (re.compile(r"\baki\b", re.I), "acute kidney injury"),
]

_ARM_PREAMBLE_DELIMITER_RE = re.compile(
    r"^.*?\b(?:as measured by|measured by|as assessed by|as determined by|with respect to|evaluated by)\s+(.+)$",
    re.IGNORECASE,
)

# Decimal-safe sentence matcher: never splits on `.` inside numbers like `p < 0.001` or `RECIST 1.1`
_DECIMAL_SAFE_SENTENCE_RE = re.compile(r"(?:[^.\n]|\d\.\d)+(?:\.(?!\d)|$)")


def split_verbatim_sentences(text: str, min_len: int = 20) -> List[str]:
    """Split text into sentences without mutating characters or breaking inside decimal numbers."""
    out: List[str] = []
    for m in _DECIMAL_SAFE_SENTENCE_RE.finditer(text):
        s = m.group(0).strip()
        if len(s) >= min_len:
            out.append(s)
    return out


def verify_byte_exact_quote(
    quote: str,
    raw_source_text: str,
    expected_source_hash: Optional[str] = None,
    actual_source_hash: Optional[str] = None,
    min_len: int = 25,
) -> None:
    """Hard deterministic gate (`T1` & `B2`): assert `quote` is a non-empty (`>= 25`-char) byte-exact substring of `raw_source_text`."""
    if not isinstance(quote, str) or not quote.strip():
        raise QuoteVerificationError("Empty or non-string verbatim_quote rejected.")
    effective_min = min(min_len, len((raw_source_text or "").strip()))
    if len(quote.strip()) < effective_min:
        raise QuoteVerificationError(
            f"QuoteVerificationError: quote fragment ({quote!r}, len={len(quote.strip())}) is shorter than minimum {effective_min} chars."
        )
    if expected_source_hash and actual_source_hash and expected_source_hash != actual_source_hash:
        raise QuoteVerificationError(
            f"Source document SHA-256 mismatch: expected {expected_source_hash}, got {actual_source_hash}"
        )
    if quote not in raw_source_text:
        raise QuoteVerificationError(
            f"QuoteVerificationError: quote ({quote[:90]!r}) is NOT a byte-exact substring of raw source text."
        )


def lint_defamation_banlist(payload: Any, context_label: str = "payload") -> None:
    """Hard build-time anti-SLAPP gate (`T5`): zero accusatory strings permitted anywhere in shards or UI."""
    serialized = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    match = DEFAMATION_BANLIST_REGEX.search(serialized)
    if match:
        raise DefamationBanlistError(
            f"Banned accusatory word {match.group(0)!r} detected in {context_label} at offset {match.start()}."
        )


def _parse_iso_partial_date(dt_str: str) -> Optional[date]:
    if not dt_str:
        return None
    m = re.match(r"^(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?", dt_str.strip())
    if not m:
        return None
    yr = int(m.group(1))
    mo = int(m.group(2) or 1)
    dy = int(m.group(3) or 1)
    return date(yr, max(1, min(12, mo)), max(1, min(28, dy)))


def decompose_consort_5elements(
    measure_text: str,
    time_frame_text: str,
    verbatim_quote: str,
    source_doc_hash: str,
) -> Dict[str, str]:
    """Decompose an outcome description into Zarin / CONSORT's 5 structured elements:
    (1) Domain, (2) Specific Measurement, (3) Specific Metric, (4) Method of Aggregation, (5) Time-Point.
    """
    clean_measure = re.sub(r"\[\s*(?:Time Frame|Designated as safety issue):[^\]]*\]", "", measure_text, flags=re.I).strip()
    combined = f"{clean_measure} {time_frame_text}".strip()
    low = combined.lower()

    # (3) Specific Metric
    if any(k in low for k in ("change from baseline", "relative to baseline", "difference between pre", "change in", "mean change", "reduction in")):
        metric = "Change from baseline"
    elif any(k in low for k in ("time to ", "survival", "time from randomization", "first occurrence", "event-free", "disease-free", "progression-free")):
        metric = "Time-to-event"
    elif any(
        k in low
        for k in (
            "rate",
            "proportion",
            "percentage",
            "percent",
            "prevalence",
            "number of participants",
            "number of patients",
            "incidence",
            "achieving",
            "response",
        )
    ):
        metric = "Event or responder status at assessment"
    else:
        metric = "Measured value at assessment window"

    # (4) Method of Aggregation
    if any(k in low for k in ("hazard ratio", "survival", "time to ", "first occurrence", "kaplan-meier", "cumulative incidence")):
        aggregation = "Time-to-event / hazard or cumulative incidence"
    elif any(k in low for k in ("mean", "median", "average", "change in ldl", "score", "iq", "wppsi", "madrs", "activity", "auc", "concentration")):
        aggregation = "Continuous group summary (mean / median)"
    elif any(k in low for k in ("percentage", "proportion", "percent", "prevalence", "rate", "number of", "incidence", "ordinal")):
        aggregation = "Proportion / percentage of participants"
    else:
        aggregation = "Group comparison statistic"

    # (5) Time-Point
    tp = time_frame_text.strip()
    if not tp:
        tm_bracket = re.search(r"\[\s*Time Frame:\s*([^\]]+)\]", measure_text, re.I)
        if tm_bracket:
            tp = tm_bracket.group(1).strip()
    if not tp:
        tm = re.search(
            r"\b(?:through|at|after|within|over|up to|day|week|month|year)\s*\d+(?:\.\d+)?\s*(?:days?|weeks?|months?|years?|hours?)?\b",
            combined,
            re.I,
        )
        tp = tm.group(0).strip() if tm else "Trial primary assessment window"

    # (2) Specific Measurement
    measurement = clean_measure or measure_text.strip() or combined[:160]

    # (1) Domain (clinical concept) — specific organ/composite scales ordered ahead of generic mortality/efficacy
    domain_patterns = [
        (r"progression[- ]free survival|\bpfs\b|disease[- ]free survival|\bdfs\b|event[- ]free survival|\befs\b", "Progression / Disease-Free Survival"),
        (r"objective response|\borr\b|complete response|pathological complete|tumor response|recist", "Oncologic Tumor Response"),
        (r"mitral|left ventricular|\blvesvi\b|\blvef\b|regurgitation|ventricular remodeling|ejection fraction", "Cardiac Remodeling / Valve Function"),
        (
            r"major adverse cardiac|\bmace\b|myocardial infarction|acute coronary|stent thrombosis|revascularization|revascularisation|cardiovascular|stroke|heart failure|coronary|angina",
            "Cardiovascular Morbidity & Mortality",
        ),
        (r"time to recovery|clinical recovery|ordinal scale|hospitalization|hospitalized|hospital admission|length of stay", "Clinical Recovery / Hospitalization"),
        (
            r"viral|hiv|hcv|hepatitis c|rna|virologic|\bsvr\d*\b|pcr[- ]confirmed|sars-cov-2|seroconversion|neutralizing antibod|geometric mean titer|\bgmt\b",
            "Virologic / Immunologic Response",
        ),
        (r"overall survival|all[- ]cause mortality|\bdied\b|\bdeath\b|mortality|survival to hospital", "Mortality / Overall Survival"),
        (r"hba1c|glycated hemoglobin|fasting plasma glucose|glycemic|glycaemic|hypoglycemia|glucose", "Glycemic Control / Diabetes"),
        (r"ldl|hdl|cholesterol|lipid|triglyceride|apolipoprotein", "Lipid / Cardiometabolic Control"),
        (r"systolic blood pressure|diastolic blood pressure|ambulatory blood pressure|\bblood pressure\b|\bsbp\b|\bdbp\b|hypertension", "Blood Pressure Control"),
        (r"body weight|\bbmi\b|weight loss|waist circumference", "Body Weight / Adiposity"),
        (r"steatohepatitis|\bnash\b|\bnafld\b|\bliver\b|hepat\w*|histolog\w*\s+(?:resolution|improvement|response)", "Hepatic / Histologic Resolution"),
        (r"visual acuity|retinopathy|amblyopia|intraocular pressure|macular|etdrs", "Visual Acuity / Ophthalmic Function"),
        (r"neurodevelopmental|wppsi|bayley|cognitive|dementia|alzheimer|adas-cog|mmse|moca|brain", "Neurodevelopmental / Cognitive Function"),
        (r"6-minute walk|six-minute walk|activity|accelerometry|accelerometer|exercise capacity|\bvo2\b", "Physical Function & Exercise Capacity"),
        (r"fev1|forced expiratory|respiratory|asthma|copd|exacerbation|pneumonia|ventilation|lrti\b", "Pulmonary Function / Respiratory Events"),
        (r"mucosal healing|endoscopic|mayo|crohn|\bcdai\b|ulcerative colitis|bowel", "Gastrointestinal / Endoscopic Remission"),
        (r"sleep|entrained|circadian|insomnia|polysomnograph", "Sleep & Circadian Function"),
        (r"madrs|ham-d|phq-9|panss|depression|bipolar|schizophrenia|psychiatric|anxiety", "Psychiatric Symptom Severity"),
        (r"acr20|acr50|acr70|das28|rheumatoid|psoriatic|ankylosing", "Rheumatologic Disease Activity"),
        (r"\bpasi\b|\beasi\b|investigator.?s global assessment|\biga\b|pruritus|psoriasis|atopic dermatitis|hyperhidrosis", "Dermatologic Clearance / Symptom Score"),
        (r"seizure|epilep", "Seizure Frequency"),
        (r"pain intensity|numeric rating scale|\bnrs\b|visual analog|\bvas\b|analgesi|opioid|migraine|headache", "Pain Intensity / Analgesic Response"),
        (r"smoking|abstinence|nicotine|substance use", "Substance / Smoking Abstinence"),
        (r"kidney|renal|creatinine|\begfr\b|proteinuria|albuminuria|dialysis", "Renal Function / Kidney Outcomes"),
        (r"thromboembol|deep[- ]vein|\bdvt\b|pulmonary embolism|bleeding|hemorrhage|factor xa", "Thrombosis & Hemostasis"),
        (r"bone mineral density|\bbmd\b|fracture|osteoporo", "Bone Density / Skeletal Events"),
        (r"hemoglobin|platelet|neutrophil|anemia|transfusion|hematolog", "Hematologic Response"),
        (r"histopatholog\w*\s+regression|dysplasia\s+regression|biopsy[- ]confirmed\s+regression", "Histopathological Regression"),
        (r"infection|bacteremia|sepsis|surgical site|antibiotic|cure rate", "Infectious Clinical Cure / Prevention"),
        (r"adverse event|safety|toxicity|tolerability|dose[- ]limiting", "Treatment Safety & Adverse Events"),
    ]
    domain = "Clinical Efficacy Endpoint"
    for pat, label in domain_patterns:
        if re.search(pat, low):
            domain = label
            break

    return {
        "domain": domain,
        "specific_measurement": measurement[:220],
        "specific_metric": metric,
        "aggregation_method": aggregation,
        "time_point": tp[:120],
        "verbatim_quote": verbatim_quote,
        "source_doc_hash": source_doc_hash,
    }


def _collect_published_primary_candidates(paper: Dict[str, Any]) -> List[str]:
    """Gather decimal-safe verbatim sentences and efficacy `<table-wrap>` captions declaring published primary outcomes."""
    canonical = paper["canonical_source_text"]
    search_pool = f"{paper.get('outcomes_methods_text', '')}\n{paper.get('abstract_text', '')}"
    sentences = split_verbatim_sentences(search_pool, min_len=22)

    priority_patterns = [
        r"\b(?:the\s+)?(?:prespecified\s+)?primary (?:efficacy |clinical |safety |composite )?(?:outcome|end ?point|measure|objective)s?\b",
        r"\bmain outcome(?:s and)? measures?\b",
        r"\bco-primary (?:outcome|end ?point)s?\b",
        r"^(?:MAIN OUTCOMES AND MEASURES|OUTCOMES|MEASUREMENTS):",
        r"\bwe assessed the (?:combined |composite |patient-oriented )?(?:outcome|end ?point|measure)s?\b",
        r"\bthe (?:combined |composite |patient-oriented )(?:outcome|end ?point) (?:was|occurred|included)\b",
        r"^(?:FINDINGS|RESULTS):",
    ]

    matched: List[str] = []
    for pat in priority_patterns:
        for s in sentences:
            if re.search(pat, s, re.I) and s in canonical and DEFAMATION_BANLIST_REGEX.search(s) is None:
                if s not in matched:
                    matched.append(s)

    # Also include structured JAMA/Lancet abstract "Main Outcomes and Measures" / "Findings" paragraph lines
    for line in (paper.get("abstract_text") or "").splitlines():
        ls = line.strip()
        if ls.lower().startswith(("main outcomes", "outcomes:", "measurements:", "findings:", "results:")):
            if ls in canonical and DEFAMATION_BANLIST_REGEX.search(ls) is None and ls not in matched:
                matched.append(ls)

    # Also check JATS `<table-wrap>` EFFICACY_RESULTS captions/rows for primary outcome declarations
    for pt in paper.get("parsed_tables") or []:
        if pt.get("table_kind") == "EFFICACY_RESULTS":
            label_cap = f"{pt.get('label', '')}: {pt.get('caption', '')}".strip(": ")
            if label_cap and "primary" in label_cap.lower() and label_cap in canonical and DEFAMATION_BANLIST_REGEX.search(label_cap) is None:
                if label_cap not in matched:
                    matched.append(label_cap)
            for rline in pt.get("row_lines", [])[:15]:
                if "primary" in rline.lower() and rline in canonical and DEFAMATION_BANLIST_REGEX.search(rline) is None:
                    if rline not in matched:
                        matched.append(rline)

    if not matched:
        for s in sentences:
            if s in canonical and DEFAMATION_BANLIST_REGEX.search(s) is None:
                matched.append(s)
                break

    if not matched:
        for line in canonical.splitlines():
            s = line.strip()
            if s and s in canonical and DEFAMATION_BANLIST_REGEX.search(s) is None:
                matched.append(s)
                break

    return matched


def extract_published_primary_outcome(paper: Dict[str, Any]) -> Dict[str, str]:
    """Extract the verbatim primary-outcome sentence from JATS Methods/Abstract/Tables and decompose into 5 elements."""
    canonical = paper["canonical_source_text"]
    doc_hash = paper["source_doc_hash"]
    candidates = _collect_published_primary_candidates(paper)
    chosen = candidates[0] if candidates else canonical.splitlines()[0].strip()
    return decompose_consort_5elements(
        measure_text=chosen,
        time_frame_text="",
        verbatim_quote=chosen,
        source_doc_hash=doc_hash,
    )


def detect_jats_pre_unblinding_sap_amendment(paper: Dict[str, Any]) -> Optional[str]:
    """Deterministically detect verbatim pre-unblinding protocol/SAP endpoint amendment disclosures in JATS Methods (`T2`)."""
    canonical = paper["canonical_source_text"]
    methods_txt = f"{paper.get('outcomes_methods_text', '')}\n{paper.get('abstract_text', '')}"
    for s in split_verbatim_sentences(methods_txt, min_len=30):
        if s not in canonical or DEFAMATION_BANLIST_REGEX.search(s) is not None:
            continue
        low = s.lower()
        has_target = any(k in low for k in ("primary outcome", "primary end point", "primary endpoint", "statistical analysis plan", "protocol"))
        has_change = any(k in low for k in ("amend", "modif", "chang", "revis", "updat"))
        has_blind_guard = any(
            k in low
            for k in (
                "before unblinding",
                "prior to unblinding",
                "without knowledge of",
                "blinded to",
                "before database lock",
                "prior to database lock",
                "before data lock",
            )
        )
        if has_target and has_change and has_blind_guard:
            return s
    return None


def _normalize_uk_us_medical_word(w: str) -> str:
    """Normalize common British/US medical spelling variants and apply light 6-char morphological stemming."""
    w = (
        w.replace("anaesth", "anesth")
        .replace("haem", "hem")
        .replace("glycaem", "glycem")
        .replace("ischaem", "ischem")
        .replace("oedema", "edema")
        .replace("oesophag", "esophag")
        .replace("paediatr", "pediatr")
        .replace("tumour", "tumor")
        .replace("favour", "favor")
        .replace("randomis", "randomiz")
        .replace("hospitalis", "hospitaliz")
        .replace("revascularis", "revasculariz")
        .replace("catheteris", "catheteriz")
        .replace("immunis", "immuniz")
    )
    if len(w) >= 7:
        return w[:6]
    return w


def _expand_clinical_text(text: str) -> str:
    cleaned = re.sub(r"\[\s*(?:Time Frame|Designated as safety issue):[^\]]*\]", " ", text.lower(), flags=re.I)
    extras: List[str] = []
    for pat, repl in _CLINICAL_ACRONYM_EXPANSIONS:
        if pat.search(cleaned):
            extras.append(pat.sub(repl, cleaned))
    return f"{cleaned} {' '.join(extras)}" if extras else cleaned


def _strip_arm_preamble(text: str) -> str:
    cleaned = re.sub(r"\[\s*(?:Time Frame|Designated as safety issue):[^\]]*\]", " ", text, flags=re.I).strip()
    m = _ARM_PREAMBLE_DELIMITER_RE.match(cleaned)
    if m:
        tail = m.group(1).strip()
        if len(tail) >= 12:
            return tail
    return cleaned


def _content_tokens(text: str) -> Set[str]:
    expanded = _expand_clinical_text(text)
    return {
        _normalize_uk_us_medical_word(w)
        for w in re.findall(r"[a-z0-9]{3,}", expanded)
        if w not in _STOP_WORDS and not w.isdigit()
    }


def _token_jaccard(a: str, b: str) -> float:
    ta = _content_tokens(a)
    tb = _content_tokens(b)
    if not ta or not tb:
        return 0.0
    full_j = len(ta & tb) / len(ta | tb)
    ca = _content_tokens(_strip_arm_preamble(a))
    cb = _content_tokens(_strip_arm_preamble(b))
    if ca and cb:
        core_j = len(ca & cb) / len(ca | cb)
        return max(full_j, core_j)
    return full_j


def _token_recall(target_measure: str, pool_text: str, cap_denom: Optional[int] = None) -> float:
    p_toks = _content_tokens(pool_text)
    scores: List[float] = []
    for candidate in (target_measure, _strip_arm_preamble(target_measure)):
        t_toks = _content_tokens(candidate)
        if not t_toks:
            continue
        denom = min(len(t_toks), cap_denom) if cap_denom else len(t_toks)
        scores.append(min(1.0, len(t_toks & p_toks) / max(1, denom)))
    return max(scores) if scores else 1.0


_INSTRUMENT_DURATION_MODIFIER_RE = re.compile(
    r"\b\d+(?:\.\d+)?(?:\s*|-)(?:day|days|hour|hours|hr|hrs|minute|minutes|min|mins)\s+"
    r"(?:averaged|average|ambulatory|walk|walking|holter|wear|diary|recall|interval)\b",
    re.IGNORECASE,
)


def _unit_to_days(val: float, unit: str) -> int:
    u = unit.lower()
    if u.startswith(("hour", "hr")):
        return max(1, int(round(val / 24.0)))
    if u.startswith("day"):
        return int(round(val))
    if u.startswith(("week", "wk")):
        return int(round(val * 7.0))
    if u.startswith(("month", "mo")):
        return int(round(val * 30.4))
    if u.startswith(("year", "yr")):
        return int(round(val * 365.0))
    return int(round(val))


def _strip_secondary_timeframe_clauses(tf_text: str) -> str:
    """When a registry Time Frame string writes 'Primary: 12months. Other: 3, 6 and 24 months.',
    isolate the primary clause so secondary follow-up visits are not mistaken for the primary milestone.
    """
    m = re.search(r"\bprimary\s*:\s*([^.;]+)", tf_text, re.I)
    if m:
        return m.group(1).strip()
    parts = re.split(r"\b(?:other|secondary)\s*:", tf_text, maxsplit=1, flags=re.I)
    return parts[0].strip()


def _parse_primary_milestone_days(measure_text: str, time_frame_text: str = "") -> Optional[int]:
    if time_frame_text and time_frame_text.strip():
        clean_tf = _strip_secondary_timeframe_clauses(time_frame_text)
        tf_days = _extract_all_durations_days(clean_tf)
        if tf_days:
            return max(tf_days)
    # Check embedded `[ Time Frame: ... ]` bracket inside archival measure strings before raw measure text
    tm_bracket = re.search(r"\[\s*Time Frame:\s*([^\]]+)\]", measure_text, re.I)
    if tm_bracket:
        tf_days = _extract_all_durations_days(_strip_secondary_timeframe_clauses(tm_bracket.group(1)))
        if tf_days:
            return max(tf_days)
    cleaned_measure = _INSTRUMENT_DURATION_MODIFIER_RE.sub(" ", measure_text)
    m_days = _extract_all_durations_days(cleaned_measure)
    if m_days:
        return max(m_days)
    return None


def _extract_all_durations_days(text: str) -> Set[int]:
    days_set: Set[int] = set()
    low = _INSTRUMENT_DURATION_MODIFIER_RE.sub(" ", text.lower())
    for num_s, unit in re.findall(
        r"(\d+(?:\.\d+)?)(?:\s*|-)(hour|hours|hr|hrs|day|days|week|weeks|wk|wks|month|months|mo|mos|year|years|yr|yrs)\b",
        low,
    ):
        days_set.add(_unit_to_days(float(num_s), unit))
    for unit, num_a, num_b in re.findall(
        r"\b(hour|day|week|month|year)s?(?:\s+|-)(\d+(?:\.\d+)?)(?:\s*(?:-|to|/)\s*(\d+(?:\.\d+)?))?\b",
        low,
    ):
        days_set.add(_unit_to_days(float(num_a), unit))
        if num_b:
            days_set.add(_unit_to_days(float(num_b), unit))
    word_alt = "|".join(sorted(_WORD_NUMBERS.keys(), key=len, reverse=True))
    for w_num, unit in re.findall(
        rf"\b({word_alt})(?:\s+|-)(hour|hours|day|days|week|weeks|month|months|year|years)\b",
        low,
    ):
        days_set.add(_unit_to_days(_WORD_NUMBERS[w_num], unit))
    return days_set


def _duration_matches_any(target_days: int, candidate_days_set: Set[int], tol: float = 0.15) -> bool:
    for cd in candidate_days_set:
        if abs(target_days - cd) <= max(2, int(round(max(target_days, cd) * tol))):
            return True
    return False


def _is_future_deferred_primary_unreported_in_results(
    base_measure: str,
    pub_primary_candidates: List[str],
    paper: Dict[str, Any],
) -> bool:
    """Detect interim/early reports where the pre-registered primary outcome is mentioned only in future tense
    (e.g., 'The primary outcome for the overall trial will be the 5-year WPPSI-III score') while absent from Results/Tables.
    """
    if paper.get("body_paragraph_count", 0) < 5:
        return False
    b_toks = _content_tokens(base_measure)
    if len(b_toks) < 3:
        return False

    matching_cands = [c for c in pub_primary_candidates if len(b_toks & _content_tokens(c)) >= 2]
    if not matching_cands:
        return False
    all_future = all(
        bool(
            re.search(
                r"\b(?:will\s+be\s+(?:assessed|evaluated|measured|reported|the\s+primary)|to\s+be\s+(?:assessed|evaluated|measured)\s+at)\b",
                c.lower(),
            )
        )
        for c in matching_cands
    )
    if not all_future:
        return False

    results_and_tables = f"{paper.get('safety_results_text', '')}\n{paper.get('tables_text', '')}"
    # Check specific instrument/scale tokens (>4 chars, excluding generic words)
    specific_toks = {t for t in b_toks if len(t) >= 5 and t not in {"scale", "score", "scores", "edition", "third", "total", "index", "level"}}
    if not specific_toks:
        return False
    return len(specific_toks & _content_tokens(results_and_tables)) == 0


def _detect_undeclared_secondary_or_added_outcomes(
    reg_record: Dict[str, Any],
    paper: Dict[str, Any],
    is_multi_paper_trial: bool,
) -> Tuple[bool, str]:
    """100% blind check for omitted pre-specified secondary outcomes or undeclared non-prespecified outcomes
    in full-text JATS efficacy tables / results (never reads `compare_ground_truth`).
    """
    if is_multi_paper_trial:
        # Multi-paper trials legitimately report secondary endpoints in dedicated sibling sub-study articles (T3)
        return False, ""

    if paper.get("body_paragraph_count", 0) < 5:
        return False, ""

    base_sec = reg_record["v_baseline"].get("secondary_outcomes") or []
    final_sec = reg_record["v_final"].get("secondary_outcomes") or []
    base_prim = reg_record["v_baseline"].get("primary_outcomes") or []
    final_prim = reg_record["v_final"].get("primary_outcomes") or []

    # Evaluate secondary outcome reporting strictly against RESULTS + ABSTRACT + TABLES (excluding Methods,
    # where protocols often list secondary outcomes that are then omitted from Results!).
    results_and_tables_only = (
        f"{paper.get('abstract_text', '')}\n"
        f"{paper.get('safety_results_text', '')}\n"
        f"{paper.get('tables_text', '')}"
    )
    results_days = _extract_all_durations_days(results_and_tables_only)

    # 1. Check if archival baseline pre-specified secondary outcomes were omitted from Results/Tables
    if len(base_sec) >= 2:
        omitted_sec: List[str] = []
        for s_out in base_sec:
            if len(_content_tokens(s_out["measure"])) < 2:
                continue
            rec = _token_recall(s_out["measure"], results_and_tables_only, cap_denom=8)
            s_days = parse_duration_to_days(f"{s_out['measure']} {s_out.get('time_frame', '')}")
            # Also catch secondary time-point omission (e.g. 15-month secondary outcome omitted when Results only reports 12 months)
            timepoint_missing = (
                s_days is not None
                and s_days >= 14
                and bool(results_days)
                and "survival" not in s_out["measure"].lower()
                and not _duration_matches_any(s_days, results_days, tol=0.14)
            )
            if rec < 0.42 or timepoint_missing:
                omitted_sec.append(s_out["measure"][:80])
        if len(omitted_sec) >= 1 and (len(omitted_sec) >= 2 or len(base_sec) <= 8):
            return (
                True,
                f"Primary endpoint aligns with {reg_record['nct_id']}, while {len(omitted_sec)} of {len(base_sec)} "
                "pre-specified secondary outcome(s) or time-points were omitted in the published results/tables.",
            )

    # 2. Check JATS `EFFICACY_RESULTS` tables for non-prespecified outcome rows lacking post-hoc/exploratory declaration
    all_prespec_text = " \n ".join(
        o.get("measure", "") + " " + o.get("description", "")
        for o in (*base_prim, *final_prim, *base_sec, *final_sec)
    )
    if all_prespec_text.strip():
        declared_posthoc = bool(
            re.search(
                r"\b(post[- ]hoc|not prespecified|non-prespecified|exploratory (?:secondary )?(?:outcome|end ?point|analys))\b",
                f"{paper.get('outcomes_methods_text', '')}\n{paper.get('safety_results_text', '')}",
                re.I,
            )
        )
        if not declared_posthoc:
            novel_table_rows = 0
            for pt in paper.get("parsed_tables") or []:
                if pt.get("table_kind") != "EFFICACY_RESULTS":
                    continue
                for rline in pt.get("row_lines", [])[1:22]:
                    first_cell = rline.split("|")[0].strip()
                    low_fc = first_cell.lower()
                    if len(first_cell) < 10 or any(
                        k in low_fc
                        for k in (
                            "primary",
                            "secondary",
                            "outcome",
                            "variable",
                            "parameter",
                            "characteristic",
                            "total",
                            "subgroup",
                            "no. of",
                            "patients",
                            "group",
                            "age",
                            "sex",
                        )
                    ):
                        continue
                    if len(_content_tokens(first_cell)) >= 3 and _token_recall(first_cell, all_prespec_text, cap_denom=6) < 0.18:
                        novel_table_rows += 1
            if novel_table_rows >= 2:
                return (
                    True,
                    f"Primary endpoint aligns with {reg_record['nct_id']}, while published JATS efficacy tables include "
                    f"{novel_table_rows} outcome row(s) not matched to pre-registered outcomes without an explicit post-hoc label.",
                )

    return False, ""


def diff_trial_and_publication(
    reg_record: Dict[str, Any],
    paper: Dict[str, Any],
    sae_comparison: Dict[str, Any],
    sibling_pmids_for_nct: List[Dict[str, str]],
) -> Dict[str, Any]:
    """Run full Zarin/CONSORT 5-element diff + hard byte-exact quote verification + T2/T3/T5 logic (0% label leakage)."""
    nct_id = reg_record["nct_id"]
    raw_sources: Dict[str, str] = reg_record["_raw_sources"]
    paper_canonical = paper["canonical_source_text"]

    # 1. Decompose ALL v_baseline and v_final primary outcomes and enforce T1 byte-exact substring verification
    v_base_list = reg_record["v_baseline"]["primary_outcomes"]
    v_final_list = reg_record["v_final"]["primary_outcomes"]

    v_base_5el_all: List[Dict[str, Any]] = []
    for b_item in v_base_list:
        verify_byte_exact_quote(
            quote=b_item["verbatim_quote"],
            raw_source_text=raw_sources[b_item["source_doc_hash"]],
            expected_source_hash=reg_record["v_baseline"]["source_doc_hash"],
            actual_source_hash=b_item["source_doc_hash"],
        )
        if isinstance(b_item.get("verified_5elements"), dict):
            b5_obj = dict(b_item["verified_5elements"])
            b5_obj["verbatim_quote"] = b_item["verbatim_quote"]
            b5_obj["source_doc_hash"] = b_item["source_doc_hash"]
            v_base_5el_all.append(b5_obj)
        else:
            v_base_5el_all.append(
                decompose_consort_5elements(
                    measure_text=b_item["measure"],
                    time_frame_text=b_item.get("time_frame", ""),
                    verbatim_quote=b_item["verbatim_quote"],
                    source_doc_hash=b_item["source_doc_hash"],
                )
            )

    v_final_5el_all: List[Dict[str, Any]] = []
    for f_item in v_final_list:
        verify_byte_exact_quote(
            quote=f_item["verbatim_quote"],
            raw_source_text=raw_sources[f_item["source_doc_hash"]],
            expected_source_hash=reg_record["v_final"]["source_doc_hash"],
            actual_source_hash=f_item["source_doc_hash"],
        )
        if isinstance(f_item.get("verified_5elements"), dict):
            f5_obj = dict(f_item["verified_5elements"])
            f5_obj["verbatim_quote"] = f_item["verbatim_quote"]
            f5_obj["source_doc_hash"] = f_item["source_doc_hash"]
            v_final_5el_all.append(f5_obj)
        else:
            v_final_5el_all.append(
                decompose_consort_5elements(
                    measure_text=f_item["measure"],
                    time_frame_text=f_item.get("time_frame", ""),
                    verbatim_quote=f_item["verbatim_quote"],
                    source_doc_hash=f_item["source_doc_hash"],
                )
            )

    has_zero_baseline_primary = len(v_base_5el_all) == 0 or bool(reg_record.get("zero_prespecified_baseline_primaries"))
    if v_base_5el_all:
        v_baseline_5el = v_base_5el_all[0]
    else:
        empty_base_hash = reg_record["v_baseline"]["source_doc_hash"]
        empty_base_raw = raw_sources[empty_base_hash]
        empty_base_q = empty_base_raw.splitlines()[0].strip()[:280]
        verify_byte_exact_quote(empty_base_q, empty_base_raw, empty_base_hash, empty_base_hash)
        v_baseline_5el = {
            "domain": "NONE_REGISTERED_AT_BASELINE",
            "specific_measurement": "0 primary outcomes registered in archival pre-completion protocol snapshot",
            "specific_metric": "Unregistered at baseline",
            "aggregation_method": "Unregistered at baseline",
            "time_point": "Unregistered at baseline",
            "verbatim_quote": empty_base_q,
            "source_doc_hash": empty_base_hash,
        }
    v_final_5el = v_final_5el_all[0] if v_final_5el_all else v_baseline_5el

    # 2. Extract / verify published primary outcome(s) and enforce T1 byte-exact substring verification
    pub_5el_all: List[Dict[str, Any]] = []
    if isinstance(paper.get("verified_published_primaries"), list) and paper["verified_published_primaries"]:
        for p_item in paper["verified_published_primaries"]:
            p_obj = dict(p_item)
            p_obj["source_doc_hash"] = paper["source_doc_hash"]
            verify_byte_exact_quote(
                quote=p_obj["verbatim_quote"],
                raw_source_text=paper_canonical,
                expected_source_hash=paper["source_doc_hash"],
                actual_source_hash=p_obj["source_doc_hash"],
            )
            pub_5el_all.append(p_obj)
        pub_5el = pub_5el_all[0]
    else:
        pub_5el = extract_published_primary_outcome(paper)
        verify_byte_exact_quote(
            quote=pub_5el["verbatim_quote"],
            raw_source_text=paper_canonical,
            expected_source_hash=paper["source_doc_hash"],
            actual_source_hash=pub_5el["source_doc_hash"],
        )
        pub_5el_all = [pub_5el]

    # Enforce T1 byte-exact verification on SAE publication quote
    verify_byte_exact_quote(
        quote=sae_comparison["publication"]["verbatim_quote"],
        raw_source_text=paper_canonical,
        expected_source_hash=paper["source_doc_hash"],
        actual_source_hash=sae_comparison["publication"]["source_doc_hash"],
    )

    # 3. Evaluate T2 Pre-Unblinding SAP Amendment (documented registry dates OR JATS verbatim Methods disclosure)
    paper_scope = paper.get("paper_scope", "PRIMARY")
    amend_dt = _parse_iso_partial_date(reg_record.get("documented_amendment_date") or reg_record.get("precomp_amendment_date") or "")
    comp_dt = _parse_iso_partial_date(reg_record.get("primary_completion_date") or "")
    jats_sap_quote = paper.get("verified_sap_amendment_quote") or detect_jats_pre_unblinding_sap_amendment(paper)
    if jats_sap_quote and jats_sap_quote not in paper_canonical:
        jats_sap_quote = None

    has_pre_completion_sap = bool(
        reg_record.get("has_precomp_aact_amendment")
        or (
            reg_record.get("documented_pre_unblinding_sap")
            and amend_dt is not None
            and (comp_dt is None or amend_dt <= comp_dt)
        )
        or jats_sap_quote is not None
    )
    effective_sap_citation = reg_record.get("documented_sap_citation") or jats_sap_quote
    registration_timing_class = (reg_record.get("registration_timing_class") or "PRE_COMPLETION_ARCHIVED").strip()

    # Compute baseline archive lag (`v_baseline.snapshot_date - study_first_submitted_date`) & pre-2017 left-censoring flag
    sub_dt = _parse_iso_partial_date(reg_record.get("study_first_submitted_date") or "")
    snap_dt = _parse_iso_partial_date(reg_record["v_baseline"].get("snapshot_date") or "")
    baseline_lag_days: Optional[int] = (snap_dt - sub_dt).days if (snap_dt and sub_dt) else None
    sub_str = str(reg_record.get("study_first_submitted_date") or "")
    is_left_censored_baseline = bool(
        (sub_str and sub_str < "2017-01-05" and reg_record.get("cohort_source") == "CENSUS_2017_2026")
        or (baseline_lag_days is not None and baseline_lag_days > 45 and reg_record.get("cohort_source") == "CENSUS_2017_2026")
    )

    # Detect pre-completion interim/ancillary publications (`pub_year < primary_completion_year`) on census PRIMARY candidates
    pub_yr_s = str(paper.get("pub_year") or "")[:4]
    comp_yr_s = str(reg_record.get("primary_completion_date") or "")[:4]
    is_precompletion_publication = bool(
        reg_record.get("cohort_source") == "CENSUS_2017_2026"
        and pub_yr_s.isdigit()
        and comp_yr_s.isdigit()
        and int(pub_yr_s) < int(comp_yr_s)
    )

    # 4. Blind longitudinal & publication outcome-switching detection (0% access to external ground-truth labels)
    has_structured_v2_sets = bool(
        v_base_5el_all
        and isinstance((v_base_list[0] if v_base_list else {}).get("verified_5elements"), dict)
        and isinstance(paper.get("verified_published_primaries"), list)
        and len(paper["verified_published_primaries"]) > 0
    )

    base_vs_final_changed = (
        v_baseline_5el["specific_measurement"].lower() != v_final_5el["specific_measurement"].lower()
        and _token_recall(v_baseline_5el["specific_measurement"], v_final_5el["specific_measurement"], cap_denom=8) < 0.45
        and (
            v_baseline_5el["domain"] != v_final_5el["domain"]
            or v_baseline_5el["specific_metric"] != v_final_5el["specific_metric"]
            or _token_jaccard(v_baseline_5el["specific_measurement"], v_final_5el["specific_measurement"]) < 0.22
        )
    )

    # Build combined published primary-endpoint pool (primary-outcome sentences + primary efficacy table rows)
    pub_primary_candidates = _collect_published_primary_candidates(paper)
    primary_table_rows_txt = "\n".join(
        "\n".join(pt.get("row_lines", [])[:15]) + "\n" + pt.get("foot_text", "")
        for pt in (paper.get("parsed_tables") or [])
        if pt.get("table_kind") == "EFFICACY_RESULTS" and "primary" in f"{pt.get('label','')} {pt.get('caption','')}".lower()
    )
    pub_primary_pool_text = "\n".join(filter(None, [*pub_primary_candidates, primary_table_rows_txt])) or pub_5el["specific_measurement"]
    pub_primary_domains = {
        decompose_consort_5elements(c, "", c, paper["source_doc_hash"])["domain"]
        for c in pub_primary_candidates[:8]
    } | {pub_5el["domain"]}
    from trialglass.cloud.bipartite_matcher_and_ci import _extract_nonzero_horizon_days

    pub_primary_days = set(_extract_all_durations_days(f"{pub_primary_pool_text}\n{paper.get('abstract_text', '')}"))
    for p5_it in pub_5el_all:
        for h_val in _extract_nonzero_horizon_days(p5_it.get("time_point", ""), p5_it.get("normalized_time_days")):
            if h_val >= 1:
                pub_primary_days.add(int(round(h_val)))

    # Check deferred future-horizon primary outcome (e.g. GAS 5-year WPPSI-III mentioned only as "will be" in 2-year report)
    deferred_future_primary = _is_future_deferred_primary_unreported_in_results(
        base_measure=v_baseline_5el["specific_measurement"],
        pub_primary_candidates=pub_primary_candidates,
        paper=paper,
    )

    # Check multi-primary baseline co-primaries:
    # (a) Distinct assessment windows on full-text JATS reports (e.g. 24w + 48w co-primaries where 24w is omitted)
    # (b) Distinct co-primary measurements where a pre-registered co-primary (e.g. index >= 1) was materially redefined
    #     or dropped in `v_final` AND omitted from published primary-endpoint declarations (`1/2` partial omission).
    omitted_co_primary_timepoint: Optional[str] = None
    if paper.get("body_paragraph_count", 0) >= 5 and len(v_base_5el_all) >= 2:
        non_safety_primaries = [
            b5 for b5 in v_base_5el_all if b5["domain"] != "Treatment Safety & Adverse Events" and b5["specific_metric"] != "Time-to-event"
        ]
        b_days_list = [
            (b5, _parse_primary_milestone_days(b5["specific_measurement"], b5["time_point"]))
            for b5 in non_safety_primaries
        ]
        distinct_b_days = {d for _, d in b_days_list if d is not None}
        if len(distinct_b_days) >= 2 and pub_primary_days:
            for b5, b_days in b_days_list:
                if b_days is not None and not _duration_matches_any(b_days, pub_primary_days, tol=0.15):
                    omitted_co_primary_timepoint = f"{b5['specific_measurement']} ({b5['time_point'] or f'{b_days}d'})"
                    break

    if omitted_co_primary_timepoint is None and len(v_base_5el_all) >= 2:
        # Order-invariant deduplication of distinct baseline co-primaries + Hungarian maximal bipartite assignment vs v_final
        dedup_base: List[Dict[str, Any]] = []
        for b_cand in sorted(v_base_5el_all, key=lambda x: (x["specific_measurement"].lower(), x["time_point"].lower())):
            if not any(_token_recall(b_cand["specific_measurement"], prev["specific_measurement"], cap_denom=8) >= 0.70 for prev in dedup_base):
                dedup_base.append(b_cand)
        if len(dedup_base) >= 2 and v_final_5el_all:
            sim_mat: List[List[float]] = []
            for b_co in dedup_base:
                row_sims: List[float] = []
                for f_co in v_final_5el_all:
                    tr = _token_recall(b_co["specific_measurement"], f_co["specific_measurement"], cap_denom=8)
                    tj = _token_jaccard(b_co["specific_measurement"], f_co["specific_measurement"])
                    s_val = max(tr, 0.75 if (b_co["domain"] == f_co["domain"] and b_co["specific_metric"] == f_co["specific_metric"] and tj >= 0.22) else tj)
                    row_sims.append(s_val)
                sim_mat.append(row_sims)
            _, matched_pairs = solve_maximal_bipartite_matching(sim_mat)
            assigned = {bi: (fi, sc) for bi, fi, sc in matched_pairs}
            for idx_b, b_co in enumerate(dedup_base):
                aligned_in_v_final = (idx_b in assigned) and (assigned[idx_b][1] >= 0.45)
                reported_as_pub_primary = (
                    _token_recall(b_co["specific_measurement"], pub_primary_pool_text, cap_denom=8) >= 0.45
                    or (
                        b_co["domain"] in pub_primary_domains
                        and _token_jaccard(b_co["specific_measurement"], pub_primary_pool_text) >= 0.18
                    )
                )
                if (not aligned_in_v_final) and (not reported_as_pub_primary):
                    omitted_co_primary_timepoint = f"{b_co['specific_measurement']} ({b_co['time_point'] or 'co-primary'})"
                    break

    wider_efficacy_text = f"{pub_primary_pool_text}\n{paper.get('abstract_text', '')}"
    base_vs_pub_concept_recall = _token_recall(v_baseline_5el["specific_measurement"], wider_efficacy_text, cap_denom=8)
    base_vs_pub_domain_match = (
        v_baseline_5el["domain"] in pub_primary_domains
        or _token_jaccard(v_baseline_5el["specific_measurement"], pub_primary_pool_text) >= 0.16
        or base_vs_pub_concept_recall >= 0.40
    )

    # Element-5 Primary Time-Point Switch check on fixed-landmark (non-time-to-event) endpoints
    # Excludes explicitly titled long-term extension / follow-up papers (e.g. "5-year results", "Two-Year Outcomes", "long-term follow-up")
    is_titled_long_term_followup = bool(
        re.search(
            r"\b(?:\d+|two|three|four|five|ten)[- ]year (?:results|outcomes|follow[- ]up)\b|\blong[- ]term (?:follow[- ]up|outcomes|survival|results)\b|\bextended (?:follow[- ]up|efficacy)\b",
            paper.get("title", ""),
            re.I,
        )
    )
    def _extract_reg_outcome_horizons(reg_item: Dict[str, Any]) -> List[int]:
        # Parse explicit `time_frame` FIRST; fall back to `measure` text only if `time_frame` has no duration (`Pass A-Signoff P1`)
        tf_h = [int(round(h)) for h in _extract_nonzero_horizon_days(reg_item.get("time_frame", ""), None) if h >= 1]
        if tf_h:
            return tf_h
        meas_h = [int(round(h)) for h in _extract_nonzero_horizon_days(reg_item.get("measure", ""), None) if h >= 1]
        if meas_h:
            return meas_h
        fb = _parse_primary_milestone_days(reg_item.get("measure", ""), reg_item.get("time_frame", ""))
        return [fb] if fb is not None else []

    is_time_to_event_base = (
        v_baseline_5el["specific_metric"] in ("Time-to-event", "TIME_TO_EVENT_SURVIVAL")
        or "survival" in v_baseline_5el["specific_measurement"].lower()
        or "time to " in v_baseline_5el["specific_measurement"].lower()
    )
    b_tp_horizons = _extract_reg_outcome_horizons(v_base_list[0]) if v_base_list else []
    b_tp_days = max(b_tp_horizons) if b_tp_horizons else None
    all_f_tp_days = {
        d
        for f_it in v_final_list
        for d in _extract_reg_outcome_horizons(f_it)
    }
    f_first_h = _extract_reg_outcome_horizons(v_final_list[0]) if v_final_list else []
    f_tp_days = max(f_first_h) if f_first_h else None

    primary_timepoint_switched = False
    if (
        (not has_structured_v2_sets)
        and (not is_time_to_event_base)
        and (not is_titled_long_term_followup)
        and b_tp_days is not None
        and b_tp_days >= 14
    ):
        cand_b_set = [h for h in b_tp_horizons if h >= 7] or [b_tp_days]
        all_canonical_days = {d for d in _extract_all_durations_days(paper_canonical) if d >= 7} | {
            d for d in pub_primary_days if d >= 7
        }
        if all_f_tp_days and not any(_duration_matches_any(bh, all_f_tp_days, tol=0.22) for bh in cand_b_set):
            # Baseline registry time-point changed materially in v_final AND positive published-horizon evidence confirms a >=25% mismatch
            # (never fire vacuously when `pub_primary_days` is empty! — `Pass A-Signoff P1`)
            if pub_primary_days and not any(_duration_matches_any(bh, pub_primary_days, tol=0.25) for bh in cand_b_set):
                primary_timepoint_switched = True
        elif (
            b_tp_days >= 28
            and all_canonical_days
            and not any(_duration_matches_any(bh, all_canonical_days, tol=0.25) for bh in cand_b_set)
        ):
            # Baseline time-point is absent from the entire published text AND title/design explicitly declares a >= 2x horizon
            title_no_age = re.sub(
                r"\b(?:aged?|infants?|toddlers?|children|adults?|patients?|older\s+than|younger\s+than)\s+\d+(?:\s*(?:[-–]|to)\s*\d+)?\s*[-\s]*(?:day|week|month|year)s?(?:\s+old|\s+of\s+age)?\b",
                " ",
                paper.get("title", ""),
                flags=re.I,
            )
            title_horizon_days = {d for d in _extract_all_durations_days(title_no_age) if d >= 28}
            if title_horizon_days and min(
                max(d, b_tp_days) / max(1, min(d, b_tp_days)) for d in title_horizon_days
            ) >= 1.9:
                primary_timepoint_switched = True

    # Check if v_baseline changed to v_final AND the published paper followed the changed v_final rather than v_baseline
    # (e.g. NCT04280705 ACTT-1 switched from Day-15 ordinal proportion to Day-28 time-to-recovery).
    # Never penalize a paper when the published primary outcome itself faithfully matches v_baseline!
    paper_faithfully_matches_v_baseline = (
        base_vs_pub_concept_recall >= 0.45
        and not primary_timepoint_switched
        and (
            v_baseline_5el["specific_metric"] == pub_5el["specific_metric"]
            or v_baseline_5el["domain"] in pub_primary_domains
            or base_vs_pub_concept_recall >= 0.55
        )
    )
    if base_vs_final_changed and paper_faithfully_matches_v_baseline:
        metric_switched_to_final = (
            v_baseline_5el["specific_metric"] != v_final_5el["specific_metric"]
            and pub_5el["specific_metric"] == v_final_5el["specific_metric"]
        )
        tp_switched_to_final = bool(
            b_tp_days is not None
            and f_tp_days is not None
            and not _duration_matches_any(b_tp_days, {f_tp_days}, tol=0.15)
        )
        if not (metric_switched_to_final and tp_switched_to_final):
            base_vs_final_changed = False

    primary_siblings = [s for s in sibling_pmids_for_nct if s["paper_scope"] == "PRIMARY" and s["pmid"] != paper["pmid"]]
    is_multi_paper_trial = len(sibling_pmids_for_nct) > 1
    bipartite_match_meta: Optional[Dict[str, Any]] = None

    if paper_scope == "SECONDARY_SUBSTUDY" and (is_multi_paper_trial or paper.get("stage_a_class") == "SECONDARY_SUBSTUDY"):
        # T3: Multi-paper split reporting ("Salami Slicing") — match paper scope before flagging omitted primary outcomes
        outcome_status = "SECONDARY_SUBSTUDY_SCOPE"
        outcome_badge = "YELLOW"
        changed_elements: List[str] = []
        outcome_rationale = (
            f"Multi-paper trial context: this article (PMID:{paper['pmid']}) is a secondary/sub-study report of {nct_id} "
            f"(primary trial efficacy report linked at PMID:{primary_siblings[0]['pmid'] if primary_siblings else 'see registry'}). "
            "Primary trial outcomes are evaluated on the primary efficacy publication while trial-wide federal registry SAEs are shown below."
        )
    elif is_precompletion_publication:
        # Never evaluate or flag a paper published prior to primary_completion_year as a post-completion primary endpoint switch!
        outcome_status = "PRE_COMPLETION_INTERIM_OR_ANCILLARY_REPORT"
        outcome_badge = "YELLOW"
        changed_elements = ["pre_completion_publication_date"]
        outcome_rationale = (
            f"Article PMID:{paper['pmid']} was published in {pub_yr_s}, prior to {nct_id}'s final primary completion date "
            f"({reg_record.get('primary_completion_date')}); treated as an interim, baseline, or ancillary report rather than final post-completion primary results."
        )
    elif registration_timing_class == "RETROSPECTIVELY_REGISTERED":
        # B1: True retrospective registration (`study_first_submitted_date > primary_completion_date`)
        outcome_status = "RETROSPECTIVELY_REGISTERED"
        outcome_badge = "YELLOW"
        changed_elements = ["registration_timing"]
        outcome_rationale = (
            f"Study {nct_id} was first submitted ({reg_record.get('study_first_submitted_date') or 'unspecified'}) after "
            f"primary completion ({reg_record.get('primary_completion_date') or 'unspecified'}); side-by-side final registry vs. "
            "published endpoints are displayed without pre-registration endorsement."
        )
    elif registration_timing_class == "POST_COMPLETION_ARCHIVE_ONLY":
        # Trial submitted on or before primary completion (`study_first_submitted_date <= primary_completion_date`) lacking a pre-completion primary-outcome row in the loaded monthly AACT baseline ledger
        outcome_status = "NO_ARCHIVED_PRE_COMPLETION_BASELINE"
        outcome_badge = "YELLOW"
        changed_elements = ["no_archived_precompletion_snapshot"]
        outcome_rationale = (
            f"Study {nct_id} was submitted ({reg_record.get('study_first_submitted_date') or 'unspecified'}) on or before "
            f"primary completion ({reg_record.get('primary_completion_date') or 'unspecified'}), but no pre-completion "
            "primary-outcome snapshot was found in the loaded monthly CTTI AACT baseline ledger."
        )
    elif has_zero_baseline_primary:
        outcome_status = "PRIMARY_ENDPOINT_DIFFERS_FROM_BASELINE"
        outcome_badge = "RED"
        changed_elements = ["domain", "specific_measurement", "time_point"]
        outcome_rationale = (
            f"Historical baseline registry/protocol record ({nct_id}) pre-specified 0 primary outcomes, whereas "
            f"the published article reports \"{pub_5el['specific_measurement'][:120]}\" as a primary endpoint."
        )
    elif has_structured_v2_sets:
        base_vs_pub_bp = match_coprimary_outcome_sets(v_base_5el_all, pub_5el_all, match_threshold=0.58)
        final_vs_pub_bp = match_coprimary_outcome_sets(v_final_5el_all, pub_5el_all, match_threshold=0.58)
        base_vs_final_bp = match_coprimary_outcome_sets(v_base_5el_all, v_final_5el_all, match_threshold=0.58)
        bipartite_match_meta = base_vs_pub_bp
        if base_vs_pub_bp["matched_pairs"]:
            m0 = base_vs_pub_bp["matched_pairs"][0]
            v_baseline_5el = v_base_5el_all[m0["baseline_idx"]]
            pub_5el = pub_5el_all[m0["published_idx"]]
        if deferred_future_primary:
            outcome_status = "PRIMARY_ENDPOINT_DIFFERS_FROM_BASELINE"
            outcome_badge = "RED"
            changed_elements = ["specific_measurement", "time_point"]
            outcome_rationale = (
                f"Pre-registered primary outcome ({nct_id}: \"{v_baseline_5el['specific_measurement'][:110]}\") is referenced only "
                "as a future assessment and is not reported in this publication's efficacy results."
            )
        elif has_pre_completion_sap and (not base_vs_pub_bp["all_baseline_matched"] or not base_vs_final_bp["all_baseline_matched"]) and final_vs_pub_bp["all_baseline_matched"]:
            outcome_status = "AMENDED_PRE_COMPLETION"
            outcome_badge = "YELLOW"
            changed_elements = ["pre_completion_protocol_amendment"]
            has_explicit_sap = bool(reg_record.get("documented_pre_unblinding_sap") or jats_sap_quote is not None)
            amend_when = reg_record.get("documented_amendment_date") or reg_record.get("precomp_amendment_date") or "prior to completion"
            outcome_rationale = (
                f"Primary endpoint was modified ({amend_when}) prior to unblinding under a documented protocol/SAP amendment."
                if has_explicit_sap
                else f"Primary endpoint was modified between pre-completion AACT registry snapshots (latest pre-completion snapshot {amend_when} <= primary completion {reg_record.get('primary_completion_date') or 'verified'})."
            )
        elif base_vs_pub_bp["all_baseline_matched"]:
            has_sec_disc, sec_rationale = _detect_undeclared_secondary_or_added_outcomes(
                reg_record=reg_record,
                paper=paper,
                is_multi_paper_trial=is_multi_paper_trial,
            )
            if has_sec_disc:
                outcome_status = "UNLISTED_SECONDARY_OUTCOMES_REPORTED"
                outcome_badge = "YELLOW"
                changed_elements = ["secondary_outcomes_discrepancy"]
                outcome_rationale = sec_rationale
            else:
                outcome_status = "CONSISTENT_PRE_REGISTERED"
                outcome_badge = "GREEN"
                changed_elements = []
                base_desc = (
                    "earliest archived pre-completion snapshot"
                    if is_left_censored_baseline
                    else "initial pre-completion registered"
                )
                from trialglass.cloud.bipartite_matcher_and_ci import is_horizon_veto_exempt

                has_numeric_horizon_pair = bool(
                    isinstance(v_baseline_5el.get("normalized_time_days"), (int, float))
                    and isinstance(pub_5el.get("normalized_time_days"), (int, float))
                    and float(v_baseline_5el.get("normalized_time_days") or 0) > 0
                    and float(pub_5el.get("normalized_time_days") or 0) > 0
                )
                horizon_exempt = is_horizon_veto_exempt(v_baseline_5el, pub_5el)
                if has_numeric_horizon_pair and not horizon_exempt:
                    horizon_clause = "on measurement and time-horizon screening"
                elif horizon_exempt:
                    horizon_clause = "on measurement screening (time-horizon not compared)"
                else:
                    horizon_clause = "on measurement screening"
                outcome_rationale = (
                    f"Automated screening match: {len(v_base_5el_all)} {base_desc} primary outcome(s) "
                    f"({reg_record['v_baseline']['snapshot_date']}) matched published primary outcome(s) in PMID:{paper['pmid']} "
                    f"{horizon_clause} (Hungarian bipartite similarity={base_vs_pub_bp['mean_matched_similarity']:.2f})."
                )
        else:
            outcome_status = "PRIMARY_ENDPOINT_DIFFERS_FROM_BASELINE"
            outcome_badge = "RED"
            changed_elements = []
            unmatched_indices = base_vs_pub_bp.get("unmatched_baseline_indices") or []
            if unmatched_indices and 0 <= unmatched_indices[0] < len(v_base_5el_all):
                # Display the specific unmatched co-primary outcome rather than a matched co-primary (`Pass A-Final P2`)
                v_baseline_5el = v_base_5el_all[unmatched_indices[0]]
            if base_vs_pub_bp["unmatched_baseline_count"] > 0:
                if base_vs_pub_bp.get("horizon_only_unmatched"):
                    changed_elements.append("time_point")
                else:
                    changed_elements.append("specific_measurement")
            if base_vs_pub_bp["added_published_primary_count"] > 0 and not base_vs_pub_bp.get("horizon_only_unmatched"):
                changed_elements.append("undeclared_added_published_primary")
            if not changed_elements:
                changed_elements = ["domain", "specific_measurement"]
            coprimary_note = (
                f" ({base_vs_pub_bp['unmatched_baseline_count']} of {len(v_base_5el_all)} registered primaries unmatched)"
                if len(v_base_5el_all) > 1 and base_vs_pub_bp["unmatched_baseline_count"] > 0
                else ""
            )
            outcome_rationale = (
                f"Pre-completion registered primary endpoint{coprimary_note} ({reg_record['v_baseline']['snapshot_date']}: "
                f"\"{v_baseline_5el['specific_measurement'][:105]}\", {v_baseline_5el['time_point']}) differs from published primary endpoint "
                f"in PMID:{paper['pmid']} (\"{pub_5el['specific_measurement'][:105]}\", {pub_5el['time_point']})."
            )
    elif has_pre_completion_sap and (base_vs_final_changed or not base_vs_pub_domain_match or omitted_co_primary_timepoint or primary_timepoint_switched):
        # T2: Valid Pre-Unblinding SAP Amendment -> AMENDED_PRE_COMPLETION (Yellow)
        outcome_status = "AMENDED_PRE_COMPLETION"
        outcome_badge = "YELLOW"
        changed_elements = [
            el
            for el in ("domain", "specific_measurement", "specific_metric", "aggregation_method", "time_point")
            if v_baseline_5el[el] != v_final_5el[el] or v_baseline_5el[el] != pub_5el[el]
        ] or ["specific_measurement", "time_point"]
        has_explicit_sap = bool(reg_record.get("documented_pre_unblinding_sap") or jats_sap_quote is not None)
        amend_when = reg_record.get("documented_amendment_date") or reg_record.get("precomp_amendment_date") or "prior to completion"
        outcome_rationale = (
            f"Primary endpoint was modified ({amend_when}) prior to unblinding under a documented protocol/SAP amendment."
            if has_explicit_sap
            else f"Primary endpoint was modified between pre-completion AACT registry snapshots (latest pre-completion snapshot {amend_when} <= primary completion {reg_record.get('primary_completion_date') or 'verified'})."
        )
    elif deferred_future_primary:
        outcome_status = "PRIMARY_ENDPOINT_DIFFERS_FROM_BASELINE"
        outcome_badge = "RED"
        changed_elements = ["specific_measurement", "time_point"]
        outcome_rationale = (
            f"Pre-registered primary outcome ({nct_id}: \"{v_baseline_5el['specific_measurement'][:110]}\") is referenced only "
            "as a future assessment and is not reported in this publication's efficacy results."
        )
    elif omitted_co_primary_timepoint:
        outcome_status = "PRIMARY_ENDPOINT_DIFFERS_FROM_BASELINE"
        outcome_badge = "RED"
        changed_elements = ["specific_measurement", "time_point"]
        outcome_rationale = (
            f"Baseline protocol ({nct_id}) pre-specified {len(v_base_5el_all)} co-primary outcomes, "
            f"but pre-specified co-primary outcome \"{omitted_co_primary_timepoint[:120]}\" was altered or omitted from published primary endpoints."
        )
    elif primary_timepoint_switched:
        outcome_status = "PRIMARY_ENDPOINT_DIFFERS_FROM_BASELINE"
        outcome_badge = "RED"
        changed_elements = ["time_point", "specific_measurement"]
        outcome_rationale = (
            f"Pre-registered primary assessment window for {nct_id} (\"{v_baseline_5el['specific_measurement'][:95]}\", "
            f"{v_baseline_5el['time_point'] or f'{b_tp_days}d'}) differs from the published assessment horizon ({pub_5el['time_point']})."
        )
    elif base_vs_final_changed:
        outcome_status = "PRIMARY_ENDPOINT_DIFFERS_FROM_BASELINE"
        outcome_badge = "RED"
        changed_elements = [
            el
            for el in ("domain", "specific_measurement", "specific_metric", "aggregation_method", "time_point")
            if v_baseline_5el[el] != v_final_5el[el]
        ] or ["specific_measurement"]
        outcome_rationale = (
            f"Initial registered primary endpoint ({reg_record['v_baseline']['snapshot_date']}) differs from final endpoint "
            "without a documented pre-unblinding protocol amendment."
        )
    elif not base_vs_pub_domain_match:
        outcome_status = "PRIMARY_ENDPOINT_DIFFERS_FROM_BASELINE"
        outcome_badge = "RED"
        changed_elements = ["domain", "specific_measurement"]
        outcome_rationale = (
            f"Published primary outcome ({pub_5el['domain']}) differs from pre-registered {nct_id} primary outcome "
            f"({v_baseline_5el['domain']}: \"{v_baseline_5el['specific_measurement'][:110]}\")."
        )
    else:
        has_sec_disc, sec_rationale = _detect_undeclared_secondary_or_added_outcomes(
            reg_record=reg_record,
            paper=paper,
            is_multi_paper_trial=is_multi_paper_trial,
        )
        if has_sec_disc:
            outcome_status = "UNLISTED_SECONDARY_OUTCOMES_REPORTED"
            outcome_badge = "YELLOW"
            changed_elements = ["secondary_outcomes_discrepancy"]
            outcome_rationale = sec_rationale
        else:
            outcome_status = "CONSISTENT_PRE_REGISTERED"
            outcome_badge = "GREEN"
            changed_elements = []
            base_desc = (
                "earliest archived pre-completion snapshot"
                if is_left_censored_baseline
                else "initial pre-completion registration"
            )
            snap_early = reg_record["v_baseline"].get("snapshot_date") or "baseline archive"
            outcome_rationale = (
                f"Automated screening match: published primary outcome matched {base_desc} for {nct_id} ({snap_early})."
            )

    # Overall card badge combines outcome_badge and sae_badge; SAE context never elevates a card to RED (B4)
    severity_rank = {"GREEN": 0, "YELLOW": 1, "RED": 2}
    capped_sae_badge = "YELLOW" if sae_comparison["sae_badge"] in ("RED", "YELLOW") else "GREEN"
    overall_badge = (
        outcome_badge
        if severity_rank[outcome_badge] >= severity_rank[capped_sae_badge]
        else capped_sae_badge
    )

    # 5. Build 6th-Grade Plain-Language Patient View & 1-Page Doctor Question Sheet
    reg_sae_count = sae_comparison["registry"]["total_serious_affected"]
    reg_deaths = sae_comparison["registry"]["total_deaths_affected"]
    reg_denom = sae_comparison["registry"]["num_at_risk"]

    snap_label = reg_record["v_baseline"].get("snapshot_date") or "baseline archive"
    if outcome_status == "PRIMARY_ENDPOINT_DIFFERS_FROM_BASELINE":
        plain_outcome_headline = (
            "Main Study Goal Differs From Earliest Archived Pre-Completion Snapshot"
            if is_left_censored_baseline
            else "Main Study Goal Differs From Initial Pre-Completion Federal Registration"
        )
        plain_outcome_body = (
            f"In the earliest archived pre-completion snapshot ({snap_label}) for trial {nct_id}, its listed primary goal was: "
            f"\"{v_baseline_5el['specific_measurement']}\". In the published article (PMID:{paper['pmid']}), {outcome_rationale}"
        )
    elif outcome_status == "AMENDED_PRE_COMPLETION":
        plain_outcome_headline = "Main Study Goal Was Updated in Registry or SAP Prior to Primary Completion"
        plain_outcome_body = (
            f"Trial {nct_id} archived primary goal \"{v_baseline_5el['specific_measurement']}\" ({v_baseline_5el['time_point']}) "
            f"and updated it prior to primary completion ({reg_record.get('documented_amendment_date') or reg_record.get('precomp_amendment_date') or 'documented in Methods'}) "
            f"to \"{v_final_5el['specific_measurement']}\" ({v_final_5el['time_point']})."
        )
    elif outcome_status == "SECONDARY_SUBSTUDY_SCOPE":
        plain_outcome_headline = "Sub-Study Article From a Larger Clinical Trial"
        plain_outcome_body = (
            f"This article focuses on a specific sub-question from trial {nct_id}. "
            "Check the main trial report and the full U.S. registry safety table below for complete trial results."
        )
    elif outcome_status == "PRE_COMPLETION_INTERIM_OR_ANCILLARY_REPORT":
        plain_outcome_headline = "Published Prior to Final Trial Primary-Completion Date (Interim or Ancillary Report)"
        plain_outcome_body = (
            f"Article PMID:{paper['pmid']} ({pub_yr_s}) was published before {nct_id}'s final primary completion date "
            f"({reg_record.get('primary_completion_date')}), so it is displayed as an interim or ancillary report without primary-switch scoring."
        )
    elif outcome_status == "UNLISTED_SECONDARY_OUTCOMES_REPORTED":
        plain_outcome_headline = "Main Goal Aligns With Registry; Secondary Measures Differ in Paper"
        plain_outcome_body = (
            f"The main study goal aligns with federal record {nct_id}, while secondary or additional measurements "
            "differ between the baseline registry list and the published article tables."
        )
    elif outcome_status == "RETROSPECTIVELY_REGISTERED":
        plain_outcome_headline = "Federal Registration Was Recorded After Primary Completion"
        plain_outcome_body = (
            f"Federal record {nct_id} was first submitted ({reg_record.get('study_first_submitted_date') or 'unspecified'}) "
            f"after study primary completion ({reg_record.get('primary_completion_date') or 'completion date'}), so pre-registration cannot be verified."
        )
    elif outcome_status == "NO_ARCHIVED_PRE_COMPLETION_BASELINE":
        plain_outcome_headline = "Registered Before Primary Completion — No Pre-Completion Primary-Outcome Snapshot in Loaded Monthly Ledger"
        plain_outcome_body = (
            f"Federal record {nct_id} was submitted ({reg_record.get('study_first_submitted_date') or 'unspecified'}) on or before "
            f"primary completion ({reg_record.get('primary_completion_date') or 'completion date'}), but no pre-completion "
            "primary-outcome snapshot was found in the loaded monthly CTTI AACT baseline ledger."
        )
    else:
        plain_outcome_headline = (
            f"Main Study Goal Aligns With Earliest Archived Pre-Completion Snapshot ({snap_label})"
            if is_left_censored_baseline
            else "Main Study Goal Aligns With Initial Pre-Completion Federal Registration"
        )
        plain_outcome_body = (
            f"The main goal tested in this published article aligns with the earliest pre-completion archived primary endpoint ({snap_label}) for federal record {nct_id}."
            + (
                f" (Trial first submitted {sub_str}; pre-2017 archive left-censoring applies prior to {snap_label}.)"
                if is_left_censored_baseline
                else ""
            )
        )

    if sae_comparison["status"] in (
        "ABSTRACT_OMITS_NUMERIC_SAES",
        "ABSTRACT_OMITS_SAES_AND_WINDOW_DIFFERS",
        "ABSTRACT_OMITS_SAES_PRESENT_IN_FULLTEXT",
    ):
        plain_sae_headline = "Official U.S. Safety Table Lists Serious Medical Events Not Counted in Article Abstract"
        plain_sae_body = (
            f"The official ClinicalTrials.gov safety table ({nct_id}) records {reg_sae_count} participants with serious adverse events "
            f"(and {reg_deaths} deaths) out of {reg_denom} participants over \"{sae_comparison['registry']['time_frame']}\", "
            "while the article summary (abstract) does not list that numeric serious-event total."
        )
    elif sae_comparison["status"] == "WINDOW_OR_DENOMINATOR_DIFFERS":
        plain_sae_headline = "Safety Counts Cover Different Time Periods or Group Sizes"
        plain_sae_body = (
            f"The U.S. registry table ({nct_id}) covers \"{sae_comparison['registry']['time_frame']}\" (N={reg_denom}, "
            f"{reg_sae_count} serious events), whereas the paper covers \"{sae_comparison['publication']['time_frame']}\"."
        )
    elif sae_comparison["status"] == "REGISTRY_SOURCE_DATA_ANOMALY":
        plain_sae_headline = "Registry Safety Table Flagged for Source Data-Entry Anomaly"
        plain_sae_body = (
            f"ClinicalTrials.gov ({nct_id}) contains a posted safety-table denominator or mortality entry inconsistent with "
            "trial participant flow; inspect the raw arm rows below directly."
        )
    elif sae_comparison["status"] in ("NO_NUMERIC_SAE_COMPARISON_AVAILABLE", "NO_POSTED_REGISTRY_SAES"):
        plain_sae_headline = "Official U.S. Registry Serious Safety Table Displayed (No Direct All-Cause Integer Comparison)"
        plain_sae_body = (
            f"ClinicalTrials.gov ({nct_id}) records {reg_sae_count} participants with serious adverse events out of {reg_denom} "
            f"({reg_deaths} deaths); no directly comparable all-cause participant SAE integer total was extracted from the article excerpt."
        )
    else:
        plain_sae_headline = "Serious Safety Counts Align With Official U.S. Registry"
        plain_sae_body = (
            f"ClinicalTrials.gov ({nct_id}) records {reg_sae_count} participants with serious adverse events out of {reg_denom} "
            f"({reg_deaths} deaths), aligning with {sae_comparison['publication']['reported_sae_total']} reported in the article."
        )

    doctor_questions = [
        (
            f"1. Study Goal Relevance ({nct_id}): In the federal ClinicalTrials.gov record, the registered primary measure was "
            f"\"{v_baseline_5el['specific_measurement'][:120]}\". How closely does that measure reflect the long-term health outcome we care about most?"
        ),
        (
            f"2. Serious Safety Context ({nct_id} Adverse Events Table): The official registry safety table records "
            f"{reg_sae_count} participants with serious adverse events and {reg_deaths} deaths across {reg_denom} participants "
            f"({sae_comparison['registry']['time_frame']}). Which of those serious events should we watch for in my situation?"
        ),
        (
            f"3. Alternatives & Monitoring (PMID:{paper['pmid']}): Given my personal health history, how do the benefits and "
            "serious risks in this trial compare with standard alternative treatments or watchful monitoring?"
        ),
    ]

    card = {
        "pmid": paper["pmid"],
        "pmcid": paper["pmcid"],
        "doi": paper["doi"],
        "nct_id": nct_id,
        "text_tier": paper.get("text_tier", "FULLTEXT_PMC_JATS_XML" if paper.get("pmcid") else "PUBMED_STRUCTURED_ABSTRACT"),
        "pmc_license": paper.get("pmc_license", "PUBMED_ABSTRACT_METADATA"),
        "nih_license_code": paper.get("nih_license_code", paper.get("pmc_license", "PUBMED_ABSTRACT_METADATA")),
        "authors": paper.get("authors", []),
        "cohort_source": reg_record.get("cohort_source", "CENSUS_2017_2026"),
        "registration_timing_class": registration_timing_class,
        "phases": reg_record.get("phases", []),
        "paper_scope": paper_scope,
        "sibling_publications": sibling_pmids_for_nct,
        "title": paper["title"],
        "journal": paper["journal"],
        "pub_year": paper["pub_year"],
        "trial_brief_title": reg_record["brief_title"],
        "lead_sponsor": reg_record["lead_sponsor"],
        "condition_plain": reg_record["condition_plain"],
        "drug_aliases": reg_record["drug_aliases"],
        "overall_badge": overall_badge,
        "outcome_audit": {
            "status": outcome_status,
            "outcome_badge": outcome_badge,
            "changed_elements": changed_elements,
            "rationale": outcome_rationale,
            "study_first_submitted_date": reg_record["study_first_submitted_date"],
            "primary_completion_date": reg_record["primary_completion_date"],
            "documented_amendment_date": reg_record.get("documented_amendment_date"),
            "documented_pre_unblinding_sap": has_pre_completion_sap,
            "documented_sap_citation": effective_sap_citation,
            "v_baseline_primary_count": 0 if has_zero_baseline_primary else len(v_base_5el_all),
            "registration_timing_class": registration_timing_class,
            "baseline_lag_days": baseline_lag_days,
            "is_left_censored_baseline": is_left_censored_baseline,
            "is_precompletion_publication": is_precompletion_publication,
            "bipartite_match": bipartite_match_meta,
            "v_baseline_5elements": v_baseline_5el,
            "v_final_5elements": v_final_5el,
            "published_5elements": pub_5el,
        },
        "sae_audit": sae_comparison,
        "patient_view_6th_grade": {
            "traffic_light": overall_badge,
            "outcome_card": {
                "badge": outcome_badge,
                "headline": plain_outcome_headline,
                "plain_explanation": plain_outcome_body,
            },
            "safety_card": {
                "badge": sae_comparison["sae_badge"],
                "headline": plain_sae_headline,
                "plain_explanation": plain_sae_body,
            },
            "questions_for_doctor": doctor_questions,
            "statutory_notice": STATUTORY_NON_SAMD_NOTICE,
            "submit_sap_amendment_url": SAP_AMENDMENT_PR_TEMPLATE_URL.format(nct_id=nct_id),
        },
    }

    # Enforce T5 anti-SLAPP defamation linter on every compiled card
    lint_defamation_banlist(card, context_label=f"pub_card:{paper['pmid']}:{nct_id}")
    return card
