# *medRxiv* & `$0`-APC Peer-Reviewed Journal Submission Guide (`TrialGlass™` `v2.0.0`)

**Manuscript Title:** *Longitudinal Outcome-Switching and Serious-Adverse-Event Auditing Across the 2017–2026 U.S. Federal Randomized Trial Census (`TrialGlass™` v2.0.0)*  
**Corresponding Author:** Jordan R.D. Yettick (`jordan@yettibear.com` | ORCID `0009-0006-9083-3314`)

---

## 1. *medRxiv* Preprint Deposit Checklist (`https://submit.medrxiv.org/` — `$0` Fee)

Upload [`MANUSCRIPT_PREPRINT.pdf`](../MANUSCRIPT_PREPRINT.pdf) using these portal entries:

- **Article Type:** `New Results` (Meta-epidemiological / Clinical-Trial Transparency Census)
- **Subject Area (Single Primary Category Required by *medRxiv*):** `Health Informatics`
- **Author Sign-In:** Authenticate with your public **ORCID iD (`0009-0006-9083-3314`)** (`jordan@yettibear.com`).
- **Clinical Trial Registration Question (*"Is this manuscript reporting the results of a prospective clinical trial?"*):** Select **`No — This is a retrospective meta-epidemiological census of 8,280 completed 2017-2026 randomized trials (8,294 total indexed trials), not a new clinical trial enrolling human participants.`**
- **Ethics / IRB Declaration (Copy-Paste Verbatim):**
  > This study is a secondary meta-epidemiological census exclusively analyzing publicly available, de-identified aggregate study-level protocol records, summary adverse-event tables, and published biomedical literature from U.S. federal repositories (`ClinicalTrials.gov`, `NIH NLM PubMed`, `NIH NLM PubMed Central Open Access AWS S3`) and `118` monthly `CTTI AACT` archives (`2017–2026`). No individual patient-level data were accessed, collected, or analyzed, and no human participants were enrolled; Institutional Review Board (IRB) approval and informed consent were not required under 45 CFR § 46.104.
- **Competing Interests & Funding Statement (Copy-Paste Verbatim):**
  > Independent research conducted without pharmaceutical, biotechnology, contract-research-organization, medical-device, or external grant funding. Jordan R.D. Yettick is the creator of `TrialGlass™` (`https://trialglass.org`). Executable software is open-source under `AGPL-3.0-only`, and the compilation dataset (`modern_compare_10000.jsonl.br`, `12,017` audited publications across `8,294` RCTs) is free for academic, clinical, educational, and journalistic use under `CC-BY-NC-4.0`, with commercial closed-source dual-licensing reserved to Jordan R.D. Yettick to support infrastructure maintenance.
- **ICMJE AI-Assisted Extraction, Reference Adjudication & Verification Disclosure (Copy-Paste Verbatim):**
  > Four Vertex AI Batch models were used: `gemini-3.5-flash-lite` (Stage A + Stage B secondary), `gemini-4-hydrogen` and `gemini-4-neon` (Stage B primary + tie-breaking), and `gemini-3.8-flash` (blinded COMPare-rubric LLM-reference adjudicator for `heldout_250_adjudication.csv`), gated 100% by deterministic Python `verify_byte_exact_quote(min_len=25)` (`48,068 / 48,068` quotes verified; `0%` unverified quotes), thresholded Hungarian maximal bipartite co-primary matching, and `100%` deterministic integer arithmetic (`0%` LLM math). Coding and verification also used Claude and Gemini coding assistants. The author verified all outputs and assumes full responsibility.
- **Data & Code Availability Statement (Copy-Paste Verbatim):**
  > Executable source code (`AGPL-3.0-only`, Zenodo Software DOI `10.5281/zenodo.25189180`), the `12,017`-record compilation dataset (`modern_compare_10000.jsonl.br`, `CC-BY-NC-4.0` compilation, Zenodo Dataset DOI `10.5281/zenodo.25184466`; `17 U.S.C. § 105` public-domain federal facts; upstream open licenses preserved on `CC-BY`/`CC0` sections and `<= 300`-char quotes), and the locked `N = 250` blinded `gemini-3.8-flash` LLM-reference audit sheet (`heldout_250_adjudication.csv`) are archived at `https://github.com/yetti-bear/trialglass`, `https://doi.org/10.5281/zenodo.25189180`, `https://doi.org/10.5281/zenodo.25184466`, and live at `https://trialglass.org`.

---

## 2. `$0`-APC Peer-Reviewed Journal Venue Matrix & *JOSS* +6-Month Schedule (`B12, M11`)

| Track | Target Venue(s) | Author Fee (APC) | Compilation License Fit (`CC-BY-NC-4.0`) | Timing & Governance Notes |
| :--- | :--- | :---: | :---: | :--- |
| **Paper 1 — Clinical Meta-Research Census** ([`MANUSCRIPT_PREPRINT.pdf`](../MANUSCRIPT_PREPRINT.pdf)) | **1st Choice:** *JAMA Internal Medicine* or *Annals of Internal Medicine*<br/>**2nd Choice:** *Journal of Clinical Epidemiology* (select **Subscription / `$0` No-Fee Option**) | **`$0`** *(Subscription + Permanent Green OA via *medRxiv* DOI)* | **Compatible** *(excludes PLOS venues requiring `CC-BY 4.0` data)* | Submit immediately after *medRxiv* mints preprint DOI. **Maintain Two-Wave Press Embargo discipline** (`0` mainstream press releases prior to journal acceptance). |
| **Paper 1 Open-Access Alternative** | *BMC Trials* *(published Goldacre et al. Oxford COMPare 2019; 20:118)* | Pre-Submission Full APC Waiver Required | Disclose `CC-BY-NC-4.0` compilation + `17 U.S.C. § 105` facts | Only submit if written 100% independent-researcher APC waiver is confirmed prior to peer review. |
| **Paper 2 — Companion Research Software Paper** ([`joss/paper.md`](../joss/paper.md)) | ***Journal of Open Source Software* (`JOSS`)** (`https://joss.theoj.org/`) | **`$0`** *(Diamond OA)* | **100% Eligible (`AGPL-3.0-only`)** | **DEFERRED +6 MONTHS (`June 2027+`, `B12`):** *JOSS* requires `>= 6 months` of public open-source repository history and community adoption before submission. |
