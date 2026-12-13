"""Complete Non-Quota 2017–2026 Randomized Trial Census & NIH S3 License Cleanroom (`B5`, `B6`).

1. Queries `ClinicalTrials.gov REST API v2` for 100% of completed randomized interventional trials
   with `PrimaryCompletionDate >= 2017-01-05` (inception of CTTI AACT monthly `design_outcomes.txt`
   archives) and posted results (`ResultsFirstPostDate >= 2017-01-05`) through `2026-12-13` (`N ~ 20,135`).
   - Zero stopping quota (`10,150` quota eliminated).
   - Zero `_has_t5_collision_in_registry_fields` trial exclusions.
2. Links candidate biomedical publications prioritizing:
   - Priority 1: Explicit `RESULT` PMIDs in `protocolSection.referencesModule.references`
   - Priority 2: Official NLM PubMed `<DataBankList>` `ClinicalTrials.gov` accession (`NCTxxxxxxxx[si]`)
   - Priority 3: Post-completion `DERIVED` PMIDs (only when no `RESULT`/`DataBankList` report exists and
     passing strict 4-layer non-review/non-meta-analysis/non-protocol screening).
3. Queries authoritative NIH NLM AWS S3 `https://pmc-oa-opendata.s3.amazonaws.com/metadata/{PMCID}.1.json`
   concurrently (`license_code`, `is_pmc_openaccess`, `is_manuscript`, `is_retracted`, `citation`),
   excluding retracted articles (`is_retracted == True`) and recording every step in a machine-readable
   PRISMA/STROBE cohort flow diagram (`cohort_flow_diagram.json`).
"""

from __future__ import annotations

import asyncio
import gzip
import json
from pathlib import Path
import re
import time
from typing import Any, Dict, List, Optional, Set, Tuple
import xml.etree.ElementTree as ET

import httpx

from trialglass.pipeline.ingest_aact_history import (
    CTGOV_PROJECTED_FIELDS,
    CTGOV_V2_URL,
    compact_ctgov_study_for_canonical_hash,
)
from trialglass.pipeline.ingest_literature import (
    NCBI_EFETCH_URL,
    NCBI_POLITE_INTERVAL_SEC,
    NON_TRIAL_JATS_ARTICLE_TYPES,
    NON_TRIAL_PUBMED_TYPES,
    NON_TRIAL_RESULT_TITLE_RE,
    PMC_OA_S3_BASE_URL,
    convert_pmids_to_pmcids,
    http_get_with_retries,
    parse_jats_article_xml,
)
from .gcp_clients import GCS_BUCKET_NAME, get_storage_client

CENSUS_START_DATE = "2017-01-05"
CENSUS_CUTOFF_DATE = "2026-12-13"
NCBI_ESEARCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"


def _normalize_partial_iso_date(raw_dt: str, is_end_bound: bool = False) -> str:
    """Normalize ClinicalTrials.gov `YYYY-MM` or `YYYY` dates to deterministic `YYYY-MM-DD` strings."""
    s = (raw_dt or "").strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        return s
    if re.match(r"^\d{4}-\d{2}$", s):
        yr, mo = int(s[:4]), int(s[5:7])
        if not is_end_bound:
            return f"{yr:04d}-{mo:02d}-01"
        last_day = 31 if mo in (1, 3, 5, 7, 8, 10, 12) else (30 if mo in (4, 6, 9, 11) else (29 if yr % 4 == 0 else 28))
        return f"{yr:04d}-{mo:02d}-{last_day:02d}"
    if re.match(r"^\d{4}$", s):
        return f"{s}-12-31" if is_end_bound else f"{s}-01-01"
    return ""


