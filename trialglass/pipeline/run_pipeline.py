"""End-to-end TrialGlass batch pipeline runner ("The Modern COMPare 10,000"):
1. Ingests >=10,000 real completed interventional RCTs (`ClinicalTrials.gov API v2` + `49 Oxford COMPare`
   coding sheets + multi-year streamed `CTTI AACT` `Zenodo 13984069` [2024], `Zenodo 10058991` [2023],
   & `Zenodo 10091147` [2022] historical snapshots).
2. Ingests >=10,150 real trial publications (`NIH NLM AWS S3 pmc-oa-opendata` full-text JATS `<body>` XML
   strictly enforcing `jats_pmid == expected_pmid` + verified NLM PubMed structured XML abstracts)
   alongside expanded `openFDA` brand/generic drug labels.
3. Runs 100% deterministic integer SAE auditing (`sae_integer_auditor.py`).
4. Runs zero-label-leakage Zarin/CONSORT 5-element diffing with 100% byte-exact substring verification (`T1`),
   pre-unblinding SAP classification (`T2`), multi-paper scope handling (`T3`), window comparison (`T4`),
   and anti-SLAPP defamation linting (`T5`).
5. Compiles `8,192` 12-bit SHA-256 prefix-bucketed `.json.br` static shards (`T6`).
6. Runs the quantitative Oxford COMPare ground-truth accuracy benchmark (`trialglass/BENCHMARK_REPORT.md`)
   and exports the citable `CC-BY-4.0` open dataset (`trialglass/dataset_release/`).
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List

import brotli

from .benchmark_compare import run_compare_benchmark_and_write_report
from .cohort_manifest import BENCHMARK_COHORT, reload_in_place
from .consort_5element_differ import diff_trial_and_publication
from .discover_corpus import run_bulk_discovery
from .export_open_dataset import export_open_dataset
from .ingest_aact_history import ingest_cohort_registry_history
from .ingest_literature import ingest_cohort_literature
from .sae_integer_auditor import compare_registry_vs_publication_saes
from .shard_compiler import compile_static_shards

RAW_CACHE_FILENAMES = (
    "registry_history_raw.json",
    "aact_provenance_meta.json",
    "literature_jats_parsed.json",
    "openfda_drug_labels.json",
    "compare_49_benchmark_corpus.json",
)

RAW_SLICE_BYTES = 32 * 1024 * 1024  # 32 MiB raw slices -> ~4-8 MB Brotli chunks (<20 MB git-friendly parts)


def pack_verified_seed_bundle(raw_dir: Path, chunks_dir: Path, distinct_rcts: int) -> Dict[str, Any]:
    """Pack the real ingested public API caches into git-friendly `<15 MB` `.br` chunks under `seed_chunks/`."""
    chunks_dir.mkdir(parents=True, exist_ok=True)
    for stale in chunks_dir.glob("*.br"):
        stale.unlink()

    files_index: Dict[str, Dict[str, Any]] = {}
    total_compressed_bytes = 0
    max_chunk_bytes = 0

    for name in RAW_CACHE_FILENAMES:
        src = raw_dir / name
        if not src.exists():
            continue
        raw_bytes = src.read_bytes()
        raw_sha256 = hashlib.sha256(raw_bytes).hexdigest()
        part_names: List[str] = []
        for idx, offset in enumerate(range(0, max(1, len(raw_bytes)), RAW_SLICE_BYTES)):
            seg = raw_bytes[offset : offset + RAW_SLICE_BYTES]
            br_bytes = brotli.compress(seg, quality=7)
            part_fn = f"{name}.part{idx:02d}.br"
            (chunks_dir / part_fn).write_bytes(br_bytes)
            part_names.append(part_fn)
            total_compressed_bytes += len(br_bytes)
            max_chunk_bytes = max(max_chunk_bytes, len(br_bytes))

        files_index[name] = {
            "uncompressed_bytes": len(raw_bytes),
            "sha256": raw_sha256,
            "parts": part_names,
        }

    manifest = {
        "schema_version": "2.0.0",
        "distinct_rcts": distinct_rcts,
        "total_compressed_bytes": total_compressed_bytes,
        "max_chunk_bytes": max_chunk_bytes,
        "files": files_index,
    }
    (chunks_dir / "seed_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # Remove legacy single-file 1,000-trial seed archive & manifest once >=10,000 chunked seed is built
    legacy_single = chunks_dir.parent / "verified_real_seed.json.br"
    if legacy_single.exists():
        legacy_single.unlink()
    legacy_1000_manifest = chunks_dir.parent / "modern_compare_1000_manifest.json"
    if distinct_rcts >= 10000 and legacy_1000_manifest.exists():
        legacy_1000_manifest.unlink()

    return manifest


def write_additive_seed_delta(
    deltas_dir: Path,
    delta_tag: str,
    reg_updates: Dict[str, Dict[str, Any]],
    paper_updates: Dict[str, Dict[str, Any]],
    prov_meta_updates: Dict[str, Any],
) -> Path:
    """Write a compact additive `.json.br` overlay under `pipeline/corpus/seed_deltas/` so weekly syncs
    never rewrite the 98.5 MB base `seed_chunks/` in Git history.
    """
    deltas_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": "1.0.0",
        "delta_tag": delta_tag,
        "reg_updates": reg_updates,
        "paper_updates": paper_updates,
        "prov_meta_updates": prov_meta_updates,
    }
    raw_bytes = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    out_path = deltas_dir / f"delta_{delta_tag}.json.br"
    out_path.write_bytes(brotli.compress(raw_bytes, quality=7))
    return out_path


def apply_seed_deltas_if_needed(raw_dir: Path, deltas_dir: Path) -> int:
    """Apply any unapplied additive `seed_deltas/delta_*.json.br` overlays onto unpacked `data/raw/`."""
    if not deltas_dir.is_dir():
        return 0
    delta_files = sorted(deltas_dir.glob("delta_*.json.br"))
    if not delta_files:
        return 0

    marker_path = raw_dir / ".applied_seed_deltas.json"
    already_applied: set[str] = set()
    if marker_path.is_file():
        try:
            already_applied = set(json.loads(marker_path.read_text(encoding="utf-8")))
        except Exception:
            already_applied = set()

    pending = [df for df in delta_files if df.name not in already_applied]
    if not pending:
        return 0

    reg_path = raw_dir / "registry_history_raw.json"
    lit_path = raw_dir / "literature_jats_parsed.json"
    meta_path = raw_dir / "aact_provenance_meta.json"
    if not (reg_path.is_file() and lit_path.is_file() and meta_path.is_file()):
        return 0

    reg_records = json.loads(reg_path.read_text(encoding="utf-8"))
    papers = json.loads(lit_path.read_text(encoding="utf-8"))
    prov_meta = json.loads(meta_path.read_text(encoding="utf-8"))

    for df in pending:
        d_obj = json.loads(brotli.decompress(df.read_bytes()).decode("utf-8"))
        reg_records.update(d_obj.get("reg_updates") or {})
        papers.update(d_obj.get("paper_updates") or {})
        prov_meta.update(d_obj.get("prov_meta_updates") or {})
        already_applied.add(df.name)

    reg_path.write_text(json.dumps(reg_records, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    lit_path.write_text(json.dumps(papers, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    meta_path.write_text(json.dumps(prov_meta, ensure_ascii=False, indent=2), encoding="utf-8")
    marker_path.write_text(json.dumps(sorted(already_applied), indent=2), encoding="utf-8")
    return len(pending)


def unpack_verified_seed_bundle_if_needed(
    raw_dir: Path,
    chunks_dir: Path,
    legacy_bundle_path: Path,
) -> bool:
    """Hydrate `data/raw/` from tracked `seed_chunks/` (or legacy 1-file seed archive) on a fresh clone/worktree."""
    manifest_path = chunks_dir / "seed_manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_rcts = int(manifest.get("distinct_rcts", 0))
        files_index: Dict[str, Dict[str, Any]] = manifest.get("files", {})

        needs_unpack = not all((raw_dir / name).exists() for name in RAW_CACHE_FILENAMES)
        if not needs_unpack:
            try:
                reg_cached = json.loads((raw_dir / "registry_history_raw.json").read_text(encoding="utf-8"))
                if len(reg_cached) < len(BENCHMARK_COHORT) and manifest_rcts >= len(BENCHMARK_COHORT):
                    needs_unpack = True
            except Exception:
                needs_unpack = True

        if not needs_unpack:
            apply_seed_deltas_if_needed(raw_dir, chunks_dir.parent / "seed_deltas")
            return False

        raw_dir.mkdir(parents=True, exist_ok=True)
        for name, fmeta in files_index.items():
            if name not in RAW_CACHE_FILENAMES:
                continue
            reconstructed = b"".join(
                brotli.decompress((chunks_dir / part_fn).read_bytes()) for part_fn in fmeta["parts"]
            )
            if hashlib.sha256(reconstructed).hexdigest() != fmeta["sha256"]:
                raise RuntimeError(f"Seed chunk SHA-256 mismatch while unpacking {name}")
            (raw_dir / name).write_bytes(reconstructed)
        marker_path = raw_dir / ".applied_seed_deltas.json"
        if marker_path.exists():
            marker_path.unlink()
        apply_seed_deltas_if_needed(raw_dir, chunks_dir.parent / "seed_deltas")
        return True

    if not legacy_bundle_path.exists():
        return False

    needs_unpack = not all((raw_dir / name).exists() for name in RAW_CACHE_FILENAMES)
    if not needs_unpack:
        return False

    raw_dir.mkdir(parents=True, exist_ok=True)
    payload = json.loads(brotli.decompress(legacy_bundle_path.read_bytes()).decode("utf-8"))
    for name, content in payload.items():
        if name in RAW_CACHE_FILENAMES:
            (raw_dir / name).write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
    return True


def run_full_pipeline(
    trialglass_root: Path | None = None,
    refresh_live: bool = False,
    repack_seed: bool = False,
    discover_target_rcts: int = 0,
) -> Dict[str, Any]:
    root = trialglass_root or Path(__file__).resolve().parents[1]
    raw_dir = root / "data" / "raw"
    shards_dir = root / "public_shards"
    chunks_dir = root / "data_corpus" / "seed_chunks"
    legacy_seed_bundle = root / "data_corpus" / "verified_real_seed.json.br"

    if discover_target_rcts > 0:
        run_bulk_discovery(trialglass_root=root, target_distinct_rcts=discover_target_rcts)
    else:
        reload_in_place()

    if refresh_live:
        for name in RAW_CACHE_FILENAMES:
            p = raw_dir / name
            if p.exists():
                p.unlink()
    elif not repack_seed:
        unpack_verified_seed_bundle_if_needed(raw_dir, chunks_dir, legacy_seed_bundle)

    # If `registry_history_raw.json` holds an older smaller slice than current `BENCHMARK_COHORT`, clear stale merged json
    # (retaining `data/raw/checkpoints/` so checkpointed streams/XMLs reuse instantly!)
    if (raw_dir / "registry_history_raw.json").exists():
        existing_reg = json.loads((raw_dir / "registry_history_raw.json").read_text(encoding="utf-8"))
        if not all(e.nct_id in existing_reg for e in BENCHMARK_COHORT):
            (raw_dir / "registry_history_raw.json").unlink()
            if (raw_dir / "literature_jats_parsed.json").exists():
                (raw_dir / "literature_jats_parsed.json").unlink()
            repack_seed = True

    print(f"[pipeline] Ingesting longitudinal registry history for {len(BENCHMARK_COHORT)} RCTs...", flush=True)
    reg_records, reg_meta = ingest_cohort_registry_history(raw_dir, BENCHMARK_COHORT)
    print(f"[pipeline] Ingesting biomedical literature & openFDA labels for {len(BENCHMARK_COHORT)} RCTs...", flush=True)
    papers, fda_labels = ingest_cohort_literature(raw_dir, BENCHMARK_COHORT)

    seed_manifest_path = chunks_dir / "seed_manifest.json"
    if refresh_live or repack_seed or not seed_manifest_path.exists():
        print("[pipeline] Packing chunked Brotli seed archive under data_corpus/seed_chunks/...", flush=True)
        seed_manifest = pack_verified_seed_bundle(raw_dir, chunks_dir, distinct_rcts=len(reg_records))
    else:
        seed_manifest = json.loads(seed_manifest_path.read_text(encoding="utf-8"))

    # Group sibling publications per NCT ID for T3 multi-paper split-reporting awareness
    siblings_by_nct: Dict[str, List[Dict[str, str]]] = {}
    for entry in BENCHMARK_COHORT:
        siblings_by_nct[entry.nct_id] = [
            {
                "pmid": pub.pmid,
                "pmcid": pub.pmcid,
                "paper_scope": pub.paper_scope,
                "scope_note": pub.scope_note,
            }
            for pub in entry.publications
        ]

    print("[pipeline] Running deterministic integer SAE & zero-leakage CONSORT 5-element diffing...", flush=True)
    pub_cards: List[Dict[str, Any]] = []
    for entry in BENCHMARK_COHORT:
        reg_rec = reg_records[entry.nct_id]
        for pub in entry.publications:
            paper = papers.get(f"{entry.nct_id}:{pub.pmid}") or papers[pub.pmid]
            sae_comp = compare_registry_vs_publication_saes(
                ae_module=reg_rec.get("adverse_events_module") or {},
                paper=paper,
                reg_record=reg_rec,
            )
            card = diff_trial_and_publication(
                reg_record=reg_rec,
                paper=paper,
                sae_comparison=sae_comp,
                sibling_pmids_for_nct=siblings_by_nct[entry.nct_id],
            )
            pub_cards.append(card)

    print("[pipeline] Compiling 8,192 12-bit SHA-256 prefix-bucketed .json.br static shards...", flush=True)
    shard_stats = compile_static_shards(
        output_dir=shards_dir,
        pub_cards=pub_cards,
        reg_records=reg_records,
        fda_labels=fda_labels,
    )

    print("[pipeline] Running blind 49-trial Oxford COMPare benchmark & writing BENCHMARK_REPORT.md...", flush=True)
    benchmark_metrics = run_compare_benchmark_and_write_report(
        trialglass_root=root,
        reg_records=reg_records,
        pub_cards=pub_cards,
        provenance_meta=reg_meta,
        shard_stats=shard_stats,
        fda_labels=fda_labels,
    )

    print("[pipeline] Exporting CC-BY-4.0 citable open dataset release into dataset_release/...", flush=True)
    dataset_release_stats = export_open_dataset(
        trialglass_root=root,
        reg_records=reg_records,
        pub_cards=pub_cards,
        benchmark_metrics=benchmark_metrics,
        provenance_meta=reg_meta,
    )

    outcome_counts: Dict[str, int] = {}
    sae_counts: Dict[str, int] = {}
    badge_counts: Dict[str, int] = {}
    for c in pub_cards:
        ost = c["outcome_audit"]["status"]
        sst = c["sae_audit"]["status"]
        bdg = c["overall_badge"]
        outcome_counts[ost] = outcome_counts.get(ost, 0) + 1
        sae_counts[sst] = sae_counts.get(sst, 0) + 1
        badge_counts[bdg] = badge_counts.get(bdg, 0) + 1

    build_report = {
        "provenance": reg_meta,
        "shard_stats": shard_stats,
        "dataset_release": dataset_release_stats,
        "outcome_status_distribution": outcome_counts,
        "sae_status_distribution": sae_counts,
        "overall_badge_distribution": badge_counts,
        "compare_benchmark_summary": benchmark_metrics["compare_benchmark"],
        "seed_chunks_total_bytes": seed_manifest.get("total_compressed_bytes", 0),
        "seed_chunks_max_chunk_bytes": seed_manifest.get("max_chunk_bytes", 0),
    }
    (raw_dir / "latest_build_report.json").write_text(
        json.dumps(build_report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return build_report


def ensure_shards_compiled(trialglass_root: Path | None = None) -> None:
    """Auto-compile the 8,192 `.json.br` shards on a fresh checkout if `public_shards/` is missing or outdated."""
    root = trialglass_root or Path(__file__).resolve().parents[1]
    shards_dir = root / "public_shards"
    raw_dir = root / "data" / "raw"
    reload_in_place()
    cat_file = shards_dir / "catalog_summary.json.br"
    needs_build = not cat_file.exists() or not (raw_dir / "registry_history_raw.json").exists()
    if not needs_build:
        try:
            cat = json.loads(brotli.decompress(cat_file.read_bytes()).decode("utf-8"))
            if cat.get("distinct_rct_count", 0) < len(BENCHMARK_COHORT):
                needs_build = True
        except Exception:
            needs_build = True
    if needs_build:
        run_full_pipeline(trialglass_root=root, refresh_live=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh-live", action="store_true", help="Re-fetch fresh payloads from live public APIs")
    parser.add_argument("--repack-seed", action="store_true", help="Force re-packing seed_chunks/")
    parser.add_argument("--discover-rcts", type=int, default=0, help="Run auto-discovery to target >=N distinct RCTs")
    args = parser.parse_args()
    report = run_full_pipeline(
        refresh_live=args.refresh_live,
        repack_seed=args.repack_seed,
        discover_target_rcts=args.discover_rcts,
    )
    print(json.dumps(report, indent=2))
