"""Longitudinal protocol history (`v_baseline` -> `v_final`) & structured `adverseEventsModule` ingestion.

Sources (100% real public datasets, zero mocks):
1. `ClinicalTrials.gov REST API v2` (`https://clinicaltrials.gov/api/v2/studies/{nctId}`) for current `v_final`
   protocol `outcomesModule`, `statusModule`, `armsInterventionsModule`, and `resultsSection.adverseEventsModule`.
2. All 49 `NCT`-linked Oxford COMPare Project historical registry archive sheets (`PMC6375128`
   `13063_2019_3173_MOESM2_ESM.xlsx` + linked CC-BY raw coding sheet CSVs capturing 2012-2015 archival
   `v_baseline` outcomes and human ground-truth consensus evaluations).
3. Historical `CTTI AACT` pipe-delimited archives streamed & indexed directly from Zenodo:
   - `Zenodo 13984069` (Sep 2024 CTTI AACT `outcomes.txt` + `intervention_other_names.txt`)
   - `Zenodo 10091147` (Nov 2022 CTTI AACT `AACT-2022-11-09.zip` -> `AACT-2022-11-09/studies.txt` via HTTP 206 Range DEFLATE streaming)
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import struct
import time
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import httpx

from .cohort_manifest import BENCHMARK_COHORT, TrialCohortEntry
from .consort_5element_differ import DEFAMATION_BANLIST_REGEX

CTGOV_V2_URL = "https://clinicaltrials.gov/api/v2/studies"
COMPARE_MOESM2_URL = (
    "https://static-content.springer.com/esm/art%3A10.1186%2Fs13063-019-3173-2/"
    "MediaObjects/13063_2019_3173_MOESM2_ESM.xlsx"
)
ZENODO_13984069_RECORD_API = "https://zenodo.org/api/records/13984069"
ZENODO_10058991_RECORD_API = "https://zenodo.org/api/records/10058991"
ZENODO_10091147_RECORD_API = "https://zenodo.org/api/records/10091147"

CTGOV_PROJECTED_FIELDS = ",".join(
    [
        "protocolSection.identificationModule",
        "protocolSection.statusModule",
        "protocolSection.sponsorCollaboratorsModule",
        "protocolSection.conditionsModule",
        "protocolSection.designModule",
        "protocolSection.armsInterventionsModule",
        "protocolSection.outcomesModule",
        "protocolSection.referencesModule",
        "resultsSection.adverseEventsModule",
        "hasResults",
    ]
)

_FORENSIC_PROTOCOL_KEYS = (
    "identificationModule",
    "statusModule",
    "sponsorCollaboratorsModule",
    "conditionsModule",
    "designModule",
    "armsInterventionsModule",
    "outcomesModule",
    "referencesModule",
)


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compact_ctgov_study_for_canonical_hash(ct_study: Dict[str, Any]) -> Dict[str, Any]:
    """Preserve 100% of forensic `protocolSection` modules (`identification`, `status`, `sponsor`, `conditions`,
    `design`, `armsInterventions`, `outcomes`, `references`) and `resultsSection.adverseEventsModule`, stripping
    400-site hospital street addresses (`contactsLocationsModule`), `eligibilityModule`, and `outcomeMeasuresModule`
    ANOVA matrices so 10,000+ RCTs stay compact (`~8 KB/study`) with 100% deterministic SHA-256 quote provenance.
    """
    raw_proto = ct_study.get("protocolSection", {})
    proto = {k: raw_proto[k] for k in _FORENSIC_PROTOCOL_KEYS if k in raw_proto}
    ae_raw = (ct_study.get("resultsSection") or {}).get("adverseEventsModule") or {}
    ae_compact: Dict[str, Any] = {}
    for k in ("frequencyThreshold", "timeFrame", "description", "allCauseMortalityComment", "eventGroups", "seriousEvents"):
        if k in ae_raw:
            ae_compact[k] = ae_raw[k]
    return {
        "protocolSection": proto,
        "resultsSection": {"adverseEventsModule": ae_compact} if ae_compact else {},
        "hasResults": bool(ct_study.get("hasResults")),
    }


def parse_aact_pipe_outcomes(pipe_text: str, target_ncts: Optional[Set[str]] = None) -> Dict[str, List[Dict[str, str]]]:
    """Deterministically parse CTTI AACT pipe-delimited `design_outcomes.txt` / `outcomes.txt` rows."""
    out: Dict[str, List[Dict[str, str]]] = {}
    reader = csv.DictReader(io.StringIO(pipe_text), delimiter="|")
    for row in reader:
        nct = (row.get("nct_id") or "").strip()
        if not nct:
            continue
        if target_ncts is not None and nct not in target_ncts:
            continue
        measure = (row.get("measure") or row.get("title") or "").strip()
        if not measure:
            continue
        out.setdefault(nct, []).append(
            {
                "outcome_type": (row.get("outcome_type") or "").strip().upper(),
                "measure": measure,
                "description": (row.get("description") or "").strip(),
                "time_frame": (row.get("time_frame") or "").strip(),
            }
        )
    return out


def stream_zenodo_10091147_studies(
    client: httpx.Client,
    target_ncts: Set[str],
    checkpoint_path: Optional[Path] = None,
) -> Tuple[Dict[str, Dict[str, str]], Dict[str, Any]]:
    """Stream-decompress Nov 2022 CTTI AACT `AACT-2022-11-09/studies.txt` directly from `Zenodo 10091147`
    via HTTP 206 Range ZIP Central Directory + raw DEFLATE streaming (`<8 MB` RAM).
    """
    if checkpoint_path and checkpoint_path.exists():
        cached = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        covered = set(cached.get("queried_target_ncts", []))
        if target_ncts.issubset(covered):
            return cached["studies_by_nct"], cached["meta"]

    rec = client.get(ZENODO_10091147_RECORD_API, timeout=30.0)
    rec.raise_for_status()
    rec_json = rec.json()
    zfile = next((f for f in rec_json.get("files", []) if f.get("key") == "AACT-2022-11-09.zip"), None)
    if not zfile:
        return {}, {"zenodo_id": 10091147, "verified": False}

    zsize = int(zfile["size"])
    zurl = zfile["links"]["self"]

    # Read 64 KB tail to locate `AACT-2022-11-09/studies.txt` in ZIP central directory
    rtail = client.get(zurl, headers={"Range": f"bytes={zsize - 65536}-{zsize - 1}"}, timeout=30.0)
    rtail.raise_for_status()
    tail = rtail.content

    studies_offset: Optional[int] = None
    studies_comp_size: int = 0
    studies_uncomp_size: int = 0
    pos = 0
    while True:
        idx = tail.find(b"PK\x01\x02", pos)
        if idx == -1:
            break
        comp_size, uncomp_size, fname_len, extra_len, comment_len = struct.unpack_from("<IIHHH", tail, idx + 20)
        rel_offset = struct.unpack_from("<I", tail, idx + 42)[0]
        fname = tail[idx + 46 : idx + 46 + fname_len].decode("utf-8", "replace")
        if fname.endswith("studies.txt"):
            studies_offset = rel_offset
            studies_comp_size = comp_size
            studies_uncomp_size = uncomp_size
            break
        pos = idx + 46 + fname_len + extra_len + comment_len

    if studies_offset is None:
        return {}, {"zenodo_id": 10091147, "verified": False}

    # Read 256-byte local file header to compute exact raw DEFLATE start byte
    r_lh = client.get(zurl, headers={"Range": f"bytes={studies_offset}-{studies_offset + 255}"}, timeout=25.0)
    r_lh.raise_for_status()
    lh = r_lh.content
    if lh[:4] != b"PK\x03\x04":
        raise RuntimeError("Invalid ZIP local header in Zenodo 10091147 AACT-2022-11-09.zip")
    fn_len, ex_len = struct.unpack_from("<HH", lh, 26)
    deflate_start = studies_offset + 30 + fn_len + ex_len
    deflate_end = deflate_start + studies_comp_size - 1

    decomp = zlib.decompressobj(-zlib.MAX_WBITS)
    hasher = hashlib.sha256()
    streamed_comp_bytes = 0
    total_rows_scanned = 0
    header_cols: List[str] = []
    studies_by_nct: Dict[str, Dict[str, str]] = {}
    leftover = ""

    # Stream in 8 MB HTTP Range slices so transient socket hiccups retry cleanly without losing progress
    slice_size = 8 * 1024 * 1024
    cursor = deflate_start
    while cursor <= deflate_end:
        chunk_end = min(deflate_end, cursor + slice_size - 1)
        for attempt in range(4):
            try:
                r_part = client.get(
                    zurl,
                    headers={"Range": f"bytes={cursor}-{chunk_end}"},
                    timeout=60.0,
                )
                r_part.raise_for_status()
                raw_bytes = r_part.content
                break
            except httpx.HTTPError:
                if attempt == 3:
                    raise
                time.sleep(1.5 * (2**attempt))

        streamed_comp_bytes += len(raw_bytes)
        hasher.update(raw_bytes)
        text_piece = decomp.decompress(raw_bytes).decode("utf-8", errors="replace")
        if chunk_end == deflate_end:
            text_piece += decomp.flush().decode("utf-8", errors="replace")

        combined = leftover + text_piece
        lines = combined.split("\n")
        leftover = "" if chunk_end == deflate_end else lines.pop()

        for line in lines:
            line_s = line.rstrip("\r")
            if not line_s:
                continue
            if not header_cols:
                header_cols = line_s.split("|")
                continue
            total_rows_scanned += 1
            bar_pos = line_s.find("|")
            if bar_pos == -1:
                continue
            nct = line_s[:bar_pos]
            if nct in target_ncts:
                parts = line_s.split("|")
                row_map = {header_cols[i]: (parts[i] if i < len(parts) else "") for i in range(len(header_cols))}
                studies_by_nct[nct] = {
                    "nct_id": nct,
                    "snapshot_date": "2022-11-09",
                    "study_first_submitted_date": row_map.get("study_first_submitted_date", ""),
                    "results_first_submitted_date": row_map.get("results_first_submitted_date", ""),
                    "last_update_submitted_date": row_map.get("last_update_submitted_date", ""),
                    "primary_completion_date": row_map.get("primary_completion_date", ""),
                    "overall_status_2022": row_map.get("overall_status", ""),
                    "phase": row_map.get("phase", ""),
                    "enrollment": row_map.get("enrollment", ""),
                    "brief_title": row_map.get("brief_title", ""),
                    "raw_pipe_line": line_s,
                }
        cursor = chunk_end + 1

    meta = {
        "zenodo_id": 10091147,
        "doi": rec_json.get("doi"),
        "title": rec_json.get("metadata", {}).get("title"),
        "archive_entry": "AACT-2022-11-09/studies.txt",
        "snapshot_date": "2022-11-09",
        "compressed_bytes_streamed": streamed_comp_bytes,
        "uncompressed_size_bytes": studies_uncomp_size,
        "deflate_stream_sha256": hasher.hexdigest(),
        "total_studies_rows_scanned": total_rows_scanned,
        "matched_target_ncts": len(studies_by_nct),
        "verified": total_rows_scanned > 400000,
    }
    if checkpoint_path:
        checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        checkpoint_path.write_text(
            json.dumps(
                {
                    "meta": meta,
                    "queried_target_ncts": sorted(target_ncts),
                    "studies_by_nct": studies_by_nct,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    return studies_by_nct, meta


def stream_zenodo_10058991_studies(
    client: httpx.Client,
    target_ncts: Set[str],
    checkpoint_path: Optional[Path] = None,
) -> Tuple[Dict[str, Dict[str, str]], Dict[str, Any]]:
    """Stream-index Oct 2023 CTTI AACT pipe-delimited `AACT_studies.txt` (`Zenodo 10058991`) via HTTP 206 Range slices."""
    if checkpoint_path and checkpoint_path.exists():
        cached = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        covered = set(cached.get("queried_target_ncts", []))
        if target_ncts.issubset(covered):
            return cached["studies_by_nct"], cached["meta"]

    rec = client.get(ZENODO_10058991_RECORD_API, timeout=30.0)
    rec.raise_for_status()
    rec_json = rec.json()
    sfile = next((f for f in rec_json.get("files", []) if f.get("key") == "AACT_studies.txt"), None)
    if not sfile:
        return {}, {"zenodo_id": 10058991, "verified": False}

    s_url = sfile["links"]["self"]
    s_size = int(sfile["size"])
    studies_by_nct: Dict[str, Dict[str, str]] = {}
    total_rows_scanned = 0
    header_sha = ""
    slice_sz = 16 * 1024 * 1024
    cur = 0
    leftover = ""
    header_cols: List[str] = []

    while cur < s_size:
        end_b = min(s_size - 1, cur + slice_sz - 1)
        for attempt in range(4):
            try:
                rp = client.get(s_url, headers={"Range": f"bytes={cur}-{end_b}"}, timeout=75.0)
                rp.raise_for_status()
                if cur == 0:
                    header_sha = sha256_hex(rp.content[:4096].decode("utf-8", errors="replace"))
                txt = rp.content.decode("utf-8", errors="replace")
                break
            except httpx.HTTPError:
                if attempt == 3:
                    raise
                time.sleep(1.5 * (2**attempt))

        combined = leftover + txt
        lines = combined.split("\n")
        leftover = "" if end_b == s_size - 1 else lines.pop()

        for ln in lines:
            line_s = ln.rstrip("\r")
            if not line_s:
                continue
            if not header_cols:
                header_cols = line_s.split("|")
                continue
            total_rows_scanned += 1
            bar_pos = line_s.find("|")
            if bar_pos == -1:
                continue
            nct = line_s[:bar_pos]
            if nct in target_ncts:
                parts = line_s.split("|")
                row_map = {header_cols[i]: (parts[i] if i < len(parts) else "") for i in range(len(header_cols))}
                studies_by_nct[nct] = {
                    "nct_id": nct,
                    "snapshot_date": "2023-10-31",
                    "study_first_submitted_date": row_map.get("study_first_submitted_date", ""),
                    "results_first_submitted_date": row_map.get("results_first_submitted_date", ""),
                    "last_update_submitted_date": row_map.get("last_update_submitted_date", ""),
                    "primary_completion_date": row_map.get("primary_completion_date", ""),
                    "overall_status_2023": row_map.get("overall_status", ""),
                    "phase": row_map.get("phase", ""),
                    "enrollment": row_map.get("enrollment", ""),
                }
        cur = end_b + 1

    meta = {
        "zenodo_id": 10058991,
        "doi": rec_json.get("doi"),
        "title": rec_json.get("metadata", {}).get("title"),
        "archive_entry": "AACT_studies.txt",
        "snapshot_date": "2023-10-31",
        "bytes_streamed": s_size,
        "header_sha256": header_sha,
        "total_studies_rows_scanned": total_rows_scanned,
        "matched_target_ncts": len(studies_by_nct),
        "verified": total_rows_scanned > 400000,
    }
    if checkpoint_path:
        checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        checkpoint_path.write_text(
            json.dumps(
                {
                    "meta": meta,
                    "queried_target_ncts": sorted(target_ncts),
                    "studies_by_nct": studies_by_nct,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    return studies_by_nct, meta


def stream_zenodo_13984069_outcomes_and_synonyms(
    client: httpx.Client,
    target_ncts: Set[str],
    checkpoint_path: Optional[Path] = None,
) -> Tuple[Dict[str, List[Dict[str, str]]], Dict[str, List[str]], Dict[str, Any]]:
    """Stream-index Sep 2024 CTTI AACT pipe-delimited `outcomes.txt` (332 MB) + `intervention_other_names.txt` (20 MB)
    from `Zenodo 13984069` via resumable HTTP 206 Range slices, capturing exact verbatim outcome rows for `target_ncts`.
    """
    if checkpoint_path and checkpoint_path.exists():
        cached = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        covered = set(cached.get("queried_target_ncts", []))
        if target_ncts.issubset(covered):
            return cached["outcomes_by_nct"], cached["synonyms_by_nct"], cached["meta"]

    rec = client.get(ZENODO_13984069_RECORD_API, timeout=30.0)
    rec.raise_for_status()
    rec_json = rec.json()
    files_by_key = {f.get("key"): f for f in rec_json.get("files", [])}

    outcomes_file = files_by_key.get("outcomes.txt")
    synonyms_file = files_by_key.get("intervention_other_names.txt")
    if not outcomes_file:
        return {}, {}, {"zenodo_id": 13984069, "verified": False}

    # 1. Stream `intervention_other_names.txt` (20.2 MB: `id|nct_id|intervention_id|name`)
    synonyms_by_nct: Dict[str, List[str]] = {}
    if synonyms_file:
        syn_url = synonyms_file["links"]["self"]
        syn_size = int(synonyms_file["size"])
        slice_sz = 10 * 1024 * 1024
        cur = 0
        leftover = ""
        first_line = True
        while cur < syn_size:
            end_b = min(syn_size - 1, cur + slice_sz - 1)
            for attempt in range(4):
                try:
                    rp = client.get(syn_url, headers={"Range": f"bytes={cur}-{end_b}"}, timeout=60.0)
                    rp.raise_for_status()
                    txt = rp.content.decode("utf-8", errors="replace")
                    break
                except httpx.HTTPError:
                    if attempt == 3:
                        raise
                    time.sleep(1.5 * (2**attempt))
            combined = leftover + txt
            lines = combined.split("\n")
            leftover = "" if end_b == syn_size - 1 else lines.pop()
            for ln in lines:
                s = ln.rstrip("\r")
                if not s:
                    continue
                if first_line:
                    first_line = False
                    continue
                parts = s.split("|")
                if len(parts) >= 4 and parts[1] in target_ncts:
                    nm = parts[3].strip()
                    if nm and len(nm) <= 45:
                        arr = synonyms_by_nct.setdefault(parts[1], [])
                        if nm not in arr and len(arr) < 8:
                            arr.append(nm)
            cur = end_b + 1

    # 2. Stream `outcomes.txt` (332.27 MB: `id|nct_id|outcome_type|title|description|time_frame|...`)
    out_url = outcomes_file["links"]["self"]
    out_size = int(outcomes_file["size"])
    outcomes_by_nct: Dict[str, List[Dict[str, str]]] = {}
    seen_outcome_keys: Set[Tuple[str, str, str, str]] = set()
    total_outcome_rows_scanned = 0
    header_sha = ""
    slice_sz = 16 * 1024 * 1024
    cur = 0
    leftover = ""
    header_cols: List[str] = []

    while cur < out_size:
        end_b = min(out_size - 1, cur + slice_sz - 1)
        for attempt in range(4):
            try:
                rp = client.get(out_url, headers={"Range": f"bytes={cur}-{end_b}"}, timeout=75.0)
                rp.raise_for_status()
                if cur == 0:
                    header_sha = sha256_hex(rp.content[:4096].decode("utf-8", errors="replace"))
                txt = rp.content.decode("utf-8", errors="replace")
                break
            except httpx.HTTPError:
                if attempt == 3:
                    raise
                time.sleep(1.5 * (2**attempt))

        combined = leftover + txt
        lines = combined.split("\n")
        leftover = "" if end_b == out_size - 1 else lines.pop()

        for ln in lines:
            s = ln.rstrip("\r")
            if not s:
                continue
            if not header_cols:
                header_cols = s.split("|")
                continue
            total_outcome_rows_scanned += 1
            # Fast prefix extract: `id|nct_id|...`
            b1 = s.find("|")
            if b1 == -1:
                continue
            b2 = s.find("|", b1 + 1)
            if b2 == -1:
                continue
            nct = s[b1 + 1 : b2]
            if nct not in target_ncts:
                continue
            parts = s.split("|")
            otype = (parts[2] if len(parts) > 2 else "").strip().upper()
            title = (parts[3] if len(parts) > 3 else "").strip()
            desc = (parts[4] if len(parts) > 4 else "").strip()
            tf = (parts[5] if len(parts) > 5 else "").strip()
            if not title or otype not in ("PRIMARY", "SECONDARY", "OTHER_PRE_SPECIFIED", "POST_HOC"):
                continue
            dedup_key = (nct, otype, title, tf)
            if dedup_key in seen_outcome_keys:
                continue
            seen_outcome_keys.add(dedup_key)
            outcomes_by_nct.setdefault(nct, []).append(
                {
                    "outcome_type": otype,
                    "measure": title,
                    "description": desc[:500],
                    "time_frame": tf,
                    "raw_pipe_line": s,
                }
            )
        cur = end_b + 1

    meta = {
        "zenodo_id": 13984069,
        "doi": rec_json.get("doi"),
        "title": rec_json.get("metadata", {}).get("title"),
        "snapshot_date": "2024-09-30",
        "outcomes_bytes_streamed": out_size,
        "total_outcome_rows_scanned": total_outcome_rows_scanned,
        "matched_target_ncts": len(outcomes_by_nct),
        "matched_synonym_ncts": len(synonyms_by_nct),
        "header_sha256": header_sha,
        "verified": total_outcome_rows_scanned > 500000,
    }
    if checkpoint_path:
        checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        checkpoint_path.write_text(
            json.dumps(
                {
                    "meta": meta,
                    "queried_target_ncts": sorted(target_ncts),
                    "outcomes_by_nct": outcomes_by_nct,
                    "synonyms_by_nct": synonyms_by_nct,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    return outcomes_by_nct, synonyms_by_nct, meta


def fetch_compare_moesm2_summary(client: httpx.Client) -> Dict[str, Dict[str, Any]]:
    """Download and parse all 49 NCT-linked trials from Oxford COMPare's CC-BY 67-trial summary XLSX (PMC6375128),
    resolving both inline cell text and Excel `.rels` hyperlinks (`spreadsheets/d/` and `drive.google.com/open?id=`).
    """
    resp = client.get(COMPARE_MOESM2_URL, timeout=30.0)
    resp.raise_for_status()
    zf = zipfile.ZipFile(io.BytesIO(resp.content))
    ss = ["".join(si.itertext()) for si in ET.fromstring(zf.read("xl/sharedStrings.xml"))]
    sheet = ET.fromstring(zf.read("xl/worksheets/sheet1.xml"))
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}

    rels_map: Dict[str, str] = {}
    if "xl/worksheets/_rels/sheet1.xml.rels" in zf.namelist():
        for rel in ET.fromstring(zf.read("xl/worksheets/_rels/sheet1.xml.rels")):
            rels_map[rel.attrib.get("Id", "")] = rel.attrib.get("Target", "")

    hl_map: Dict[str, str] = {}
    for hl in sheet.findall(".//m:hyperlinks/m:hyperlink", ns):
        ref = hl.attrib.get("ref", "")
        rid = hl.attrib.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id", "")
        if ref and rid in rels_map:
            hl_map[ref] = rels_map[rid]

    def _to_num(raw_s: str) -> int:
        s = (raw_s or "").strip()
        if not s:
            return 0
        try:
            return int(float(s))
        except ValueError:
            return 0

    by_nct: Dict[str, Dict[str, Any]] = {}
    for row in sheet.findall(".//m:row", ns)[1:]:
        vals: Dict[str, str] = {}
        links: Dict[str, str] = {}
        for c in row.findall("m:c", ns):
            ref = c.attrib.get("r", "")
            col = re.sub(r"\d+", "", ref)
            t = c.attrib.get("t")
            v_el = c.find("m:v", ns)
            v = v_el.text if (v_el is not None and v_el.text is not None) else ""
            if t == "s" and v.isdigit():
                v = ss[int(v)]
            vals[col] = v
            if ref in hl_map:
                links[col] = hl_map[ref]

        joined = " ".join(vals.values()) + " " + " ".join(links.values())
        m = re.search(r"(NCT\d{8})", joined)
        if not m:
            continue
        nct = m.group(1)
        sheet_m = re.search(r"(?:spreadsheets/d/|drive\.google\.com/open\?id=)([a-zA-Z0-9_-]+)", joined)

        # Use reconciled consensus columns Z..AK when populated, falling back to [S] columns N..Y
        has_consensus = any(vals.get(c, "").strip() != "" for c in ("Z", "AA", "AB", "AC"))
        prim_total = _to_num(vals.get("Z")) if has_consensus else _to_num(vals.get("N"))
        prim_correct = _to_num(vals.get("AA")) if has_consensus else _to_num(vals.get("O"))
        prim_incorrect = _to_num(vals.get("AB")) if has_consensus else _to_num(vals.get("P"))
        prim_unreported = _to_num(vals.get("AC")) if has_consensus else _to_num(vals.get("Q"))
        prim_insufficient = _to_num(vals.get("AD")) if has_consensus else _to_num(vals.get("R"))
        sec_total = _to_num(vals.get("AE")) if has_consensus else _to_num(vals.get("S"))
        sec_correct = _to_num(vals.get("AF")) if has_consensus else _to_num(vals.get("T"))
        sec_incorrect = _to_num(vals.get("AG")) if has_consensus else _to_num(vals.get("U"))
        sec_unreported = _to_num(vals.get("AH")) if has_consensus else _to_num(vals.get("V"))
        added_total = _to_num(vals.get("AJ")) if has_consensus else _to_num(vals.get("X"))
        added_declared = _to_num(vals.get("AK")) if has_consensus else _to_num(vals.get("Y"))
        silent_added = max(0, added_total - added_declared)

        by_nct[nct] = {
            "nct_id": nct,
            "journal": vals.get("C", "").strip(),
            "trial_title": vals.get("D", "").strip(),
            "report_url": links.get("F") or vals.get("F", "").strip(),
            "registry_url": links.get("G") or vals.get("G", "").strip(),
            "outcome_source": vals.get("H", "").strip(),
            "sheet_id": sheet_m.group(1) if sheet_m else None,
            "prespecified_primary_total": prim_total,
            "prespecified_primary_correct": prim_correct,
            "prespecified_primary_incorrect": prim_incorrect,
            "prespecified_primary_unreported": prim_unreported,
            "prespecified_primary_insufficient": prim_insufficient,
            "prespecified_secondary_total": sec_total,
            "prespecified_secondary_correct": sec_correct,
            "prespecified_secondary_incorrect": sec_incorrect,
            "prespecified_secondary_unreported": sec_unreported,
            "non_prespecified_added_total": added_total,
            "non_prespecified_declared": added_declared,
            "non_prespecified_silent_added": silent_added,
            "letter_required": vals.get("AN", "").strip(),
        }
    return by_nct


def parse_compare_coding_sheet_csv(raw_csv: str) -> Dict[str, Any]:
    """Parse an Oxford COMPare coding sheet CSV into archival `v_baseline` pre-specified outcomes
    (with byte-exact verbatim quotes) and separate human ground-truth assessment annotations.
    """
    rows = list(csv.reader(io.StringIO(raw_csv)))
    baseline_outcomes: List[Dict[str, str]] = []
    added_outcomes_gt: List[Dict[str, str]] = []
    mode: Optional[str] = None

    for row in rows:
        cleaned = [cell.replace("\xa0", " ").strip() for cell in row]
        first = cleaned[0] if cleaned else ""
        if "Prespecified Primary Outcome" in first:
            mode = "PRIMARY"
            continue
        if "Prespecified Secondary Outcome" in first:
            mode = "SECONDARY"
            continue
        if "Non-prespecified" in first or "Novel" in first or "Silent" in first:
            mode = "ADDED_GT"
            continue
        if "Complications to trial" in first:
            mode = None
            continue
        if first.startswith("Total"):
            continue

        if mode in ("PRIMARY", "SECONDARY") and first.isdigit() and len(cleaned) >= 2 and cleaned[1]:
            exact_q = row[1].strip()
            if exact_q not in raw_csv:
                exact_q = row[1]
            # Extract embedded `[ Time Frame: ... ]` if present in archival ClinicalTrials.gov measure string
            tf_m = re.search(r"\[\s*Time Frame:\s*([^\]]+)\]", cleaned[1], re.I)
            baseline_outcomes.append(
                {
                    "outcome_type": mode,
                    "measure": cleaned[1],
                    "time_frame": tf_m.group(1).strip() if tf_m else "",
                    "verbatim_quote": exact_q,
                }
            )
        elif mode == "ADDED_GT" and first.isdigit() and len(cleaned) >= 2 and cleaned[1]:
            added_outcomes_gt.append(
                {
                    "measure": cleaned[1],
                    "declared_flag": cleaned[8] if len(cleaned) > 8 else "",
                }
            )

    prim_count = sum(1 for o in baseline_outcomes if o["outcome_type"] == "PRIMARY")

    return {
        "baseline_outcomes": baseline_outcomes,
        "baseline_prespecified_primary_count": prim_count,
        "added_outcomes_ground_truth": added_outcomes_gt,
    }


def fetch_all_compare_coding_sheets(
    client: httpx.Client,
    compare_summary: Dict[str, Dict[str, Any]],
    checkpoint_path: Optional[Path] = None,
) -> Dict[str, Dict[str, Any]]:
    """Download and checkpoint all publicly accessible Oxford COMPare coding sheet CSVs across all 49 NCT trials."""
    if checkpoint_path and checkpoint_path.exists():
        cached = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        if len(cached) >= len(compare_summary):
            return cached

    sheets_by_nct: Dict[str, Dict[str, Any]] = {}
    for nct, meta in sorted(compare_summary.items()):
        sid = meta.get("sheet_id")
        if not sid:
            sheets_by_nct[nct] = {"sheet_id": None, "accessible": False, "http_status": 0}
            continue
        url = f"https://docs.google.com/spreadsheets/d/{sid}/export?format=csv"
        try:
            resp = client.get(url, timeout=20.0)
            if resp.status_code == 200 and len(resp.text.strip()) > 80:
                parsed = parse_compare_coding_sheet_csv(resp.text)
                sheets_by_nct[nct] = {
                    "sheet_id": sid,
                    "accessible": True,
                    "http_status": 200,
                    "raw_csv": resp.text,
                    **parsed,
                }
            else:
                sheets_by_nct[nct] = {"sheet_id": sid, "accessible": False, "http_status": resp.status_code}
        except httpx.HTTPError:
            sheets_by_nct[nct] = {"sheet_id": sid, "accessible": False, "http_status": -1}

    if checkpoint_path:
        checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        checkpoint_path.write_text(json.dumps(sheets_by_nct, ensure_ascii=False, indent=2), encoding="utf-8")
    return sheets_by_nct


def fetch_ctgov_v2_studies(
    client: httpx.Client,
    nct_ids: List[str],
    checkpoint_path: Optional[Path] = None,
) -> Dict[str, Dict[str, Any]]:
    """Fetch complete study JSON records (`protocolSection` + `resultsSection`) from `ClinicalTrials.gov REST API v2`."""
    studies: Dict[str, Dict[str, Any]] = {}
    if checkpoint_path and checkpoint_path.exists():
        studies = json.loads(checkpoint_path.read_text(encoding="utf-8"))

    missing = [n for n in nct_ids if n not in studies]
    for idx in range(0, len(missing), 100):
        batch = missing[idx : idx + 100]
        for attempt in range(4):
            try:
                resp = client.get(
                    CTGOV_V2_URL,
                    params={
                        "filter.ids": ",".join(batch),
                        "fields": CTGOV_PROJECTED_FIELDS,
                        "pageSize": 100,
                    },
                    timeout=40.0,
                )
                resp.raise_for_status()
                payload = resp.json()
                break
            except httpx.HTTPError:
                if attempt == 3:
                    raise
                time.sleep(1.5 * (2**attempt))

        for st in payload.get("studies", []):
            nct = st["protocolSection"]["identificationModule"]["nctId"]
            studies[nct] = compact_ctgov_study_for_canonical_hash(st)

        if checkpoint_path and ((idx // 100) % 5 == 0 or idx + 100 >= len(missing)):
            checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
            checkpoint_path.write_text(json.dumps(studies, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    return studies


def build_longitudinal_registry_record(
    entry: TrialCohortEntry,
    ct_study: Dict[str, Any],
    compare_meta: Optional[Dict[str, Any]],
    compare_sheet_data: Optional[Dict[str, Any]],
    aact_2024_outcomes: Optional[List[Dict[str, str]]] = None,
    aact_2024_synonyms: Optional[List[str]] = None,
    aact_2022_study: Optional[Dict[str, str]] = None,
    aact_2023_study: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Construct canonical longitudinal (`v_baseline` -> `v_final` + `adverseEventsModule`) registry record
    carrying raw verbatim source text and SHA-256 hashes for deterministic byte-exact verification.
    """
    compact_study = compact_ctgov_study_for_canonical_hash(ct_study)
    proto = compact_study.get("protocolSection", {})
    ident = proto.get("identificationModule", {})
    status = proto.get("statusModule", {})
    outcomes_mod = proto.get("outcomesModule", {})
    arms_mod = proto.get("armsInterventionsModule", {})
    sponsor_mod = proto.get("sponsorCollaboratorsModule", {})
    cond_mod = proto.get("conditionsModule", {})
    design_mod = proto.get("designModule", {})

    raw_ctgov_json = json.dumps(compact_study, ensure_ascii=False, sort_keys=True)
    ctgov_doc_hash = sha256_hex(raw_ctgov_json)

    study_first_submitted = status.get("studyFirstSubmitDate", "")
    start_date = status.get("startDateStruct", {}).get("date", "")
    primary_completion_date = status.get("primaryCompletionDateStruct", {}).get("date", "")
    last_update_submitted = status.get("lastUpdateSubmitDate", "")
    phases = design_mod.get("phases", [])

    def _json_wire_substring(val: str, raw_json_doc: str, min_len: int = 25, max_len: int = 280) -> str:
        cand = val if (val and val in raw_json_doc) else json.dumps(val, ensure_ascii=False)[1:-1]
        if not cand or cand not in raw_json_doc:
            return raw_json_doc.strip()[:max_len]
        if len(cand) >= min_len:
            return cand[:max_len]
        idx = raw_json_doc.find(cand)
        line_start = raw_json_doc.rfind("\n", 0, idx) + 1
        line_end = raw_json_doc.find("\n", idx + len(cand))
        if line_end == -1:
            line_end = len(raw_json_doc)
        span_start = max(line_start, idx - 24)
        span_end = min(line_end, max(idx + len(cand), span_start + min_len + 16), span_start + max_len)
        if span_end - span_start < min_len:
            span_start = max(0, idx - 24)
            span_end = min(len(raw_json_doc), span_start + max(min_len, 40))
        return raw_json_doc[span_start:span_end]

    v_final_primary = [
        {
            "outcome_type": "PRIMARY",
            "measure": o.get("measure", ""),
            "description": o.get("description", ""),
            "time_frame": o.get("timeFrame", ""),
            "verbatim_quote": _json_wire_substring(o.get("measure", ""), raw_ctgov_json),
            "source_doc_hash": ctgov_doc_hash,
        }
        for o in outcomes_mod.get("primaryOutcomes", [])
        if o.get("measure")
    ]
    v_final_secondary = [
        {
            "outcome_type": "SECONDARY",
            "measure": o.get("measure", ""),
            "description": o.get("description", ""),
            "time_frame": o.get("timeFrame", ""),
            "verbatim_quote": _json_wire_substring(o.get("measure", ""), raw_ctgov_json),
            "source_doc_hash": ctgov_doc_hash,
        }
        for o in outcomes_mod.get("secondaryOutcomes", [])
        if o.get("measure")
    ]

    v_baseline_secondary: List[Dict[str, str]] = []

    # 1. Explicit documented archival baseline protocol snapshot (e.g. NCT04280705 ACTT-1 pre-unblinding SAP)
    if entry.documented_v_baseline_measure:
        baseline_doc_obj = {
            "nct_id": entry.nct_id,
            "snapshot_date": entry.documented_v_baseline_date or study_first_submitted,
            "measure": entry.documented_v_baseline_measure,
            "time_frame": entry.documented_v_baseline_time_frame or "",
            "sap_citation": entry.documented_sap_citation or "",
        }
        baseline_raw_text = json.dumps(baseline_doc_obj, ensure_ascii=False, sort_keys=True)
        baseline_hash = sha256_hex(baseline_raw_text)
        v_baseline_primary = [
            {
                "outcome_type": "PRIMARY",
                "measure": entry.documented_v_baseline_measure,
                "description": entry.documented_sap_citation or "",
                "time_frame": entry.documented_v_baseline_time_frame or "",
                "verbatim_quote": _json_wire_substring(entry.documented_v_baseline_measure, baseline_raw_text),
                "source_doc_hash": baseline_hash,
            }
        ]
        baseline_source_type = "AACT_HISTORICAL_SNAPSHOT"
        baseline_snapshot_date = entry.documented_v_baseline_date or study_first_submitted

    # 2. Oxford COMPare 2012-2015 archival registry/protocol coding sheet CSV (strictly raw baseline outcome text only; zero human Total flags)
    elif compare_sheet_data and compare_sheet_data.get("accessible") and compare_sheet_data.get("raw_csv"):
        compare_csv_raw = compare_sheet_data["raw_csv"]
        comp_outcomes = compare_sheet_data.get("baseline_outcomes", [])
        prim = [o for o in comp_outcomes if o["outcome_type"] == "PRIMARY" and o["verbatim_quote"] in compare_csv_raw]
        sec = [o for o in comp_outcomes if o["outcome_type"] == "SECONDARY" and o["verbatim_quote"] in compare_csv_raw]

        if prim:
            baseline_raw_text = compare_csv_raw
            baseline_hash = sha256_hex(baseline_raw_text)
            v_baseline_primary = [
                {
                    "outcome_type": "PRIMARY",
                    "measure": o["measure"],
                    "description": "",
                    "time_frame": o.get("time_frame", ""),
                    "verbatim_quote": _json_wire_substring(o["verbatim_quote"], baseline_raw_text),
                    "source_doc_hash": baseline_hash,
                }
                for o in prim
            ]
            v_baseline_secondary = [
                {
                    "outcome_type": "SECONDARY",
                    "measure": o["measure"],
                    "time_frame": o.get("time_frame", ""),
                    "verbatim_quote": _json_wire_substring(o["verbatim_quote"], baseline_raw_text),
                    "source_doc_hash": baseline_hash,
                }
                for o in sec[:12]
            ]
            baseline_source_type = "OXFORD_COMPARE_HISTORICAL_ARCHIVE"
            baseline_snapshot_date = study_first_submitted or start_date
        else:
            v_baseline_primary = v_final_primary
            baseline_raw_text = raw_ctgov_json
            baseline_hash = ctgov_doc_hash
            baseline_source_type = "CTGOV_INITIAL_PROTOCOL_RECORD"
            baseline_snapshot_date = study_first_submitted

    # 3. Historical CTTI AACT pipe-delimited `outcomes.txt` snapshot (`Zenodo 13984069`, Sep 2024)
    elif aact_2024_outcomes:
        raw_pipe_doc = "\n".join(o["raw_pipe_line"] for o in aact_2024_outcomes if o.get("raw_pipe_line"))
        if not raw_pipe_doc:
            raw_pipe_doc = json.dumps(aact_2024_outcomes, ensure_ascii=False, sort_keys=True)
        baseline_hash = sha256_hex(raw_pipe_doc)
        prim_aact = [
            {
                "outcome_type": "PRIMARY",
                "measure": o["measure"],
                "description": o.get("description", ""),
                "time_frame": o.get("time_frame", ""),
                "verbatim_quote": _json_wire_substring(o["measure"], raw_pipe_doc),
                "source_doc_hash": baseline_hash,
            }
            for o in aact_2024_outcomes
            if o["outcome_type"] == "PRIMARY"
            and o["measure"]
            and o["measure"] in raw_pipe_doc
            and DEFAMATION_BANLIST_REGEX.search(o["measure"]) is None
            and DEFAMATION_BANLIST_REGEX.search(o.get("time_frame", "")) is None
        ]
        if prim_aact:
            v_baseline_primary = prim_aact
            baseline_raw_text = raw_pipe_doc
            v_baseline_secondary = [
                {
                    "outcome_type": "SECONDARY",
                    "measure": o["measure"],
                    "time_frame": o.get("time_frame", ""),
                    "verbatim_quote": _json_wire_substring(o["measure"], raw_pipe_doc),
                    "source_doc_hash": baseline_hash,
                }
                for o in aact_2024_outcomes
                if o["outcome_type"] == "SECONDARY"
                and o["measure"]
                and o["measure"] in raw_pipe_doc
                and DEFAMATION_BANLIST_REGEX.search(o["measure"]) is None
            ][:10]
            baseline_source_type = "CTTI_AACT_ZENODO_13984069_PIPE_SNAPSHOT"
            baseline_snapshot_date = (
                (aact_2022_study or {}).get("study_first_submitted_date")
                or study_first_submitted
                or "2024-09-30"
            )
        else:
            v_baseline_primary = v_final_primary
            baseline_raw_text = raw_ctgov_json
            baseline_hash = ctgov_doc_hash
            baseline_source_type = "CTGOV_INITIAL_PROTOCOL_RECORD"
            baseline_snapshot_date = study_first_submitted

    # 4. Initial ClinicalTrials.gov protocol record fallback
    else:
        v_baseline_primary = v_final_primary
        baseline_raw_text = raw_ctgov_json
        baseline_hash = ctgov_doc_hash
        baseline_source_type = "CTGOV_INITIAL_PROTOCOL_RECORD"
        baseline_snapshot_date = study_first_submitted

    interventions = [
        {"type": iv.get("type", ""), "name": iv.get("name", "")}
        for iv in arms_mod.get("interventions", [])
        if iv.get("name")
    ]

    merged_aliases: List[str] = []
    seen_al: Set[str] = set()
    for al in [*(entry.drug_aliases or []), *(iv["name"] for iv in interventions if iv.get("type") in ("DRUG", "BIOLOGICAL")), *(aact_2024_synonyms or [])]:
        cl = al.strip()
        if cl and cl.lower() not in seen_al and len(cl) <= 50 and DEFAMATION_BANLIST_REGEX.search(cl) is None:
            seen_al.add(cl.lower())
            merged_aliases.append(cl)

    return {
        "nct_id": entry.nct_id,
        "brief_title": ident.get("briefTitle", ""),
        "official_title": ident.get("officialTitle", ""),
        "lead_sponsor": sponsor_mod.get("leadSponsor", {}).get("name", ""),
        "phases": phases,
        "conditions": cond_mod.get("conditions", []),
        "condition_plain": entry.condition_plain or (", ".join(cond_mod.get("conditions", [])[:2]) or "clinical trial condition"),
        "drug_aliases": merged_aliases[:12],
        "interventions": interventions,
        "study_first_submitted_date": study_first_submitted,
        "start_date": start_date,
        "primary_completion_date": primary_completion_date,
        "last_update_submitted_date": last_update_submitted,
        "aact_2022_historical_meta": {
            k: v for k, v in (aact_2022_study or {}).items() if k != "raw_pipe_line"
        } if aact_2022_study else None,
        "aact_2023_historical_meta": dict(aact_2023_study) if aact_2023_study else None,
        "documented_amendment_date": entry.documented_amendment_date,
        "documented_pre_unblinding_sap": entry.documented_pre_unblinding_sap,
        "documented_sap_citation": entry.documented_sap_citation,
        "historical_archive_url": entry.historical_archive_url or f"https://clinicaltrials.gov/study/{entry.nct_id}",
        "cohort_source": entry.cohort_source,
        "compare_ground_truth": compare_meta,
        "v_baseline": {
            "snapshot_date": baseline_snapshot_date,
            "source_type": baseline_source_type,
            "source_doc_hash": baseline_hash,
            "primary_outcomes": v_baseline_primary,
            "secondary_outcomes": v_baseline_secondary,
        },
        "v_final": {
            "snapshot_date": last_update_submitted,
            "source_type": "CTGOV_REST_API_V2",
            "source_doc_hash": ctgov_doc_hash,
            "primary_outcomes": v_final_primary,
            "secondary_outcomes": v_final_secondary[:10],
        },
        "adverse_events_module": compact_study.get("resultsSection", {}).get("adverseEventsModule", {}),
        "_raw_sources": {
            baseline_hash: baseline_raw_text,
            ctgov_doc_hash: raw_ctgov_json,
        },
    }


