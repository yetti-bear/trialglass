"""10-Year (`2017–2026`) CTTI AACT Monthly ZIP32/ZIP64 HTTP-206 Range Deflate Streamer (`B1` & `B3`).

Streams `design_outcomes.txt` (protocol outcomes — NEVER `outcomes.txt` posted results!), `studies.txt`,
`participant_flows.txt`, `milestones.txt`, and `drop_withdrawals.txt` across all ~118 monthly CTTI AACT
archives (`2017-01-05` through `2026-12-13`) directly from `ctti-aact.nyc3.digitaloceanspaces.com` via
4.3 KiB ZIP32/ZIP64 Central-Directory HTTP Range requests + raw DEFLATE streaming (`zlib.decompressobj(-15)`),
filtering on the fly to the census `NCT` ID set and staging compressed `.jsonl.gz` partitions into
`gs://trialglass-census-aact/`.

Credentials hygiene (`credentials` skill):
- Reads `AACT_EMAIL` and `AACT_PASSWORD` strictly from environment variables or `~/.env` via `python-dotenv`.
- Never logs, prints, or persists credentials or signed query strings.
"""

from __future__ import annotations

import asyncio
import codecs
import csv
from datetime import datetime
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import struct
import time
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple
import zlib

from dotenv import load_dotenv
import httpx

from .gcp_clients import GCS_BUCKET_NAME, get_storage_client

AACT_BASE_URL = "https://aact.ctti-clinicaltrials.org"
_NEW_ROW_ID_NCT_RE = re.compile(r"^\d+\|NCT\d{8}\|")
_NEW_STUDY_ROW_NCT_RE = re.compile(r"^NCT\d{8}\|")


def _load_aact_credentials() -> Tuple[str, str]:
    home_env = Path.home() / ".env"
    if home_env.is_file():
        load_dotenv(dotenv_path=home_env, override=False)
    load_dotenv(override=False)
    email = (os.environ.get("AACT_EMAIL") or "").strip()
    password = (os.environ.get("AACT_PASSWORD") or "").strip()
    if not email or not password:
        raise RuntimeError(
            "Missing AACT_EMAIL or AACT_PASSWORD in environment or ~/.env. "
            "Configure credentials safely via Read-Host -AsSecureString into ~/.env."
        )
    return email, password


def create_authenticated_aact_session() -> Tuple[httpx.Cookies, List[Dict[str, Any]]]:
    """Authenticate to `aact.ctti-clinicaltrials.org` and enumerate all 2017-2026 monthly flat-file snapshots."""
    email, password = _load_aact_credentials()
    with httpx.Client(follow_redirects=True, timeout=30.0) as client:
        login_page = client.get(f"{AACT_BASE_URL}/session/new")
        login_page.raise_for_status()
        csrf_m = re.search(r'name="csrf-token"\s+content="([^"]+)"', login_page.text) or re.search(
            r'name="authenticity_token"\s+value="([^"]+)"',
            login_page.text,
        )
        resp = client.post(
            f"{AACT_BASE_URL}/session",
            data={
                "authenticity_token": csrf_m.group(1) if csrf_m else "",
                "email_address": email,
                "password": password,
            },
        )
        resp.raise_for_status()

        snapshots_by_date: Dict[str, Dict[str, Any]] = {}
        # 1. Enumerate all monthly archives across 2017..2026
        for yr in range(2017, 2027):
            r_yr = client.get(f"{AACT_BASE_URL}/snapshots/flat/{yr}")
            if r_yr.status_code != 200:
                continue
            for m in re.finditer(
                r"([A-Z][a-z]+ \d{1,2}, 20\d{2})(?:(?![A-Z][a-z]+ \d{1,2}, 20\d{2}).){1,600}?(/snapshots/flat/(\d+)/download)",
                r_yr.text,
                re.S,
            ):
                dt_raw, dl_path, snap_id = m.group(1), m.group(2), int(m.group(3))
                iso_date = datetime.strptime(dt_raw, "%B %d, %Y").strftime("%Y-%m-%d")
                snapshots_by_date[iso_date] = {
                    "snapshot_date": iso_date,
                    "snapshot_id": snap_id,
                    "download_path": dl_path,
                    "kind": "monthly",
                }

        # 2. Also include the latest daily snapshot from `/snapshots/flat` if newer than latest monthly
        r_recent = client.get(f"{AACT_BASE_URL}/snapshots/flat")
        if r_recent.status_code == 200:
            m_latest = re.search(
                r"([A-Z][a-z]+ \d{1,2}, 20\d{2})(?:(?![A-Z][a-z]+ \d{1,2}, 20\d{2}).){1,600}?(/snapshots/flat/(\d+)/download)",
                r_recent.text,
                re.S,
            )
            if m_latest:
                iso_latest = datetime.strptime(m_latest.group(1), "%B %d, %Y").strftime("%Y-%m-%d")
                if iso_latest not in snapshots_by_date:
                    snapshots_by_date[iso_latest] = {
                        "snapshot_date": iso_latest,
                        "snapshot_id": int(m_latest.group(3)),
                        "download_path": m_latest.group(2),
                        "kind": "latest_daily",
                    }

        ordered = [snapshots_by_date[d] for d in sorted(snapshots_by_date.keys())]
        if len(ordered) < 110:
            raise RuntimeError(f"Expected >=110 monthly AACT snapshots (2017-2026), found only {len(ordered)}")
        return client.cookies, ordered


