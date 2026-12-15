# Discrepancies Between Registered and Published Primary Outcomes and Abstract Reporting of Serious Adverse Events in US Randomized Clinical Trials, 2017–2026: A Cross-Sectional Study

**Author:** Jordan R.D. Yettick (ORCID: [0009-0006-9083-3314](https://orcid.org/0009-0006-9083-3314); Correspondence: `jordan@yettibear.com`)  
**Study Cutoff:** December 13, 2026 (`v2.0.0` Archival Release)  
**medRxiv Subject Category:** `Epidemiology`  
**Public Study Observatory & Archives:** [https://trialglass.org](https://trialglass.org) | Code: [https://github.com/yetti-bear/trialglass](https://github.com/yetti-bear/trialglass) | Dataset DOI: [10.5281/zenodo.25184466](https://doi.org/10.5281/zenodo.25184466) | Software DOI: [10.5281/zenodo.25189180](https://doi.org/10.5281/zenodo.25189180)

---

## Key Points

- **Question:** How often do published primary reports of US randomized trials differ from the primary outcome archived before completion, and how often do abstracts omit registry-reported serious adverse events?
- **Findings:** In this cross-sectional study of 7,764 evaluable trial reports, automated screening flagged 25.2% for an undeclared primary outcome discrepancy (33.5% adjusted); among 4,699 primary reports of trials with at least 1 registry-reported serious adverse event, 80.7% of abstracts gave no numeric count.
- **Meaning:** Comparing trial manuscripts with archived pre-completion registry records could help editors, reviewers, and clinicians identify unexplained outcome changes and missing harms data.

---

## Structured Abstract

**Importance:** Differences between a trial's registered and published primary outcomes, and absence of serious adverse event (SAE) counts in abstracts, can mislead clinicians and patients. Manual audits cannot keep pace with completed trials.

**Objective:** To estimate how often published primary reports of US-registered randomized clinical trials (RCTs) differ from the primary outcome archived before completion, and how often abstracts omit registry-reported SAE counts.

**Design, Setting, and Participants:** This cross-sectional study included 8,280 completed RCTs on ClinicalTrials.gov with primary completion from January 5, 2017, and results posted by December 13, 2026, linked to 12,001 publications (5,414 open-access full texts and 6,587 PubMed abstracts). Baseline primary outcomes came from the earliest archived registry snapshot on or before primary completion.

**Main Outcomes and Measures:** Discrepancy between archived and published primary outcomes on 5 elements (domain, measurement, metric, aggregation, and time frame), screened by a language-model extraction pipeline with deterministic quote matching and bipartite co-primary rules; absence of any numeric SAE count in the abstract when the registry recorded at least 1 SAE. Agreement was assessed in 49 COMPare trials and against a blinded language-model reference in 250 sampled census trials.

**Results:** Of 7,764 trials with an evaluable primary report, 1,954 (25.2%; 95% CI, 24.2%–26.1%) were flagged for an undeclared primary outcome discrepancy and 327 (4.2%) for a discrepancy with a pre-completion registry amendment. Against the blinded reference, flags had 69.8% precision (95% CI, 56.5%–80.5%) and 50.0% sensitivity (95% CI, 38.9%–61.1%); the adjusted proportion was 33.5% (95% CI, 28.1%–38.9%). Flag rates rose with registered primary outcomes (13.4% with 1 vs 63.1% with >=3). Among 4,699 primary reports of trials with at least 1 registry SAE, 3,790 abstracts (80.7%; 95% CI, 79.5%–81.8%) gave no numeric SAE count. The median trial had 156 participants at risk (IQR, 62–408) and 2 with SAEs (IQR, 0–23).

**Conclusions and Relevance:** Automated screening flagged 1 in 4 evaluable trial reports as differing from the archived primary outcome, and 4 in 5 abstracts lacked registry SAE counts, supporting routine comparison of manuscripts with archived registry records.

---

## Introduction

Prospective registration of primary outcomes allows clinicians, peer reviewers, and patients to check whether a clinical trial reported what it set out to measure. Under Section 801 of the Food and Drug Administration Amendments Act of 2007 (FDAAA 801) and its implementing Final Rule (42 CFR Part 11, effective January 18, 2017), sponsors of applicable clinical trials must register primary and secondary outcome measures within 21 days after the first participant is enrolled and must post summary results, including structured tables of serious adverse events (SAEs) and all-cause mortality [1–3]. International Committee of Medical Journal Editors (ICMJE) member journals additionally require trial registration before enrollment of the first participant.

Comparisons of trial protocols and registry records with published articles have repeatedly identified discrepancies. Chan et al found that 62% of randomized trials approved by Danish scientific-ethical committees in 1994–1995 had at least 1 primary outcome changed, introduced, or omitted in the subsequent publication [4]. The Oxford COMPare project examined 67 trials published in 5 leading general medical journals in late 2015 and found that 58 (87%) warranted correction letters for outcome misreporting, requiring 1 to 7 hours of manual review per trial [5]. Separately, Tang et al compared 300 trials with posted results on ClinicalTrials.gov against corresponding publications and found frequent omissions or discrepancies in reported SAE counts [6].

Prior investigations relied on manual review of a few dozen to a few hundred trials and typically compared publications with the registry record as it stood at the time of inspection. Because ClinicalTrials.gov entries can be edited after study completion, a contemporaneous registry record may already incorporate post-completion changes. Periodic database archives of ClinicalTrials.gov maintained by the Clinical Trials Transformation Initiative (AACT) make it possible to recover each trial's registered primary outcomes as they stood on or before primary completion [7].

We therefore built an automated screening pipeline that compares published trial reports against the earliest pre-completion archived registry record and summarizes posted registry safety tables, applying it across completed US-registered randomized trials from 2017 through 2026. Our objectives were to estimate the proportion of evaluable primary trial reports flagged as differing from the archived primary outcome, to estimate how often abstracts omit numeric SAE counts when the registry reports at least 1 SAE, and to evaluate classifier agreement against human-adjudicated and blinded language-model reference standards.

---

## Methods

### Study Design, Data Sources, and Cohort Selection

This cross-sectional study followed the STROBE reporting guideline (Supplement eTable 4). We queried ClinicalTrials.gov for completed interventional randomized studies with primary completion on or after January 5, 2017, results first posted between January 5, 2017, and December 13, 2026, and structured primary outcome and adverse event modules (`N = 20,135` trials; Figure 1). Month-only completion dates (`n = 688`, including 1 trial dated December 2016 posting results in window) were evaluated at month end.

Publications were linked via registry result citations, PubMed databank accession links, and derived citations filtered in 2 stages (Supplement eMethods 1). First, bibliographic and PubMed Central (PMC) open-access metadata checks excluded retractions, non-trial article types, and records lacking usable text, leaving 9,779 screened trials (15,269 pairs; maximum 3 publications per trial) plus 4 pre-verified seed census trials (4 pairs; `9,783` candidate trials, `15,273` pairs). Second, a schema-constrained scope classifier excluded 569 protocols, 710 systematic reviews or meta-analyses, 1 COMPare-overlap trial (2 pairs), 10 duplicate links, and 1,502 trials (1,981 substudy pairs) lacking any primary results report. The final census comprised **8,280 trials** linked to **12,001 publications** (8,280 primary reports and 3,721 substudies; 5,414 open-access full texts and 6,587 PubMed abstracts; publication years 1995–2027, reflecting 149 pre-2017 interim/ancillary papers and 5 online-first 2027 issue dates).

![Figure 1. Cohort Selection, Publication Linkage, and Analysis Flow Across the 2017–2026 US Randomized Clinical Trial Census](./figures/fig0_strobe_cohort_flow.svg)

### Pre-Completion Registry Baselines

We queried `118` AACT archive snapshots taken approximately monthly from January 5, 2017, through December 13, 2026 (`100` distinct snapshot dates served as earliest baselines, latest December 1, 2025; Supplement eTable 1). Each trial's baseline primary outcome set came from the earliest protocol-outcome snapshot (`design_outcomes`) on or before primary completion. Of 8,047 census trials with a pre-completion baseline, 4,266 were submitted on or after January 5, 2017, and captured within 45 days (median lag, 27 days; IQR, 17–37 days); 3,781 were left-censored because submission preceded January 5, 2017 (`n = 2,941`) or capture lag exceeded 45 days (`n = 840`). Trials submitted after primary completion were classified as retrospectively registered (`n = 165`), and those lacking a pre-completion snapshot as post-completion archive only (`n = 68`). Primary reports published in a calendar year before primary completion (`n = 294`, including 8 retrospectively registered and 3 post-completion-archive trials) were classified as interim reports, leaving **7,764 evaluable primary reports**.

### Outcome Comparison and Registry Safety Accounting

Archived, current registry, and published primary outcomes were decomposed into Zarin et al's 5 elements [1] (domain, measurement, metric, aggregation, and time frame; CONSORT item 6a/6b [8]) by a schema-constrained language-model extractor (Supplement eMethods 2). Every extracted publication quote matched its source text verbatim (`>= 25` characters; registry fields were stored as structured strings). Co-primary sets were compared via maximal bipartite matching with a similarity floor and `>30%` fixed-landmark time-horizon check (withheld for event-driven survival, composite clinical event, safety, and cumulative follow-up endpoints). Evaluable reports were classified as consistent, differing with a pre-completion registry amendment, or flagged for an undeclared discrepancy.

Registry safety tables and participant milestones were summed with deterministic integer arithmetic (Supplement eMethods 3). Trials with overlapping multi-period groups (`n = 1,356`) or registry mortality anomalies (`n = 7`) were excluded (`1,363` excluded, leaving **6,917 summable census trials**). All-cause deaths came from the separate registry mortality module. Abstracts were screened automatically for any numeric SAE count; this abstract detector was not validated against human review.

### Reference Standards and Statistical Analysis

Primary-outcome screening agreement was assessed against (1) human adjudication in 49 COMPare trials [5] (using historical pre-completion baselines in `compare_49_benchmark_corpus.json`; in the as-run matrix, `NCT01489189` was linked to a 2016 visual-function substudy [`PMID:27523491`], and `NCT01372748` used its primary report [`PMID:26550795`] in the 49-trial benchmark vs its design paper [`PMID:25728722`] in the 14-trial overlay; both `N = 49` and `N = 48` metrics are reported in Table 3 and Supplement eTable 2); and (2) a locked stratified sample of 250 census primary reports (125 full texts, 125 abstracts; `0` COMPare overlap; SHA-256 `33dc6b04...` over comma-joined `NCT:PMID` strings in seeded order) labelled by a blinded language-model adjudicator (`gemini-3.8-flash`). Because the 250-trial reference shared the extractor's model vendor family and 2 matching thresholds were refined after initial inspection while keeping IDs and labels fixed, we report agreement (precision, sensitivity, specificity, negative predictive value [NPV], and Cohen κ).

Proportions carry Wilson 95% CIs. Classifier-adjusted discrepancy prevalence across the 7,764 evaluable trials was estimated from tier-stratified class-specific predictive values via bootstrap (10,000 replicates, seed `20261215`). Post hoc sensitivity analyses reclassified consistent reports with `>30%` numeric time-horizon differences, restricted to single-primary baselines, separated Phase 1 trials (outside FDAAA's applicable trial definition [2]), and treated non-evaluable trials as unflagged.

---

## Results

### Cohort Characteristics and Primary-Outcome Discrepancy Flags

Across the 8,280 census trials (12,001 linked publications), 4,641 (56.1%) were Phase 2 through Phase 4 trials, 612 (7.4%) were Phase 1 or Phase 1/2 trials, 29 (0.4%) were Early Phase 1 trials, and 2,998 (36.2%) had no applicable drug phase (device, behavioral, procedural, or dietary interventions; Table 1). Each trial contributed exactly 1 primary report; 3,721 secondary or substudy publications were not assessed for primary outcome discrepancy. After excluding 516 non-evaluable primary reports (294 pre-completion interim publications, 157 retrospectively registered trials, and 65 trials with post-completion archives only), **7,764 evaluable primary reports** from 7,764 trials remained.

**Table 1. Characteristics of the 2017–2026 US Randomized Clinical Trial Census (`N = 8,280`) and Stratified Primary-Outcome Discrepancy Flag Rates (`n = 7,764` Evaluable Primary Reports)**

| Trial or Report Characteristic | All Census Trials, No. (`%`) (`N = 8,280`) | Evaluable Primary Reports, No. (`n = 7,764`) | Flagged Undeclared Primary Discrepancy, No. (`%`; 95% CI) |
| :--- | ---: | ---: | ---: |
| **Overall cohort** | 8,280 (100.0%) | 7,764 | **1,954 (25.2%; 24.2%–26.1%)** |
| **Publication text source** | | | |
| Open-access full-text PMC XML | 3,347 (40.4%) | 3,159 | 852 (27.0%; 25.5%–28.5%) |
| PubMed structured abstract | 4,933 (59.6%) | 4,605 | 1,102 (23.9%; 22.7%–25.2%) |
| **Baseline archive capture timing** | | | |
| Submitted >= Jan 5, 2017 & captured <= 45 d | 4,266 (51.5%) | 4,164 | 1,065 (25.6%; 24.3%–26.9%) |
| Left-censored (pre-2017 or lag > 45 d) | 3,781 (45.7%) | 3,600 | 889 (24.7%; 23.3%–26.1%) |
| Retrospectively registered or post-completion archive only | 233 (2.8%) | 0 (withheld) | Not applicable |
| **Registered clinical trial phase** | | | |
| Phase 2, 2/3, 3, or 4 | 4,641 (56.1%) | 4,429 | 756 (17.1%; 16.0%–18.2%) |
| Phase 1 or Phase 1/2 | 612 (7.4%) | 569 | 259 (45.5%; 41.5%–49.6%) |
| Early Phase 1 | 29 (0.4%) | 27 | 8 (29.6%; 15.9%–48.5%) |
| Not applicable / non-phase (device, behavioral, other) | 2,998 (36.2%) | 2,739 | 931 (34.0%; 32.2%–35.8%) |
| **Primary report publication year** | | | |
| 2019 or earlier | 1,359 (16.4%) | 1,045 | 239 (22.9%; 20.4%–25.5%) |
| 2020–2022 | 2,994 (36.2%) | 2,907 | 718 (24.7%; 23.2%–26.3%) |
| 2023 or later | 3,927 (47.4%) | 3,812 | 997 (26.2%; 24.8%–27.6%) |
| **Archived baseline primary outcomes, No.** | | | |
| 1 primary outcome | 5,453 (65.9%) | 5,154 | **690 (13.4%; 12.5%–14.3%)** |
| 2 primary outcomes | 1,341 (16.2%) | 1,272 | **420 (33.0%; 30.5%–35.7%)** |
| >= 3 primary outcomes | 1,418 (17.1%) | 1,338 | **844 (63.1%; 60.5%–65.6%)** |

Of the 7,764 evaluable primary reports, **5,483 (70.6%)** were classified as consistent with the archived pre-completion primary outcome, **327 (4.2%)** differed from the initial baseline but matched a pre-completion registry amendment, and **1,954 (25.2%; 95% CI, 24.2%–26.1%)** were flagged for an undeclared primary outcome discrepancy (Table 2; combined discrepancy including pre-completion amendments: 2,281 [29.4%; 95% CI, 28.4%–30.4%]). Flag rates were similar between full-text articles (27.0%) and abstracts (23.9%) and between non–left-censored (25.6%) and left-censored baselines (24.7%), but rose nearly 5-fold across registered primary outcome multiplicity—from **13.4%** (690/5,154) for single-primary registrations to **33.0%** (420/1,272) for 2 registered primaries and **63.1%** (844/1,338) for 3 or more registered primaries—and were higher in Phase 1 or Phase 1/2 trials (45.5%) than in Phase 2–4 trials (17.1%).

Among the 5,483 consistent reports, 1,267 (23.1%) carried a time-horizon exemption for event-driven, composite, safety, or cumulative follow-up outcomes; reclassifying consistent reports whose numeric baseline and published time horizons differed by more than 30% increased the flagged proportion to **28.5%** (2,213/7,764; tagged subset) or **30.3%** (2,353/7,764; all consistent reports). Counting all 516 non-evaluable census trials as unflagged yielded a conservative lower bound of **23.6%** (1,954/8,280).

**Table 2. Primary-Outcome Classification Across 8,280 Census Trials (`12,001` Linked Publications) and Sensitivity Analyses**

| Classification or Analytic Estimator | Open-Access Full-Text XML | PubMed Abstract | Census Count | Proportion (95% CI) |
| :--- | ---: | ---: | ---: | ---: |
| **Evaluable primary trial reports (`n = 7,764`)** | | | | **% of 7,764 Evaluable** |
| Consistent with archived pre-completion baseline | 2,135 | 3,348 | 5,483 | 70.6% (69.6%–71.6%) |
| Differs from initial baseline; matches pre-completion amendment | 172 | 155 | 327 | 4.2% (3.8%–4.7%) |
| **Flagged undeclared primary outcome discrepancy (headline)** | **852** | **1,102** | **1,954** | **25.2% (24.2%–26.1%)** |
| **Non-evaluable primary reports (`n = 516`, withheld from scoring)** | | | | **% of 8,280 Trials** |
| Pre-completion interim or ancillary primary publication | 109 | 185 | 294 | 3.6% (3.2%–4.0%) |
| Retrospectively registered after primary completion | 49 | 108 | 157 | 1.9% (1.6%–2.2%) |
| Post-completion registry archive only (no pre-completion snapshot) | 30 | 35 | 65 | 0.8% (0.6%–1.0%) |
| **Secondary or substudy publications (`n = 3,721`, not scored)** | 2,067 | 1,654 | 3,721 | 31.0% of 12,001 pairs |
| **Sensitivity & bias-adjusted primary discrepancy estimates** | | | | **Estimate (95% CI)** |
| Combined undeclared + pre-completion amended (`2,281 / 7,764`) | 1,024 | 1,257 | 2,281 | 29.4% (28.4%–30.4%) |
| Class-specific predictive-value adjusted (tier-stratified bootstrap) | — | — | — | **33.5% (28.1%–38.9%)** |
| Reclassifying tagged horizon-exempt consistent pairs differing > 30% | — | — | 2,213 | 28.5% (27.5%–29.5%) |
| Reclassifying all consistent pairs with numeric horizons differing > 30% | — | — | 2,353 | 30.3% (29.3%–31.3%) |
| Restricted to single archived primary outcome (`690 / 5,154`) | 293 | 397 | 690 | 13.4% (12.5%–14.3%) |
| All-census-trial floor treating 516 non-evaluable trials as unflagged | 852 | 1,102 | 1,954 | 23.6% (22.7%–24.5%) |

### Classifier Agreement With Reference Standards

Table 3 reports agreement under both the headline undeclared-discrepancy definition (`RED` only) and the combined baseline-difference definition (`RED` plus pre-completion amendments; Supplement eFigure 1). In the 232 scored census trials with pre-completion baselines (reference-positive proportion, 31.9% [74/232]), the headline `RED`-only screen achieved **69.8% precision** (95% CI, 56.5%–80.5%), **50.0% sensitivity** (95% CI, 38.9%–61.1%), **89.9% specificity** (95% CI, 84.2%–93.7%), **79.3% NPV** (95% CI, 72.8%–84.6%), and **Cohen κ = 0.43** (moderate agreement). Accounting for false positives and false negatives against the blinded reference via tier-stratified predictive values yielded an adjusted discrepancy estimate of **33.5% (95% CI, 28.1%–38.9%)**.

Against human adjudication in the 49-trial COMPare benchmark using historical pre-completion baselines (Tier 1), precision was **87.5%** (7/8; 95% CI, 52.9%–97.8%) and sensitivity was **63.6%** (7/11; 95% CI, 35.4%–84.8%); excluding the single trial mislinked to a 2016 visual-function substudy (`NCT01489189`, `N = 48`) yielded **100.0% precision** (7/7; 95% CI, 64.6%–100.0%) and **63.6% sensitivity** (7/11). Replacing pre-completion baselines with post-2022 registry snapshots alone (Tier 2) reduced sensitivity to **45.5%** (5/11) and precision to **55.6%** (5/9), confirming that post-completion registry edits obscure historical discrepancies.

**Table 3. Agreement of Automated Primary-Outcome Screening With a Blinded Language-Model Reference (`N = 250` Locked Census Sample) and Human Adjudication (`N = 49` COMPare Benchmark)**

| Evaluation Sample & Positive Definition | `N` | `TP` | `FP` | `TN` | `FN` | Precision, `%` (95% CI) | Sensitivity, `%` (95% CI) | Specificity, `%` (95% CI) | NPV, `%` | κ |
| :--- | --: | --: | --: | --: | --: | ---: | ---: | ---: | ---: | --: |
| **Locked census vs blinded LLM ref — Headline `RED`-only** | | | | | | | | | | |
| Scored pre-completion baseline subset | 232 | 37 | 16 | 142 | 37 | **69.8 (56.5–80.5)** | **50.0 (38.9–61.1)** | 89.9 (84.2–93.7) | 79.3 | 0.43 |
| All sampled census primary reports | 250 | 37 | 16 | 155 | 42 | **69.8 (56.5–80.5)** | **46.8 (36.2–57.7)** | 90.6 (85.3–94.2) | 78.7 | 0.41 |
| Full-text PMC XML subset (scored) | 115 | 20 | 9 | 65 | 21 | 69.0 (50.8–82.7) | 48.8 (34.3–63.5) | 87.8 (78.5–93.5) | 75.6 | 0.39 |
| PubMed abstract subset (scored) | 117 | 17 | 7 | 77 | 16 | 70.8 (50.8–85.1) | 51.5 (35.2–67.5) | 91.7 (83.8–95.9) | 82.8 | 0.47 |
| **Locked census vs blinded LLM ref — `RED` + Amended** | | | | | | | | | | |
| Scored pre-completion baseline subset | 232 | 42 | 18 | 140 | 32 | 70.0 (57.5–80.1) | 56.8 (45.4–67.4) | 88.6 (82.7–92.7) | 81.4 | 0.48 |
| All sampled census primary reports | 250 | 42 | 18 | 153 | 37 | 70.0 (57.5–80.1) | 53.2 (42.3–63.8) | 89.5 (84.0–93.2) | 80.5 | 0.46 |
| **Human-adjudicated Oxford COMPare benchmark** | | | | | | | | | | |
| Tier 1 (archival baseline), all trials as-run | 49 | 7 | 1 | 37 | 4 | **87.5 (52.9–97.8)** | **63.6 (35.4–84.8)** | 97.4 (86.5–99.5) | 90.2 | 0.68 |
| Tier 1 (archival baseline), excl. mislinked substudy | 48 | 7 | 0 | 37 | 4 | **100.0 (64.6–100.0)** | **63.6 (35.4–84.8)** | 100.0 (90.6–100.0) | 90.2 | 0.73 |
| Tier 1 (archival baseline), full-text XML subset | 15 | 2 | 1 | 11 | 1 | 66.7 (20.8–93.9) | 66.7 (20.8–93.9) | 91.7 (64.6–98.5) | 91.7 | 0.58 |
| Tier 2 (post-2022 registry snapshot only) | 49 | 5 | 4 | 34 | 6 | 55.6 (26.7–81.1) | 45.5 (21.3–72.0) | 89.5 (75.9–95.8) | 85.0 | 0.37 |

### Registry Safety Distributions and Abstract SAE Reporting

Among **6,917 census trials** with summable, non-overlapping registry safety tables, the median trial enrolled **156 participants at risk (IQR, 62–408)**, of whom a median of **2 participants (IQR, 0–23)** experienced at least 1 SAE and a median of **0 (IQR, 0–4)** died from any cause (Table 4); 3,986 trials (57.6%) reported at least 1 participant with an SAE and 2,683 (38.8%) reported at least 1 all-cause death (893 census trials recorded more all-cause deaths than SAE participants because sponsors often report fatal disease events exclusively in the all-cause mortality module). Although summed safety tables encompassed 9,191,731 participants at risk (420,449 with SAEs and 229,010 all-cause deaths), sums were heavily skewed by large population and cluster-randomized trials: 36 census trials enrolling 10,000 or more participants with 0 reported SAEs accounted for 5,005,015 participants (54.5%; excluding 74 census trials with >=10,000 participants left 6,843 trials with 2,840,893 participants at risk, 310,222 with SAEs, and 197,392 all-cause deaths).

Among **4,699 post-completion census primary reports** of trials whose registry safety table recorded at least 1 SAE, automated screening detected **no numeric SAE count in 3,790 abstracts (80.7%; 95% CI, 79.5%–81.8%)**—including 86.2% (1,590/1,844) in the open-access full-text subset and 77.1% (2,200/2,855) in the PubMed abstract subset (Table 4; Supplement eFigure 2). Across all 7,986 post-completion census primary abstracts (including 3,287 trials whose registry reported 0 SAEs), the corresponding proportion was 47.5% (3,790/7,986).

**Table 4. Registry Serious Adverse Event and All-Cause Mortality Distributions (`n = 6,917` Census Trials) and Automated Abstract SAE-Count Absence**

| Safety Measure or Abstract-Screening Stratum | Trial or Report Count | Summary Value or Proportion (95% CI) |
| :--- | ---: | ---: |
| **Per-trial registry safety distribution (summable census trials)** | **6,917 trials** | **Median (IQR) [Range / Sum]** |
| Participants at risk in safety table | 6,917 | **156 (62–408)** [0 to 2,905,455; sum 9,191,731] |
| Participants with >= 1 serious adverse event | 6,917 | **2 (0–23)** [0 to 26,174; sum 420,449] |
| All-cause deaths (separate registry mortality module) | 6,917 | **0 (0–4)** [0 to 6,654; sum 229,010] |
| Trials reporting >= 1 participant with an SAE | 3,986 / 6,917 | 57.6% (56.5%–58.8%) |
| Trials reporting >= 1 all-cause death | 2,683 / 6,917 | 38.8% (37.6%–39.9%) |
| Sensitivity sum excluding 74 trials with >= 10,000 at risk | 6,843 trials | 2,840,893 at risk; 310,222 w/ SAEs; 197,392 deaths |
| **Automated screen: no numeric SAE count in published abstract** | **No. Absent / Denom.** | **% Absent (95% Wilson CI)** |
| **Post-completion census primaries with registry SAE >= 1 (primary)** | **3,790 / 4,699** | **80.7% (79.5%–81.8%)** |
| — Open-access full-text PMC XML subset (registry SAE >= 1) | 1,590 / 1,844 | 86.2% (84.6%–87.7%) |
| — PubMed abstract subset (registry SAE >= 1) | 2,200 / 2,855 | 77.1% (75.5%–78.6%) |
| All post-completion census primaries (incl. 3,287 with 0 registry SAEs) | 3,790 / 7,986 | 47.5% (46.4%–48.6%) |
| Trial-level census (SAE >= 1): every linked publication lacks abstract count | 3,806 / 4,879 | 78.0% (76.8%–79.1%) |

---

## Discussion

In this cross-sectional study of 8,280 completed randomized clinical trials with results posted on ClinicalTrials.gov between 2017 and 2026, automated screening flagged 1 in 4 evaluable published primary reports (25.2%) as differing from the primary outcome archived before trial completion, without an archived pre-completion registry amendment to account for the difference. After adjustment for classifier agreement against a blinded reference standard, the estimated proportion was approximately one-third (33.5%). Separately, among trials whose federal registry safety table reported at least 1 serious adverse event, approximately 4 in 5 published primary-report abstracts (80.7%) contained no numeric SAE count.

### Comparison With Previous Studies

Our unadjusted flagged proportion is lower than the 62% of trials with at least 1 changed, introduced, or omitted primary outcome reported by Chan et al in 2004 [4], and lower than the 87% of trials in the 2015 COMPare cohort that required correction letters [5]. These figures measure different quantities. Chan et al compared full ethics-committee protocols with publications for trials approved in 1994–1995, prior to mandatory public registration, and counted any primary outcome changed, added, or omitted. COMPare manually assessed all prespecified primary and secondary outcomes across 67 trials in 5 high-impact general medical journals and found that 76.3% of individual primary outcomes were correctly reported. By contrast, our pipeline screened only primary outcomes, compared manuscripts exclusively against archived registry entries, and operated with moderate sensitivity (50.0% against the blinded reference), missing roughly half of reference-identified discrepancies while achieving 89.9% specificity. Our unadjusted 25.2% flag rate therefore represents an automated screening signal across a decade-wide federal census rather than a direct manual audit rate, whereas the predictive-value adjusted estimate (33.5%) aligns closely with prior primary-outcome discrepancy rates.

For harms reporting, Tang et al sampled 300 trials with results on ClinicalTrials.gov; among 139 trials with a matching publication, SAE counts differed between registry and article in 32%, 16% of articles omitted total SAEs per arm, and 13% did not mention SAEs anywhere in the full text [6]. Our 80.7% finding applies specifically to published abstracts rather than full texts. Journal abstracts face strict word limits, and detailed adverse-event tables frequently appear in the article body or online supplement. Nevertheless, clinicians, systematic reviewers screening titles and abstracts, and readers without subscription access often rely on the PubMed abstract alone, making the absence of any numeric SAE count in 4 of 5 abstracts of trials with documented SAEs clinically consequential.

### Interpretation

An automated discrepancy flag is not proof of selective outcome reporting. Flagged reports include transparent changes explained in the manuscript text or statistical analysis plan (such as the Adaptive COVID-19 Treatment Trial [`NCT04280705`], whose primary outcome was updated from day-15 ordinal clinical status to time to recovery before unblinding and captured as a pre-completion registry amendment), as well as clinical paraphrases that lexical and structural matching rules fail to reconcile. Notably, the nearly 5-fold gradient in flag rates across baseline outcome multiplicity (13.4% with 1 registered primary outcome vs 63.1% with 3 or more) indicates that multi-outcome registrations—where articles often foreground a subset of co-primary or domain-grouped measures—contribute substantially to automated flags. Higher flag rates in Phase 1 and Phase 1/2 trials (45.5% vs 17.1% in Phase 2–4 trials) also likely reflect exploratory endpoint listing in early-phase studies that fall outside FDAAA's applicable clinical trial mandate [2]. Conversely, withholding time-horizon comparisons on 23.1% of consistent reports and classifying 59.6% of trials from abstracts alone mean that subtle horizon shifts and full-text-only discrepancies were underdetected; reclassifying consistent reports with numeric time-horizon differences exceeding 30% raised the unadjusted flag rate to 28.5%–30.3%.

### Implications

For journal editors and peer reviewers, these findings support a practical workflow check: compare a submitted trial manuscript's primary outcome against the registry record as it stood *before* primary completion—not merely the current registry page—and ensure that any modification is explicitly disclosed and justified in accordance with CONSORT item 6b [8]. For trial registries and regulators, the 18-percentage-point drop in COMPare sensitivity when relying on post-2022 snapshots instead of pre-completion baselines underscores the scientific value of preserving easily queryable longitudinal registry snapshots. For clinicians, guideline panels, and trial volunteers whose participation generates clinical evidence, summarizing total serious adverse events numerically in the abstract alongside primary efficacy results would improve balanced communication of benefits and harms.

### Limitations

This study has 7 principal limitations. First, the 250-trial census validation sample was labelled by a language model (`gemini-3.8-flash`) from the same vendor family as the extraction model (`gemini-4-hydrogen`) using shared text windows rather than independent human reviewers, and 2 deterministic matching thresholds (the measurement-similarity floor and fixed-landmark horizon rule) were refined after initial sample inspection while keeping sample membership and reference labels fixed. Agreement metrics in Table 3 are therefore in-sample relative to threshold tuning and require confirmation by blinded multi-rater human review. Second, the 49-trial human COMPare benchmark used historical pre-2017 baselines rather than monthly AACT archives and contained 1 substudy mislinkage (`NCT01489189`, addressed in our `N = 48` sensitivity check). Third, 59.9% of evaluable primary reports (4,605/7,764) were screened from PubMed abstracts alone, and the pipeline does not determine whether the full text or statistical analysis plan explains an outcome change. Fourth, 3,781 pre-completion baselines were left-censored (submitted before January 5, 2017, or first archived >45 days after submission), preventing detection of early post-registration edits predating the first snapshot. Fifth, the automated detector for numeric SAE counts in abstracts was not validated against human chart review. Sixth, the census was restricted to completed trials that posted structured results on ClinicalTrials.gov, which may differ systematically from unpublished or unreported trials. Seventh, summed registry participant totals are dominated by a few dozen very large cluster or population trials and must not be interpreted as patient-level incidence rates.

### Conclusions

In this cross-sectional study of completed US randomized clinical trials from 2017 through 2026, automated comparison against archived pre-completion registry snapshots flagged approximately 1 in 4 evaluable primary reports for an unexplained primary outcome discrepancy, and 4 in 5 abstracts of trials with registry-reported serious adverse events contained no numeric SAE count. Although automated flags represent screening signals requiring human verification, they demonstrate that routine, large-scale comparison of trial publications with archived registry records is feasible and can strengthen editorial, peer-review, and clinical scrutiny.

---

## Declarations

- **Ethical Oversight:** This study analyzed exclusively publicly available, aggregate, study-level trial registry records and published biomedical literature from ClinicalTrials.gov, CTTI AACT, and NIH NLM PubMed/PubMed Central. It involved no human participants and no identifiable private information and therefore did not constitute human subjects research under 45 CFR 46.102; institutional review board review and informed consent were not required.
- **Funding Statement:** This study received no external grant, pharmaceutical, biotechnology, contract-research-organization, or medical-device funding. Cloud computing credits for batch data processing were provided as in-kind developer support under a Google Cloud promotional program; Google had no role in the design and conduct of the study; collection, management, analysis, and interpretation of the data; preparation, review, or approval of the manuscript; or decision to submit the manuscript for publication.
- **Competing Interests:** Jordan R.D. Yettick developed the open-source TrialGlass software and public observatory ([https://trialglass.org](https://trialglass.org)) and may receive revenue from commercial dual-licensing of the software to for-profit organizations; executable code is openly licensed under `AGPL-3.0-only` and compilation data under `CC-BY-NC-4.0` at no cost for academic, clinical, educational, and non-commercial use. No financial relationships with clinical trial sponsors exist.
- **AI-Assisted Extraction, Reference Adjudication, and Verification Disclosure:** In accordance with ICMJE recommendations, Vertex AI Batch language models (`gemini-3.5-flash-lite` for Stage A publication-scope filtering and secondary extraction; `gemini-4-hydrogen` with `gemini-4-neon` boundary tie-breaking at `temperature = 0.0` for Stage B 5-element endpoint and safety-mention extraction; and blinded `gemini-3.8-flash` for the `N = 250` reference labels in `heldout_250_adjudication.csv`; run December 2026; Supplement eMethods 2) were used under deterministic Python substring verification (`>= 25` characters for publication quotes) and deterministic integer arithmetic (`0%` language-model arithmetic). Coding and manuscript auditing also used Claude and Gemini assistants. The author verified all analyses and assumes full responsibility for the integrity and accuracy of the work.
- **Data and Code Availability:** Reproducible pipeline and web observatory source code (`AGPL-3.0-only`, Zenodo Software DOI [10.5281/zenodo.25189180](https://doi.org/10.5281/zenodo.25189180)) and the full compilation dataset (`modern_compare_10000.jsonl.br` and `heldout_250_adjudication.csv`, `CC-BY-NC-4.0`, Zenodo Dataset DOI [10.5281/zenodo.25184466](https://doi.org/10.5281/zenodo.25184466)) are publicly archived at [https://github.com/yetti-bear/trialglass](https://github.com/yetti-bear/trialglass) and [https://trialglass.org](https://trialglass.org). To support full benchmark reproducibility, the archived compilation file contains `8,294` total indexed trials (`8,280` 2017–2026 census trials plus `14` isolated development-set trials) and `12,017` total trial-publication records (`12,001` census records plus `16` development-set records, comprising `5,430` open-access full-text PMC XML records [`5,414` census] and `6,587` PubMed abstract records), alongside all 49 COMPare benchmark inputs in `trialglass/data_corpus/seed_chunks/compare_49_benchmark_corpus.json.part00.br`.

---

## References

1. Zarin DA, Tse T, Williams RJ, Califf RM, Ide NC. The ClinicalTrials.gov results database — update and key issues. *N Engl J Med*. 2011;364(9):852-860. doi:10.1056/NEJMsa1012065
2. Zarin DA, Tse T, Williams RJ, Carr S. Trial reporting in ClinicalTrials.gov — the final rule. *N Engl J Med*. 2016;375(20):1998-2004. doi:10.1056/NEJMsr1611785
3. U.S. Food and Drug Administration Amendments Act of 2007 (FDAAA 801), Public Law 110-85, 42 U.S.C. Section 282(j); Clinical Trials Registration and Results Information Submission, 42 CFR Part 11 (2017).
4. Chan AW, Hrobjartsson A, Haahr MT, Gotzsche PC, Altman DG. Empirical evidence for selective reporting of outcomes in randomized trials: comparison of protocols to published articles. *JAMA*. 2004;291(20):2457-2465. doi:10.1001/jama.291.20.2457
5. Goldacre B, Drysdale H, Dale A, Milosevic I, Slade E, Hartley P, Marston C, Powell-Smith A, Heneghan C, Mahtani KR. COMPare: a prospective cohort study correcting and monitoring 58 misreported trials in real time. *Trials*. 2019;20:118. doi:10.1186/s13063-019-3173-2
6. Tang E, Ravaud P, Riveros C, Perrodeau E, Dechartres A. Comparison of serious adverse events posted at ClinicalTrials.gov and published in corresponding journal articles. *BMC Med*. 2015;13:189. doi:10.1186/s12916-015-0430-4
7. Tasneem A, Aberle L, Ananth H, Chakraborty S, Chiswell K, McCourt BJ, Pietrobon R. The Database for Aggregate Analysis of ClinicalTrials.gov (AACT) and subsequent regrouping by clinical specialty. *PLoS One*. 2012;7(3):e33677. doi:10.1371/journal.pone.0033677
8. Schulz KF, Altman DG, Moher D; CONSORT Group. CONSORT 2010 statement: updated guidelines for reporting parallel group randomised trials. *BMJ*. 2010;340:c332. doi:10.1136/bmj.c332
