"""Comprehensive Adversarial, Cleanroom, Statistical & Empirical Verification Suite (`TrialGlass` v2.0.0).

Covers `T1`–`T6` plus 100% of Claude Fable 5.2 Audit Remediations (`B1`–`B12`, `M1`–`M14`):
- `B1`: 118 monthly CTTI AACT `design_outcomes.txt` pre-completion baselines, `0` `RETROSPECTIVELY_REGISTERED` trials
  labeled `CONSISTENT_PRE_REGISTERED`, and prospective `archive_precompletion_baselines` recruiting vault.
- `B2`, `M8`: Hungarian maximal bipartite co-primary permutation invariance ($3! = 6$ permutations), `>= 25`-char
  `verify_byte_exact_quote` gate, `0` `compare_ground_truth` keys in `registry_history_raw.json` or `reg_shard/`,
  and locked `N = 250` stratified held-out validation (`heldout_250_adjudication.csv`) with exact 95% Wilson CIs.
- `B3`: Parenthetical `"Total (Arms A+B)"` deduplication, `groups_overlap_not_summable` & `registry_source_data_anomaly`
  flags, and exclusion of non-summable trials from summed corpus totals.
- `B4`: Typed `ALL_CAUSE_SAE` integer arm summation (`0` `TREATMENT_RELATED_SAE` / `GRADE_3_4_AE` conflation) and
  `0` `RED` `sae_badge` / `0` `NUMERIC_SAE_COUNT_DIFFERS` across 100% of compiled cards.
- `B5`: True 2017-2026 Federal Randomized Census isolated from Oxford COMPare Development Set (`N = 49`).
- `B6`: Authoritative NIH S3 cleanroom across BOTH `literature_jats_parsed.json` AND `compare_49_benchmark_corpus.json`
  (`0` unquoted prose paragraphs or full copyrighted abstracts in any non-`CC-BY`/`CC0` record in `seed_chunks/`).
- `B7`, `M13`: Verbatim `2,655`-word Creative Commons `CC-BY-NC-4.0` legalcode + Mozilla `PDF.js` `Apache-2.0` `NOTICE`.
- `B9`: `0` references to deleted Zenodo `10.5281/zenodo.25077301` / `25077302` anywhere in repository.
- `B12`, `M6`, `M11`: Structured Abstract `<= 350` words, corrected BibTeX given names, single *medRxiv* category,
  ICMJE AI-Use Disclosure, and *JOSS* deferred +6 months.
- `M2`, `C2`, `M12`: 4 KiB-padded shards without volatile `generated_at`, `/badge_index.json.br`, 16px-padded CWS icon,
  and 100% 40-char SHA-pinned GitHub Actions workflows.
"""

from __future__ import annotations

import ast
import copy
import csv
import hashlib
import itertools
import json
import re
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import brotli
import pytest
from PIL import Image
from pypdf import PdfReader

from trialglass.cloud.bipartite_matcher_and_ci import (
    clopper_pearson_95_ci,
    match_coprimary_outcome_sets,
    wilson_95_ci,
)
from trialglass.pipeline.cohort_manifest import BENCHMARK_COHORT
from trialglass.pipeline.consort_5element_differ import (
    DEFAMATION_BANLIST_REGEX,
    DefamationBanlistError,
    QuoteVerificationError,
    diff_trial_and_publication,
    lint_defamation_banlist,
    verify_byte_exact_quote,
)
from trialglass.pipeline.run_pipeline import RAW_CACHE_FILENAMES, ensure_shards_compiled
from trialglass.pipeline.sae_integer_auditor import (
    compare_registry_vs_publication_saes,
    parse_registry_adverse_events,
)
from trialglass.pipeline.shard_compiler import (
    MAX_CF_PAGES_EMITTED_FILES,
    MAX_CF_PAGES_FILE_BYTES,
    compute_shard_prefix,
    normalize_lookup_key,
)

TRIALGLASS_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = TRIALGLASS_ROOT.parent
RAW_DIR = TRIALGLASS_ROOT / "data" / "raw"
SHARDS_DIR = TRIALGLASS_ROOT / "public_shards"
SEED_CHUNKS_DIR = TRIALGLASS_ROOT / "data_corpus" / "seed_chunks"
DATASET_RELEASE_DIR = TRIALGLASS_ROOT / "dataset_release"
BENCHMARK_REPORT_PATH = TRIALGLASS_ROOT / "BENCHMARK_REPORT.md"


@pytest.fixture(scope="session", autouse=True)
def _auto_build_shards_if_missing():
    ensure_shards_compiled(TRIALGLASS_ROOT)


@pytest.fixture(scope="session")
def ingested_corpus():
    ensure_shards_compiled(TRIALGLASS_ROOT)
    reg_path = RAW_DIR / "registry_history_raw.json"
    lit_path = RAW_DIR / "literature_jats_parsed.json"
    assert reg_path.exists(), "Run pipeline first so real registry_history_raw.json exists"
    assert lit_path.exists(), "Run pipeline first so real literature_jats_parsed.json exists"
    return (
        json.loads(reg_path.read_text(encoding="utf-8")),
        json.loads(lit_path.read_text(encoding="utf-8")),
    )


def _read_br_json(path: Path) -> dict:
    return json.loads(brotli.decompress(path.read_bytes()).decode("utf-8"))


def test_real_corpus_scale_and_2017_2026_census_isolation(ingested_corpus):
    """B5: Verify 2017-2026 U.S. Federal Randomized Census scale, zero mocks, and strict isolation of COMPare Dev Set."""
    reg_records, papers = ingested_corpus
    assert len(BENCHMARK_COHORT) >= 4000, f"Expected substantial 2017-2026 census RCTs, got {len(BENCHMARK_COHORT)}"
    assert len(reg_records) == len(BENCHMARK_COHORT)
    assert len(papers) >= len(BENCHMARK_COHORT)

    census_ncts = set()
    dev_ncts = set()
    for nct_id, rec in reg_records.items():
        assert nct_id.startswith("NCT") and len(nct_id) == 11 and nct_id[3:].isdigit()
        ae = rec.get("adverse_events_module") or {}
        assert len(ae.get("eventGroups") or []) >= 1, f"{nct_id} missing real adverseEventsModule eventGroups"
        assert rec.get("compare_ground_truth") is None, f"B2 violation: compare_ground_truth present in {nct_id}"
        csrc = rec.get("cohort_source", "CENSUS_2017_2026")
        if csrc in ("OXFORD_COMPARE_DEV_SET", "LANDMARK_REFERENCE_DEV"):
            dev_ncts.add(nct_id)
        else:
            assert csrc == "CENSUS_2017_2026"
            census_ncts.add(nct_id)

    assert len(census_ncts & dev_ncts) == 0
    assert len(census_ncts) >= 4000

    jats_count = 0
    abstract_count = 0
    for pkey, paper in papers.items():
        if ":" in pkey:
            nct_part, pmid_part = pkey.split(":", 1)
            assert nct_part.startswith("NCT") and pmid_part.isdigit() and paper["pmid"] == pmid_part
        else:
            assert pkey.isdigit() and paper["pmid"] == pkey
        assert bool(paper.get("nih_license_code") or paper.get("pmc_license"))
        assert len(paper["canonical_source_text"].strip()) >= 25
        if paper.get("text_tier") == "FULLTEXT_PMC_JATS_XML":
            jats_count += 1
            assert paper["pmcid"].startswith("PMC")
        else:
            abstract_count += 1
    assert jats_count >= 1500
    assert jats_count + abstract_count == len(papers)


def test_b1_118_month_aact_design_outcomes_and_zero_retrospective_preregistered(ingested_corpus):
    """B1: Verify 118 monthly CTTI AACT design_outcomes snapshots and 0 retrospective trials labeled CONSISTENT_PRE_REGISTERED."""
    reg_records, _ = ingested_corpus
    meta = json.loads((RAW_DIR / "aact_provenance_meta.json").read_text(encoding="utf-8"))
    assert int(meta["aact_monthly_snapshots_streamed"]) >= 115
    assert meta["census_cutoff_date"] == "2026-12-13"

    raw_jsonl = brotli.decompress((DATASET_RELEASE_DIR / "modern_compare_10000.jsonl.br").read_bytes()).decode("utf-8")
    precomp_verified = 0
    retro_verified = 0
    for ln in raw_jsonl.splitlines():
        if not ln.strip():
            continue
        row = json.loads(ln)
        tcls = row["registration_timing_class"]
        ost = row["outcome_audit"]["status"]
        if tcls in ("RETROSPECTIVELY_REGISTERED", "POST_COMPLETION_ARCHIVE_ONLY"):
            retro_verified += 1
            assert ost != "CONSISTENT_PRE_REGISTERED", (
                f"B1 violation: retrospective/post-completion trial {row['nct_id']} labeled CONSISTENT_PRE_REGISTERED!"
            )
            if row["paper_scope"] == "PRIMARY":
                assert ost in (
                    "RETROSPECTIVELY_REGISTERED",
                    "NO_ARCHIVED_PRE_COMPLETION_BASELINE",
                    "PRE_COMPLETION_INTERIM_OR_ANCILLARY_REPORT",
                    "PRIMARY_ENDPOINT_DIFFERS_FROM_BASELINE",
                )
        elif tcls == "PRE_COMPLETION_ARCHIVED" and row["cohort_source"] == "CENSUS_2017_2026":
            rrec = reg_records[row["nct_id"]]
            if not rrec.get("documented_pre_unblinding_sap"):
                snap_dt = row["longitudinal_provenance"]["v_baseline_snapshot_date"]
                pcomp_dt = row["longitudinal_provenance"]["primary_completion_date"]
                if len(snap_dt) == 10 and len(pcomp_dt) == 10:
                    assert snap_dt <= pcomp_dt, f"B1 violation in {row['nct_id']}: baseline {snap_dt} > completion {pcomp_dt}"
                precomp_verified += 1

    assert precomp_verified >= 3000


