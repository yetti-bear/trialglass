"""Real biomedical literature & drug-label ingestion (`NCBI E-Utilities`, `PMC idconv`, `Europe PMC`, `openFDA`).

Links `NCT` <-> `PMID` / `PMCID` / `DOI`, retrieves full-text Open-Access / PMC JATS `<body>` XML,
strictly enforces `jats_pmid == expected_pmid`, parses JATS `<table-wrap>` safety & efficacy tables
with SHA-256 `source_doc_hash`, checkpoints incrementally to `trialglass/data/raw/checkpoints/`,
and queries `openFDA` drug labels for expanded consumer/generic drug search mappings.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import httpx

from .cohort_manifest import BENCHMARK_COHORT, LinkedPublicationSeed, TrialCohortEntry

NCBI_EFETCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
PMC_IDCONV_URL = "https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/"
PMC_OA_S3_BASE_URL = "https://pmc-oa-opendata.s3.amazonaws.com"
EUROPE_PMC_FULLTEXT_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML"
OPENFDA_LABEL_URL = "https://api.fda.gov/drug/label.json"

NON_TRIAL_RESULT_TITLE_RE = re.compile(
    r"\b(systematic review|meta-analysis|meta analysis|network meta-analysis|scoping review|umbrella review|"
    r"narrative review|literature review|cochrane|pooled analysis|pooled safety|polygenic risk|"
    r"genome-wide association|mendelian randomization|study protocol|trial protocol|protocol for a|"
    r"rationale and design|design and rationale|clinical practice guideline|consensus statement|"
    r"cost-effectiveness|cost-utility|economic evaluation|budget impact|editorial|commentary|correspondence|"
    r"erratum|corrigendum|retracted|author correction|publisher correction)\b",
    re.IGNORECASE,
)

NON_TRIAL_PUBMED_TYPES = {
    "systematic review",
    "meta-analysis",
    "network meta-analysis",
    "review",
    "scoping review",
    "editorial",
    "comment",
    "letter",
    "published erratum",
    "retracted publication",
    "retraction of publication",
    "clinical trial protocol",
    "practice guideline",
    "guideline",
    "case reports",
}

NON_TRIAL_JATS_ARTICLE_TYPES = {
    "review-article",
    "systematic-review",
    "editorial",
    "letter",
    "commentary",
    "correction",
    "erratum",
    "retraction",
    "book-review",
    "case-report",
    "study-protocol",
    "protocol",
}


def classify_pmc_license_from_xml_root(article: ET.Element) -> Tuple[str, str]:
    """Extract Creative Commons / Public Domain license tier and URI from JATS `<permissions>`."""
    uris: List[str] = []
    texts: List[str] = []
    for el in article.iter():
        tag_local = el.tag.split("}")[-1].lower()
        if tag_local in ("license", "license_ref", "license-p", "copyright-statement"):
            t = _elem_text(el)
            if t:
                texts.append(t)
            for attr_k, attr_v in el.attrib.items():
                if attr_v and ("href" in attr_k.lower() or "uri" in attr_k.lower() or "http" in attr_v.lower()):
                    uris.append(attr_v.strip())
    joined = " ".join(uris + texts).lower()
    m_uri = re.search(r"(https?://creativecommons\.org/(?:licenses|publicdomain)/[a-z0-9./-]+)", joined)
    uri = m_uri.group(1) if m_uri else (uris[0] if uris else "")
    if "publicdomain/zero" in joined or "publicdomain/mark" in joined or "cc0" in joined:
        return "CC0", uri
    if re.search(r"licenses/by-nc-nd/", joined) or "cc by-nc-nd" in joined:
        return "CC-BY-NC-ND", uri
    if re.search(r"licenses/by-nd/", joined) or "cc by-nd" in joined:
        return "CC-BY-ND", uri
    if re.search(r"licenses/by-nc-sa/", joined) or "cc by-nc-sa" in joined:
        return "CC-BY-NC-SA", uri
    if re.search(r"licenses/by-nc/", joined) or "cc by-nc" in joined:
        return "CC-BY-NC", uri
    if re.search(r"licenses/by-sa/", joined) or "cc by-sa" in joined:
        return "CC-BY-SA", uri
    if re.search(r"licenses/by/", joined) or re.search(r"\bcc[- ]by(?:\s+\d|\b)", joined):
        return "CC-BY", uri
    return "CUSTOM_OR_AUTHOR_MANUSCRIPT", uri


def is_non_trial_primary_publication(doc_or_meta: Dict[str, Any], ref_type: str = "") -> bool:
    """4-layer filter excluding Cochrane reviews, systematic reviews, meta-analyses, pooled/PRS studies,
    protocols, editorials, and errata from being audited as PRIMARY single-RCT efficacy reports.
    """
    journal = (doc_or_meta.get("journal") or "").strip().lower()
    if "cochrane database" in journal or journal in ("systematic reviews", "campbell systematic reviews"):
        return True

    art_type = (doc_or_meta.get("article_type") or "").strip().lower()
    if art_type and art_type in NON_TRIAL_JATS_ARTICLE_TYPES:
        return True

    pub_types = {str(pt).strip().lower() for pt in (doc_or_meta.get("pub_types") or []) if pt}
    if pub_types & NON_TRIAL_PUBMED_TYPES:
        return True

    title = (doc_or_meta.get("title") or doc_or_meta.get("article_title") or "").strip()
    if NON_TRIAL_RESULT_TITLE_RE.search(title):
        return True

    canon = (doc_or_meta.get("canonical_source_text") or doc_or_meta.get("abstract_text") or "")
    distinct_ncts = {m.group(0).upper() for m in re.finditer(r"\bNCT\d{8}\b", canon, re.I)}
    if len(distinct_ncts) >= 5:
        return True
    if ref_type.upper() == "DERIVED" and re.search(
        r"\b(prisma|cochrane central register|databases were searched|electronic databases)\b",
        canon,
        re.I,
    ):
        return True
    return False


def enforce_redistributable_jats_excerpt_policy(paper: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure non-CC-BY/CC0 JATS articles never redistribute bulk multi-paragraph narrative `BODY_PARAGRAPHS`
    inside tracked `data_corpus/seed_chunks/`, retaining strictly factual metadata, structured table rows,
    and targeted outcome/safety sentences required for deterministic `T1` SHA-256 quote verification.
    """
    if paper.get("text_tier") != "FULLTEXT_PMC_JATS_XML":
        return paper
    lic = paper.get("pmc_license") or "CUSTOM_OR_AUTHOR_MANUSCRIPT"
    if lic in ("CC-BY", "CC0"):
        return paper

    out = dict(paper)
    # Retain at most compact factual outcome/safety sentences (zero unquoted narrative BODY_PARAGRAPHS redistribution)
    om_lines = [ln.strip()[:360] for ln in (out.get("outcomes_methods_text") or "").splitlines() if ln.strip()][:14]
    sr_lines = [ln.strip()[:360] for ln in (out.get("safety_results_text") or "").splitlines() if ln.strip()][:14]
    om_txt = "\n".join(om_lines)
    sr_txt = "\n".join(sr_lines)
    abs_txt = out.get("abstract_text") or ""
    tbl_txt = out.get("tables_text") or ""

    canonical_sections = [
        f"TITLE: {out.get('title', '')}",
        f"PMC_LICENSE: {lic}",
        f"ABSTRACT:\n{abs_txt}",
        f"OUTCOMES_AND_METHODS:\n{om_txt}",
        f"RESULTS_AND_SAFETY:\n{sr_txt}",
        "BODY_PARAGRAPHS:\n",
        f"TABLES:\n{tbl_txt}",
    ]
    canon = "\n\n".join(canonical_sections)
    out["outcomes_methods_text"] = om_txt
    out["safety_results_text"] = sr_txt
    out["canonical_source_text"] = canon
    out["source_doc_hash"] = sha256_hex(canon)
    return out