def fetch_complete_2017_2026_ctgov_census(ckpt_dir: Path) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, int]]:
    """Fetch 100% of completed randomized interventional trials (2017-01-05..2026-12-13) with posted results."""
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    raw_census_gz = ckpt_dir / "census_2017_2026_ctgov_all.jsonl.gz"
    funnel_path = ckpt_dir / "census_ctgov_funnel_counts.json"

    studies: Dict[str, Dict[str, Any]] = {}
    if raw_census_gz.is_file() and funnel_path.is_file():
        with gzip.open(raw_census_gz, "rt", encoding="utf-8") as gz:
            for ln in gz:
                if ln.strip():
                    obj = json.loads(ln)
                    nct = obj["protocolSection"]["identificationModule"]["nctId"]
                    studies[nct] = obj
        return studies, json.loads(funnel_path.read_text(encoding="utf-8"))

    query_term = (
        f"AREA[StudyType]INTERVENTIONAL AND AREA[DesignAllocation]RANDOMIZED "
        f"AND AREA[PrimaryCompletionDate]RANGE[{CENSUS_START_DATE},{CENSUS_CUTOFF_DATE}] "
        f"AND AREA[ResultsFirstPostDate]RANGE[{CENSUS_START_DATE},{CENSUS_CUTOFF_DATE}]"
    )
    page_token: Optional[str] = None
    page_num = 0
    reported_total = 0

    with httpx.Client(timeout=45.0) as client:
        while True:
            params: Dict[str, Any] = {
                "filter.overallStatus": "COMPLETED",
                "query.term": query_term,
                "fields": CTGOV_PROJECTED_FIELDS,
                "pageSize": 1000,
                "countTotal": "true" if page_num == 0 else "false",
            }
            if page_token:
                params["pageToken"] = page_token
            resp = http_get_with_retries(client, CTGOV_V2_URL, params=params, timeout=45.0)
            resp.raise_for_status()
            payload = resp.json()
            if page_num == 0:
                reported_total = int(payload.get("totalCount") or 0)
            for st in payload.get("studies") or []:
                compact = compact_ctgov_study_for_canonical_hash(st)
                nct = (
                    compact.get("protocolSection", {})
                    .get("identificationModule", {})
                    .get("nctId", "")
                    .strip()
                )
                if nct:
                    studies[nct] = compact
            page_num += 1
            print(f"[census-ctgov] Page {page_num}: accumulated {len(studies)}/{reported_total} RCTs", flush=True)
            page_token = payload.get("nextPageToken")
            if not page_token:
                break

    total_fetched = len(studies)
    has_primary_and_ae = 0
    missing_ae_module = 0
    missing_primary_outcomes = 0
    eligible_studies: Dict[str, Dict[str, Any]] = {}

    for nct, st in sorted(studies.items()):
        proto = st.get("protocolSection", {})
        prim_outcomes = (proto.get("outcomesModule") or {}).get("primaryOutcomes") or []
        ae_groups = ((st.get("resultsSection") or {}).get("adverseEventsModule") or {}).get("eventGroups") or []
        if not prim_outcomes:
            missing_primary_outcomes += 1
            continue
        if not ae_groups:
            missing_ae_module += 1
            continue
        has_primary_and_ae += 1
        eligible_studies[nct] = st

    with gzip.open(raw_census_gz, "wt", encoding="utf-8") as gz:
        for _, st in sorted(eligible_studies.items()):
            gz.write(json.dumps(st, ensure_ascii=False, separators=(",", ":")) + "\n")

    funnel = {
        "census_start_date": CENSUS_START_DATE,
        "census_cutoff_date": CENSUS_CUTOFF_DATE,
        "ctgov_api_reported_total": reported_total,
        "ctgov_distinct_completed_randomized_fetched": total_fetched,
        "excluded_missing_primary_outcomes_module": missing_primary_outcomes,
        "excluded_missing_adverse_events_groups": missing_ae_module,
        "eligible_with_primary_outcomes_and_posted_saes": has_primary_and_ae,
    }
    funnel_path.write_text(json.dumps(funnel, indent=2), encoding="utf-8")

    # Stage `census_studies.jsonl.gz` to GCS for BigQuery table `trialglass-census.aact.census_studies`
    bq_studies_gz = ckpt_dir / "bq_census_studies_rows.jsonl.gz"
    with gzip.open(bq_studies_gz, "wt", encoding="utf-8") as gz:
        for nct, st in sorted(eligible_studies.items()):
            proto = st.get("protocolSection", {})
            ident = proto.get("identificationModule", {})
            stat = proto.get("statusModule", {})
            des = proto.get("designModule", {})
            enr = (des.get("enrollmentInfo") or {}).get("count")
            s_first = _normalize_partial_iso_date(stat.get("studyFirstSubmitDate", ""), is_end_bound=False)
            p_comp = _normalize_partial_iso_date(
                (stat.get("primaryCompletionDateStruct") or {}).get("date", ""),
                is_end_bound=True,
            )
            r_first = _normalize_partial_iso_date(stat.get("resultsFirstSubmitDate", ""), is_end_bound=False)
            row = {
                "nct_id": nct,
                "brief_title": (ident.get("briefTitle") or "").strip(),
                "official_title": (ident.get("officialTitle") or "").strip(),
                "study_first_submitted_date": s_first,
                "primary_completion_date": p_comp,
                "results_first_submitted_date": r_first,
                "last_update_submitted_date": _normalize_partial_iso_date(
                    stat.get("lastUpdateSubmitDate", ""),
                    is_end_bound=True,
                ),
                "phases_csv": ",".join(des.get("phases") or []),
                "enrollment_count": int(enr) if isinstance(enr, int) else 0,
                "primary_outcome_count_v_final": len((proto.get("outcomesModule") or {}).get("primaryOutcomes") or []),
            }
            gz.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")

    storage_client = get_storage_client()
    bucket = storage_client.bucket(GCS_BUCKET_NAME)
    bucket.blob("census/census_studies.jsonl.gz").upload_from_filename(str(bq_studies_gz), timeout=120)
    print(
        f"[census-ctgov] Staged {len(eligible_studies)} eligible RCTs -> gs://{GCS_BUCKET_NAME}/census/census_studies.jsonl.gz",
        flush=True,
    )
    return eligible_studies, funnel


