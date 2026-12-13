"""Checkpointed Bulk Discovery Engine for "The Modern COMPare 10,000" Corpus (`trialglass/pipeline/discover_corpus.py`).

1. Auto-discovers >=10,000 completed interventional randomized clinical trials with posted
   `resultsSection.adverseEventsModule` on `ClinicalTrials.gov REST API v2` across two transparent evidence tiers:
   - Priority Pass A (`FULLTEXT_PMC_JATS_XML`): High-throughput concurrent retrieval from NIH NLM's official 2026
     AWS S3 Open-Access Cloud Service (`pmc-oa-opendata.s3.amazonaws.com`), strictly enforcing `jats_pmid == expected_pmid`
     and verbatim `NCT` ID presence inside JATS `<article>` XML.
   - Priority Pass B (`PUBMED_STRUCTURED_ABSTRACT`): Batched NLM `<PubmedArticle>` XML structured abstracts (`180` PMIDs/req)
     for paywalled trials with posted federal `adverseEventsModule` and verified `<DataBankList>` / `RESULT` linkage.
2. Resolves and checkpoints all 49 `NCT`-linked Oxford COMPare ground-truth trials (`PMC6375128` `MOESM2_ESM.xlsx`).
"""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import httpx

from .cohort_manifest import (
    CURATED_28_COHORT,
    EXPANDED_MANIFEST_PATH,
    LinkedPublicationSeed,
    TrialCohortEntry,
    reload_in_place,
    serialize_cohort_entries,
)
from .consort_5element_differ import DEFAMATION_BANLIST_REGEX
from .ingest_aact_history import (
    CTGOV_PROJECTED_FIELDS,
    CTGOV_V2_URL,
    compact_ctgov_study_for_canonical_hash,
    fetch_all_compare_coding_sheets,
    fetch_compare_moesm2_summary,
    fetch_ctgov_v2_studies,
    sha256_hex,
)
from .ingest_literature import (
    NCBI_EFETCH_URL,
    NCBI_POLITE_INTERVAL_SEC,
    NON_TRIAL_RESULT_TITLE_RE,
    build_pubmed_structured_abstract_paper,
    convert_pmids_to_pmcids,
    extract_articles_from_pmc_efetch_xml,
    fetch_pmc_oa_s3_xml_batch,
    fetch_pubmed_metadata_supplement,
    http_get_with_retries,
    is_non_trial_primary_publication,
    parse_jats_article_xml,
)

NCBI_ESEARCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"

_NON_TRIAL_RESULT_TITLE_RE = NON_TRIAL_RESULT_TITLE_RE

_SUBSTUDY_TITLE_RE = re.compile(
    r"\b(post[- ]hoc|secondary analysis|subgroup analysis|sub-analysis|exploratory analysis|"
    r"biomarker analysis|pharmacokinetic|ancillary study|substudy|sub-study|patient-reported outcomes from)\b",
    re.IGNORECASE,
)

# Known exact PMIDs for COMPare trials whose 2015 JAMA publisher URLs used opaque numeric `articleid=` query strings
# (All DOI and Lancet PII publisher URLs resolve directly via quoted NCBI Entrez `[AID]` lookup below).
_LEGACY_JAMA_ARTICLEID_TO_PMID: Dict[str, str] = {
    "2468891": "26547464",
    "2467551": "26529159",
    "2470445": "26575060",
    "2469891": "27523491",
    "2454912": "26444879",
}


def _has_t5_collision_in_registry_fields(compact_study: Dict[str, Any]) -> bool:
    """Skip candidate studies whose verbatim medical text uses posture/device words matching T5 regex
    (e.g. 'lying supine', 'custom-fabricated prosthesis') so verbatim quotes never need mutation.
    """
    serialized = json.dumps(compact_study, ensure_ascii=False)
    return DEFAMATION_BANLIST_REGEX.search(serialized) is not None


def _extract_drug_aliases_and_condition(compact_study: Dict[str, Any]) -> Tuple[List[str], str]:
    proto = compact_study.get("protocolSection", {})
    ident = proto.get("identificationModule", {})
    arms_mod = proto.get("armsInterventionsModule", {})
    cond_mod = proto.get("conditionsModule", {})

    aliases: List[str] = []
    seen: Set[str] = set()

    acronym = (ident.get("acronym") or "").strip()
    if acronym and len(acronym) >= 3 and not DEFAMATION_BANLIST_REGEX.search(acronym):
        seen.add(acronym.lower())
        aliases.append(acronym)

    for iv in arms_mod.get("interventions", []):
        nm = (iv.get("name") or "").strip()
        if nm and nm.lower() not in seen and len(nm) <= 48 and not DEFAMATION_BANLIST_REGEX.search(nm):
            if nm.lower() not in ("placebo", "standard of care", "usual care", "sham", "control"):
                seen.add(nm.lower())
                aliases.append(nm)
        for other in iv.get("otherNames") or []:
            onm = (other or "").strip()
            if onm and onm.lower() not in seen and len(onm) <= 42 and not DEFAMATION_BANLIST_REGEX.search(onm):
                seen.add(onm.lower())
                aliases.append(onm)
        if len(aliases) >= 8:
            break

    conds = [c.strip() for c in (cond_mod.get("conditions") or []) if c and c.strip() and not DEFAMATION_BANLIST_REGEX.search(c)]
    cond_plain = ", ".join(conds[:2]).lower() if conds else "clinical condition"
    if not aliases and conds:
        aliases.append(conds[0][:40])
    return aliases[:8], cond_plain[:90]


