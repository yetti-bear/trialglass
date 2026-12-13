"""Zero-server static HTTP file host for local PWA preview & Playwright verification.

Mounts strictly static files (mirroring Cloudflare Pages static deployment + `_headers`):
- `/` -> `trialglass/web/` (`index.html`, `sw.js`, `manifest.webmanifest`, `assets/*`)
- `/pub_shard/{000..fff}.json.br` -> `trialglass/public_shards/pub_shard/{000..fff}.json.br`
- `/reg_shard/{000..fff}.json.br` -> `trialglass/public_shards/reg_shard/{000..fff}.json.br`
- `/catalog_summary.json.br` -> `trialglass/public_shards/catalog_summary.json.br`

Zero dynamic API routes, zero user accounts, zero query logging, zero databases.
"""

from __future__ import annotations

import argparse
import fnmatch
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import List, Tuple
from urllib.parse import unquote

import brotli

from trialglass.pipeline.run_pipeline import ensure_shards_compiled

TRIALGLASS_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = TRIALGLASS_ROOT / "web"
SHARDS_DIR = TRIALGLASS_ROOT / "public_shards"


def parse_cloudflare_headers_file(headers_path: Path) -> List[Tuple[str, List[Tuple[str, str]]]]:
    """Parse Cloudflare Pages `_headers` rules so local Playwright tests exercise real production header rules."""
    rules: List[Tuple[str, List[Tuple[str, str]]]] = []
    if not headers_path.is_file():
        return rules
    current_pat: str | None = None
    current_hdrs: List[Tuple[str, str]] = []
    for raw_ln in headers_path.read_text(encoding="utf-8").splitlines():
        if not raw_ln.strip() or raw_ln.lstrip().startswith("#"):
            continue
        if not raw_ln.startswith((" ", "\t")):
            if current_pat is not None:
                rules.append((current_pat, current_hdrs))
            current_pat = raw_ln.strip()
            current_hdrs = []
        elif current_pat is not None and raw_ln.strip().startswith("!"):
            det_name = raw_ln.strip()[1:].strip()
            if det_name:
                current_hdrs.append((f"!{det_name}", ""))
        elif current_pat is not None and ":" in raw_ln:
            k, v = raw_ln.split(":", 1)
            current_hdrs.append((k.strip(), v.strip()))
    if current_pat is not None:
        rules.append((current_pat, current_hdrs))
    return rules


def match_cloudflare_headers(
    req_path: str,
    rules: List[Tuple[str, List[Tuple[str, str]]]],
) -> List[Tuple[str, str]]:
    out: List[Tuple[str, str]] = []
    for pat, hdrs in rules:
        if pat == "/*" or req_path == pat or fnmatch.fnmatch(req_path, pat):
            for hk, hv in hdrs:
                if hk.startswith("!"):
                    target_low = hk[1:].lower()
                    out = [(ek, ev) for ek, ev in out if ek.lower() != target_low]
                else:
                    out.append((hk, hv))
    return out