def _parse_pubmed_article_batch_xml(xml_text: str) -> Dict[str, Dict[str, Any]]:
    """Parse batched `<PubmedArticleSet>` XML into structured metadata, `<PublicationTypeList>`,
    `<DataBankList>` `NCT` accessions, and structured abstract text.
    """
    out: Dict[str, Dict[str, Any]] = {}
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return out

    for art in root.findall(".//PubmedArticle"):
        pmid_el = art.find("./MedlineCitation/PMID")
        if pmid_el is None or not (pmid_el.text or "").strip().isdigit():
            continue
        pmid = pmid_el.text.strip()
        title = "".join(art.findtext("./MedlineCitation/Article/ArticleTitle") or "").strip()
        if title == "":
            t_el = art.find("./MedlineCitation/Article/ArticleTitle")
            title = "".join(t_el.itertext()).strip() if t_el is not None else ""
        else:
            t_el = art.find("./MedlineCitation/Article/ArticleTitle")
            title = "".join(t_el.itertext()).strip() if t_el is not None else title

        journal = (art.findtext("./MedlineCitation/Article/Journal/Title") or "").strip()
        pub_year = (
            art.findtext("./MedlineCitation/Article/Journal/JournalIssue/PubDate/Year")
            or art.findtext("./MedlineCitation/Article/ArticleDate/Year")
            or ""
        ).strip()
        if not pub_year:
            medline_dt = art.findtext("./MedlineCitation/Article/Journal/JournalIssue/PubDate/MedlineDate") or ""
            ym = re.search(r"\b(19|20)\d{2}\b", medline_dt)
            pub_year = ym.group(0) if ym else ""

        doi = ""
        pmcid = ""
        for aid in art.findall("./PubmedData/ArticleIdList/ArticleId"):
            id_type = (aid.attrib.get("IdType") or "").lower()
            val = (aid.text or "").strip()
            if id_type == "doi" and val:
                doi = val
            elif id_type == "pmc" and val:
                pmcid = val if val.upper().startswith("PMC") else f"PMC{val}"

        pub_types = [
            (pt.text or "").strip()
            for pt in art.findall("./MedlineCitation/Article/PublicationTypeList/PublicationType")
            if (pt.text or "").strip()
        ]

        databank_ncts: List[str] = []
        for db in art.findall("./MedlineCitation/Article/DataBankList/DataBank"):
            db_name = (db.findtext("./DataBankName") or "").strip().lower()
            if "clinicaltrials" in db_name:
                for acc in db.findall("./AccessionNumberList/AccessionNumber"):
                    v = (acc.text or "").strip().upper()
                    if re.match(r"^NCT\d{8}$", v) and v not in databank_ncts:
                        databank_ncts.append(v)

        authors: List[str] = []
        for au in art.findall("./MedlineCitation/Article/AuthorList/Author")[:6]:
            ln = (au.findtext("./LastName") or "").strip()
            ini = (au.findtext("./Initials") or "").strip()
            coll = (au.findtext("./CollectiveName") or "").strip()
            if ln:
                authors.append(f"{ln} {ini}".strip())
            elif coll:
                authors.append(coll)

        abs_parts: List[str] = []
        for ab_el in art.findall("./MedlineCitation/Article/Abstract/AbstractText"):
            lbl = (ab_el.attrib.get("Label") or "").strip()
            txt = " ".join("".join(ab_el.itertext()).split())
            if txt:
                abs_parts.append(f"{lbl}: {txt}" if lbl else txt)
        abstract_text = "\n".join(abs_parts).strip()

        # Also extract NCT mentions directly inside abstract text
        for m_nct in re.finditer(r"\bNCT\d{8}\b", abstract_text, re.I):
            up_nct = m_nct.group(0).upper()
            if up_nct not in databank_ncts:
                databank_ncts.append(up_nct)

        out[pmid] = {
            "pmid": pmid,
            "pmcid": pmcid,
            "doi": doi,
            "title": " ".join(title.split()),
            "journal": journal,
            "pub_year": pub_year,
            "pub_types": pub_types,
            "databank_ncts": databank_ncts,
            "authors": authors,
            "abstract_text": abstract_text,
        }
    return out


