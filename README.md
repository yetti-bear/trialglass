# `TrialGlass™` (`v2.0.0`) — 2017–2026 U.S. Federal Randomized Trial Census

**Longitudinal Clinical-Trial Primary-Outcome Discrepancy & Serious-Adverse-Event (SAE) Screening Observatory**

- **Created & Authored by:** **Jordan R.D. Yettick** (`jordan@yettibear.com` | ORCID [`0009-0006-9083-3314`](https://orcid.org/0009-0006-9083-3314))
- **Live Zero-Server Observatory:** [https://trialglass.org](https://trialglass.org) *(Cloudflare Pages mirror: `https://trialglass.pages.dev`)*
- **Privacy Policy & Subpoena-Empty Architecture:** [https://trialglass.org/privacy](https://trialglass.org/privacy)
- **Permanent Zenodo Archives (`v2.0.0`):** Software DOI [`10.5281/zenodo.25189180`](https://doi.org/10.5281/zenodo.25189180) *(Concept DOI: `10.5281/zenodo.25189179`, `AGPL-3.0-only`)* | Dataset DOI [`10.5281/zenodo.25184466`](https://doi.org/10.5281/zenodo.25184466) *(Concept DOI: `10.5281/zenodo.25184465`, `CC-BY-NC-4.0`)*
- **Software License (`trialglass/pipeline/`, `trialglass/cloud/`, `trialglass/web/`, `trialglass/extension/`):** `AGPL-3.0-only` *(Commercial Closed-Source Dual-Licensing Reserved Exclusively to Jordan R.D. Yettick — see [`COMMERCIAL_LICENSING.md`](./COMMERCIAL_LICENSING.md); Mozilla `PDF.js` vendored under `Apache-2.0` — see [`NOTICE`](./NOTICE))*
- **Compilation Dataset & Preprint License (`trialglass/dataset_release/`, `trialglass/data_corpus/`, `trialglass/manuscript/`):** `CC-BY-NC-4.0` *(Applies to compilation selection, structured 5-element taxonomies, and audit classifications; underlying U.S. federal `ClinicalTrials.gov` facts remain public domain under `17 U.S.C. § 105`, and `<= 300`-char verbatim article quotes remain under their upstream licenses — see [`NOTICE`](./NOTICE) and [`trialglass/dataset_release/LICENSE-DATA`](./trialglass/dataset_release/LICENSE-DATA))*

`TrialGlass™` (`v2.0.0`) joins **`118` `CTTI AACT` `design_outcomes.txt` archive snapshots (`2017–2026`; `100` distinct earliest pre-completion baseline dates)**, `milestones.txt` Period-1 `STARTED` denominators, and `drop_withdrawals.txt` mortality records against `ClinicalTrials.gov` `resultsSection.adverseEventsModule` tables and authoritative NIH NLM AWS S3 `pmc-oa-opendata` JATS XML / PubMed XML literature across **`8,294` completed randomized clinical trials** (`8,280` in the `2017–2026` U.S. Federal Census + `14` isolated COMPare/reference dev trials), serving **`8,192` 4 KiB-padded 12-bit SHA-256 prefix-bucketed `.json.br` static shards** (`8,205` static files total; `$0.00/mo` hosting; zero backend databases or application telemetry).

---

## Empirical Highlights (`v2.0.0` — *2017–2026 U.S. Federal Randomized Trial Census*)

| Dimension | Empirical Value | Verification & Source |
| :--- | ---: | :--- |
| **Indexed Completed Randomized Trials** | **`8,294` (`8,280` Census)** | `ClinicalTrials.gov REST API v2` (`4,641` census Phase II–IV, `612` Phase I/I–II, `29` Early Phase I, `2,998` N/A; `0` COMPare overlap in Census) |
| **Audited Trial Publications** | **`12,017` (`12,001` Census)** | **`5,430`** Full-Text PMC JATS XML (`5,414` census; NIH S3 license verified) + **`6,587`** PubMed XML (`<= 300`-char cleanroom quotes) |
| **`CTTI AACT` Registry Archive Snapshots** | **`118` snapshots (`2017–2026`)** | `100` distinct earliest pre-completion baseline dates; `165` `RETROSPECTIVELY_REGISTERED` + `68` `NO_ARCHIVED_PRE_COMPLETION_BASELINE` RCTs |
| **Primary-Outcome Discrepancy Screen** | **`1,954 / 7,764` (`25.2%` flagged)** | Evaluable census primary reports (`95% CI 24.2–26.1%`; `327` [`4.2%`] pre-completion registry amendments; predictive-value adjusted estimate **`33.5%`** [`28.1–38.9%`]) |
| **Summable Non-Overlapping Safety Tables** | **`6,917` Census (`6,931` All)** | Per-trial census **median `156` at risk (`IQR 62–408`), median `2` w/ SAEs (`IQR 0–23`)** (`9,191,731` census summed at risk / `9,230,286` all-indexed; `1,363` overlap/anomaly trials excluded) |
| **Locked Census vs Blinded `gemini-3.8-flash` LLM Ref (`N=250`)** | **`69.8%` Prec / `50.0%` Sens (`RED`-only)** | Scored `N=232` (`kappa = 0.43`; `RED + AMENDED`: `70.0%` Prec / `56.8%` Sens on `N=232` [`53.2%` on `N=250`, `kappa = 0.48`]; `heldout_250_adjudication.csv` in-sample LLM-ref agreement) |
| **Human-Adjudicated Oxford COMPare Dev Set (`N=49`)** | **`87.5%` Prec / `63.6%` Sens** | Tier-1 archival baseline (`100.0%` precision `[7/7]` on `N=48` excluding 1 mislinked substudy; Tier-2 post-2022 registry-only sensitivity `45.5%`) |
| **Exact Source-Text Quote Verification (`T1`)** | **`>= 25`-char exact substring check** | Every extracted publication quote verified verbatim against source text (`5,034` registry slots stored as structured `measure | time_frame` strings); `0` accusatory terms (`T5`) |
| **Abstract SAE-Count Absence Screen** | **`3,790 / 4,699` (`80.7%`, `SAE >= 1`)** | Post-completion census primary abstracts lacking a numeric SAE count when registry SAEs `>= 1` (`47.5%` [`3,790 / 7,986`] across all post-completion primaries incl. `0`-SAE trials; automated screen) |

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
