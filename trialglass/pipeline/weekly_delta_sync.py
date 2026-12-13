"""Incremental Weekly `ClinicalTrials.gov` + `NIH NLM PMC S3` / `PubMed` Delta-Sync Engine.

Designed for scheduled unattended execution (`.github/workflows/trialglass-weekly-sync.yml`) and local CLI runs:
1. Hydrates `data/raw/` from tracked `<5 MB` Brotli `seed_chunks/` on a fresh checkout (`0` cold-start API calls).
2. Polls `ClinicalTrials.gov REST API v2` for completed interventional Phase II–IV RCTs with posted
   `resultsSection.adverseEventsModule` and linked `ReferencePMID` updated since `--since-date`
   (default rolling `--lookback-days 14` via `AREA[LastUpdatePostDate]RANGE[YYYY-MM-DD,MAX]`).
3. Preserves longitudinal registry history when an existing tracked `NCT` trial updates on `ClinicalTrials.gov`:
   updates `v_final` and `adverse_events_module` while **strictly retaining** the archived `v_baseline`
   outcomes and SHA-256-verified `_raw_sources[v_baseline_hash]`, catching post-completion protocol edits.
4. Verifies newly completed RCT publications via Priority Pass A (`NIH NLM AWS S3 pmc-oa-opendata` full-text
   JATS `<body>` XML, `jats_pmid == expected_pmid`, `>=5` body paragraphs) and Priority Pass B
   (`NLM PubMed` structured `<PubmedArticle>` XML with verified `<DataBankList>` / `RESULT` `NCT` linkage).
5. Recompiles `seed_chunks/`, `8,192` `.json.br` `k`-anonymous shards, `BENCHMARK_REPORT.md`,
   `dataset_release/modern_compare_10000.jsonl.br`, and `pages_dist/` whenever new or updated trials are found.
"""

from __future__ import annotations

import argparse
import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import brotli
import httpx

from .build_pages_dist import build_cloudflare_pages_dist
from .cohort_manifest import (
    BENCHMARK_COHORT,
    CURATED_28_COHORT,
    EXPANDED_MANIFEST_PATH,
    LinkedPublicationSeed,
    TrialCohortEntry,
    entry_from_dict,
    reload_in_place,
    serialize_cohort_entries,
)
from .consort_5element_differ import DEFAMATION_BANLIST_REGEX
from .discover_corpus import (
    _NON_TRIAL_RESULT_TITLE_RE,
    _SUBSTUDY_TITLE_RE,
    _extract_drug_aliases_and_condition,
    _has_clean_t5_free_paper_fields,
    _has_t5_collision_in_registry_fields,
)
from .ingest_aact_history import (
    CTGOV_PROJECTED_FIELDS,
    CTGOV_V2_URL,
    build_longitudinal_registry_record,
    compact_ctgov_study_for_canonical_hash,
    sha256_hex,
)
from .ingest_literature import (
    build_pubmed_structured_abstract_paper,
    convert_pmids_to_pmcids,
    fetch_pmc_oa_s3_xml_batch,
    fetch_pubmed_metadata_supplement,
    http_get_with_retries,
    is_non_trial_primary_publication,
    parse_jats_article_xml,
)
from .run_pipeline import (
    run_full_pipeline,
    unpack_verified_seed_bundle_if_needed,
    write_additive_seed_delta,
)


