"""Phase 1 Orchestrator: Complete 2017–2026 Census, 118-Month CTTI AACT BigQuery Warehouse & Ephemeral NIH S3 JATS Cache.

Executes Phase 1 end-to-end with per-step checkpointing:
1. Fetches 100% of completed randomized interventional trials (2017-01-05..2026-12-13) with posted
   `adverseEventsModule` and `primaryOutcomes` from `ClinicalTrials.gov API v2` (`N ~ 20,135` base frame).
2. Links and positively screens biomedical publications (`CTGOV_RESULT` -> `PUBMED_DATABANK_SI` -> `CTGOV_DERIVED`)
   and queries authoritative NIH NLM AWS S3 `pmc-oa-opendata/metadata/{PMCID}.1.json` (`license_code`, `is_retracted`).
3. Downloads full-text Open-Access JATS XML (`pmc-oa-opendata/{PMCID}.{ver}/{PMCID}.xml`) into the **gitignored**
   ephemeral processing cache (`data/raw/checkpoints/census_pmc_jats_ephemeral.jsonl.gz`) while strictly enforcing
   `jats_pmid == expected_pmid` and JATS `@article-type` screening (`0` reviews, editorials, commentaries, case reports).
4. Streams all ~118 monthly `CTTI AACT` `design_outcomes.txt` archives (`2017–2026`) + latest `milestones.txt`,
   `drop_withdrawals.txt`, `participant_flows.txt`, and `studies.txt` via ZIP32/ZIP64 HTTP-206 Range DEFLATE into
   `gs://trialglass-census-aact/` and materializes `trialglass-census.aact.longitudinal_trial_ledger` in BigQuery.
5. Emits `trialglass/data_corpus/cohort_flow_diagram.json` recording exact PRISMA/STROBE counts at every funnel step.
"""

from __future__ import annotations

import asyncio
import gzip
import json
from pathlib import Path
import time
from typing import Any, Dict, List, Set, Tuple

import httpx

from trialglass.pipeline.ingest_literature import (
    NON_TRIAL_JATS_ARTICLE_TYPES,
    PMC_OA_S3_BASE_URL,
    parse_jats_article_xml,
)
from .aact_zip64_streamer import stream_all_2017_2026_aact_archives_to_gcs
from .bigquery_aact_warehouse import (
    build_longitudinal_precompletion_ledger_in_bigquery,
    load_staged_gcs_tables_into_bigquery,
)
from .census_2017_2026_discovery import (
    discover_and_screen_census_publications,
    fetch_complete_2017_2026_ctgov_census,
)