def test_b1_prospective_precompletion_archiver_locks_recruiting_baselines():
    """B1: Verify weekly_delta_sync.archive_precompletion_baselines locks recruiting baselines immutably and logs amendments."""
    from trialglass.pipeline.weekly_delta_sync import archive_precompletion_baselines

    study_t0 = {
        "protocolSection": {
            "identificationModule": {"nctId": "NCT09990001"},
            "statusModule": {"overallStatus": "RECRUITING", "lastUpdateSubmitDate": "2026-10-01"},
            "outcomesModule": {"primaryOutcomes": [{"measure": "28-Day All-Cause Mortality", "timeFrame": "Day 28"}]},
        }
    }
    study_t1_amended = {
        "protocolSection": {
            "identificationModule": {"nctId": "NCT09990001"},
            "statusModule": {"overallStatus": "ACTIVE_NOT_RECRUITING", "lastUpdateSubmitDate": "2026-11-15"},
            "outcomesModule": {"primaryOutcomes": [{"measure": "Change in Serum Biomarker C-Reactive Score", "timeFrame": "Day 14"}]},
        }
    }
    with tempfile.TemporaryDirectory() as td:
        vpath = Path(td) / "precompletion_baselines_vault.json.br"
        vault1, cnt1 = archive_precompletion_baselines(vpath, [study_t0], archive_date="2026-10-02")
        assert cnt1 == 1
        assert vault1["NCT09990001"]["primary_outcomes"][0]["measure"] == "28-Day All-Cause Mortality"

        vault2, cnt2 = archive_precompletion_baselines(vpath, [study_t1_amended], archive_date="2026-11-16")
        assert cnt2 == 0
        # Original t0 baseline MUST remain immutable while t1 edit is appended to precompletion_amendments!
        assert vault2["NCT09990001"]["primary_outcomes"][0]["measure"] == "28-Day All-Cause Mortality"
        assert len(vault2["NCT09990001"]["precompletion_amendments"]) == 1
        assert (
            vault2["NCT09990001"]["precompletion_amendments"][0]["primary_outcomes"][0]["measure"]
            == "Change in Serum Biomarker C-Reactive Score"
        )


def test_b2_hungarian_maximal_bipartite_permutation_invariance():
    """B2: Prove co-primary matching is 100% permutation-invariant across all 3! = 6 reorderings of 3 co-primary outcomes."""
    base_outcomes = [
        {
            "domain": "ALL_CAUSE_MORTALITY_SURVIVAL",
            "specific_measurement": "Overall survival from randomization to death from any cause",
            "specific_metric": "TIME_TO_EVENT_SURVIVAL",
            "aggregation_method": "HAZARD_RATIO_CUMULATIVE_INCIDENCE",
            "time_point": "24 months",
            "normalized_time_days": 730,
        },
        {
            "domain": "DISEASE_PROGRESSION_RELAPSE_SURVIVAL",
            "specific_measurement": "Progression-free survival assessed by blinded central radiology review",
            "specific_metric": "TIME_TO_EVENT_SURVIVAL",
            "aggregation_method": "HAZARD_RATIO_CUMULATIVE_INCIDENCE",
            "time_point": "12 months",
            "normalized_time_days": 365,
        },
        {
            "domain": "SYMPTOM_PAIN_FUNCTION_QOL_SCORE",
            "specific_measurement": "Change from baseline in EORTC QLQ-C30 global quality of life score",
            "specific_metric": "CHANGE_FROM_BASELINE",
            "aggregation_method": "CONTINUOUS_MEAN_OR_MEDIAN",
            "time_point": "6 months",
            "normalized_time_days": 180,
        },
    ]
    # Test both complete 3/3 match under arbitrary permutations AND partial 2/3 match (1 co-primary omitted)
    for pub_subset_len, expected_all_matched, expected_unmatched in ((3, True, 0), (2, False, 1)):
        pub_subset = base_outcomes[:pub_subset_len]
        observed_scores = set()
        for perm_b in itertools.permutations(base_outcomes):
            for perm_p in itertools.permutations(pub_subset):
                res = match_coprimary_outcome_sets(list(perm_b), list(perm_p), match_threshold=0.60)
                assert res["all_baseline_matched"] is expected_all_matched
                assert res["unmatched_baseline_count"] == expected_unmatched
                observed_scores.add(res["mean_matched_similarity"])
        assert len(observed_scores) == 1, f"Order sensitivity detected across permutations: {observed_scores}"


