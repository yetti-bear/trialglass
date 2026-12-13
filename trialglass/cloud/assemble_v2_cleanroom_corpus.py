"""Assemble the deterministic, offline-reproducible `TrialGlass` `v2.0.0` Cleanroom Corpus (`B1`–`B7`, `M8`).

Combines Phase 1 (118-month BigQuery `design_outcomes.txt` + `milestones.txt` + `drop_withdrawals.txt` + NIH S3 metadata)
and Phase 2 (`gemini-3.5-flash-lite` + `gemini-4-hydrogen` + `gemini-4-neon` Batch extractions) into:
1. `trialglass/data_corpus/modern_compare_10000_manifest.json` (`0` overlap between 2017-2026 Census and COMPare-49 Dev Set)
2. `trialglass/data/raw/registry_history_raw.json` (`compare_ground_truth: None`, `registration_timing_class`, `B3` flow counts)
3. `trialglass/data/raw/literature_jats_parsed.json` (`B6` cleanroom: non-`CC-BY`/`CC0` articles store ONLY `<=300`-char verified quotes!)
4. `trialglass/data/raw/compare_49_benchmark_corpus.json` (`B2` self-contained without `checkpoints/`, `B6` cleanroom quotes on non-`CC-BY`/`CC0`!)
5. `trialglass/data/raw/aact_provenance_meta.json` (deterministic `census_cutoff_date: "2026-12-13"`)
6. Repacks `trialglass/data_corpus/seed_chunks/` (`<20 MiB` per chunk) and executes `run_full_pipeline()` end-to-end.
"""

from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from trialglass.pipeline.cohort_manifest import (
    BENCHMARK_COHORT,
    CURATED_28_COHORT,
    EXPANDED_MANIFEST_PATH,
    LinkedPublicationSeed,
    TrialCohortEntry,
    reload_in_place,
    serialize_cohort_entries,
)
from trialglass.pipeline.consort_5element_differ import (
    DEFAMATION_BANLIST_REGEX,
    extract_published_primary_outcome,
    verify_byte_exact_quote,
)
from trialglass.pipeline.discover_corpus import _extract_drug_aliases_and_condition
from trialglass.pipeline.run_pipeline import (
    pack_verified_seed_bundle,
    run_full_pipeline,
    unpack_verified_seed_bundle_if_needed,
)
from trialglass.pipeline.sae_integer_auditor import extract_publication_harms
from .run_phase2_vertex_batch import (
    _format_baseline_source_block,
    _format_v_final_source_block,
    build_bounded_publication_prompt_slice,
    build_cleanroom_paper_record,
    snap_or_fallback_exact_quote,
    verify_and_normalize_5element_list,
)


def _sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sanitize_t5_text(s: str) -> str:
    if not s or DEFAMATION_BANLIST_REGEX.search(s) is None:
        return s
    return DEFAMATION_BANLIST_REGEX.sub("[term]", s)


