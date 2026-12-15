---
title: 'TrialGlass: Zero-Server k-Anonymous Static Sharding, Exact Substring CONSORT Quote Verification, and Two-Phase W3C CSP Air-Gapped Peer Review for Clinical Trial Registries'
tags:
  - Python
  - TypeScript
  - clinical trials
  - CONSORT
  - ClinicalTrials.gov
  - research integrity
  - WebExtensions
  - privacy
authors:
  - name: Jordan R.D. Yettick
    orcid: 0009-0006-9083-3314
    affiliation: 1
affiliations:
  - name: TrialGlass Research Initiative, United States
    index: 1
date: 15 June 2027
bibliography: paper.bib
---

<!-- SUBMISSION SCHEDULE NOTE (B12): Draft prepared for Journal of Open Source Software (JOSS) submission >= 6 months post-v2.0.0 public release (June 2027+) once open-source commit history and community issue/PR maturity criteria are satisfied. -->

# Summary

Comparing published randomized clinical trial (RCT) reports against pre-completion protocol endpoints (`design_outcomes.txt`) and structured Serious Adverse Event (SAE) tables in `ClinicalTrials.gov` [@zarin2011clinicaltrials; @zarin2016finalrule] and Clinical Trials Transformation Initiative (`CTTI AACT`) archives [@tasneem2012aact] is vital to evidence-based medicine and journal peer review [@chan2004empirical; @goldacre2019compare; @tang2015comparison]. `TrialGlass` (`v2.0.0`, `https://trialglass.org`) is an open-source (`AGPL-3.0-only`) Python and TypeScript software suite providing: (1) deterministic compilation of `8,294` completed RCTs (`8,280` in the `2017–2026` U.S. federal census across `118` `CTTI AACT` archive snapshots [`100` distinct earliest baseline dates]; `12,017` publications: `5,430` full-text PMC JATS XML and `6,587` PubMed XML records) into **`8,192` 4 KiB-padded 12-bit SHA-256 prefix-bucketed Brotli static shards**; (2) an **exact source-text substring quote verifier (`>= 25` chars for publication quotes; structured strings for registry outcome slots), Hungarian maximal bipartite co-primary matcher, and deterministic integer SAE auditor**; (3) a **Two-Phase W3C Content-Security-Policy (`connect-src 'none'; form-action 'none';`) + dedicated Worker HTTP CSP client-side PDF air-gap**; and (4) a **zero-Referer Manifest V3 WebExtension** (`/badge_index.json.br`) across 23 biomedical hosts.

# Statement of Need

Existing compliance trackers [@devito2020compliance] evaluate statutory reporting deadlines rather than semantic endpoint changes or per-arm SAE tables, whereas manual protocol audits such as Oxford COMPare [@goldacre2019compare] require `1 to 7 hours` of human curation per trial. `TrialGlass` provides an offline-reproducible (`0` clean-clone byte drift), zero-server software architecture operating at `$0.00/month` static hosting cost with zero user accounts or telemetry.

# State of the Field

Prior clinical-trial transparency tools address distinct segments of the reporting pipeline: statutory compliance trackers such as *FDAAA TrialsTracker* [@devito2020compliance] monitor whether results were posted within 12 months of primary completion without auditing semantic endpoint fidelity or adverse-event tables, whereas protocol-to-publication studies such as Oxford COMPare [@goldacre2019compare] and Tang et al. [@tang2015comparison] rely on manual chart abstraction (`1 to 7 hours` per trial). Existing browser citation extensions surface post-publication commentary rather than automated longitudinal diffs against archived pre-completion `CTTI AACT` `design_outcomes.txt` snapshots and posted `resultsSection.adverseEventsModule` integer tables.

# Software Architecture and Verification Invariants

- **Longitudinal AACT Warehouse, Hungarian Co-Primary Matcher & Integer SAE Guards (`trialglass/pipeline/`, `trialglass/cloud/`):** Joins `118` `CTTI AACT` `design_outcomes.txt` archive snapshots (`2017–2026`), `milestones.txt` Period-1 `STARTED` denominators, and `drop_withdrawals.txt` mortality tables with NIH NLM AWS S3 `pmc-oa-opendata` per-article license metadata (`B6` cleanroom retaining `<= 300`-char verbatim quotes on non-`CC-BY`/`CC0` articles). Co-primary endpoint sets are compared via exact `O(n^3)` Kuhn-Munkres maximal bipartite assignment over pre-thresholded pairs [@zarin2011clinicaltrials; @schulz2010consort] (`87.5%` precision on `N = 49` human-adjudicated COMPare dev trials [`100.0%` on `N = 48`]; `70.0%` precision and `53.2%` sensitivity in locked-sample agreement against a blinded `gemini-3.8-flash` COMPare-rubric LLM reference across `N = 250` census pairs).
- **Epoch-Bound Static Shards, Two-Phase + Worker CSP Air-Gap & Zero-Referer MV3 Extension (`trialglass/web/`, `trialglass/extension/`):** Emits `4,096` `/pub_shard/` (`median = 14` keys/bucket) and `4,096` `/reg_shard/` buckets with cryptographic `dataset_epoch` envelope validation, content-hashed JS/MJS assets, rendered `PDF.js` NCT confirmation, linear-time slice capping, closed Shadow DOM badges, and background-worker `/badge_index.json.br` caching (`0` host-page `Origin`/`Referer` headers).

# Research Impact Statement

`TrialGlass` powers the 10-year (`2017–2026`) U.S. Federal Randomized Trial Census (`8,280` census RCTs, `12,017` indexed publications) and provides live zero-server static verification at `https://trialglass.org` alongside a reproducible offline clean-clone test suite (`pytest` + headless Chromium Playwright) enabling meta-researchers, systematic reviewers, and journal editors to screen primary-outcome discrepancies and posted serious adverse events without running backend infrastructure.

# AI Usage Disclosure

Corpus assembly used Vertex AI Batch models (`gemini-3.5-flash-lite`, `gemini-4-hydrogen`, `gemini-4-neon` for schema-constrained extraction; blinded `gemini-3.8-flash` for locked-sample `N = 250` COMPare-rubric LLM-reference labels), gated by deterministic Python `verify_byte_exact_quote(min_len=25)` on extracted publication quotes and deterministic integer arithmetic (`0%` LLM math). Software engineering and adversarial code audits utilized Claude and Gemini coding assistants; all code, tests, and empirical outputs were verified by the author.

# References
