# `TrialGlass™` (`v2.0.0`) — 2017–2026 U.S. Federal Randomized Trial Census

**Global Clinical-Trial Outcome-Switching & Serious-Adverse-Event (SAE) Counter-Protocol**

- **Created & Authored by:** **Jordan R.D. Yettick** (`jordan@yettibear.com` | ORCID [`0009-0006-9083-3314`](https://orcid.org/0009-0006-9083-3314))
- **Live Zero-Server Observatory:** [https://trialglass.org](https://trialglass.org) *(Cloudflare Pages mirror: `https://trialglass.pages.dev`)*
- **Privacy Policy & Subpoena-Empty Architecture:** [https://trialglass.org/privacy](https://trialglass.org/privacy)
- **Permanent Zenodo Archives (`v2.0.0`):** Software DOI [`10.5281/zenodo.25189180`](https://doi.org/10.5281/zenodo.25189180) *(Concept DOI: `10.5281/zenodo.25189179`, `AGPL-3.0-only`)* | Dataset DOI [`10.5281/zenodo.25184466`](https://doi.org/10.5281/zenodo.25184466) *(Concept DOI: `10.5281/zenodo.25184465`, `CC-BY-NC-4.0`)*
- **Software License (`trialglass/pipeline/`, `trialglass/cloud/`, `trialglass/web/`, `trialglass/extension/`):** `AGPL-3.0-only` *(Commercial Closed-Source Dual-Licensing Reserved Exclusively to Jordan R.D. Yettick — see [`COMMERCIAL_LICENSING.md`](./COMMERCIAL_LICENSING.md); Mozilla `PDF.js` vendored under `Apache-2.0` — see [`NOTICE`](./NOTICE))*
- **Compilation Dataset & Preprint License (`trialglass/dataset_release/`, `trialglass/data_corpus/`, `trialglass/manuscript/`):** `CC-BY-NC-4.0` *(Applies to compilation selection, structured 5-element taxonomies, and audit classifications; underlying U.S. federal `ClinicalTrials.gov` facts remain public domain under `17 U.S.C. § 105`, and `<= 300`-char verbatim article quotes remain under their upstream licenses — see [`NOTICE`](./NOTICE) and [`trialglass/dataset_release/LICENSE-DATA`](./trialglass/dataset_release/LICENSE-DATA))*

`TrialGlass™` (`v2.0.0`) joins **`118` monthly `CTTI AACT` `design_outcomes.txt` pre-completion protocol archives (`2017–2026`)**, `milestones.txt` Period-1 `STARTED` denominators, and `drop_withdrawals.txt` mortality records against `ClinicalTrials.gov` `resultsSection.adverseEventsModule` tables and authoritative NIH NLM AWS S3 `pmc-oa-opendata` JATS XML / PubMed XML literature across **`8,294` completed randomized clinical trials** (`8,280` in the `2017–2026` U.S. Federal Census + isolated COMPare/reference cohorts), serving **`8,192` 4 KiB-padded 12-bit SHA-256 prefix-bucketed `.json.br` static shards** (`8,205` static files total; `$0.00/mo` hosting; zero backend databases or application telemetry).

---

## Empirical Highlights (`v2.0.0` — *2017–2026 U.S. Federal Randomized Trial Census*)

| Dimension | Empirical Value | Verification & Source |
| :--- | ---: | :--- |
| **Indexed Completed Randomized Trials** | **`8,294` (`8,280` Census)** | `ClinicalTrials.gov REST API v2` (`4,653` Phase II–IV, `612` Phase I/I–II; `0` COMPare overlap in Census) |
| **Audited Trial Publications** | **`12,017`** | **`5,430`** Full-Text PMC JATS XML (NIH S3 license verified) + **`6,587`** PubMed XML (`<= 300`-char cleanroom quotes) |
| **Monthly `CTTI AACT` Protocol Archives** | **`118` snapshots (`2017–2026`)** | Pre-completion `design_outcomes.txt` baselines; `165` `RETROSPECTIVELY_REGISTERED` + `68` `NO_ARCHIVED_PRE_COMPLETION_BASELINE` RCTs |
| **Summable Non-Overlapping Safety Tables** | **`6,931` RCTs** | **`9,230,286`** participants at risk / **`425,441`** participants w/ SAEs / **`230,640`** deaths (`0%` LLM math; excludes `1,356` overlap & `7` anomaly RCTs) |
| **Locked Census vs Blinded `gemini-3.8-flash` LLM Ref (`N=250`)** | **`70.0%` Prec / `53.2%` Rec** | `95% Wilson Score CI`: Precision `57.5–80.1%`, Recall `42.3–63.8%` (`heldout_250_adjudication.csv` pipeline-vs-LLM-ref agreement) |
| **Human-Adjudicated Oxford COMPare Dev Set (`N=49`)** | **`87.5%` Prec / `63.6%` Rec** | Tier-1 archival baseline (`0` hardcoded `NCT` overrides; Tier-2 post-2022 registry-only recall `45.5%`) |
| **Byte-Exact Verified Quotes (`T1`, `>= 25` chars)** | **`48,068 / 48,068` (`100.0%`)** | SHA-256 substring-verified (`0%` hallucinated quotes); `0` accusatory terms (`T5`) |
| **Abstract SAE Omission Rate** | **`6,456 / 12,017` (`53.7%`)** | Published abstracts omitting numeric SAE totals posted in `ClinicalTrials.gov` |

---

## Quickstart & Clean-Clone Reproducible Verification (`0` Byte Drift)

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate | Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
python -m playwright install chromium

# Offline clean-clone rebuild (unpacks cleanroom seed_chunks/, compiles 8,195 shard files + dataset_release/ + pages_dist/)
python -m trialglass.pipeline.run_pipeline
python -m trialglass.pipeline.build_pages_dist

# Run full automated verification suite (T1-T7, Cleanroom, Hungarian invariance, Trademark/Git-history guard & Playwright)
python scripts/check_trademark.py --scan-git-history
pytest -v
```

---

## Statutory Fair-Report & Non-Device Educational Reference Notice

Patient-facing educational literature displays operate outside the general medical-device definition (`21 U.S.C. § 321(h)` / `FD&C Act § 201(h)`), and clinician/researcher federal-record comparisons align with `21st Century Cures Act § 3060(a)` (`21 U.S.C. § 360j(o)(1)(E)`). `TrialGlass™` does not provide medical advice, diagnosis, or treatment recommendations. Always consult a licensed clinician regarding medical decisions.
