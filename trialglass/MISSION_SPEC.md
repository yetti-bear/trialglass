# `TrialGlass` — Self-Contained Mission & Engineering Build Specification

**Domain:** Open-Science & Medical Evidence Forensics  
**Package Namespace:** `trialglass/` (`https://github.com/yetti-bear/trialglass`)  
**Live Production Observatory:** [`https://trialglass.org`](https://trialglass.org)  
**Target Operating Cost @ 100,000 Active Monthly Users:** **`$0.00 – $0.02 / month`** (Static `8,192`-file prefix-bucketed shards on Cloudflare Pages / Cloudflare R2 + 100% client-side WebGPU/WASM peer-review checking)

---

## 1. Mission Mandate & Quantified Empirical Problem

Clinical medicine, FDA/EMA formularies, and informed patient consent assume published randomized controlled trials (RCTs) faithfully report pre-registered endpoints and harms. Primary meta-epidemiological audits prove systemic distortion:
- **87% Undeclared Outcome-Switching:** Oxford's prospective **COMPare Project** (Goldacre et al., *Trials*, 2019; 20:124, `DOI: 10.1186/s13063-019-3173-2`) audited 67 consecutive RCTs across *NEJM, The Lancet, JAMA, BMJ,* and *Annals of Internal Medicine*: **58 of 67 (87%)** silently altered, dropped, or added post-hoc outcomes compared to pre-specified protocols.
- **89% Missing or Discordant Serious Adverse Events (SAEs):** Tang, Ravaud, Riveros et al. (*BMC Medicine*, 2015; 13:189) audited 300 Phase III/IV trials with posted `ClinicalTrials.gov` SAEs (deaths, life-threatening hospitalizations, permanent disabilities): **only 11% (33/300)** had a linked PubMed paper accurately matching SAE counts and types (**89%** were unpublished, omitted SAEs completely, or published discordant harms).
- **The Unbuilt Technical Gap:** Existing trackers (`FDAAA TrialsTracker`) check only a **binary 12-month upload deadline** (marking a trial 100% compliant even if the paper hides 50 registry SAEs and swaps the primary endpoint), while manual COMPare audits froze in 2016 because auditing ~250,000 linked trial-paper pairs manually requires **>350,000 physician-hours**. `TrialGlass` uses heavy offline batch compute to pre-diff the global corpus once into `8,192` `k`-anonymous static shards, serving patients at 2:15 AM, clinicians on PubMed/Wikipedia, and confidential journal peer reviewers at `$0.00/mo`.

---

## 2. Pass-2 Verified System Architecture & Directory Layout

```text
trialglass/
├── MISSION_SPEC.md                 # This build specification
├── pipeline/                       # Offline Python heavy-compute batch ingestion & diff engine
│   ├── ingest_aact_history.py      # Reconstructs v_baseline (enrollment) vs v_final from CTTI AACT snapshots
│   ├── ingest_literature.py        # Links NCT <-> PMID/PMCID via NCBI E-Utilities & Europe PMC JATS XML
│   ├── sae_integer_auditor.py      # 100% deterministic integer parser for adverseEventsModule vs JATS tables
│   ├── consort_5element_differ.py  # Structured LLM Zarin/CONSORT 5-element decomposition + byte-exact quote gate
│   ├── shard_compiler.py           # Packs mandatory 8,192 12-bit SHA-256 prefix-bucketed .json.br static shards
│   └── tests/                      # Automated tests + Oxford COMPare ground-truth validation suite
├── web/                            # Zero-server PWA (2-AM 6th-Grade Patient View + Local Peer-Review Tab)
│   ├── src/
│   │   ├── lib/shard_client.ts     # k-anonymous SHA-256[0:3] prefix shard fetcher & local IndexedDB cache
│   │   ├── lib/pdf_slicer.ts       # Deterministic PDF.js section slicer (Abstract/Methods-Outcomes/Safety ~1.5k tok)
│   │   ├── lib/peer_review_gpu.ts  # Client-side Qwen2.5-1.5B/3B-q4f16_1 WebGPU (<1.8 GB VRAM) + WASM fallback
│   │   ├── lib/csp_airgap.ts       # Two-phase W3C CSP post-hydration dynamic <meta> connect-src 'none' lock
│   │   ├── components/PatientView.tsx        # 6th-grade Traffic-Light cards + 1-Page Doctor Question Sheet PDF
│   │   └── components/PeerReviewDropzone.tsx # Zero-upload manuscript audit against k-anonymous /reg_shard/
│   └── tests/                      # Playwright offline/CSP/zero-egress & k-anonymity network assertions
├── extension/                      # Manifest V3 Chrome/Firefox WebExtension (<15 ms inline badge injector)
│   ├── manifest.json               # Covers PubMed, PMC, Google Scholar, NEJM/Lancet/JAMA/BMJ, medRxiv, Wikipedia
│   └── content_badge.ts            # Extracts PMID/DOI/NCT from DOM -> fetches /pub_shard/{3_hex}.json.br
└── public_shards/                  # Generated static output (<20,000 Cloudflare Pages Free Tier file cap)
    ├── pub_shard/                  # 4,096 files: 000.json.br .. fff.json.br (k ≈ 60 PMID/DOI cards each)
    └── reg_shard/                  # 4,096 files: 000.json.br .. fff.json.br (k ≈ 120 NCT AACT histories each)
```

### Core Data & Protocol Invariants (Mandatory)
1. **Longitudinal Protocol History (`v_baseline` $\rightarrow$ `v_final`):** `ClinicalTrials.gov API v2` returns current study state; historical mid-trial endpoint switches MUST be reconstructed by diffing **CTTI `AACT` historical snapshots** (`design_outcomes` at `study_first_submitted_date` / enrollment start vs. `primary_completion_date` and publication date).
2. **Zarin / CONSORT 5-Element Outcome Schema + Hard Byte-Exact Substring Gate:**
   - Every outcome is decomposed into: `(1) Domain`, `(2) Specific Measurement`, `(3) Specific Metric (e.g., change from baseline vs final value)`, `(4) Method of Aggregation (e.g., mean vs % responders)`, `(5) Time-Point`.
   - Every extracted field MUST include `verbatim_quote` and `source_doc_hash`. A deterministic byte-exact check (`assert quote in raw_source_text`) runs *after* LLM extraction; any mismatch is **hard-rejected (`0%` hallucinated quotes permitted)**.
3. **Deterministic Integer SAE Accounting:** `resultsSection.adverseEventsModule` (`seriousEvents`, `deaths`, per-arm `numAffected` / `numAtRisk`, MedDRA organ classes) is parsed strictly in deterministic Python integer logic—never via generative LLM arithmetic.
4. **Mandatory `8,192`-File 12-Bit Prefix Sharding (`<20,000` Cloudflare Pages Hard Limit + Default `k`-Anonymity):**
   - Lookup key `id` (normalized `PMID:12345678`, `DOI:10.xxxx/...`, or `NCT01234567`) maps to `prefix = sha256(utf8(id)).hexdigest()[0:3]`.
   - Client fetches `/pub_shard/${prefix}.json.br` (`~180 KB`, `k ≈ 60` papers) or `/reg_shard/${prefix}.json.br` (`~220 KB`, `k ≈ 120` trial histories) and filters locally in RAM—guaranteeing Cloudflare Pages Free Tier compliance (`8,192 < 20,000` max files; `<25 MiB`/file) and ensuring no CDN log or ISP ever sees which single disease trial a patient or confidential peer reviewer queried.
5. **Zero-Leak Local Peer-Review Tab:**
   - When an unpaid reviewer drops an unpublished confidential manuscript PDF, `PDF.js` runs inside a local Web Worker, deterministically slicing `NCT\d{8}` + *Abstract*, *Methods (Outcomes/Endpoints)*, and *Results/Safety Tables* (`~1,200–1,800 tokens` max so 4–8 GB laptops never OOM).
   - Fetches `/reg_shard/${sha256(nctId)[0:3]}.json.br` *before* sealing network egress via dynamic `<meta http-equiv="Content-Security-Policy" content="connect-src 'none'">`, then runs local WebGPU (`Qwen2.5-1.5B/3B-Instruct-q4f16_1`, `<1.8 GB` VRAM, ~5–8s, WASM SIMD fallback) to diff manuscript endpoints against `v_baseline` + `v_final`. Zero manuscript bytes and zero single-`NCT` identifiers ever hit the network.
6. **Legal, Non-SaMD & Fair-Report Armor:**
   - Complies with `21st Century Cures Act § 3060(a)` (`21 U.S.C. § 360j(o)`) non-device medical literature comparison (`"Public Federal Registry Comparison — Discuss all treatment decisions with a licensed clinician"`).
   - **Hard-block accusatory strings** (`fraud`, `falsified`, `dishonest`, `lied`, `fabricated`) via a build-time linter on all generated JSON cards and UI templates; display strictly verbatim side-by-side federal registry vs. publication quotes + 1-click **"Submit Verified SAP / Protocol Amendment Link"** (GitHub Issue PR template).

---

## 3. Verified Live Public APIs & Open Bulk Datasets Available Today

| Source | Endpoint / Bulk URL | Auth / CORS / License | Exact Role in `TrialGlass` |
| :--- | :--- | :--- | :--- |
| **ClinicalTrials.gov REST API v2** | `https://clinicaltrials.gov/api/v2/studies/{nctId}` | Keyless, `ACAO: *` CORS, U.S. Public Domain | Current study protocol metadata & structured `resultsSection.adverseEventsModule` integer tables. |
| **CTTI AACT Historical Archives** | `https://aact.ctti-clinicaltrials.org/snapshots` *(+ nightly PG dumps)* | Free public download, Public Domain / Open | Longitudinal historical snapshots of `design_outcomes`, `studies`, and `reported_events` to capture `v_baseline` at enrollment start vs. post-enrollment switches. |
| **NCBI Entrez E-Utilities** | `https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi` & `efetch.fcgi` | Keyless (3 req/s; 10 req/s w/ free NCBI key), Public Domain | Links `NCTxxxxxxxx[si]` (`SecondaryId`) and `ClinicalTrials.gov` references to `PMID` / `PMCID` + structured PubMed XML abstracts. |
| **Europe PMC REST API & OA Bulk** | `https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID:{pmid}&resultType=core&format=json` & `/{pmcid}/fullTextXML` | Keyless, Open Access (`CC BY` / OA JATS XML) | Full-text JATS XML (*Methods* endpoint definitions & *Results* harms tables) for millions of open-access clinical papers. |
| **openFDA Drug Label API** | `https://api.fda.gov/drug/label.json?search=clinical_studies:"NCT..."` | Keyless, `CC0` Public Domain | Maps consumer/generic drug names (e.g., *Seroquel*, * Tamiflu*, *Paxil*) to pivotal `NCT` IDs for the 2-AM Patient View search bar. |

---

## 4. Adversarial Edge-Case Test Matrix (Must Be Covered by Automated Tests)

| # | Edge Case / Failure Mode | Required Deterministic Handling & Automated Test Assertion |
| :- | :--- | :--- |
| **T1** | **Hallucinated or Paraphrased LLM Quote** | Inject synthetic 1-character mutation into an extracted outcome quote -> `consort_5element_differ` MUST reject card with `QuoteVerificationError` (`0%` unverified quotes in output shards). |
| **T2** | **Valid Pre-Unblinding SAP Amendment** | Trial modifies primary endpoint *prior* to `primary_completion_date` / unblinding with documented amendment date -> Classify distinctly as `AMENDED_PRE_COMPLETION (Yellow)` vs. `SILENT_POST_COMPLETION_SWITCH (Red)`. |
| **T3** | **Multi-Paper Split Reporting ("Salami Slicing")** | One `NCT` trial links to 3 separate `PMID`s (e.g., secondary biomarker sub-study vs. primary efficacy paper) -> Match paper scope before flagging omitted primary outcomes; always surface registry `NCT` SAE totals clearly as trial-wide registry context. |
| **T4** | **Denominator / Follow-Up Window Mismatch in SAEs** | Registry reports SAEs over 52-week extension (`N=410`) while paper reports 12-week acute phase (`N=412`) -> `sae_integer_auditor` extracts and displays explicit `timeFrame` and `numAtRisk` denominators side-by-side so differences aren't misreported. |
| **T5** | **Defamation / Accusatory Word Leak** | Run regex banlist (`\b(fraud\w*|falsif\w*|lied|lying|corrupt\w*|fabricat\w*)\b`) across 100% of compiled shards and UI strings -> Build fails if matches `> 0`. |
| **T6** | **Cloudflare Pages File-Count Overflow** | Assert `total_emitted_files <= 8,250` (`< 20,000` CF Pages hard cap) and `max_file_bytes < 25 * 1024 * 1024`. |
| **T7** | **Peer-Review Tab Network & CSP Leak** | Playwright drops a 25-page mock unpublished RCT PDF containing `NCT04000001` -> Assert: (a) ONLY `/reg_shard/{3_hex}.json.br` is fetched, (b) `0` requests go to `clinicaltrials.gov` or external hosts, (c) dynamic `<meta>` `connect-src 'none'` is active during PDF parsing, and (d) `PDF.js` token slice stays `<= 2,000 tokens`. |

---

## 5. 48-Hour Proof-of-Life Vertical Slice vs. 14-Day v1.0 Roadmap

### 48-Hour Proof-of-Life Vertical Slice (Immediate Build Target)
1. **Live Real-Data Seed Corpus (Zero Mocks):** Ingest **25 real, landmark Phase III/IV RCTs** (including known historical outcome-switch / SAE-discordance cases from Oxford COMPare's public dataset and live `ClinicalTrials.gov API v2` + `Europe PMC` full-text XML + historical `AACT` baseline protocol records).
2. **Deterministic SAE + 5-Element Diff Compiler:** Working Python pipeline (`sae_integer_auditor.py` + `consort_5element_differ.py` + `shard_compiler.py`) enforcing 100% byte-exact substring quote verification and outputting real Brotli/JSON 12-bit prefix shards (`pub_shard/` & `reg_shard/`).
3. **Working Web App (Patient View + Zero-Leak Peer-Review Dropzone):**
   - Search by `PMID`, `NCT`, or Drug Name -> renders **6th-Grade Plain-Language Traffic-Light Cards** + side-by-side verbatim Clinician Proof Table + downloadable **1-Page Questions for My Doctor PDF**.
   - Local `PDF.js` section-sliced **Peer-Review Tab** diffing a dropped PDF against `/reg_shard/{3_hex}` under two-phase W3C CSP air-gap.
4. **Manifest V3 PubMed Inline Badge Prototype:** Injects `<15 ms` live Integrity Badges directly onto real `pubmed.ncbi.nlm.nih.gov` search and article pages.
5. **Automated Test Suite Green:** `pytest` + Playwright verifying all 7 edge cases (`T1`–`T7`).

### 14-Day v1.0 Production Roadmap
- **Days 1–4:** Full `CTTI AACT` longitudinal snapshot loader (`v_baseline` vs. `v_final`) + `NCBI E-Utilities` / `Europe PMC` bulk JATS XML linker across `~50,000` open-access linked RCTs.
- **Days 5–8:** Local `vLLM` batch CONSORT 5-element diff run + `adverseEventsModule` integer comparison + byte-exact quote gate -> full `8,192`-file `.json.br` static shard build.
- **Days 9–11:** Production Manifest V3 Chrome/Firefox extension (PubMed, PMC, Google Scholar, *NEJM/Lancet/JAMA/BMJ*, *medRxiv*, Wikipedia footnotes) + mobile PWA 6th-grade Patient View & 1-Page Doctor Question Sheet generator.
- **Days 12–14:** Quantized `Qwen2.5-1.5B/3B-q4f16_1` WebGPU + WASM CPU fallback inside the Local Peer-Review Tab; full benchmark against Oxford COMPare's 67-trial ground truth (target `>92%` precision); deploy static shards to Cloudflare Pages / R2 and publish **"The Modern COMPare 10,000"** open dataset.
