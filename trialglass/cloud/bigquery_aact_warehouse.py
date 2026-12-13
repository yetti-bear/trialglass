"""BigQuery Longitudinal AACT `design_outcomes` + `milestones` Warehouse (`trialglass-census.aact`) (`B1`, `B3`).

Loads staged GCS partitions (`gs://trialglass-census-aact/`) into BigQuery and executes deterministic SQL
to materialize:
1. True pre-completion `v_baseline` (`MIN(snapshot_date) <= primary_completion_date`) from `design_outcomes.txt`
   (protocol outcomes — NEVER `outcomes.txt` posted results!),
2. Latest pre-completion `v_last_pre_completion` (`MAX(snapshot_date) <= primary_completion_date`) to identify
   official pre-completion protocol amendments (`T2`) straight from federal archive timestamps,
3. Explicit `RETROSPECTIVELY_REGISTERED` classification (`study_first_submitted_date > primary_completion_date`
   or no pre-completion snapshot), ensuring 0 retrospective trials are ever labeled `CONSISTENT_PRE_REGISTERED`,
4. Period-1 / Overall-Study `STARTED` participant denominators (`milestones.txt`) and `Death` counts
   (`drop_withdrawals.txt`) for overlapping safety-arm and plausibility guards (`B3`).
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any, Dict, List

from google.cloud import bigquery

from .gcp_clients import (
    BQ_DATASET_ID,
    GCP_PROJECT_ID,
    GCS_BUCKET_NAME,
    ensure_bigquery_dataset_exists,
    get_bigquery_client,
)


def load_staged_gcs_tables_into_bigquery(bq_client: bigquery.Client | None = None) -> Dict[str, int]:
    """Load GCS `.jsonl.gz` partitions into BigQuery tables in `trialglass-census.aact`."""
    client = bq_client or get_bigquery_client()
    ensure_bigquery_dataset_exists(client)
    ds_prefix = f"{GCP_PROJECT_ID}.{BQ_DATASET_ID}"

    # 1. `census_studies`
    studies_cfg = bigquery.LoadJobConfig(
        source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON,
        write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
        schema=[
            bigquery.SchemaField("nct_id", "STRING", mode="REQUIRED"),
            bigquery.SchemaField("brief_title", "STRING"),
            bigquery.SchemaField("official_title", "STRING"),
            bigquery.SchemaField("study_first_submitted_date", "STRING"),
            bigquery.SchemaField("primary_completion_date", "STRING"),
            bigquery.SchemaField("results_first_submitted_date", "STRING"),
            bigquery.SchemaField("last_update_submitted_date", "STRING"),
            bigquery.SchemaField("phases_csv", "STRING"),
            bigquery.SchemaField("enrollment_count", "INT64"),
            bigquery.SchemaField("primary_outcome_count_v_final", "INT64"),
        ],
    )
    j1 = client.load_table_from_uri(
        f"gs://{GCS_BUCKET_NAME}/census/census_studies.jsonl.gz",
        f"{ds_prefix}.census_studies",
        job_config=studies_cfg,
    )
    j1.result()

    # 2. `monthly_design_outcomes` (all ~118 monthly snapshots 2017-2026)
    do_cfg = bigquery.LoadJobConfig(
        source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON,
        write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
        schema=[
            bigquery.SchemaField("snapshot_date", "STRING", mode="REQUIRED"),
            bigquery.SchemaField("snapshot_id", "INT64"),
            bigquery.SchemaField("outcome_id", "STRING"),
            bigquery.SchemaField("nct_id", "STRING", mode="REQUIRED"),
            bigquery.SchemaField("outcome_type", "STRING"),
            bigquery.SchemaField("measure", "STRING"),
            bigquery.SchemaField("time_frame", "STRING"),
            bigquery.SchemaField("description", "STRING"),
            bigquery.SchemaField("raw_pipe_line", "STRING"),
            bigquery.SchemaField("raw_line_sha256", "STRING"),
        ],
    )
    j2 = client.load_table_from_uri(
        f"gs://{GCS_BUCKET_NAME}/monthly/design_outcomes/design_outcomes_*.jsonl.gz",
        f"{ds_prefix}.monthly_design_outcomes",
        job_config=do_cfg,
    )
    j2.result()

    # 3. `latest_milestones` (Period-1 / Overall-Study STARTED denominators — explicit STRING schema avoids autodetect "NA" errors)
    ms_cfg = bigquery.LoadJobConfig(
        source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON,
        write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
        ignore_unknown_values=True,
        schema=[
            bigquery.SchemaField("id", "STRING"),
            bigquery.SchemaField("nct_id", "STRING"),
            bigquery.SchemaField("result_group_id", "STRING"),
            bigquery.SchemaField("ctgov_group_code", "STRING"),
            bigquery.SchemaField("title", "STRING"),
            bigquery.SchemaField("period", "STRING"),
            bigquery.SchemaField("description", "STRING"),
            bigquery.SchemaField("count", "STRING"),
            bigquery.SchemaField("milestone_description", "STRING"),
            bigquery.SchemaField("count_units", "STRING"),
        ],
    )
    j3 = client.load_table_from_uri(
        f"gs://{GCS_BUCKET_NAME}/latest/milestones.jsonl.gz",
        f"{ds_prefix}.latest_milestones",
        job_config=ms_cfg,
    )
    j3.result()

    # 4. `latest_drop_withdrawals` (Flow-reported Death counts — explicit STRING schema avoids autodetect "NA" errors)
    dw_cfg = bigquery.LoadJobConfig(
        source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON,
        write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
        ignore_unknown_values=True,
        schema=[
            bigquery.SchemaField("id", "STRING"),
            bigquery.SchemaField("nct_id", "STRING"),
            bigquery.SchemaField("result_group_id", "STRING"),
            bigquery.SchemaField("ctgov_group_code", "STRING"),
            bigquery.SchemaField("period", "STRING"),
            bigquery.SchemaField("reason", "STRING"),
            bigquery.SchemaField("count", "STRING"),
            bigquery.SchemaField("drop_withdraw_comment", "STRING"),
            bigquery.SchemaField("reason_comment", "STRING"),
            bigquery.SchemaField("count_units", "STRING"),
        ],
    )
    j4 = client.load_table_from_uri(
        f"gs://{GCS_BUCKET_NAME}/latest/drop_withdrawals.jsonl.gz",
        f"{ds_prefix}.latest_drop_withdrawals",
        job_config=dw_cfg,
    )
    j4.result()

    counts = {}
    for tbl in ("census_studies", "monthly_design_outcomes", "latest_milestones", "latest_drop_withdrawals"):
        t_obj = client.get_table(f"{ds_prefix}.{tbl}")
        counts[tbl] = int(t_obj.num_rows)
        print(f"[bigquery] Loaded {ds_prefix}.{tbl}: {t_obj.num_rows:,} rows", flush=True)
    return counts


def build_longitudinal_precompletion_ledger_in_bigquery(
    out_local_jsonl_gz: Path,
    bq_client: bigquery.Client | None = None,
) -> Dict[str, Any]:
    """Materialize `trialglass-census.aact.longitudinal_trial_ledger` via SQL and export locally."""
    client = bq_client or get_bigquery_client()
    ds = f"{GCP_PROJECT_ID}.{BQ_DATASET_ID}"

    sql = f"""
    CREATE OR REPLACE TABLE `{ds}.longitudinal_trial_ledger` AS
    WITH pre_comp_window AS (
      SELECT
        s.nct_id,
        MIN(IF(d.snapshot_date <= s.primary_completion_date, d.snapshot_date, NULL)) AS v_baseline_snapshot_date,
        MAX(IF(d.snapshot_date <= s.primary_completion_date, d.snapshot_date, NULL)) AS v_last_precomp_snapshot_date,
        MIN(d.snapshot_date) AS earliest_any_snapshot_date,
        COUNT(DISTINCT IF(d.snapshot_date <= s.primary_completion_date, d.snapshot_date, NULL)) AS precomp_monthly_snapshots_observed
      FROM `{ds}.census_studies` AS s
      LEFT JOIN `{ds}.monthly_design_outcomes` AS d
        ON d.nct_id = s.nct_id
       AND d.outcome_type = 'primary'
      GROUP BY 1
    ),
    baseline_primary AS (
      SELECT
        w.nct_id,
        ARRAY_AGG(
          STRUCT(
            d.outcome_id,
            d.measure,
            d.time_frame,
            d.description,
            d.raw_pipe_line,
            d.raw_line_sha256
          )
          ORDER BY SAFE_CAST(d.outcome_id AS INT64), d.measure
        ) AS baseline_primary_outcomes
      FROM pre_comp_window AS w
      JOIN `{ds}.monthly_design_outcomes` AS d
        ON d.nct_id = w.nct_id
       AND d.snapshot_date = COALESCE(w.v_baseline_snapshot_date, w.earliest_any_snapshot_date)
       AND d.outcome_type = 'primary'
      GROUP BY 1
    ),
     baseline_secondary AS (
      SELECT
        w.nct_id,
        ARRAY_AGG(
          STRUCT(
            d.outcome_id,
            d.measure,
            d.time_frame,
            d.description
          )
          ORDER BY SAFE_CAST(d.outcome_id AS INT64), d.measure
        ) AS baseline_secondary_outcomes
      FROM pre_comp_window AS w
      JOIN `{ds}.monthly_design_outcomes` AS d
        ON d.nct_id = w.nct_id
       AND d.snapshot_date = COALESCE(w.v_baseline_snapshot_date, w.earliest_any_snapshot_date)
       AND d.outcome_type = 'secondary'
      GROUP BY 1
    ),
    last_precomp_primary AS (
      SELECT
        w.nct_id,
        ARRAY_AGG(
          STRUCT(
            d.outcome_id,
            d.measure,
            d.time_frame,
            d.description,
            d.raw_pipe_line,
            d.raw_line_sha256
          )
          ORDER BY SAFE_CAST(d.outcome_id AS INT64), d.measure
        ) AS last_precomp_primary_outcomes
      FROM pre_comp_window AS w
      JOIN `{ds}.monthly_design_outcomes` AS d
        ON d.nct_id = w.nct_id
       AND d.snapshot_date = w.v_last_precomp_snapshot_date
       AND d.outcome_type = 'primary'
      WHERE w.v_last_precomp_snapshot_date IS NOT NULL
      GROUP BY 1
    ),
    flow_started AS (
      SELECT
        nct_id,
        period,
        SUM(SAFE_CAST(count AS INT64)) AS period_started_total
      FROM `{ds}.latest_milestones`
      WHERE UPPER(TRIM(CAST(title AS STRING))) = 'STARTED'
      GROUP BY 1, 2
    ),
    flow_unique_denom AS (
      SELECT
        nct_id,
        MAX(IF(LOWER(CAST(period AS STRING)) IN ('overall study', 'period 1', 'treatment', 'baseline'), period_started_total, NULL)) AS period1_or_overall_started,
        MIN(IF(period_started_total > 0, period_started_total, NULL)) AS min_period_started,
        MAX(period_started_total) AS max_period_started
      FROM flow_started
      GROUP BY 1
    ),
    flow_deaths AS (
      SELECT
        nct_id,
        SUM(SAFE_CAST(count AS INT64)) AS flow_withdrawal_deaths
      FROM `{ds}.latest_drop_withdrawals`
      WHERE LOWER(TRIM(CAST(reason AS STRING))) = 'death'
      GROUP BY 1
    )
    SELECT
      s.nct_id,
      s.study_first_submitted_date,
      s.primary_completion_date,
      s.results_first_submitted_date,
      s.enrollment_count,
      w.v_baseline_snapshot_date,
      w.v_last_precomp_snapshot_date,
      w.v_last_precomp_snapshot_date AS latest_precomp_snapshot_date,
      w.earliest_any_snapshot_date,
      w.precomp_monthly_snapshots_observed,
      (
        w.v_baseline_snapshot_date IS NOT NULL
        AND w.v_last_precomp_snapshot_date > w.v_baseline_snapshot_date
        AND TO_JSON_STRING(ARRAY(SELECT STRUCT(LOWER(TRIM(x.measure)) AS m, LOWER(TRIM(x.time_frame)) AS tf) FROM UNNEST(bp.baseline_primary_outcomes) AS x))
         != TO_JSON_STRING(ARRAY(SELECT STRUCT(LOWER(TRIM(y.measure)) AS m, LOWER(TRIM(y.time_frame)) AS tf) FROM UNNEST(lp.last_precomp_primary_outcomes) AS y))
      ) AS has_precomp_amendment,
      CASE
        WHEN s.study_first_submitted_date > s.primary_completion_date THEN 'RETROSPECTIVELY_REGISTERED'
        WHEN w.v_baseline_snapshot_date IS NOT NULL THEN 'PRE_COMPLETION_ARCHIVED'
        ELSE 'POST_COMPLETION_ARCHIVE_ONLY'
      END AS registration_timing_class,
      COALESCE(f.period1_or_overall_started, f.min_period_started, s.enrollment_count) AS unique_flow_participants,
      f.period1_or_overall_started,
      fd.flow_withdrawal_deaths,
      bp.baseline_primary_outcomes,
      bs.baseline_secondary_outcomes,
      lp.last_precomp_primary_outcomes
    FROM `{ds}.census_studies` AS s
    LEFT JOIN pre_comp_window AS w ON w.nct_id = s.nct_id
    LEFT JOIN baseline_primary AS bp ON bp.nct_id = s.nct_id
    LEFT JOIN baseline_secondary AS bs ON bs.nct_id = s.nct_id
    LEFT JOIN last_precomp_primary AS lp ON lp.nct_id = s.nct_id
    LEFT JOIN flow_unique_denom AS f ON f.nct_id = s.nct_id
    LEFT JOIN flow_deaths AS fd ON fd.nct_id = s.nct_id
    """
    qjob = client.query(sql)
    qjob.result()

    # Export materialized rows to local compressed `.jsonl.gz` checkpoint
    export_uri = f"gs://{GCS_BUCKET_NAME}/exports/longitudinal_trial_ledger_*.jsonl.gz"
    ext_cfg = bigquery.ExtractJobConfig(
        destination_format=bigquery.DestinationFormat.NEWLINE_DELIMITED_JSON,
        compression=bigquery.Compression.GZIP,
    )
    ejob = client.extract_table(
        f"{ds}.longitudinal_trial_ledger",
        export_uri,
        job_config=ext_cfg,
    )
    ejob.result()

    # Download exported shard(s) into single local `out_local_jsonl_gz`
    from .gcp_clients import get_storage_client

    st_client = get_storage_client()
    blobs = sorted(st_client.list_blobs(GCS_BUCKET_NAME, prefix="exports/longitudinal_trial_ledger_"), key=lambda b: b.name)
    out_local_jsonl_gz.parent.mkdir(parents=True, exist_ok=True)
    total_rows = 0
    timing_counts: Dict[str, int] = {}

    with gzip.open(out_local_jsonl_gz, "wt", encoding="utf-8") as out_gz:
        for bl in blobs:
            raw_gz = bl.download_as_bytes()
            text_chunk = gzip.decompress(raw_gz).decode("utf-8")
            for ln in text_chunk.splitlines():
                if not ln.strip():
                    continue
                row = json.loads(ln)
                cls = row.get("registration_timing_class", "UNKNOWN")
                timing_counts[cls] = timing_counts.get(cls, 0) + 1
                out_gz.write(ln + "\n")
                total_rows += 1

    summary = {
        "bq_table": f"{ds}.longitudinal_trial_ledger",
        "total_trials": total_rows,
        "registration_timing_distribution": timing_counts,
        "bytes_processed": int(qjob.total_bytes_processed or 0),
    }
    print(f"[bigquery] Materialized longitudinal_trial_ledger: {json.dumps(summary)}", flush=True)
    return summary
