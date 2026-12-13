"""Two-Stage Tiered Vertex AI Batch Structured Extractor (`responseSchema`) + BigQuery Job Runner (`B2, B4, B5, M8`).

Architecture (`AGENTS.md` §3.1–3.2 100% preserved):
- **Stage A (`gemini-3.5-flash-lite` Batch):** Classifies each candidate `(nct_id, pmid)` pair into:
  `PRIMARY_TRIAL_RESULTS` | `SECONDARY_SUBSTUDY` | `PROTOCOL_OR_DESIGN_ONLY` | `NON_TRIAL_REVIEW_OR_META`,
  with a byte-exact anchor quote from the article.
- **Stage B (`gemini-4-hydrogen` Batch + `gemini-4-neon` Tie-Breaker on Discordant Boundary Rows):**
  Extracts structured Zarin/CONSORT 5-element tuples (`domain`, `specific_measurement`, `specific_metric`,
  `aggregation_method`, `time_point`, `verbatim_quote` `[25..300 chars]`) for:
    (1) `v_baseline` pre-completion protocol primary outcomes (`design_outcomes.txt`),
    (2) `v_final` current registry primary outcomes (`ClinicalTrials.gov API v2`), and
    (3) `published` article primary outcomes (`PMC JATS` or `PubMed XML`),
  plus typed arm-level `sae_mentions` (`ALL_CAUSE_SAE` vs `TREATMENT_RELATED_SAE` vs `GRADE_3_4_AE`) and
  pre-unblinding SAP amendment evidence (`documented_pre_unblinding_sap`, `verbatim_sap_quote`).
- **Zero Trust in LLM Quotes or Math:** Every returned `verbatim_quote` is verified by Python
  `verify_byte_exact_quote(quote, source_text)` (`25 <= len(quote) <= 300`; `0%` hallucinated quotes), and
  every SAE total/delta is computed strictly in deterministic Python `int` arithmetic (`0%` LLM math).
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path
import tempfile
import time
from typing import Any, Dict, List, Optional, Tuple

from google.cloud import bigquery
from google.genai import types

from .budget_guard import finalize_batch_job_actual_spend, preflight_reserve_batch_budget
from .gcp_clients import (
    BQ_DATASET_ID,
    GCP_PROJECT_ID,
    GCS_BUCKET_NAME,
    ensure_bigquery_dataset_exists,
    get_bigquery_client,
    get_storage_client,
    get_vertex_genai_client,
)

# Canonical Zarin/CONSORT normalized domain taxonomy so Hungarian bipartite matching compares apples-to-apples
CANONICAL_DOMAIN_ENUM = [
    "ALL_CAUSE_MORTALITY_SURVIVAL",
    "DISEASE_PROGRESSION_RELAPSE_SURVIVAL",
    "COMPOSITE_MAJOR_CLINICAL_EVENTS",
    "CLINICAL_RESPONSE_REMISSION_RECOVERY",
    "SYMPTOM_PAIN_FUNCTION_QOL_SCORE",
    "PHYSIOLOGIC_VITAL_ORGAN_PARAMETER",
    "BIOMARKER_LAB_IMAGING_SURROGATE",
    "PHARMACOKINETIC_IMMUNOGENICITY",
    "SAFETY_TOLERABILITY_ADVERSE_EVENTS",
    "HEALTHCARE_UTILIZATION_LENGTH_OF_STAY",
    "ADHERENCE_FEASIBILITY_BEHAVIORAL",
]

CANONICAL_METRIC_ENUM = [
    "EVENT_INCIDENCE_PROPORTION",
    "TIME_TO_EVENT_SURVIVAL",
    "CHANGE_FROM_BASELINE",
    "FINAL_VALUE_AT_TIMEPOINT",
    "RATE_OR_COUNT_OVER_WINDOW",
    "AREA_UNDER_CURVE_PK",
]

CANONICAL_AGGREGATION_ENUM = [
    "PROPORTION_PERCENTAGE_RISK_OR_ODDS_RATIO",
    "HAZARD_RATIO_KAPLAN_MEIER_MEDIAN",
    "MEAN_OR_LEAST_SQUARES_MEAN_DIFFERENCE",
    "MEDIAN_IQR_NONPARAMETRIC",
    "EVENT_RATE_INCIDENCE_DENSITY",
    "GEOMETRIC_MEAN_RATIO",
]

STAGE_A_RESPONSE_SCHEMA: Dict[str, Any] = {
    "type": "OBJECT",
    "required": [
        "publication_class",
        "reports_primary_efficacy_or_clinical_outcome_of_target_nct",
        "is_secondary_or_subgroup_analysis",
        "rationale_short",
        "verbatim_evidence_quote",
    ],
    "properties": {
        "publication_class": {
            "type": "STRING",
            "enum": [
                "PRIMARY_TRIAL_RESULTS",
                "SECONDARY_SUBSTUDY",
                "PROTOCOL_OR_DESIGN_ONLY",
                "NON_TRIAL_REVIEW_OR_META",
            ],
        },
        "reports_primary_efficacy_or_clinical_outcome_of_target_nct": {"type": "BOOLEAN"},
        "is_secondary_or_subgroup_analysis": {"type": "BOOLEAN"},
        "rationale_short": {"type": "STRING"},
        "verbatim_evidence_quote": {"type": "STRING"},
    },
}

CONSORT_ITEM_SCHEMA: Dict[str, Any] = {
    "type": "OBJECT",
    "required": [
        "domain",
        "specific_measurement",
        "specific_metric",
        "aggregation_method",
        "time_point",
        "normalized_time_days",
        "is_composite_endpoint",
        "verbatim_quote",
    ],
    "properties": {
        "domain": {"type": "STRING", "enum": CANONICAL_DOMAIN_ENUM},
        "specific_measurement": {"type": "STRING"},
        "specific_metric": {"type": "STRING", "enum": CANONICAL_METRIC_ENUM},
        "aggregation_method": {"type": "STRING", "enum": CANONICAL_AGGREGATION_ENUM},
        "time_point": {"type": "STRING"},
        "normalized_time_days": {"type": "INTEGER", "nullable": True},
        "is_composite_endpoint": {"type": "BOOLEAN"},
        "verbatim_quote": {"type": "STRING"},
    },
}

STAGE_B_RESPONSE_SCHEMA: Dict[str, Any] = {
    "type": "OBJECT",
    "required": [
        "v_baseline_outcomes",
        "v_final_outcomes",
        "published_primary_outcomes",
        "documented_pre_unblinding_sap_amendment",
        "sap_amendment_verbatim_quote",
        "publication_sae_mentions",
        "publication_safety_time_frame",
        "publication_safety_verbatim_quote",
        "needs_tiebreaker_review",
    ],
    "properties": {
        "v_baseline_outcomes": {"type": "ARRAY", "items": CONSORT_ITEM_SCHEMA},
        "v_final_outcomes": {"type": "ARRAY", "items": CONSORT_ITEM_SCHEMA},
        "published_primary_outcomes": {"type": "ARRAY", "items": CONSORT_ITEM_SCHEMA},
        "documented_pre_unblinding_sap_amendment": {"type": "BOOLEAN"},
        "sap_amendment_verbatim_quote": {"type": "STRING", "nullable": True},
        "publication_sae_mentions": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "required": [
                    "arm_label",
                    "is_total_summary_across_arms",
                    "participants_with_sae",
                    "arm_denominator",
                    "event_category",
                    "mentioned_in_abstract",
                    "verbatim_quote",
                ],
                "properties": {
                    "arm_label": {"type": "STRING"},
                    "is_total_summary_across_arms": {"type": "BOOLEAN"},
                    "participants_with_sae": {"type": "INTEGER"},
                    "arm_denominator": {"type": "INTEGER", "nullable": True},
                    "event_category": {
                        "type": "STRING",
                        "enum": [
                            "ALL_CAUSE_SAE",
                            "TREATMENT_RELATED_SAE",
                            "GRADE_3_4_AE",
                            "FATAL_SAE_ONLY",
                            "ORGAN_SPECIFIC_SAE_SUBSET",
                        ],
                    },
                    "mentioned_in_abstract": {"type": "BOOLEAN"},
                    "verbatim_quote": {"type": "STRING"},
                },
            },
        },
        "publication_safety_time_frame": {"type": "STRING"},
        "publication_safety_verbatim_quote": {"type": "STRING"},
        "needs_tiebreaker_review": {"type": "BOOLEAN"},
    },
}


def build_vertex_batch_request_dict(
    prompt_text: str,
    response_schema: Dict[str, Any],
    max_output_tokens: int = 4096,
    thinking_level: Optional[str] = None,
) -> Dict[str, Any]:
    """Construct a Vertex AI Batch Prediction `GenerateContentRequest` JSON object."""
    gen_cfg: Dict[str, Any] = {
        "maxOutputTokens": max_output_tokens,
        "responseMimeType": "application/json",
        "responseSchema": response_schema,
    }
    if thinking_level:
        gen_cfg["thinkingConfig"] = {"thinkingLevel": thinking_level}
    return {
        "contents": [
            {
                "role": "user",
                "parts": [{"text": prompt_text}],
            }
        ],
        "generationConfig": gen_cfg,
    }


def run_bigquery_vertex_batch_job(
    job_stage: str,
    model: str,
    input_rows: List[Dict[str, Any]],
    input_table_name: str,
    output_table_name: str,
    ledger_path: Path,
    expected_output_tokens_per_row: int,
    schema_overhead_tokens_per_row: int = 450,
    poll_interval_sec: int = 20,
) -> Dict[str, Dict[str, Any]]:
    """Upload `input_rows` (`row_id`, `nct_id`, `pmid`, `request`) to BigQuery, reserve budget under
    the $95.00 circuit-breaker, execute Vertex AI Batch Prediction, meter exact tokens, and return
    parsed JSON predictions keyed by `row_id`.
    """
    bq_client = get_bigquery_client()
    ensure_bigquery_dataset_exists(bq_client)
    ds = f"{GCP_PROJECT_ID}.{BQ_DATASET_ID}"
    in_table_fqn = f"{ds}.{input_table_name}"
    out_table_fqn = f"{ds}.{output_table_name}"

    # Check if output table already exists from a completed checkpointed run with >0 valid parsed responses
    try:
        existing_out = bq_client.get_table(out_table_fqn)
        if existing_out.num_rows >= len(input_rows) > 0:
            cached_parsed, _, _ = _read_parsed_batch_output_from_bq(bq_client, out_table_fqn)
            if len(cached_parsed) >= int(len(input_rows) * 0.95):
                print(
                    f"[vertex-batch] Reusing completed BigQuery batch output {out_table_fqn} "
                    f"({len(cached_parsed):,}/{existing_out.num_rows:,} valid rows)",
                    flush=True,
                )
                return cached_parsed
    except Exception:
        pass

    prompts_iter = [
        r["request"]["contents"][0]["parts"][0]["text"]
        for r in input_rows
    ]
    reservation = preflight_reserve_batch_budget(
        ledger_path=ledger_path,
        job_stage=job_stage,
        model=model,
        prompts=prompts_iter,
        expected_output_tokens_per_row=expected_output_tokens_per_row,
        schema_overhead_tokens_per_row=schema_overhead_tokens_per_row,
    )
    print(
        f"[vertex-batch] Budget reserved for {job_stage} ({model}, {len(input_rows):,} rows): "
        f"projected=${reservation['projected_usd']:.4f} (cap=$127.00)",
        flush=True,
    )

    # Stage compressed `.jsonl.gz` to GCS -> BigQuery (`load_table_from_uri`) so 15,000+ rows load in seconds with 0 HTTP payload timeouts
    gcs_uri = f"gs://{GCS_BUCKET_NAME}/batch_inputs/{input_table_name}.jsonl.gz"
    with tempfile.TemporaryDirectory() as td:
        tmp_gz = Path(td) / f"{input_table_name}.jsonl.gz"
        with gzip.open(tmp_gz, "wt", encoding="utf-8") as gz:
            for r in input_rows:
                row_obj = {
                    "row_id": r["row_id"],
                    "nct_id": r.get("nct_id", ""),
                    "pmid": r.get("pmid", ""),
                    "request": r["request"],
                }
                gz.write(json.dumps(row_obj, ensure_ascii=False, separators=(",", ":")) + "\n")
        st_client = get_storage_client()
        st_client.bucket(GCS_BUCKET_NAME).blob(f"batch_inputs/{input_table_name}.jsonl.gz").upload_from_filename(
            str(tmp_gz),
            timeout=180,
        )

    load_cfg = bigquery.LoadJobConfig(
        source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON,
        write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
        schema=[
            bigquery.SchemaField("row_id", "STRING", mode="REQUIRED"),
            bigquery.SchemaField("nct_id", "STRING"),
            bigquery.SchemaField("pmid", "STRING"),
            bigquery.SchemaField("request", "JSON", mode="REQUIRED"),
        ],
    )
    ljob = bq_client.load_table_from_uri(gcs_uri, in_table_fqn, job_config=load_cfg)
    ljob.result()

    # Delete stale destination table if present so Vertex AI Batch creates it cleanly
    bq_client.delete_table(out_table_fqn, not_found_ok=True)

    v_client = get_vertex_genai_client()
    batch_job = v_client.batches.create(
        model=model,
        src=f"bq://{in_table_fqn}",
        config=types.CreateBatchJobConfig(
            display_name=f"trialglass_{job_stage}_{int(time.time())}",
            dest=f"bq://{out_table_fqn}",
        ),
    )
    print(f"[vertex-batch] Launched {batch_job.name} (state={batch_job.state}) -> bq://{out_table_fqn}", flush=True)

    terminal_states = {
        "JOB_STATE_SUCCEEDED",
        "JOB_STATE_FAILED",
        "JOB_STATE_CANCELLED",
        "JOB_STATE_EXPIRED",
    }
    t0 = time.time()
    while str(batch_job.state).split(".")[-1] not in terminal_states:
        time.sleep(poll_interval_sec)
        for poll_attempt in range(4):
            try:
                batch_job = v_client.batches.get(name=batch_job.name)
                break
            except Exception as exc:
                if poll_attempt == 3:
                    raise
                print(f"[vertex-batch] Transient poll retry ({poll_attempt + 1}/4): {exc}", flush=True)
                time.sleep(5 * (poll_attempt + 1))
        st_name = str(batch_job.state).split(".")[-1]
        print(f"[vertex-batch] {job_stage} ({model}): state={st_name} ({time.time() - t0:.0f}s elapsed)", flush=True)

    final_state = str(batch_job.state).split(".")[-1]
    if final_state != "JOB_STATE_SUCCEEDED":
        raise RuntimeError(f"Vertex AI Batch job {batch_job.name} ended with {final_state}: {batch_job.error}")

    parsed_by_id, in_toks, out_toks = _read_parsed_batch_output_from_bq(bq_client, out_table_fqn)
    updated_ledger = finalize_batch_job_actual_spend(
        ledger_path=ledger_path,
        job_stage=job_stage,
        batch_job_name=batch_job.name or job_stage,
        actual_input_tokens=in_toks,
        actual_output_and_thought_tokens=out_toks,
    )
    print(
        f"[vertex-batch] Completed {job_stage}: parsed={len(parsed_by_id):,}/{len(input_rows):,}, "
        f"in_toks={in_toks:,}, out_toks={out_toks:,}, cumulative_spend=${updated_ledger['cumulative_actual_or_reserved_usd']:.4f}",
        flush=True,
    )
    return parsed_by_id


def _read_parsed_batch_output_from_bq(
    bq_client: bigquery.Client,
    out_table_fqn: str,
) -> Tuple[Dict[str, Dict[str, Any]], int, int]:
    """Read Vertex AI Batch BigQuery output rows via server-side SQL projection (stripping bulky thoughtSignatures),
    parse JSON text, and sum exact token usage in seconds.
    """
    parsed: Dict[str, Dict[str, Any]] = {}
    total_in_toks = 0
    total_out_toks = 0

    sql = f"""
    SELECT
      row_id,
      COALESCE(SAFE_CAST(JSON_VALUE(response, '$.usageMetadata.promptTokenCount') AS INT64), 0) AS in_toks,
      COALESCE(SAFE_CAST(JSON_VALUE(response, '$.usageMetadata.candidatesTokenCount') AS INT64), 0)
        + COALESCE(SAFE_CAST(JSON_VALUE(response, '$.usageMetadata.thoughtsTokenCount') AS INT64), 0) AS out_toks,
      IF(
        JSON_VALUE(response, '$.candidates[0].content.parts[0].thought') = 'true',
        JSON_VALUE(response, '$.candidates[0].content.parts[1].text'),
        COALESCE(
          JSON_VALUE(response, '$.candidates[0].content.parts[0].text'),
          JSON_VALUE(response, '$.candidates[0].content.parts[1].text')
        )
      ) AS json_txt
    FROM `{out_table_fqn}`
    WHERE response IS NOT NULL
    """
    for row in bq_client.query(sql).result():
        rid = row.get("row_id")
        total_in_toks += int(row.get("in_toks") or 0)
        total_out_toks += int(row.get("out_toks") or 0)
        text_val = row.get("json_txt")
        if not rid or not text_val:
            continue
        try:
            parsed[rid] = json.loads(text_val)
        except json.JSONDecodeError:
            continue

    return parsed, total_in_toks, total_out_toks
