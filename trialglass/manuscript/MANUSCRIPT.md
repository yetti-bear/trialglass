# Longitudinal Outcome-Switching and Serious-Adverse-Event Auditing Across the 2017–2026 U.S. Federal Randomized Trial Census (`TrialGlass™` v2.0.0)

**Author:** Jordan R.D. Yettick (ORCID: [0009-0006-9083-3314](https://orcid.org/0009-0006-9083-3314); Creator, `TrialGlass™` Research Initiative; Correspondence: `jordan@yettibear.com`)  
**Version:** `2.0.0` (Census Cutoff: `2026-12-13`)  
**medRxiv Subject Category:** `Health Informatics`  
**Live Public Observatory:** [https://trialglass.org](https://trialglass.org)  
**Source Code Repository:** [https://github.com/yetti-bear/trialglass](https://github.com/yetti-bear/trialglass) (`AGPL-3.0-only` software; `CC-BY-NC-4.0` compilation dataset)

---

## Structured Abstract

**Background:** Undeclared primary-outcome switching and abstract omission of Serious Adverse Events (SAEs) distort clinical evidence synthesis. Manual protocol audits such as Oxford COMPare (*Trials* 2019; 20:118; 67 trials, 1–7 hours/trial) cannot scale continuously across federal registries.

**Methods:** We conducted a 10-year longitudinal census (`2017-01-05`–`2026-12-13`) of completed randomized interventional `ClinicalTrials.gov` trials posting `adverseEventsModule` tables (`N = 20,135` eligible studies; **`8,280` census RCTs** across **`12,017` indexed trial-publication pairs**: `5,430` Open-Access PMC JATS XML articles screened via NIH S3 `pmc-oa-opendata` licenses and `6,587` PubMed XML abstracts, keeping all `49` COMPare trials isolated as a development set). Studies were joined against **`118` monthly `CTTI AACT` `design_outcomes.txt` archives**, `milestones.txt` Period-1 `STARTED` denominators, and `drop_withdrawals.txt` mortality rows. Schema-constrained extraction (`gemini-4-hydrogen`) was gated 100% by deterministic Python byte-exact quote verification (`>= 25` chars), thresholded Hungarian bipartite co-primary matching, and integer-only SAE arithmetic.

**Results:** Against human-adjudicated Oxford COMPare (`N = 49`), primary-discrepancy detection achieved **`87.5%` precision / `63.6%` recall**. On a locked census sample (`N = 250`, `0` COMPare overlap) compared against a blinded `gemini-3.8-flash` COMPare-rubric LLM reference, pipeline-vs-LLM-reference agreement was **`70.0%` precision (`95% Wilson CI 57.5–80.1%`)** and **`53.2%` recall (`95% CI 42.3–63.8%`)** (`56.8%` recall on `N = 232` scored pairs), with **`48,068/48,068` (`100.0%`)** quotes verified byte-exact. Among `7,764` evaluated post-completion `PRIMARY` census pairs with pre-completion baselines (of `12,001` census pairs, excluding `3,721` substudy, `294` pre-completion, `157` retrospective-registration, and `65` unarchived-baseline pairs), the classifier flagged **`1,954` (`25.2%` unadjusted)** primary-endpoint discrepancies. Across `6,931` non-overlapping safety tables (`9,230,286` at-risk participants incl. cluster RCTs; `425,441` with SAEs; `230,640` deaths), **`3,790/7,986` (`47.5%`)** post-completion census `PRIMARY` abstracts (`6,456/12,017`, `53.7%` overall) omitted posted numeric SAE totals.

**Conclusions:** Monthly pre-completion registry archiving paired with deterministic quote and integer verification enables continuous, zero-server trial transparency (`https://trialglass.org`).

---

## 1. Background & Summary

Randomized controlled trials (RCTs) anchor regulatory drug approval, clinical practice guidelines, and bedside shared decision-making. Under the U.S. Food and Drug Administration Amendments Act of 2007 (`FDAAA 801`, `42 U.S.C. Section 282(j)`) and International Committee of Medical Journal Editors (`ICMJE`) policy, trial sponsors must pre-specify primary and secondary outcome measures prior to participant enrollment and post structured Serious Adverse Event (`SAE`) and all-cause mortality tables in `ClinicalTrials.gov` [1, 2]. Nevertheless, manual protocol-to-publication audits have repeatedly identified undeclared post-registration primary-outcome changes and incomplete harms reporting in journal abstracts [3–5].

The Oxford **COMPare** project (Goldacre et al., *Trials* 2019; 20:118, `PMC6375128`) audited 67 randomized trials (`49` `ClinicalTrials.gov` `NCT`-linked trials) across five general medical journals, requiring approximately `1 to 7 hours` of trained human curation per trial [4]. Three structural barriers prevented scaling manual protocol and safety auditing continuously across the decade-long federal registry:
1. **Single-Snapshot Post-Completion Blindness:** Comparing a published paper against today's `ClinicalTrials.gov` record or a post-completion `outcomes.txt` results table conflates true pre-completion protocol baselines (`design_outcomes.txt` archived prior to `PrimaryCompletionDate`) with post-completion registry edits, while misclassifying retrospectively registered trials as pre-registered.
2. **Generative Paraphrasing, Co-Primary Permutation Fragility & Arithmetic Drift:** Unconstrained language models risk hallucinating quotes or miscalculating per-arm SAE counts, whereas brittle positional rules break when co-primary outcomes are reordered or when multi-period `adverseEventsModule.eventGroups` overlap.
3. **Confidential Peer-Review Leakage & Static Hosting Ceilings:** Fetching live per-trial REST endpoints during unpublished manuscript peer review leaks confidential `NCT` identifiers over the network, while emitting `250,000+` individual JSON files exceeds static edge deployment limits.

**`TrialGlass™` (`v2.0.0`)** addresses all three barriers across the **2017–2026 U.S. Federal Randomized Trial Census** (`8,280` census RCTs plus `14` isolated development/reference RCTs = `8,294` indexed RCTs; `12,017` audited publications) by joining **`118` monthly `CTTI AACT` `design_outcomes.txt` archives (`2017–2026`)**, enforcing authoritative NIH NLM AWS S3 `pmc-oa-opendata` license cleanroom rules, gating structured extraction behind deterministic Python byte-exact quote verification (`>= 25` chars), Hungarian maximal bipartite co-primary matching, and `100%` integer SAE accounting, and serving **`8,192` 4 KiB-padded 12-bit SHA-256 prefix-bucketed `.json.br` static shards** alongside a Two-Phase W3C CSP (`connect-src 'none'; form-action 'none';`) + dedicated Worker CSP air-gapped peer-review PDF tool (Figure 1).

![Figure 1: TrialGlass v2.0.0 Longitudinal Census Architecture](./figures/fig1_architecture_and_scale.svg)

---

## 2. Methods

### 2.1 Non-Quota 2017–2026 Federal Census Discovery & PRISMA/STROBE Attrition

Rather than convenience-capping discovery, we queried `ClinicalTrials.gov REST API v2` across the complete 10-year window (`PrimaryCompletionDate >= 2017-01-05` and `ResultsFirstPostDate` within `2017-01-05..2026-12-13`) for all completed interventional randomized studies (`overallStatus = COMPLETED`, `studyType = INTERVENTIONAL`, `DesignAllocation = RANDOMIZED`) posting structured `resultsSection.adverseEventsModule.eventGroups` and `outcomesModule.primaryOutcomes` (**`N = 20,135` eligible randomized trials**). Bidirectional literature linking combined registry `RESULT` references, NLM PubMed `<DataBankList>` `ClinicalTrials.gov` accession links, and `DERIVED` references verified through a two-stage filter: (i) deterministic four-layer NLM MEDLINE `<PublicationTypeList>` / JATS `@article-type` / retraction / systematic-review exclusion (`0` Cochrane or systematic reviews in `PRIMARY`), followed by (ii) schema-constrained primary-trial-report classification (`Stage A`), yielding **`8,280` `2017–2026` census RCTs** (`12,001` census trial-publication pairs). All `49` `NCT`-linked Oxford COMPare (`2015–2016`) trials were strictly isolated as the **Development Set** (`0` overlap with the `2017–2026` census denominator and `0` overlap with the `N = 250` held-out validation sample).

### 2.2 Longitudinal 118-Month `CTTI AACT` `design_outcomes.txt` Baseline Warehouse

We streamed all **`118` monthly `CTTI AACT` flat-file archives** (`2017-01-05` through `2026-12-13`, supporting both 32-bit PKZIP and 64-bit ZIP64 central directories via HTTP 206 byte-range DEFLATE streaming with incremental UTF-8 decoding) for protocol `design_outcomes.txt` (distinct from post-completion `outcomes.txt` results tables), alongside `milestones.txt`, `drop_withdrawals.txt`, `participant_flows.txt`, and `studies.txt` into Google BigQuery (`trialglass-census.aact.longitudinal_trial_ledger`). For each study, `v_baseline` was selected strictly from the **earliest monthly `design_outcomes.txt` snapshot dated on or before `PrimaryCompletionDate`** (`PRE_COMPLETION_ARCHIVED`: `8,061` indexed RCTs, distinguishing `4,266` census RCTs captured `<= 45` days after `StudyFirstSubmitDate` from `3,781` pre-2017 or longer-lag earliest archived snapshots). Studies with `StudyFirstSubmitDate > PrimaryCompletionDate` were classified `RETROSPECTIVELY_REGISTERED` (`165` RCTs, `YELLOW`), whereas studies submitted on or before primary completion lacking a pre-completion primary-outcome row in monthly `AACT` snapshots were classified separately as `NO_ARCHIVED_PRE_COMPLETION_BASELINE` (`68` RCTs, `YELLOW`); publications dated prior to the trial's `PrimaryCompletionDate` year (`294` census pairs, evaluated at calendar-year resolution from PubMed `pub_year`) were classified `PRE_COMPLETION_INTERIM_OR_ANCILLARY_REPORT` (`YELLOW`) rather than scored for post-completion primary switching.

### 2.3 Authoritative NIH S3 License Cleanroom & Compilation Provenance

Every linked `PMCID` was screened against NIH NLM's authoritative AWS S3 per-article metadata JSON (`https://pmc-oa-opendata.s3.amazonaws.com/metadata/{PMCID}.1.json`) to verify exact machine-readable `license` codes (`CC BY`, `CC0`, `CC BY-NC`, `CC BY-NC-ND`, or custom/author manuscript) and exclude retracted articles (`retracted == "yes"`). In the redistributable seed archive (`trialglass/data_corpus/seed_chunks/`), full-text sections are retained exclusively for `CC-BY` and `CC0` open-access articles; for all other articles across **both** the `2017–2026` census and the COMPare archive, only bibliographic attribution (`authors`, `nih_license_code`), upstream document SHA-256 digests, and verified `<= 300`-character factual `verbatim_quote` substrings are stored (`0` unquoted paragraphs or full copyrighted abstracts redistributed).

### 2.4 Hybrid Extraction, Hungarian Bipartite Co-Primary Matching & Deterministic Integer SAE Guards

Baseline (`v_baseline`), final (`v_final`), and published primary outcomes are decomposed into Zarin/CONSORT's five elements (*Domain, Specific Measurement, Specific Metric, Aggregation Method, Time-Point*) [1, 6]. Every quote must pass deterministic Python `verify_byte_exact_quote(quote, raw_source, min_len=25)` (`T1`). Multi-primary endpoint sets are compared using exact `O(n^3)` Kuhn-Munkres (**Hungarian maximal bipartite**) matching across pre-thresholded co-primary pairs (`>= 0.58` similarity with mandatory measurement-overlap floor and `> 30%` fixed-landmark time-point veto; `100%` permutation-invariant via canonical JSON sorting).

Per-arm SAE and mortality totals (`resultsSection.adverseEventsModule`) are computed strictly in Python/TypeScript integer arithmetic (`0%` LLM math), incorporating four methodological safeguards: (1) exact and integer-sum-confirmed aggregate-row deduplication (preserving genuine arms such as `"Total Hip Arthroplasty"` or `"Combined Drug Approach"`); (2) BigQuery `milestones.txt` Period-1 `STARTED` participant comparison flagging overlapping multi-period/crossover `eventGroups` (`groups_overlap_not_summable`: `1,356` RCTs) and `drop_withdrawals.txt` mortality cross-checks flagging registry data-entry anomalies (`registry_source_data_anomaly`: `7` RCTs), both excluded from summed corpus totals; (3) typed arm-level `ALL_CAUSE_SAE` extraction with digit-boundary quote verification; and (4) issuing `GREEN` `CONSISTENT_SAE_REPORTING` strictly when both registry (`num_at_risk > 0`) and publication all-cause SAE integers are present and align within tolerance (emitting neutral `NO_NUMERIC_SAE_COMPARISON_AVAILABLE` otherwise; `0` `RED` SAE flags).

### 2.5 `8,192`-Shard Static Delivery, Worker CSP Air-Gap & Zero-Referer MV3 Extension

Records compile deterministically (`0` volatile per-shard timestamps; epoch-bound `dataset_epoch` envelope & `?e=<epoch>` URL cache isolation) into `4,096` `/pub_shard/{000..fff}.json.br` (`median = 14` lookup keys per bucket, `p10 = 9`, `p90 = 19`, `4,096`-byte uncompressed JSON tiers) and `4,096` `/reg_shard/{000..fff}.json.br` (`median = 2` RCTs per bucket), content-hashed immutable JS/MJS assets, a dedicated HTTP `Content-Security-Policy: connect-src 'none'` header on `pdf.worker.*.mjs`, and a compact `/badge_index.json.br` fetched by the Manifest V3 background service worker (`0` host-page `Origin` or `Referer` headers sent to `trialglass.org`).

---

## 3. Data Records (`modern_compare_10000.jsonl.br` & `heldout_250_adjudication.csv`)

The compilation release (`trialglass/dataset_release/modern_compare_10000.jsonl.br`, `5.83 MiB` Brotli / `63.60 MB` JSONL, accompanied by verbatim `2,655`-word `CC-BY-NC-4.0` `LICENSE-DATA`, `heldout_250_adjudication.csv`, `zenodo.json`, and 7-bit-ASCII `DATASET_CARD.md`) spans `12,017` audited publications across `8,294` distinct randomized trials.

| Corpus Dimension | Empirical Value | Provenance & Verification |
| :--- | ---: | :--- |
| **2017–2026 Federal Census RCTs (Total Indexed)** | **`8,280` (`8,294`)** | `4,653` Phase II–IV, `612` Phase I/I–II (`14` isolated COMPare/Ref Dev RCTs) |
| **Total Audited Trial-Publication Pairs** | **`12,017`** | `8,294` `PRIMARY` (`0` reviews) + `3,723` `SECONDARY_SUBSTUDY` |
| **Tier A — Full-Text PMC Open-Access JATS XML** | **`5,430`** | `45.2%` (NIH S3 `metadata/{PMCID}.1.json` license & non-retraction verified) |
| **Tier B — Verified NLM PubMed Structured XML** | **`6,587`** | `54.8%` (`<= 300`-char cleanroom verbatim quotes + author attribution) |
| **Monthly `CTTI AACT` `design_outcomes` Archives** | **`118` snapshots** | `2017-01-05` through `2026-12-13` BigQuery longitudinal pre-completion join |
| **Byte-Exact SHA-256 Verified Quotes (`>= 25` chars)** | **`48,068`** | `100.0%` exact substring verification (`0%` hallucinated quotes) |
| **Summable Non-Overlapping RCT Safety Tables** | **`6,931` RCTs** | `9,230,286` at-risk participants (`NCT04053075` cluster RCT = `2,905,455`; `157` summed RCTs report `0` at-risk), `425,441` w/ SAEs, `230,640` deaths |

### Top 10 Canonical Biomedical Journals (`N = 12,017` Audited Trial Reports)

| Canonical Journal Title | Audited Trial Reports | `%` of Corpus |
| :--- | ---: | ---: |
| New England Journal of Medicine | `497` | `4.1%` |
| JAMA Network Open | `302` | `2.5%` |
| Lancet (London, England) | `230` | `1.9%` |
| JAMA | `228` | `1.9%` |
| Journal of Clinical Oncology | `219` | `1.8%` |
| Clinical Infectious Diseases | `134` | `1.1%` |
| The Lancet Infectious Diseases | `125` | `1.0%` |
| The Lancet Oncology | `110` | `0.9%` |
| Nature Medicine | `110` | `0.9%` |
| Vaccine | `108` | `0.9%` |

---

## 4. Technical Evaluation: Out-of-Sample Blinded `gemini-3.8-flash` LLM-Reference Agreement (`N = 250`) & Human COMPare Dev Set (`N = 49`)

Human-adjudicated ground-truth benchmark performance is evaluated on the isolated `N = 49` `NCT`-linked Oxford COMPare Development Set (Goldacre et al., *Trials* 2019; 20:118 [4]). In addition, prior to Stage B extraction, a cryptographically seeded stratified census sample of **`N = 250`** primary `2017–2026` pairs (`125` Full-Text PMC JATS + `125` PubMed XML; SHA-256 `33dc6b041e3dd651...`, `0` COMPare overlap) was locked (`heldout_250_adjudication.csv`) and adjudicated by a separate blinded LLM reference (`gemini-3.8-flash` applying the COMPare rubric over raw archival `design_outcomes.txt` and article excerpts, completely blinded to `gemini-4-hydrogen` Stage B extractions). Because both models belong to the Google Gemini family and share upstream raw-text windowing—and because deterministic matcher rules (measurement-overlap floor, antonym qualifier veto, and `>30%` fixed-landmark horizon veto) were refined during pre-release verification after initial `N = 250` inspection while keeping the locked `N = 250` sample IDs and `gemini-3.8-flash` reference labels untouched—the `N = 250` metrics in Table 2 measure **pipeline-vs-LLM-reference agreement** (with 95% Wilson score confidence intervals) rather than strictly uninspected human chart review (Figure 2). Under COMPare's baseline-comparison definition, `PRIMARY_ENDPOINT_DIFFERS_FROM_BASELINE` and `AMENDED_PRE_COMPLETION` both count as predicted baseline discrepancies in Table 2 (whereas Section 5 tabulates `PRIMARY_ENDPOINT_DIFFERS_FROM_BASELINE` separately from `AMENDED_PRE_COMPLETION`); Table 2 also reports the `N = 232` scored pre-completion-baseline subset excluding interim pre-completion, retrospective-registration, and unarchived-baseline pairs withheld from primary-switch scoring.

![Figure 2: Out-of-Sample Blinded LLM-Reference Agreement and COMPare Dev Benchmark](./figures/fig2_compare49_validation.svg)

| Evaluation Cohort & Reference Standard | `N` | `TP` | `FP` | `TN` | `FN` | Precision (95% Wilson CI) | Recall (95% Wilson CI) | `F1` | Agreement |
| :--- | --: | --: | --: | --: | --: | ---: | ---: | ---: | ---: |
| **Census `N=250` vs Blinded `gemini-3.8-flash` LLM Ref (All)** | `250` | `42` | `18` | `153` | `37` | **`70.0%` (`57.5–80.1%`)** | **`53.2%` (`42.3–63.8%`)** | **`60.4%`** | **`78.0%`** |
| **Census Scored Pre-Completion-Baseline Subset (`N=232`)** | `232` | `42` | `18` | `140` | `32` | **`70.0%` (`57.5–80.1%`)** | **`56.8%` (`45.4–67.4%`)** | **`62.7%`** | **`78.4%`** |
| **Census `N=125` vs Blinded LLM Ref — Full-Text JATS** | `125` | `23` | `9` | `73` | `20` | **`71.9%` (`54.6–84.4%`)** | **`53.5%` (`38.9–67.5%`)** | **`61.3%`** | **`76.8%`** |
| **Census `N=125` vs Blinded LLM Ref — PubMed XML** | `125` | `19` | `9` | `80` | `17` | **`67.9%` (`49.3–82.1%`)** | **`52.8%` (`37.0–68.0%`)** | **`59.4%`** | **`79.2%`** |
| **Human COMPare Dev Tier 1 (Archival Baseline) JATS** | `15` | `2` | `1` | `11` | `1` | **`66.7%` (`20.8–93.9%`)** | **`66.7%` (`20.8–93.9%`)** | **`66.7%`** | **`86.7%`** |
| **Human COMPare Dev Tier 1 (Archival Baseline) All 49** | `49` | `7` | `1` | `37` | `4` | **`87.5%` (`52.9–97.8%`)** | **`63.6%` (`35.4–84.8%`)** | **`73.7%`** | **`89.8%`** |
| **Human COMPare Dev Tier 2 (Post-2022 Reg-Only) All 49** | `49` | `5` | `4` | `34` | `6` | **`55.6%`** | **`45.5%`** | **`50.0%`** | **`79.6%`** |

Comparing COMPare Tier 1 against Tier 2 confirms why pre-completion archiving is essential: for 2015 trials modified on `ClinicalTrials.gov` between 2015 and 2022 (such as `NCT00531661`, which pre-specified zero primary outcomes in its archival protocol before later additions, or `NCT01308281`, whose primary outcome was registered after enrollment start), post-2022 snapshots alone reflect only the post-edit registry state.

---

## 5. 2017–2026 Census Automated Screening Classifier Output & Stratification

![Figure 3: Corpus-Wide Discrepancy and SAE Findings](./figures/fig3_corpus_discrepancy_and_sae_audit.svg)

Among **`7,764` evaluated post-completion `PRIMARY` census reports** with archived pre-completion baselines, **`1,954` (`25.2%`)** were flagged as `PRIMARY_ENDPOINT_DIFFERS_FROM_BASELINE` (unadjusted automated screening classifier output; true underlying prevalence depends on classifier precision and sensitivity). Table 3 details the full distribution across all `12,001` census pairs (`12,017` total indexed records).

| Neutral CONSORT 5-Element Classification | Tier A: Full-Text PMC JATS (`n=5,430`) | Tier B: PubMed XML (`n=6,587`) | 2017–2026 Census (`N=12,001`) | All Indexed (`N=12,017`) |
| :--- | ---: | ---: | ---: | ---: |
| `CONSISTENT_PRE_REGISTERED` (**GREEN**) | `2,163` | `3,329` | **`5,483` (`45.7%`)** | `5,492` |
| `RETROSPECTIVELY_REGISTERED` (**B1 YELLOW**) | `83` | `74` | **`157` (`1.3%`)** | `157` |
| `NO_ARCHIVED_PRE_COMPLETION_BASELINE` (**YELLOW**) | `31` | `34` | **`65` (`0.5%`)** | `65` |
| `PRE_COMPLETION_INTERIM_OR_ANCILLARY_REPORT` (**YELLOW**) | `96` | `198` | **`294` (`2.4%`)** | `294` |
| `PRIMARY_ENDPOINT_DIFFERS_FROM_BASELINE` (**RED**) | `855` (`15.7%`) | `1,102` (`16.7%`) | **`1,954` (`16.3%`)** | `1,957` |
| `AMENDED_PRE_COMPLETION` (**T2 YELLOW**) | `153` | `174` | **`327` (`2.7%`)** | `327` |
| `SECONDARY_SUBSTUDY_SCOPE` (**T3 YELLOW**) | `2,047` | `1,676` | **`3,721` (`31.0%`)** | `3,723` |
| `UNLISTED_SECONDARY_OUTCOMES_REPORTED` (**YELLOW**) | `2` | `0` | **`0` (`0.0%`)** | `2` |

---

## 6. Limitations, Ethics & ICMJE Mandatory Declarations

- **Limitations:** (1) *Reference adjudication, horizon-exemption classes & pre-release matcher refinement:* `N = 250` evaluation (`N = 232` scored pre-completion-baseline pairs) measures agreement against a blinded `gemini-3.8-flash` COMPare-rubric LLM reference within the same model family sharing 1,100/3,400-character raw-text formatting rather than multi-rater human chart review, fixed-landmark `>30%` time-horizon vetoing is intentionally withheld (`"(time-horizon not compared)"`) for event-driven survival, composite major clinical event, safety/adverse-event, and cumulative follow-up or study-completion proportion pairs, and deterministic matcher floor/veto rules were refined during pre-release verification after initial `N = 250` inspection while keeping the locked `N = 250` sample IDs and reference labels fixed (independent multi-rater human review of `heldout_250_adjudication.csv` is needed for formal epidemiological prevalence adjustment); (2) *Archive left-censoring:* Because monthly `CTTI AACT` flat files begin `2017-01-05`, `3,781` census RCTs submitted before `2017-01-05` (or with `> 45`-day archive lag) reflect their earliest archived pre-completion snapshot rather than day-zero submission versions; (3) *Paywalled abstracts & supplements:* Tier-B trials (`54.8%`) rely on structured NLM abstracts, and unindexed PDF SAP supplements require 1-click SAP link verification (`T2`); (4) *Bucket occupancy & edge transport:* `reg_shard` 12-bit prefix buckets hold `median = 2` RCTs (`pub_shard` `median = 14` keys) with variable compressed `.json.br` byte lengths, and Cloudflare Pages CDN processes transient TCP/TLS edge transport metadata (including zone-level `NEL` / `Report-To` network-error headers) as disclosed at [https://trialglass.org/privacy](https://trialglass.org/privacy).
- **Ethics Approval (`45 CFR Section 46.104`):** Exclusively public, aggregate, non-identifiable study-level federal registry records and published biomedical literature were analyzed; IRB approval and informed consent were not required.
- **Funding Statement:** Independent research conducted without pharmaceutical, biotechnology, contract-research-organization, medical-device, or external grant funding (cloud batch compute utilized standard Google Cloud promotional developer credits).
- **Competing Interests:** Jordan R.D. Yettick is the creator of `TrialGlass™` ([https://trialglass.org](https://trialglass.org)). Executable software is open-source under `AGPL-3.0-only` and compilation datasets are free for academic, clinical, educational, and journalistic use under `CC-BY-NC-4.0`, with commercial closed-source dual-licensing reserved to Jordan R.D. Yettick to sustain infrastructure maintenance. No financial relationships with trial sponsors exist.
- **AI-Assisted Extraction, Reference Adjudication & Verification Disclosure (ICMJE Policy):** Four Vertex AI Batch models were used: `gemini-3.5-flash-lite` for Stage A primary-report classification and Stage B secondary extraction; `gemini-4-hydrogen` (with `gemini-4-neon` tie-breaking) for Stage B schema-constrained primary endpoint and SAE extraction; and `gemini-3.8-flash` (blinded to Stage B outputs) to generate the `N = 250` COMPare-rubric LLM-reference labels in `heldout_250_adjudication.csv`. Every extracted quote was gated 100% by deterministic Python `verify_byte_exact_quote(min_len=25)` (`0%` unverified quotes), and `100%` of SAE, mortality, denominator, and statistical calculations used deterministic Python integer arithmetic (`0%` LLM math). Code review and verification also utilized Claude and Gemini coding assistants. The author verified all empirical outputs and assumes full responsibility for the manuscript.
- **Data, Code & Statutory Notice (`21 U.S.C. Sections 321(h) & 360j(o)(1)(E)`):** Source code (`AGPL-3.0-only`, Zenodo Software DOI [10.5281/zenodo.25189180](https://doi.org/10.5281/zenodo.25189180)) and compilation datasets (`CC-BY-NC-4.0` compilation, Zenodo Dataset DOI [10.5281/zenodo.25184466](https://doi.org/10.5281/zenodo.25184466); `17 U.S.C. Section 105` public-domain federal facts; upstream open licenses preserved on `CC-BY`/`CC0` sections and `<= 300`-char quotes) are available at [https://github.com/yetti-bear/trialglass](https://github.com/yetti-bear/trialglass) and [https://trialglass.org](https://trialglass.org). Outputs are general educational and HCP clinical literature references (`21 U.S.C. Section 321(h)`; `21st Century Cures Act Section 3060(a)`, `21 U.S.C. Section 360j(o)(1)(E)`), not medical advice.

---

## References

1. Zarin DA, Tse T, Williams RJ, Califf RM, Ide NC. The ClinicalTrials.gov results database — update and key issues. *N Engl J Med*. 2011;364(9):852-860. doi:10.1056/NEJMsa1012065
2. U.S. Food and Drug Administration Amendments Act of 2007 (`FDAAA 801`), Public Law 110-85, `42 U.S.C. Section 282(j)`.
3. Chan AW, Hrobjartsson A, Haahr MT, Gotzsche PC, Altman DG. Empirical evidence for selective reporting of outcomes in randomized trials: comparison of protocols to published articles. *JAMA*. 2004;291(20):2457-2465. doi:10.1001/jama.291.20.2457
4. Goldacre B, Drysdale H, Dale A, Milosevic I, Slade E, Hartley P, Marston C, Powell-Smith A, Heneghan C, Mahtani KR. COMPare: a prospective cohort study correcting and monitoring 58 misreported trials in real time. *Trials*. 2019;20:118 (`PMC6375128`). doi:10.1186/s13063-019-3173-2
5. Tang E, Ravaud P, Riveros C, Perrodeau E, Dechartres A. Comparison of serious adverse events posted at ClinicalTrials.gov and published in corresponding journal articles. *BMC Med*. 2015;13:189. doi:10.1186/s12916-015-0430-4
6. Schulz KF, Altman DG, Moher D; CONSORT Group. CONSORT 2010 statement: updated guidelines for reporting parallel group randomised trials. *BMJ*. 2010;340:c332. doi:10.1136/bmj.c332
7. Tasneem A, Aberle L, Ananth H, Chakraborty S, Chiswell K, McCourt BJ, Pietrobon R. The Database for Aggregate Analysis of ClinicalTrials.gov (`AACT`) and subsequent regrouping by clinical specialty. *PLoS One*. 2012;7(3):e33677 (`CTTI AACT` Monthly Pipe-Delimited Archives `2017–2026`).
