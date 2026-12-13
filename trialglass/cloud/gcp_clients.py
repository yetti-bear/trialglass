"""GCP Client Factory for `trialglass-census` (`us-central1` BigQuery, GCS & Vertex AI Batch)."""

from __future__ import annotations

import google.auth
from google.cloud import bigquery, storage
from google import genai

GCP_PROJECT_ID = "trialglass-census"
GCP_LOCATION = "us-central1"
GCS_BUCKET_NAME = "trialglass-census-aact"
BQ_DATASET_ID = "aact"


def get_scoped_credentials():
    creds, _ = google.auth.default(quota_project_id=GCP_PROJECT_ID)
    return creds


def get_bigquery_client() -> bigquery.Client:
    return bigquery.Client(
        project=GCP_PROJECT_ID,
        credentials=get_scoped_credentials(),
        location=GCP_LOCATION,
    )


def get_storage_client() -> storage.Client:
    return storage.Client(
        project=GCP_PROJECT_ID,
        credentials=get_scoped_credentials(),
    )


def get_vertex_genai_client(location: str = "global") -> genai.Client:
    return genai.Client(
        vertexai=True,
        project=GCP_PROJECT_ID,
        location=location,
        credentials=get_scoped_credentials(),
    )


def ensure_bigquery_dataset_exists(bq_client: bigquery.Client | None = None) -> bigquery.Dataset:
    client = bq_client or get_bigquery_client()
    dataset_ref = f"{GCP_PROJECT_ID}.{BQ_DATASET_ID}"
    ds = bigquery.Dataset(dataset_ref)
    ds.location = GCP_LOCATION
    ds.description = (
        "TrialGlass v2.0.0 longitudinal CTTI AACT 2017-2026 monthly design_outcomes, "
        "milestones/participant_flows, and NIH NLM PMC OA license cleanroom warehouse."
    )
    return client.create_dataset(ds, exists_ok=True)
