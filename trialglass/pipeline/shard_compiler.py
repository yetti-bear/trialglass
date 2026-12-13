r"""Mandatory `8,192`-File 12-Bit SHA-256 Prefix-Bucketed Static Shard & Compact Badge Index Compiler (`AGENTS.md` Rule 3.3 & `T6`).

Emits:
- `4,096` `/pub_shard/{000..fff}.json.br` files (lookup by `PMID:<id>`, `PMCID:<id>`, `DOI:<doi_lower>`,
  `NCT:<nct_id>`, or `DRUG:<alias_lower>`).
- `4,096` `/reg_shard/{000..fff}.json.br` files (lookup by `NCT\d{8}` returning longitudinal `v_baseline`,
  `v_final`, and deterministic integer `adverseEventsModule` summary — with `compare_ground_truth` stripped [`B2`]).
- `badge_index.json.br` (`~180 KB` single-fetch MV3 background service-worker lookup index [`C2 / M3`]).
- `catalog_summary.json.br` + Cloudflare Pages `_headers`.

Hardening (`v2.0.0`):
- Omits volatile per-shard `generated_at` timestamps so all 8,192 shards are 100% byte-deterministic across runs (`M2`).
- Pads JSON payloads to quantized 4 KiB uncompressed tiers and computes exact empirical bucket-occupancy quantiles
  (`min`, `p10`, `median`, `mean`, `p90`, `max`, `empty_count`) for transparent `k`-bucket reporting (`M2`).
- Carves out upstream public-domain federal records & article quotes in compilation license headers (`B6`).
- Enforces `T5` anti-SLAPP banned-word regex and `T6` Cloudflare Pages `<20,000`-file / `<25 MiB` caps.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import statistics
from typing import Any, Dict, List

import brotli

from .consort_5element_differ import (
    decompose_consort_5elements,
    lint_defamation_banlist,
    verify_byte_exact_quote,
)
from .sae_integer_auditor import parse_registry_adverse_events

MAX_CF_PAGES_EMITTED_FILES = 8250
MAX_CF_PAGES_FILE_BYTES = 25 * 1024 * 1024

COMPILATION_LICENSE_NOTICE = (
    "CC-BY-NC-4.0 (original compilation & structured audit annotations by Jordan R.D. Yettick; "
    "U.S. federal records public domain under 17 U.S.C. 105; short verbatim article quotes retain upstream author/publisher rights)"
)


def normalize_lookup_key(raw_key: str) -> str:
    """Canonicalize lookup keys identically to TypeScript `shard_client.ts`, `background.ts`, & `content_badge.ts`."""
    k = raw_key.strip()
    up = k.upper()
    if up.startswith("PMID:"):
        return f"PMID:{k[5:].strip()}"
    if up.startswith("PMCID:"):
        val = k[6:].strip().upper()
        return f"PMCID:{val if val.startswith('PMC') else 'PMC' + val}"
    if up.startswith("PMC") and k[3:].strip().isdigit():
        return f"PMCID:{up}"
    if up.startswith("DOI:"):
        return f"DOI:{k[4:].strip().lower()}"
    if k.startswith("10.") and "/" in k:
        return f"DOI:{k.lower()}"
    if up.startswith("NCT:"):
        return f"NCT:{up[4:].strip()}"
    if up.startswith("NCT") and len(up) == 11 and up[3:].isdigit():
        return up
    if up.startswith("DRUG:"):
        return f"DRUG:{k[5:].strip().lower()}"
    if k.isdigit():
        return f"PMID:{k}"
    return f"DRUG:{k.lower()}"


def compute_shard_prefix(normalized_key: str) -> str:
    """12-bit (`3-hex-char` = `000..fff` = `4,096` buckets) SHA-256 prefix."""
    return hashlib.sha256(normalized_key.encode("utf-8")).hexdigest()[:3]


def _extract_or_decompose_5el(o: Dict[str, Any], raw_sources: Dict[str, str]) -> Dict[str, Any]:
    verify_byte_exact_quote(o["verbatim_quote"], raw_sources[o["source_doc_hash"]])
    if o.get("domain") and o.get("specific_measurement") and o.get("specific_metric") and o.get("aggregation_method"):
        return {
            "domain": o["domain"],
            "specific_measurement": o["specific_measurement"],
            "specific_metric": o["specific_metric"],
            "aggregation_method": o["aggregation_method"],
            "time_point": o.get("time_point") or "Unspecified assessment window",
            "verbatim_quote": o["verbatim_quote"],
            "source_doc_hash": o["source_doc_hash"],
        }
    return decompose_consort_5elements(
        measure_text=o["measure"],
        time_frame_text=o.get("time_frame", ""),
        verbatim_quote=o["verbatim_quote"],
        source_doc_hash=o["source_doc_hash"],
    )


def build_public_reg_shard_entry(reg_record: Dict[str, Any]) -> Dict[str, Any]:
    """Strip internal `_raw_sources` and `compare_ground_truth` (`B2`) while retaining longitudinal `v_baseline`,
    `v_final`, 5-element decompositions, byte-exact verified quotes, and integer `adverseEventsModule` summary.
    """
    raw_sources = reg_record["_raw_sources"]
    v_base_5el = [_extract_or_decompose_5el(o, raw_sources) for o in reg_record["v_baseline"]["primary_outcomes"]]
    v_final_5el = [_extract_or_decompose_5el(o, raw_sources) for o in reg_record["v_final"]["primary_outcomes"]]
    parsed_sae = parse_registry_adverse_events(reg_record.get("adverse_events_module") or {})

    entry = {
        "nct_id": reg_record["nct_id"],
        "brief_title": reg_record["brief_title"],
        "official_title": reg_record["official_title"],
        "lead_sponsor": reg_record["lead_sponsor"],
        "phases": reg_record.get("phases", []),
        "conditions": reg_record["conditions"],
        "condition_plain": reg_record["condition_plain"],
        "drug_aliases": reg_record["drug_aliases"],
        "study_first_submitted_date": reg_record["study_first_submitted_date"],
        "start_date": reg_record["start_date"],
        "primary_completion_date": reg_record["primary_completion_date"],
        "last_update_submitted_date": reg_record["last_update_submitted_date"],
        "registration_timing_class": reg_record.get("registration_timing_class", "PRE_COMPLETION_ARCHIVED"),
        "documented_amendment_date": reg_record.get("documented_amendment_date"),
        "documented_pre_unblinding_sap": reg_record.get("documented_pre_unblinding_sap", False),
        "documented_sap_citation": reg_record.get("documented_sap_citation"),
        "historical_archive_url": reg_record["historical_archive_url"],
        "cohort_source": reg_record["cohort_source"],
        "v_baseline": {
            "snapshot_date": reg_record["v_baseline"]["snapshot_date"],
            "source_type": reg_record["v_baseline"]["source_type"],
            "source_doc_hash": reg_record["v_baseline"]["source_doc_hash"],
            "primary_outcomes_5elements": v_base_5el,
        },
        "v_final": {
            "snapshot_date": reg_record["v_final"]["snapshot_date"],
            "source_type": reg_record["v_final"]["source_type"],
            "source_doc_hash": reg_record["v_final"]["source_doc_hash"],
            "primary_outcomes_5elements": v_final_5el,
        },
        "adverse_events_summary": parsed_sae,
    }
    lint_defamation_banlist(entry, context_label=f"reg_entry:{reg_record['nct_id']}")
    return entry


def _pad_json_to_quantized_tier(payload: Dict[str, Any], quantum_bytes: int = 4096) -> bytes:
    """Pad uncompressed UTF-8 JSON payload to an exact `quantum_bytes` (`0 mod 4096`) size tier using
    deterministic SHA-256 hex derived from `shard_prefix`. Note: static `.json.br` files still exhibit variable
    compressed wire lengths; network lookup privacy relies on multi-record 12-bit prefix bucketing rather than
    uniform compressed `Content-Length`.
    """
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    rem = len(raw) % quantum_bytes
    if rem == 0:
        return raw
    needed = quantum_bytes - rem
    if needed < 10:
        needed += quantum_bytes
    pad_char_len = needed - 10  # exact byte length of `,"_pad":""` is 10 ASCII bytes
    seed = f"{payload.get('shard_type','')}:{payload.get('shard_prefix','')}".encode("utf-8")
    blocks = []
    counter = 0
    acc = 0
    while acc < pad_char_len:
        h = hashlib.sha256(seed + str(counter).encode("ascii")).hexdigest()
        blocks.append(h)
        acc += len(h)
        counter += 1
    payload_with_pad = dict(payload)
    payload_with_pad["_pad"] = "".join(blocks)[:pad_char_len]
    out = json.dumps(payload_with_pad, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(out) % quantum_bytes != 0:
        raise AssertionError(f"Uncompressed shard padding misalignment: len={len(out)} mod {quantum_bytes} != 0")
    return out


def _compute_bucket_distribution(counts: List[int]) -> Dict[str, Any]:
    s = sorted(counts)
    n = len(s)
    non_empty = [c for c in s if c > 0]
    return {
        "total_buckets": n,
        "populated_buckets": len(non_empty),
        "empty_buckets": n - len(non_empty),
        "min_all": s[0] if s else 0,
        "min_populated": non_empty[0] if non_empty else 0,
        "p10": s[int(0.10 * (n - 1))] if s else 0,
        "median": int(statistics.median(s)) if s else 0,
        "mean": round(sum(s) / n, 2) if n else 0.0,
        "mean_populated": round(sum(non_empty) / len(non_empty), 2) if non_empty else 0.0,
        "p90": s[int(0.90 * (n - 1))] if s else 0,
        "max": s[-1] if s else 0,
    }


def compile_static_shards(
    output_dir: Path,
    pub_cards: List[Dict[str, Any]],
    reg_records: Dict[str, Dict[str, Any]],
    fda_labels: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """Emit all `4,096` `pub_shard/{000..fff}.json.br`, `4,096` `reg_shard/{000..fff}.json.br`,
    `badge_index.json.br`, and `catalog_summary.json.br`.
    """
    pub_dir = output_dir / "pub_shard"
    reg_dir = output_dir / "reg_shard"
    pub_dir.mkdir(parents=True, exist_ok=True)
    reg_dir.mkdir(parents=True, exist_ok=True)

    all_prefixes = [f"{i:03x}" for i in range(4096)]
    pub_buckets: Dict[str, Dict[str, Any]] = {p: {} for p in all_prefixes}
    reg_buckets: Dict[str, Dict[str, Any]] = {p: {} for p in all_prefixes}
    pub_distinct_ncts_per_bucket: Dict[str, set[str]] = {p: set() for p in all_prefixes}

    for nct_id, raw_reg in sorted(reg_records.items()):
        clean_reg = build_public_reg_shard_entry(raw_reg)
        norm_nct = normalize_lookup_key(nct_id)
        prefix = compute_shard_prefix(norm_nct)
        reg_buckets[prefix][norm_nct] = clean_reg

    fda_brand_expansions: Dict[str, List[str]] = {}
    for generic_key, meta in fda_labels.items():
        fda_brand_expansions[generic_key.lower()] = [
            b.lower() for b in meta.get("brand_names", []) if isinstance(b, str)
        ]

    curated_priority = {c["pmid"]: idx for idx, c in enumerate(pub_cards)}
    catalog_items: List[Dict[str, Any]] = []
    badge_entries: List[Dict[str, Any]] = []
    badge_keys: Dict[str, int] = {}

    for card in sorted(pub_cards, key=lambda c: curated_priority.get(c["pmid"], 999999)):
        lint_defamation_banlist(card, context_label=f"pub_shard_card:{card['pmid']}")
        entry_idx = len(badge_entries)
        badge_entries.append(
            {
                "pmid": card["pmid"],
                "nct_id": card["nct_id"],
                "overall_badge": card["overall_badge"],
                "outcome_status": card["outcome_audit"]["status"],
                "sae_status": card["sae_audit"]["status"],
                "reg_sae": card["sae_audit"]["registry"]["total_serious_affected"],
                "reg_deaths": card["sae_audit"]["registry"]["total_deaths_affected"],
                "outcome_headline": card["patient_view_6th_grade"]["outcome_card"]["headline"],
                "safety_headline": card["patient_view_6th_grade"]["safety_card"]["headline"],
            }
        )

        pmid_key = normalize_lookup_key(f"PMID:{card['pmid']}")
        p_pref = compute_shard_prefix(pmid_key)
        pub_buckets[p_pref][pmid_key] = card
        pub_distinct_ncts_per_bucket[p_pref].add(card["nct_id"])
        badge_keys[pmid_key] = entry_idx

        if card.get("pmcid"):
            pmc_key = normalize_lookup_key(f"PMCID:{card['pmcid']}")
            pmc_pref = compute_shard_prefix(pmc_key)
            pub_buckets[pmc_pref][pmc_key] = card
            pub_distinct_ncts_per_bucket[pmc_pref].add(card["nct_id"])
            badge_keys[pmc_key] = entry_idx

        if card.get("doi"):
            doi_key = normalize_lookup_key(f"DOI:{card['doi']}")
            d_pref_doi = compute_shard_prefix(doi_key)
            pub_buckets[d_pref_doi][doi_key] = card
            pub_distinct_ncts_per_bucket[d_pref_doi].add(card["nct_id"])
            badge_keys[doi_key] = entry_idx

        nct_pub_key = normalize_lookup_key(f"NCT:{card['nct_id']}")
        nct_pref = compute_shard_prefix(nct_pub_key)
        if nct_pub_key not in pub_buckets[nct_pref] or card.get("paper_scope") == "PRIMARY":
            pub_buckets[nct_pref][nct_pub_key] = card
            pub_distinct_ncts_per_bucket[nct_pref].add(card["nct_id"])
            badge_keys[nct_pub_key] = entry_idx

        aliases = set(a.lower().strip() for a in card.get("drug_aliases", []) if a.strip())
        for base_alias in list(aliases):
            for fda_brand in fda_brand_expansions.get(base_alias, []):
                aliases.add(fda_brand)
        for alias in sorted(aliases):
            drug_key = normalize_lookup_key(f"DRUG:{alias}")
            d_pref = compute_shard_prefix(drug_key)
            existing_drug_card = pub_buckets[d_pref].get(drug_key)
            if existing_drug_card is None or (
                existing_drug_card.get("paper_scope") != "PRIMARY" and card.get("paper_scope") == "PRIMARY"
            ):
                pub_buckets[d_pref][drug_key] = card
                pub_distinct_ncts_per_bucket[d_pref].add(card["nct_id"])

        catalog_items.append(
            {
                "pmid": card["pmid"],
                "pmcid": card["pmcid"],
                "doi": card["doi"],
                "nct_id": card["nct_id"],
                "text_tier": card.get("text_tier", "FULLTEXT_PMC_JATS_XML"),
                "phases": card.get("phases", []),
                "paper_scope": card["paper_scope"],
                "title": card["title"],
                "journal": card["journal"],
                "pub_year": card["pub_year"],
                "condition_plain": card["condition_plain"],
                "drug_aliases": card["drug_aliases"],
                "overall_badge": card["overall_badge"],
                "outcome_status": card["outcome_audit"]["status"],
                "sae_status": card["sae_audit"]["status"],
                "registry_serious_affected": card["sae_audit"]["registry"]["total_serious_affected"],
                "registry_deaths_affected": card["sae_audit"]["registry"]["total_deaths_affected"],
            }
        )

    # Compute deterministic 12-hex `dataset_epoch` across ALL emitted `pub_shard`, `reg_shard`, `badge_index`, and
    # `catalog_summary` payloads (before stamping `dataset_epoch` into envelopes) so ANY card text, headline, rationale,
    # quote, or registry update rotates `?e=<dataset_epoch>`, IndexedDB keys, and `sw.js` CACHE_NAME (`Pass B1 P1`).
    epoch_hasher = hashlib.sha256()
    for prefix in all_prefixes:
        epoch_hasher.update(prefix.encode("ascii"))
        epoch_hasher.update(
            json.dumps(pub_buckets[prefix], ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        )
        epoch_hasher.update(
            json.dumps(reg_buckets[prefix], ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        )
    epoch_hasher.update(
        json.dumps(
            {"entries": badge_entries, "keys": badge_keys, "items": catalog_items},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    )
    dataset_epoch = epoch_hasher.hexdigest()[:12]

    for prefix in all_prefixes:
        pub_payload = {
            "shard_type": "pub_shard",
            "shard_prefix": prefix,
            "schema_version": "2.0.0",
            "dataset_epoch": dataset_epoch,
            "compilation_license": COMPILATION_LICENSE_NOTICE,
            "copyright": "Copyright (C) 2026 Jordan R.D. Yettick (compilation & annotations)",
            "record_count": len(pub_buckets[prefix]),
            "records": pub_buckets[prefix],
        }
        pub_json_bytes = _pad_json_to_quantized_tier(pub_payload, quantum_bytes=4096)
        pub_br = brotli.compress(pub_json_bytes, quality=5)
        (pub_dir / f"{prefix}.json.br").write_bytes(pub_br)

        reg_payload = {
            "shard_type": "reg_shard",
            "shard_prefix": prefix,
            "schema_version": "2.0.0",
            "dataset_epoch": dataset_epoch,
            "compilation_license": COMPILATION_LICENSE_NOTICE,
            "copyright": "Copyright (C) 2026 Jordan R.D. Yettick (compilation & annotations)",
            "record_count": len(reg_buckets[prefix]),
            "records": reg_buckets[prefix],
        }
        reg_json_bytes = _pad_json_to_quantized_tier(reg_payload, quantum_bytes=4096)
        reg_br = brotli.compress(reg_json_bytes, quality=5)
        (reg_dir / f"{prefix}.json.br").write_bytes(reg_br)

    # Emit compact single-fetch MV3 background service-worker badge_index.json.br (`C2 / M3`)
    badge_index_payload = {
        "schema_version": "2.0.0",
        "dataset_epoch": dataset_epoch,
        "compilation_license": COMPILATION_LICENSE_NOTICE,
        "entries": badge_entries,
        "keys": badge_keys,
    }
    lint_defamation_banlist(badge_index_payload, context_label="badge_index")
    badge_index_br = brotli.compress(
        json.dumps(badge_index_payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        quality=7,
    )
    (output_dir / "badge_index.json.br").write_bytes(badge_index_br)

    # Deterministic catalog_summary.json.br (omits wall-clock timestamp so clean-clone rebuilds have zero byte drift!)
    catalog_payload = {
        "schema_version": "2.0.0",
        "dataset_epoch": dataset_epoch,
        "compilation_license": COMPILATION_LICENSE_NOTICE,
        "copyright": "Copyright (C) 2026 Jordan R.D. Yettick (compilation & annotations)",
        "distinct_rct_count": len(reg_records),
        "publication_card_count": len(catalog_items),
        "pub_shard_files": 4096,
        "reg_shard_files": 4096,
        "items": catalog_items,
    }
    lint_defamation_banlist(catalog_payload, context_label="catalog_summary")
    cat_br = brotli.compress(
        json.dumps(catalog_payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        quality=6,
    )
    (output_dir / "catalog_summary.json.br").write_bytes(cat_br)

    cf_headers = (
        "/pub_shard/*.json.br\n"
        "  Content-Type: application/json; charset=utf-8\n"
        "  Content-Encoding: br\n"
        "  Access-Control-Allow-Origin: *\n"
        "  Cache-Control: public, max-age=3600, must-revalidate\n\n"
        "/reg_shard/*.json.br\n"
        "  Content-Type: application/json; charset=utf-8\n"
        "  Content-Encoding: br\n"
        "  Access-Control-Allow-Origin: *\n"
        "  Cache-Control: public, max-age=3600, must-revalidate\n\n"
        "/badge_index.json.br\n"
        "  Content-Type: application/json; charset=utf-8\n"
        "  Content-Encoding: br\n"
        "  Access-Control-Allow-Origin: *\n"
        "  Cache-Control: public, max-age=3600, must-revalidate\n\n"
        "/catalog_summary.json.br\n"
        "  Content-Type: application/json; charset=utf-8\n"
        "  Content-Encoding: br\n"
        "  Access-Control-Allow-Origin: *\n"
        "  Cache-Control: no-cache, must-revalidate\n"
    )
    (output_dir / "_headers").write_text(cf_headers, encoding="utf-8")

    all_files = [p for p in output_dir.rglob("*") if p.is_file()]
    actual_total_files = len(all_files)
    actual_max_bytes = max(p.stat().st_size for p in all_files)

    if actual_total_files > MAX_CF_PAGES_EMITTED_FILES:
        raise AssertionError(
            f"T6 violation: total_emitted_files={actual_total_files} exceeds {MAX_CF_PAGES_EMITTED_FILES}"
        )
    if actual_max_bytes >= MAX_CF_PAGES_FILE_BYTES:
        raise AssertionError(
            f"T6 violation: max_file_bytes={actual_max_bytes} exceeds Cloudflare Pages 25 MiB limit"
        )

    pub_key_dist = _compute_bucket_distribution([len(pub_buckets[p]) for p in all_prefixes])
    pub_distinct_nct_dist = _compute_bucket_distribution([len(pub_distinct_ncts_per_bucket[p]) for p in all_prefixes])
    reg_nct_dist = _compute_bucket_distribution([len(reg_buckets[p]) for p in all_prefixes])

    return {
        "dataset_epoch": dataset_epoch,
        "pub_shard_count": 4096,
        "reg_shard_count": 4096,
        "badge_index_bytes": len(badge_index_br),
        "total_emitted_files": actual_total_files,
        "max_file_bytes": actual_max_bytes,
        "populated_pub_buckets": pub_key_dist["populated_buckets"],
        "populated_reg_buckets": reg_nct_dist["populated_buckets"],
        "pub_bucket_key_distribution": pub_key_dist,
        "pub_bucket_distinct_trial_distribution": pub_distinct_nct_dist,
        "reg_bucket_trial_distribution": reg_nct_dist,
        "distinct_rcts": len(reg_records),
        "compiled_pub_cards": len(pub_cards),
    }