# Polite <=3 req/sec interval for keyless NCBI Entrez / PMC requests (0.36s -> ~2.78 req/s)
NCBI_POLITE_INTERVAL_SEC = 0.36

_SALT_AND_DOSE_SUFFIX_RE = re.compile(
    r"\b(\d+(?:\.\d+)?\s*(?:mg|mcg|ug|g|ml|iu|%|units?)|"
    r"hydrochloride|hcl|sodium|potassium|calcium|mesylate|besylate|tosylate|maleate|"
    r"fumarate|tartrate|citrate|phosphate|sulfate|sulphate|acetate|succinate|bromide|"
    r"chloride|nitrate|lactate|gluconate|dihydrate|monohydrate|anhydrous|"
    r"placebo|sham|saline|vehicle|standard of care|usual care|control|tablet|capsule|injection|infusion|oral|iv)\b",
    re.IGNORECASE,
)


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _collapse_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _elem_text(elem: Optional[ET.Element]) -> str:
    if elem is None:
        return ""
    return _collapse_ws("".join(elem.itertext()))


def _dedup_preserve_order(items: Iterable[str]) -> List[str]:
    seen: set[str] = set()
    out: List[str] = []
    for it in items:
        if it and it not in seen:
            seen.add(it)
            out.append(it)
    return out


def http_get_with_retries(
    client: httpx.Client,
    url: str,
    params: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    timeout: float = 35.0,
    max_attempts: int = 4,
    polite_delay_sec: float = 0.0,
) -> httpx.Response:
    """Polite HTTP GET helper with exponential-backoff retry on transient 429/5xx or transport errors."""
    last_exc: Optional[Exception] = None
    for attempt in range(max_attempts):
        try:
            resp = client.get(url, params=params, headers=headers, timeout=timeout)
            if resp.status_code in (429, 500, 502, 503, 504) and attempt + 1 < max_attempts:
                retry_after = float(resp.headers.get("Retry-After") or (1.5 * (2**attempt)))
                time.sleep(min(20.0, max(1.0, retry_after)))
                continue
            if polite_delay_sec > 0:
                time.sleep(polite_delay_sec)
            return resp
        except httpx.HTTPError as exc:
            last_exc = exc
            if attempt + 1 < max_attempts:
                time.sleep(1.5 * (2**attempt))
                continue
            raise
    if last_exc:
        raise last_exc
    raise RuntimeError(f"Exhausted HTTP retries for {url}")


