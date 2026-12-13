# Dataset Card: TrialGlass(TM) 2017-2026 U.S. Federal Randomized Trial Census (v2.0.0)

- **Author & Creator:** Jordan R.D. Yettick (ORCID: [0009-0006-9083-3314](https://orcid.org/0009-0006-9083-3314), Contact: jordan@yettibear.com)
- **Live Public Observatory:** [https://trialglass.org](https://trialglass.org)
- **Compilation Dataset License:** Creative Commons Attribution-NonCommercial 4.0 International (`CC-BY-NC-4.0`; commercial licensing inquiries reserved to Jordan R.D. Yettick -- see `COMMERCIAL_LICENSING.md` and verbatim `LICENSE-DATA`). Underlying U.S. federal `ClinicalTrials.gov` facts remain public domain (`17 U.S.C. Section 105`), and verbatim `<= 300`-char article quotes remain under their respective publisher or Creative Commons licenses.
- **Companion Software License & Repository:** GNU Affero General Public License v3.0 only (`AGPL-3.0-only`, [https://github.com/yetti-bear/trialglass](https://github.com/yetti-bear/trialglass))
- **Version:** 2.0.0 (Census Cutoff UTC: 2026-12-13T00:00:00Z)
- **Archive File:** `modern_compare_10000.jsonl.br` (6,108,058 bytes Brotli; uncompressed JSONL SHA-256: `0c6bf9d429c7c2e8b97dbfea227fa7a94c306d3f56dba9bf437fd46f16148c71`)
- **Statutory Framework:** Non-Device General Educational Literature Reference (`21 U.S.C. Section 321(h)`) & HCP Federal-Record Clinical Reference (`21st Century Cures Act Section 3060(a)`, `21 U.S.C. Section 360j(o)(1)(E)`)

---

## 1. Overview & Motivation

The Oxford **COMPare** project (Goldacre et al., *Trials* 2019; 20:118, PMC6375128) audited 67 clinical trials (49 NCT-linked trials; 1 to 7 hours of manual curation per trial) across 6 weeks of top medical journals and demonstrated widespread outcome switching.

**TrialGlass(TM) v2.0.0** scales Zarin/CONSORT 5-element longitudinal outcome auditing and deterministic integer Serious Adverse Event (`resultsSection.adverseEventsModule`) accounting across **8,294 completed interventional randomized clinical trials** (8,280 in the complete 2017-2026 U.S. Federal Census joined against 118 monthly CTTI AACT `design_outcomes.txt` archives; 4,653 Phase II-IV and 612 Phase I / I-II RCTs; 12,017 linked trial-publication audits, with 0 systematic reviews or meta-analyses in `PRIMARY`).

## 2. Empirical Scale & Longitudinal Provenance

| Dataset Dimension | Empirical Value | Primary Public Source |
| :--- | ---: | :--- |
| **Distinct Indexed Randomized Trials** | **8,294** | 8,280 2017-2026 Census RCTs + isolated COMPare/Reference Dev RCTs |
| **Total Audited Trial-Publication Pairs** | **12,017** | 100% byte-exact substring quote verified (`>= 25` chars, `T1` invariant) |
| **Tier A: Full-Text PMC Open-Access JATS XML** | **5,430** | Authoritative NIH NLM AWS S3 `pmc-oa-opendata` metadata (`nih_license_code` verified) |
| **Tier B: Verified NLM PubMed Structured XML Abstracts** | **6,587** | NLM PubMed `<PubmedArticle>` XML (`<= 300`-char cleanroom quotes only) |
| **Monthly CTTI AACT `design_outcomes.txt` Archives** | **118 snapshots** | `2017-01-05` through `2026-12-13` pre-completion baseline & SAP amendment audit |
| **Summable Non-Overlapping RCT Safety Tables** | **6,931 RCTs** | Excludes 1,356 overlapping-group & 7 anomaly RCTs (`B3`) |
| **Total Summed Registry Participants at Risk** | **9,230,286** | Deterministic integer accounting (0% LLM math; includes cluster RCTs) |
| **Total Participants With Serious Adverse Events** | **425,441** | `resultsSection.adverseEventsModule.eventGroups` |
| **Total Recorded All-Cause Trial Deaths** | **230,640** | `deathsNumAffected` across validated non-overlapping arm denominators |

## 3. Out-of-Sample Agreement With Blinded `gemini-3.8-flash` LLM Reference (N = 250) & Human-Adjudicated Oxford COMPare Dev Set (N = 49)

*Reference & Refinement Disclosure:* On the locked `N = 250` census sample (`heldout_250_adjudication.csv`), reference labels come from a blinded `gemini-3.8-flash` COMPare-rubric LLM adjudicator (measuring pipeline-vs-LLM-reference agreement within the Google Gemini model family; deterministic matcher floor/veto rules were refined during pre-release verification while keeping the locked `N = 250` sample IDs and reference labels untouched). Human-curated reference evaluation is reported on the `N = 49` Oxford COMPare benchmark (Goldacre et al., *Trials* 2019; 20:118).

| Evaluation Cohort | N | Precision (95% Wilson Score CI) | Recall (95% Wilson Score CI) | Agreement / Accuracy |
| :--- | --: | ---: | ---: | ---: |
| **Locked Census Sample vs Blinded `gemini-3.8-flash` LLM Reference (`heldout_250_adjudication.csv`)** | 250 | **70.0% (57.5-80.1%)** | **53.2% (42.3-63.8%)** | **78.0%** |
| **COMPare Dev Set Tier 1 (Archival Baseline) -- Full-Text JATS Primary** | 15 | **66.7% (20.8-93.9%)** | **66.7% (20.8-93.9%)** | **86.7%** |
| **COMPare Dev Set Tier 1 (Archival Baseline) -- All 49 NCT Primary** | 49 | **87.5% (52.9-97.8%)** | **63.6% (35.4-84.8%)** | **89.8%** |
| **COMPare Dev Set Tier 2 (Post-2022 Registry-Only) -- All 49 NCT Primary** | 49 | **55.6%** | **45.5%** | **79.6%** |

## 4. Record Schema (`modern_compare_10000.jsonl.br`)

Decompress with Python `brotli.decompress(Path('modern_compare_10000.jsonl.br').read_bytes()).decode('utf-8')`. Each line is a self-contained JSON object (`schema_version: '2.0.0'`) carrying `authors`, `nih_license_code`, `registration_timing_class`, `longitudinal_provenance` (`baseline_lag_days`, `is_left_censored_baseline`, `is_precompletion_publication`), `outcome_audit` (Hungarian bipartite 5-element screening + SHA-256 verified `>= 25`-char `verbatim_quote`), and `sae_audit` (`groups_overlap_not_summable`, `registry_source_data_anomaly`, integer counts, and `<= 300`-char `publication_verbatim_quote`).

## 5. Statutory Fair-Report & Non-Device Educational Reference Notice

All records constitute neutral, automated, side-by-side comparisons of public U.S. federal clinical-trial records (`17 U.S.C. Section 105`) and short verbatim biomedical literature quotes (`21 U.S.C. Section 321(h)` general educational reference; `21st Century Cures Act Section 3060(a)`, `21 U.S.C. Section 360j(o)(1)(E)` HCP reference). Always consult a qualified healthcare professional regarding medical decisions.