async def _get_range_with_retries(
    client: httpx.AsyncClient,
    url: str,
    start_byte: int,
    end_byte: int,
    max_attempts: int = 5,
) -> bytes:
    headers = {"Range": f"bytes={start_byte}-{end_byte}"}
    for attempt in range(max_attempts):
        try:
            resp = await client.get(url, headers=headers, timeout=75.0)
            if resp.status_code in (200, 206):
                return resp.content
            if resp.status_code in (429, 500, 502, 503, 504) and attempt + 1 < max_attempts:
                await asyncio.sleep(1.5 * (2**attempt))
                continue
            resp.raise_for_status()
        except httpx.HTTPError:
            if attempt + 1 >= max_attempts:
                raise
            await asyncio.sleep(1.5 * (2**attempt))
    raise RuntimeError("Exhausted HTTP Range retries")


async def _resolve_signed_zip_url(
    aact_client: httpx.AsyncClient,
    download_path: str,
) -> str:
    for attempt in range(4):
        resp = await aact_client.get(f"{AACT_BASE_URL}{download_path}", follow_redirects=False, timeout=30.0)
        if resp.status_code in (301, 302, 303, 307, 308) and resp.headers.get("location"):
            return resp.headers["location"]
        if attempt + 1 < 4:
            await asyncio.sleep(1.5 * (2**attempt))
    raise RuntimeError(f"Failed to obtain 302 redirect URL for {download_path}")