def fetch_ctgov_precompletion_active_rct_baselines(
    client: httpx.Client,
    since_date: str,
    max_pages: int = 4,
) -> List[Dict[str, Any]]:
    """Prospective pre-completion protocol archiver (`B1`):
    Polls `ClinicalTrials.gov REST API v2` for active/recruiting interventional randomized trials
    (`NOT_YET_RECRUITING`, `RECRUITING`, `ENROLLING_BY_INVITATION`, `ACTIVE_NOT_RECRUITING`) updated
    since `since_date` so their true pre-completion `v_baseline` primary outcomes are locked immutable
    prior to primary completion and results posting.
    """
    collected: List[Dict[str, Any]] = []
    seen_ncts: Set[str] = set()
    page_token: Optional[str] = None

    for _ in range(max_pages):
        params: Dict[str, Any] = {
            "filter.overallStatus": "NOT_YET_RECRUITING,RECRUITING,ENROLLING_BY_INVITATION,ACTIVE_NOT_RECRUITING",
            "aggFilters": "studyType:int,phase:2 3 4",
            "query.term": (
                f"AREA[DesignAllocation]RANDOMIZED AND AREA[LastUpdatePostDate]RANGE[{since_date},MAX]"
            ),
            "fields": CTGOV_PROJECTED_FIELDS,
            "pageSize": 500,
        }
        if page_token:
            params["pageToken"] = page_token

        resp = http_get_with_retries(client, CTGOV_V2_URL, params=params, timeout=45.0, polite_delay_sec=0.10)
        resp.raise_for_status()
        payload = resp.json()
        studies = payload.get("studies") or []
        if not studies:
            break

        for st in studies:
            compact = compact_ctgov_study_for_canonical_hash(st)
            proto = compact.get("protocolSection", {})
            nct = proto.get("identificationModule", {}).get("nctId", "")
            if not nct or nct in seen_ncts:
                continue
            if not proto.get("outcomesModule", {}).get("primaryOutcomes"):
                continue
            if _has_t5_collision_in_registry_fields(compact):
                continue
            seen_ncts.add(nct)
            collected.append(compact)

        page_token = payload.get("nextPageToken")
        if not page_token:
            break

    return collected


