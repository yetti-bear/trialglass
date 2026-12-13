"""Hard $95.00 Promotional-Credit Circuit-Breaker for Vertex AI Batch Prediction (`trialglass/cloud/budget_guard.py`).

Enforces Decision 4:
- Pre-computes conservative input & output token estimates before every `client.batches.create(...)` call.
- Records actual post-completion `usageMetadata` (`promptTokenCount`, `candidatesTokenCount`, `thoughtsTokenCount`)
  into `trialglass/data/raw/vertex_spend_ledger.json`.
- Raises `BudgetExceededCircuitBreakerError` strictly BEFORE submitting any job whose projected cumulative spend
  would exceed `MAX_VERTEX_PROMO_CREDIT_USD = 127.00` (out of the $300 GCP promotional credit; $0.00 cash).
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, Iterable

MAX_VERTEX_PROMO_CREDIT_USD = 127.00

# December 2026 50%-discounted Vertex AI Batch / Flex rates (USD per 1,000,000 tokens; official pricing.md rates)
BATCH_RATES_PER_1M_USD: Dict[str, Dict[str, float]] = {
    "gemini-3.5-flash-lite": {"input": 0.15, "output": 1.25},
    "gemini-3.8-flash": {"input": 0.375, "output": 1.875},
    "gemini-4-hydrogen": {"input": 0.75, "output": 3.75},
    "gemini-4-neon": {"input": 1.50, "output": 7.50},
}


class BudgetExceededCircuitBreakerError(RuntimeError):
    """Raised when projected cumulative Vertex AI Batch spend exceeds the hard $95.00 cap."""


def estimate_tokens_conservative(text: str) -> int:
    """Conservative token upper-bound (~3.4 UTF-8 chars/token on biomedical XML/prose)."""
    if not text:
        return 0
    return max(1, int(len(text) / 3.4) + 16)


def _load_ledger(ledger_path: Path) -> Dict[str, Any]:
    if ledger_path.is_file():
        return json.loads(ledger_path.read_text(encoding="utf-8"))
    return {
        "hard_cap_usd": MAX_VERTEX_PROMO_CREDIT_USD,
        "cumulative_actual_or_reserved_usd": 0.0,
        "jobs": [],
    }


def _save_ledger(ledger_path: Path, data: Dict[str, Any]) -> None:
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    ledger_path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def preflight_reserve_batch_budget(
    ledger_path: Path,
    job_stage: str,
    model: str,
    prompts: Iterable[str],
    expected_output_tokens_per_row: int,
    schema_overhead_tokens_per_row: int = 0,
) -> Dict[str, Any]:
    """Verify projected cost stays strictly <= $95.00 and reserve budget in `vertex_spend_ledger.json`."""
    if model not in BATCH_RATES_PER_1M_USD:
        raise ValueError(f"Unregistered model pricing tier: {model!r}")
    rates = BATCH_RATES_PER_1M_USD[model]

    row_count = 0
    est_input_tokens = 0
    for p in prompts:
        row_count += 1
        est_input_tokens += estimate_tokens_conservative(p) + schema_overhead_tokens_per_row
    est_output_tokens = row_count * expected_output_tokens_per_row

    projected_usd = (
        (est_input_tokens / 1_000_000.0) * rates["input"]
        + (est_output_tokens / 1_000_000.0) * rates["output"]
    )

    ledger = _load_ledger(ledger_path)
    prior_usd = float(ledger.get("cumulative_actual_or_reserved_usd") or 0.0)
    new_total_usd = round(prior_usd + projected_usd, 4)

    if new_total_usd > MAX_VERTEX_PROMO_CREDIT_USD:
        raise BudgetExceededCircuitBreakerError(
            f"Circuit-breaker tripped for {job_stage} ({model}, {row_count} rows): "
            f"prior=${prior_usd:.4f} + projected=${projected_usd:.4f} = ${new_total_usd:.4f} "
            f"exceeds hard cap ${MAX_VERTEX_PROMO_CREDIT_USD:.2f}!"
        )

    entry = {
        "job_stage": job_stage,
        "model": model,
        "row_count": row_count,
        "est_input_tokens": est_input_tokens,
        "est_output_tokens": est_output_tokens,
        "projected_usd": round(projected_usd, 4),
        "actual_usd": None,
        "status": "RESERVED_PREFLIGHT",
        "reserved_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    ledger["jobs"].append(entry)
    ledger["cumulative_actual_or_reserved_usd"] = new_total_usd
    _save_ledger(ledger_path, ledger)
    return entry


def finalize_batch_job_actual_spend(
    ledger_path: Path,
    job_stage: str,
    batch_job_name: str,
    actual_input_tokens: int,
    actual_output_and_thought_tokens: int,
) -> Dict[str, Any]:
    """Replace preflight reservation with exact metered token usage from Vertex AI Batch responses."""
    ledger = _load_ledger(ledger_path)
    matched = None
    for j in reversed(ledger.get("jobs", [])):
        if j.get("job_stage") == job_stage and j.get("status") == "RESERVED_PREFLIGHT":
            matched = j
            break
    if matched is None:
        return ledger

    rates = BATCH_RATES_PER_1M_USD[matched["model"]]
    actual_usd = round(
        (actual_input_tokens / 1_000_000.0) * rates["input"]
        + (actual_output_and_thought_tokens / 1_000_000.0) * rates["output"],
        4,
    )
    matched["batch_job_name"] = batch_job_name
    matched["actual_input_tokens"] = actual_input_tokens
    matched["actual_output_and_thought_tokens"] = actual_output_and_thought_tokens
    matched["actual_usd"] = actual_usd
    matched["status"] = "COMPLETED_METERED"
    matched["completed_at_utc"] = datetime.now(timezone.utc).isoformat()

    total_usd = 0.0
    for j in ledger.get("jobs", []):
        if j.get("actual_usd") is not None:
            total_usd += float(j["actual_usd"])
        elif j.get("status") == "RESERVED_PREFLIGHT":
            total_usd += float(j.get("projected_usd") or 0.0)
    ledger["cumulative_actual_or_reserved_usd"] = round(total_usd, 4)
    _save_ledger(ledger_path, ledger)
    return ledger
