# Peer-Reviewed Journal Cover Letters (`TrialGlass™` `v2.0.0` — 2017–2026 Federal Randomized Trial Census)

---

## Letter A — Flagship `$0`-APC Clinical Meta-Research Venues (*JAMA Internal Medicine* / *Annals of Internal Medicine* / *Journal of Clinical Epidemiology*)

**Date:** December 2026  
**To:** The Editors  
**Re:** Original Investigation Submission — *Longitudinal Outcome-Switching and Serious-Adverse-Event Auditing Across the 2017–2026 U.S. Federal Randomized Trial Census*

Dear Editors,

Please consider our original meta-epidemiological investigation, *"Longitudinal Outcome-Switching and Serious-Adverse-Event Auditing Across the 2017–2026 U.S. Federal Randomized Trial Census,"* for publication as an Original Investigation.

In 2019, the Oxford COMPare study (Goldacre et al., *Trials* 2019; 20:118) audited 67 randomized trials (`49` `ClinicalTrials.gov` `NCT`-linked trials; `1 to 7 hours` of manual curation per trial) across five leading journals and documented pervasive undeclared outcome switching, while Tang et al. (*BMC Medicine* 2015; 13:189) documented incomplete journal reporting of Serious Adverse Events (SAEs) posted on `ClinicalTrials.gov`. However, manual curation could not scale continuously across tens of thousands of completed trials.

Here we report a 10-year longitudinal census (`2017-01-05` through `2026-12-13`) spanning all `20,135` completed randomized interventional trials on `ClinicalTrials.gov` with posted `adverseEventsModule` tables, linking **`8,280` census RCTs** (`8,294` total indexed RCTs including isolated reference cohorts; **`12,017` audited trial publications**: `5,430` full-text Open-Access PMC JATS XML articles and `6,587` structured NLM PubMed XML abstracts) against **`118` monthly `CTTI AACT` `design_outcomes.txt` archives (`2017–2026`)**, `milestones.txt` Period-1 `STARTED` denominators, and `drop_withdrawals.txt` mortality records:

1. **Human-Adjudicated Oxford COMPare Dev Benchmark (`N = 49`) & Out-of-Sample Blinded `gemini-3.8-flash` LLM-Reference Agreement (`N = 250`):** Keeping all `49` COMPare (`2015–2016`) trials strictly isolated from the `2017–2026` census denominator, primary-discrepancy detection achieved **`87.5%` precision / `63.6%` recall** on Tier-1 COMPare archival baselines (vs. `45.5%` recall on Tier-2 post-2022 registry-only snapshots). On a locked stratified out-of-sample census sample (`N = 250`, `125` Full-Text JATS + `125` PubMed XML) compared against a blinded `gemini-3.8-flash` COMPare-rubric LLM reference, pipeline-vs-LLM-reference agreement was **`70.0%` precision (`95% Wilson CI 57.5–80.1%`)** and **`53.2%` recall (`95% CI 42.3–63.8%`)**, backed by **`48,068 / 48,068` (`100.0%`)** byte-exact SHA-256 quote verifications (`>= 25` chars) and `100%` integer SAE accounting.
2. **Decade Census Automated Screening Findings:** Among `7,764` evaluated post-completion `PRIMARY` census pairs with pre-completion baselines (of `12,001` census pairs, excluding `3,721` substudy, `294` pre-completion, `157` retrospective-registration, and `65` unarchived-baseline pairs), **`1,954` (`25.2%` unadjusted)** were flagged for primary-endpoint discrepancy, and **`6,456 / 12,017` (`53.7%`)** omitted numeric SAE participant counts from the published abstract across `6,931` validated non-overlapping safety tables (`9,230,286` participants at risk incl. cluster RCTs, `425,441` participants with SAEs, and `230,640` deaths).
3. **Zero-Server Confidential Peer-Review Infrastructure:** Alongside the open compilation dataset, we deploy a zero-server observatory (`https://trialglass.org`) featuring a Two-Phase W3C Content-Security-Policy (`connect-src 'none'; worker-src 'none'; form-action 'none';`) + dedicated Worker CSP browser tool enabling journal peer reviewers to compare confidential manuscripts against pre-completion `CTTI AACT` `v_baseline` records locally in RAM with zero post-seal network egress.

**ICMJE Preprint, AI-Use, Media Embargo & Ethics Disclosures:**
- This manuscript is original, is not under consideration elsewhere, and has been deposited as a preprint on *medRxiv* (`DOI: <INSERT_MEDRXIV_DOI>`). Reproducible code (`AGPL-3.0-only`, Zenodo Software DOI `10.5281/zenodo.25189180`), compilation data (`CC-BY-NC-4.0`, Zenodo Dataset DOI `10.5281/zenodo.25184466`), and `heldout_250_adjudication.csv` are publicly archived at `https://github.com/yetti-bear/trialglass`.
- **AI-Use Disclosure:** Four Vertex AI Batch models (`gemini-3.5-flash-lite`, `gemini-4-hydrogen`, `gemini-4-neon` for extraction; blinded `gemini-3.8-flash` for `N = 250` LLM-reference adjudication) were gated 100% by deterministic Python byte-exact quote verification (`0%` unverified quotes) and deterministic integer arithmetic (`0%` LLM math), as detailed in Methods and Declarations.
- **Media Embargo Attestation:** Zero mainstream press releases or media pitches have been distributed, and we commit strictly to your pre-publication press embargo policy.
- Only public, aggregate federal registry and literature records were analyzed (`45 CFR § 46.104` IRB-exempt). Independent research with zero pharmaceutical, biotechnology, CRO, or device funding.

Sincerely,

**Jordan R.D. Yettick**  
Creator, `TrialGlass™` Research Initiative  
ORCID: `https://orcid.org/0009-0006-9083-3314` | Email: `jordan@yettibear.com`  
Observatory: `https://trialglass.org` | Repository: `https://github.com/yetti-bear/trialglass`