def archive_precompletion_baselines(
    vault_path: Path,
    active_studies: List[Dict[str, Any]],
    archive_date: str,
) -> Tuple[Dict[str, Dict[str, Any]], int]:
    """Append newly discovered active/recruiting RCT protocols into `precompletion_baselines_vault.json.br`
    without overwriting earlier locked `v_baseline` snapshots (recording later pre-completion edits as amendments).
    """
    vault: Dict[str, Dict[str, Any]] = {}
    if vault_path.is_file():
        vault = json.loads(brotli.decompress(vault_path.read_bytes()).decode("utf-8"))

    newly_locked = 0
    changed = False
    for compact in active_studies:
        proto = compact.get("protocolSection", {})
        nct = proto.get("identificationModule", {}).get("nctId", "")
        if not nct:
            continue
        raw_json = json.dumps(compact, ensure_ascii=False, sort_keys=True)
        doc_hash = sha256_hex(raw_json)
        p_outs = proto.get("outcomesModule", {}).get("primaryOutcomes") or []
        s_outs = proto.get("outcomesModule", {}).get("secondaryOutcomes") or []
        last_upd = (proto.get("statusModule", {}).get("lastUpdateSubmitDate") or archive_date).strip()

        if nct not in vault:
            vault[nct] = {
                "nct_id": nct,
                "first_archived_date": archive_date,
                "baseline_update_submitted_date": last_upd,
                "source_doc_hash": doc_hash,
                "primary_outcomes": p_outs,
                "secondary_outcomes": s_outs[:12],
                "raw_protocol_json": raw_json,
                "precompletion_amendments": [],
            }
            newly_locked += 1
            changed = True
        elif vault[nct]["source_doc_hash"] != doc_hash:
            prev_tuples = [(o.get("measure", ""), o.get("timeFrame", "")) for o in vault[nct].get("primary_outcomes", [])]
            curr_tuples = [(o.get("measure", ""), o.get("timeFrame", "")) for o in p_outs]
            if curr_tuples != prev_tuples:
                amends = vault[nct].setdefault("precompletion_amendments", [])
                if not any(a.get("source_doc_hash") == doc_hash for a in amends):
                    amends.append(
                        {
                            "amended_date": last_upd,
                            "archived_date": archive_date,
                            "source_doc_hash": doc_hash,
                            "primary_outcomes": p_outs,
                        }
                    )
                    changed = True

    if changed:
        vault_path.parent.mkdir(parents=True, exist_ok=True)
        raw_bytes = json.dumps(vault, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        vault_path.write_bytes(brotli.compress(raw_bytes, quality=7))

    return vault, newly_locked


def fetch_ctgov_recent_completed_rct_deltas(
    client: httpx.Client,
    since_date: str,
    max_pages: int = 6,
) -> List[Dict[str, Any]]:
    """Query ClinicalTrials.gov REST API v2 for completed Phase II–IV RCTs with posted SAEs updated since `since_date`."""
    collected: List[Dict[str, Any]] = []
    seen_ncts: Set[str] = set()
    page_token: Optional[str] = None

    for _ in range(max_pages):
        params: Dict[str, Any] = {
            "filter.overallStatus": "COMPLETED",
            "aggFilters": "results:with,studyType:int,phase:2 3 4",
            "query.term": (
                f"AREA[DesignAllocation]RANDOMIZED AND NOT AREA[ReferencePMID]MISSING "
                f"AND AREA[LastUpdatePostDate]RANGE[{since_date},MAX]"
            ),
            "fields": CTGOV_PROJECTED_FIELDS,
            "pageSize": 500,
        }
        if page_token:
            params["pageToken"] = page_token

        resp = http_get_with_retries(client, CTGOV_V2_URL, params=params, timeout=45.0, polite_delay_sec=0.10)
        resp.raise_for_status()
        payload = resp.json()
        studies = payload.get("studies") or []
        if not studies:
            break

        for st in studies:
            compact = compact_ctgov_study_for_canonical_hash(st)
            proto = compact.get("protocolSection", {})
            nct = proto.get("identificationModule", {}).get("nctId", "")
            if not nct or nct in seen_ncts:
                continue
            ae = (compact.get("resultsSection") or {}).get("adverseEventsModule") or {}
            if not ae.get("eventGroups"):
                continue
            if not proto.get("outcomesModule", {}).get("primaryOutcomes"):
                continue
            if _has_t5_collision_in_registry_fields(compact):
                continue
            seen_ncts.add(nct)
            collected.append(compact)

        page_token = payload.get("nextPageToken")
        if not page_token:
            break

    return collected


def apply_longitudinal_v_final_update(
    existing_reg_record: Dict[str, Any],
    entry: TrialCohortEntry,
    updated_compact_study: Dict[str, Any],
) -> Tuple[Dict[str, Any], bool]:
    """Refresh `v_final` and `adverse_events_module` from an updated ClinicalTrials.gov v2 study payload
    while strictly preserving the archived `v_baseline` outcomes and SHA-256-verified `_raw_sources[v_baseline_hash]`.

    Returns `(updated_record, changed_bool)`.
    """
    raw_new_json = json.dumps(updated_compact_study, ensure_ascii=False, sort_keys=True)
    new_final_hash = sha256_hex(raw_new_json)
    old_final_hash = existing_reg_record["v_final"]["source_doc_hash"]
    if new_final_hash == old_final_hash:
        return existing_reg_record, False

    rebuilt = build_longitudinal_registry_record(
        entry=entry,
        ct_study=updated_compact_study,
        compare_meta=existing_reg_record.get("compare_ground_truth"),
        compare_sheet_data=None,
        aact_2024_outcomes=None,
        aact_2024_synonyms=existing_reg_record.get("drug_aliases"),
        aact_2022_study=existing_reg_record.get("aact_2022_historical_meta"),
        aact_2023_study=existing_reg_record.get("aact_2023_historical_meta"),
    )

    # Strictly preserve historical v_baseline + its exact raw source document for T1 byte-exact quote verification!
    preserved_baseline = copy.deepcopy(existing_reg_record["v_baseline"])
    if preserved_baseline["source_type"] == "CTGOV_INITIAL_PROTOCOL_RECORD":
        preserved_baseline["source_type"] = "CTGOV_ARCHIVED_PRIOR_SNAPSHOT"
    base_hash = preserved_baseline["source_doc_hash"]
    base_raw_doc = existing_reg_record["_raw_sources"][base_hash]

    rebuilt["v_baseline"] = preserved_baseline
    rebuilt["_raw_sources"][base_hash] = base_raw_doc
    return rebuilt, True


def run_weekly_delta_sync(
    trialglass_root: Optional[Path] = None,
    lookback_days: int = 14,
    since_date: Optional[str] = None,
    max_new_rcts: int = 200,
    refresh_existing: bool = True,
    dry_run: bool = False,
    build_pages: bool = True,
    injected_studies: Optional[List[Dict[str, Any]]] = None,
    injected_active_studies: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Execute an incremental weekly delta-sync and rebuild shards/dataset if new or updated RCTs are verified."""
    root = trialglass_root or Path(__file__).resolve().parents[1]
    raw_dir = root / "data" / "raw"
    chunks_dir = root / "data_corpus" / "seed_chunks"
    legacy_seed = root / "data_corpus" / "verified_real_seed.json.br"

    effective_since = since_date or (
        datetime.now(timezone.utc) - timedelta(days=max(1, lookback_days))
    ).strftime("%Y-%m-%d")

    reload_in_place()
    unpack_verified_seed_bundle_if_needed(raw_dir, chunks_dir, legacy_seed)

    reg_path = raw_dir / "registry_history_raw.json"
    lit_path = raw_dir / "literature_jats_parsed.json"
    meta_path = raw_dir / "aact_provenance_meta.json"

    reg_records: Dict[str, Dict[str, Any]] = json.loads(reg_path.read_text(encoding="utf-8"))
    papers: Dict[str, Dict[str, Any]] = json.loads(lit_path.read_text(encoding="utf-8"))
    prov_meta: Dict[str, Any] = json.loads(meta_path.read_text(encoding="utf-8"))

    entries_by_nct: Dict[str, TrialCohortEntry] = {e.nct_id: e for e in BENCHMARK_COHORT}
    used_pmids: Set[str] = set(papers.keys())

    with httpx.Client(
        timeout=45.0,
        follow_redirects=True,
        headers={"User-Agent": "TrialGlass-OpenScience-WeeklySync/2.0 (https://trialglass.org)"},
    ) as client:
        active_precomp_studies = (
            injected_active_studies
            if injected_active_studies is not None
            else (
                []
                if injected_studies is not None
                else fetch_ctgov_precompletion_active_rct_baselines(client, since_date=effective_since)
            )
        )
        delta_studies = (
            injected_studies
            if injected_studies is not None
            else fetch_ctgov_recent_completed_rct_deltas(client, since_date=effective_since)
        )

        existing_candidates: List[Dict[str, Any]] = []
        new_candidates: List[Tuple[str, Dict[str, Any], List[Dict[str, str]]]] = []

        for compact in delta_studies:
            proto = compact.get("protocolSection", {})
            nct = proto.get("identificationModule", {}).get("nctId", "")
            if not nct:
                continue
            if nct in entries_by_nct:
                if refresh_existing:
                    raw_new_json = json.dumps(compact, ensure_ascii=False, sort_keys=True)
                    if sha256_hex(raw_new_json) != reg_records[nct]["v_final"]["source_doc_hash"]:
                        existing_candidates.append(compact)
                continue

            refs = proto.get("referencesModule", {}).get("references") or []
            sorted_refs = sorted(refs, key=lambda r: 0 if (r.get("type") or "").upper() == "RESULT" else 1)
            valid_refs: List[Dict[str, str]] = []
            seen_p: Set[str] = set()
            for rf in sorted_refs:
                pmid = (rf.get("pmid") or "").strip()
                rtype = (rf.get("type") or "").upper()
                if pmid.isdigit() and pmid not in seen_p and pmid not in used_pmids and rtype in ("RESULT", "DERIVED"):
                    seen_p.add(pmid)
                    valid_refs.append({"pmid": pmid, "type": rtype})
            if valid_refs:
                new_candidates.append((nct, compact, valid_refs[:3]))

        if dry_run:
            return {
                "dry_run": True,
                "since_date": effective_since,
                "ctgov_active_precomp_scanned": len(active_precomp_studies),
                "precompletion_baselines_archived": 0,
                "ctgov_delta_studies_scanned": len(delta_studies),
                "candidate_new_rcts": len(new_candidates),
                "candidate_existing_updates": len(existing_candidates),
                "new_rcts_added": 0,
                "existing_rcts_refreshed": 0,
                "has_changes": False,
                "total_distinct_rcts": len(reg_records),
                "total_publications": len(papers),
            }

        precomp_vault_path = root / "data_corpus" / "precompletion_baselines_vault.json.br"
        archive_today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        precomp_vault, precomp_newly_locked = archive_precompletion_baselines(
            vault_path=precomp_vault_path,
            active_studies=active_precomp_studies,
            archive_date=archive_today,
        )

        existing_refreshed_ncts: List[str] = []
        delta_reg_updates: Dict[str, Dict[str, Any]] = {}
        delta_paper_updates: Dict[str, Dict[str, Any]] = {}
        for compact in existing_candidates:
            nct = compact["protocolSection"]["identificationModule"]["nctId"]
            updated_rec, changed = apply_longitudinal_v_final_update(
                existing_reg_record=reg_records[nct],
                entry=entries_by_nct[nct],
                updated_compact_study=compact,
            )
            if changed:
                reg_records[nct] = updated_rec
                delta_reg_updates[nct] = updated_rec
                existing_refreshed_ncts.append(nct)

        capped_new = new_candidates[: max(0, max_new_rcts)]
        cand_pmids = [rf["pmid"] for _, _, rlist in capped_new for rf in rlist]
        pmcid_map = convert_pmids_to_pmcids(client, cand_pmids) if cand_pmids else {}

        pmcids_to_try = list({pmcid_map[p] for p in cand_pmids if p in pmcid_map})
        s3_xml_map = fetch_pmc_oa_s3_xml_batch(pmcids_to_try, concurrency=16) if pmcids_to_try else {}
        pubmed_meta = (
            fetch_pubmed_metadata_supplement(client, cand_pmids, include_abstract_text=True)
            if cand_pmids
            else {}
        )

        newly_added_entries: List[TrialCohortEntry] = []
        for nct, compact, rlist in capped_new:
            selected_pub: Optional[LinkedPublicationSeed] = None
            selected_paper: Optional[Dict[str, Any]] = None

            # Priority Pass A: Full-Text PMC Open-Access JATS XML
            for rf in rlist:
                pmid = rf["pmid"]
                if pmid in used_pmids or pmid not in pmcid_map:
                    continue
                pmcid = pmcid_map[pmid]
                raw_xml = s3_xml_map.get(pmcid)
                if not raw_xml or nct.upper() not in raw_xml.upper():
                    continue
                try:
                    parsed = parse_jats_article_xml(
                        raw_xml,
                        expected_pmid=pmid,
                        expected_pmcid=pmcid,
                        require_exact_jats_pmid=True,
                    )
                except ValueError:
                    continue
                if (
                    not parsed.get("jats_pmid_verified")
                    or parsed["body_paragraph_count"] < 5
                    or len(parsed["canonical_source_text"]) <= 800
                    or _NON_TRIAL_RESULT_TITLE_RE.search(parsed["title"])
                    or _SUBSTUDY_TITLE_RE.search(parsed["title"])
                    or is_non_trial_primary_publication(parsed, rf["type"])
                    or not _has_clean_t5_free_paper_fields(parsed)
                ):
                    continue
                sup = pubmed_meta.get(pmid, {})
                if not parsed["doi"] and sup.get("doi"):
                    parsed["doi"] = sup["doi"]
                if sup.get("journal"):
                    parsed["journal"] = sup["journal"]
                if not parsed["pub_year"] and sup.get("pub_year"):
                    parsed["pub_year"] = sup["pub_year"]
                parsed["linked_nct_id"] = nct
                parsed["paper_scope"] = "PRIMARY"
                parsed["scope_note"] = f"Weekly delta-sync {rf['type']} Open-Access PMC JATS report verifying {nct}"
                parsed["xml_provider"] = "NIH_NLM_AWS_S3_PMC_OA_CLOUD"
                selected_pub = LinkedPublicationSeed(
                    pmid=pmid,
                    pmcid=pmcid,
                    paper_scope="PRIMARY",
                    scope_note=parsed["scope_note"],
                    text_tier="FULLTEXT_PMC_JATS_XML",
                )
                selected_paper = parsed
                break

            # Priority Pass B: Verified NLM PubMed Structured XML Abstract
            if selected_pub is None:
                for rf in rlist:
                    pmid = rf["pmid"]
                    if pmid in used_pmids:
                        continue
                    pmeta = pubmed_meta.get(pmid)
                    if not pmeta:
                        continue
                    abs_txt = (pmeta.get("abstract_text") or "").strip()
                    title_txt = (pmeta.get("title") or "").strip()
                    if len(abs_txt) < 240 or len(title_txt) < 20:
                        continue
                    if (
                        _NON_TRIAL_RESULT_TITLE_RE.search(title_txt)
                        or _SUBSTUDY_TITLE_RE.search(title_txt)
                        or is_non_trial_primary_publication(pmeta, rf["type"])
                    ):
                        continue
                    db_ncts = set(pmeta.get("databank_ncts") or [])
                    if not ((nct in db_ncts) or (nct.upper() in abs_txt.upper()) or (rf["type"] == "RESULT")):
                        continue
                    pmcid_opt = pmcid_map.get(pmid, "")
                    scope_note = f"Weekly delta-sync {rf['type']} NLM PubMed structured XML report for {nct}"
                    abs_doc = build_pubmed_structured_abstract_paper(
                        pmid=pmid,
                        pmcid=pmcid_opt,
                        pmeta=pmeta,
                        linked_nct_id=nct,
                        paper_scope="PRIMARY",
                        scope_note=scope_note,
                    )
                    if DEFAMATION_BANLIST_REGEX.search(abs_doc["canonical_source_text"]) is not None:
                        continue
                    if not _has_clean_t5_free_paper_fields(abs_doc):
                        continue
                    selected_pub = LinkedPublicationSeed(
                        pmid=pmid,
                        pmcid=pmcid_opt,
                        paper_scope="PRIMARY",
                        scope_note=scope_note,
                        text_tier="PUBMED_STRUCTURED_ABSTRACT",
                    )
                    selected_paper = abs_doc
                    break

            if selected_pub is None or selected_paper is None:
                continue

            aliases, cond_plain = _extract_drug_aliases_and_condition(compact)
            new_entry = TrialCohortEntry(
                nct_id=nct,
                cohort_source="CTTI_AACT",
                drug_aliases=aliases,
                condition_plain=cond_plain,
                historical_archive_url=f"https://clinicaltrials.gov/study/{nct}",
                publications=[selected_pub],
            )
            new_reg = build_longitudinal_registry_record(
                entry=new_entry,
                ct_study=compact,
                compare_meta=None,
                compare_sheet_data=None,
            )
            # B1: Attach locked pre-completion baseline from `precompletion_baselines_vault` if captured prior to completion;
            # otherwise explicitly label `POST_COMPLETION_ARCHIVE_ONLY` so post-completion-only snapshots are never endorsed as pre-registered!
            archived_pre = precomp_vault.get(nct)
            if archived_pre and archived_pre.get("raw_protocol_json"):
                pre_raw = archived_pre["raw_protocol_json"]
                pre_hash = archived_pre["source_doc_hash"]
                pre_prim = [
                    {
                        "outcome_type": "PRIMARY",
                        "measure": o.get("measure", ""),
                        "description": o.get("description", ""),
                        "time_frame": o.get("timeFrame", ""),
                        "verbatim_quote": o.get("measure", "") if o.get("measure", "") in pre_raw else json.dumps(o.get("measure", ""), ensure_ascii=False)[1:-1],
                        "source_doc_hash": pre_hash,
                    }
                    for o in (archived_pre.get("primary_outcomes") or [])
                    if o.get("measure")
                ]
                if pre_prim:
                    new_reg["v_baseline"] = {
                        "snapshot_date": archived_pre.get("baseline_update_submitted_date") or archived_pre["first_archived_date"],
                        "source_type": "PROSPECTIVE_PRECOMPLETION_VAULT",
                        "source_doc_hash": pre_hash,
                        "primary_outcomes": pre_prim,
                        "secondary_outcomes": new_reg["v_baseline"].get("secondary_outcomes", []),
                    }
                    new_reg["_raw_sources"][pre_hash] = pre_raw
                    new_reg["registration_timing_class"] = "PRE_COMPLETION_ARCHIVED"
                    amends = archived_pre.get("precompletion_amendments") or []
                    if amends:
                        new_reg["has_precomp_aact_amendment"] = True
                        new_reg["precomp_amendment_date"] = amends[-1].get("amended_date")
                        new_reg["documented_pre_unblinding_sap"] = True
                        new_reg["documented_amendment_date"] = amends[-1].get("amended_date")
                else:
                    new_reg["registration_timing_class"] = "POST_COMPLETION_ARCHIVE_ONLY"
            else:
                new_reg["registration_timing_class"] = "POST_COMPLETION_ARCHIVE_ONLY"

            used_pmids.add(selected_pub.pmid)
            reg_records[nct] = new_reg
            papers[selected_pub.pmid] = selected_paper
            delta_reg_updates[nct] = new_reg
            delta_paper_updates[selected_pub.pmid] = selected_paper
            newly_added_entries.append(new_entry)

    has_changes = bool(newly_added_entries or existing_refreshed_ncts or precomp_newly_locked > 0)
    delta_file_written: Optional[str] = None
    if newly_added_entries or existing_refreshed_ncts:
        curated_ncts = {e.nct_id for e in CURATED_28_COHORT}
        existing_expanded = (
            [entry_from_dict(it) for it in json.loads(EXPANDED_MANIFEST_PATH.read_text(encoding="utf-8"))]
            if EXPANDED_MANIFEST_PATH.exists()
            else []
        )
        merged_expanded_by_nct = {
            e.nct_id: e for e in [*existing_expanded, *newly_added_entries] if e.nct_id not in curated_ncts
        }
        sorted_expanded = [merged_expanded_by_nct[k] for k in sorted(merged_expanded_by_nct.keys())]
        EXPANDED_MANIFEST_PATH.write_text(
            json.dumps(serialize_cohort_entries(sorted_expanded), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        reload_in_place(EXPANDED_MANIFEST_PATH)

        sync_ts = datetime.now(timezone.utc)
        sync_iso = sync_ts.strftime("%Y-%m-%dT%H:%M:%SZ")
        delta_tag = sync_ts.strftime("%Y%m%d_%H%M%S")
        prov_updates = {
            "cohort_nct_count": len(reg_records),
            "last_weekly_delta_sync_utc": sync_iso,
        }
        prov_meta.update(prov_updates)
        reg_path.write_text(json.dumps(reg_records, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        lit_path.write_text(json.dumps(papers, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        meta_path.write_text(json.dumps(prov_meta, ensure_ascii=False, indent=2), encoding="utf-8")

        deltas_dir = root / "data_corpus" / "seed_deltas"
        dpath = write_additive_seed_delta(
            deltas_dir=deltas_dir,
            delta_tag=delta_tag,
            reg_updates=delta_reg_updates,
            paper_updates=delta_paper_updates,
            prov_meta_updates=prov_updates,
        )
        delta_file_written = dpath.name
        applied_marker = raw_dir / ".applied_seed_deltas.json"
        existing_applied = set(json.loads(applied_marker.read_text(encoding="utf-8"))) if applied_marker.is_file() else set()
        existing_applied.add(dpath.name)
        applied_marker.write_text(json.dumps(sorted(existing_applied), indent=2), encoding="utf-8")

        # Keep base 98.5 MB seed_chunks/ immutable (`repack_seed=False`) to prevent .git binary bloat!
        run_full_pipeline(trialglass_root=root, refresh_live=False, repack_seed=False)
        if build_pages:
            build_cloudflare_pages_dist(root)

    summary = {
        "dry_run": False,
        "since_date": effective_since,
        "ctgov_active_precomp_scanned": len(active_precomp_studies),
        "precompletion_baselines_archived": precomp_newly_locked,
        "ctgov_delta_studies_scanned": len(delta_studies),
        "new_rcts_added": len(newly_added_entries),
        "new_nct_ids": [e.nct_id for e in newly_added_entries],
        "existing_rcts_refreshed": len(existing_refreshed_ncts),
        "refreshed_nct_ids": existing_refreshed_ncts,
        "additive_seed_delta_file": delta_file_written,
        "has_changes": has_changes,
        "total_distinct_rcts": len(reg_records),
        "total_publications": len(papers),
    }
    (raw_dir / "latest_weekly_delta_sync.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return summary


def _write_github_output(github_output_path: Path, summary: Dict[str, Any]) -> None:
    lines = [
        f"has_changes={'true' if summary['has_changes'] else 'false'}",
        f"precompletion_baselines_archived={summary.get('precompletion_baselines_archived', 0)}",
        f"new_rcts_added={summary['new_rcts_added']}",
        f"existing_rcts_refreshed={summary['existing_rcts_refreshed']}",
        f"total_distinct_rcts={summary['total_distinct_rcts']}",
        f"total_publications={summary['total_publications']}",
        f"since_date={summary['since_date']}",
    ]
    with github_output_path.open("a", encoding="utf-8") as fh:
        for ln in lines:
            fh.write(ln + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Incremental Weekly ClinicalTrials.gov + PMC Delta-Sync")
    parser.add_argument("--lookback-days", type=int, default=14, help="Rolling lookback window in days (default: 14)")
    parser.add_argument("--since-date", type=str, default=None, help="Explicit YYYY-MM-DD floor overriding --lookback-days")
    parser.add_argument("--max-new-rcts", type=int, default=200, help="Max new RCTs to ingest per weekly tick")
    parser.add_argument("--no-refresh-existing", action="store_true", help="Skip v_final refresh on existing tracked NCTs")
    parser.add_argument("--dry-run", action="store_true", help="Poll ClinicalTrials.gov v2 delta counts without mutating files")
    parser.add_argument("--skip-pages-dist", action="store_true", help="Skip rebuilding pages_dist/ after shard compile")
    parser.add_argument("--github-output", type=str, default=None, help="Path to $GITHUB_OUTPUT file for CI outputs")
    args = parser.parse_args()

    result = run_weekly_delta_sync(
        lookback_days=args.lookback_days,
        since_date=args.since_date,
        max_new_rcts=args.max_new_rcts,
        refresh_existing=not args.no_refresh_existing,
        dry_run=args.dry_run,
        build_pages=not args.skip_pages_dist,
    )
    if args.github_output:
        _write_github_output(Path(args.github_output), result)
    print(json.dumps(result, indent=2))