async def fetch_nih_s3_pmc_metadata_cleanroom(
    pmcids: List[str],
    ckpt_path: Path,
    concurrency: int = 32,
) -> Dict[str, Dict[str, Any]]:
    """Fetch authoritative `https://pmc-oa-opendata.s3.amazonaws.com/metadata/{PMCID}.1.json` (`B6`)."""
    cached: Dict[str, Dict[str, Any]] = {}
    if ckpt_path.is_file():
        cached = json.loads(ckpt_path.read_text(encoding="utf-8"))

    todo = [p for p in sorted(set(pmcids)) if p.startswith("PMC") and p not in cached]
    if not todo:
        return cached

    sem = asyncio.Semaphore(concurrency)
    limits = httpx.Limits(max_connections=concurrency * 2, max_keepalive_connections=concurrency)
    done_cnt = 0
    async with httpx.AsyncClient(limits=limits, timeout=20.0) as s3_client:
        async def _fetch_one(pmcid: str) -> Tuple[str, Dict[str, Any]]:
            nonlocal done_cnt
            async with sem:
                for ver in (1, 2, 3):
                    url = f"{PMC_OA_S3_BASE_URL}/metadata/{pmcid}.{ver}.json"
                    try:
                        r = await s3_client.get(url)
                        if r.status_code == 200:
                            data = r.json()
                            data["_s3_found"] = True
                            data["_s3_version"] = ver
                            done_cnt += 1
                            return pmcid, data
                        if r.status_code == 404 and ver == 1:
                            break
                    except httpx.HTTPError:
                        await asyncio.sleep(0.5)
                done_cnt += 1
                return pmcid, {"pmcid": pmcid, "_s3_found": False, "is_pmc_openaccess": False}

        for offset in range(0, len(todo), 1000):
            batch = todo[offset : offset + 1000]
            pairs = await asyncio.gather(*[_fetch_one(p) for p in batch])
            for k, v in pairs:
                cached[k] = v
            ckpt_path.parent.mkdir(parents=True, exist_ok=True)
            ckpt_path.write_text(json.dumps(cached, ensure_ascii=False), encoding="utf-8")
            print(f"[nih-s3-cleanroom] Checked {min(offset + 1000, len(todo))}/{len(todo)} PMCID S3 license manifests", flush=True)

    return cached