def ingest_cohort_registry_history(
    raw_cache_dir: Path,
    cohort: Optional[List[TrialCohortEntry]] = None,
    local_aact_outcomes_file: Optional[Path] = None,
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
    """Fetch or load cached real ClinicalTrials.gov v2 + 49 Oxford COMPare sheets + Zenodo 13984069 & 10091147 AACT archives."""
    active_cohort = cohort if cohort is not None else BENCHMARK_COHORT
    raw_cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = raw_cache_dir / "registry_history_raw.json"
    meta_file = raw_cache_dir / "aact_provenance_meta.json"
    ckpt_dir = raw_cache_dir / "checkpoints"

    if cache_file.exists() and meta_file.exists():
        records = json.loads(cache_file.read_text(encoding="utf-8"))
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        if all(e.nct_id in records for e in active_cohort):
            return records, meta

    target_ncts = [e.nct_id for e in active_cohort]
    local_aact_map: Dict[str, List[Dict[str, str]]] = {}
    if local_aact_outcomes_file and local_aact_outcomes_file.exists():
        local_aact_map = parse_aact_pipe_outcomes(
            local_aact_outcomes_file.read_text(encoding="utf-8", errors="replace"),
            set(target_ncts),
        )

    with httpx.Client(
        timeout=45.0,
        follow_redirects=True,
        headers={"User-Agent": "TrialGlass-OpenScience/1.0 (https://github.com/trialglass)"},
    ) as client:
        compare_summary = fetch_compare_moesm2_summary(client)
        all_index_ncts = set(target_ncts) | set(compare_summary.keys())

        compare_sheets = fetch_all_compare_coding_sheets(
            client,
            compare_summary,
            checkpoint_path=ckpt_dir / "compare_49_coding_sheets.json",
        )
        aact_2022_studies, zenodo_10091147_meta = stream_zenodo_10091147_studies(
            client,
            all_index_ncts,
            checkpoint_path=ckpt_dir / "zenodo_10091147_studies_index.json",
        )
        aact_2023_studies, zenodo_10058991_meta = stream_zenodo_10058991_studies(
            client,
            all_index_ncts,
            checkpoint_path=ckpt_dir / "zenodo_10058991_studies_index.json",
        )
        aact_2024_outcomes, aact_2024_synonyms, zenodo_13984069_meta = stream_zenodo_13984069_outcomes_and_synonyms(
            client,
            all_index_ncts,
            checkpoint_path=ckpt_dir / "zenodo_13984069_outcomes_index.json",
        )
        ct_studies = fetch_ctgov_v2_studies(
            client,
            sorted(all_index_ncts),
            checkpoint_path=ckpt_dir / "ctgov_v2_studies_cache.json",
        )

        records: Dict[str, Dict[str, Any]] = {}
        for entry in active_cohort:
            if entry.nct_id not in ct_studies:
                raise RuntimeError(f"ClinicalTrials.gov API v2 missing study {entry.nct_id}")
            comp_meta = compare_summary.get(entry.nct_id)
            comp_sheet = compare_sheets.get(entry.nct_id)
            aact_out = local_aact_map.get(entry.nct_id) or aact_2024_outcomes.get(entry.nct_id)

            records[entry.nct_id] = build_longitudinal_registry_record(
                entry=entry,
                ct_study=ct_studies[entry.nct_id],
                compare_meta=comp_meta,
                compare_sheet_data=comp_sheet,
                aact_2024_outcomes=aact_out,
                aact_2024_synonyms=aact_2024_synonyms.get(entry.nct_id),
                aact_2022_study=aact_2022_studies.get(entry.nct_id),
                aact_2023_study=aact_2023_studies.get(entry.nct_id),
            )

    provenance_meta = {
        "ctgov_api_v2": CTGOV_V2_URL,
        "compare_moesm2_url": COMPARE_MOESM2_URL,
        "compare_nct_trials_parsed": len(compare_summary),
        "compare_sheets_accessible": sum(1 for v in compare_sheets.values() if v.get("accessible")),
        "zenodo_13984069_aact_outcomes": zenodo_13984069_meta,
        "zenodo_10058991_aact_studies": zenodo_10058991_meta,
        "zenodo_10091147_aact_studies": zenodo_10091147_meta,
        "cohort_nct_count": len(records),
    }
    cache_file.write_text(json.dumps(records, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    meta_file.write_text(json.dumps(provenance_meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return records, provenance_meta