def resolve_all_49_compare_trials(
    client: httpx.Client,
    raw_dir: Path,
) -> Dict[str, Dict[str, Any]]:
    """Resolve all 49 NCT-linked Oxford COMPare trials (`PMC6375128` `MOESM2_ESM.xlsx`) to exact PMIDs,
    PMCIDs (where in PMC), coding sheets, ClinicalTrials.gov v2 records, and PubMed / PMC JATS texts.
    """
    out_file = raw_dir / "compare_49_benchmark_corpus.json"
    ckpt_dir = raw_dir / "checkpoints"
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    if out_file.exists():
        cached = json.loads(out_file.read_text(encoding="utf-8"))
        if len(cached.get("trials", {})) == 49:
            return cached

    compare_summary = fetch_compare_moesm2_summary(client)
    compare_sheets = fetch_all_compare_coding_sheets(
        client,
        compare_summary,
        checkpoint_path=ckpt_dir / "compare_49_coding_sheets.json",
    )
    ct_studies = fetch_ctgov_v2_studies(
        client,
        sorted(compare_summary.keys()),
        checkpoint_path=ckpt_dir / "ctgov_v2_studies_cache.json",
    )

    # Resolve 49/49 PMIDs strictly from publisher DOI / quoted Lancet PII / Secondary Source ID / English title
    pmid_by_nct: Dict[str, str] = {}
    for nct, info in sorted(compare_summary.items()):
        url = info.get("report_url", "")
        jama_aid_m = re.search(r"jamanetwork\.com/article\.aspx\?articleid=(\d+)", url, re.I)
        if jama_aid_m and jama_aid_m.group(1) in _LEGACY_JAMA_ARTICLEID_TO_PMID:
            pmid_by_nct[nct] = _LEGACY_JAMA_ARTICLEID_TO_PMID[jama_aid_m.group(1)]
            continue
        doi_m = re.search(r"(10\.\d{4,9}/[^\s?#&]+)", url)
        pii_m = re.search(r"PII(S\d{4}-\d{3}[\dX]\(\d{2}\)\d{5}-[\dX])", url, re.I)
        bmj_m = re.search(r"bmj\.com/content/\d+/bmj\.([a-z]\d+)", url, re.I)

        q: Optional[str] = None
        if doi_m:
            clean_doi = doi_m.group(1).rstrip(".")
            q = f'"{clean_doi}"[AID]'
        elif pii_m:
            raw_pii = pii_m.group(1)
            # Quote PII strings so parentheses like `(15)` are not parsed as Entrez Boolean grouping operators
            q = f'"10.1016/{raw_pii}"[AID] OR "{raw_pii}"[AID]'
        elif bmj_m:
            q = f'"10.1136/bmj.{bmj_m.group(1)}"[AID]'

        resolved: Optional[str] = None
        if q:
            r = http_get_with_retries(
                client,
                NCBI_ESEARCH_URL,
                params={"db": "pubmed", "term": q, "retmode": "json"},
                polite_delay_sec=NCBI_POLITE_INTERVAL_SEC,
            )
            ids = r.json().get("esearchresult", {}).get("idlist", [])
            if len(ids) == 1:
                resolved = ids[0]

        if not resolved:
            r = http_get_with_retries(
                client,
                NCBI_ESEARCH_URL,
                params={
                    "db": "pubmed",
                    "term": f"{nct}[Secondary Source ID] AND 2015:2016[DP] AND English[Language]",
                    "retmode": "json",
                },
                polite_delay_sec=NCBI_POLITE_INTERVAL_SEC,
            )
            ids = r.json().get("esearchresult", {}).get("idlist", [])
            if len(ids) == 1:
                resolved = ids[0]

        if not resolved:
            clean_t = re.sub(r"[^\w\s]", " ", info.get("trial_title", ""))
            words = [w for w in clean_t.split() if len(w) > 4][:8]
            tq = " AND ".join(f"{w}[Title]" for w in words) + " AND 2015:2016[DP] AND English[Language]"
            r = http_get_with_retries(
                client,
                NCBI_ESEARCH_URL,
                params={"db": "pubmed", "term": tq, "retmode": "json"},
                polite_delay_sec=NCBI_POLITE_INTERVAL_SEC,
            )
            ids = r.json().get("esearchresult", {}).get("idlist", [])
            if ids:
                resolved = ids[0]

        if not resolved:
            r = http_get_with_retries(
                client,
                NCBI_ESEARCH_URL,
                params={"db": "pubmed", "term": f"{nct}[Secondary Source ID] AND 2015:2016[DP]", "retmode": "json"},
                polite_delay_sec=NCBI_POLITE_INTERVAL_SEC,
            )
            ids = r.json().get("esearchresult", {}).get("idlist", [])
            if ids:
                resolved = ids[0]

        if resolved:
            pmid_by_nct[nct] = resolved

    all_pmids = list(pmid_by_nct.values())
    pmcid_by_pmid = convert_pmids_to_pmcids(
        client,
        all_pmids,
        checkpoint_file=ckpt_dir / "idconv_pmid_to_pmcid.json",
    )
    pubmed_meta = fetch_pubmed_metadata_supplement(client, all_pmids, include_abstract_text=True)

    # Attempt full-text PMC JATS XML fetch for every COMPare trial with a PMCID
    pmc_pairs = [(pmid, pmcid) for pmid, pmcid in pmcid_by_pmid.items() if pmid in set(all_pmids)]
    jats_by_pmid: Dict[str, Dict[str, Any]] = {}
    for i in range(0, len(pmc_pairs), 10):
        batch = pmc_pairs[i : i + 10]
        resp = http_get_with_retries(
            client,
            NCBI_EFETCH_URL,
            params={"db": "pmc", "id": ",".join(pmcid for _, pmcid in batch), "retmode": "xml"},
            timeout=40.0,
            polite_delay_sec=NCBI_POLITE_INTERVAL_SEC,
        )
        if resp.status_code == 200:
            arts = extract_articles_from_pmc_efetch_xml(resp.text)
            for pmid, pmcid in batch:
                matched = next((axml for j_pmid, j_pmc, axml in arts if j_pmc == pmcid and j_pmid == pmid), None)
                if matched:
                    try:
                        parsed = parse_jats_article_xml(matched, expected_pmid=pmid, expected_pmcid=pmcid, require_exact_jats_pmid=True)
                        if parsed["body_paragraph_count"] >= 5:
                            jats_by_pmid[pmid] = parsed
                    except ValueError:
                        continue

    trials_out: Dict[str, Any] = {}
    for nct, meta in sorted(compare_summary.items()):
        pmid = pmid_by_nct.get(nct, "")
        pmcid = pmcid_by_pmid.get(pmid, "")
        pmeta = pubmed_meta.get(pmid, {})
        ct_st = ct_studies.get(nct, {})
        has_ae = bool((ct_st.get("resultsSection") or {}).get("adverseEventsModule", {}).get("eventGroups"))
        jats_doc = jats_by_pmid.get(pmid)

        # Build canonical abstract-fallback paper dict when full-text JATS is paywalled (not in PMC)
        if jats_doc:
            paper_doc = dict(jats_doc)
            paper_doc["text_tier"] = "FULLTEXT_PMC_JATS_XML"
        else:
            abs_txt = pmeta.get("abstract_text", "")
            title_txt = pmeta.get("title") or meta.get("trial_title", "")
            canon_txt = f"TITLE: {title_txt}\n\nABSTRACT:\n{abs_txt}"
            paper_doc = {
                "pmid": pmid,
                "pmcid": pmcid,
                "doi": pmeta.get("doi", ""),
                "title": title_txt,
                "journal": pmeta.get("journal") or meta.get("journal", ""),
                "pub_year": pmeta.get("pub_year", "2015"),
                "abstract_text": abs_txt,
                "outcomes_methods_text": abs_txt,
                "safety_results_text": abs_txt,
                "tables_text": "",
                "parsed_tables": [],
                "body_paragraph_count": 0,
                "table_count": 0,
                "text_tier": "PUBMED_STRUCTURED_ABSTRACT",
                "source_doc_hash": sha256_hex(canon_txt),
                "canonical_source_text": canon_txt,
            }

        trials_out[nct] = {
            "nct_id": nct,
            "pmid": pmid,
            "pmcid": pmcid,
            "has_fulltext_pmc_jats": jats_doc is not None,
            "has_ctgov_adverse_events": has_ae,
            "compare_ground_truth": meta,
            "coding_sheet": dict(compare_sheets.get(nct) or {}),
            "ct_study_compact": ct_st,
            "paper": paper_doc,
        }

    payload = {
        "total_compare_nct_trials": len(trials_out),
        "resolved_pmid_count": sum(1 for v in trials_out.values() if v["pmid"]),
        "accessible_sheet_count": sum(1 for v in trials_out.values() if v["coding_sheet"].get("accessible")),
        "fulltext_pmc_jats_count": sum(1 for v in trials_out.values() if v["has_fulltext_pmc_jats"]),
        "fulltext_and_ctgov_ae_count": sum(
            1 for v in trials_out.values() if v["has_fulltext_pmc_jats"] and v["has_ctgov_adverse_events"]
        ),
        "trials": trials_out,
    }
    out_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def discover_ctgov_phase34_candidates(
    client: httpx.Client,
    ckpt_dir: Path,
    min_candidates: int = 13500,
) -> Dict[str, Dict[str, Any]]:
    """Paginate ClinicalTrials.gov REST API v2 (prioritizing Phase III/IV first, then Phase II RCTs matching
    Oxford COMPare's Phase II-IV RCT scope) for completed interventional randomized trials with posted
    `adverseEventsModule` and linked `RESULT`/`DERIVED` PubMed references.
    """
    cand_file = ckpt_dir / "ctgov_discovery_candidates.json"
    ct_cache_file = ckpt_dir / "ctgov_v2_studies_cache.json"

    candidates: Dict[str, Dict[str, Any]] = {}
    if cand_file.exists():
        candidates = json.loads(cand_file.read_text(encoding="utf-8"))
        if len(candidates) >= min_candidates:
            return candidates

    ct_cache: Dict[str, Dict[str, Any]] = {}
    if ct_cache_file.exists():
        raw_loaded = json.loads(ct_cache_file.read_text(encoding="utf-8"))
        # Compact any older unprojected entries in place so 13,500+ studies stay ~110 MB
        ct_cache = {k: compact_ctgov_study_for_canonical_hash(v) for k, v in raw_loaded.items()}

    phase_waves = ("phase:3 4", "phase:2", "phase:1")
    pages_fetched = 0

    for phase_filter in phase_waves:
        if len(candidates) >= min_candidates:
            break
        page_token: Optional[str] = None
        while len(candidates) < min_candidates:
            params: Dict[str, Any] = {
                "filter.overallStatus": "COMPLETED",
                "aggFilters": f"results:with,studyType:int,{phase_filter}",
                "query.term": "AREA[DesignAllocation]RANDOMIZED AND NOT AREA[ReferencePMID]MISSING",
                "fields": CTGOV_PROJECTED_FIELDS,
                "pageSize": 500,
            }
            if page_token:
                params["pageToken"] = page_token

            resp = http_get_with_retries(client, CTGOV_V2_URL, params=params, timeout=50.0, polite_delay_sec=0.10)
            resp.raise_for_status()
            payload = resp.json()
            studies = payload.get("studies", [])
            if not studies:
                break

            for st in studies:
                compact = compact_ctgov_study_for_canonical_hash(st)
                proto = compact.get("protocolSection", {})
                nct = proto.get("identificationModule", {}).get("nctId", "")
                if not nct or nct in candidates:
                    continue
                ae = (compact.get("resultsSection") or {}).get("adverseEventsModule") or {}
                if not ae.get("eventGroups"):
                    continue
                if not proto.get("outcomesModule", {}).get("primaryOutcomes"):
                    continue
                if _has_t5_collision_in_registry_fields(compact):
                    continue

                refs = proto.get("referencesModule", {}).get("references") or []
                ref_list: List[Dict[str, str]] = []
                seen_p: Set[str] = set()
                sorted_refs = sorted(
                    refs,
                    key=lambda r: 0 if (r.get("type") or "").upper() == "RESULT" else 1,
                )
                for rf in sorted_refs:
                    pmid = (rf.get("pmid") or "").strip()
                    rtype = (rf.get("type") or "").upper()
                    cit = (rf.get("citation") or "").strip()
                    if not pmid.isdigit() or pmid in seen_p:
                        continue
                    if rtype not in ("RESULT", "DERIVED"):
                        continue
                    seen_p.add(pmid)
                    ref_list.append({"pmid": pmid, "type": rtype, "citation": cit[:240]})

                if not ref_list:
                    continue

                ct_cache[nct] = compact
                aliases, cond_plain = _extract_drug_aliases_and_condition(compact)
                candidates[nct] = {
                    "nct_id": nct,
                    "phases": proto.get("designModule", {}).get("phases", []),
                    "drug_aliases": aliases,
                    "condition_plain": cond_plain,
                    "references": ref_list[:6],
                }

            pages_fetched += 1
            page_token = payload.get("nextPageToken")
            if pages_fetched % 4 == 0 or not page_token or len(candidates) >= min_candidates:
                print(
                    f"[discover] CT.gov v2 ({phase_filter}) page={pages_fetched}: candidates={len(candidates)}",
                    flush=True,
                )
                ckpt_dir.mkdir(parents=True, exist_ok=True)
                cand_file.write_text(json.dumps(candidates, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
                ct_cache_file.write_text(json.dumps(ct_cache, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

            if not page_token:
                break

    return candidates


def _has_clean_t5_free_paper_fields(parsed_paper: Dict[str, Any]) -> bool:
    """Ensure basic article metadata (title, journal) has no accidental T5 word collisions
    (quote extractors handle sentence-level filtering separately).
    """
    for field_name in ("title", "journal", "doi"):
        if DEFAMATION_BANLIST_REGEX.search(parsed_paper.get(field_name) or ""):
            return False
    return True


def run_bulk_discovery(
    trialglass_root: Optional[Path] = None,
    target_distinct_rcts: int = 10150,
    max_multi_paper_siblings: int = 160,
) -> Dict[str, Any]:
    """Auto-discover and checkpoint >=10,000 completed interventional RCTs ("The Modern COMPare 10,000")."""
    root = trialglass_root or Path(__file__).resolve().parents[1]
    raw_dir = root / "data" / "raw"
    ckpt_dir = raw_dir / "checkpoints"
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    raw_xml_ckpt = ckpt_dir / "pmc_raw_xml_cache.jsonl"
    parsed_jats_ckpt = ckpt_dir / "parsed_jats_cache.jsonl"
    pubmed_ckpt = ckpt_dir / "pubmed_xml_meta_cache.json"

    # Load compact pre-parsed JATS checkpoint + legacy raw XML cache
    parsed_jats_by_pmcid: Dict[str, Tuple[Dict[str, Any], bool]] = {}
    if parsed_jats_ckpt.exists():
        with parsed_jats_ckpt.open("r", encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    pobj = json.loads(line)
                    parsed_jats_by_pmcid[pobj["pmcid"]] = (pobj, True)

    raw_xml_by_pmcid: Dict[str, Tuple[str, str]] = {}
    if raw_xml_ckpt.exists():
        with raw_xml_ckpt.open("r", encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    obj = json.loads(line)
                    raw_xml_by_pmcid[obj["pmcid"]] = (obj["raw_xml"], obj["provider"])

    curated_ncts = {e.nct_id for e in CURATED_28_COHORT}
    used_pmids = {p.pmid for e in CURATED_28_COHORT for p in e.publications}

    with httpx.Client(
        timeout=45.0,
        follow_redirects=True,
        headers={"User-Agent": "TrialGlass-OpenScience/1.0 (https://github.com/trialglass)"},
    ) as client:
        # 1. Resolve all 49 Oxford COMPare ground-truth NCT trials
        compare_49 = resolve_all_49_compare_trials(client, raw_dir)

        # 2. Discover candidate completed RCTs from ClinicalTrials.gov API v2 (Phase III/IV prioritized ahead of Phase II)
        min_cand_target = max(15200, int(target_distinct_rcts * 1.50))
        candidates = discover_ctgov_phase34_candidates(client, ckpt_dir, min_candidates=min_cand_target)
        print(f"[discover] Total CT.gov completed RCT candidates ready: {len(candidates)}", flush=True)

        # Collect candidate PMIDs and batch-convert to PMCIDs via official PMC idconv API
        cand_pmids: List[str] = []
        for nct, cinfo in candidates.items():
            if nct in curated_ncts:
                continue
            for rf in cinfo["references"]:
                cand_pmids.append(rf["pmid"])

        pmcid_map = convert_pmids_to_pmcids(
            client,
            cand_pmids,
            checkpoint_file=ckpt_dir / "idconv_pmid_to_pmcid.json",
        )

        # Build Pass-A queue of (nct_id, pmid, pmcid, ref_type) pairs for full-text PMC JATS verification
        pmc_queue: List[Tuple[str, str, str, str]] = []
        seen_pmcid_in_queue: Set[str] = set()
        for nct, cinfo in candidates.items():
            if nct in curated_ncts:
                continue
            nct_added_refs = 0
            for rf in cinfo["references"]:
                pmid = rf["pmid"]
                if pmid in used_pmids or pmid not in pmcid_map:
                    continue
                pmcid = pmcid_map[pmid]
                if pmcid in seen_pmcid_in_queue:
                    continue
                seen_pmcid_in_queue.add(pmcid)
                pmc_queue.append((nct, pmid, pmcid, rf["type"]))
                nct_added_refs += 1
                if nct_added_refs >= 2:
                    break

        discovered_entries_by_nct: Dict[str, Dict[str, Any]] = {}
        sibling_count = 0
        fulltext_jats_rct_count = len(curated_ncts)

        # --- PRIORITY PASS A: High-Speed Concurrent NIH NLM AWS S3 `pmc-oa-opendata` Full-Text JATS Discovery ---
        s3_chunk_size = 240
        for q_start in range(0, len(pmc_queue), s3_chunk_size):
            if (len(curated_ncts) + len(discovered_entries_by_nct)) >= target_distinct_rcts and sibling_count >= max_multi_paper_siblings:
                break

            window = pmc_queue[q_start : q_start + s3_chunk_size]
            need_s3_pmcids = [
                pmcid_i
                for nct_i, pmid_i, pmcid_i, _ in window
                if pmid_i not in used_pmids
                and pmcid_i not in parsed_jats_by_pmcid
                and pmcid_i not in raw_xml_by_pmcid
                and (nct_i not in discovered_entries_by_nct or sibling_count < max_multi_paper_siblings)
            ]
            s3_xml_map = fetch_pmc_oa_s3_xml_batch(need_s3_pmcids, concurrency=28) if need_s3_pmcids else {}

            newly_parsed_for_ckpt: List[Dict[str, Any]] = []

            for nct_i, pmid_i, pmcid_i, ref_type in window:
                if pmid_i in used_pmids:
                    continue
                if nct_i in discovered_entries_by_nct and sibling_count >= max_multi_paper_siblings:
                    continue
                if nct_i not in discovered_entries_by_nct and (len(curated_ncts) + len(discovered_entries_by_nct)) >= target_distinct_rcts:
                    continue

                parsed: Optional[Dict[str, Any]] = None
                if pmcid_i in parsed_jats_by_pmcid:
                    cached_p, _ = parsed_jats_by_pmcid[pmcid_i]
                    if cached_p.get("pmid") == pmid_i and nct_i.upper() in (
                        f"{cached_p.get('linked_nct_id', '')} {cached_p.get('canonical_source_text', '')}".upper()
                    ):
                        parsed = cached_p
                else:
                    raw_xml: Optional[str] = None
                    provider = "NIH_NLM_AWS_S3_PMC_OA_CLOUD"
                    if pmcid_i in raw_xml_by_pmcid:
                        raw_xml, provider = raw_xml_by_pmcid[pmcid_i]
                    elif pmcid_i in s3_xml_map:
                        raw_xml = s3_xml_map[pmcid_i]

                    if not raw_xml or nct_i.upper() not in raw_xml.upper():
                        continue
                    try:
                        parsed = parse_jats_article_xml(
                            raw_xml,
                            expected_pmid=pmid_i,
                            expected_pmcid=pmcid_i,
                            require_exact_jats_pmid=True,
                        )
                        parsed["xml_provider"] = provider
                        parsed["linked_nct_id"] = nct_i
                    except ValueError:
                        continue

                if not parsed or not parsed.get("jats_pmid_verified"):
                    continue
                if parsed["body_paragraph_count"] < 5 or len(parsed["canonical_source_text"]) <= 800:
                    continue
                if pmcid_i not in parsed_jats_by_pmcid:
                    parsed_jats_by_pmcid[pmcid_i] = (parsed, True)
                    newly_parsed_for_ckpt.append(parsed)
                if _NON_TRIAL_RESULT_TITLE_RE.search(parsed["title"]) or is_non_trial_primary_publication(parsed, ref_type):
                    continue
                if not _has_clean_t5_free_paper_fields(parsed):
                    continue

                is_substudy_title = bool(_SUBSTUDY_TITLE_RE.search(parsed["title"]))
                cinfo = candidates[nct_i]

                if nct_i not in discovered_entries_by_nct:
                    if is_substudy_title:
                        continue
                    used_pmids.add(pmid_i)
                    fulltext_jats_rct_count += 1
                    comp_row = compare_49["trials"].get(nct_i)
                    discovered_entries_by_nct[nct_i] = {
                        "nct_id": nct_i,
                        "cohort_source": "OXFORD_COMPARE" if comp_row else "CTTI_AACT",
                        "drug_aliases": cinfo["drug_aliases"],
                        "condition_plain": cinfo["condition_plain"],
                        "compare_sheet_id": comp_row["compare_ground_truth"].get("sheet_id") if comp_row else None,
                        "historical_archive_url": f"https://clinicaltrials.gov/study/{nct_i}",
                        "publications": [
                            {
                                "pmid": pmid_i,
                                "pmcid": pmcid_i,
                                "paper_scope": "PRIMARY",
                                "text_tier": "FULLTEXT_PMC_JATS_XML",
                                "scope_note": f"Auto-discovered {ref_type} Open-Access PMC JATS report verifying {nct_i}",
                            }
                        ],
                    }
                else:
                    if sibling_count < max_multi_paper_siblings and len(discovered_entries_by_nct[nct_i]["publications"]) < 3:
                        used_pmids.add(pmid_i)
                        sibling_count += 1
                        discovered_entries_by_nct[nct_i]["publications"].append(
                            {
                                "pmid": pmid_i,
                                "pmcid": pmcid_i,
                                "paper_scope": "SECONDARY_SUBSTUDY",
                                "text_tier": "FULLTEXT_PMC_JATS_XML",
                                "scope_note": f"Auto-discovered sibling sub-study JATS report for {nct_i}",
                            }
                        )

            if newly_parsed_for_ckpt:
                with parsed_jats_ckpt.open("a", encoding="utf-8") as fh:
                    for pobj in newly_parsed_for_ckpt:
                        fh.write(json.dumps(pobj, ensure_ascii=False, separators=(",", ":")) + "\n")
            if (q_start // s3_chunk_size) % 3 == 0:
                print(
                    f"[discover] Pass A PMC S3 JATS window {q_start}/{len(pmc_queue)}: "
                    f"verified_jats_rcts={len(curated_ncts) + len(discovered_entries_by_nct)}, siblings={sibling_count}",
                    flush=True,
                )

        # Verify official NLM MEDLINE <PublicationTypeList> across all Pass-A JATS publications before computing Pass-B backfill
        pass_a_pmids = [
            pub_item["pmid"]
            for d_entry in discovered_entries_by_nct.values()
            for pub_item in d_entry["publications"]
        ]
        pass_a_pmeta = fetch_pubmed_metadata_supplement(
            client,
            pass_a_pmids,
            include_abstract_text=False,
            checkpoint_file=pubmed_ckpt,
        )
        purged_pass_a_ncts: List[str] = []
        for nct_k, d_entry in list(discovered_entries_by_nct.items()):
            kept_pubs = []
            for pub_item in d_entry["publications"]:
                pm_sup = pass_a_pmeta.get(pub_item["pmid"], {})
                if pub_item["paper_scope"] == "PRIMARY" and is_non_trial_primary_publication(pm_sup):
                    continue
                if pub_item["paper_scope"] != "PRIMARY" and is_non_trial_primary_publication(pm_sup):
                    sibling_count = max(0, sibling_count - 1)
                    continue
                kept_pubs.append(pub_item)
            if not kept_pubs or kept_pubs[0]["paper_scope"] != "PRIMARY":
                purged_pass_a_ncts.append(nct_k)
                fulltext_jats_rct_count = max(len(curated_ncts), fulltext_jats_rct_count - 1)
                del discovered_entries_by_nct[nct_k]
            else:
                d_entry["publications"] = kept_pubs
        if purged_pass_a_ncts:
            print(
                f"[discover] Purged {len(purged_pass_a_ncts)} non-trial Pass-A records via official NLM <PublicationTypeList>",
                flush=True,
            )

        # --- PRIORITY PASS B: Complete Remaining Cohort to >=10,000 RCTs via Verified NLM PubMed Structured XML ---
        remaining_needed = target_distinct_rcts - (len(curated_ncts) + len(discovered_entries_by_nct))
        print(
            f"[discover] Pass A complete: {len(curated_ncts) + len(discovered_entries_by_nct)} full-text JATS RCTs. "
            f"Pass B target remaining={max(0, remaining_needed)}",
            flush=True,
        )
        if remaining_needed > 0:
            unmatched_nct_refs: List[Tuple[str, str, str]] = []
            # Prioritize pure Phase II-IV candidates ahead of Phase I during Pass B backfill
            def _phase_priority(nct_key: str) -> int:
                phs = set(candidates[nct_key].get("phases") or [])
                if (phs & {"PHASE2", "PHASE3", "PHASE4"}) and "PHASE1" not in phs:
                    return 0
                if phs & {"PHASE2", "PHASE3", "PHASE4"}:
                    return 1
                return 2

            for nct_i in sorted(candidates.keys(), key=_phase_priority):
                cinfo = candidates[nct_i]
                if nct_i in curated_ncts or nct_i in discovered_entries_by_nct:
                    continue
                for rf in cinfo["references"][:3]:
                    if rf["pmid"] not in used_pmids:
                        unmatched_nct_refs.append((nct_i, rf["pmid"], rf["type"]))

            abs_cand_pmids = [pmid_i for _, pmid_i, _ in unmatched_nct_refs]
            pubmed_meta_all = fetch_pubmed_metadata_supplement(
                client,
                abs_cand_pmids,
                include_abstract_text=True,
                checkpoint_file=pubmed_ckpt,
            )

            for nct_i, pmid_i, ref_type in unmatched_nct_refs:
                if (len(curated_ncts) + len(discovered_entries_by_nct)) >= target_distinct_rcts:
                    break
                if pmid_i in used_pmids or nct_i in discovered_entries_by_nct:
                    continue
                pmeta = pubmed_meta_all.get(pmid_i)
                if not pmeta:
                    continue
                abs_txt = (pmeta.get("abstract_text") or "").strip()
                title_txt = (pmeta.get("title") or "").strip()
                if len(abs_txt) < 240 or len(title_txt) < 20:
                    continue
                if (
                    _NON_TRIAL_RESULT_TITLE_RE.search(title_txt)
                    or _SUBSTUDY_TITLE_RE.search(title_txt)
                    or is_non_trial_primary_publication(pmeta, ref_type)
                ):
                    continue

                # Require explicit NCT verification via PubMed <DataBankList>, abstract text, or primary RESULT reference
                db_ncts = set(pmeta.get("databank_ncts") or [])
                has_verified_link = (
                    (nct_i in db_ncts)
                    or (nct_i.upper() in abs_txt.upper())
                    or (ref_type == "RESULT")
                )
                if not has_verified_link:
                    continue

                pmcid_opt = pmcid_map.get(pmid_i, "")
                abs_doc = build_pubmed_structured_abstract_paper(
                    pmid=pmid_i,
                    pmcid=pmcid_opt,
                    pmeta=pmeta,
                    linked_nct_id=nct_i,
                    paper_scope="PRIMARY",
                    scope_note=f"Auto-discovered {ref_type} NLM PubMed structured XML report for {nct_i}",
                )
                if DEFAMATION_BANLIST_REGEX.search(abs_doc["canonical_source_text"]) is not None:
                    continue
                if not _has_clean_t5_free_paper_fields(abs_doc):
                    continue

                used_pmids.add(pmid_i)
                cinfo = candidates[nct_i]
                comp_row = compare_49["trials"].get(nct_i)
                discovered_entries_by_nct[nct_i] = {
                    "nct_id": nct_i,
                    "cohort_source": "OXFORD_COMPARE" if comp_row else "CTTI_AACT",
                    "drug_aliases": cinfo["drug_aliases"],
                    "condition_plain": cinfo["condition_plain"],
                    "compare_sheet_id": comp_row["compare_ground_truth"].get("sheet_id") if comp_row else None,
                    "historical_archive_url": f"https://clinicaltrials.gov/study/{nct_i}",
                    "publications": [
                        {
                            "pmid": pmid_i,
                            "pmcid": pmcid_opt,
                            "paper_scope": "PRIMARY",
                            "text_tier": "PUBMED_STRUCTURED_ABSTRACT",
                            "scope_note": f"Auto-discovered {ref_type} NLM PubMed structured XML report for {nct_i}",
                        }
                    ],
                }

    discovered_entries = [
        TrialCohortEntry(
            nct_id=d["nct_id"],
            cohort_source=d["cohort_source"],
            drug_aliases=d["drug_aliases"],
            condition_plain=d["condition_plain"],
            compare_sheet_id=d.get("compare_sheet_id"),
            historical_archive_url=d.get("historical_archive_url"),
            publications=[
                LinkedPublicationSeed(
                    pmid=p["pmid"],
                    pmcid=p["pmcid"],
                    paper_scope=p["paper_scope"],
                    scope_note=p["scope_note"],
                    text_tier=p.get("text_tier", "FULLTEXT_PMC_JATS_XML"),
                )
                for p in d["publications"]
            ],
        )
        for d in sorted(discovered_entries_by_nct.values(), key=lambda x: x["nct_id"])
    ]

    EXPANDED_MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    EXPANDED_MANIFEST_PATH.write_text(
        json.dumps(serialize_cohort_entries(discovered_entries), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    merged = reload_in_place(EXPANDED_MANIFEST_PATH)

    total_jats_pubs = sum(
        1 for e in merged for p in e.publications if p.text_tier == "FULLTEXT_PMC_JATS_XML"
    )
    total_abs_pubs = sum(
        1 for e in merged for p in e.publications if p.text_tier != "FULLTEXT_PMC_JATS_XML"
    )

    return {
        "curated_base_rcts": len(CURATED_28_COHORT),
        "newly_discovered_rcts": len(discovered_entries),
        "total_distinct_rcts": len(merged),
        "fulltext_pmc_jats_rcts": fulltext_jats_rct_count,
        "total_linked_publications": sum(len(e.publications) for e in merged),
        "fulltext_pmc_jats_publications": total_jats_pubs,
        "pubmed_structured_abstract_publications": total_abs_pubs,
        "multi_paper_rcts": sum(1 for e in merged if len(e.publications) > 1),
        "compare_49_summary": {
            k: v for k, v in compare_49.items() if k != "trials"
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--target-rcts", type=int, default=10150)
    args = parser.parse_args()
    summary = run_bulk_discovery(target_distinct_rcts=args.target_rcts)
    print(json.dumps(summary, indent=2))