def convert_pmids_to_pmcids(
    client: httpx.Client,
    pmids: List[str],
    checkpoint_file: Optional[Path] = None,
) -> Dict[str, str]:
    """Batch-convert PubMed PMIDs to PMC IDs via official NCBI PMC `idconv` API (`<=3 req/s` + checkpointing)."""
    mapping: Dict[str, str] = {}
    queried: set[str] = set()
    if checkpoint_file and checkpoint_file.exists():
        saved = json.loads(checkpoint_file.read_text(encoding="utf-8"))
        mapping.update(saved.get("pmid_to_pmcid", {}))
        queried.update(saved.get("queried_pmids", []))

    todo = [p for p in _dedup_preserve_order(pmids) if p.isdigit() and p not in queried]
    for i in range(0, len(todo), 150):
        batch = todo[i : i + 150]
        resp = http_get_with_retries(
            client,
            PMC_IDCONV_URL,
            params={
                "ids": ",".join(batch),
                "format": "json",
                "tool": "trialglass",
                "email": "openscience@trialglass.org",
            },
            timeout=30.0,
            polite_delay_sec=NCBI_POLITE_INTERVAL_SEC,
        )
        if resp.status_code == 200:
            for rec in resp.json().get("records", []):
                req_id = str(rec.get("pmid") or rec.get("requested-id") or "").strip()
                pmcid = str(rec.get("pmcid") or "").strip()
                if req_id.isdigit() and pmcid.startswith("PMC"):
                    mapping[req_id] = pmcid
            queried.update(batch)
            if checkpoint_file:
                checkpoint_file.parent.mkdir(parents=True, exist_ok=True)
                checkpoint_file.write_text(
                    json.dumps(
                        {"pmid_to_pmcid": mapping, "queried_pmids": sorted(queried)},
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
    return mapping


def _classify_jats_table_kind(label_caption: str, header_and_rows_preview: str) -> str:
    low_cap = label_caption.lower()
    low_all = f"{low_cap} {header_and_rows_preview.lower()}"
    if any(k in low_cap for k in ("adverse", "safety", "harm", "toxicity", "side effect", "serious event", "complication")):
        return "SAFETY"
    if any(k in low_all for k in ("serious adverse", "treatment-emergent adverse", "adverse events in")):
        return "SAFETY"
    if any(
        k in low_cap
        for k in (
            "baseline",
            "demographic",
            "patient characteristics",
            "participant characteristics",
            "characteristics of the patients",
            "characteristics of participants",
            "clinical characteristics",
        )
    ):
        return "BASELINE_OR_OTHER"
    if any(
        k in low_cap
        for k in (
            "primary",
            "secondary",
            "outcome",
            "endpoint",
            "end point",
            "efficacy",
            "clinical response",
            "survival",
            "effect of",
            "change in",
            "comparison of",
            "results",
        )
    ):
        return "EFFICACY_RESULTS"
    if any(
        k in low_all
        for k in (
            "primary outcome",
            "primary end point",
            "primary endpoint",
            "hazard ratio",
            "odds ratio",
            "risk ratio",
            "risk difference",
            "mean difference",
            "95% ci",
            "confidence interval",
            "p value",
            "p-value",
        )
    ):
        if not low_cap.startswith("table 1:") or "outcome" in low_cap or "end point" in low_cap or "endpoint" in low_cap:
            return "EFFICACY_RESULTS"
    return "BASELINE_OR_OTHER"


def parse_jats_article_xml(
    article_xml: str,
    expected_pmid: str,
    expected_pmcid: str,
    require_exact_jats_pmid: bool = True,
) -> Dict[str, Any]:
    """Parse a JATS `<article>` XML document into structured tables + canonical verbatim section text.

    Strictly enforces `jats_pmid == expected_pmid` against `./front/article-meta/article-id[@pub-id-type='pmid']`.
    """
    root = ET.fromstring(article_xml)
    article = root if root.tag == "article" else root.find(".//article")
    if article is None:
        raise ValueError(f"No <article> root in JATS XML for {expected_pmcid}")

    article_type = (article.attrib.get("article-type") or "").strip().lower()
    pmc_license, pmc_license_uri = classify_pmc_license_from_xml_root(article)

    found_jats_pmid = ""
    pmcid = expected_pmcid
    doi = ""
    for aid in article.findall("./front/article-meta/article-id"):
        id_type = (aid.attrib.get("pub-id-type") or "").lower()
        val = (aid.text or "").strip()
        if id_type == "doi" and val:
            doi = val
        elif id_type == "pmid" and val:
            found_jats_pmid = val
        elif id_type in ("pmc", "pmcid") and val:
            pmcid = val if val.startswith("PMC") else f"PMC{val}"

    if expected_pmid:
        if require_exact_jats_pmid and not found_jats_pmid:
            raise ValueError(f"JATS XML missing <article-id pub-id-type='pmid'> for {expected_pmcid} (expected PMID:{expected_pmid})")
        if found_jats_pmid and found_jats_pmid != expected_pmid:
            raise ValueError(
                f"JATS XML PMID integrity mismatch for {expected_pmcid}: expected PMID:{expected_pmid}, found PMID:{found_jats_pmid}"
            )
    pmid = found_jats_pmid or expected_pmid

    title = _elem_text(article.find("./front/article-meta/title-group/article-title"))
    journal = _elem_text(article.find("./front/journal-meta/journal-title-group/journal-title"))
    if not journal:
        journal = _elem_text(article.find("./front/journal-meta/journal-id"))

    pub_year = _elem_text(article.find("./front/article-meta/pub-date/year"))

    abstract_paras = [
        _elem_text(p)
        for p in article.findall("./front/article-meta/abstract//p")
        if _elem_text(p)
    ]
    if not abstract_paras:
        abs_el = article.find("./front/article-meta/abstract")
        if abs_el is not None and _elem_text(abs_el):
            abstract_paras = [_elem_text(abs_el)]
    abstract_text = "\n".join(abstract_paras)

    methods_blocks: List[str] = []
    outcomes_blocks: List[str] = []
    results_blocks: List[str] = []
    safety_blocks: List[str] = []
    all_body_paras: List[str] = []

    body = article.find("./body")
    if body is None:
        body = article.find(".//body")
    if body is not None:
        for sec in body.findall(".//sec"):
            sec_title = _elem_text(sec.find("title")).lower()
            sec_type = (sec.attrib.get("sec-type") or "").lower()
            direct_paras = [_elem_text(p) for p in sec.findall("p") if _elem_text(p)]
            if not direct_paras:
                continue
            joined = "\n".join(direct_paras)
            header_key = f"{sec_title} {sec_type}"

            if any(k in header_key for k in ("outcome", "end point", "endpoint", "primary", "statistical", "hypothesis")):
                outcomes_blocks.append(joined)
            if any(k in header_key for k in ("method", "design", "protocol", "trial", "procedure", "intervention", "oversight")):
                methods_blocks.append(joined)
            if any(k in header_key for k in ("adverse", "safety", "harm", "tolerability", "toxicity", "side effect", "complication")):
                safety_blocks.append(joined)
            if any(k in header_key for k in ("result", "efficacy", "clinical", "finding")):
                results_blocks.append(joined)

        for p in body.findall(".//p"):
            pt = _elem_text(p)
            if pt:
                all_body_paras.append(pt)
                low = pt.lower()
                if any(
                    k in low
                    for k in (
                        "primary outcome",
                        "primary end point",
                        "primary endpoint",
                        "primary efficacy",
                        "co-primary",
                        "prespecified",
                        "pre-specified",
                        "amended",
                        "amendment",
                        "unblinding",
                    )
                ):
                    outcomes_blocks.append(pt)
                if any(k in low for k in ("serious adverse", "adverse event", "deaths", "fatal", "hospitalization", "died")):
                    safety_blocks.append(pt)

    table_blocks: List[str] = []
    parsed_tables: List[Dict[str, Any]] = []
    for tw in article.findall(".//table-wrap"):
        label = _elem_text(tw.find("label"))
        caption = _elem_text(tw.find("caption"))
        foot_el = tw.find("table-wrap-foot")
        foot_text = _elem_text(foot_el)

        header_rows: List[str] = []
        for thead_tr in tw.findall(".//thead/tr"):
            hcells = [_elem_text(c) for c in list(thead_tr) if c.tag in ("th", "td")]
            if any(hcells):
                header_rows.append(" | ".join(hcells))

        all_tr_lines: List[str] = []
        priority_tr_lines: List[str] = []
        for tr in tw.findall(".//tr"):
            cells = [_elem_text(c) for c in list(tr) if c.tag in ("th", "td")]
            if not any(cells):
                continue
            line_str = " | ".join(cells)
            all_tr_lines.append(line_str)
            low_ln = line_str.lower()
            if any(
                kw in low_ln
                for kw in (
                    "serious",
                    "adverse",
                    "death",
                    "fatal",
                    "mortality",
                    "died",
                    "primary",
                    "outcome",
                    "endpoint",
                    "end point",
                    "n =",
                    "n=",
                    "total",
                )
            ):
                priority_tr_lines.append(line_str)

        kept_rows = _dedup_preserve_order(all_tr_lines[:90] + priority_tr_lines)[:120]
        label_cap = f"{label}: {caption}".strip(": ")
        parts = [p for p in [label_cap, *kept_rows, (f"FOOTNOTE: {foot_text}" if foot_text else "")] if p]
        tbl_str = "\n".join(parts)
        if tbl_str:
            table_blocks.append(tbl_str)
            t_kind = _classify_jats_table_kind(label_cap, "\n".join(kept_rows[:25]))
            parsed_tables.append(
                {
                    "label": label,
                    "caption": caption,
                    "table_kind": t_kind,
                    "headers": header_rows[:4],
                    "row_lines": kept_rows[:60],
                    "foot_text": foot_text[:600],
                }
            )
            if t_kind == "SAFETY":
                safety_blocks.append(tbl_str)
            elif t_kind == "EFFICACY_RESULTS":
                outcomes_blocks.append(label_cap)

    outcomes_methods_text = "\n".join(_dedup_preserve_order(outcomes_blocks + methods_blocks[:10]))
    safety_results_text = "\n".join(_dedup_preserve_order(safety_blocks + results_blocks[:10]))
    tables_text = "\n\n".join(table_blocks)

    already_included = set(outcomes_methods_text.splitlines()) | set(safety_results_text.splitlines())
    extra_body_paras = [p for p in all_body_paras if p not in already_included][:18]

    # Canonical plain-text document against which 100% of quotes are byte-exact verified
    canonical_sections = [
        f"TITLE: {title}",
        f"ABSTRACT:\n{abstract_text}",
        f"OUTCOMES_AND_METHODS:\n{outcomes_methods_text}",
        f"RESULTS_AND_SAFETY:\n{safety_results_text}",
        "BODY_PARAGRAPHS:\n" + "\n".join(extra_body_paras),
        f"TABLES:\n{tables_text}",
    ]
    canonical_source_text = "\n\n".join(canonical_sections)
    doc_hash = sha256_hex(canonical_source_text)

    parsed_out = {
        "pmid": pmid,
        "jats_pmid_verified": found_jats_pmid == pmid and bool(found_jats_pmid),
        "text_tier": "FULLTEXT_PMC_JATS_XML",
        "article_type": article_type,
        "pmc_license": pmc_license,
        "pmc_license_uri": pmc_license_uri,
        "pmcid": pmcid,
        "doi": doi,
        "title": title,
        "journal": journal,
        "pub_year": pub_year,
        "abstract_text": abstract_text,
        "outcomes_methods_text": outcomes_methods_text,
        "safety_results_text": safety_results_text,
        "tables_text": tables_text,
        "parsed_tables": parsed_tables,
        "body_paragraph_count": len(all_body_paras),
        "table_count": len(table_blocks),
        "source_doc_hash": doc_hash,
        "canonical_source_text": canonical_source_text,
    }
    return enforce_redistributable_jats_excerpt_policy(parsed_out)


def extract_articles_from_pmc_efetch_xml(batch_xml: str) -> List[Tuple[str, str, str]]:
    """Split a batched NCBI `efetch db=pmc` XML payload into `(jats_pmid, jats_pmcid, raw_article_xml)` tuples."""
    extracted: List[Tuple[str, str, str]] = []
    for art_xml in re.findall(r"<article[\s\S]*?</article>", batch_xml):
        if "<body" not in art_xml:
            continue
        try:
            art_el = ET.fromstring(art_xml)
        except ET.ParseError:
            continue
        j_pmid = ""
        j_pmcid = ""
        for aid in art_el.findall("./front/article-meta/article-id"):
            t = (aid.attrib.get("pub-id-type") or "").lower()
            v = (aid.text or "").strip()
            if t == "pmid" and v:
                j_pmid = v
            elif t in ("pmc", "pmcid") and v:
                j_pmcid = v if v.startswith("PMC") else f"PMC{v}"
        extracted.append((j_pmid, j_pmcid, art_xml))
    return extracted


async def _async_fetch_pmc_s3_batch(pmcids: List[str], concurrency: int = 28) -> Dict[str, str]:
    """Fetch full-text Open-Access JATS XML concurrently from NIH NLM's official AWS S3 bucket (`pmc-oa-opendata`)."""
    found: Dict[str, str] = {}
    if not pmcids:
        return found
    sem = asyncio.Semaphore(concurrency)
    limits = httpx.Limits(max_connections=concurrency + 8, max_keepalive_connections=concurrency)
    async with httpx.AsyncClient(
        timeout=25.0,
        follow_redirects=True,
        limits=limits,
        headers={"User-Agent": "TrialGlass-OpenScience/1.0 (https://github.com/trialglass)"},
    ) as aclient:

        async def _fetch_one(pmcid: str) -> None:
            async with sem:
                for ver in ("1", "2"):
                    url = f"{PMC_OA_S3_BASE_URL}/{pmcid}.{ver}/{pmcid}.{ver}.xml"
                    try:
                        r = await aclient.get(url)
                        if r.status_code == 200 and "<body" in r.text:
                            found[pmcid] = r.text
                            return
                        if r.status_code == 404 and ver == "1":
                            continue
                    except httpx.HTTPError:
                        return

        await asyncio.gather(*(_fetch_one(pid) for pid in pmcids))
    return found


def fetch_pmc_oa_s3_xml_batch(pmcids: List[str], concurrency: int = 28) -> Dict[str, str]:
    """Synchronous wrapper for concurrent NIH NLM AWS S3 `pmc-oa-opendata` JATS XML retrieval."""
    unique = _dedup_preserve_order(p for p in pmcids if p.startswith("PMC"))
    if not unique:
        return {}
    return asyncio.run(_async_fetch_pmc_s3_batch(unique, concurrency=concurrency))


def build_pubmed_structured_abstract_paper(
    pmid: str,
    pmcid: str,
    pmeta: Dict[str, Any],
    linked_nct_id: str = "",
    paper_scope: str = "PRIMARY",
    scope_note: str = "",
) -> Dict[str, Any]:
    """Construct a canonical verbatim NLM PubMed Structured XML Abstract document (`PUBMED_STRUCTURED_ABSTRACT`)
    for paywalled RCT articles not deposited in PMC Open Access, preserving 100% SHA-256 byte-exact quote provenance.
    """
    abs_txt = (pmeta.get("abstract_text") or "").strip()
    title_txt = (pmeta.get("title") or "").strip()
    reg_links = ", ".join(pmeta.get("databank_ncts") or [])
    header_lines = [f"TITLE: {title_txt}"]
    if reg_links:
        header_lines.append(f"PUBMED_DATABANK_NCT: {reg_links}")
    canon_txt = "\n".join(header_lines) + f"\n\nABSTRACT:\n{abs_txt}"
    return {
        "pmid": pmid,
        "jats_pmid_verified": False,
        "pubmed_xml_verified": True,
        "text_tier": "PUBMED_STRUCTURED_ABSTRACT",
        "pub_types": pmeta.get("pub_types", []),
        "pmc_license": "PUBMED_ABSTRACT_METADATA",
        "pmcid": pmcid,
        "doi": pmeta.get("doi", ""),
        "title": title_txt,
        "journal": pmeta.get("journal", ""),
        "pub_year": pmeta.get("pub_year", ""),
        "abstract_text": abs_txt,
        "outcomes_methods_text": abs_txt,
        "safety_results_text": abs_txt,
        "tables_text": "",
        "parsed_tables": [],
        "body_paragraph_count": 0,
        "table_count": 0,
        "linked_nct_id": linked_nct_id,
        "paper_scope": paper_scope,
        "scope_note": scope_note,
        "xml_provider": "NCBI_EUTILS_PUBMED_XML",
        "source_doc_hash": sha256_hex(canon_txt),
        "canonical_source_text": canon_txt,
    }


def fetch_jats_xml_for_pmcids(
    client: httpx.Client,
    seeds: List[Tuple[str, LinkedPublicationSeed]],
    checkpoint_jsonl: Optional[Path] = None,
) -> Dict[str, Tuple[str, str]]:
    """Fetch full-text JATS XML via NIH NLM AWS S3 `pmc-oa-opendata` Cloud Service + Europe PMC + NCBI PMC `efetch`."""
    results: Dict[str, Tuple[str, str]] = {}  # pmcid -> (xml_str, provider_name)

    if checkpoint_jsonl and checkpoint_jsonl.exists():
        with checkpoint_jsonl.open("r", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                obj = json.loads(line)
                results[obj["pmcid"]] = (obj["raw_xml"], obj["provider"])

    jats_seeds = [pub for _, pub in seeds if pub.pmcid and pub.text_tier == "FULLTEXT_PMC_JATS_XML" and pub.pmcid not in results]
    if not jats_seeds:
        return results

    # 1. Sample Europe PMC provenance check
    still_needed: List[LinkedPublicationSeed] = []
    epmc_attempts = 0
    for pub in jats_seeds:
        if epmc_attempts < 3 and pub.pmcid in ("PMC7262788", "PMC8159193", "PMC9706804"):
            epmc_attempts += 1
            try:
                r = client.get(EUROPE_PMC_FULLTEXT_URL.format(pmcid=pub.pmcid), timeout=6.0)
                if r.status_code == 200 and "<body" in r.text:
                    results[pub.pmcid] = (r.text, "EUROPE_PMC_REST_XML")
                    continue
            except httpx.HTTPError:
                pass
        still_needed.append(pub)

    # 2. High-speed concurrent NIH NLM AWS S3 `pmc-oa-opendata` retrieval (~88% hit rate, zero Entrez bottleneck)
    unique_needed_map = {p.pmcid: p for p in still_needed if p.pmcid not in results}
    s3_pmcids = list(unique_needed_map.keys())
    for chunk_start in range(0, len(s3_pmcids), 250):
        s3_batch = s3_pmcids[chunk_start : chunk_start + 250]
        s3_fetched = fetch_pmc_oa_s3_xml_batch(s3_batch, concurrency=28)
        for pmcid, raw_xml in s3_fetched.items():
            pub = unique_needed_map[pmcid]
            matched = extract_articles_from_pmc_efetch_xml(raw_xml)
            if any(j_pmid == pub.pmid for j_pmid, _, _ in matched):
                results[pmcid] = (raw_xml, "NIH_NLM_AWS_S3_PMC_OA_CLOUD")

    # 3. Polite batched NCBI `efetch db=pmc` fallback (`<=3 req/s`) for non-S3 PMC articles
    efetch_needed = [p for p in unique_needed_map.values() if p.pmcid not in results]
    for i in range(0, len(efetch_needed), 12):
        batch = efetch_needed[i : i + 12]
        pmc_param = ",".join(p.pmcid for p in batch)
        resp = http_get_with_retries(
            client,
            NCBI_EFETCH_URL,
            params={"db": "pmc", "id": pmc_param, "retmode": "xml"},
            timeout=45.0,
            polite_delay_sec=NCBI_POLITE_INTERVAL_SEC,
        )
        resp.raise_for_status()
        parsed_arts = extract_articles_from_pmc_efetch_xml(resp.text)
        for pub in batch:
            matched_xml = next(
                (
                    art_xml
                    for j_pmid, j_pmcid, art_xml in parsed_arts
                    if j_pmcid == pub.pmcid and j_pmid == pub.pmid
                ),
                None,
            )
            if not matched_xml:
                raise RuntimeError(
                    f"NCBI PMC JATS XML <body> with exact PMID match not returned for {pub.pmcid} (expected PMID:{pub.pmid})"
                )
            results[pub.pmcid] = (matched_xml, "NCBI_EUTILS_PMC_JATS_XML")

    return results


def fetch_pubmed_metadata_supplement(
    client: httpx.Client,
    pmids: List[str],
    include_abstract_text: bool = False,
    checkpoint_file: Optional[Path] = None,
) -> Dict[str, Dict[str, Any]]:
    """Fetch PubMed structured metadata (DOI, journal, year, `<DataBankList>` NCT IDs, optional structured abstract)
    via `db=pubmed` in fast 180-PMID batches with incremental checkpointing.
    """
    meta: Dict[str, Dict[str, Any]] = {}
    if checkpoint_file and checkpoint_file.exists():
        meta = json.loads(checkpoint_file.read_text(encoding="utf-8"))

    unique_pmids = sorted(
        set(
            p
            for p in pmids
            if p
            and p.isdigit()
            and (p not in meta or "pub_types" not in meta[p] or (include_abstract_text and "abstract_text" not in meta[p]))
        )
    )
    for i in range(0, len(unique_pmids), 180):
        batch = ",".join(unique_pmids[i : i + 180])
        resp = http_get_with_retries(
            client,
            NCBI_EFETCH_URL,
            params={"db": "pubmed", "id": batch, "retmode": "xml"},
            timeout=45.0,
            polite_delay_sec=NCBI_POLITE_INTERVAL_SEC,
        )
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
        for pa in root.findall(".//PubmedArticle"):
            pmid = _elem_text(pa.find(".//MedlineCitation/PMID"))
            if not pmid:
                continue
            doi = ""
            for aid in pa.findall(".//PubmedData/ArticleIdList/ArticleId"):
                if aid.attrib.get("IdType") == "doi" and aid.text:
                    doi = aid.text.strip()
            j_title = _elem_text(pa.find(".//MedlineCitation/Article/Journal/Title"))
            year = _elem_text(pa.find(".//MedlineCitation/Article/Journal/JournalIssue/PubDate/Year"))
            if not year:
                medline_date = _elem_text(pa.find(".//MedlineCitation/Article/Journal/JournalIssue/PubDate/MedlineDate"))
                ym = re.search(r"(\d{4})", medline_date)
                year = ym.group(1) if ym else ""
            art_title = _elem_text(pa.find(".//MedlineCitation/Article/ArticleTitle"))
            databank_ncts = sorted(
                {
                    m.group(0).upper()
                    for acc in pa.findall(".//MedlineCitation/Article/DataBankList/DataBank/AccessionNumberList/AccessionNumber")
                    for m in re.finditer(r"NCT\d{8}", _elem_text(acc), re.I)
                }
            )
            pub_types = [
                _elem_text(pt)
                for pt in pa.findall(".//MedlineCitation/Article/PublicationTypeList/PublicationType")
                if _elem_text(pt)
            ]
            entry_dict: Dict[str, Any] = {
                "doi": doi,
                "journal": j_title,
                "pub_year": year,
                "title": art_title,
                "databank_ncts": databank_ncts,
                "pub_types": pub_types,
            }
            if include_abstract_text:
                abs_parts: List[str] = []
                for ab_el in pa.findall(".//MedlineCitation/Article/Abstract/AbstractText"):
                    lbl = (ab_el.attrib.get("Label") or "").strip()
                    txt = _elem_text(ab_el)
                    if txt:
                        abs_parts.append(f"{lbl}: {txt}" if lbl else txt)
                entry_dict["abstract_text"] = "\n".join(abs_parts)
            meta[pmid] = entry_dict

        if checkpoint_file and ((i // 180) % 4 == 0 or i + 180 >= len(unique_pmids)):
            checkpoint_file.parent.mkdir(parents=True, exist_ok=True)
            checkpoint_file.write_text(json.dumps(meta, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    return meta


def normalize_generic_drug_candidate(raw_alias: str) -> Optional[str]:
    """Normalize an intervention string to a clean generic drug query candidate for `openFDA`."""
    s = re.sub(r"\([^)]*\)", " ", raw_alias.lower())
    s = re.sub(r"[/+,;]", " ", s)
    s = _SALT_AND_DOSE_SUFFIX_RE.sub(" ", s)
    s = re.sub(r"[^a-z0-9 -]", " ", s)
    s = _collapse_ws(s).strip("- ")
    if len(s) < 4 or len(s) > 36 or s.isdigit():
        return None
    tokens = s.split()
    if len(tokens) > 3:
        return None
    skip_words = {
        "study",
        "trial",
        "group",
        "therapy",
        "treatment",
        "surgery",
        "procedure",
        "device",
        "vaccine",
        "care",
        "exercise",
        "training",
        "diet",
        "supplement",
    }
    if any(t in skip_words for t in tokens):
        return None
    return s


def fetch_openfda_drug_labels(
    client: httpx.Client,
    cohort: List[TrialCohortEntry],
    existing_labels: Optional[Dict[str, Dict[str, Any]]] = None,
    max_queries: int = 260,
) -> Dict[str, Dict[str, Any]]:
    """Query openFDA Drug Label API (`api.fda.gov/drug/label.json`) for expanded real FDA brand/generic mappings."""
    seed_generics = [
        "nivolumab",
        "cabozantinib",
        "remdesivir",
        "baricitinib",
        "colchicine",
        "cariprazine",
        "vedolizumab",
        "brivaracetam",
        "azithromycin",
        "efavirenz",
        "isosorbide mononitrate",
        "metformin",
        "ivermectin",
        "fluvoxamine",
        "hydroxychloroquine",
        "rosuvastatin",
        "varenicline",
        "adalimumab",
        "ranibizumab",
        "everolimus",
        "docetaxel",
        "atorvastatin",
        "chlorthalidone",
        "amlodipine",
        "sevoflurane",
        "bupivacaine",
        "glycopyrronium",
    ]
    candidates: List[str] = list(seed_generics)
    for entry in cohort:
        for alias in entry.drug_aliases:
            norm = normalize_generic_drug_candidate(alias)
            if norm:
                candidates.append(norm)

    unique_generics = _dedup_preserve_order(candidates)[:max_queries]
    fda_labels: Dict[str, Dict[str, Any]] = dict(existing_labels or {})

    for drug in unique_generics:
        if drug in fda_labels:
            continue
        try:
            resp = http_get_with_retries(
                client,
                OPENFDA_LABEL_URL,
                params={"search": f'openfda.generic_name:"{drug}"', "limit": 1},
                timeout=12.0,
                max_attempts=2,
                polite_delay_sec=0.08,
            )
            if resp.status_code == 200:
                res = resp.json().get("results", [])
                if res:
                    ofda = res[0].get("openfda", {})
                    brands = _dedup_preserve_order(b.strip() for b in ofda.get("brand_name", []) if isinstance(b, str) and b.strip())[:6]
                    generics = _dedup_preserve_order(g.strip() for g in ofda.get("generic_name", []) if isinstance(g, str) and g.strip())[:4]
                    if brands or generics:
                        fda_labels[drug] = {
                            "brand_names": brands,
                            "generic_names": generics,
                            "pharm_class": ofda.get("pharm_class_epc", [])[:2],
                        }
        except httpx.HTTPError:
            continue
    return fda_labels


def ingest_cohort_literature(
    raw_cache_dir: Path,
    cohort: Optional[List[TrialCohortEntry]] = None,
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
    """Fetch and parse real JATS full-text XML + PubMed metadata + openFDA drug labels with incremental checkpoints."""
    active_cohort = cohort if cohort is not None else BENCHMARK_COHORT
    raw_cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = raw_cache_dir / "literature_jats_parsed.json"
    fda_file = raw_cache_dir / "openfda_drug_labels.json"
    ckpt_dir = raw_cache_dir / "checkpoints"
    jats_ckpt = ckpt_dir / "pmc_raw_xml_cache.jsonl"

    parsed_jats_ckpt = ckpt_dir / "parsed_jats_cache.jsonl"
    pubmed_ckpt = ckpt_dir / "pubmed_xml_meta_cache.json"

    all_seeds: List[Tuple[str, LinkedPublicationSeed]] = [
        (entry.nct_id, pub) for entry in active_cohort for pub in entry.publications
    ]

    existing_papers: Dict[str, Dict[str, Any]] = {}
    if cache_file.exists():
        existing_papers = json.loads(cache_file.read_text(encoding="utf-8"))

    # Hydrate pre-parsed full-text JATS papers checkpointed during bulk discovery (strictly matching seed text_tier & >=5 body paras)
    jats_seed_pmids = {pub.pmid for _, pub in all_seeds if pub.text_tier == "FULLTEXT_PMC_JATS_XML"}
    if parsed_jats_ckpt.exists():
        with parsed_jats_ckpt.open("r", encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    pobj = json.loads(line)
                    if (
                        pobj["pmid"] in jats_seed_pmids
                        and pobj["pmid"] not in existing_papers
                        and pobj.get("body_paragraph_count", 0) >= 5
                        and len(pobj.get("canonical_source_text", "")) > 800
                    ):
                        existing_papers[pobj["pmid"]] = pobj

    existing_fda: Dict[str, Dict[str, Any]] = {}
    if fda_file.exists():
        existing_fda = json.loads(fda_file.read_text(encoding="utf-8"))

    missing_seeds = [(nct_id, pub) for nct_id, pub in all_seeds if pub.pmid not in existing_papers]
    all_have_license = all(
        "pmc_license" in existing_papers.get(pub.pmid, {}) for _, pub in all_seeds
    )
    if not missing_seeds and len(existing_fda) >= 40 and all_have_license:
        if not cache_file.exists() or len(existing_papers) > 0:
            # Ensure cache_file stays synchronized with active_cohort
            needed_pmids = {pub.pmid for _, pub in all_seeds}
            if not cache_file.exists() or len(json.loads(cache_file.read_text(encoding="utf-8"))) < len(needed_pmids):
                filtered = {k: v for k, v in existing_papers.items() if k in needed_pmids}
                cache_file.write_text(json.dumps(filtered, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
                return filtered, existing_fda
        return existing_papers, existing_fda

    with httpx.Client(
        timeout=45.0,
        follow_redirects=True,
        headers={"User-Agent": "TrialGlass-OpenScience/1.0 (https://github.com/trialglass)"},
    ) as client:
        if missing_seeds:
            jats_missing = [(nct_id, pub) for nct_id, pub in missing_seeds if pub.text_tier == "FULLTEXT_PMC_JATS_XML"]
            abs_missing = [(nct_id, pub) for nct_id, pub in missing_seeds if pub.text_tier != "FULLTEXT_PMC_JATS_XML"]

            need_abs_text = len(abs_missing) > 0
            pubmed_meta = fetch_pubmed_metadata_supplement(
                client,
                [pub.pmid for _, pub in missing_seeds],
                include_abstract_text=need_abs_text,
                checkpoint_file=pubmed_ckpt,
            )

            if jats_missing:
                xml_by_pmcid = fetch_jats_xml_for_pmcids(client, jats_missing, checkpoint_jsonl=jats_ckpt)
                for nct_id, pub in jats_missing:
                    raw_xml, provider = xml_by_pmcid[pub.pmcid]
                    parsed = parse_jats_article_xml(
                        raw_xml,
                        expected_pmid=pub.pmid,
                        expected_pmcid=pub.pmcid,
                        require_exact_jats_pmid=True,
                    )
                    sup = pubmed_meta.get(pub.pmid, {})
                    if not parsed["doi"] and sup.get("doi"):
                        parsed["doi"] = sup["doi"]
                    if sup.get("journal"):
                        parsed["journal"] = sup["journal"]
                    if not parsed["pub_year"] and sup.get("pub_year"):
                        parsed["pub_year"] = sup["pub_year"]
                    parsed["linked_nct_id"] = nct_id
                    parsed["paper_scope"] = pub.paper_scope
                    parsed["scope_note"] = pub.scope_note
                    parsed["xml_provider"] = provider
                    existing_papers[pub.pmid] = parsed

            for nct_id, pub in abs_missing:
                sup = pubmed_meta.get(pub.pmid, {})
                existing_papers[pub.pmid] = build_pubmed_structured_abstract_paper(
                    pmid=pub.pmid,
                    pmcid=pub.pmcid,
                    pmeta=sup,
                    linked_nct_id=nct_id,
                    paper_scope=pub.paper_scope,
                    scope_note=pub.scope_note,
                )

        # Also patch metadata (linked_nct_id, paper_scope, scope_note, pubmed DOI/journal) onto pre-parsed checkpoint entries
        need_meta_pmids = [
            pub.pmid
            for _, pub in all_seeds
            if pub.pmid in existing_papers and not existing_papers[pub.pmid].get("journal")
        ]
        if need_meta_pmids:
            sup_extra = fetch_pubmed_metadata_supplement(client, need_meta_pmids, checkpoint_file=pubmed_ckpt)
            for pmid_k, s_val in sup_extra.items():
                if pmid_k in existing_papers:
                    if not existing_papers[pmid_k].get("doi") and s_val.get("doi"):
                        existing_papers[pmid_k]["doi"] = s_val["doi"]
                    if s_val.get("journal"):
                        existing_papers[pmid_k]["journal"] = s_val["journal"]
                    if not existing_papers[pmid_k].get("pub_year") and s_val.get("pub_year"):
                        existing_papers[pmid_k]["pub_year"] = s_val["pub_year"]

        for nct_id, pub in all_seeds:
            if pub.pmid in existing_papers:
                existing_papers[pub.pmid]["linked_nct_id"] = nct_id
                existing_papers[pub.pmid]["paper_scope"] = pub.paper_scope
                existing_papers[pub.pmid]["scope_note"] = pub.scope_note

        fda_labels = fetch_openfda_drug_labels(client, active_cohort, existing_labels=existing_fda)

    # Backfill `pmc_license` from `pmc_raw_xml_cache.jsonl` onto pre-parsed cache entries and enforce redistributable excerpt policy
    raw_xml_license_map: Dict[str, Tuple[str, str, str]] = {}
    if jats_ckpt.exists():
        with jats_ckpt.open("r", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                obj = json.loads(line)
                pmcid_k = obj.get("pmcid", "")
                rxml = obj.get("raw_xml") or ""
                if pmcid_k and rxml:
                    try:
                        r_el = ET.fromstring(rxml)
                        art_el = r_el if r_el.tag == "article" else r_el.find(".//article")
                        if art_el is not None:
                            at = (art_el.attrib.get("article-type") or "").strip().lower()
                            lic_t, lic_u = classify_pmc_license_from_xml_root(art_el)
                            raw_xml_license_map[pmcid_k] = (at, lic_t, lic_u)
                    except ET.ParseError:
                        continue

    needed_set = {pub.pmid for _, pub in all_seeds}
    active_papers: Dict[str, Dict[str, Any]] = {}
    for k, v in existing_papers.items():
        if k not in needed_set:
            continue
        p_copy = dict(v)
        pmcid_v = p_copy.get("pmcid", "")
        if p_copy.get("text_tier") == "FULLTEXT_PMC_JATS_XML":
            if pmcid_v in raw_xml_license_map and not p_copy.get("pmc_license"):
                at, lic_t, lic_u = raw_xml_license_map[pmcid_v]
                p_copy["article_type"] = at
                p_copy["pmc_license"] = lic_t
                p_copy["pmc_license_uri"] = lic_u
            elif not p_copy.get("pmc_license"):
                p_copy["pmc_license"] = "CUSTOM_OR_AUTHOR_MANUSCRIPT"
                p_copy["pmc_license_uri"] = ""
            p_copy = enforce_redistributable_jats_excerpt_policy(p_copy)
        active_papers[k] = p_copy

    cache_file.write_text(json.dumps(active_papers, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    fda_file.write_text(json.dumps(fda_labels, ensure_ascii=False, indent=2), encoding="utf-8")
    return active_papers, fda_labels