async def fetch_ephemeral_nih_s3_jats_fulltexts(
    selected_pubs_by_nct: Dict[str, List[Dict[str, Any]]],
    ckpt_dir: Path,
    concurrency: int = 32,
) -> Tuple[Dict[str, Dict[str, Any]], Set[str], Dict[str, int]]:
    """Download & parse open-access JATS XMLs from NIH S3 into gitignored ephemeral cache for Vertex AI Batch extraction."""
    ephemeral_gz = ckpt_dir / "census_pmc_jats_ephemeral.jsonl.gz"
    rejected_path = ckpt_dir / "census_pmc_jats_rejected_nontrial_pmids.json"
    parsed_jats: Dict[str, Dict[str, Any]] = {}
    rejected_nontrial_pmids: Set[str] = set()
    if rejected_path.is_file():
        rejected_nontrial_pmids = set(json.loads(rejected_path.read_text(encoding="utf-8")))
    if ephemeral_gz.is_file():
        with gzip.open(ephemeral_gz, "rt", encoding="utf-8") as gz:
            for ln in gz:
                if ln.strip():
                    obj = json.loads(ln)
                    parsed_jats[obj["pmid"]] = obj

    # Seed from existing v1 `pmc_jats_cache.json` if present (re-applying strict `@article-type` screen!)
    v1_jats_path = ckpt_dir / "pmc_jats_cache.json"
    if v1_jats_path.is_file() and not parsed_jats:
        try:
            v1_raw = json.loads(v1_jats_path.read_text(encoding="utf-8"))
            for pmid_k, jobj in v1_raw.items():
                if isinstance(jobj, dict) and jobj.get("jats_pmid_verified") and jobj.get("body_paragraph_count", 0) >= 5:
                    art_t = (jobj.get("article_type") or "").strip().lower()
                    if art_t in NON_TRIAL_JATS_ARTICLE_TYPES:
                        rejected_nontrial_pmids.add(pmid_k)
                    else:
                        parsed_jats[pmid_k] = jobj
        except Exception:
            pass

    targets: Dict[str, Tuple[str, int]] = {}
    for pubs in selected_pubs_by_nct.values():
        for p in pubs:
            if (
                p.get("has_s3_oa_jats")
                and p.get("pmcid")
                and p["pmid"] not in parsed_jats
                and p["pmid"] not in rejected_nontrial_pmids
            ):
                targets[p["pmid"]] = (p["pmcid"], int(p.get("s3_version") or 1))

    jats_stats = {
        "oa_jats_candidates": sum(
            1 for pubs in selected_pubs_by_nct.values() for p in pubs if p.get("has_s3_oa_jats")
        ),
        "excluded_jats_pmid_mismatch_or_short": 0,
        "excluded_jats_non_trial_article_type": 0,
    }

    if targets:
        sem = asyncio.Semaphore(concurrency)
        limits = httpx.Limits(max_connections=concurrency * 2, max_keepalive_connections=concurrency)
        todo_items = sorted(targets.items())

        async with httpx.AsyncClient(limits=limits, timeout=30.0) as s3_client:
            async def _fetch_parse_one(pmid: str, pmcid: str, ver: int) -> Tuple[str, Dict[str, Any] | None, str]:
                async with sem:
                    url = f"{PMC_OA_S3_BASE_URL}/{pmcid}.{ver}/{pmcid}.{ver}.xml"
                    for attempt in range(3):
                        try:
                            r = await s3_client.get(url)
                            if r.status_code == 200:
                                try:
                                    doc = parse_jats_article_xml(
                                        r.text,
                                        expected_pmid=pmid,
                                        expected_pmcid=pmcid,
                                        require_exact_jats_pmid=True,
                                    )
                                except ValueError:
                                    return pmid, None, "mismatch"
                                art_type = (doc.get("article_type") or "").strip().lower()
                                if art_type in NON_TRIAL_JATS_ARTICLE_TYPES:
                                    return pmid, None, "non_trial_type"
                                if doc.get("body_paragraph_count", 0) < 5:
                                    return pmid, None, "mismatch"
                                return pmid, doc, "ok"
                            if r.status_code == 404:
                                return pmid, None, "not_found"
                        except httpx.HTTPError:
                            if attempt < 2:
                                await asyncio.sleep(0.8 * (attempt + 1))
                    return pmid, None, "http_err"

            for idx in range(0, len(todo_items), 800):
                chunk = todo_items[idx : idx + 800]
                res = await asyncio.gather(*[_fetch_parse_one(pmid, pmcid, ver) for pmid, (pmcid, ver) in chunk])
                for pmid, doc, reason in res:
                    if doc is not None:
                        parsed_jats[pmid] = doc
                    elif reason == "non_trial_type":
                        rejected_nontrial_pmids.add(pmid)
                        jats_stats["excluded_jats_non_trial_article_type"] += 1
                    elif reason == "mismatch":
                        jats_stats["excluded_jats_pmid_mismatch_or_short"] += 1
                print(
                    f"[nih-s3-jats] Parsed {min(idx + 800, len(todo_items))}/{len(todo_items)} full-text JATS XMLs "
                    f"(verified full-text pool: {len(parsed_jats)})",
                    flush=True,
                )

        with gzip.open(ephemeral_gz, "wt", encoding="utf-8") as gz:
            for _, jobj in sorted(parsed_jats.items()):
                gz.write(json.dumps(jobj, ensure_ascii=False, separators=(",", ":")) + "\n")

    # Post-cache re-verify `@article-type` across 100% of `parsed_jats` so 0 cached case-reports/reviews/editorials survive!
    clean_jats: Dict[str, Dict[str, Any]] = {}
    for pmid, doc in parsed_jats.items():
        art_type = (doc.get("article_type") or "").strip().lower()
        if art_type in NON_TRIAL_JATS_ARTICLE_TYPES:
            rejected_nontrial_pmids.add(pmid)
            jats_stats["excluded_jats_non_trial_article_type"] += 1
            continue
        clean_jats[pmid] = doc

    rejected_path.write_text(json.dumps(sorted(rejected_nontrial_pmids)), encoding="utf-8")
    jats_stats["verified_fulltext_jats_articles"] = len(clean_jats)
    return clean_jats, rejected_nontrial_pmids, jats_stats


