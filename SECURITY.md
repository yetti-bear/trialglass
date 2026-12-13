# Security & Subpoena-Empty Privacy Architecture (`v2.0.0`)

## Architectural Security Invariants

`TrialGlass™` (`v2.0.0`) enforces four hard client-side privacy and integrity guarantees verified on every CI run (`pytest -v`):

1. **Zero Backend PII & Epoch-Bound 12-Bit SHA-256 Prefix Static Shards (`T6` / `B10`):**
   - `TrialGlass` operates zero user accounts, zero cookies, zero Web Analytics beacons (`cloudflareinsights` disabled), and zero backend query servers or databases.
   - Web lookups hash identifiers locally (`sha256(normalized_key)[0:3]`) using browser-only `#q=...` URL hash fragments and fetch `4,096`-byte-padded static Brotli buckets (`/pub_shard/{000..fff}.json.br?e=<dataset_epoch>`), cryptographically bound to the full release content digest (`dataset_epoch`).
2. **Two-Phase W3C Content-Security-Policy + Dedicated Worker CSP Air-Gap (`T7` / `B11`):**
   - **Phase 1 (Boot & Hydration):** Hydrates same-origin `PDF.js` Web Workers (served under dedicated HTTP `Content-Security-Policy: default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'none'; worker-src 'none'; object-src 'none';`) and prefetches any `/reg_shard/{3_hex}.json.br` bucket strictly in volatile RAM (`0` `IndexedDB` or `CacheStorage` persistence).
   - **Phase 2 (Runtime Seal):** Injects `<meta http-equiv="Content-Security-Policy" content="connect-src 'none'; worker-src 'none'; form-action 'none';">` into `<head>` *strictly before* `PDF.js` parses manuscript pages, blocking post-seal network egress.
3. **Zero-Referer MV3 Background Compact Badge Index (`C2` / `M3`):**
   - The Chrome (`v121+`) & Firefox (`v140+`) Manifest V3 background worker downloads a single static compact index (`/badge_index.json.br`) with `referrerPolicy: "no-referrer"` into `chrome.storage.local` (24h TTL, keyed by `dataset_epoch`) and renders badges inside `attachShadow({ mode: "closed" })` sibling hosts (`0` content-script `fetch()` calls and `0` host-page `Origin`/`Referer` headers).
4. **100% Byte-Exact Substring Quote Gate (`T1`) & Deterministic Integer SAE Accounting (`B3` / `B4`):**
   - Every displayed registry and literature quote (`>= 25` chars) must match the SHA-256-anchored source text byte-for-byte, and `100%` of Serious Adverse Event and mortality counts use deterministic Python/TypeScript integer arithmetic (`0%` LLM math).

## Reporting a Vulnerability

If you discover a security or privacy issue (such as a Content-Security-Policy bypass, cross-site scripting vector, or unintended network request during Peer-Review PDF mode), please report it privately via `jordan@yettibear.com` (or **[GitHub Private Vulnerability Reporting](https://github.com/yetti-bear/trialglass/security/advisories/new)** once public repository advisories are enabled). We aim to acknowledge reports within 48 hours.
