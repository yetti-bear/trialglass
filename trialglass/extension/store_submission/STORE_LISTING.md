# Chrome Web Store & Firefox Add-ons (AMO) Submission Metadata (`v2.0.0`)

**Extension Package:** `trialglass/extension/trialglass-mv3-v2.0.0.zip`  
**Manifest Version:** `3` (Cross-browser Chrome `v121+` & Firefox `v140+` / Android `v142+` via `background.service_worker` + `background.scripts`, `gecko.id = trialglass@trialglass.org`, and `gecko.data_collection_permissions.required = ["none"]`)  
**Production Static Shard Origin:** `https://trialglass.org`  
**Live Public Privacy Policy URL:** `https://trialglass.org/privacy`  
**Open-Source Repository:** `https://github.com/yetti-bear/trialglass`

---

## 1. Store Listing Copy

- **Extension Name (`42 <= 45` chars AMO limit — matches `manifest.json` verbatim):** `TrialGlass: Clinical Trial Registry Badges` (`42` chars)
- **Short Description / Summary (`120 / 132` chars — matches `manifest.json` verbatim):**
  > `Compare clinical trial papers against ClinicalTrials.gov endpoints and posted serious adverse events with zero tracking.`
- **Category:** `Productivity` / `Education` / `Tools`
- **Language:** `English (United States)`

### Detailed Description

`TrialGlass` surfaces neutral, verbatim side-by-side comparisons between published clinical-trial articles and their official U.S. federal `ClinicalTrials.gov` / `CTTI AACT` pre-completion protocol history (`118` monthly archives, `2017–2026`) and posted `resultsSection.adverseEventsModule` safety tables across **8,294 completed interventional randomized clinical trials (12,017 audited publications)**.

**Key Capabilities:**
1. **Zero-Referer Background Compact Index (`<15 ms` Badges):** Your extension background worker fetches a single static compact index (`/badge_index.json.br`) into service-worker memory without transmitting any host-page `Origin`, `Referer`, or per-article URL to `trialglass.org` (compatible with strict-CSP sites such as Wikipedia in both Chrome and Firefox).
2. **Closed Shadow-DOM Isolated Sibling Badges & Zero-Log `#q=` Hash Links:** Badges render inside isolated `attachShadow({ mode: 'closed' })` sibling containers outside `<h1>` titles (`ClinicalTrials.gov` `h2.brief-title` & SPA navigation supported) and deep-link via browser-local `#q=PMID:...` hash fragments.
3. **100% Byte-Exact Verbatim Quotes & Integer Safety Counts:** Displays pre-completion (`v_baseline`) vs. published Zarin/CONSORT 5-element primary outcomes and posted `ClinicalTrials.gov` Serious Adverse Event (`SAE`) and mortality counts without generative AI arithmetic.

*Statutory Notice (`21 U.S.C. Sections 321(h) & 360j(o)(1)(E)`): `TrialGlass` provides neutral educational and HCP clinical literature side-by-side displays of public federal trial records and biomedical literature. Always consult a licensed clinician regarding medical decisions.*

---

## 2. Single-Purpose & Permission Justifications (Chrome Web Store / AMO Review)

- **Single Purpose Statement:** Display inline clinical-trial registry outcome and posted serious-adverse-event comparison badges next to biomedical trial citations (`PMID`, `PMCID`, `DOI`, `NCT`).
- **Firefox AMO Data Collection Declaration:** `browser_specific_settings.gecko.data_collection_permissions = {"required": ["none"]}` (`0` personal or telemetry data collected or transmitted).
- **`storage` Permission:** Stores only the locally cached public compact badge index (`trialglassCachedBadgeIndexV2` in `chrome.storage.local`, ~5.7 MB uncompressed, 24-hour TTL) and the user's optional custom HTTPS static mirror URL (`trialglassShardOrigin` in `chrome.storage.sync`, defaulting to `https://trialglass.org`).
- **`host_permissions` (`https://trialglass.org/*`):** Allows the background worker to fetch the static `/badge_index.json.br` compact index (~480 KB Brotli) into background worker memory over HTTPS with zero host-page `Origin`/`Referer` headers.
- **All 23 Content Script `matches` Domains:** Local DOM citation matching and closed Shadow-DOM sibling badge mounting on: `https://pubmed.ncbi.nlm.nih.gov/*`, `https://pmc.ncbi.nlm.nih.gov/*`, `https://www.ncbi.nlm.nih.gov/pmc/*`, `https://europepmc.org/*`, `https://*.wikipedia.org/*`, `https://scholar.google.com/*`, `https://www.nejm.org/*`, `https://www.thelancet.com/*`, `https://jamanetwork.com/*`, `https://www.bmj.com/*`, `https://www.acpjournals.org/*`, `https://www.nature.com/*`, `https://academic.oup.com/*`, `https://www.ahajournals.org/*`, `https://ascopubs.org/*`, `https://www.sciencedirect.com/*`, `https://onlinelibrary.wiley.com/*`, `https://link.springer.com/*`, `https://*.biomedcentral.com/*`, `https://journals.plos.org/*`, `https://www.medrxiv.org/*`, `https://www.biorxiv.org/*`, `https://clinicaltrials.gov/*`.