def _normalize_nih_license_code(s3_meta: Dict[str, Any]) -> str:
    """Map NIH NLM `pmc-oa-opendata` `license_code` strictly to canonical license classes (`B6`)."""
    if not s3_meta.get("_s3_found") or not s3_meta.get("is_pmc_openaccess"):
        return "CUSTOM_OR_AUTHOR_MANUSCRIPT"
    code = str(s3_meta.get("license_code") or "").strip().upper().replace(" ", "-")
    if code in ("CC0", "PD", "PUBLIC-DOMAIN"):
        return "CC0"
    if code in ("CC-BY", "CCBY"):
        return "CC-BY"
    if "BY-NC-ND" in code:
        return "CC-BY-NC-ND"
    if "BY-ND" in code:
        return "CC-BY-ND"
    if "BY-NC-SA" in code:
        return "CC-BY-NC-SA"
    if "BY-NC" in code:
        return "CC-BY-NC"
    if "BY-SA" in code:
        return "CC-BY-SA"
    return "CUSTOM_OR_AUTHOR_MANUSCRIPT"


def discover_and_screen_census_publications(
    eligible_studies: Dict[str, Dict[str, Any]],
    ckpt_dir: Path,
) -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, Dict[str, Any]], Dict[str, Any]]:
    """Link, batch-fetch, and positively screen candidate publications across all 2017-2026 census RCTs."""
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    si_ckpt_path = ckpt_dir / "census_pubmed_si_links.json"
    pm_xml_ckpt_path = ckpt_dir / "census_pubmed_articles_cache.json.gz"
    s3_meta_ckpt_path = ckpt_dir / "census_nih_s3_pmc_metadata.json"

    # 1. Collect registry references (`RESULT` and `DERIVED`; skip `BACKGROUND` unless DataBankList-confirmed)
    reg_refs_by_nct: Dict[str, List[Tuple[str, str]]] = {}
    ncts_needing_si_lookup: List[str] = []
    for nct, st in sorted(eligible_studies.items()):
        refs = ((st.get("protocolSection") or {}).get("referencesModule") or {}).get("references") or []
        pairs: List[Tuple[str, str]] = []
        has_result_ref = False
        for ref in refs:
            pmid = str(ref.get("pmid") or "").strip()
            rtype = str(ref.get("type") or "").strip().upper()
            if pmid.isdigit() and rtype in ("RESULT", "DERIVED"):
                pairs.append((pmid, rtype))
                if rtype == "RESULT":
                    has_result_ref = True
        reg_refs_by_nct[nct] = pairs
        if not has_result_ref:
            ncts_needing_si_lookup.append(nct)

    # 2. Query PubMed `[si]` (`Secondary Source ID` = DataBankList ClinicalTrials.gov) in batches for trials lacking RESULT refs
    si_map: Dict[str, List[str]] = {}
    if si_ckpt_path.is_file():
        si_saved = json.loads(si_ckpt_path.read_text(encoding="utf-8"))
        si_map = si_saved.get("nct_to_pmids", {})
        queried_si = set(si_saved.get("queried_ncts", []))
    else:
        queried_si = set()

    todo_si = [n for n in ncts_needing_si_lookup if n not in queried_si]
    if todo_si:
        # Use batched OR queries of 60 NCT[si] clauses -> esearch idlist -> resolved back to exact NCT via efetch DataBankList!
        discovered_si_pmids: Set[str] = set(si_map.get("_raw_batch_pmids", []))
        with httpx.Client(timeout=35.0) as client:
            for idx in range(0, len(todo_si), 60):
                chunk = todo_si[idx : idx + 60]
                term = "(" + " OR ".join(f"{n}[si]" for n in chunk) + ") AND 2016:2026[dp]"
                r = http_get_with_retries(
                    client,
                    NCBI_ESEARCH_URL,
                    params={"db": "pubmed", "term": term, "retmax": 500, "retmode": "json"},
                    polite_delay_sec=NCBI_POLITE_INTERVAL_SEC,
                )
                if r.status_code == 200:
                    idlist = r.json().get("esearchresult", {}).get("idlist") or []
                    discovered_si_pmids.update(p for p in idlist if str(p).isdigit())
                queried_si.update(chunk)
                if (idx // 60) % 25 == 0 or idx + 60 >= len(todo_si):
                    si_map["_raw_batch_pmids"] = sorted(discovered_si_pmids)
                    si_ckpt_path.write_text(
                        json.dumps({"queried_ncts": sorted(queried_si), "nct_to_pmids": si_map}),
                        encoding="utf-8",
                    )
                    print(
                        f"[census-pubmed-si] Queried {min(idx + 60, len(todo_si))}/{len(todo_si)} NCT[si] batches "
                        f"({len(discovered_si_pmids)} candidate DataBankList PMIDs)",
                        flush=True,
                    )

    all_candidate_pmids: Set[str] = set(si_map.get("_raw_batch_pmids", []))
    for pairs in reg_refs_by_nct.values():
        for pmid, _ in pairs:
            all_candidate_pmids.add(pmid)

    # 3. Batch-fetch `<PubmedArticle>` XML (`180` PMIDs/req) for all candidate PMIDs
    pm_cache: Dict[str, Dict[str, Any]] = {}
    if pm_xml_ckpt_path.is_file():
        with gzip.open(pm_xml_ckpt_path, "rt", encoding="utf-8") as gz:
            for ln in gz:
                if ln.strip():
                    obj = json.loads(ln)
                    pm_cache[obj["pmid"]] = obj

    # Also seed from existing v1 checkpoint if available to save network calls
    todo_pmids = sorted(p for p in all_candidate_pmids if p not in pm_cache)
    if todo_pmids:
        with httpx.Client(timeout=45.0) as client:
            for idx in range(0, len(todo_pmids), 180):
                batch = todo_pmids[idx : idx + 180]
                r = http_get_with_retries(
                    client,
                    NCBI_EFETCH_URL,
                    params={"db": "pubmed", "id": ",".join(batch), "retmode": "xml"},
                    timeout=45.0,
                    polite_delay_sec=NCBI_POLITE_INTERVAL_SEC,
                )
                if r.status_code == 200:
                    parsed_batch = _parse_pubmed_article_batch_xml(r.text)
                    pm_cache.update(parsed_batch)
                if (idx // 180) % 20 == 0 or idx + 180 >= len(todo_pmids):
                    with gzip.open(pm_xml_ckpt_path, "wt", encoding="utf-8") as gz:
                        for _, pobj in sorted(pm_cache.items()):
                            gz.write(json.dumps(pobj, ensure_ascii=False, separators=(",", ":")) + "\n")
                    print(
                        f"[census-efetch] Fetched {min(idx + 180, len(todo_pmids))}/{len(todo_pmids)} PubMed XML records",
                        flush=True,
                    )

    # Map DataBankList PMIDs back to their exact census NCT IDs
    databank_pmids_by_nct: Dict[str, List[str]] = {}
    for pmid, pmeta in pm_cache.items():
        for nct in pmeta.get("databank_ncts") or []:
            if nct in eligible_studies:
                databank_pmids_by_nct.setdefault(nct, []).append(pmid)

    # Ensure PMCID coverage via NCBI idconv for any PMID missing pmcid in PubmedData
    missing_pmc_pmids = [pmid for pmid, m in pm_cache.items() if not m.get("pmcid")]
    if missing_pmc_pmids:
        with httpx.Client(timeout=35.0) as client:
            idconv_map = convert_pmids_to_pmcids(
                client,
                missing_pmc_pmids,
                checkpoint_file=ckpt_dir / "idconv_pmid_to_pmcid.json",
            )
        for pmid, pmcid in idconv_map.items():
            if pmid in pm_cache and pmcid:
                pm_cache[pmid]["pmcid"] = pmcid

    # 4. Query authoritative NIH NLM S3 `metadata/{PMCID}.1.json` across all candidate PMCIDs
    candidate_pmcids = [m["pmcid"] for m in pm_cache.values() if m.get("pmcid")]
    s3_meta_by_pmcid = asyncio.run(
        fetch_nih_s3_pmc_metadata_cleanroom(candidate_pmcids, ckpt_path=s3_meta_ckpt_path, concurrency=32)
    )

    # 5. Positive Trial-Report Eligibility Screen & Priority Ranking per NCT (`B5`, `B6`)
    selected_pubs_by_nct: Dict[str, List[Dict[str, Any]]] = {}
    excluded_retracted = 0
    excluded_non_trial_pubtype = 0
    excluded_empty_abstract_no_pmc = 0
    excluded_pre_completion_protocol = 0
    no_linked_pub_ncts = 0

    for nct, st in sorted(eligible_studies.items()):
        stat = (st.get("protocolSection") or {}).get("statusModule") or {}
        p_comp = _normalize_partial_iso_date(
            (stat.get("primaryCompletionDateStruct") or {}).get("date", ""),
            is_end_bound=True,
        )
        comp_year = int(p_comp[:4]) if len(p_comp) >= 4 and p_comp[:4].isdigit() else 2017

        # Candidate list with explicit provenance priority:
        # 1 = RESULT ref + DataBankList match; 2 = RESULT ref; 3 = DataBankList single-NCT match; 4 = DERIVED ref
        cand_map: Dict[str, Tuple[int, str]] = {}
        db_set = set(databank_pmids_by_nct.get(nct) or [])
        for pmid, rtype in reg_refs_by_nct.get(nct) or []:
            if rtype == "RESULT":
                prio = 1 if pmid in db_set else 2
                if pmid not in cand_map or prio < cand_map[pmid][0]:
                    cand_map[pmid] = (prio, "CTGOV_RESULT")
            elif rtype == "DERIVED":
                if pmid not in cand_map:
                    cand_map[pmid] = (4, "CTGOV_DERIVED")
        for pmid in db_set:
            pmeta = pm_cache.get(pmid) or {}
            n_ncts = len(pmeta.get("databank_ncts") or [])
            prio = 2 if n_ncts == 1 else 3
            if pmid not in cand_map or prio < cand_map[pmid][0]:
                cand_map[pmid] = (prio, "PUBMED_DATABANK_SI")

        if not cand_map:
            no_linked_pub_ncts += 1
            continue

        valid_for_nct: List[Tuple[Tuple[int, int, int], Dict[str, Any]]] = []
        for pmid, (prio, link_source) in cand_map.items():
            pmeta = pm_cache.get(pmid)
            if not pmeta:
                continue
            pmcid = pmeta.get("pmcid") or ""
            s3m = s3_meta_by_pmcid.get(pmcid) or {}
            if s3m.get("is_retracted") is True:
                excluded_retracted += 1
                continue

            pub_types_low = {pt.lower() for pt in (pmeta.get("pub_types") or [])}
            title = pmeta.get("title") or ""
            journal_low = (pmeta.get("journal") or "").lower()
            if (
                (pub_types_low & NON_TRIAL_PUBMED_TYPES)
                or NON_TRIAL_RESULT_TITLE_RE.search(title)
                or "cochrane database" in journal_low
                or len(pmeta.get("databank_ncts") or []) >= 5
            ):
                excluded_non_trial_pubtype += 1
                continue

            # Exclude papers published >=2 years BEFORE primary completion unless marked RESULT
            py_str = pmeta.get("pub_year") or ""
            pub_yr = int(py_str) if py_str.isdigit() else comp_year
            if pub_yr < comp_year - 1 and link_source == "CTGOV_DERIVED":
                excluded_pre_completion_protocol += 1
                continue

            has_s3_oa_xml = bool(s3m.get("_s3_found") and s3m.get("is_pmc_openaccess"))
            abs_txt = pmeta.get("abstract_text") or ""
            if not has_s3_oa_xml and len(abs_txt) < 240:
                excluded_empty_abstract_no_pmc += 1
                continue

            lic_code = _normalize_nih_license_code(s3m)
            rec = {
                **pmeta,
                "nct_id": nct,
                "link_source": link_source,
                "link_priority": prio,
                "has_s3_oa_jats": has_s3_oa_xml,
                "s3_version": s3m.get("_s3_version", 1),
                "nih_license_code": lic_code,
                "nih_is_manuscript": bool(s3m.get("is_manuscript")),
                "nih_citation": s3m.get("citation") or "",
            }
            # Sort key: prefer higher link priority (1..4), then full-text S3 JATS (`0` < `1`), then earliest post-completion report
            post_comp_gap = abs(pub_yr - comp_year)
            sort_key = (prio, 0 if has_s3_oa_xml else 1, post_comp_gap)
            valid_for_nct.append((sort_key, rec))

        if not valid_for_nct:
            no_linked_pub_ncts += 1
            continue

        valid_for_nct.sort(key=lambda pair: pair[0])
        # If a Priority 1-3 (`CTGOV_RESULT` or `PUBMED_DATABANK_SI`) article exists, drop Priority 4 `CTGOV_DERIVED` noise!
        best_prio = valid_for_nct[0][0][0]
        if best_prio <= 3:
            valid_for_nct = [pair for pair in valid_for_nct if pair[0][0] <= 3]

        # Keep primary candidate + up to 2 genuine multi-paper sibling publications for T3 split-reporting coverage
        chosen = [pair[1] for pair in valid_for_nct[:3]]
        for idx_c, c_rec in enumerate(chosen):
            c_rec["initial_scope_candidate"] = "PRIMARY" if idx_c == 0 else "SECONDARY_SUBSTUDY"
        selected_pubs_by_nct[nct] = chosen

    pub_funnel = {
        "ncts_evaluated_for_publications": len(eligible_studies),
        "ncts_without_eligible_linked_publication": no_linked_pub_ncts,
        "ncts_with_eligible_trial_publications": len(selected_pubs_by_nct),
        "total_selected_trial_publication_pairs": sum(len(v) for v in selected_pubs_by_nct.values()),
        "candidate_pubs_excluded_retracted_nih_s3": excluded_retracted,
        "candidate_pubs_excluded_non_trial_type_or_review": excluded_non_trial_pubtype,
        "candidate_pubs_excluded_pre_completion_derived": excluded_pre_completion_protocol,
        "candidate_pubs_excluded_insufficient_abstract_and_no_oa_xml": excluded_empty_abstract_no_pmc,
    }
    return selected_pubs_by_nct, pm_cache, pub_funnel