class StaticShardRequestHandler(SimpleHTTPRequestHandler):
    dist_root: Path | None = None
    parsed_rules: List[Tuple[str, List[Tuple[str, str]]]] = []

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        # Subpoena-empty zero-query logging by default
        return

    def _resolve_static_file(self, raw_path: str) -> tuple[str, Path | None]:
        clean_path = unquote(raw_path.split("?", 1)[0].split("#", 1)[0]) or "/"
        if self.dist_root is not None:
            root = self.dist_root.resolve()
            if clean_path in ("", "/"):
                return "/", root / "index.html"
            if clean_path == "/privacy":
                return "/privacy", root / "privacy.html"
            rel = clean_path.lstrip("/")
            candidate = (root / rel).resolve()
            if root in candidate.parents and candidate.is_file():
                return clean_path, candidate
            return clean_path, None

        if clean_path in ("", "/"):
            return "/", WEB_DIR / "index.html"
        if clean_path == "/privacy":
            return "/privacy", WEB_DIR / "privacy.html"
        rel = clean_path.lstrip("/")
        if rel.startswith(("pub_shard/", "reg_shard/")) or rel in ("catalog_summary.json.br", "badge_index.json.br"):
            candidate = (SHARDS_DIR / rel).resolve()
            if SHARDS_DIR.resolve() in candidate.parents or candidate in (
                (SHARDS_DIR / "catalog_summary.json.br").resolve(),
                (SHARDS_DIR / "badge_index.json.br").resolve(),
            ):
                return clean_path, (candidate if candidate.is_file() else None)
            return clean_path, None
        candidate = (WEB_DIR / rel).resolve()
        if WEB_DIR.resolve() in candidate.parents and candidate.is_file():
            return clean_path, candidate
        return clean_path, None

    def do_GET(self) -> None:  # noqa: N802
        clean_path, target = self._resolve_static_file(self.path)
        if target is None:
            if self.dist_root is not None and (self.dist_root / "404.html").is_file():
                data404 = (self.dist_root / "404.html").read_bytes()
                self.send_response(404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                for hk, hv in match_cloudflare_headers(clean_path, self.parsed_rules):
                    if hk.lower() not in ("content-type", "content-encoding", "content-length"):
                        self.send_header(hk, hv)
                self.send_header("Content-Length", str(len(data404)))
                self.end_headers()
                self.wfile.write(data404)
                return
            self.send_error(404, "Static asset not found")
            return

        data = target.read_bytes()
        name = target.name.lower()
        rule_hdrs = match_cloudflare_headers(clean_path, self.parsed_rules) if self.parsed_rules else []

        if name.endswith(".json.br"):
            accept_enc = (self.headers.get("Accept-Encoding") or "").lower()
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            cache_hdr = next((hv for hk, hv in rule_hdrs if hk.lower() == "cache-control"), "public, max-age=3600, must-revalidate")
            self.send_header("Cache-Control", cache_hdr)
            if "br" in accept_enc:
                self.send_header("Content-Encoding", "br")
                payload = data
            else:
                payload = brotli.decompress(data)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return

        if name.endswith((".js", ".mjs")):
            ctype = "application/javascript; charset=utf-8"
        elif name.endswith(".html"):
            ctype = "text/html; charset=utf-8"
        elif name.endswith(".css"):
            ctype = "text/css; charset=utf-8"
        elif name.endswith(".webmanifest"):
            ctype = "application/manifest+json; charset=utf-8"
        elif name.endswith(".json"):
            ctype = "application/json; charset=utf-8"
        elif name.endswith(".wasm"):
            ctype = "application/wasm"
        else:
            ctype = "application/octet-stream"

        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Access-Control-Allow-Origin", "*")
        if rule_hdrs:
            for hk, hv in rule_hdrs:
                if hk.lower() not in ("content-type", "content-encoding", "content-length", "access-control-allow-origin"):
                    self.send_header(hk, hv)
        elif name.startswith("pdf.worker") and name.endswith(".mjs"):
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'none'; worker-src 'none'; object-src 'none';",
            )
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def start_server(host: str = "127.0.0.1", port: int = 8765, dist_dir: Path | None = None) -> ThreadingHTTPServer:
    if dist_dir is None:
        ensure_shards_compiled(TRIALGLASS_ROOT)
    handler_cls = type(
        "BoundStaticShardRequestHandler",
        (StaticShardRequestHandler,),
        {
            "dist_root": dist_dir,
            "parsed_rules": parse_cloudflare_headers_file(dist_dir / "_headers") if dist_dir else [],
        },
    )
    httpd = ThreadingHTTPServer((host, port), handler_cls)
    return httpd


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    srv = start_server(args.host, args.port)
    print(f"TrialGlass static shard host listening on http://{args.host}:{args.port}")
    srv.serve_forever()