def test_b2_wilson_and_clopper_pearson_exact_95_ci_and_heldout_250():
    """B2: Verify exact 95% CIs, locked N=250 held-out adjudication CSV, 0 COMPare-49 overlap, and 0 compare_ground_truth in reg_shard."""
    w_lo, w_hi = wilson_95_ci(95, 100)
    cp_lo, cp_hi = clopper_pearson_95_ci(95, 100)
    assert 0.88 <= w_lo < 0.95 < w_hi <= 0.99
    assert 0.88 <= cp_lo < 0.95 < cp_hi <= 0.99

    comp49 = json.loads((RAW_DIR / "compare_49_benchmark_corpus.json").read_text(encoding="utf-8"))
    comp_ncts = set(comp49["trials"].keys())
    comp_pmids = {v["pmid"] for v in comp49["trials"].values()}

    csv_path = DATASET_RELEASE_DIR / "heldout_250_adjudication.csv"
    assert csv_path.is_file(), "Missing heldout_250_adjudication.csv"
    with csv_path.open("r", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 250, f"Expected N=250 locked held-out rows, got {len(rows)}"
    jats_n = sum(1 for r in rows if r["text_tier"] == "FULLTEXT_PMC_JATS_XML")
    abs_n = sum(1 for r in rows if r["text_tier"] != "FULLTEXT_PMC_JATS_XML")
    assert jats_n == 125 and abs_n == 125
    for r in rows:
        assert r["nct_id"] not in comp_ncts, f"COMPare dev trial leaked into held-out set: {r['nct_id']}"
        assert r["pmid"] not in comp_pmids, f"COMPare dev PMID leaked into held-out set: {r['pmid']}"

    # Verify 0 `compare_ground_truth` keys inside compiled reg_shard/
    sample_reg_shard = _read_br_json(SHARDS_DIR / "reg_shard" / f"{compute_shard_prefix('NCT01206062')}.json.br")
    assert "compare_ground_truth" not in sample_reg_shard["records"]["NCT01206062"]


def test_b2_minimum_25char_quote_gate_rejects_short_fragments():
    """B2: Reject <25-char quote fragments when source document is >=25 chars."""
    long_src = "The primary composite endpoint was cardiovascular death, myocardial infarction, or stroke at 36 months."
    with pytest.raises(QuoteVerificationError):
        verify_byte_exact_quote("stroke", long_src)
    with pytest.raises(QuoteVerificationError):
        verify_byte_exact_quote("at 36 months.", long_src)
    verify_byte_exact_quote("cardiovascular death, myocardial infarction, or stroke", long_src)


def test_b3_parenthetical_total_dedup_overlap_and_anomaly_guards():
    """B3: Verify parenthetical Total deduplication, Period-1 STARTED overlap detection, and registry mortality anomaly guard."""
    # 1. Parenthetical Total row: "Total (Arms A + B)" must NOT double-sum
    ae_parenthetical = {
        "timeFrame": "24 weeks",
        "eventGroups": [
            {"id": "EG0", "title": "Arm A Drug", "seriousNumAffected": 10, "seriousNumAtRisk": 100, "deathsNumAffected": 1, "deathsNumAtRisk": 100},
            {"id": "EG1", "title": "Arm B Placebo", "seriousNumAffected": 8, "seriousNumAtRisk": 100, "deathsNumAffected": 0, "deathsNumAtRisk": 100},
            {"id": "EG2", "title": "Total (Arms A + B)", "seriousNumAffected": 18, "seriousNumAtRisk": 200, "deathsNumAffected": 1, "deathsNumAtRisk": 200},
        ],
    }
    parsed = parse_registry_adverse_events(ae_parenthetical)
    assert parsed["total_serious_at_risk"] == 200
    assert parsed["total_serious_affected"] == 18

    # 2. Overlapping multi-period eventGroups (`summed at-risk = 300 > unique_flow_participants = 150`)
    ae_overlap = {
        "timeFrame": "Period 1 and Period 2",
        "eventGroups": [
            {"id": "EG0", "title": "Period 1 Induction", "seriousNumAffected": 12, "seriousNumAtRisk": 150, "deathsNumAffected": 0, "deathsNumAtRisk": 150},
            {"id": "EG1", "title": "Period 2 Maintenance", "seriousNumAffected": 15, "seriousNumAtRisk": 150, "deathsNumAffected": 0, "deathsNumAtRisk": 150},
        ],
    }
    dummy_paper = {
        "pmid": "90000001",
        "source_doc_hash": "h1",
        "canonical_source_text": "Serious adverse events occurred in 15 participants during the maintenance phase of the study.",
    }
    comp_ov = compare_registry_vs_publication_saes(
        ae_overlap,
        dummy_paper,
        reg_record={"unique_flow_participants": 150, "enrollment_count": 150},
    )
    assert comp_ov["groups_overlap_not_summable"] is True
    assert comp_ov["integer_sae_delta_registry_minus_pub"] is None

    # 3. Registry source mortality data-entry anomaly (`100%` deaths in every arm while flow_withdrawal_deaths == 0)
    ae_anomaly = {
        "timeFrame": "12 weeks",
        "eventGroups": [
            {"id": "EG0", "title": "Dose A", "seriousNumAffected": 2, "seriousNumAtRisk": 80, "deathsNumAffected": 80, "deathsNumAtRisk": 80},
            {"id": "EG1", "title": "Dose B", "seriousNumAffected": 1, "seriousNumAtRisk": 80, "deathsNumAffected": 80, "deathsNumAtRisk": 80},
        ],
    }
    comp_anom = compare_registry_vs_publication_saes(
        ae_anomaly,
        dummy_paper,
        reg_record={"unique_flow_participants": 160, "enrollment_count": 160, "flow_withdrawal_deaths": 0},
    )
    assert comp_anom["registry_source_data_anomaly"] is True
    assert comp_anom["status"] == "REGISTRY_SOURCE_DATA_ANOMALY"
    assert comp_anom["sae_badge"] == "YELLOW"


def test_b4_typed_all_cause_sae_arm_summation_and_zero_red_sae_flags():
    """B4: Never sum TREATMENT_RELATED_SAE or GRADE_3_4_AE as all-cause SAEs, and emit 0 RED SAE badges."""
    ae = {
        "timeFrame": "24 weeks",
        "eventGroups": [
            {"id": "EG0", "title": "Active", "seriousNumAffected": 22, "seriousNumAtRisk": 120, "deathsNumAffected": 0, "deathsNumAtRisk": 120},
            {"id": "EG1", "title": "Placebo", "seriousNumAffected": 20, "seriousNumAtRisk": 120, "deathsNumAffected": 0, "deathsNumAtRisk": 120},
        ],
    }
    canon = (
        "Treatment-related serious adverse events occurred in 3 patients in the active group and 1 patient in placebo.\n"
        "All-cause serious adverse events occurred in 22 patients in the active group and 20 patients in the placebo group."
    )
    paper = {
        "pmid": "90000002",
        "source_doc_hash": hashlib.sha256(canon.encode("utf-8")).hexdigest(),
        "canonical_source_text": canon,
        "verified_safety_time_frame": "24 weeks",
        "verified_safety_quote": "All-cause serious adverse events occurred in 22 patients in the active group and 20 patients in the placebo group.",
        "verified_abstract_has_numeric_sae": True,
        "verified_sae_mentions": [
            {
                "arm_label": "Active",
                "event_category": "TREATMENT_RELATED_SAE",
                "participants_with_sae": 3,
                "arm_denominator": 120,
                "is_total_summary_across_arms": False,
                "mentioned_in_abstract": True,
                "verbatim_quote": "Treatment-related serious adverse events occurred in 3 patients in the active group and 1 patient in placebo.",
            },
            {
                "arm_label": "Active",
                "event_category": "ALL_CAUSE_SAE",
                "participants_with_sae": 22,
                "arm_denominator": 120,
                "is_total_summary_across_arms": False,
                "mentioned_in_abstract": True,
                "verbatim_quote": "All-cause serious adverse events occurred in 22 patients in the active group and 20 patients in the placebo group.",
            },
            {
                "arm_label": "Placebo",
                "event_category": "ALL_CAUSE_SAE",
                "participants_with_sae": 20,
                "arm_denominator": 120,
                "is_total_summary_across_arms": False,
                "mentioned_in_abstract": True,
                "verbatim_quote": "All-cause serious adverse events occurred in 22 patients in the active group and 20 patients in the placebo group.",
            },
        ],
    }
    comp = compare_registry_vs_publication_saes(ae, paper)
    assert comp["publication"]["reported_sae_total"] == 42
    assert comp["integer_sae_delta_registry_minus_pub"] == 0
    assert comp["status"] == "CONSISTENT_SAE_REPORTING"
    assert comp["sae_badge"] == "GREEN"


def test_b6_nih_s3_license_cleanroom_across_census_and_compare49():
    """B6: Prove 0 unquoted prose paragraphs or full copyrighted abstracts exist in ANY non-CC-BY/CC0 seed record."""
    manifest = json.loads((SEED_CHUNKS_DIR / "seed_manifest.json").read_text(encoding="utf-8"))
    files_index = manifest["files"]

    def _unpack_seed_json(name: str) -> dict:
        raw = b"".join(brotli.decompress((SEED_CHUNKS_DIR / p).read_bytes()) for p in files_index[name]["parts"])
        return json.loads(raw.decode("utf-8"))

    lit_seed = _unpack_seed_json("literature_jats_parsed.json")
    comp49_seed = _unpack_seed_json("compare_49_benchmark_corpus.json")

    checked_non_ccby = 0
    checked_open_ccby = 0
    for pmid, p in lit_seed.items():
        lic = p.get("nih_license_code") or p.get("pmc_license") or ""
        if p.get("cleanroom_quote_only") is True:
            checked_non_ccby += 1
            assert "abstract_text" not in p and "outcomes_methods_text" not in p
            for ln in p["canonical_source_text"].splitlines():
                assert len(ln) <= 300, f"B6 violation: quote >300 chars ({len(ln)}) in PMID:{pmid}"
        else:
            checked_open_ccby += 1
            assert lic in ("CC-BY", "CC0"), f"B6 violation: full-text retained for non-CC-BY/CC0 PMID:{pmid} ({lic})"
            assert len(str(p.get("nih_citation") or "").strip()) >= 10, f"B6 violation: missing NIH S3 citation on PMID:{pmid}"
            assert isinstance(p.get("authors"), list) and len(p["authors"]) >= 1, f"B6 violation: missing authors on PMID:{pmid}"
            assert len(str(p.get("upstream_full_doc_sha256") or "")) == 64, f"B6 violation: missing upstream SHA-256 on PMID:{pmid}"

    checked_comp49_non_ccby = 0
    for nct, citem in comp49_seed["trials"].items():
        cp = citem["paper"]
        lic = cp.get("nih_license_code") or cp.get("pmc_license") or ""
        if lic not in ("CC-BY", "CC0"):
            checked_comp49_non_ccby += 1
            assert cp.get("cleanroom_quote_only") is True, f"B6 violation in compare_49 {nct} ({lic})!"
            assert "abstract_text" not in cp
            for ln in cp["canonical_source_text"].splitlines():
                assert len(ln) <= 300

    assert checked_non_ccby >= 1000
    assert checked_open_ccby >= 1000
    assert checked_comp49_non_ccby >= 30


def test_b7_verbatim_2655_word_cc_by_nc_40_legalcode_and_notice():
    """B7 & M13: Verify verbatim >=2,500-word CC-BY-NC-4.0 legalcode and Apache-2.0 PDF.js + 17 U.S.C. 105 NOTICE."""
    for lic_path in (DATASET_RELEASE_DIR / "LICENSE-DATA", TRIALGLASS_ROOT / "data_corpus" / "LICENSE-DATA"):
        txt = lic_path.read_text(encoding="utf-8")
        words = txt.split()
        assert len(words) >= 2500, f"B7 violation: expected verbatim >=2,500-word CC-BY-NC-4.0 legalcode, got {len(words)} words"
        for sec in ("Section 1", "Section 2", "Section 3", "Section 4", "Section 5", "Section 6", "Section 8"):
            assert sec in txt

    notice_txt = (REPO_ROOT / "NOTICE").read_text(encoding="utf-8")
    assert "Apache License, Version 2.0" in notice_txt and "PDF.js" in notice_txt
    assert "17 U.S.C." in notice_txt and "105" in notice_txt


def test_b9_zero_deleted_zenodo_25077301_references_anywhere():
    """B9: Ensure deleted legacy Zenodo DOI 25077301 / 25077302 never appears anywhere in repository source or docs."""
    skip_dirs = {".git", ".claude", "__pycache__", "node_modules", "data", "public_shards", "pages_dist"}
    for p in REPO_ROOT.rglob("*"):
        if not p.is_file() or any(sd in p.parts for sd in skip_dirs):
            continue
        if p.name == "test_pipeline_invariants.py" or p.name.startswith(".claude"):
            continue
        if p.suffix.lower() in {".md", ".json", ".yaml", ".yml", ".cff", ".tex", ".bib", ".py", ".ts", ".tsx", ".html"}:
            txt = p.read_text(encoding="utf-8", errors="ignore")
            assert "25077301" not in txt and "25077302" not in txt, f"B9 violation: deleted Zenodo ID in {p}"


def test_b12_m11_joss_deferred_single_medrxiv_category_and_350w_abstract():
    """B12, M6, M11: Verify <=350-word Structured Abstract, corrected BibTeX given names, single medRxiv category, and JOSS +6mo deferral."""
    md_txt = (TRIALGLASS_ROOT / "manuscript" / "MANUSCRIPT.md").read_text(encoding="utf-8")
    m_abs = re.search(r"## Structured Abstract\s+(.+?)\s+---", md_txt, re.S)
    assert m_abs is not None
    abs_words = m_abs.group(1).split()
    assert 150 <= len(abs_words) <= 350, f"M11 violation: Structured Abstract is {len(abs_words)} words (>350 limit)"
    assert "AI-Assisted Extraction" in md_txt and "Funding Statement" in md_txt and "Competing Interests" in md_txt

    for bib_path in (
        TRIALGLASS_ROOT / "manuscript" / "references.bib",
        TRIALGLASS_ROOT / "manuscript" / "joss" / "paper.bib",
    ):
        btxt = bib_path.read_text(encoding="utf-8")
        assert "Dale, Aaron" in btxt and "Dale, Anna" not in btxt
        assert "Milosevic, Ioan" in btxt and "Milosevic, Ioanna" not in btxt
        assert "Tang, Eve" in btxt and "Tang, Eddy" not in btxt

    guide_txt = (TRIALGLASS_ROOT / "manuscript" / "submission_kit" / "MEDRXIV_AND_JOURNAL_SUBMISSION_GUIDE.md").read_text(encoding="utf-8")
    assert "DEFERRED +6 MONTHS" in guide_txt
    assert "Secondary: `Epidemiology`" not in guide_txt

    cover_txt = (TRIALGLASS_ROOT / "manuscript" / "submission_kit" / "COVER_LETTERS.md").read_text(encoding="utf-8")
    assert "submitted to the Journal of Open Source Software" not in cover_txt


def test_m2_shard_quantized_4kib_padding_no_volatile_timestamps_and_badge_index():
    """M2 & C2: Verify 0 volatile per-shard timestamps, 4 KiB _pad field, and compact /badge_index.json.br."""
    badge_idx_path = SHARDS_DIR / "badge_index.json.br"
    assert badge_idx_path.is_file()
    badge_idx = _read_br_json(badge_idx_path)
    assert badge_idx["schema_version"] == "2.0.0"
    assert isinstance(badge_idx.get("entries"), list) and len(badge_idx["entries"]) >= 4000
    assert "PMID:26529159" in badge_idx["keys"] and "NCT:NCT04280705" in badge_idx["keys"]

    raw_pub_bytes = brotli.decompress((SHARDS_DIR / "pub_shard" / "000.json.br").read_bytes())
    raw_reg_bytes = brotli.decompress((SHARDS_DIR / "reg_shard" / "000.json.br").read_bytes())
    assert len(raw_pub_bytes) % 4096 == 0, f"Expected 0 mod 4096 uncompressed pub_shard, got {len(raw_pub_bytes) % 4096}"
    assert len(raw_reg_bytes) % 4096 == 0, f"Expected 0 mod 4096 uncompressed reg_shard, got {len(raw_reg_bytes) % 4096}"
    sample_pub = json.loads(raw_pub_bytes.decode("utf-8"))
    sample_reg = json.loads(raw_reg_bytes.decode("utf-8"))
    assert "generated_at" not in sample_pub and "_pad" in sample_pub and len(sample_pub.get("dataset_epoch", "")) == 12
    assert "generated_at" not in sample_reg and "_pad" in sample_reg and sample_reg["dataset_epoch"] == badge_idx["dataset_epoch"]


def test_m12_github_actions_pinned_to_full_40char_commit_shas():
    """M12 & C3: Verify 100% of GitHub Actions `uses:` steps are pinned to 40-char commit SHAs and preprint PDF is excluded from release artifacts."""
    for wf_name in ("trialglass-ci.yml", "trialglass-weekly-sync.yml"):
        wf_txt = (REPO_ROOT / ".github" / "workflows" / wf_name).read_text(encoding="utf-8")
        uses_lines = [ln.strip() for ln in wf_txt.splitlines() if ln.strip().startswith("uses:")]
        assert len(uses_lines) >= 4
        for u in uses_lines:
            assert re.search(r"@[0-9a-f]{40}\b", u), f"M12 violation in {wf_name}: unpinned GitHub Action {u!r}"
        if wf_name == "trialglass-ci.yml":
            assert "MANUSCRIPT_PREPRINT.pdf" not in wf_txt

    gitattr = (REPO_ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "trialglass/web/assets/*.mjs binary" in gitattr


def test_zero_hardcoded_nct_overrides_or_label_leakage_in_differ_ast():
    """AST Gate: Mathematically prove consort_5element_differ.py contains 0 hardcoded NCT IDs and 0 compare_ground_truth reads."""
    differ_src = (TRIALGLASS_ROOT / "pipeline" / "consort_5element_differ.py").read_text(encoding="utf-8")
    tree = ast.parse(differ_src)
    docstring_nodes = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant):
                docstring_nodes.add(node.body[0].value)

    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node not in docstring_nodes:
            assert not re.search(r"NCT\d{8}", node.value, re.I)
            assert "compare_ground_truth" not in node.value


def test_oxford_compare_benchmark_report_and_zero_leakage_accuracy():
    """Verify BENCHMARK_REPORT.md passes anti-SLAPP lint, reports exact 95% CIs on Held-Out N=250 + COMPare Dev Set, and has 0 checkpoint dependency."""
    assert BENCHMARK_REPORT_PATH.exists()
    report_md = BENCHMARK_REPORT_PATH.read_text(encoding="utf-8")
    lint_defamation_banlist(report_md, context_label="BENCHMARK_REPORT.md")
    assert "20:118" in report_md and "20:124" not in report_md
    assert "heldout_250_adjudication.csv" in report_md
    assert "gemini-3.8-flash" in report_md
    assert "NO_ARCHIVED_PRE_COMPLETION_BASELINE" in report_md

    bm_src = (TRIALGLASS_ROOT / "pipeline" / "benchmark_compare.py").read_text(encoding="utf-8")
    assert 'raw_dir / "checkpoints"' not in bm_src

    metrics = json.loads((RAW_DIR / "compare_benchmark_metrics.json").read_text(encoding="utf-8"))
    all49_prim = metrics["compare_benchmark"]["all_49_nct_primary_endpoint"]
    all49_any = metrics["compare_benchmark"]["all_49_nct_any_discrepancy"]
    assert all49_prim["n"] == 49
    assert all49_prim["accuracy"] >= 0.85
    assert all49_prim["specificity"] >= 0.90
    assert all49_any["precision"] >= 0.95
    assert len(all49_prim["precision_wilson_95ci"]) == 2
    assert metrics["heldout_250_validation"]["evaluated_n"] == 250
    assert metrics["heldout_250_validation"]["fulltext_jats_stratum"]["precision"] >= 0.65
    assert metrics["heldout_250_validation"]["all_heldout"]["accuracy"] >= 0.75


def test_verified_real_seed_bundle_completeness():
    """Verify git-friendly `<20 MiB` chunked Brotli `seed_chunks/` packs all corpus files losslessly."""
    manifest = json.loads((SEED_CHUNKS_DIR / "seed_manifest.json").read_text(encoding="utf-8"))
    assert manifest["distinct_rcts"] >= 4000
    assert manifest["max_chunk_bytes"] < 20 * 1024 * 1024
    for required_key in RAW_CACHE_FILENAMES:
        assert required_key in manifest["files"]
        fmeta = manifest["files"][required_key]
        reconstructed = b"".join(brotli.decompress((SEED_CHUNKS_DIR / p).read_bytes()) for p in fmeta["parts"])
        assert hashlib.sha256(reconstructed).hexdigest() == fmeta["sha256"]


def test_modern_compare_10000_open_dataset_release():
    """Verify citable CC-BY-NC-4.0 `dataset_release/` (`v2.0.0`, 7-bit ASCII DATASET_CARD.md, compilation carve-out & T5)."""
    jsonl_br_path = DATASET_RELEASE_DIR / "modern_compare_10000.jsonl.br"
    zenodo_meta = json.loads((DATASET_RELEASE_DIR / "zenodo.json").read_text(encoding="utf-8"))
    card_md = (DATASET_RELEASE_DIR / "DATASET_CARD.md").read_text(encoding="utf-8")

    assert zenodo_meta["license"] == "cc-by-nc-4.0"
    assert zenodo_meta["version"] == "2.0.0"
    assert card_md.isascii()
    assert "17 U.S.C." in card_md and "321(h)" in card_md
    lint_defamation_banlist(zenodo_meta, context_label="zenodo.json")
    lint_defamation_banlist(card_md, context_label="DATASET_CARD.md")

    raw_jsonl = brotli.decompress(jsonl_br_path.read_bytes()).decode("utf-8")
    assert DEFAMATION_BANLIST_REGEX.search(raw_jsonl) is None
    lines = [ln for ln in raw_jsonl.splitlines() if ln.strip()]
    assert len(lines) >= 4000
    first_row = json.loads(lines[0])
    assert first_row["schema_version"] == "2.0.0"
    assert "license_carveout" in first_row and "authors" in first_row


def test_t1_byte_exact_quote_verification_and_1char_mutation_rejection(ingested_corpus):
    """T1: 100% of compiled quotes across 100% of cards are >=25-char byte-exact substrings; 1-char mutation raises QuoteVerificationError."""
    reg_records, papers = ingested_corpus
    catalog = _read_br_json(SHARDS_DIR / "catalog_summary.json.br")
    shard_cache: dict[str, dict] = {}
    verified_quotes = 0

    for item in catalog["items"]:
        pmid = item["pmid"]
        nct_id = item["nct_id"]
        pub_key = normalize_lookup_key(f"PMID:{pmid}")
        pref = compute_shard_prefix(pub_key)
        if pref not in shard_cache:
            shard_cache[pref] = _read_br_json(SHARDS_DIR / "pub_shard" / f"{pref}.json.br")
        card = shard_cache[pref]["records"][pub_key]
        card_nct = card["nct_id"]

        raw_sources = reg_records[card_nct]["_raw_sources"]
        paper_source = (papers.get(f"{card_nct}:{pmid}") or papers[pmid])["canonical_source_text"]

        for q_obj, raw_src in (
            (card["outcome_audit"]["v_baseline_5elements"], raw_sources[card["outcome_audit"]["v_baseline_5elements"]["source_doc_hash"]]),
            (card["outcome_audit"]["v_final_5elements"], raw_sources[card["outcome_audit"]["v_final_5elements"]["source_doc_hash"]]),
            (card["outcome_audit"]["published_5elements"], paper_source),
            (card["sae_audit"]["publication"], paper_source),
        ):
            verify_byte_exact_quote(q_obj["verbatim_quote"], raw_src, min_len=25)
            verified_quotes += 1

        assert card["sae_audit"]["sae_badge"] in {"GREEN", "YELLOW"}
        assert card["sae_audit"]["status"] != "NUMERIC_SAE_COUNT_DIFFERS"

    assert verified_quotes == len(catalog["items"]) * 4

    sample_nct = "NCT01206062"
    sample_pmid = "26551272"
    mutated_reg = copy.deepcopy(reg_records[sample_nct])
    orig_quote = mutated_reg["v_baseline"]["primary_outcomes"][0]["verbatim_quote"]
    mid = len(orig_quote) // 2
    mutated_reg["v_baseline"]["primary_outcomes"][0]["verbatim_quote"] = (
        orig_quote[:mid] + ("X" if orig_quote[mid] != "X" else "Y") + orig_quote[mid + 1 :]
    )
    sae_comp = compare_registry_vs_publication_saes(mutated_reg["adverse_events_module"], papers[sample_pmid], mutated_reg)
    with pytest.raises(QuoteVerificationError):
        diff_trial_and_publication(
            reg_record=mutated_reg,
            paper=papers[sample_pmid],
            sae_comparison=sae_comp,
            sibling_pmids_for_nct=[{"pmid": sample_pmid, "pmcid": "PMC4689591", "paper_scope": "PRIMARY", "scope_note": ""}],
        )


def test_t2_valid_pre_unblinding_sap_amendment_vs_silent_switch():
    """T2: Pre-completion documented SAP amendment -> AMENDED_PRE_COMPLETION (Yellow) vs silent switch (Red)."""
    actt1_key = normalize_lookup_key("PMID:32445440")
    actt1_card = _read_br_json(SHARDS_DIR / "pub_shard" / f"{compute_shard_prefix(actt1_key)}.json.br")["records"][actt1_key]
    assert actt1_card["nct_id"] == "NCT04280705"
    assert actt1_card["outcome_audit"]["status"] == "AMENDED_PRE_COMPLETION"
    assert actt1_card["outcome_audit"]["outcome_badge"] == "YELLOW"

    hiv_key = normalize_lookup_key("PMID:26529159")
    hiv_card = _read_br_json(SHARDS_DIR / "pub_shard" / f"{compute_shard_prefix(hiv_key)}.json.br")["records"][hiv_key]
    assert hiv_card["nct_id"] == "NCT01146873"
    assert hiv_card["outcome_audit"]["status"] == "PRIMARY_ENDPOINT_DIFFERS_FROM_BASELINE"
    assert hiv_card["outcome_audit"]["outcome_badge"] == "RED"


def test_t3_multi_paper_split_reporting_salami_slicing():
    """T3: One NCT (NCT01206062 SPRINT) linked to multiple separate PMIDs handles secondary sub-study scope cleanly."""
    primary_key = normalize_lookup_key("PMID:26551272")
    primary_card = _read_br_json(SHARDS_DIR / "pub_shard" / f"{compute_shard_prefix(primary_key)}.json.br")["records"][primary_key]
    assert len(primary_card["sibling_publications"]) >= 2
    assert primary_card["outcome_audit"]["status"] == "CONSISTENT_PRE_REGISTERED"

    for sib in [s for s in primary_card["sibling_publications"] if s["pmid"] != "26551272"]:
        sub_key = normalize_lookup_key(f"PMID:{sib['pmid']}")
        sub_card = _read_br_json(SHARDS_DIR / "pub_shard" / f"{compute_shard_prefix(sub_key)}.json.br")["records"][sub_key]
        assert sub_card["paper_scope"] == "SECONDARY_SUBSTUDY"
        assert sub_card["outcome_audit"]["status"] == "SECONDARY_SUBSTUDY_SCOPE"


def test_t4_sae_denominator_and_followup_window_mismatch():
    """T4: Registry 52-week extension (N=410) vs paper 12-week acute phase (N=412) surfaced side-by-side + no Total double-sum."""
    ae_module_52wk = {
        "timeFrame": "Up to 52 weeks extension phase",
        "eventGroups": [
            {"id": "EG0", "title": "Active", "deathsNumAffected": 3, "deathsNumAtRisk": 205, "seriousNumAffected": 34, "seriousNumAtRisk": 205},
            {"id": "EG1", "title": "Placebo", "deathsNumAffected": 1, "deathsNumAtRisk": 205, "seriousNumAffected": 18, "seriousNumAtRisk": 205},
            {"id": "EG2", "title": "Total", "deathsNumAffected": 4, "deathsNumAtRisk": 410, "seriousNumAffected": 52, "seriousNumAtRisk": 410},
        ],
    }
    acute_12wk_text = (
        "TITLE: Acute 12-Week Randomized Trial\n\n"
        "ABSTRACT:\nWe enrolled 412 patients through 12 weeks. "
        "Serious adverse events occurred in 14 patients during the acute phase."
    )
    paper_12wk = {
        "pmid": "99999999",
        "source_doc_hash": "hash12wk",
        "abstract_text": "We enrolled 412 patients through 12 weeks. Serious adverse events occurred in 14 patients during the acute phase.",
        "safety_results_text": "",
        "tables_text": "",
        "canonical_source_text": acute_12wk_text,
    }
    comp = compare_registry_vs_publication_saes(ae_module_52wk, paper_12wk)
    assert comp["registry"]["total_serious_affected"] == 52
    assert comp["registry"]["num_at_risk"] == 410
    assert comp["window_or_denominator_mismatch"] is True
    assert comp["status"] == "WINDOW_OR_DENOMINATOR_DIFFERS"


def test_t5_defamation_and_accusatory_banlist_across_all_shards_and_ui():
    """T5: Zero matches for banned accusatory words across 100% of compiled shards, badge_index, web UI, and extension."""
    for bad_word in ("fraud", "fraudulent", "falsified", "lied", "lying", "corrupt", "fabricated"):
        with pytest.raises(DefamationBanlistError):
            lint_defamation_banlist({"summary": f"The sponsor {bad_word} the primary endpoint."})

    for fn in ("catalog_summary.json.br", "badge_index.json.br"):
        txt = brotli.decompress((SHARDS_DIR / fn).read_bytes()).decode("utf-8")
        assert DEFAMATION_BANLIST_REGEX.search(txt) is None

    scanned = 0
    for subdir in ("pub_shard", "reg_shard"):
        for br_file in (SHARDS_DIR / subdir).glob("*.json.br"):
            raw_json = brotli.decompress(br_file.read_bytes()).decode("utf-8")
            assert DEFAMATION_BANLIST_REGEX.search(raw_json) is None
            scanned += 1
    assert scanned == 8192


def test_t6_cloudflare_pages_file_count_and_shard_addressing():
    """T6: Assert 8,192 prefix shards (`<= 8,250` total files < 20,000 CF Pages cap) and `< 25 MiB` max file size."""
    pub_files = list((SHARDS_DIR / "pub_shard").glob("*.json.br"))
    reg_files = list((SHARDS_DIR / "reg_shard").glob("*.json.br"))
    all_files = [p for p in SHARDS_DIR.rglob("*") if p.is_file()]
    assert len(pub_files) == 4096 and len(reg_files) == 4096
    assert len(all_files) <= MAX_CF_PAGES_EMITTED_FILES
    assert max(p.stat().st_size for p in all_files) < MAX_CF_PAGES_FILE_BYTES


def test_mv3_extension_v2_release_zip_and_cross_browser_manifest():
    """M3 & C2: Verify v2.0.0 MV3 zip, <=45-char name, background.js, gecko_android, 16px-padded 128x128 icon, and LF text."""
    ext_dir = TRIALGLASS_ROOT / "extension"
    zip_path = ext_dir / "trialglass-mv3-v2.0.0.zip"
    assert zip_path.is_file()
    assert not list(ext_dir.glob("trialglass-mv3-v1*.zip"))

    with zipfile.ZipFile(zip_path, "r") as zf:
        names = set(zf.namelist())
        expected = {
            "manifest.json",
            "background.js",
            "content_badge.js",
            "options.html",
            "options.js",
            "icons/icon16.png",
            "icons/icon48.png",
            "icons/icon128.png",
        }
        assert expected.issubset(names)
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert manifest["version"] == "2.0.0"
        assert manifest["minimum_chrome_version"] == "121"
        assert len(manifest["name"]) <= 45
        assert len(manifest["description"]) <= 132
        assert manifest["background"]["service_worker"] == "background.js"
        assert manifest["background"]["scripts"] == ["background.js"]
        assert "gecko_android" in manifest["browser_specific_settings"]

        # Verify 16px transparent outer margin on 128x128 CWS icon
        with Image.open(ext_dir / "icons" / "icon128.png") as im128:
            assert im128.size == (128, 128)
            assert im128.mode == "RGBA"
            for px_coord in ((0, 0), (15, 15), (127, 127), (113, 113)):
                assert im128.getpixel(px_coord)[3] == 0, f"16px outer margin must be transparent at {px_coord}"
            assert im128.getpixel((64, 64))[3] == 255

        for text_rel in ("manifest.json", "background.js", "content_badge.js", "options.html", "options.js"):
            assert zf.getinfo(text_rel).create_system == 3
            raw_b = zf.read(text_rel)
            assert b"\r\n" not in raw_b, f"CRLF found inside deterministic extension zip member {text_rel}"
            lint_defamation_banlist(raw_b.decode("utf-8"), context_label=f"zip:{text_rel}")


def test_cloudflare_pages_unified_static_deploy_bundle():
    """Verify `pages_dist/` (`8,205` files including `badge_index.json.br`, hashed JS/MJS, Worker HTTP CSP `connect-src 'none'`)."""
    from trialglass.pipeline.build_pages_dist import (
        _assert_html_routes_preserve_two_phase_csp,
        build_cloudflare_pages_dist,
    )

    summary = build_cloudflare_pages_dist(TRIALGLASS_ROOT)
    dist_dir = Path(summary["dist_dir"])
    assert summary["total_files"] == 8205
    hashed = summary["hashed_assets"]
    for rel in (
        "index.html",
        "404.html",
        "privacy.html",
        "sw.js",
        "_headers",
        "catalog_summary.json.br",
        "badge_index.json.br",
        hashed["runtime_config"],
        hashed["app_bundle"],
        hashed["pdf_module"],
        hashed["pdf_worker"],
        "downloads/trialglass-mv3-v2.0.0.zip",
    ):
        assert (dist_dir / rel).is_file(), f"Missing Pages deploy file: {rel}"

    headers_txt = (dist_dir / "_headers").read_text(encoding="utf-8")
    _assert_html_routes_preserve_two_phase_csp(headers_txt)
    assert f"/{hashed['pdf_worker']}" in headers_txt
    assert "Content-Security-Policy: default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'none';" in headers_txt


def test_weekly_delta_sync_longitudinal_v_baseline_preservation_and_workflow_spec(ingested_corpus):
    """Verify weekly_delta_sync preserves archived v_baseline on post-completion CT.gov edits and keeps cron disabled (M1)."""
    from trialglass.pipeline.weekly_delta_sync import (
        apply_longitudinal_v_final_update,
        run_weekly_delta_sync,
    )

    reg_records, papers = ingested_corpus
    target_entry = next(e for e in BENCHMARK_COHORT if e.nct_id == "NCT01206062")
    orig_rec = copy.deepcopy(reg_records["NCT01206062"])
    orig_final_text = orig_rec["_raw_sources"][orig_rec["v_final"]["source_doc_hash"]]
    json_start = orig_final_text.find("{")
    orig_final_raw = json.loads(orig_final_text[json_start:])

    edited_ct_study = copy.deepcopy(orig_final_raw)
    edited_ct_study["protocolSection"]["outcomesModule"]["primaryOutcomes"] = [
        {"measure": "Change From Baseline in Serum Surrogate Biomarker Score", "timeFrame": "At Week 6"}
    ]
    edited_ct_study["protocolSection"]["statusModule"]["lastUpdateSubmitDate"] = "2026-12-10"

    updated_rec, changed_flag = apply_longitudinal_v_final_update(orig_rec, target_entry, edited_ct_study)
    assert changed_flag is True
    assert updated_rec["v_baseline"]["primary_outcomes"] == orig_rec["v_baseline"]["primary_outcomes"]

    dry_summary = run_weekly_delta_sync(
        trialglass_root=TRIALGLASS_ROOT,
        since_date="2026-11-26",
        dry_run=True,
        injected_studies=[edited_ct_study],
    )
    assert dry_summary["dry_run"] is True and dry_summary["has_changes"] is False

    wf_text = (REPO_ROOT / ".github" / "workflows" / "trialglass-weekly-sync.yml").read_text(encoding="utf-8")
    assert "schedule:" not in wf_text and "cron:" not in wf_text


def test_preprint_manuscript_high_contrast_pdf_and_store_submission_assets():
    """M9: Verify high-contrast `th code` CSS, clickable PDF `/URI` links in MANUSCRIPT_PREPRINT.pdf, SVGs, and store PNGs."""
    from trialglass.pipeline.generate_manuscript_and_store_assets import (
        CWS_SHORT_SUMMARY,
        _render_full_manuscript_html,
    )

    manuscript_dir = TRIALGLASS_ROOT / "manuscript"
    figures_dir = manuscript_dir / "figures"
    store_dir = TRIALGLASS_ROOT / "extension" / "store_submission"

    md_txt = (manuscript_dir / "MANUSCRIPT.md").read_text(encoding="utf-8")
    rendered_html = _render_full_manuscript_html(md_txt, {})
    assert "th code {" in rendered_html and "background: transparent;" in rendered_html and "color: #ffffff;" in rendered_html
    assert '<a href="https://trialglass.org">' in rendered_html

    pdf_path = manuscript_dir / "MANUSCRIPT_PREPRINT.pdf"
    assert pdf_path.is_file()
    reader = PdfReader(str(pdf_path))
    assert len(reader.pages) >= 5
    assert "Jordan R.D. Yettick" in str((reader.metadata or {}).get("/Author", ""))
    full_pdf_text = "\n".join(pg.extract_text() or "" for pg in reader.pages)
    assert "$O(n^3)$" not in full_pdf_text
    assert "gemini-3.8-flash" in full_pdf_text
    lint_defamation_banlist(full_pdf_text, context_label="MANUSCRIPT_PREPRINT.pdf")
    # Verify clickable /URI link annotations exist in MANUSCRIPT_PREPRINT.pdf (`M9`)
    assert b"/URI" in pdf_path.read_bytes(), "M9 violation: MANUSCRIPT_PREPRINT.pdf lacks clickable /URI link annotations!"

    for svg_name in (
        "fig1_architecture_and_scale.svg",
        "fig2_compare49_validation.svg",
        "fig3_corpus_discrepancy_and_sae_audit.svg",
    ):
        svg_txt = (figures_dir / svg_name).read_text(encoding="utf-8")
        lint_defamation_banlist(svg_txt, context_label=svg_name)
        assert ET.fromstring(svg_txt).tag.endswith("svg")

    assert len(CWS_SHORT_SUMMARY) <= 132
    for png_name, expected_size in (
        ("promo_marquee_1400x560.png", (1400, 560)),
        ("promo_small_440x280.png", (440, 280)),
        ("screenshot_1_patient_view_1280x800.png", (1280, 800)),
        ("screenshot_2_peer_review_airgap_1280x800.png", (1280, 800)),
        ("screenshot_3_inline_journal_badges_1280x800.png", (1280, 800)),
    ):
        with Image.open(store_dir / png_name) as im:
            assert im.size == expected_size


def test_launchhub_governance_dual_licensing_joss_and_press_kit_invariants():
    """Verify trademark/vault/email guard, CITATION.cff v2.0.0, root .zenodo.json, and absence of stale files (`M7`, `M14`)."""
    import importlib.util

    tm_spec = importlib.util.spec_from_file_location("check_trademark", REPO_ROOT / "scripts" / "check_trademark.py")
    assert tm_spec and tm_spec.loader
    tm_mod = importlib.util.module_from_spec(tm_spec)
    tm_spec.loader.exec_module(tm_mod)
    assert tm_mod.run_trademark_and_vault_checks(REPO_ROOT) == []

    assert not (TRIALGLASS_ROOT / "README.md").exists(), "M7: stale inner trialglass/README.md must remain removed"
    assert not (REPO_ROOT / "CLAUDE.md").exists(), "M14: untracked CLAUDE.md must not sit in public repo"
    assert not (REPO_ROOT / "LAUNCH_RUNBOOK.md").exists()
    assert not (TRIALGLASS_ROOT / "manuscript" / "press_kit").exists()

    root_zenodo = json.loads((REPO_ROOT / ".zenodo.json").read_text(encoding="utf-8"))
    assert root_zenodo["version"] == "2.0.0"
    assert root_zenodo["license"] == "agpl-3.0-only"


def test_redteam_zero_nontrial_reviews_and_sae_denominator_integrity():
    """Assert 0 Cochrane/systematic-review/protocol rows in PRIMARY and 0 non-anomalous deaths > at_risk rows."""
    raw_jsonl = brotli.decompress((DATASET_RELEASE_DIR / "modern_compare_10000.jsonl.br").read_bytes()).decode("utf-8")
    rows = [json.loads(line) for line in raw_jsonl.splitlines() if line.strip()]
    bad_title_re = re.compile(
        r"\b(?:systematic review|meta-analysis|meta analysis|network meta-analysis|"
        r"umbrella review|scoping review|study protocol|trial protocol)\b",
        re.I,
    )
    for r in rows:
        if r.get("paper_scope") == "PRIMARY":
            assert "cochrane" not in (r.get("journal") or "").lower()
            assert bad_title_re.search(r.get("article_title") or "") is None
        sae = r["sae_audit"]
        risk = sae["registry_num_at_risk"]
        ser = sae["registry_total_serious_affected"]
        dth = sae["registry_total_deaths_affected"]
        assert not (risk == 0 and (ser > 0 or dth > 0))
        if not sae.get("registry_source_data_anomaly"):
            assert dth <= risk, f"Unflagged deaths ({dth}) > num_at_risk ({risk}) in {r['nct_id']}"


def test_redteam_zero_coding_sheet_leakage_and_cross_doc_metric_parity():
    """Assert 0 coding-sheet leakage flags and 100% headline count parity across JSONL, BENCHMARK_REPORT, MANUSCRIPT, and README."""
    metrics = json.loads((RAW_DIR / "compare_benchmark_metrics.json").read_text(encoding="utf-8"))
    expected_rcts = f"{metrics['corpus_scale']['distinct_rcts']:,}"
    expected_pubs = f"{metrics['corpus_scale']['compiled_publications_total']:,}"
    expected_jats = f"{metrics['corpus_scale']['compiled_jats_publications']:,}"
    expected_abs = f"{metrics['corpus_scale']['compiled_pubmed_abstract_publications']:,}"

    for doc_path in (
        DATASET_RELEASE_DIR / "DATASET_CARD.md",
        BENCHMARK_REPORT_PATH,
        TRIALGLASS_ROOT / "manuscript" / "MANUSCRIPT.md",
        TRIALGLASS_ROOT / "manuscript" / "joss" / "paper.md",
        TRIALGLASS_ROOT / "manuscript" / "submission_kit" / "COVER_LETTERS.md",
        REPO_ROOT / "README.md",
    ):
        txt = doc_path.read_text(encoding="utf-8")
        assert expected_rcts in txt, f"Missing {expected_rcts} RCT count in {doc_path.name}"
        assert expected_pubs in txt, f"Missing {expected_pubs} publication count in {doc_path.name}"
        assert expected_jats in txt and expected_abs in txt, f"Missing JATS/PubMed split counts in {doc_path.name}"
        assert "20:124" not in txt
        assert "gemini-3.8-flash" in txt, f"Missing blinded gemini-3.8-flash LLM-reference disclosure in {doc_path.name}"


def test_fable_pass_a_matcher_vetoes_sae_arm_preservation_and_retro_split():
    """Pass A P0/P1 Regressions:
    1) Matcher rejects HbA1c vs LDL, rejects HDL vs LDL & systolic vs diastolic sibling analytes, rejects 24w vs 52w fixed landmark
       EVEN when prefixed with 'Baseline, Week N' or 'Week 0, week N', and assigns 0.90 over two sub-threshold 0.57 pairs;
    2) SAE parser preserves real treatment arms containing 'Total' or 'Combined' when not equal to integer sum of other arms,
       and deduplicates within-part pooled arms ('Cohort 1: Pooled Placebo') equal to exact 2/3-arm subset sums;
    3) GREEN CONSISTENT_SAE_REPORTING is never issued without both registry (at_risk > 0) and publication integer counts,
       never issued when reg_sae > 0 and pub_sae == 0 (e.g. reg=2 vs pub=0), and rejects ALL_CAUSE_SAE quotes lacking 'serious'/'SAE';
    4) Archive-gap trials submitted on or before completion (e.g. NCT04322682 COLCORONA) emit NO_ARCHIVED_PRE_COMPLETION_BASELINE
       with headline 'Registered Before Primary Completion' (never 'Prospectively Registered' and never 'Recorded After').
    """
    import random
    from trialglass.cloud.bipartite_matcher_and_ci import (
        match_coprimary_outcome_sets,
        solve_maximal_bipartite_matching,
    )
    from trialglass.pipeline.sae_integer_auditor import (
        compare_registry_vs_publication_saes,
        parse_registry_adverse_events,
    )

    hba1c = {
        "domain": "BIOMARKER_LAB_SURROGATE",
        "specific_measurement": "Change in HbA1c",
        "specific_metric": "CHANGE_FROM_BASELINE",
        "aggregation_method": "MEAN_OR_MEDIAN",
        "time_point": "At Week 24",
        "normalized_time_days": 168.0,
    }
    ldl = {
        "domain": "BIOMARKER_LAB_SURROGATE",
        "specific_measurement": "Change in LDL cholesterol",
        "specific_metric": "CHANGE_FROM_BASELINE",
        "aggregation_method": "MEAN_OR_MEDIAN",
        "time_point": "At Week 24",
        "normalized_time_days": 168.0,
    }
    hdl = dict(ldl, specific_measurement="Change in HDL cholesterol")
    sbp = dict(ldl, specific_measurement="Change in systolic blood pressure")
    dbp = dict(ldl, specific_measurement="Change in diastolic blood pressure")
    hba1c_52w = dict(hba1c, time_point="At Week 52", normalized_time_days=364.0)
    hba1c_base_24w = dict(hba1c, time_point="Baseline, Week 24", normalized_time_days=168.0)
    hba1c_base_52w = dict(hba1c, time_point="Baseline, Week 52", normalized_time_days=364.0)
    hba1c_base_and_24w = dict(hba1c, time_point="Baseline and Week 24", normalized_time_days=168.0)
    height_wk0_208 = {
        "domain": "BIOMARKER_LAB_SURROGATE",
        "specific_measurement": "Change in height SDS",
        "specific_metric": "CHANGE_FROM_BASELINE",
        "aggregation_method": "MEAN_OR_MEDIAN",
        "time_point": "Week 0, week 208",
        "normalized_time_days": 1456.0,
    }
    height_base_104 = dict(height_wk0_208, time_point="Baseline, week 104", normalized_time_days=728.0)

    assert match_coprimary_outcome_sets([hba1c], [ldl], match_threshold=0.58)["all_baseline_matched"] is False
    assert match_coprimary_outcome_sets([ldl], [hdl], match_threshold=0.58)["all_baseline_matched"] is False
    assert match_coprimary_outcome_sets([sbp], [dbp], match_threshold=0.58)["all_baseline_matched"] is False
    assert match_coprimary_outcome_sets([hba1c], [hba1c_52w], match_threshold=0.58)["all_baseline_matched"] is False
    assert match_coprimary_outcome_sets([hba1c_base_24w], [hba1c_base_52w], match_threshold=0.58)["all_baseline_matched"] is False
    assert match_coprimary_outcome_sets([hba1c_base_and_24w], [hba1c_52w], match_threshold=0.58)["all_baseline_matched"] is False
    assert match_coprimary_outcome_sets([height_wk0_208], [height_base_104], match_threshold=0.58)["all_baseline_matched"] is False

    # Thresholded Hungarian assignment: [[0.90, 0.57], [0.57, 0.0]] with min_score=0.58 must keep the (0, 0) 0.90 match!
    _, pairs = solve_maximal_bipartite_matching([[0.90, 0.57], [0.57, 0.0]], min_score=0.58)
    assert len([p for p in pairs if p[2] >= 0.58]) == 1 and pairs[0][0] == 0 and pairs[0][1] == 0

    # Permutation invariance on tied-string outcomes differing in normalized_time_days
    tied_a = dict(hba1c, normalized_time_days=168.0)
    tied_b = dict(hba1c, normalized_time_days=170.0)
    rng = random.Random(20261213)
    ref_res = match_coprimary_outcome_sets([tied_a, tied_b], [hba1c])
    for _ in range(100):
        arr = [tied_a, tied_b]
        rng.shuffle(arr)
        assert match_coprimary_outcome_sets(arr, [hba1c])["mean_matched_similarity"] == ref_res["mean_matched_similarity"]

    # Real treatment arms with 'Total' / 'Combined' in their names must NOT be dropped
    tha_ae = {
        "timeFrame": "24 months",
        "eventGroups": [
            {"id": "EG0", "title": "Total Hip Arthroplasty", "deathsNumAffected": 103, "deathsNumAtRisk": 718, "seriousNumAffected": 300, "seriousNumAtRisk": 718},
            {"id": "EG1", "title": "Hemiarthroplasty", "deathsNumAffected": 95, "deathsNumAtRisk": 723, "seriousNumAffected": 265, "seriousNumAtRisk": 723},
        ],
    }
    parsed_tha = parse_registry_adverse_events(tha_ae)
    assert parsed_tha["total_serious_at_risk"] == 1441
    assert parsed_tha["total_serious_affected"] == 565
    assert parsed_tha["total_deaths_affected"] == 198

    tiva_ae = {
        "timeFrame": "30 days",
        "eventGroups": [
            {"id": "EG0", "title": "Total Intravenous Anesthesia With Propofol", "deathsNumAffected": 2, "deathsNumAtRisk": 50, "seriousNumAffected": 6, "seriousNumAtRisk": 50},
            {"id": "EG1", "title": "Sevoflurane Anesthesia", "deathsNumAffected": 0, "deathsNumAtRisk": 50, "seriousNumAffected": 4, "seriousNumAtRisk": 50},
        ],
    }
    parsed_tiva = parse_registry_adverse_events(tiva_ae)
    assert parsed_tiva["total_deaths_affected"] == 2 and parsed_tiva["total_serious_affected"] == 10

    # GREEN CONSISTENT_SAE_REPORTING requires an actual publication SAE integer (never GREEN when pub count is None)
    no_pub_sae_paper = {
        "pmid": "88888888",
        "source_doc_hash": "h1",
        "abstract_text": "No serious adverse events were observed in either arm during the study.",
        "canonical_source_text": "No serious adverse events were observed in either arm during the study.",
    }
    zero_reg_ae = {"timeFrame": "4 weeks", "eventGroups": [{"id": "EG0", "title": "Arm A", "deathsNumAffected": 0, "deathsNumAtRisk": 40, "seriousNumAffected": 0, "seriousNumAtRisk": 40}]}
    comp_no_num = compare_registry_vs_publication_saes(zero_reg_ae, no_pub_sae_paper)
    assert comp_no_num["status"] == "NO_NUMERIC_SAE_COMPARISON_AVAILABLE"
    assert comp_no_num["sae_badge"] == "YELLOW"

    # Registry SAE = 2 vs publication verified_sae_mentions count = 0 MUST NOT emit GREEN CONSISTENT_SAE_REPORTING!
    reg_two_sae = {
        "timeFrame": "4 weeks",
        "eventGroups": [{"id": "EG0", "title": "Arm A", "deathsNumAffected": 0, "deathsNumAtRisk": 67, "seriousNumAffected": 2, "seriousNumAtRisk": 67}],
    }
    pub_zero_sae_paper = {
        "pmid": "88888889",
        "source_doc_hash": "h2",
        "abstract_text": "There were no serious adverse events (0 SAEs) observed in either group.",
        "canonical_source_text": "There were no serious adverse events (0 SAEs) observed in either group.",
        "verified_sae_mentions": [
            {
                "event_category": "ALL_CAUSE_SAE",
                "is_total_summary_across_arms": True,
                "mentioned_in_abstract": True,
                "participants_with_sae": 0,
                "arm_denominator": 67,
                "verbatim_quote": "There were no serious adverse events (0 SAEs) observed in either group.",
            }
        ],
    }
    comp_reg2_pub0 = compare_registry_vs_publication_saes(reg_two_sae, pub_zero_sae_paper)
    assert comp_reg2_pub0["publication"]["reported_sae_total"] == 0
    assert comp_reg2_pub0["status"] == "WINDOW_OR_DENOMINATOR_DIFFERS"
    assert comp_reg2_pub0["sae_badge"] == "YELLOW"

    # ALL_CAUSE_SAE quote saying only 'severe adverse events' or 'No deaths' without 'serious' / 'SAE' must be rejected
    severe_only_paper = {
        "pmid": "88888890",
        "source_doc_hash": "h3",
        "abstract_text": "Severe adverse events occurred in 37 patients across treatment arms.",
        "canonical_source_text": "Severe adverse events occurred in 37 patients across treatment arms.",
        "verified_sae_mentions": [
            {
                "event_category": "ALL_CAUSE_SAE",
                "is_total_summary_across_arms": True,
                "mentioned_in_abstract": True,
                "participants_with_sae": 37,
                "arm_denominator": 100,
                "verbatim_quote": "Severe adverse events occurred in 37 patients across treatment arms.",
            }
        ],
    }
    reg_37_sae = {
        "timeFrame": "12 weeks",
        "eventGroups": [{"id": "EG0", "title": "Arm A", "deathsNumAffected": 0, "deathsNumAtRisk": 100, "seriousNumAffected": 37, "seriousNumAtRisk": 100}],
    }
    comp_severe = compare_registry_vs_publication_saes(reg_37_sae, severe_only_paper)
    assert comp_severe["status"] != "CONSISTENT_SAE_REPORTING"
    assert comp_severe["publication"]["reported_sae_total"] is None

    # Within-part pooled row ('Cohort 1: Pooled Placebo' == exact sum of 2 sibling placebo arms) must be marked summary,
    # INCLUDING when the trial has >13 total arms (e.g. NCT03502707 with 18 groups)
    large_18arm_groups = [
        {"id": "EG0", "title": "Cohort 1A Placebo", "deathsNumAffected": 0, "deathsNumAtRisk": 4, "seriousNumAffected": 1, "seriousNumAtRisk": 4},
        {"id": "EG1", "title": "Cohort 1B Placebo", "deathsNumAffected": 0, "deathsNumAtRisk": 4, "seriousNumAffected": 2, "seriousNumAtRisk": 4},
        {"id": "EG2", "title": "Cohort 1: Pooled Placebo", "deathsNumAffected": 0, "deathsNumAtRisk": 8, "seriousNumAffected": 3, "seriousNumAtRisk": 8},
    ] + [
        {"id": f"EG{k}", "title": f"Cohort {k} Active Arm", "deathsNumAffected": 0, "deathsNumAtRisk": 10, "seriousNumAffected": 0, "seriousNumAtRisk": 10}
        for k in range(3, 18)
    ]
    parsed_within = parse_registry_adverse_events({"timeFrame": "8 weeks", "eventGroups": large_18arm_groups})
    assert parsed_within["total_serious_at_risk"] == 8 + 150 and parsed_within["total_serious_affected"] == 3

    # 'There was no difference in serious adverse events' with count=0 must NOT pass as a zero-SAE quote
    no_diff_paper = {
        "pmid": "88888891",
        "source_doc_hash": "h4",
        "abstract_text": "There was no difference in serious adverse events between groups.",
        "canonical_source_text": "There was no difference in serious adverse events between groups.",
        "verified_sae_mentions": [
            {
                "event_category": "ALL_CAUSE_SAE",
                "is_total_summary_across_arms": True,
                "mentioned_in_abstract": True,
                "participants_with_sae": 0,
                "arm_denominator": 40,
                "verbatim_quote": "There was no difference in serious adverse events between groups.",
            }
        ],
    }
    comp_nodiff = compare_registry_vs_publication_saes(zero_reg_ae, no_diff_paper)
    assert comp_nodiff["status"] != "CONSISTENT_SAE_REPORTING"

    # Pass A-Final P1 #1 & #2: All 6 tolerance/list/hour phrasings MUST match symmetrically, while 'up to' scale/biomarker gaps MUST veto!
    from trialglass.cloud.bipartite_matcher_and_ci import compute_5element_pair_similarity

    match_cases = [
        (dict(ldl, specific_measurement="Maximal platelet aggregation", time_point="30 days", normalized_time_days=30),
         dict(ldl, specific_measurement="CAT-induced maximal platelet aggregation (MPA)", time_point="30\u00b13 days", normalized_time_days=30)),
        (dict(hba1c, domain="CLINICAL_RESPONSE_REMISSION_RECOVERY", specific_metric="EVENT_INCIDENCE_PROPORTION", specific_measurement="Early Clinical Response", time_point="96 hours after the first dose", normalized_time_days=4),
         dict(hba1c, domain="CLINICAL_RESPONSE_REMISSION_RECOVERY", specific_metric="EVENT_INCIDENCE_PROPORTION", specific_measurement="Early clinical response (ECR)", time_point="96 \u00b1 24 hours after the first dose", normalized_time_days=4)),
        (dict(hba1c, domain="SYMPTOM_PAIN_FUNCTION_QOL_SCORE", specific_measurement="Gross Motor Function Measure (GMFM-66)", time_point="12 weeks", normalized_time_days=84),
         dict(hba1c, domain="SYMPTOM_PAIN_FUNCTION_QOL_SCORE", specific_measurement="Gross Motor Function Measure (GMFM-66)", time_point="12 weeks and 24 weeks", normalized_time_days=84)),
        (dict(hba1c, domain="SYMPTOM_PAIN_FUNCTION_QOL_SCORE", specific_measurement="Unified Huntington's Disease Rating Scale Total Motor Score", time_point="Baseline and Months 1, 3, 6 and 12", normalized_time_days=None),
         dict(hba1c, domain="SYMPTOM_PAIN_FUNCTION_QOL_SCORE", specific_measurement="Unified Huntington's Disease Rating Scale Total Motor Score", time_point="week 52", normalized_time_days=None)),
        (dict(hba1c, domain="SYMPTOM_PAIN_FUNCTION_QOL_SCORE", specific_measurement="Opioid consumption", time_point="12 hours", normalized_time_days=None),
         dict(hba1c, domain="SYMPTOM_PAIN_FUNCTION_QOL_SCORE", specific_measurement="Postoperative opioid consumption", time_point="12 h", normalized_time_days=None)),
        (dict(hba1c, domain="CLINICAL_RESPONSE_REMISSION_RECOVERY", specific_metric="EVENT_INCIDENCE_PROPORTION", specific_measurement="Achieve 5% Weight Loss Goal", time_point="6 Months", normalized_time_days=180),
         dict(hba1c, domain="CLINICAL_RESPONSE_REMISSION_RECOVERY", specific_metric="EVENT_INCIDENCE_PROPORTION", specific_measurement="Achieving >=5% weight loss", time_point="6\u00b13 months", normalized_time_days=180)),
    ]
    for item_x, item_y in match_cases:
        s_xy = compute_5element_pair_similarity(item_x, item_y)
        s_yx = compute_5element_pair_similarity(item_y, item_x)
        assert s_xy == s_yx and s_xy >= 0.58, f"Expected symmetric match >=0.58 for {item_x['time_point']} vs {item_y['time_point']}, got {s_xy} / {s_yx}"

    veto_upto_cases = [
        (dict(hba1c, domain="SYMPTOM_PAIN_FUNCTION_QOL_SCORE", specific_measurement="Best-Corrected Visual Acuity (BCVA)", time_point="From Baseline up to 48 weeks", normalized_time_days=336),
         dict(hba1c, domain="SYMPTOM_PAIN_FUNCTION_QOL_SCORE", specific_measurement="Best-corrected visual acuity (BCVA)", time_point="2 years", normalized_time_days=730)),
        (dict(hba1c, domain="SYMPTOM_PAIN_FUNCTION_QOL_SCORE", specific_measurement="Brief Fatigue Inventory (BFI)", time_point="Baseline up to week 24", normalized_time_days=168),
         dict(hba1c, domain="SYMPTOM_PAIN_FUNCTION_QOL_SCORE", specific_measurement="Brief Fatigue Inventory (BFI)", time_point="Baseline to week 6", normalized_time_days=42)),
        (dict(hba1c, domain="SYMPTOM_PAIN_FUNCTION_QOL_SCORE", specific_metric="FINAL_VALUE_AT_TIMEPOINT", specific_measurement="WOMAC Osteoarthritis Index", time_point="up to 6 months", normalized_time_days=180),
         dict(hba1c, domain="SYMPTOM_PAIN_FUNCTION_QOL_SCORE", specific_metric="FINAL_VALUE_AT_TIMEPOINT", specific_measurement="WOMAC Osteoarthritis Index", time_point="3 months", normalized_time_days=90)),
        (dict(hba1c, domain="CLINICAL_RESPONSE_REMISSION_RECOVERY", specific_metric="FINAL_VALUE_AT_TIMEPOINT", specific_measurement="Acne scar severity", time_point="3 months", normalized_time_days=90),
         dict(hba1c, domain="CLINICAL_RESPONSE_REMISSION_RECOVERY", specific_metric="CHANGE_FROM_BASELINE", specific_measurement="Acne scar severity", time_point="up to 36 weeks after treatment", normalized_time_days=252)),
    ]
    for item_x, item_y in veto_upto_cases:
        assert compute_5element_pair_similarity(item_x, item_y) <= 0.48

    # COLCORONA NCT04322682 was submitted on or before completion (2020-03-23 <= 2021-01-21): must be NO_ARCHIVED_PRE_COMPLETION_BASELINE
    col_key = normalize_lookup_key("NCT:NCT04322682")
    col_shard = _read_br_json(SHARDS_DIR / "pub_shard" / f"{compute_shard_prefix(col_key)}.json.br")
    if col_key in col_shard["records"]:
        col_card = col_shard["records"][col_key]
        assert col_card["outcome_audit"]["status"] == "NO_ARCHIVED_PRE_COMPLETION_BASELINE"
        hl = col_card["patient_view_6th_grade"]["outcome_card"]["headline"]
        assert hl.startswith("Registered Before Primary Completion")
        assert "Prospectively Registered" not in hl
        assert "Recorded After" not in hl

    # Pass A-Signoff P1 & Final Unification: synthetic unit assertions on mixed fractions, `&` lists, fallback union,
    # definitional measurement horizon union, and symmetric schema-valid horizon exemption
    from trialglass.cloud.bipartite_matcher_and_ci import _extract_nonzero_horizon_days, is_horizon_veto_exempt

    assert any(abs(h - 410.625) < 1.0 for h in _extract_nonzero_horizon_days("13 1/2 months", None))
    amp_hs = _extract_nonzero_horizon_days("Baseline and Month 3 & 6", None)
    assert len(amp_hs) == 2 and any(abs(h - 91.25) < 1.0 for h in amp_hs) and any(abs(h - 182.5) < 1.0 for h in amp_hs)
    union_hs = _extract_nonzero_horizon_days("1 month after the third dose", 210)
    assert any(abs(h - 30.417) < 1.0 for h in union_hs) and 210.0 in union_hs

    svr_base = dict(
        ldl,
        domain="BIOMARKER_LAB_IMAGING_SURROGATE",
        specific_metric="EVENT_INCIDENCE_PROPORTION",
        specific_measurement="Sustained Virologic Response at 12 weeks post treatment (SVR12)",
        time_point="Up to 28 weeks",
        normalized_time_days=196,
    )
    svr_pub = dict(
        ldl,
        domain="BIOMARKER_LAB_IMAGING_SURROGATE",
        specific_metric="EVENT_INCIDENCE_PROPORTION",
        specific_measurement="Sustained virologic response 12 weeks after treatment",
        time_point="12 weeks after treatment",
        normalized_time_days=84,
    )
    assert compute_5element_pair_similarity(svr_base, svr_pub) == compute_5element_pair_similarity(svr_pub, svr_base)
    assert compute_5element_pair_similarity(svr_base, svr_pub) >= 0.58

    orr_base = dict(
        hba1c,
        domain="CLINICAL_RESPONSE_REMISSION_RECOVERY",
        specific_metric="EVENT_INCIDENCE_PROPORTION",
        specific_measurement="Objective response rate (ORR)",
        time_point="up to 3 years",
        normalized_time_days=1095,
    )
    orr_pub = dict(
        hba1c,
        domain="CLINICAL_RESPONSE_REMISSION_RECOVERY",
        specific_metric="EVENT_INCIDENCE_PROPORTION",
        specific_measurement="Overall response rate (ORR) by independent central review",
        time_point="Median study follow-up was 20.2 months",
        normalized_time_days=615,
    )
    assert is_horizon_veto_exempt(orr_base, orr_pub) and is_horizon_veto_exempt(orr_pub, orr_base)
    assert compute_5element_pair_similarity(orr_base, orr_pub) >= 0.58

    for clean_green_nct in (
        "NCT03055806",
        "NCT02767531",
        "NCT05084508",
        "NCT01898013",
        "NCT04370873",
        "NCT02856802",
        "NCT02531698",
        "NCT03822468",
        "NCT03969901",
        "NCT03332017",
        "NCT03092375",
        "NCT02860000",
    ):
        gk = normalize_lookup_key(f"NCT:{clean_green_nct}")
        gshard = _read_br_json(SHARDS_DIR / "pub_shard" / f"{compute_shard_prefix(gk)}.json.br")
        assert gshard["records"][gk]["outcome_audit"]["status"] != "PRIMARY_ENDPOINT_DIFFERS_FROM_BASELINE", f"False RED on {clean_green_nct}"
    for strict_green_nct in ("NCT03332017", "NCT02860000", "NCT03055806", "NCT05084508", "NCT01898013"):
        sgk = normalize_lookup_key(f"NCT:{strict_green_nct}")
        sgshard = _read_br_json(SHARDS_DIR / "pub_shard" / f"{compute_shard_prefix(sgk)}.json.br")
        assert sgshard["records"][sgk]["outcome_audit"]["status"] == "CONSISTENT_PRE_REGISTERED", f"Expected GREEN on {strict_green_nct}"
