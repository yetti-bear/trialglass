# Contributing to `TrialGlass™` & Inbound Contributor License Agreement (CLA)

Thank you for helping strengthen clinical-trial transparency and patient safety. Because `TrialGlass™` operates under a **Dual-License Humanitarian Architecture** (`AGPL-3.0-only` open-source software + `CC-BY-NC-4.0` open dataset + Commercial Dual-Licensing reserved to **Jordan R.D. Yettick**), contributions are divided into two clear tracks:

---

## Track 1 — Submitting Factual Protocol / SAP Amendments or Bug Reports *(No CLA Required)*

Trial sponsors, investigators, peer reviewers, clinicians, and readers submitting:
- Verifiable pre-unblinding **Statistical Analysis Plan (SAP)** or **Protocol Amendment** links ([Submit Verified SAP / Protocol Amendment](https://github.com/yetti-bear/trialglass/issues/new?template=verified_sap_amendment.yml)), or
- Factual bug reports regarding a public `ClinicalTrials.gov` (`NCT`), `CTTI AACT`, or `NIH PubMed/PMC` record

do **not** need to sign a Contributor License Agreement. Public government registry facts and bibliographic citations carry no private copyright lock.

---

## Track 2 — Submitting Source Code or Documentation Pull Requests *(Inbound CLA Required)*

To preserve the project's ability to remain `AGPL-3.0-only` for the public while licensing closed-source commercial exceptions to fund long-term maintenance, every code or documentation Pull Request requires affirmative acceptance of the **TrialGlass Individual Contributor License Agreement (ICLA)** inside the Pull Request checklist.

### TrialGlass Individual Contributor License Agreement (ICLA v1.0)

By checking the CLA box in `.github/PULL_REQUEST_TEMPLATE.md` and submitting a Pull Request ("Contribution") to `yetti-bear/trialglass`, you represent, warrant, and agree that:

1. **Original Creation & Authority:** Each Contribution is your original creation, you hold the legal right to grant the licenses below (including any required employer waiver), and your Contribution does not knowingly infringe any third-party intellectual property right or violate `TrialGlass`'s `T5` statutory fair-report / non-defamation rules.
2. **Copyright License Grant:** You retain copyright in your Contribution and grant **Jordan R.D. Yettick** (and successors/assigns) a perpetual, worldwide, non-exclusive, no-charge, royalty-free, irrevocable copyright license to reproduce, prepare derivative works of, publicly display, publicly perform, **sublicense under both open-source (`AGPL-3.0-only` or successor OSI licenses) and proprietary/commercial dual-license terms**, and distribute your Contribution and such derivative works.
3. **Patent License Grant:** You grant **Jordan R.D. Yettick** and all recipients of software distributed from this repository a perpetual, worldwide, non-exclusive, no-charge, royalty-free, irrevocable patent license to make, have made, use, offer to sell, sell, import, and otherwise transfer your Contribution under any patent claims licensable by you that are necessarily infringed by your Contribution alone or by combination with `TrialGlass`.
4. **No Warranty:** Your Contribution is provided `"AS IS"`, without warranties or conditions of any kind.

---

## Mandatory Engineering Verification Before Opening a Code PR

Every code Pull Request must pass locally before review:

```bash
python scripts/check_trademark.py
pytest -v
```

- **Zero hardcoded `NCT` overrides or ground-truth label leakage** in `trialglass/pipeline/consort_5element_differ.py`.
- **`100%` byte-exact substring quote verification (`T1`)** and **`100%` deterministic integer SAE arithmetic**.
- **`0` banned accusatory terms (`T5`)** and **`0` premature `®` marks**.