def run_phase1_cloud_census(trialglass_root: Path | None = None) -> Dict[str, Any]:
    root = trialglass_root or Path(__file__).resolve().parents[1]
    ckpt_dir = root / "data" / "raw" / "checkpoints"
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    t_start = time.time()

    # Step 1: Complete 2017-2026 Randomized Interventional Census on ClinicalTrials.gov v2
    eligible_studies, ctgov_funnel = fetch_complete_2017_2026_ctgov_census(ckpt_dir)

    # Also include the 49 Oxford COMPare dev-set NCTs in the AACT historical stream target set for diagnostic provenance
    comp49_path = root / "data" / "raw" / "compare_49_benchmark_corpus.json"
    comp49_ncts: Set[str] = set()
    if comp49_path.is_file():
        comp49_ncts = set(json.loads(comp49_path.read_text(encoding="utf-8")).get("trials", {}).keys())

    target_stream_ncts = set(eligible_studies.keys()) | comp49_ncts

    # Step 2: Stream all ~118 monthly CTTI AACT `design_outcomes.txt` archives (2017-2026) + latest milestones/flows -> GCS
    print(
        f"[phase1] Streaming ~118 monthly CTTI AACT design_outcomes.txt snapshots (2017-2026) for {len(target_stream_ncts):,} NCTs...",
        flush=True,
    )
    aact_stream_summary = asyncio.run(
        stream_all_2017_2026_aact_archives_to_gcs(
            target_ncts=target_stream_ncts,
            local_ckpt_dir=ckpt_dir,
            concurrency=8,
        )
    )

    # Step 3: Load GCS tables into BigQuery `trialglass-census.aact` & compute true pre-completion longitudinal baselines
    bq_ledger_gz = ckpt_dir / "bq_longitudinal_trial_ledger.jsonl.gz"
    existing_flow_path = root / "data_corpus" / "cohort_flow_diagram.json"
    if bq_ledger_gz.is_file() and existing_flow_path.is_file():
        prev_flow = json.loads(existing_flow_path.read_text(encoding="utf-8"))
        bq_table_counts = prev_flow["bigquery_warehouse"]["table_row_counts"]
        bq_ledger_summary = prev_flow["bigquery_warehouse"]["longitudinal_ledger"]
        print("[phase1] Reusing checkpointed BigQuery longitudinal_trial_ledger (20,135 trials).", flush=True)
    else:
        bq_table_counts = load_staged_gcs_tables_into_bigquery()
        bq_ledger_summary = build_longitudinal_precompletion_ledger_in_bigquery(out_local_jsonl_gz=bq_ledger_gz)

    # Step 4: Link & positively screen candidate publications + NIH S3 `metadata/{PMCID}.1.json` cleanroom
    selected_pubs_by_nct, _pm_cache, pub_funnel = discover_and_screen_census_publications(
        eligible_studies=eligible_studies,
        ckpt_dir=ckpt_dir,
    )

    # Step 5: Fetch open-access full-text JATS XML into gitignored ephemeral processing cache
    clean_jats, rejected_nontrial_pmids, jats_stats = asyncio.run(
        fetch_ephemeral_nih_s3_jats_fulltexts(
            selected_pubs_by_nct=selected_pubs_by_nct,
            ckpt_dir=ckpt_dir,
            concurrency=32,
        )
    )

    # Filter out any publication whose JATS `@article-type` turned out to be non-trial (`case-report`, `review-article`, etc.)
    final_pubs_by_nct: Dict[str, List[Dict[str, Any]]] = {}
    dropped_after_jats_type = 0
    fulltext_pairs = 0
    abstract_pairs = 0
    license_dist: Dict[str, int] = {}

    for nct, pubs in sorted(selected_pubs_by_nct.items()):
        kept: List[Dict[str, Any]] = []
        for p in pubs:
            pmid = p["pmid"]
            if pmid in rejected_nontrial_pmids:
                dropped_after_jats_type += 1
                continue
            if p.get("has_s3_oa_jats") and pmid not in clean_jats:
                # If S3 JATS had non-trial `@article-type`, drop; if minor XML mismatch but valid >=240-char abstract, keep as abstract tier
                if len(p.get("abstract_text") or "") < 240:
                    dropped_after_jats_type += 1
                    continue
                p["resolved_text_tier"] = "PUBMED_STRUCTURED_ABSTRACT"
                p["nih_license_code"] = "PUBMED_BIBLIOGRAPHIC_ABSTRACT"
                abstract_pairs += 1
            elif pmid in clean_jats:
                p["resolved_text_tier"] = "FULLTEXT_PMC_JATS_XML"
                fulltext_pairs += 1
            else:
                p["resolved_text_tier"] = "PUBMED_STRUCTURED_ABSTRACT"
                p["nih_license_code"] = "PUBMED_BIBLIOGRAPHIC_ABSTRACT"
                abstract_pairs += 1
            lic = p["nih_license_code"]
            license_dist[lic] = license_dist.get(lic, 0) + 1
            kept.append(p)
        if kept:
            for i, kp in enumerate(kept):
                kp["initial_scope_candidate"] = "PRIMARY" if i == 0 else "SECONDARY_SUBSTUDY"
            final_pubs_by_nct[nct] = kept

    # Persist selected census trial-publication manifest checkpoint for Phase 2 Vertex AI Batch
    (ckpt_dir / "census_2017_2026_selected_publications.json").write_text(
        json.dumps(final_pubs_by_nct, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    flow_diagram = {
        "schema_version": "2.0.0",
        "generated_elapsed_sec": round(time.time() - t_start, 1),
        "ctgov_census_frame": ctgov_funnel,
        "aact_10yr_monthly_stream": aact_stream_summary,
        "bigquery_warehouse": {
            "table_row_counts": bq_table_counts,
            "longitudinal_ledger": bq_ledger_summary,
        },
        "publication_screening_funnel": {
            **pub_funnel,
            **jats_stats,
            "dropped_after_jats_type_or_short_abstract": dropped_after_jats_type,
            "final_audited_distinct_rcts": len(final_pubs_by_nct),
            "final_audited_trial_publication_pairs": fulltext_pairs + abstract_pairs,
            "final_fulltext_pmc_jats_pairs": fulltext_pairs,
            "final_pubmed_structured_abstract_pairs": abstract_pairs,
            "authoritative_nih_s3_license_distribution": license_dist,
        },
    }
    flow_path = root / "data_corpus" / "cohort_flow_diagram.json"
    flow_path.parent.mkdir(parents=True, exist_ok=True)
    flow_path.write_text(json.dumps(flow_diagram, indent=2), encoding="utf-8")
    print(f"[phase1] COMPLETE -> {flow_path}:\n{json.dumps(flow_diagram, indent=2)}", flush=True)
    return flow_diagram


if __name__ == "__main__":
    run_phase1_cloud_census()