async def _read_zip_central_directory_entries(
    cdn_client: httpx.AsyncClient,
    signed_url: str,
) -> Tuple[int, Dict[str, Dict[str, int]]]:
    """Parse both 32-bit PKZIP (2017-2023) and 64-bit ZIP64 (2024-2026) Central Directories in ~8 KB of network I/O."""
    probe = await cdn_client.get(signed_url, headers={"Range": "bytes=0-0"}, timeout=25.0)
    probe.raise_for_status()
    total_size = int(probe.headers["content-range"].split("/")[-1])

    tail_len = min(131072, total_size)
    tail = await _get_range_with_retries(cdn_client, signed_url, total_size - tail_len, total_size - 1)

    z64_loc_pos = tail.rfind(b"PK\x06\x07")
    eocd_pos = tail.rfind(b"PK\x05\x06")
    if z64_loc_pos != -1:
        _, z64_eocd_offset, _ = struct.unpack_from("<IQI", tail, z64_loc_pos + 4)
        z64_rel = z64_eocd_offset - (total_size - tail_len)
        if z64_rel >= 0:
            _, _, _, _, _, _, _cd_entries, cd_size, cd_offset = struct.unpack_from("<QHHIIQQQQ", tail, z64_rel + 4)
        else:
            z64_buf = await _get_range_with_retries(cdn_client, signed_url, z64_eocd_offset, z64_eocd_offset + 64)
            _, _, _, _, _, _, _cd_entries, cd_size, cd_offset = struct.unpack_from("<QHHIIQQQQ", z64_buf, 4)
    elif eocd_pos != -1:
        _, _, _, _cd_entries, cd_size, cd_offset, _ = struct.unpack_from("<HHHHIIH", tail, eocd_pos + 4)
    else:
        raise RuntimeError("Neither ZIP64 locator nor EOCD signature found in AACT archive tail")

    cd_bytes = await _get_range_with_retries(cdn_client, signed_url, cd_offset, cd_offset + cd_size - 1)
    entries: Dict[str, Dict[str, int]] = {}
    pos = 0
    while pos + 46 <= len(cd_bytes) and cd_bytes[pos : pos + 4] == b"PK\x01\x02":
        (
            _vm,
            _vn,
            _fl,
            comp_method,
            _tm,
            _dt,
            crc32,
            comp_sz,
            uncomp_sz,
            fn_len,
            extra_len,
            cmt_len,
            _dsk,
            _ia,
            _ea,
            rel_off,
        ) = struct.unpack_from("<HHHHHHIIIHHHHHII", cd_bytes, pos + 4)
        fname = cd_bytes[pos + 46 : pos + 46 + fn_len].decode("utf-8", errors="replace")
        extra = cd_bytes[pos + 46 + fn_len : pos + 46 + fn_len + extra_len]
        epos = 0
        while epos + 4 <= len(extra):
            hdr_id, data_sz = struct.unpack_from("<HH", extra, epos)
            edata = extra[epos + 4 : epos + 4 + data_sz]
            if hdr_id == 0x0001:
                qpos = 0
                if uncomp_sz == 0xFFFFFFFF and qpos + 8 <= len(edata):
                    uncomp_sz = struct.unpack_from("<Q", edata, qpos)[0]
                    qpos += 8
                if comp_sz == 0xFFFFFFFF and qpos + 8 <= len(edata):
                    comp_sz = struct.unpack_from("<Q", edata, qpos)[0]
                    qpos += 8
                if rel_off == 0xFFFFFFFF and qpos + 8 <= len(edata):
                    rel_off = struct.unpack_from("<Q", edata, qpos)[0]
                    qpos += 8
            epos += 4 + data_sz
        base = fname.split("/")[-1].lower()
        entries[base] = {
            "comp_method": comp_method,
            "crc32": crc32,
            "comp_size": comp_sz,
            "uncomp_size": uncomp_sz,
            "local_header_offset": rel_off,
        }
        pos += 46 + fn_len + extra_len + cmt_len
    return total_size, entries


def _parse_pipe_row(raw_row: str, header_cols: List[str]) -> Dict[str, str]:
    # Fast pipe parser handling standard quoted/escaped AACT fields
    if '"' not in raw_row:
        parts = raw_row.split("|")
    else:
        parts = next(csv.reader([raw_row], delimiter="|", quotechar='"'), raw_row.split("|"))
    return {header_cols[i]: (parts[i] if i < len(parts) else "") for i in range(len(header_cols))}


