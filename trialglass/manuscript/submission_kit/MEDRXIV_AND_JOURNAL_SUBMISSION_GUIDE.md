# *medRxiv* & `$0`-APC Peer-Reviewed Journal Submission Guide (`TrialGlass™` `v2.0.0`)

**Manuscript Title:** *Discrepancies Between Registered and Published Primary Outcomes and Abstract Reporting of Serious Adverse Events in US Randomized Clinical Trials, 2017–2026: A Cross-Sectional Study*  
**Corresponding Author:** Jordan R.D. Yettick (`jordan@yettibear.com` | ORCID `0009-0006-9083-3314`)

---

## 1. *medRxiv* Preprint Deposit Checklist (`https://submit.medrxiv.org/` — `$0` Fee)

Upload **`TrialGlass_v2_medRxiv_Preprint.pdf`** (from the private submission bundle, or [`MANUSCRIPT_PREPRINT.pdf`](../MANUSCRIPT_PREPRINT.pdf) in this folder) together with **`Supplement_eMethods_eTables_eFigures.pdf`** (including the STROBE cross-sectional checklist) using these portal entries:

- **Article Type:** Select *medRxiv*'s standard original research article option (e.g., `Research Article` / new research results).
- **Subject Area (Single Primary Category Required by *medRxiv*):** Select `Epidemiology` (recommended for meta-epidemiological trial-reporting studies; `Health Informatics` is an acceptable alternative in the portal dropdown).
- **Author Sign-In:** Authenticate with your public **ORCID iD (`0009-0006-9083-3314`)** (`jordan@yettibear.com`).
- **Clinical Trial Registration Question (*"Is this manuscript reporting the results of a prospective clinical trial?"*):** Select **`No — This is a cross-sectional meta-epidemiological study of 8,280 completed 2017-2026 randomized trials (8,294 total indexed trials), not a new clinical trial enrolling human participants.`**
- **Ethical Oversight Declaration (Copy-Paste Verbatim):**
  > This study used only publicly available, aggregate, study-level data from ClinicalTrials.gov, CTTI AACT (`118` archive snapshots, `2017–2026`; `100` distinct baseline snapshot dates), and NIH NLM PubMed/PubMed Central. It involved no human participants or identifiable private information and therefore did not constitute human subjects research under 45 CFR 46.102; institutional review board review was not sought.
- **Funding Statement (Copy-Paste Verbatim):**
  > No specific grant, pharmaceutical, biotechnology, contract-research-organization, or medical-device funding was received. Cloud computing credits were provided through a Google Cloud promotional program; the provider had no role in the design, analysis, interpretation, writing, or submission of the study.
- **Competing Interests Statement (Copy-Paste Verbatim):**
  > The author developed TrialGlass (`https://trialglass.org`) and may receive revenue from commercial dual-licensing of the software; executable software is open-source under `AGPL-3.0-only` and compilation data (`modern_compare_10000.jsonl.br`, `12,017` records across `8,294` trials) are openly available for academic, clinical, educational, and non-commercial use under `CC-BY-NC-4.0`. No financial relationships with trial sponsors exist.
- **ICMJE AI-Assisted Extraction, Reference Adjudication & Verification Disclosure (Copy-Paste Verbatim):**
  > Vertex AI Batch models were used in December 2026 at `temperature = 0.0`: `gemini-3.5-flash-lite` (Stage A publication-scope classification and Stage B secondary extraction), `gemini-4-hydrogen` and `gemini-4-neon` (Stage B primary 5-element and safety-mention extraction and boundary tie-breaking), and `gemini-3.8-flash` (blinded COMPare-rubric reference labels for the locked `N = 250` sample in `heldout_250_adjudication.csv`). All extracted publication quotes were checked for exact character-for-character substring match (`>= 25` characters) against source text, and all safety-table sums and statistical analyses used deterministic integer and Python arithmetic (`0%` language-model arithmetic). Coding and manuscript auditing also used Claude and Gemini assistants. The author verified all outputs and assumes full responsibility.
- **Data & Code Availability Statement (Copy-Paste Verbatim):**
  > Source code (`AGPL-3.0-only`, Zenodo Software DOI `10.5281/zenodo.25189180`), the `12,017`-record compilation dataset (`modern_compare_10000.jsonl.br`, `CC-BY-NC-4.0`, Zenodo Dataset DOI `10.5281/zenodo.25184466`, comprising `12,001` 2017–2026 census publications across `8,280` census trials plus `16` isolated development-set publications across `14` development trials; `5,430` full-text PMC XML records and `6,587` PubMed abstract records), and `heldout_250_adjudication.csv` (`N = 250`) are publicly available at `https://github.com/yetti-bear/trialglass`, `https://doi.org/10.5281/zenodo.25189180`, `https://doi.org/10.5281/zenodo.25184466`, and `https://trialglass.org`.
- **Revision & Embargo Note:** Do not post revised preprint versions while the manuscript is under peer review at *Annals of Internal Medicine* or *JAMA Internal Medicine*, and issue no press release or journalist pitches prior to journal acceptance (Wave 2).

---

## 2. `$0`-APC Peer-Reviewed Journal Venue Matrix & *JOSS* +6-Month Schedule (`B12, M11`)

| Track | Target Venue(s) | Author Fee (APC) | Compilation License Fit (`CC-BY-NC-4.0`) | Timing & Governance Notes |
| :--- | :--- | :---: | :---: | :--- |
| **Paper 1 — Clinical Cross-Sectional Study** (`TrialGlass_v2_Clinical_Journal_Manuscript.docx` + Figure 1 + Supplement) | **1st Choice:** *JAMA Internal Medicine* (`Original Investigation`, `<= 3,000` words, `<= 5` display items)<br/>**2nd Choice:** *Annals of Internal Medicine* (`Original Research`) or *Journal of Clinical Epidemiology* (**Subscription / `$0` No-Fee Option**) | **`$0`** *(Subscription + Permanent Green OA via *medRxiv* DOI)* | **Compatible** *(excludes PLOS venues requiring `CC-BY 4.0` data)* | Submit immediately after *medRxiv* mints preprint DOI, attaching the STROBE checklist in the Supplement. **Maintain Two-Wave Press Embargo discipline** (`0` press releases prior to journal publication). |
| **Paper 1 Open-Access Alternative** | *BMC Trials* *(published Goldacre et al. Oxford COMPare 2019; 20:118)* | Pre-Submission Full APC Waiver Required | Disclose `CC-BY-NC-4.0` compilation | Only submit if written 100% independent-researcher APC waiver is confirmed prior to peer review. |
| **Paper 2 — Companion Research Software Paper** ([`joss/paper.md`](../joss/paper.md)) | ***Journal of Open Source Software* (`JOSS`)** (`https://joss.theoj.org/`) | **`$0`** *(Diamond OA)* | **100% Eligible (`AGPL-3.0-only`)** | **DEFERRED +6 MONTHS (`June 2027+`, `B12`):** *JOSS* requires `>= 6 months` of public open-source repository history and community adoption before submission. |
