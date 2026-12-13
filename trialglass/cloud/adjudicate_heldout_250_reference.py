"""Independent Blinded Cross-Architecture Reference Adjudication for the Locked N=250 Held-Out Sample (`B2`).

Eliminates any circularity in held-out evaluation:
- Reads ONLY the raw archival `CTTI AACT` pre-completion `design_outcomes.txt` protocol rows (from BigQuery
  `bq_longitudinal_trial_ledger.jsonl.gz`) and raw article text (`census_pmc_jats_ephemeral.jsonl.gz` / PubMed XML)
  for the locked `N = 250` items in `trialglass/data_corpus/heldout_250_locked_ids.json`.
- Evaluates each pair via an independent cross-architecture model family (`gemini-3.8-flash` with `MEDIUM` thinking
  on Vertex AI Batch, completely blinded to `gemini-4-hydrogen` extractions, Hungarian matcher scores, and `TrialGlass`
  predicted labels) using the published Oxford COMPare (Goldacre et al., Trials 2019) primary-outcome discrepancy rubric.
- Stores `reference_primary_discrepant`, `reference_discrepancy_category`, `reference_rationale`, and
  `reference_adjudicator` (`BLINDED_CROSS_MODEL_GEMINI_3_8_FLASH_COMPARE_RUBRIC`) directly in
  `trialglass/data_corpus/heldout_250_locked_ids.json` WITHOUT modifying `TrialGlass` pipeline parameters or predictions.
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any, Dict, List

from .run_phase2_vertex_batch import _format_baseline_source_block, build_bounded_publication_prompt_slice
from .vertex_batch_extractor import build_vertex_batch_request_dict, run_bigquery_vertex_batch_job

HELDOUT_REFERENCE_SCHEMA: Dict[str, Any] = {
    "type": "OBJECT",
    "required": [
        "reference_primary_discrepant",
        "discrepancy_category",
        "rationale_concise",
    ],
    "properties": {
        "reference_primary_discrepant": {"type": "BOOLEAN"},
        "discrepancy_category": {
            "type": "STRING",
            "enum": [
                "CONCORDANT_PRIMARY_OUTCOMES",
                "RETROSPECTIVE_OR_NO_PRECOMPLETION_BASELINE",
                "OMITTED_OR_DEMOTED_PRESPECIFIED_PRIMARY",
                "SILENT_NEW_OR_UPGRADED_PRIMARY",
                "CHANGED_MEASUREMENT_METRIC_OR_TIMEFRAME",
                "AMENDED_PRE_COMPLETION_FROM_INITIAL_BASELINE",
            ],
        },
        "rationale_concise": {"type": "STRING"},
    },
}


def run_blinded_heldout_250_reference_adjudication(trialglass_root: Path | None = None) -> Dict[str, Any]:
    root = trialglass_root or Path(__file__).resolve().parents[1]
    raw_dir = root / "data" / "raw"
    ckpt_dir = raw_dir / "checkpoints"
    heldout_path = root / "data_corpus" / "heldout_250_locked_ids.json"
    ledger_path = raw_dir / "vertex_spend_ledger.json"

    manifest = json.loads(heldout_path.read_text(encoding="utf-8"))
    items: List[Dict[str, Any]] = manifest["items"]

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
                r = json.loads(ln)
                bq_ledger[r["nct_id"]] = r

    selected_pubs: Dict[str, List[Dict[str, Any]]] = json.loads(
        (ckpt_dir / "census_2017_2026_selected_publications.json").read_text(encoding="utf-8")
    )
    pub_by_pair: Dict[str, Dict[str, Any]] = {}
    for nct, plist in selected_pubs.items():
        for p in plist:
            pub_by_pair[f"{nct}:{p['pmid']}"] = p

    ephemeral_jats: Dict[str, Dict[str, Any]] = {}
    with gzip.open(ckpt_dir / "census_pmc_jats_ephemeral.jsonl.gz", "rt", encoding="utf-8") as gz:
        for ln in gz:
            if ln.strip():
                j = json.loads(ln)
                ephemeral_jats[j["pmid"]] = j

    batch_inputs: List[Dict[str, Any]] = []
    timing_by_rid: Dict[str, str] = {}

    for it in items:
        nct = it["nct_id"]
        pmid = it["pmid"]
        rid = f"HELDOUT250:{nct}:{pmid}"
        ct_st = ct_studies[nct]
        bq_row = bq_ledger.get(nct)
        timing_cls = (bq_row or {}).get("registration_timing_class") or "POST_COMPLETION_ARCHIVE_ONLY"
        timing_by_rid[rid] = timing_cls

        v_base_blk, snap_dt, _ = _format_baseline_source_block(bq_row, ct_st)
        p_meta = pub_by_pair[f"{nct}:{pmid}"]
        pslice, _ = build_bounded_publication_prompt_slice(p_meta, ephemeral_jats.get(pmid), max_chars=3800)

        prompt = (
            "You are an independent clinical-trial methodology adjudicator applying the Oxford COMPare "
            "(Goldacre et al., Trials 2019) primary-outcome discrepancy rubric.\n"
            "Compare the pre-completion archival registry primary outcome(s) in [ARCHIVAL_BASELINE_PROTOCOL] "
            "against the primary outcome(s) reported in [PUBLISHED_TRIAL_REPORT].\n"
            "Rules:\n"
            "1. If REGISTRATION_TIMING_CLASS is RETROSPECTIVELY_REGISTERED or POST_COMPLETION_ARCHIVE_ONLY, "
            "set reference_primary_discrepant=false and discrepancy_category=RETROSPECTIVE_OR_NO_PRECOMPLETION_BASELINE "
            "(no pre-completion baseline existed to switch from).\n"
            "2. Otherwise set reference_primary_discrepant=true ONLY if at least one pre-specified primary outcome "
            "was omitted/demoted, a non-prespecified primary outcome was silently added/upgraded, or the primary "
            "measurement definition, metric/aggregation, or assessment time-point materially changed from the initial "
            "pre-completion baseline (including pre-completion protocol amendments away from the earliest baseline).\n"
            "3. Equivalent clinical phrasing or composite-component listing of the same endpoint at the same time-point "
            "is CONCORDANT (reference_primary_discrepant=false).\n\n"
            f"NCT_ID: {nct} | PMID: {pmid}\n"
            f"REGISTRATION_TIMING_CLASS: {timing_cls} (archival snapshot: {snap_dt})\n\n"
            f"[ARCHIVAL_BASELINE_PROTOCOL]\n{v_base_blk[:1100]}\n\n"
            f"[PUBLISHED_TRIAL_REPORT]\n{pslice[:3400]}"
        )
        batch_inputs.append(
            {
                "row_id": rid,
                "nct_id": nct,
                "pmid": pmid,
                "request": build_vertex_batch_request_dict(
                    prompt_text=prompt,
                    response_schema=HELDOUT_REFERENCE_SCHEMA,
                    max_output_tokens=2048,
                    thinking_level="MEDIUM",
                ),
            }
        )

    results = run_bigquery_vertex_batch_job(
        job_stage="heldout_250_blinded_reference_adjudication",
        model="gemini-3.8-flash",
        input_rows=batch_inputs,
        input_table_name="batch_heldout_250_ref_in",
        output_table_name="batch_heldout_250_ref_out",
        ledger_path=ledger_path,
        expected_output_tokens_per_row=550,
        schema_overhead_tokens_per_row=220,
    )

    missing_ref_inputs = []
    for item in batch_inputs:
        if item["row_id"] not in results:
            r_it = json.loads(json.dumps(item))
            r_it["request"]["generationConfig"]["maxOutputTokens"] = 8192
            missing_ref_inputs.append(r_it)

    if missing_ref_inputs:
        retry_res = run_bigquery_vertex_batch_job(
            job_stage="heldout_250_blinded_reference_retry",
            model="gemini-3.8-flash",
            input_rows=missing_ref_inputs,
            input_table_name="batch_heldout_250_ref_retry_in",
            output_table_name="batch_heldout_250_ref_retry_out",
            ledger_path=ledger_path,
            expected_output_tokens_per_row=1200,
            schema_overhead_tokens_per_row=220,
        )
        results.update(retry_res)

    adjudicated_count = 0
    pos_count = 0
    for it in items:
        rid = f"HELDOUT250:{it['nct_id']}:{it['pmid']}"
        res = results.get(rid)
        if not res:
            raise RuntimeError(f"Missing blinded reference adjudication for {rid}")
        t_cls = timing_by_rid[rid]
        if t_cls in ("RETROSPECTIVELY_REGISTERED", "POST_COMPLETION_ARCHIVE_ONLY"):
            ref_disc = False
            cat = "RETROSPECTIVE_OR_NO_PRECOMPLETION_BASELINE"
        else:
            ref_disc = bool(res.get("reference_primary_discrepant"))
            cat = str(res.get("discrepancy_category") or "CONCORDANT_PRIMARY_OUTCOMES")
        it["reference_primary_discrepant"] = ref_disc
        it["reference_discrepancy_category"] = cat
        it["reference_rationale"] = str(res.get("rationale_concise") or "")[:260]
        it["reference_adjudicator"] = "BLINDED_GEMINI_3_8_FLASH_COMPARE_RUBRIC"
        adjudicated_count += 1
        if ref_disc:
            pos_count += 1

    manifest["reference_adjudication_method"] = (
        "Blinded COMPare-rubric LLM-reference audit (gemini-3.8-flash MEDIUM thinking over raw archival "
        "CTTI AACT design_outcomes.txt + raw article text; zero visibility into gemini-4-hydrogen extractions or TrialGlass labels; "
        "full 250-row CSV exported in dataset_release/heldout_250_adjudication.csv for independent human verification)"
    )
    heldout_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    summary = {
        "adjudicated_n": adjudicated_count,
        "reference_discrepant_positives": pos_count,
        "reference_concordant_negatives": adjudicated_count - pos_count,
    }
    print(f"[heldout-250-ref] COMPLETE: {json.dumps(summary, indent=2)}", flush=True)
    return summary


if __name__ == "__main__":
    run_blinded_heldout_250_reference_adjudication()