async def _stream_filtered_aact_table_from_zip(
    cdn_client: httpx.AsyncClient,
    signed_url: str,
    entry_meta: Dict[str, int],
    table_name: str,
    snapshot_date: str,
    snapshot_id: int,
    target_ncts: Set[str],
    row_starts_with_nct: bool = False,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Stream-decompress a single `.txt` table inside a remote AACT `.zip` and keep only rows in `target_ncts`."""
    rel_off = entry_meta["local_header_offset"]
    comp_sz = entry_meta["comp_size"]
    lh = await _get_range_with_retries(cdn_client, signed_url, rel_off, rel_off + 255)
    if lh[:4] != b"PK\x03\x04":
        raise RuntimeError(f"Invalid PKZIP local file header for {table_name} in snapshot {snapshot_id}")
    fn_len, ex_len = struct.unpack_from("<HH", lh, 26)
    deflate_start = rel_off + 30 + fn_len + ex_len
    deflate_end = deflate_start + comp_sz - 1

    decomp = zlib.decompressobj(-zlib.MAX_WBITS)
    stream_hasher = hashlib.sha256()
    slice_bytes = 8 * 1024 * 1024
    cursor = deflate_start
    leftover = ""
    header_cols: List[str] = []
    pending_row: Optional[str] = None
    matched_rows: List[Dict[str, Any]] = []
    total_physical_lines = 0

    new_row_re = _NEW_STUDY_ROW_NCT_RE if row_starts_with_nct else _NEW_ROW_ID_NCT_RE

    def _emit_if_target(full_row: str) -> None:
        if not full_row:
            return
        if row_starts_with_nct:
            bar = full_row.find("|")
            if bar == -1:
                return
            nct = full_row[:bar]
        else:
            b1 = full_row.find("|")
            if b1 == -1:
                return
            b2 = full_row.find("|", b1 + 1)
            if b2 == -1:
                return
            nct = full_row[b1 + 1 : b2]
        if nct not in target_ncts:
            return
        parsed = _parse_pipe_row(full_row, header_cols)
        parsed["_snapshot_date"] = snapshot_date
        parsed["_snapshot_id"] = snapshot_id
        parsed["_raw_pipe_line"] = full_row
        parsed["_raw_line_sha256"] = hashlib.sha256(full_row.encode("utf-8")).hexdigest()
        matched_rows.append(parsed)

    utf8_decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    while cursor <= deflate_end:
        chunk_end = min(deflate_end, cursor + slice_bytes - 1)
        raw_chunk = await _get_range_with_retries(cdn_client, signed_url, cursor, chunk_end)
        stream_hasher.update(raw_chunk)
        is_final_chunk = chunk_end == deflate_end
        decomp_bytes = decomp.decompress(raw_chunk)
        if is_final_chunk:
            decomp_bytes += decomp.flush()
        txt = utf8_decoder.decode(decomp_bytes, final=is_final_chunk)

        combined = leftover + txt
        lines = combined.split("\n")
        leftover = "" if chunk_end == deflate_end else lines.pop()

        for raw_ln in lines:
            ln = raw_ln.rstrip("\r")
            if not ln:
                continue
            if not header_cols:
                header_cols = [c.strip().lower() for c in ln.split("|")]
                continue
            total_physical_lines += 1
            if new_row_re.match(ln):
                if pending_row is not None:
                    _emit_if_target(pending_row)
                pending_row = ln
            elif pending_row is not None:
                pending_row = pending_row + " " + ln.strip()

        cursor = chunk_end + 1

    if pending_row is not None:
        _emit_if_target(pending_row)

    stats = {
        "table_name": table_name,
        "snapshot_date": snapshot_date,
        "snapshot_id": snapshot_id,
        "compressed_bytes": comp_sz,
        "deflate_sha256": stream_hasher.hexdigest(),
        "physical_lines_scanned": total_physical_lines,
        "matched_rows": len(matched_rows),
    }
    return matched_rows, stats


def _write_jsonl_gz(path: Path, rows: Iterable[Dict[str, Any]]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    cnt = 0
    with gzip.open(path, "wt", encoding="utf-8") as gz:
        for r in rows:
            gz.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")
            cnt += 1
    return cnt


def _upload_file_to_gcs(bucket, local_path: Path, gcs_blob_path: str) -> None:
    blob = bucket.blob(gcs_blob_path)
    blob.upload_from_filename(str(local_path), timeout=120)


async def stream_all_2017_2026_aact_archives_to_gcs(
    target_ncts: Set[str],
    local_ckpt_dir: Path,
    concurrency: int = 8,
) -> Dict[str, Any]:
    """Stream all ~118 monthly CTTI AACT `design_outcomes.txt` snapshots (2017-2026) plus latest
    `milestones.txt`, `drop_withdrawals.txt`, `participant_flows.txt`, and `studies.txt` into
    local checkpoints and `gs://trialglass-census-aact/`.
    """
    cookies, snapshots = create_authenticated_aact_session()
    storage_client = get_storage_client()
    bucket = storage_client.bucket(GCS_BUCKET_NAME)

    do_ckpt_dir = local_ckpt_dir / "aact_monthly_design_outcomes"
    latest_ckpt_dir = local_ckpt_dir / "aact_latest_aux"
    do_ckpt_dir.mkdir(parents=True, exist_ok=True)
    latest_ckpt_dir.mkdir(parents=True, exist_ok=True)

    sem = asyncio.Semaphore(concurrency)
    completed_count = 0
    total_snaps = len(snapshots)
    t0 = time.time()

    limits = httpx.Limits(max_connections=concurrency * 3, max_keepalive_connections=concurrency * 2)
    async with (
        httpx.AsyncClient(cookies=cookies, timeout=30.0) as aact_client,
        httpx.AsyncClient(limits=limits, timeout=90.0) as cdn_client,
    ):
        async def _process_one_monthly_snapshot(snap: Dict[str, Any]) -> Dict[str, Any]:
            nonlocal completed_count
            sdate = snap["snapshot_date"]
            sid = snap["snapshot_id"]
            out_gz = do_ckpt_dir / f"design_outcomes_{sdate}_{sid}.jsonl.gz"
            meta_json = do_ckpt_dir / f"design_outcomes_{sdate}_{sid}.meta.json"
            gcs_key = f"monthly/design_outcomes/design_outcomes_{sdate}_{sid}.jsonl.gz"

            async with sem:
                if out_gz.is_file() and meta_json.is_file():
                    meta_obj = json.loads(meta_json.read_text(encoding="utf-8"))
                    if not meta_obj.get("uploaded_to_gcs"):
                        await asyncio.to_thread(_upload_file_to_gcs, bucket, out_gz, gcs_key)
                        meta_obj["uploaded_to_gcs"] = True
                        meta_json.write_text(json.dumps(meta_obj, indent=2), encoding="utf-8")
                    completed_count += 1
                    return meta_obj

                signed_url = await _resolve_signed_zip_url(aact_client, snap["download_path"])
                zip_bytes, entries = await _read_zip_central_directory_entries(cdn_client, signed_url)
                if "design_outcomes.txt" not in entries:
                    raise RuntimeError(f"design_outcomes.txt missing in AACT snapshot {sdate} ({sid})")
                rows, stats = await _stream_filtered_aact_table_from_zip(
                    cdn_client=cdn_client,
                    signed_url=signed_url,
                    entry_meta=entries["design_outcomes.txt"],
                    table_name="design_outcomes.txt",
                    snapshot_date=sdate,
                    snapshot_id=sid,
                    target_ncts=target_ncts,
                    row_starts_with_nct=False,
                )
                normalized_rows = [
                    {
                        "snapshot_date": sdate,
                        "snapshot_id": sid,
                        "outcome_id": r.get("id", ""),
                        "nct_id": r.get("nct_id", ""),
                        "outcome_type": (r.get("outcome_type") or "").strip().lower(),
                        "measure": (r.get("measure") or "").strip(),
                        "time_frame": (r.get("time_frame") or "").strip(),
                        "description": (r.get("description") or "").strip(),
                        "raw_pipe_line": r["_raw_pipe_line"],
                        "raw_line_sha256": r["_raw_line_sha256"],
                    }
                    for r in rows
                    if r.get("nct_id") and (r.get("measure") or "").strip()
                ]
                _write_jsonl_gz(out_gz, normalized_rows)
                await asyncio.to_thread(_upload_file_to_gcs, bucket, out_gz, gcs_key)
                stats["archive_total_zip_bytes"] = zip_bytes
                stats["normalized_rows_written"] = len(normalized_rows)
                stats["gcs_uri"] = f"gs://{GCS_BUCKET_NAME}/{gcs_key}"
                stats["uploaded_to_gcs"] = True
                meta_json.write_text(json.dumps(stats, indent=2), encoding="utf-8")

                completed_count += 1
                if completed_count % 10 == 0 or completed_count == total_snaps:
                    elapsed = time.time() - t0
                    print(
                        f"[aact-stream] {completed_count}/{total_snaps} monthly design_outcomes snapshots streamed "
                        f"({sdate}, #{sid}: {len(normalized_rows)} rows, {elapsed:.1f}s elapsed)",
                        flush=True,
                    )
                return stats

        monthly_stats = await asyncio.gather(*[_process_one_monthly_snapshot(s) for s in snapshots])

        # Also stream latest snapshot's `milestones.txt`, `drop_withdrawals.txt`, `participant_flows.txt`, and `studies.txt`
        latest_snap = snapshots[-1]
        l_date = latest_snap["snapshot_date"]
        l_id = latest_snap["snapshot_id"]
        latest_signed = await _resolve_signed_zip_url(aact_client, latest_snap["download_path"])
        _, latest_entries = await _read_zip_central_directory_entries(cdn_client, latest_signed)

        aux_summary: Dict[str, Any] = {}
        for tbl_name, starts_nct in (
            ("milestones.txt", False),
            ("drop_withdrawals.txt", False),
            ("participant_flows.txt", False),
            ("studies.txt", True),
        ):
            stem = tbl_name.replace(".txt", "")
            aux_gz = latest_ckpt_dir / f"{stem}_{l_date}_{l_id}.jsonl.gz"
            aux_meta_path = latest_ckpt_dir / f"{stem}_{l_date}_{l_id}.meta.json"
            gcs_aux_key = f"latest/{stem}.jsonl.gz"
            if aux_gz.is_file() and aux_meta_path.is_file():
                aux_summary[stem] = json.loads(aux_meta_path.read_text(encoding="utf-8"))
                continue
            rows, st = await _stream_filtered_aact_table_from_zip(
                cdn_client=cdn_client,
                signed_url=latest_signed,
                entry_meta=latest_entries[tbl_name],
                table_name=tbl_name,
                snapshot_date=l_date,
                snapshot_id=l_id,
                target_ncts=target_ncts,
                row_starts_with_nct=starts_nct,
            )
            # Strip underscore-prefixed keys into clean BigQuery columns
            clean_rows = []
            for r in rows:
                cr = {k: v for k, v in r.items() if not k.startswith("_") and k != ""}
                cr["snapshot_date"] = l_date
                cr["snapshot_id"] = l_id
                cr["raw_line_sha256"] = r["_raw_line_sha256"]
                clean_rows.append(cr)
            _write_jsonl_gz(aux_gz, clean_rows)
            await asyncio.to_thread(_upload_file_to_gcs, bucket, aux_gz, gcs_aux_key)
            st["gcs_uri"] = f"gs://{GCS_BUCKET_NAME}/{gcs_aux_key}"
            aux_meta_path.write_text(json.dumps(st, indent=2), encoding="utf-8")
            aux_summary[stem] = st
            print(f"[aact-stream] Latest {tbl_name} ({l_date}): {len(clean_rows)} rows -> gs://{GCS_BUCKET_NAME}/{gcs_aux_key}", flush=True)

    summary = {
        "snapshot_count": len(snapshots),
        "earliest_snapshot_date": snapshots[0]["snapshot_date"],
        "latest_snapshot_date": snapshots[-1]["snapshot_date"],
        "total_design_outcomes_compressed_bytes_streamed": sum(s["compressed_bytes"] for s in monthly_stats),
        "total_design_outcomes_rows_staged": sum(s.get("normalized_rows_written", s.get("matched_rows", 0)) for s in monthly_stats),
        "latest_auxiliary_tables": aux_summary,
    }
    (local_ckpt_dir / "aact_2017_2026_stream_manifest.json").write_text(
        json.dumps(summary, indent=2),
        encoding="utf-8",
    )
    return summary
