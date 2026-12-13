r"""Unified Cloudflare Pages Zero-Server Static Deployment Bundler (`pipeline/build_pages_dist.py`).

Assembles a single deterministic static deployment directory (`trialglass/pages_dist/`) combining:
1. Content-Hashed Zero-Server Offline-First PWA Shell (`index.html`, `privacy.html`, `sw.js`, `manifest.webmanifest`,
   `assets/runtime-config.<build_epoch>.js`, `assets/app.<hash8>.js`, `assets/pdf.min.<hash8>.mjs`,
   `assets/pdf.worker.<hash8>.mjs`) — eliminating stale browser/CDN bundle & Service Worker cache pinning (`B10`).
2. Packaged Cross-Browser Manifest V3 WebExtension (`downloads/trialglass-mv3-*.zip`).
3. All `8,192` 12-bit SHA-256 prefix-bucketed `k`-anonymous shards (`pub_shard/{000..fff}.json.br` +
   `reg_shard/{000..fff}.json.br`) + `catalog_summary.json.br`.
4. Production Cloudflare Pages `_headers` enforcing:
   - Two-Phase W3C CSP Phase 1 on HTML documents (`default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; ... connect-src 'self' blob:;`
     — NEVER static boot-time `connect-src 'none'` on HTML documents, per `AGENTS.md` §2.3),
   - Dedicated Web Worker HTTP `Content-Security-Policy` (`connect-src 'none'`) directly on `/assets/pdf.worker.<hash8>.mjs` (`B11`),
   - `Cache-Control: no-cache, must-revalidate` on HTML documents, `/sw.js`, and `/catalog_summary.json.br` paired with
     `Cache-Control: public, max-age=31536000, immutable` on content-hashed `/assets/*` (`B10`),
   - Zero-referrer / zero-sensor headers (`Referrer-Policy: no-referrer`),
   - Cross-origin `Access-Control-Allow-Origin: *` + `Content-Encoding: br` on `.json.br` shards.

Hard Build-Time Verification Gates:
- `T5`: Zero banned accusatory strings across all static HTML/JS/JSON/headers assets.
- `T6`: `total_files <= 8,250` (`< 20,000` Cloudflare Pages Free Tier hard cap) and `max_file_bytes < 25 MiB`.
- Zero source/server leakage: `0` `.py`, `.ts`, `.tsx`, or test files emitted into `pages_dist/`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any, Dict

import brotli

from .consort_5element_differ import lint_defamation_banlist
from .run_pipeline import ensure_shards_compiled
from .shard_compiler import MAX_CF_PAGES_EMITTED_FILES, MAX_CF_PAGES_FILE_BYTES

FORBIDDEN_DIST_SUFFIXES = {".py", ".pyc", ".ts", ".tsx", ".map"}
EXPECTED_PDFJS_MIN_SHA256 = "522ad2c83bc8a0010e7f0cc60d0892b77c8d2bf2c9702dc12288311d94270f42"
EXPECTED_PDFJS_WORKER_SHA256 = "b4c8353ded0d88d2e2009574a29eb4e0c3ff7e942ecdf51ef5f71566a9667f31"


def _sha256_hex(data: bytes, length: int = 8) -> str:
    return hashlib.sha256(data).hexdigest()[:length]


def _render_cloudflare_pages_headers(worker_hashed_rel: str) -> str:
    """Render Cloudflare Pages `_headers` with Phase-1 HTML CSP on `/*` (`AGENTS.md` §2.3) and Worker-scoped CSP (`B11`),
    avoiding duplicate `Content-Type` / `Cache-Control` lines across overlapping wildcards.
    """
    return f"""/*
  X-Content-Type-Options: nosniff
  Referrer-Policy: no-referrer
  Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=(), usb=()
  X-Frame-Options: DENY
  Content-Security-Policy: default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; worker-src 'self' blob:; connect-src 'self' blob:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none';

/
  Cache-Control: no-cache, must-revalidate

/index.html
  Cache-Control: no-cache, must-revalidate

/404.html
  Cache-Control: no-cache, must-revalidate

/privacy
  Cache-Control: no-cache, must-revalidate
  ! Content-Security-Policy
  Content-Security-Policy: default-src 'self'; script-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none';

/privacy.html
  Cache-Control: no-cache, must-revalidate
  ! Content-Security-Policy
  Content-Security-Policy: default-src 'self'; script-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none';

/manifest.webmanifest
  Content-Type: application/manifest+json; charset=utf-8
  Cache-Control: no-cache, must-revalidate

/sw.js
  Content-Type: application/javascript; charset=utf-8
  Cache-Control: no-cache, must-revalidate

/{worker_hashed_rel}
  ! Content-Security-Policy
  Content-Security-Policy: default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'none'; worker-src 'none'; object-src 'none';

/assets/*.mjs
  Content-Type: application/javascript; charset=utf-8
  Cache-Control: public, max-age=31536000, immutable

/assets/*.js
  Content-Type: application/javascript; charset=utf-8
  Cache-Control: public, max-age=31536000, immutable

/pub_shard/*.json.br
  Content-Type: application/json; charset=utf-8
  Content-Encoding: br
  Access-Control-Allow-Origin: *
  Cache-Control: public, max-age=3600, must-revalidate

/reg_shard/*.json.br
  Content-Type: application/json; charset=utf-8
  Content-Encoding: br
  Access-Control-Allow-Origin: *
  Cache-Control: public, max-age=3600, must-revalidate

/catalog_summary.json.br
  Content-Type: application/json; charset=utf-8
  Content-Encoding: br
  Access-Control-Allow-Origin: *
  Cache-Control: no-cache, must-revalidate

/badge_index.json.br
  Content-Type: application/json; charset=utf-8
  Content-Encoding: br
  Access-Control-Allow-Origin: *
  Cache-Control: public, max-age=3600, must-revalidate

/downloads/*.zip
  Content-Type: application/zip
  Cache-Control: public, max-age=3600, must-revalidate
"""


def _assert_html_routes_preserve_two_phase_csp(headers_txt: str) -> None:
    """Enforce `AGENTS.md` §2.3: HTML document routes (`/`, `/index.html`) must NEVER carry boot-time `connect-src 'none'`."""
    blocks = re.split(r"\n(?=/|\*)", headers_txt.strip())
    for blk in blocks:
        lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
        if not lines:
            continue
        route = lines[0]
        body = "\n".join(lines[1:])
        if route in ("/", "/index.html", "/*"):
            if "connect-src 'none'" in body:
                raise AssertionError(
                    f"AGENTS.md §2.3 violation: route {route} in _headers must NEVER set boot-time connect-src 'none'"
                )


def build_cloudflare_pages_dist(
    trialglass_root: Path | None = None,
    out_dir: Path | None = None,
) -> Dict[str, Any]:
    """Assemble and verify the unified Cloudflare Pages static deployment bundle (`trialglass/pages_dist/`)."""
    root = trialglass_root or Path(__file__).resolve().parents[1]
    dist_dir = out_dir or (root / "pages_dist")
    web_dir = root / "web"
    shards_dir = root / "public_shards"

    ext_candidates = sorted((root / "extension").glob("trialglass-mv3-v*.zip"))
    if not ext_candidates:
        from trialglass.extension.package_extension import package_mv3_release_zip

        ext_zip = package_mv3_release_zip()
    else:
        ext_zip = ext_candidates[-1]

    ensure_shards_compiled(root)

    cat_src = shards_dir / "catalog_summary.json.br"
    if not cat_src.is_file():
        raise FileNotFoundError(f"Missing {cat_src}")

    for required_src in (
        web_dir / "index.html",
        web_dir / "privacy.html",
        web_dir / "sw.js",
        web_dir / "manifest.webmanifest",
        web_dir / "assets" / "app.bundle.js",
        web_dir / "assets" / "pdf.min.mjs",
        web_dir / "assets" / "pdf.worker.min.mjs",
    ):
        if not required_src.is_file():
            raise FileNotFoundError(f"Missing required PWA static asset: {required_src}")

    if dist_dir.exists():
        shutil.rmtree(dist_dir)
    dist_dir.mkdir(parents=True, exist_ok=True)
    (dist_dir / "assets").mkdir(parents=True, exist_ok=True)

    # 1. Compute deterministic content hashes for JS/MJS bundles, verify pinned PDF.js SHA-256, and read dataset_epoch
    app_bytes = (web_dir / "assets" / "app.bundle.js").read_bytes()
    pdf_bytes = (web_dir / "assets" / "pdf.min.mjs").read_bytes()
    worker_bytes = (web_dir / "assets" / "pdf.worker.min.mjs").read_bytes()
    cat_bytes = cat_src.read_bytes()

    actual_pdf_sha = hashlib.sha256(pdf_bytes).hexdigest()
    actual_worker_sha = hashlib.sha256(worker_bytes).hexdigest()
    if actual_pdf_sha != EXPECTED_PDFJS_MIN_SHA256:
        raise AssertionError(
            f"pdf.min.mjs SHA-256 drift ({actual_pdf_sha} != {EXPECTED_PDFJS_MIN_SHA256}); ensure LF binary checkout"
        )
    if actual_worker_sha != EXPECTED_PDFJS_WORKER_SHA256:
        raise AssertionError(
            f"pdf.worker.min.mjs SHA-256 drift ({actual_worker_sha} != {EXPECTED_PDFJS_WORKER_SHA256}); ensure LF binary checkout"
        )

    app_hash = _sha256_hex(app_bytes, 8)
    pdf_hash = actual_pdf_sha[:8]
    worker_hash = actual_worker_sha[:8]
    cat_json = json.loads(brotli.decompress(cat_bytes).decode("utf-8"))
    dataset_epoch = str(cat_json.get("dataset_epoch") or _sha256_hex(cat_bytes, 12))
    build_epoch = _sha256_hex(
        f"{app_hash}:{pdf_hash}:{worker_hash}:{dataset_epoch}".encode("utf-8"),
        12,
    )

    app_hashed_rel = f"assets/app.{app_hash}.js"
    pdf_hashed_rel = f"assets/pdf.min.{pdf_hash}.mjs"
    worker_hashed_rel = f"assets/pdf.worker.{worker_hash}.mjs"
    config_hashed_rel = f"assets/runtime-config.{build_epoch}.js"

    lint_defamation_banlist(app_bytes.decode("utf-8"), context_label=f"pages_dist/{app_hashed_rel}")

    (dist_dir / app_hashed_rel).write_bytes(app_bytes)
    (dist_dir / pdf_hashed_rel).write_bytes(pdf_bytes)
    (dist_dir / worker_hashed_rel).write_bytes(worker_bytes)

    runtime_config_js = (
        f'globalThis.__TRIALGLASS_PDF_MODULE_URL__ = "/{pdf_hashed_rel}";\n'
        f'globalThis.__TRIALGLASS_PDF_WORKER_URL__ = "/{worker_hashed_rel}";\n'
        f'globalThis.__TRIALGLASS_DATASET_EPOCH__ = "{dataset_epoch}";\n'
        f'globalThis.__TRIALGLASS_BUILD_EPOCH__ = "{build_epoch}";\n'
    )
    lint_defamation_banlist(runtime_config_js, context_label=f"pages_dist/{config_hashed_rel}")
    (dist_dir / config_hashed_rel).write_text(runtime_config_js, encoding="utf-8")

    # 2. Rewrite index.html & sw.js to point strictly to content-hashed bundles & build-stamped CACHE_NAME
    raw_index_html = (web_dir / "index.html").read_text(encoding="utf-8")
    target_script_tag = '<script type="module" src="/assets/app.bundle.js"></script>'
    if target_script_tag not in raw_index_html:
        raise AssertionError(f"Expected {target_script_tag!r} in web/index.html")
    rewritten_index_html = raw_index_html.replace(
        target_script_tag,
        (
            f'<script src="/{config_hashed_rel}"></script>\n'
            f'    <script type="module" src="/{app_hashed_rel}"></script>'
        ),
    )
    lint_defamation_banlist(rewritten_index_html, context_label="pages_dist/index.html")
    (dist_dir / "index.html").write_text(rewritten_index_html, encoding="utf-8")

    privacy_html = (web_dir / "privacy.html").read_text(encoding="utf-8")
    lint_defamation_banlist(privacy_html, context_label="pages_dist/privacy.html")
    (dist_dir / "privacy.html").write_text(privacy_html, encoding="utf-8")

    not_found_html = (
        "<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\"/>"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"/>"
        "<title>404 Not Found — TrialGlass</title>"
        "<style>body{font-family:system-ui,sans-serif;background:#0b1220;color:#f8fafc;padding:48px;}"
        "a{color:#60a5fa;}</style></head><body>"
        "<h1>404 — Page Not Found</h1>"
        "<p>Return to the <a href=\"/\">TrialGlass Clinical-Trial Observatory</a>.</p></body></html>\n"
    )
    lint_defamation_banlist(not_found_html, context_label="pages_dist/404.html")
    (dist_dir / "404.html").write_text(not_found_html, encoding="utf-8")

    manifest_txt = (web_dir / "manifest.webmanifest").read_text(encoding="utf-8")
    lint_defamation_banlist(manifest_txt, context_label="pages_dist/manifest.webmanifest")
    (dist_dir / "manifest.webmanifest").write_text(manifest_txt, encoding="utf-8")

    raw_sw_js = (web_dir / "sw.js").read_text(encoding="utf-8")
    rewritten_sw_js = (
        raw_sw_js.replace(
            'const CACHE_NAME = "trialglass-airgap-dev";',
            f'const CACHE_NAME = "trialglass-airgap-{build_epoch}";',
        )
        .replace(
            '"/assets/app.bundle.js",',
            f'"/{config_hashed_rel}",\n  "/{app_hashed_rel}",',
        )
        .replace('"/assets/pdf.min.mjs",', f'"/{pdf_hashed_rel}",')
        .replace('"/assets/pdf.worker.min.mjs",', f'"/{worker_hashed_rel}",')
    )
    if f"trialglass-airgap-{build_epoch}" not in rewritten_sw_js or app_hashed_rel not in rewritten_sw_js:
        raise AssertionError("Failed to inject build-stamped CACHE_NAME and hashed assets into pages_dist/sw.js")
    lint_defamation_banlist(rewritten_sw_js, context_label="pages_dist/sw.js")
    (dist_dir / "sw.js").write_text(rewritten_sw_js, encoding="utf-8")

    # 3. Copy packaged Chrome + Firefox MV3 WebExtension archive
    downloads_dir = dist_dir / "downloads"
    downloads_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ext_zip, downloads_dir / ext_zip.name)

    # 4. Copy all 8,192 `.json.br` k-anonymous prefix buckets + catalog_summary.json.br + badge_index.json.br
    for subdir in ("pub_shard", "reg_shard"):
        src_sub = shards_dir / subdir
        dst_sub = dist_dir / subdir
        shutil.copytree(src_sub, dst_sub)
    shutil.copy2(cat_src, dist_dir / "catalog_summary.json.br")
    badge_idx_src = shards_dir / "badge_index.json.br"
    if badge_idx_src.is_file():
        shutil.copy2(badge_idx_src, dist_dir / "badge_index.json.br")

    # 5. Write Two-Phase-CSP, Worker-CSP & Cache-Control `_headers`
    headers_txt = _render_cloudflare_pages_headers(worker_hashed_rel=worker_hashed_rel)
    _assert_html_routes_preserve_two_phase_csp(headers_txt)
    lint_defamation_banlist(headers_txt, context_label="pages_dist/_headers")
    (dist_dir / "_headers").write_text(headers_txt, encoding="utf-8")

    # 6. Audit every emitted file in `pages_dist/` against Cloudflare Pages Free Tier caps & zero-source-leak rules
    all_files = [p for p in dist_dir.rglob("*") if p.is_file()]
    pub_count = len(list((dist_dir / "pub_shard").glob("*.json.br")))
    reg_count = len(list((dist_dir / "reg_shard").glob("*.json.br")))

    if pub_count != 4096 or reg_count != 4096:
        raise AssertionError(f"Expected 4,096 pub_shard + 4,096 reg_shard files, got {pub_count} + {reg_count}")

    total_files = len(all_files)
    if total_files > MAX_CF_PAGES_EMITTED_FILES:
        raise AssertionError(
            f"T6 violation: pages_dist total_files={total_files} exceeds {MAX_CF_PAGES_EMITTED_FILES} (<20,000 CF Pages cap)"
        )

    total_bytes = 0
    max_file_bytes = 0
    max_file_rel = ""
    for f in all_files:
        if f.suffix.lower() in FORBIDDEN_DIST_SUFFIXES:
            raise AssertionError(f"Source/script file leaked into static pages_dist: {f}")
        sz = f.stat().st_size
        total_bytes += sz
        if sz > max_file_bytes:
            max_file_bytes = sz
            max_file_rel = f.relative_to(dist_dir).as_posix()

    if max_file_bytes >= MAX_CF_PAGES_FILE_BYTES:
        raise AssertionError(
            f"T6 violation: {max_file_rel} ({max_file_bytes} B) exceeds Cloudflare Pages 25 MiB per-file limit"
        )

    return {
        "dist_dir": str(dist_dir),
        "total_files": total_files,
        "pub_shard_files": pub_count,
        "reg_shard_files": reg_count,
        "total_bytes": total_bytes,
        "total_megabytes": round(total_bytes / (1024 * 1024), 2),
        "max_file_bytes": max_file_bytes,
        "max_file_relpath": max_file_rel,
        "build_epoch": build_epoch,
        "dataset_epoch": dataset_epoch,
        "hashed_assets": {
            "runtime_config": config_hashed_rel,
            "app_bundle": app_hashed_rel,
            "pdf_module": pdf_hashed_rel,
            "pdf_worker": worker_hashed_rel,
        },
        "cloudflare_pages_file_cap": 20000,
        "cloudflare_pages_max_file_cap_bytes": MAX_CF_PAGES_FILE_BYTES,
        "wrangler_deploy_command": f'npx wrangler pages deploy "{dist_dir.as_posix()}" --project-name=trialglass',
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build unified Cloudflare Pages static deployment directory")
    parser.add_argument("--out-dir", type=Path, default=None, help="Custom output directory (defaults to trialglass/pages_dist)")
    args = parser.parse_args()
    summary = build_cloudflare_pages_dist(out_dir=args.out_dir)
    print(json.dumps(summary, indent=2))