def _sanitize_t5_obj(obj: Any) -> Any:
    if isinstance(obj, str):
        return _sanitize_t5_text(obj)
    if isinstance(obj, list):
        return [_sanitize_t5_obj(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _sanitize_t5_obj(v) for k, v in obj.items()}
    return obj


def _ensure_min25_quote_in_raw(measure: str, raw_doc: str) -> str:
    """Guarantee a `25..300`-char byte-exact substring of `raw_doc` covering `measure` (`T1` & `B2`)."""
    q, _ = snap_or_fallback_exact_quote(
        measure,
        raw_doc,
        keyword_hints=("measure", "primary", "outcome", "time_frame"),
        min_len=25,
        max_len=300,
    )
    verify_byte_exact_quote(q, raw_doc)
    return q


def assemble_v2_cleanroom_corpus_and_compile(trialglass_root: Optional[Path] = None) -> Dict[str, Any]:
    root = trialglass_root or Path(__file__).resolve().parents[1]
    raw_dir = root / "data" / "raw"
    ckpt_dir = raw_dir / "checkpoints"
    corpus_dir = root / "data_corpus"
    chunks_dir = corpus_dir / "seed_chunks"

    # Hydrate existing baseline files first so openfda_drug_labels.json & compare_49_benchmark_corpus.json are present
    unpack_verified_seed_bundle_if_needed(raw_dir, chunks_dir, corpus_dir / "verified_real_seed.json.br")

    old_reg: Dict[str, Dict[str, Any]] = (
        json.loads((raw_dir / "registry_history_raw.json").read_text(encoding="utf-8"))
        if (raw_dir / "registry_history_raw.json").is_file()
        else {}
    )
    old_lit: Dict[str, Dict[str, Any]] = (
        json.loads((raw_dir / "literature_jats_parsed.json").read_text(encoding="utf-8"))
        if (raw_dir / "literature_jats_parsed.json").is_file()
        else {}
    )
    old_meta: Dict[str, Any] = (
        json.loads((raw_dir / "aact_provenance_meta.json").read_text(encoding="utf-8"))
        if (raw_dir / "aact_provenance_meta.json").is_file()
        else {}
    )
    raw_comp49_ephemeral = ckpt_dir / "compare_49_raw_ephemeral.json"
    comp49_source_path = raw_comp49_ephemeral if raw_comp49_ephemeral.is_file() else (raw_dir / "compare_49_benchmark_corpus.json")
    comp49_data: Dict[str, Any] = json.loads(comp49_source_path.read_text(encoding="utf-8"))
    flow_diagram: Dict[str, Any] = json.loads((corpus_dir / "cohort_flow_diagram.json").read_text(encoding="utf-8"))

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

    ephemeral_jats: Dict[str, Dict[str, Any]] = {}
    eph_gz = ckpt_dir / "census_pmc_jats_ephemeral.jsonl.gz"
    if eph_gz.is_file():
        with gzip.open(eph_gz, "rt", encoding="utf-8") as gz:
            for ln in gz:
                if ln.strip():
                    j = json.loads(ln)
                    ephemeral_jats[j["pmid"]] = j

    with gzip.open(ckpt_dir / "vertex_batch_verified_extractions_v2.json.gz", "rt", encoding="utf-8") as gz:
        batch_payload = json.load(gz)

    verified_pubs_by_nct: Dict[str, List[Dict[str, Any]]] = batch_payload["verified_pubs_by_nct"]
    stage_b_results: Dict[str, Dict[str, Any]] = batch_payload["stage_b_results"]

    # 1. Build clean `modern_compare_10000_manifest.json` from 2017-2026 Census RCTs (0 COMPare-49 overlap)
    curated_by_nct = {e.nct_id: e for e in CURATED_28_COHORT}
    curated_pmids = {p.pmid for e in CURATED_28_COHORT for p in e.publications}
    comp49_ncts = set(comp49_data["trials"].keys())

    expanded_entries: List[TrialCohortEntry] = []
    pub_meta_by_pmid: Dict[str, Dict[str, Any]] = {}

    for nct, plist in sorted(verified_pubs_by_nct.items()):
        for p in plist:
            p_clean = _sanitize_t5_obj(p)
            pub_meta_by_pmid[p_clean["pmid"]] = p_clean
            pub_meta_by_pmid[f"{nct}:{p_clean['pmid']}"] = p_clean
        if nct in curated_by_nct or nct in comp49_ncts:
            continue
        ct_st_raw = ct_studies.get(nct)
        if not ct_st_raw:
            continue
        ct_st = _sanitize_t5_obj(ct_st_raw)
        ct_studies[nct] = ct_st
        seeds: List[LinkedPublicationSeed] = []
        seen_for_nct: Set[str] = set()
        for p in plist:
            pmid = str(p["pmid"])
            if pmid in seen_for_nct:
                continue
            seen_for_nct.add(pmid)
            seeds.append(
                LinkedPublicationSeed(
                    pmid=pmid,
                    pmcid=str(p.get("pmcid") or ""),
                    paper_scope=str(p.get("final_paper_scope", "PRIMARY")),
                    scope_note=f"2017-2026 U.S. Federal Randomized Census ({p.get('link_source', 'VERIFIED')})",
                    text_tier=str(p.get("resolved_text_tier", "PUBMED_STRUCTURED_ABSTRACT")),
                )
            )
        if not seeds or seeds[0].paper_scope != "PRIMARY":
            continue
        aliases, cond_plain = _extract_drug_aliases_and_condition(ct_st)
        expanded_entries.append(
            TrialCohortEntry(
                nct_id=nct,
                cohort_source="CENSUS_2017_2026",
                drug_aliases=[_sanitize_t5_text(a) for a in aliases],
                condition_plain=_sanitize_t5_text(cond_plain),
                historical_archive_url=f"https://clinicaltrials.gov/study/{nct}",
                publications=seeds,
            )
        )

    EXPANDED_MANIFEST_PATH.write_text(
        json.dumps(serialize_cohort_entries(expanded_entries), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    reload_in_place(EXPANDED_MANIFEST_PATH)
    print(f"[assemble-v2] Reloaded BENCHMARK_COHORT: {len(BENCHMARK_COHORT):,} distinct RCTs", flush=True)

    # 2. Build `registry_history_raw.json` & cleanroom `literature_jats_parsed.json`
    new_reg_records: Dict[str, Dict[str, Any]] = {}
    new_papers: Dict[str, Dict[str, Any]] = {}

    for entry in BENCHMARK_COHORT:
        nct = entry.nct_id
        bq_row = bq_ledger.get(nct)
        ct_st = ct_studies.get(nct)
        if ct_st is None and nct in old_reg:
            old_fin_hash = old_reg[nct]["v_final"]["source_doc_hash"]
            raw_fin_src = old_reg[nct]["_raw_sources"][old_fin_hash]
            brace_idx = raw_fin_src.find("{")
            if brace_idx != -1:
                ct_st = json.loads(raw_fin_src[brace_idx:])
        if ct_st is None and (ckpt_dir / "ctgov_v2_studies_cache.json").is_file():
            ct_cache_fallback = json.loads((ckpt_dir / "ctgov_v2_studies_cache.json").read_text(encoding="utf-8"))
            ct_st = ct_cache_fallback.get(nct)
        if ct_st is None:
            raise RuntimeError(f"Missing ClinicalTrials.gov study JSON for {nct}")

        proto = ct_st.get("protocolSection") or {}
        ident = proto.get("identificationModule") or {}
        stat = proto.get("statusModule") or {}
        spons = proto.get("sponsorCollaboratorsModule") or {}
        cond_mod = proto.get("conditionsModule") or {}
        design_mod = proto.get("designModule") or {}
        arms_mod = proto.get("armsInterventionsModule") or {}

        # Build [SOURCE_V_BASELINE] & [SOURCE_V_FINAL]
        if entry.documented_v_baseline_measure and nct in old_reg:
            # Preserve documented pre-unblinding SAP archival baseline (e.g., NCT04280705 ACTT-1)
            rec_copy = dict(old_reg[nct])
            rec_copy["cohort_source"] = entry.cohort_source
            rec_copy["compare_ground_truth"] = None
            rec_copy["registration_timing_class"] = "PRE_COMPLETION_ARCHIVED"
            if bq_row:
                rec_copy["unique_flow_participants"] = int(bq_row.get("unique_flow_participants") or 0)
                rec_copy["enrollment_count"] = int(bq_row.get("enrollment_count") or 0)
                rec_copy["flow_withdrawal_deaths"] = bq_row.get("flow_withdrawal_deaths")
            # Ensure >=25-char quotes in v_baseline & v_final
            for side in ("v_baseline", "v_final"):
                shash = rec_copy[side]["source_doc_hash"]
                sraw = rec_copy["_raw_sources"][shash]
                for o_it in rec_copy[side]["primary_outcomes"]:
                    o_it["verbatim_quote"] = _ensure_min25_quote_in_raw(o_it["verbatim_quote"], sraw)
            new_reg_records[nct] = rec_copy
        elif entry.cohort_source in ("OXFORD_COMPARE_DEV_SET", "LANDMARK_REFERENCE_DEV") and nct in old_reg:
            rec_copy = dict(old_reg[nct])
            rec_copy["cohort_source"] = entry.cohort_source
            rec_copy["compare_ground_truth"] = None
            rec_copy["registration_timing_class"] = "PRE_COMPLETION_ARCHIVED"
            for side in ("v_baseline", "v_final"):
                shash = rec_copy[side]["source_doc_hash"]
                sraw = rec_copy["_raw_sources"][shash]
                for o_it in rec_copy[side]["primary_outcomes"]:
                    o_it["verbatim_quote"] = _ensure_min25_quote_in_raw(o_it["verbatim_quote"], sraw)
            new_reg_records[nct] = rec_copy
        else:
            ct_st = _sanitize_t5_obj(ct_st)
            bq_row_clean = _sanitize_t5_obj(bq_row) if bq_row else None
            v_base_blk, base_snap_dt, base_src_type = _format_baseline_source_block(bq_row_clean, ct_st)
            v_fin_blk, fin_snap_dt = _format_v_final_source_block(ct_st)
            v_base_blk = _sanitize_t5_text(v_base_blk)
            v_fin_blk = _sanitize_t5_text(v_fin_blk)
            # Also keep compact ct_st JSON as v_final raw source when needed by weekly_delta_sync
            raw_ct_json = json.dumps(ct_st, ensure_ascii=False, sort_keys=True)
            v_fin_combined = v_fin_blk + "\n" + raw_ct_json
            base_hash = _sha256_hex(v_base_blk)
            fin_hash = _sha256_hex(v_fin_combined)

            prim_pmid = entry.publications[0].pmid
            sb = _sanitize_t5_obj(
                stage_b_results.get(f"CENSUS:{nct}:{prim_pmid}") or stage_b_results.get(f"COMP49:{nct}:{prim_pmid}") or {}
            )
            vb_5list, _, _ = verify_and_normalize_5element_list(sb.get("v_baseline_outcomes"), v_base_blk, base_hash)
            vf_5list, _, _ = verify_and_normalize_5element_list(
                sb.get("v_final_outcomes") or sb.get("v_baseline_outcomes"),
                v_fin_combined,
                fin_hash,
            )

            v_base_prim = [
                {
                    "outcome_type": "PRIMARY",
                    "measure": x["specific_measurement"],
                    "description": "",
                    "time_frame": x["time_point"],
                    "verbatim_quote": x["verbatim_quote"],
                    "source_doc_hash": base_hash,
                    "verified_5elements": x,
                }
                for x in vb_5list
            ]
            v_fin_prim = [
                {
                    "outcome_type": "PRIMARY",
                    "measure": x["specific_measurement"],
                    "description": "",
                    "time_frame": x["time_point"],
                    "verbatim_quote": x["verbatim_quote"],
                    "source_doc_hash": fin_hash,
                    "verified_5elements": x,
                }
                for x in vf_5list
            ]

            timing_cls = (bq_row or {}).get("registration_timing_class") or "POST_COMPLETION_ARCHIVE_ONLY"
            interventions = [
                {"type": iv.get("type", ""), "name": iv.get("name", "")}
                for iv in (arms_mod.get("interventions") or [])
                if iv.get("name")
            ]

            new_reg_records[nct] = {
                "nct_id": nct,
                "brief_title": ident.get("briefTitle", ""),
                "official_title": ident.get("officialTitle", ""),
                "lead_sponsor": (spons.get("leadSponsor") or {}).get("name", ""),
                "phases": design_mod.get("phases") or [],
                "conditions": cond_mod.get("conditions") or [],
                "condition_plain": entry.condition_plain or ", ".join((cond_mod.get("conditions") or [])[:2]),
                "drug_aliases": entry.drug_aliases[:12],
                "interventions": interventions,
                "study_first_submitted_date": stat.get("studyFirstSubmitDate", ""),
                "start_date": (stat.get("startDateStruct") or {}).get("date", ""),
                "primary_completion_date": (stat.get("primaryCompletionDateStruct") or {}).get("date", ""),
                "last_update_submitted_date": fin_snap_dt,
                "registration_timing_class": timing_cls,
                "has_precomp_aact_amendment": bool((bq_row or {}).get("has_precomp_amendment")),
                "precomp_amendment_date": (bq_row or {}).get("latest_precomp_snapshot_date")
                if bool((bq_row or {}).get("has_precomp_amendment"))
                else None,
                "unique_flow_participants": int((bq_row or {}).get("unique_flow_participants") or 0),
                "enrollment_count": int((bq_row or {}).get("enrollment_count") or 0),
                "flow_withdrawal_deaths": (bq_row or {}).get("flow_withdrawal_deaths"),
                "documented_amendment_date": entry.documented_amendment_date,
                "documented_pre_unblinding_sap": entry.documented_pre_unblinding_sap,
                "documented_sap_citation": entry.documented_sap_citation,
                "historical_archive_url": entry.historical_archive_url or f"https://clinicaltrials.gov/study/{nct}",
                "cohort_source": entry.cohort_source,
                "compare_ground_truth": None,
                "v_baseline": {
                    "snapshot_date": base_snap_dt,
                    "source_type": base_src_type,
                    "source_doc_hash": base_hash,
                    "primary_outcomes": v_base_prim,
                    "secondary_outcomes": [],
                },
                "v_final": {
                    "snapshot_date": fin_snap_dt,
                    "source_type": "CTGOV_REST_API_V2",
                    "source_doc_hash": fin_hash,
                    "primary_outcomes": v_fin_prim,
                    "secondary_outcomes": [],
                },
                "adverse_events_module": (ct_st.get("resultsSection") or {}).get("adverseEventsModule") or {},
                "_raw_sources": {
                    base_hash: v_base_blk,
                    fin_hash: v_fin_combined,
                },
            }

        # Build cleanroom paper records (`B6`) for every linked publication of `entry`
        for pub in entry.publications:
            pmid = pub.pmid
            sb_pub = _sanitize_t5_obj(
                stage_b_results.get(f"CENSUS:{nct}:{pmid}") or stage_b_results.get(f"COMP49:{nct}:{pmid}")
            )
            p_meta = pub_meta_by_pmid.get(f"{nct}:{pmid}") or pub_meta_by_pmid.get(pmid)
            jats_doc_raw = ephemeral_jats.get(pmid)
            jats_doc = _sanitize_t5_obj(jats_doc_raw) if jats_doc_raw is not None else None

            if p_meta is not None:
                sb_pub = sb_pub or {}
                pslice, uhash = build_bounded_publication_prompt_slice(p_meta, jats_doc)
                pslice = _sanitize_t5_text(pslice)
                vp_5list, _, _ = verify_and_normalize_5element_list(
                    sb_pub.get("published_primary_outcomes"),
                    pslice,
                    uhash,
                )
                quotes_to_keep = [x["verbatim_quote"] for x in vp_5list]

                verified_sae_list: List[Dict[str, Any]] = []
                abstract_has_num = False
                for m in (sb_pub.get("publication_sae_mentions") or [])[:12]:
                    if not isinstance(m, dict):
                        continue
                    cnt = m.get("participants_with_sae")
                    if not isinstance(cnt, int) or cnt < 0:
                        continue
                    qx, ok_q = snap_or_fallback_exact_quote(
                        m.get("verbatim_quote"),
                        pslice,
                        keyword_hints=("serious adverse", "adverse event", "safety", "death"),
                    )
                    if not ok_q or (cnt > 0 and str(cnt) not in qx):
                        continue
                    if DEFAMATION_BANLIST_REGEX.search(qx):
                        continue
                    quotes_to_keep.append(qx)
                    if bool(m.get("mentioned_in_abstract")):
                        abstract_has_num = True
                    verified_sae_list.append(
                        {
                            "arm_label": str(m.get("arm_label") or "")[:80],
                            "event_category": str(m.get("event_category") or "OTHER_SAFETY_NOTE").upper(),
                            "participants_with_sae": cnt,
                            "arm_denominator": m.get("arm_denominator") if isinstance(m.get("arm_denominator"), int) else None,
                            "is_total_summary_across_arms": bool(m.get("is_total_summary_across_arms")),
                            "mentioned_in_abstract": bool(m.get("mentioned_in_abstract")),
                            "verbatim_quote": qx,
                        }
                    )

                safety_q, _ = snap_or_fallback_exact_quote(
                    (verified_sae_list[0]["verbatim_quote"] if verified_sae_list else None)
                    or sb_pub.get("publication_safety_verbatim_quote"),
                    pslice,
                    keyword_hints=("serious adverse", "adverse event", "safety", "death", "patients"),
                )
                quotes_to_keep.append(safety_q)

                sap_q: Optional[str] = None
                if bool(
                    sb_pub.get("documented_pre_unblinding_sap_amendment")
                    or sb_pub.get("has_documented_pre_unblinding_sap_amendment")
                ) and sb_pub.get("sap_amendment_verbatim_quote"):
                    sq_cand, ok_sap = snap_or_fallback_exact_quote(
                        sb_pub.get("sap_amendment_verbatim_quote"),
                        pslice,
                        keyword_hints=("amend", "unblinding", "protocol", "statistical analysis"),
                    )
                    if ok_sap and DEFAMATION_BANLIST_REGEX.search(sq_cand) is None:
                        sap_q = sq_cand
                        quotes_to_keep.append(sap_q)

                clean_rec = build_cleanroom_paper_record(
                    pub_meta=p_meta,
                    jats_doc=jats_doc,
                    verified_quotes_to_retain=quotes_to_keep,
                    upstream_doc_hash=uhash,
                )
                for vp_it in vp_5list:
                    vp_it["source_doc_hash"] = clean_rec["source_doc_hash"]
                    verify_byte_exact_quote(vp_it["verbatim_quote"], clean_rec["canonical_source_text"])
                verify_byte_exact_quote(safety_q, clean_rec["canonical_source_text"])

                clean_rec["linked_nct_id"] = nct
                clean_rec["paper_scope"] = pub.paper_scope
                clean_rec["stage_a_class"] = p_meta.get("stage_a_class", "PRIMARY_TRIAL_RESULTS")
                clean_rec["scope_note"] = pub.scope_note
                clean_rec["verified_published_primaries"] = vp_5list
                clean_rec["verified_sae_mentions"] = verified_sae_list
                clean_rec["verified_abstract_has_numeric_sae"] = abstract_has_num
                clean_rec["verified_safety_time_frame"] = " ".join(
                    str(sb_pub.get("publication_safety_time_frame") or "").split()
                )[:120]
                clean_rec["verified_safety_quote"] = safety_q
                clean_rec["verified_sap_amendment_quote"] = sap_q
                if pmid not in new_papers:
                    new_papers[pmid] = clean_rec
                else:
                    new_papers[f"{nct}:{pmid}"] = clean_rec
            elif pmid in old_lit:
                # Fail-closed B6 cleanroom quote-only policy on ALL legacy curated / COMPare records lacking NIH S3 manifest!
                orig_p = dict(old_lit[pmid])
                lic_old = "CUSTOM_OR_UNVERIFIED_LEGACY_QUOTE_ONLY"
                p_out = extract_published_primary_outcome(orig_p)
                h_out = extract_publication_harms(orig_p)
                q1, _ = snap_or_fallback_exact_quote(p_out["verbatim_quote"], orig_p["canonical_source_text"])
                q2, _ = snap_or_fallback_exact_quote(h_out["verbatim_quote"], orig_p["canonical_source_text"])
                clean_old = build_cleanroom_paper_record(
                    pub_meta={
                        "pmid": pmid,
                        "pmcid": orig_p.get("pmcid", ""),
                        "doi": orig_p.get("doi", ""),
                        "title": orig_p.get("title", ""),
                        "journal": orig_p.get("journal", ""),
                        "pub_year": orig_p.get("pub_year", ""),
                        "authors": orig_p.get("authors", []),
                        "nih_license_code": lic_old,
                        "resolved_text_tier": orig_p.get("text_tier", "FULLTEXT_PMC_JATS_XML"),
                    },
                    jats_doc=None,
                    verified_quotes_to_retain=[q1, q2],
                    upstream_doc_hash=orig_p["source_doc_hash"],
                )
                clean_old["linked_nct_id"] = nct
                clean_old["paper_scope"] = pub.paper_scope
                clean_old["scope_note"] = pub.scope_note
                clean_old["verified_safety_quote"] = q2
                clean_old["verified_safety_time_frame"] = h_out.get("publication_time_frame", "")
                clean_old["verified_abstract_has_numeric_sae"] = h_out.get("abstract_has_numeric_sae_count", False)
                clean_old["verified_sae_mentions"] = (
                    [
                        {
                            "arm_label": "Reported total",
                            "event_category": "ALL_CAUSE_SAE",
                            "participants_with_sae": int(h_out["publication_sae_total"]),
                            "arm_denominator": h_out.get("publication_denominator"),
                            "is_total_summary_across_arms": True,
                            "mentioned_in_abstract": bool(h_out.get("abstract_has_numeric_sae_count")),
                            "verbatim_quote": q2,
                        }
                    ]
                    if isinstance(h_out.get("publication_sae_total"), int)
                    and re.search(rf"(?<!\d){int(h_out['publication_sae_total'])}(?!\d)", re.sub(r"(?<=\d),(?=\d{3}\b)", "", q2)) is not None
                    else []
                )
                new_papers[pmid] = clean_old
            else:
                raise RuntimeError(f"Missing literature record for PMID:{pmid} ({nct})")

    # 3. Apply B6 cleanroom quote-only pruning & B2 self-containment to `compare_49_benchmark_corpus.json`!
    aact_2024_ckpt = (
        json.loads((ckpt_dir / "zenodo_13984069_outcomes_index.json").read_text(encoding="utf-8")).get("outcomes_by_nct", {})
        if (ckpt_dir / "zenodo_13984069_outcomes_index.json").is_file()
        else {}
    )
    aact_2022_ckpt = (
        json.loads((ckpt_dir / "zenodo_10091147_studies_index.json").read_text(encoding="utf-8")).get("studies_by_nct", {})
        if (ckpt_dir / "zenodo_10091147_studies_index.json").is_file()
        else {}
    )
    ct_ckpt = (
        json.loads((ckpt_dir / "ctgov_v2_studies_cache.json").read_text(encoding="utf-8"))
        if (ckpt_dir / "ctgov_v2_studies_cache.json").is_file()
        else {}
    )
    sheets_ckpt = (
        json.loads((ckpt_dir / "compare_49_coding_sheets.json").read_text(encoding="utf-8"))
        if (ckpt_dir / "compare_49_coding_sheets.json").is_file()
        else {}
    )

    for nct_c, citem in comp49_data["trials"].items():
        if not citem.get("ct_study_compact") and nct_c in ct_ckpt:
            citem["ct_study_compact"] = ct_ckpt[nct_c]
        if not (citem.get("coding_sheet") or {}).get("raw_csv") and nct_c in sheets_ckpt:
            citem["coding_sheet"] = sheets_ckpt[nct_c]
        if nct_c in aact_2024_ckpt:
            citem["aact_2024_outcomes"] = aact_2024_ckpt[nct_c]
        if nct_c in aact_2022_ckpt:
            citem["aact_2022_study"] = aact_2022_ckpt[nct_c]

        citem["ct_study_compact"] = _sanitize_t5_obj(citem.get("ct_study_compact") or {})
        cs_obj = _sanitize_t5_obj(citem.get("coding_sheet") or {})
        citem["coding_sheet"] = cs_obj
        if cs_obj.get("accessible") and cs_obj.get("raw_csv"):
            rcsv = cs_obj["raw_csv"]
            for bo in cs_obj.get("baseline_outcomes") or []:
                bo["verbatim_quote"] = _ensure_min25_quote_in_raw(bo.get("verbatim_quote") or bo.get("measure", ""), rcsv)

        # Attach Phase 2 `gemini-4-hydrogen` blind 5-element extractions (`COMP49:{nct}:{pmid}`) with ZERO ground-truth access!
        cpaper = _sanitize_t5_obj(citem["paper"])
        pmid_c = citem["pmid"]
        sb_comp = _sanitize_t5_obj(stage_b_results.get(f"COMP49:{nct_c}:{pmid_c}") or {})
        ct_comp = citem["ct_study_compact"]
        proto_comp = (ct_comp.get("protocolSection") or {})
        stat_comp = (proto_comp.get("statusModule") or {})
        v_fin_comp, fin_dt_comp = _format_v_final_source_block(ct_comp)
        if not v_fin_comp.strip():
            v_fin_comp = f"REGISTRY_OUTCOME_RECORD: study={nct_c} posted without structured primaryOutcomes module"
        v_fin_comp = _sanitize_t5_text(v_fin_comp)

        zero_base_prim = False
        if cs_obj.get("accessible") and cs_obj.get("raw_csv"):
            prim_list_c = [
                o
                for o in (cs_obj.get("baseline_outcomes") or [])
                if (o.get("outcome_type") or "").upper() == "PRIMARY" and (o.get("measure") or "").strip()
            ]
            if prim_list_c:
                v_base_comp = "\n".join(
                    f"ARCHIVED_PRIMARY_{i+1}: measure={o['measure']} | time_frame={o.get('time_frame', '')}"
                    for i, o in enumerate(prim_list_c)
                )
            else:
                zero_base_prim = True
                v_base_comp = (
                    "ZERO_PRESPECIFIED_PRIMARY_OUTCOMES_REGISTERED_IN_ARCHIVAL_PROTOCOL: "
                    "0 primary outcomes were registered in the pre-completion archival protocol snapshot."
                )
        else:
            v_base_comp = v_fin_comp
        v_base_comp = _sanitize_t5_text(v_base_comp)

        base_comp_hash = _sha256_hex(v_base_comp)
        v_fin_comp_combined = v_fin_comp + "\n" + json.dumps(ct_comp, ensure_ascii=False, sort_keys=True)
        fin_comp_hash = _sha256_hex(v_fin_comp_combined)
        vf_comp_5list, _, _ = verify_and_normalize_5element_list(
            sb_comp.get("v_final_outcomes") or sb_comp.get("v_baseline_outcomes"),
            v_fin_comp_combined,
            fin_comp_hash,
        )
        if zero_base_prim:
            vb_comp_prim = []
        else:
            vb_comp_5list, _, _ = verify_and_normalize_5element_list(
                sb_comp.get("v_baseline_outcomes"),
                v_base_comp,
                base_comp_hash,
            )
            vb_comp_prim = [
                {
                    "outcome_type": "PRIMARY",
                    "measure": x["specific_measurement"],
                    "description": "",
                    "time_frame": x["time_point"],
                    "verbatim_quote": x["verbatim_quote"],
                    "source_doc_hash": base_comp_hash,
                    "verified_5elements": x,
                }
                for x in vb_comp_5list
            ]
        vf_comp_prim = [
            {
                "outcome_type": "PRIMARY",
                "measure": x["specific_measurement"],
                "description": "",
                "time_frame": x["time_point"],
                "verbatim_quote": x["verbatim_quote"],
                "source_doc_hash": fin_comp_hash,
                "verified_5elements": x,
            }
            for x in vf_comp_5list
        ]

        base_reg_template = {
            "nct_id": nct_c,
            "brief_title": (proto_comp.get("identificationModule") or {}).get("briefTitle", ""),
            "official_title": (proto_comp.get("identificationModule") or {}).get("officialTitle", ""),
            "lead_sponsor": ((proto_comp.get("sponsorCollaboratorsModule") or {}).get("leadSponsor") or {}).get("name", ""),
            "phases": (proto_comp.get("designModule") or {}).get("phases") or [],
            "conditions": (proto_comp.get("conditionsModule") or {}).get("conditions") or [],
            "condition_plain": ", ".join(((proto_comp.get("conditionsModule") or {}).get("conditions") or [])[:2]),
            "drug_aliases": [],
            "study_first_submitted_date": stat_comp.get("studyFirstSubmitDate", ""),
            "start_date": (stat_comp.get("startDateStruct") or {}).get("date", ""),
            "primary_completion_date": (stat_comp.get("primaryCompletionDateStruct") or {}).get("date", ""),
            "last_update_submitted_date": fin_dt_comp,
            "registration_timing_class": "PRE_COMPLETION_ARCHIVED",
            "documented_amendment_date": None,
            "documented_pre_unblinding_sap": False,
            "documented_sap_citation": None,
            "historical_archive_url": f"https://clinicaltrials.gov/study/{nct_c}",
            "cohort_source": "OXFORD_COMPARE_DEV_SET",
            "compare_ground_truth": None,
            "adverse_events_module": ((ct_comp.get("resultsSection") or {}).get("adverseEventsModule")) or {},
        }
        citem["blind_reg_archival_v2"] = {
            **base_reg_template,
            "zero_prespecified_baseline_primaries": zero_base_prim,
            "v_baseline": {
                "snapshot_date": stat_comp.get("studyFirstSubmitDate") or "2015-10-01",
                "source_type": "OXFORD_COMPARE_HISTORICAL_ARCHIVE" if (cs_obj.get("accessible") and cs_obj.get("raw_csv")) else "CTGOV_REST_API_V2",
                "source_doc_hash": base_comp_hash,
                "primary_outcomes": vb_comp_prim,
                "secondary_outcomes": [],
            },
            "v_final": {
                "snapshot_date": fin_dt_comp,
                "source_type": "CTGOV_REST_API_V2",
                "source_doc_hash": fin_comp_hash,
                "primary_outcomes": vf_comp_prim,
                "secondary_outcomes": [],
            },
            "_raw_sources": {
                base_comp_hash: v_base_comp,
                fin_comp_hash: v_fin_comp_combined,
            },
        }
        citem["blind_reg_regonly_v2"] = {
            **base_reg_template,
            "zero_prespecified_baseline_primaries": False,
            "v_baseline": {
                "snapshot_date": fin_dt_comp,
                "source_type": "CTGOV_REST_API_V2_POST2022_ONLY",
                "source_doc_hash": fin_comp_hash,
                "primary_outcomes": vf_comp_prim,
                "secondary_outcomes": [],
            },
            "v_final": {
                "snapshot_date": fin_dt_comp,
                "source_type": "CTGOV_REST_API_V2",
                "source_doc_hash": fin_comp_hash,
                "primary_outcomes": vf_comp_prim,
                "secondary_outcomes": [],
            },
            "_raw_sources": {
                fin_comp_hash: v_fin_comp_combined,
            },
        }

        # Enforce B6 cleanroom quote pruning on non-CC-BY/CC0 papers inside compare_49_benchmark_corpus.json!
        clic = cpaper.get("nih_license_code") or cpaper.get("pmc_license") or "PUBMED_BIBLIOGRAPHIC_ABSTRACT"
        pslice_comp, uhash_comp = build_bounded_publication_prompt_slice(
            cpaper,
            cpaper if citem.get("has_fulltext_pmc_jats") else None,
        )
        pslice_comp = _sanitize_t5_text(pslice_comp)
        vp_comp_5list, _, _ = verify_and_normalize_5element_list(
            sb_comp.get("published_primary_outcomes"),
            pslice_comp,
            uhash_comp,
        )
        cq_safety, _ = snap_or_fallback_exact_quote(
            sb_comp.get("publication_safety_verbatim_quote"),
            pslice_comp,
            keyword_hints=("serious adverse", "adverse event", "safety", "death", "patients"),
        )
        comp_quotes_keep = [*(x["verbatim_quote"] for x in vp_comp_5list), cq_safety]
        clean_cp = build_cleanroom_paper_record(
            pub_meta={
                "pmid": pmid_c,
                "pmcid": citem.get("pmcid", ""),
                "doi": cpaper.get("doi", ""),
                "title": cpaper.get("title", ""),
                "journal": cpaper.get("journal", ""),
                "pub_year": cpaper.get("pub_year", ""),
                "authors": cpaper.get("authors", []),
                "nih_license_code": clic,
                "resolved_text_tier": cpaper.get(
                    "text_tier",
                    "FULLTEXT_PMC_JATS_XML" if citem.get("has_fulltext_pmc_jats") else "PUBMED_STRUCTURED_ABSTRACT",
                ),
            },
            jats_doc=cpaper if (clic in ("CC-BY", "CC0") and citem.get("has_fulltext_pmc_jats")) else None,
            verified_quotes_to_retain=comp_quotes_keep,
            upstream_doc_hash=uhash_comp,
        )
        for vp_it in vp_comp_5list:
            vp_it["source_doc_hash"] = clean_cp["source_doc_hash"]
            verify_byte_exact_quote(vp_it["verbatim_quote"], clean_cp["canonical_source_text"])
        verify_byte_exact_quote(cq_safety, clean_cp["canonical_source_text"])
        clean_cp["verified_published_primaries"] = vp_comp_5list
        clean_cp["verified_safety_quote"] = cq_safety
        clean_cp["verified_safety_time_frame"] = " ".join(str(sb_comp.get("publication_safety_time_frame") or "").split())[:120]
        clean_cp["verified_abstract_has_numeric_sae"] = False
        clean_cp["verified_sae_mentions"] = []
        citem["paper"] = clean_cp

        # Sync any CURATED_28_COHORT COMPare-49 trial so pub_shard/ and BENCHMARK_REPORT.md evaluate identically!
        if nct_c in new_reg_records and new_reg_records[nct_c].get("cohort_source") == "OXFORD_COMPARE_DEV_SET":
            arch_v2 = citem["blind_reg_archival_v2"]
            new_reg_records[nct_c]["zero_prespecified_baseline_primaries"] = arch_v2["zero_prespecified_baseline_primaries"]
            new_reg_records[nct_c]["v_baseline"] = arch_v2["v_baseline"]
            new_reg_records[nct_c]["v_final"] = arch_v2["v_final"]
            new_reg_records[nct_c]["_raw_sources"] = arch_v2["_raw_sources"]
            if pmid_c in new_papers:
                cp_sync = dict(clean_cp)
                cp_sync["linked_nct_id"] = nct_c
                cp_sync["paper_scope"] = new_papers[pmid_c].get("paper_scope", "PRIMARY")
                cp_sync["scope_note"] = new_papers[pmid_c].get("scope_note", "")
                new_papers[pmid_c] = cp_sync

    # 4. Update `cohort_flow_diagram.json` with Stage A exclusions & final released v2.0.0 counts, then write deterministic seed files
    census_regs = [r for r in new_reg_records.values() if r.get("cohort_source") == "CENSUS_2017_2026"]
    census_pair_count = sum(len(e.publications) for e in BENCHMARK_COHORT if e.cohort_source == "CENSUS_2017_2026")
    flow_diagram["stage_a_and_final_release"] = {
        "stage_a_excluded_protocols_or_design_only": int(batch_payload.get("stage_a_excluded_protocols", 0)),
        "stage_a_excluded_reviews_or_meta_analyses": int(batch_payload.get("stage_a_excluded_reviews", 0)),
        "final_released_census_distinct_rcts": len(census_regs),
        "final_released_census_trial_publication_pairs": census_pair_count,
        "final_released_dev_overlay_rcts": len(new_reg_records) - len(census_regs),
        "final_released_total_indexed_rcts": len(new_reg_records),
        "final_released_census_timing_distribution": {
            "PRE_COMPLETION_ARCHIVED": sum(1 for r in census_regs if r.get("registration_timing_class") == "PRE_COMPLETION_ARCHIVED"),
            "RETROSPECTIVELY_REGISTERED": sum(1 for r in census_regs if r.get("registration_timing_class") == "RETROSPECTIVELY_REGISTERED"),
            "POST_COMPLETION_ARCHIVE_ONLY": sum(1 for r in census_regs if r.get("registration_timing_class") == "POST_COMPLETION_ARCHIVE_ONLY"),
        },
    }
    (corpus_dir / "cohort_flow_diagram.json").write_text(
        json.dumps(flow_diagram, ensure_ascii=False, indent=2),
        encoding="utf-8",
        newline="\n",
    )

    prov_meta = {
        **old_meta,
        "schema_version": "2.0.0",
        "census_cutoff_date": "2026-12-13",
        "census_window": "2017-01-05..2026-12-13",
        "aact_monthly_snapshots_streamed": int(flow_diagram.get("aact_monthly_design_outcomes_snapshots_loaded", 118)),
        "bigquery_warehouse_table": "trialglass-census.aact.longitudinal_trial_ledger",
        "gcs_archive_bucket": "gs://trialglass-census-aact",
        "cohort_flow_diagram": flow_diagram,
        "cohort_nct_count": len(new_reg_records),
        "compiled_publication_count": len(new_papers),
    }

    (raw_dir / "registry_history_raw.json").write_text(
        json.dumps(new_reg_records, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    (raw_dir / "literature_jats_parsed.json").write_text(
        json.dumps(new_papers, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    (raw_dir / "compare_49_benchmark_corpus.json").write_text(
        json.dumps(comp49_data, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    (raw_dir / "aact_provenance_meta.json").write_text(
        json.dumps(prov_meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # Clear any legacy additive seed_deltas so base v2.0.0 seed_chunks is 100% self-contained
    deltas_dir = corpus_dir / "seed_deltas"
    if deltas_dir.is_dir():
        for df in deltas_dir.glob("delta_*.json.br"):
            df.unlink()
    applied_marker = raw_dir / ".applied_seed_deltas.json"
    if applied_marker.is_file():
        applied_marker.unlink()

    pack_manifest = pack_verified_seed_bundle(raw_dir, chunks_dir, distinct_rcts=len(new_reg_records))
    print(
        f"[assemble-v2] Packed cleanroom seed_chunks ({pack_manifest['total_compressed_bytes'] / (1024*1024):.2f} MiB); compiling shards & dataset...",
        flush=True,
    )
    pipeline_out = run_full_pipeline(trialglass_root=root, refresh_live=False, repack_seed=False)
    return pipeline_out


if __name__ == "__main__":
    out = assemble_v2_cleanroom_corpus_and_compile()
    print(json.dumps(out.get("compare_benchmark_summary") or out.get("dataset_release"), indent=2))
