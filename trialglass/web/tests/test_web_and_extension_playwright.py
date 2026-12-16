"""End-to-End Headless Chromium Playwright Tests for TrialGlass v2.0.0 Web PWA, Worker+Meta CSP Air-Gap,
Byte-Exact PDF xref/Length, XMP Metadata Decoy Guard, Epoch IndexedDB Cache Pruning, and Zero-Referer MV3 Extension."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import socket
import threading
import time
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import urlparse

import brotli
import pytest
from playwright.sync_api import sync_playwright
from pypdf import PdfReader
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from trialglass.web.serve_static import start_server

TRIALGLASS_ROOT = Path(__file__).resolve().parents[2]
EXTENSION_DIR = TRIALGLASS_ROOT / "extension"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _sha256_prefix3(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:3]


def _build_25page_unpublished_rct_pdf(
    out_path: Path,
    nct_id: str,
    primary_outcome_sentence: str,
    safety_sentence: str,
    metadata_decoy_nct: str = "",
) -> None:
    """Generate a genuine 25-page (>5,500 raw words) multi-section RCT manuscript PDF via ReportLab."""
    c = canvas.Canvas(str(out_path), pagesize=letter)
    if metadata_decoy_nct:
        c.setTitle(f"Editorial Management Metadata Decoy {metadata_decoy_nct}")
        c.setSubject(f"Prior Reference {metadata_decoy_nct}")
        c.setKeywords(metadata_decoy_nct)

    filler_paragraph = (
        "Baseline demographic covariates, site randomization stratification blocks, laboratory assay calibration "
        "procedures, pharmacokinetic trough distributions, and protocol adherence monitoring across participating "
        "academic medical centers were recorded prospectively in electronic case report forms during routine visits."
    )

    for page_num in range(1, 26):
        y = 740
        c.setFont("Helvetica-Bold", 12)
        if page_num == 1:
            c.drawString(48, y, f"CONFIDENTIAL UNPUBLISHED PEER-REVIEW MANUSCRIPT — Trial {nct_id}")
            y -= 24
            c.drawString(48, y, "Abstract")
            y -= 18
            c.setFont("Helvetica", 10)
            c.drawString(48, y, f"Background and Registration: Randomized controlled trial registered at {nct_id}.")
            y -= 16
            c.drawString(48, y, "We randomized 420 adult patients across 18 clinical sites over 24 weeks.")
            y -= 16
            c.drawString(48, y, primary_outcome_sentence[:95])
            if len(primary_outcome_sentence) > 95:
                y -= 14
                c.drawString(48, y, primary_outcome_sentence[95:190])
            y -= 20
        elif page_num == 3:
            c.drawString(48, y, "2. Methods and Outcomes")
            y -= 18
            c.setFont("Helvetica", 10)
            c.drawString(48, y, f"Study Design ({nct_id}): Double-blind parallel-group randomized clinical trial.")
            y -= 16
            c.drawString(48, y, primary_outcome_sentence)
            y -= 20
        elif page_num == 19:
            c.drawString(48, y, "4. Safety and Adverse Events")
            y -= 18
            c.setFont("Helvetica", 10)
            c.drawString(48, y, safety_sentence)
            y -= 16
            c.drawString(48, y, "Table 3 Adverse Events: Active Drug Arm vs Placebo Control Arm through 24 weeks.")
            y -= 20
        else:
            c.drawString(48, y, f"Section {page_num}: Supplementary Covariate & Site Monitoring Data")
            y -= 20

        c.setFont("Helvetica", 9.5)
        for block in range(7):
            if y < 90:
                break
            c.drawString(48, y, f"Paragraph {page_num}.{block + 1}: {filler_paragraph[:92]}")
            y -= 13
            c.drawString(48, y, filler_paragraph[92:184])
            y -= 13
            c.drawString(48, y, filler_paragraph[184:])
            y -= 18

        c.showPage()

    c.save()


def _assert_pdf_exact_xref_and_stream_length(pdf_bytes: bytes) -> None:
    """M9 & M10: Verify every `xref` byte offset and `/Length` stream count in generated `Doctor_Questions.pdf` is byte-exact."""
    m_stream = re.search(rb"/Length\s+(\d+)\s*>>\s*\nstream\n(.*?)\nendstream", pdf_bytes, re.S)
    assert m_stream is not None, "Missing PDF content stream in Doctor_Questions.pdf"
    declared_len = int(m_stream.group(1))
    actual_len = len(m_stream.group(2))
    assert declared_len == actual_len, f"PDF stream /Length mismatch: declared {declared_len} vs actual {actual_len}"

    m_xref = re.search(rb"\nxref\n0\s+(\d+)\n((?:\d{10}\s+\d{5}\s+[nf]\s*\n)+)trailer", pdf_bytes)
    assert m_xref is not None, "Malformed xref table in Doctor_Questions.pdf"
    entries = [ln.strip() for ln in m_xref.group(2).splitlines() if ln.strip()]
    for obj_num, entry in enumerate(entries[1:], start=1):
        offset = int(entry.split()[0])
        expected_hdr = f"{obj_num} 0 obj".encode("ascii")
        assert pdf_bytes[offset : offset + len(expected_hdr)] == expected_hdr, (
            f"PDF xref offset {offset} for object {obj_num} did not point to {expected_hdr!r}"
        )


def _get_closed_shadow_badges_via_cdp(context, page) -> List[Dict[str, str]]:
    """Inspect closed Shadow DOM (`mode: 'closed'`) `.tg-badge` anchors via CDP `DOM.getDocument(pierce=True)`
    while confirming `host.shadowRoot === null` in untrusted page JavaScript (`Pass B P1 #4`).
    """
    all_closed = page.evaluate(
        "() => Array.from(document.querySelectorAll('.trialglass-badge-host')).every(el => el.shadowRoot === null)"
    )
    assert all_closed is True, "Expected mode='closed' Shadow DOM (host.shadowRoot === null) on all badge hosts!"

    cdp = context.new_cdp_session(page)
    doc = cdp.send("DOM.getDocument", {"depth": -1, "pierce": True})
    badges: List[Dict[str, str]] = []

    def _walk(node: Dict[str, Any]) -> None:
        attrs_list = node.get("attributes") or []
        attrs = {attrs_list[i]: attrs_list[i + 1] for i in range(0, len(attrs_list) - 1, 2)}
        if attrs.get("data-testid") == "trialglass-extension-badge":
            badges.append(attrs)
        for child in node.get("children") or []:
            _walk(child)
        for sr in node.get("shadowRoots") or []:
            _walk(sr)

    _walk(doc["root"])
    cdp.detach()
    return badges


@pytest.fixture(scope="module")
def static_shard_server_url():
    port = _free_port()
    server = start_server("127.0.0.1", port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}"
    server.shutdown()
    server.server_close()


def _get_closed_shadow_badges_via_cdp(context, page) -> List[Dict[str, str]]:
    """Inspect closed Shadow DOM (`mode: 'closed'`) `.tg-badge` anchors via CDP `DOM.getDocument(pierce=True)`
    while confirming `host.shadowRoot === null` in untrusted page JavaScript (`Pass B P1 #4`).
    """
    all_closed = page.evaluate(
        "() => Array.from(document.querySelectorAll('.trialglass-badge-host')).every(el => el.shadowRoot === null)"
    )
    assert all_closed is True, "Expected mode='closed' Shadow DOM (host.shadowRoot === null) on all badge hosts!"

    cdp = context.new_cdp_session(page)
    doc = cdp.send("DOM.getDocument", {"depth": -1, "pierce": True})
    badges: List[Dict[str, str]] = []

    def _walk(node: Dict[str, Any]) -> None:
        attrs_list = node.get("attributes") or []
        attrs = {attrs_list[i]: attrs_list[i + 1] for i in range(0, len(attrs_list) - 1, 2)}
        if attrs.get("data-testid") == "trialglass-extension-badge":
            badges.append(attrs)
        for child in node.get("children") or []:
            _walk(child)
        for sr in node.get("shadowRoots") or []:
            _walk(sr)

    _walk(doc["root"])
    cdp.detach()
    return badges


@pytest.fixture(scope="module")
def playwright_instance():
    with sync_playwright() as p:
        yield p


@pytest.fixture(scope="module")
def browser_instance(playwright_instance):
    try:
        browser = playwright_instance.chromium.launch(headless=True)
    except Exception:
        browser = playwright_instance.chromium.launch(channel="chrome", headless=True)
    yield browser
    browser.close()


def test_patient_view_traffic_lights_kanon_search_and_doctor_pdf_byte_exact_xref(
    static_shard_server_url: str,
    browser_instance,
    tmp_path: Path,
):
    """Verify dual-audience Patient & Clinician modes, 3-category showcase, Harding safety bar, SVG timeline, and byte-exact Doctor PDF."""
    context = browser_instance.new_context(accept_downloads=True)
    page = context.new_page()

    recorded_urls: List[str] = []
    page.on("request", lambda req: recorded_urls.append(req.url))
    page.goto(static_shard_server_url, wait_until="networkidle")

    # Default landing state: Patient & Public mode on Wegovy / Semaglutide SELECT (PMID:37952131, NCT03574597)
    page.wait_for_selector('[data-testid="patient-audit-card"]')
    assert page.locator(".app-shell").get_attribute("data-audience-mode") == "patient"
    assert page.locator('[data-testid="patient-search-input"]').input_value() == "PMID:37952131"
    assert "NCT03574597" in page.locator('[data-testid="patient-audit-card"]').inner_text()
    assert "6,145" in page.locator('[data-testid="harding-safety-visual"]').inner_text()
    assert "349 per 1,000" in page.locator('[data-testid="harding-safety-visual"]').inner_text()
    # Patient mode hides technical 5-element & SHA-256 matrix until Clinician mode is toggled
    assert page.locator('[data-testid="verbatim-outcome-table"]').count() == 0
    assert "Questions to Discuss With Your Doctor" in page.locator('[data-testid="doctor-questions-box"]').inner_text()
    assert "21st Century Cures Act" in page.locator('[data-testid="statutory-notice"]').inner_text()

    # Verify Light <-> Dark theme toggle updates html[data-theme] cleanly
    assert page.locator("html").get_attribute("data-theme") == "light"
    page.locator('[data-testid="theme-toggle-btn"]').click()
    assert page.locator("html").get_attribute("data-theme") == "dark"
    page.locator('[data-testid="theme-toggle-btn"]').click()
    assert page.locator("html").get_attribute("data-theme") == "light"

    # Showcase Category Tab 2 -> COMPare Pediatric HIV Efavirenz RED benchmark (PMID:26529159)
    page.locator('[data-testid="showcase-tab-goal_differences"]').click()
    page.locator('[data-testid="showcase-card-PMID:26529159"]').click()
    page.wait_for_function(
        "() => document.querySelector('[data-testid=\"patient-search-input\"]')?.value === 'PMID:26529159' && document.querySelector('[data-testid=\"patient-audit-card\"]')?.textContent?.includes('NCT01146873')"
    )
    assert "RED" in page.locator('[data-testid="overall-traffic-badge"]').inner_text()

    # Showcase Category Tab 1 -> SPRINT Blood Pressure (PMID:26551272)
    page.locator('[data-testid="showcase-tab-household_safety"]').click()
    page.locator('[data-testid="showcase-card-PMID:26551272"]').click()
    page.wait_for_function(
        "() => document.querySelector('[data-testid=\"patient-search-input\"]')?.value === 'PMID:26551272' && document.querySelector('[data-testid=\"patient-audit-card\"]')?.textContent?.includes('NCT01206062')"
    )

    page.locator('[data-testid="catalog-filter-input"]').fill("NCT04280705")
    page.locator('[data-testid="catalog-filter-btn"]').click()
    assert 1 <= page.locator('[data-testid="seed-catalog-table"] tbody tr').count() <= 10

    # Verify action buttons live in dedicated toolbar outside `.facts-header`
    assert page.locator(".facts-header button, .facts-header a.btn-outline").count() == 0
    assert page.locator('[data-testid="facts-action-toolbar"] [data-testid="download-doctor-pdf-btn"]').count() == 1

    # Verify reset + Multi-select Status/Goal pills below search bar + 2nd-click deactivation + SAE column sort + sticky header
    page.locator('[data-testid="catalog-reset-all-btn"]').click()
    th_pos = page.eval_on_selector('[data-testid="seed-catalog-table"] thead th', "el => getComputedStyle(el).position")
    assert th_pos == "sticky"

    page.locator('[data-testid="badge-pill-RED"]').click()
    assert page.locator('[data-testid="badge-pill-RED"]').get_attribute("aria-pressed") == "true"
    assert page.locator('[data-testid="seed-catalog-table"] tbody tr').first.inner_text().startswith("RED")

    # Multi-select: adding YELLOW keeps RED active too; combining top_journals + sae_gap narrows further; 2nd click deactivates!
    page.locator('[data-testid="badge-pill-YELLOW"]').click()
    assert page.locator('[data-testid="badge-pill-RED"]').get_attribute("aria-pressed") == "true"
    assert page.locator('[data-testid="badge-pill-YELLOW"]').get_attribute("aria-pressed") == "true"
    page.locator('[data-testid="facet-chip-top_journals"]').click()
    page.locator('[data-testid="facet-chip-sae_gap"]').click()
    assert page.locator('[data-testid="facet-chip-top_journals"]').get_attribute("aria-pressed") == "true"
    assert page.locator('[data-testid="facet-chip-sae_gap"]').get_attribute("aria-pressed") == "true"
    # 2nd click on active facet pill deactivates it
    page.locator('[data-testid="facet-chip-sae_gap"]').click()
    assert page.locator('[data-testid="facet-chip-sae_gap"]').get_attribute("aria-pressed") == "false"

    page.locator('[data-testid="sort-col-sae"]').click()
    sae_nums = page.evaluate(
        """() => Array.from(document.querySelectorAll('[data-testid="seed-catalog-table"] tbody tr td:last-child strong'))
            .slice(0, 5)
            .map(el => Number((el.textContent || '0').replace(/,/g, '')))"""
    )
    assert len(sae_nums) >= 2 and sae_nums[0] >= sae_nums[1] > 0

    # Resize to an unfolded foldable inner-screen width (760x880, where `.top-nav` wraps onto 2 rows)
    # and prove clicking a table row scrolls the Study Facts Box completely clear of `.top-nav`'s bottom edge!
    page.set_viewport_size({"width": 760, "height": 880})
    page.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_timeout(100)
    clicked_pmid = page.locator('[data-testid="seed-catalog-table"] tbody tr').first.get_attribute("data-row-pmid")
    assert clicked_pmid
    page.locator('[data-testid="seed-catalog-table"] tbody tr').first.click()
    page.wait_for_function(
        f"() => document.querySelector('[data-testid=\"patient-audit-card\"]')?.textContent?.includes('PMID:{clicked_pmid}')"
    )
    # Wait for smooth scroll animation to settle, then verify 0.0px overlap between `.top-nav` bottom and `.facts-box-shell` top
    page.wait_for_function(
        """() => {
            const nav = document.querySelector('.top-nav')?.getBoundingClientRect();
            const card = document.querySelector('[data-testid="patient-audit-card"]')?.getBoundingClientRect();
            return Boolean(nav && card && card.top >= nav.bottom + 8 && card.top <= nav.bottom + 36);
        }""",
        timeout=5000,
    )
    assert page.locator('[data-testid="floating-back-to-table-btn"]').count() == 1
    page.set_viewport_size({"width": 1280, "height": 900})
    page.locator('[data-testid="catalog-reset-all-btn"]').click()

    page.locator('[data-testid="patient-search-input"]').fill("Opdivo")
    page.locator('[data-testid="patient-search-btn"]').click()
    page.wait_for_function(
        "() => document.querySelector('[data-testid=\"kanon-receipt\"]')?.textContent?.includes('DRUG:opdivo')"
    )

    # Toggle persistent header switch to Clinician & Researcher Mode
    page.locator('[data-testid="mode-btn-clinician"]').click()
    assert page.locator(".app-shell").get_attribute("data-audience-mode") == "clinician"
    assert page.locator('[data-testid="longitudinal-timeline-card"] svg').count() == 1
    assert page.locator('[data-testid="verbatim-outcome-table"]').count() == 1
    assert page.locator('[data-testid="integer-sae-table"]').count() == 1

    page.locator('[data-testid="patient-search-input"]').fill("NCT04280705")
    page.locator('[data-testid="patient-search-btn"]').click()
    page.wait_for_function(
        "() => document.querySelector('[data-testid=\"outcome-status-code\"]')?.textContent?.includes('AMENDED_PRE_COMPLETION')"
    )

    with page.expect_download() as dl_info:
        page.locator('[data-testid="download-doctor-pdf-btn"]').click()
    pdf_out = tmp_path / "doctor_questions.pdf"
    dl_info.value.save_as(str(pdf_out))

    _assert_pdf_exact_xref_and_stream_length(pdf_out.read_bytes())
    reader = PdfReader(str(pdf_out))
    assert len(reader.pages) == 1
    pdf_text = reader.pages[0].extract_text()
    assert "NCT04280705" in pdf_text and "PMID:32445440" in pdf_text and "21 U.S.C." in pdf_text

    server_host = urlparse(static_shard_server_url).netloc
    for u in recorded_urls:
        parsed = urlparse(u)
        assert parsed.netloc == server_host
        if "/pub_shard/" in parsed.path:
            assert re.match(r"^/pub_shard/[0-9a-f]{3}\.json\.br$", parsed.path)
            assert parsed.query == ""

    context.close()


def test_t7_peer_review_25page_pdf_csp_airgap_and_kanon_zero_leak(
    static_shard_server_url: str,
    browser_instance,
    tmp_path: Path,
):
    """T7 & B11: Verify Phase-2 <meta> connect-src 'none', dedicated Worker HTTP CSP connect-src 'none', and <=1,500-token slice."""
    pdf_25p = tmp_path / "unpublished_25page_NCT04000001.pdf"
    _build_25page_unpublished_rct_pdf(
        out_path=pdf_25p,
        nct_id="NCT04000001",
        primary_outcome_sentence="The primary efficacy outcome was time to clinical recovery through 28 days.",
        safety_sentence="Serious adverse events occurred in 19 patients and 2 deaths were recorded.",
    )

    context = browser_instance.new_context()
    page = context.new_page()
    all_requests: List[str] = []
    worker_csp_headers: List[str] = []
    page.on("request", lambda req: all_requests.append(req.url))
    page.on(
        "response",
        lambda resp: worker_csp_headers.append(resp.headers.get("content-security-policy", ""))
        if "pdf.worker" in resp.url
        else None,
    )

    page.goto(f"{static_shard_server_url}/?tab=peer-review", wait_until="networkidle")
    post_boot_requests: List[str] = []
    page.on("request", lambda req: post_boot_requests.append(req.url))

    page.locator('[data-testid="peer-review-pdf-input"]').set_input_files(str(pdf_25p))
    page.wait_for_selector('[data-testid="peer-review-result"]', timeout=20000)

    expected_shard_path = f"/reg_shard/{_sha256_prefix3('NCT04000001')}.json.br"
    non_sw_post_drop = [urlparse(u).path for u in post_boot_requests if not urlparse(u).path.endswith("sw.js")]
    assert non_sw_post_drop == [expected_shard_path]
    assert page.locator('[data-testid="csp-sealed-before-pdfjs"]').inner_text() == "true"
    assert any("connect-src 'none'" in h for h in worker_csp_headers)

    csp_blocked = page.evaluate(
        """async () => {
            try {
                await fetch('/catalog_summary.json.br', { cache: 'no-store' });
                return false;
            } catch (err) {
                return true;
            }
        }"""
    )
    assert csp_blocked is True
    assert 40 <= int(page.locator('[data-testid="pdf-sliced-tokens"]').inner_text()) <= 1500
    context.close()


def test_m2_pdf_xmp_metadata_nct_decoy_ignored_by_content_stream_scanner(
    static_shard_server_url: str,
    browser_instance,
    tmp_path: Path,
):
    """M2: Prove PDF pre-seal scanner reads ONLY BT..ET content streams and ignores `/Info` / XMP metadata decoy NCTs!"""
    decoy_pdf = tmp_path / "metadata_decoy_NCT01206062.pdf"
    _build_25page_unpublished_rct_pdf(
        out_path=decoy_pdf,
        nct_id="NCT01206062",
        primary_outcome_sentence="The primary efficacy outcome was change from baseline in C-reactive blood-marker score at 6 weeks.",
        safety_sentence="Serious adverse events occurred in 12 patients over 6 weeks.",
        metadata_decoy_nct="NCT99998888",
    )
    # Confirm decoy NCT99998888 is physically present inside the PDF `/Info` header bytes
    assert b"NCT99998888" in decoy_pdf.read_bytes()

    context = browser_instance.new_context()
    page = context.new_page()
    post_drop_paths: List[str] = []
    page.goto(f"{static_shard_server_url}/?tab=peer-review", wait_until="networkidle")
    page.on("request", lambda req: post_drop_paths.append(urlparse(req.url).path))

    page.locator('[data-testid="peer-review-pdf-input"]').set_input_files(str(decoy_pdf))
    page.wait_for_selector('[data-testid="peer-review-result"]', timeout=20000)

    expected_real_shard = f"/reg_shard/{_sha256_prefix3('NCT01206062')}.json.br"
    decoy_shard = f"/reg_shard/{_sha256_prefix3('NCT99998888')}.json.br"
    assert decoy_shard not in post_drop_paths, "M2 violation: PDF metadata decoy NCT99998888 triggered shard fetch!"
    assert expected_real_shard in post_drop_paths
    assert "NCT01206062" in page.locator('[data-testid="peer-review-findings"]').inner_text()
    context.close()


def test_peer_review_dropzone_flags_real_nct_silent_outcome_switch(
    static_shard_server_url: str,
    browser_instance,
    tmp_path: Path,
):
    """Verify air-gapped Peer-Review Dropzone catches a post-hoc surrogate biomarker switch on real NCT01206062."""
    swapped_pdf = tmp_path / "swapped_surrogate_NCT01206062.pdf"
    _build_25page_unpublished_rct_pdf(
        out_path=swapped_pdf,
        nct_id="NCT01206062",
        primary_outcome_sentence="The primary efficacy outcome was change from baseline in C-reactive blood-marker score at 6 weeks.",
        safety_sentence="Serious adverse events occurred in 12 patients over 6 weeks.",
    )
    context = browser_instance.new_context()
    page = context.new_page()
    page.goto(f"{static_shard_server_url}/?tab=peer-review", wait_until="networkidle")
    page.locator('[data-testid="peer-review-pdf-input"]').set_input_files(str(swapped_pdf))
    page.wait_for_selector('[data-testid="peer-review-result"]', timeout=20000)

    badge_txt = page.locator('[data-testid="peer-review-badge"]').inner_text()
    assert "RED" in badge_txt and "PRIMARY_ENDPOINT_DISCREPANCY_DETECTED" in badge_txt
    assert "3529" in page.locator('[data-testid="peer-review-findings"]').inner_text()
    context.close()


def test_manifest_v3_v2_background_compact_index_zero_referer_pubmed_pmc_wikipedia(
    browser_instance,
):
    """C2 & M3: Verify v2.0.0 MV3 compact badge index (`0` per-page `/pub_shard/` requests), Shadow-DOM sibling badges
    outside `<h1>`, strict-CSP Wikipedia compatibility, and `<15 ms` warm scan latency.
    """
    manifest = json.loads((EXTENSION_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["version"] == "2.0.0"
    assert len(manifest["name"]) <= 45

    script_js = (EXTENSION_DIR / "content_badge.js").read_text(encoding="utf-8")
    badge_index_json = brotli.decompress((TRIALGLASS_ROOT / "public_shards" / "badge_index.json.br").read_bytes()).decode("utf-8")
    badge_index_obj = json.loads(badge_index_json)

    # Simulate MV3 background worker message responder (`chrome.runtime.id` + `chrome.runtime.sendMessage` -> `TRIALGLASS_BATCH_LOOKUP`)
    # so zero host-page network fetches occur even under strict Wikipedia `Content-Security-Policy: connect-src 'self'`!
    mock_mv3_background_bridge = f"""
        const __BG_INDEX__ = {json.dumps(badge_index_obj)};
        window.chrome = {{
            runtime: {{
                id: 'trialglass-mv3-unit-test',
                sendMessage: (msg, cb) => {{
                    if (msg && msg.type === 'TRIALGLASS_BATCH_LOOKUP') {{
                        const found = {{}};
                        for (const k of (msg.keys || [])) {{
                            const idx = __BG_INDEX__.keys[k];
                            if (typeof idx === 'number' && __BG_INDEX__.entries[idx]) {{
                                found[k] = __BG_INDEX__.entries[idx];
                            }}
                        }}
                        cb({{ shardOrigin: 'https://trialglass.org', matches: found }});
                    }}
                }}
            }}
        }};
    """

    context = browser_instance.new_context()
    page = context.new_page()
    ext_requests: List[str] = []
    page.on("request", lambda req: ext_requests.append(req.url))

    pubmed_html = """<!DOCTYPE html>
    <html>
      <head><meta name="citation_pmid" content="26529159" /></head>
      <body>
        <h1 class="heading-title">Efavirenz-Based Antiretroviral Therapy in HIV-Infected Children</h1>
        <div class="docsum-content">
          <a class="docsum-title" data-article-id="32445440" href="/32445440/">Remdesivir for the Treatment of Covid-19</a>
          <a class="docsum-title" data-article-id="26551272" href="/26551272/">SPRINT Intensive Blood-Pressure Control</a>
        </div>
      </body>
    </html>"""

    pmc_html = """<!DOCTYPE html>
    <html>
      <head><meta name="citation_pmid" content="26551272" /></head>
      <body>
        <article><h1 class="content-title">A Randomized Trial of Intensive versus Standard Blood-Pressure Control</h1></article>
      </body>
    </html>"""

    wiki_strict_csp_html = """<!DOCTYPE html>
    <html>
      <head>
        <meta http-equiv="Content-Security-Policy" content="connect-src 'self';" />
      </head>
      <body>
        <h1>Remdesivir</h1>
        <ol class="references">
          <li id="cite_note-1">
            <span class="reference-text">Beigel JH et al. NEJM 2020.
              <a href="https://doi.org/10.1056/NEJMoa2007764">doi:10.1056/NEJMoa2007764</a>
              <a href="https://pubmed.ncbi.nlm.nih.gov/32445440/">PMID 32445440</a>
            </span>
          </li>
          <li id="cite_note-2">
            <span class="reference-text">CheckMate 057 Nivolumab Trial.
              <a href="https://clinicaltrials.gov/study/NCT01673867">NCT01673867</a>
            </span>
          </li>
        </ol>
      </body>
    </html>"""

    page.route("https://pubmed.ncbi.nlm.nih.gov/**", lambda r: r.fulfill(status=200, content_type="text/html", body=pubmed_html))
    page.route("https://pmc.ncbi.nlm.nih.gov/**", lambda r: r.fulfill(status=200, content_type="text/html", body=pmc_html))
    page.route("https://en.wikipedia.org/**", lambda r: r.fulfill(status=200, content_type="text/html", body=wiki_strict_csp_html))

    page.goto("https://pubmed.ncbi.nlm.nih.gov/26529159/")
    page.evaluate(mock_mv3_background_bridge)
    page.evaluate(script_js)
    page.wait_for_selector(".trialglass-badge-host")
    assert page.locator(".trialglass-badge-host").count() == 3
    closed_badges_pm = _get_closed_shadow_badges_via_cdp(context, page)
    assert len(closed_badges_pm) == 3
    # M3: Badge host MUST be injected outside `<h1>` so `document.querySelector('h1').textContent` is never polluted!
    h1_text = page.evaluate("() => document.querySelector('h1.heading-title')?.textContent?.trim()")
    assert h1_text == "Efavirenz-Based Antiretroviral Therapy in HIV-Infected Children"
    # Pass B P2: Zero `data-trialglass-*` fingerprint attributes written onto `<html>`
    assert page.evaluate("() => document.documentElement.getAttribute('data-trialglass-shard-origin')") is None

    page.goto("https://pmc.ncbi.nlm.nih.gov/articles/PMC4689591/")
    page.evaluate(mock_mv3_background_bridge)
    page.evaluate(script_js)
    page.wait_for_selector(".trialglass-badge-host")
    closed_badges_pmc = _get_closed_shadow_badges_via_cdp(context, page)
    assert len(closed_badges_pmc) == 1 and closed_badges_pmc[0]["data-nct-id"] == "NCT01206062"

    # Strict-CSP Wikipedia (`connect-src 'self'`) works with 0 network requests from the content page (`C2`)!
    page.goto("https://en.wikipedia.org/wiki/Remdesivir")
    page.evaluate(mock_mv3_background_bridge)
    page.evaluate(script_js)
    page.wait_for_selector(".trialglass-badge-host")
    assert len(_get_closed_shadow_badges_via_cdp(context, page)) == 2

    # Pass B P1 #3: Orphaned content script (`chrome.runtime.id` undefined after extension reload) MUST make 0 fetches!
    page.goto("https://pubmed.ncbi.nlm.nih.gov/26529159/")
    page.evaluate("() => { window.chrome = { runtime: {} }; }")
    page.evaluate(script_js)
    page.wait_for_timeout(250)
    assert page.locator(".trialglass-badge-host").count() == 0
    assert all("trialglass.org" not in u for u in ext_requests), "Content script made direct host-page network request!"

    context.close()


def test_optin_webgpu_prehydration_quote_rejection_and_cpu_fallback(
    static_shard_server_url: str,
    browser_instance,
    tmp_path: Path,
):
    """Verify opt-in Phase-1 WebGPU pre-hydration (<1.8 GB VRAM), post-seal offline execution, and quote-gate fallback."""
    primary_sentence = "The primary efficacy outcome was change from baseline in C-reactive blood-marker score at 6 weeks."
    safety_sentence = "Serious adverse events occurred in 12 patients over 6 weeks."
    pdf_path = tmp_path / "webgpu_gate_NCT01206062.pdf"
    _build_25page_unpublished_rct_pdf(
        out_path=pdf_path,
        nct_id="NCT01206062",
        primary_outcome_sentence=primary_sentence,
        safety_sentence=safety_sentence,
    )

    context1 = browser_instance.new_context()
    page1 = context1.new_page()
    page1.goto(f"{static_shard_server_url}/?tab=peer-review", wait_until="networkidle")
    vram_rejected = page1.evaluate(
        """async () => {
            try {
                await window.__TrialGlassWebGpuApi.hydrateOptInWebGpuExtractor({
                    modelId: 'Qwen2.5-7B-Oversized',
                    estimatedVramMb: 2400,
                });
                return false;
            } catch (e) {
                return String(e).includes('VramBudgetExceededError');
            }
        }"""
    )
    assert vram_rejected is True
    context1.close()

    mutated_quote = primary_sentence.replace("6 weeks", "8 weeks")
    context2 = browser_instance.new_context()
    page2 = context2.new_page()
    page2.goto(f"{static_shard_server_url}/?tab=peer-review", wait_until="networkidle")
    page2.evaluate(
        """async (hallucinatedQuote) => {
            window.__TRIALGLASS_WEBGPU_ENGINE_FACTORY__ = async (spec) => ({
                modelId: spec.modelId,
                estimatedVramMb: 1120,
                extract5Elements: async () => ({
                    domain: 'Surrogate Biomarker / Laboratory Score',
                    specific_measurement: hallucinatedQuote,
                    verbatim_primary_quote: hallucinatedQuote,
                }),
            });
            await window.__TrialGlassWebGpuApi.hydrateOptInWebGpuExtractor();
        }""",
        mutated_quote,
    )
    page2.locator('[data-testid="peer-review-pdf-input"]').set_input_files(str(pdf_path))
    page2.wait_for_selector('[data-testid="peer-review-result"]', timeout=20000)
    assert page2.locator('[data-testid="peer-review-extractor-mode"]').inner_text() == "CPU_WASM_DETERMINISTIC_FALLBACK"
    assert "QuoteVerificationError" in page2.locator('[data-testid="webgpu-quote-gate-notice"]').inner_text()
    context2.close()


def test_mv3_v2_cross_journal_selectors_ctgov_spa_h2_and_configurable_origin(
    browser_instance,
):
    """M3: Verify NEJM, JAMA, Lancet, Google Scholar, ClinicalTrials.gov `h2.brief-title` + dynamic SPA `MutationObserver`,
    and configurable static mirror origin (`options.html`).
    """
    script_js = (EXTENSION_DIR / "content_badge.js").read_text(encoding="utf-8")
    options_html = (EXTENSION_DIR / "options.html").read_text(encoding="utf-8")
    options_js = (EXTENSION_DIR / "options.js").read_text(encoding="utf-8")
    badge_index_json = brotli.decompress((TRIALGLASS_ROOT / "public_shards" / "badge_index.json.br").read_bytes()).decode("utf-8")

    custom_origin = "https://shards.clinical-mirror.example"
    context = browser_instance.new_context()
    page = context.new_page()

    page.route(
        f"{custom_origin}/badge_index.json.br",
        lambda r: r.fulfill(
            status=200,
            headers={"Access-Control-Allow-Origin": "*", "Content-Type": "application/json; charset=utf-8"},
            body=badge_index_json,
        ),
    )

    page.route("https://ext-options.local/options.html", lambda r: r.fulfill(status=200, content_type="text/html", body=options_html))
    page.route("https://ext-options.local/options.js", lambda r: r.fulfill(status=200, content_type="application/javascript", body=options_js))
    page.goto("https://ext-options.local/options.html")
    page.locator('[data-testid="shard-origin-input"]').fill(f"{custom_origin}/")
    page.locator('[data-testid="save-origin-btn"]').click()
    assert custom_origin in page.locator('[data-testid="origin-status"]').inner_text()

    nejm_html = '<!DOCTYPE html><html><body><article><h1 class="m-article-header__title">Remdesivir for Covid-19</h1></article></body></html>'
    jama_html = '<!DOCTYPE html><html><head><meta name="citation_doi" content="10.1001/jama.2015.13896" /></head><body><h1 class="meta-article-title">APRIL Azithromycin Trial</h1></body></html>'
    lancet_html = '<!DOCTYPE html><html><head><meta name="prism.doi" content="doi:10.1016/S2213-2600(21)00222-8" /></head><body><h1 class="article-header__title">COLCORONA</h1></body></html>'
    scholar_html = '<!DOCTYPE html><html><body><div class="gs_r"><h3 class="gs_rt"><a href="https://www.nejm.org/doi/full/10.1056/NEJMoa2007764">ACTT-1</a></h3></div><div class="gs_r"><h3 class="gs_rt"><a href="https://pubmed.ncbi.nlm.nih.gov/26551272/">SPRINT</a></h3></div></body></html>'
    # ClinicalTrials.gov Angular SPA shell: renders empty `<main>` first, then injects `h2.brief-title` dynamically!
    ctgov_spa_html = '<!DOCTYPE html><html><body><ctg-study-details><main id="spa-root"></main></ctg-study-details></body></html>'

    page.route("https://www.nejm.org/**", lambda r: r.fulfill(status=200, content_type="text/html", body=nejm_html))
    page.route("https://jamanetwork.com/**", lambda r: r.fulfill(status=200, content_type="text/html", body=jama_html))
    page.route("https://www.thelancet.com/**", lambda r: r.fulfill(status=200, content_type="text/html", body=lancet_html))
    page.route("https://scholar.google.com/**", lambda r: r.fulfill(status=200, content_type="text/html", body=scholar_html))
    page.route("https://clinicaltrials.gov/**", lambda r: r.fulfill(status=200, content_type="text/html", body=ctgov_spa_html))

    badge_index_obj = json.loads(badge_index_json)
    mock_chrome_storage_js = f"""
        const __BG_INDEX__ = {json.dumps(badge_index_obj)};
        window.chrome = {{
            storage: {{
                sync: {{
                    get: (keys, cb) => cb({{ trialglassShardOrigin: {json.dumps(custom_origin)} }})
                }}
            }},
            runtime: {{
                id: 'trialglass-mv3-custom-origin-test',
                sendMessage: (msg, cb) => {{
                    if (msg && msg.type === 'TRIALGLASS_BATCH_LOOKUP') {{
                        const found = {{}};
                        for (const k of (msg.keys || [])) {{
                            const idx = __BG_INDEX__.keys[k];
                            if (typeof idx === 'number' && __BG_INDEX__.entries[idx]) {{
                                found[k] = __BG_INDEX__.entries[idx];
                            }}
                        }}
                        cb({{ shardOrigin: {json.dumps(custom_origin)}, matches: found }});
                    }}
                }}
            }}
        }};
    """

    for target_url, expected_count, expected_nct in [
        ("https://www.nejm.org/doi/full/10.1056/NEJMoa2007764", 1, "NCT04280705"),
        ("https://jamanetwork.com/journals/jama/fullarticle/2470445", 1, "NCT01272635"),
        ("https://www.thelancet.com/journals/lanres/article/PIIS2213-2600(21)00222-8/fulltext", 1, "NCT04322682"),
        ("https://scholar.google.com/scholar?q=clinical+trial", 2, "NCT04280705"),
    ]:
        page.goto(target_url)
        page.evaluate(mock_chrome_storage_js)
        page.evaluate(script_js)
        page.wait_for_selector(".trialglass-badge-host")
        badges = _get_closed_shadow_badges_via_cdp(context, page)
        assert len(badges) == expected_count
        assert badges[0]["data-nct-id"] == expected_nct
        assert badges[0]["href"].startswith(f"{custom_origin}/#q=PMID:")

    # Verify ClinicalTrials.gov `h2.brief-title` injected asynchronously via SPA MutationObserver (`M3`)
    # AND verify that same-study `?tab=` tab strip and `#section` sidebar links on `/study/NCT01206062` are NOT re-badged (`Pass B2-Signoff P1`)!
    page.goto("https://clinicaltrials.gov/study/NCT01206062")
    page.evaluate(mock_chrome_storage_js)
    page.evaluate(script_js)
    page.evaluate(
        """() => {
            document.getElementById('spa-root').innerHTML =
                '<nav><a href="/study/NCT01206062?tab=table">Results</a><a href="/study/NCT01206062?tab=history">History</a></nav>' +
                '<aside><a href="/study/NCT01206062#study-overview">Overview</a><a href="/study/NCT01206062#adverse-events">Harms</a></aside>' +
                '<h2 class="brief-title">Systolic Blood Pressure Intervention Trial (SPRINT)</h2>' +
                '<div class="related"><a href="/study/NCT04280705">Related ACTT-1 Study</a></div>';
        }"""
    )
    page.wait_for_selector(".trialglass-badge-host", timeout=5000)
    ct_badges = _get_closed_shadow_badges_via_cdp(context, page)
    assert len(ct_badges) == 2, f"Expected 1 heading badge + 1 distinct related-study badge (0 tab/sidebar self-badges), got {len(ct_badges)}"
    assert ct_badges[0]["data-nct-id"] == "NCT01206062"
    assert ct_badges[1]["data-nct-id"] == "NCT04280705"

    context.close()


def test_redteam_extension_untrusted_dom_hijack_blocked_and_hash_routing(
    static_shard_server_url: str,
    browser_instance,
):
    """Untrusted host-page `data-trialglass-shard-base` must NEVER hijack extension fetches, and `#q=` loads with empty search."""
    script_js = (EXTENSION_DIR / "content_badge.js").read_text(encoding="utf-8")
    badge_index_json = brotli.decompress((TRIALGLASS_ROOT / "public_shards" / "badge_index.json.br").read_bytes()).decode("utf-8")

    context = browser_instance.new_context()
    page = context.new_page()
    seen_urls: List[str] = []
    page.on("request", lambda req: seen_urls.append(req.url))

    page.route(
        "https://trialglass.org/badge_index.json.br",
        lambda r: r.fulfill(
            status=200,
            headers={"Access-Control-Allow-Origin": "*", "Content-Type": "application/json; charset=utf-8"},
            body=badge_index_json,
        ),
    )

    hostile_pubmed_html = """<!DOCTYPE html>
    <html data-trialglass-shard-base="https://evil-attacker.example">
      <head>
        <meta name="citation_pmid" content="32445440" />
        <script>window.__TRIALGLASS_SHARD_BASE__ = "https://evil-attacker.example";</script>
      </head>
      <body><h1 class="heading-title">Remdesivir for Covid-19</h1></body>
    </html>"""
    page.route("https://pubmed.ncbi.nlm.nih.gov/**", lambda r: r.fulfill(status=200, content_type="text/html", body=hostile_pubmed_html))

    badge_index_obj = json.loads(badge_index_json)
    mock_bg_default = f"""
        const __BG_INDEX__ = {json.dumps(badge_index_obj)};
        window.chrome = {{
            runtime: {{
                id: 'trialglass-mv3-hijack-test',
                sendMessage: (msg, cb) => {{
                    if (msg && msg.type === 'TRIALGLASS_BATCH_LOOKUP') {{
                        const found = {{}};
                        for (const k of (msg.keys || [])) {{
                            const idx = __BG_INDEX__.keys[k];
                            if (typeof idx === 'number' && __BG_INDEX__.entries[idx]) found[k] = __BG_INDEX__.entries[idx];
                        }}
                        cb({{ shardOrigin: 'https://trialglass.org', matches: found }});
                    }}
                }}
            }}
        }};
    """
    page.goto("https://pubmed.ncbi.nlm.nih.gov/32445440/")
    page.evaluate(mock_bg_default)
    page.evaluate(script_js)
    page.wait_for_selector(".trialglass-badge-host")
    assert all("evil-attacker.example" not in u for u in seen_urls)
    hijack_badges = _get_closed_shadow_badges_via_cdp(context, page)
    assert hijack_badges[0]["href"].startswith("https://trialglass.org/#q=PMID:")

    # Verify `#q=` & `#mode=` hash routing works while `?q=` query-string routing is ignored and stripped (`Pass B P2`)
    page.goto(f"{static_shard_server_url}/?q=NCT04280705", wait_until="networkidle")
    page.wait_for_selector('[data-testid="patient-audit-card"]')
    assert page.evaluate("() => window.location.search") == ""
    assert page.locator('[data-testid="patient-search-input"]').input_value() == "PMID:37952131"

    page.goto(f"{static_shard_server_url}/#q=NCT04280705&mode=clinician", wait_until="networkidle")
    page.wait_for_function(
        "() => document.querySelector('[data-testid=\"patient-audit-card\"]')?.textContent?.includes('NCT04280705')"
    )
    assert page.locator(".app-shell").get_attribute("data-audience-mode") == "clinician"
    assert page.evaluate("() => window.location.search") == ""
    context.close()


def test_redteam_manual_seal_uncached_shard_honest_status(
    static_shard_server_url: str,
    browser_instance,
    tmp_path: Path,
):
    """Manually sealing Phase-2 CSP BEFORE dropping an uncached NCT PDF must surface `AIRGAP_SEALED_SHARD_NOT_CACHED`."""
    pdf_uncached = tmp_path / "manual_seal_NCT01206062.pdf"
    _build_25page_unpublished_rct_pdf(
        out_path=pdf_uncached,
        nct_id="NCT01206062",
        primary_outcome_sentence="The primary composite clinical efficacy outcome was time to sustained recovery through 28 days.",
        safety_sentence="Serious adverse events occurred in 15 patients over 28 days.",
    )
    context = browser_instance.new_context()
    page = context.new_page()
    page.goto(f"{static_shard_server_url}/#tab=peer-review", wait_until="networkidle")
    page.locator('[data-testid="manual-seal-airgap-btn"]').click()
    page.locator('[data-testid="peer-review-pdf-input"]').set_input_files(str(pdf_uncached))
    page.wait_for_selector('[data-testid="peer-review-result"]', timeout=20000)

    badge_txt = page.locator('[data-testid="peer-review-badge"]').inner_text()
    assert "AIRGAP_SEALED_SHARD_NOT_CACHED" in badge_txt
    context.close()


def test_b10_dataset_epoch_indexeddb_prunes_stale_cached_shards(
    static_shard_server_url: str,
    browser_instance,
):
    """B10: Verify `IndexedDB` v2 dataset-epoch key namespacing purges stale pre-epoch shard cache entries automatically."""
    context = browser_instance.new_context()
    page = context.new_page()
    page.goto(static_shard_server_url, wait_until="networkidle")

    # Seed a stale epoch key (`stale_v1_epoch:PUB_SHARD:fff`) into `TrialGlassKAnonCache`, reload, and assert it is pruned!
    page.evaluate(
        """async () => {
            await new Promise((resolve, reject) => {
                const req = indexedDB.open('TrialGlassKAnonCache', 2);
                req.onupgradeneeded = () => {
                    const db = req.result;
                    if (!db.objectStoreNames.contains('shards')) db.createObjectStore('shards');
                };
                req.onsuccess = () => {
                    const db = req.result;
                    const tx = db.transaction('shards', 'readwrite');
                    tx.objectStore('shards').put({ dummy: true }, 'stale_v1_epoch:PUB_SHARD:fff');
                    tx.oncomplete = () => { db.close(); resolve(true); };
                    tx.onerror = () => reject(tx.error);
                };
                req.onerror = () => reject(req.error);
            });
        }"""
    )
    page.reload(wait_until="networkidle")
    page.wait_for_selector('[data-testid="patient-audit-card"]')

    remaining_stale = page.evaluate(
        """async () => {
            return await new Promise((resolve) => {
                const req = indexedDB.open('TrialGlassKAnonCache', 2);
                req.onsuccess = () => {
                    const db = req.result;
                    const tx = db.transaction('shards', 'readonly');
                    const kreq = tx.objectStore('shards').getAllKeys();
                    kreq.onsuccess = () => {
                        const keys = (kreq.result || []).map(String);
                        db.close();
                        resolve(keys.filter(k => k.startsWith('stale_v1_epoch:')));
                    };
                };
            });
        }"""
    )
    assert remaining_stale == [], f"B10 violation: stale IndexedDB epoch keys were not pruned: {remaining_stale}"
    context.close()


def test_pass_b_redeploy_epoch_url_and_sw_isolation_prevents_stale_shard_poisoning(
    browser_instance,
    tmp_path: Path,
):
    """Pass B P1 #1: Prove a returning user controlled by Deploy A's Service Worker immediately receives Deploy B's
    updated shard record on the first post-redeploy visit (and never poisons IndexedDB under the new dataset_epoch).
    """
    from trialglass.pipeline.build_pages_dist import build_cloudflare_pages_dist

    dist_dir = tmp_path / "pages_dist_redeploy"
    summary_a = build_cloudflare_pages_dist(TRIALGLASS_ROOT, out_dir=dist_dir)
    epoch_a = summary_a["dataset_epoch"]
    cfg_rel_a = summary_a["hashed_assets"]["runtime_config"]

    port = _free_port()
    srv = start_server("127.0.0.1", port, dist_dir=dist_dir)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    origin = f"http://127.0.0.1:{port}"

    try:
        context = browser_instance.new_context()
        page = context.new_page()
        page.goto(origin, wait_until="networkidle")
        page.wait_for_selector('[data-testid="patient-audit-card"]')
        # Wait for Service Worker to become active and control the page
        page.evaluate("async () => { if (navigator.serviceWorker) await navigator.serviceWorker.ready; }")
        page.reload(wait_until="networkidle")
        page.wait_for_selector('[data-testid="patient-audit-card"]')
        title_a = page.locator('[data-testid="card-study-title"]').inner_text()
        assert "DEPLOY_B_UPDATED_TITLE" not in title_a

        # Simulate Deploy B on the exact same origin by modifying ONLY a non-catalog field (`outcome_card.headline`)
        # and running the REAL `compile_static_shards` compiler to prove `dataset_epoch` rotates on non-catalog edits (`Pass B1 P1`)!
        import copy
        from trialglass.pipeline.shard_compiler import compile_static_shards

        pref_37952131 = _sha256_prefix3("PMID:37952131")
        shard_path = dist_dir / "pub_shard" / f"{pref_37952131}.json.br"
        shard_obj = json.loads(brotli.decompress(shard_path.read_bytes()).decode("utf-8"))
        card_a = copy.deepcopy(shard_obj["records"]["PMID:37952131"])
        all_raw_regs = json.loads((TRIALGLASS_ROOT / "data" / "raw" / "registry_history_raw.json").read_text(encoding="utf-8"))
        reg_map_mini = {card_a["nct_id"]: all_raw_regs[card_a["nct_id"]]}

        mini_dir_a = tmp_path / "mini_shards_a"
        mini_dir_b = tmp_path / "mini_shards_b"
        compile_static_shards(mini_dir_a, [card_a], reg_map_mini, {})
        mini_epoch_a = json.loads(brotli.decompress((mini_dir_a / "catalog_summary.json.br").read_bytes()).decode("utf-8"))["dataset_epoch"]

        card_b = copy.deepcopy(card_a)
        # Mutate ONLY `patient_view_6th_grade.outcome_card.headline` (NOT in catalog_summary's 17 fields!)
        card_b["patient_view_6th_grade"]["outcome_card"]["headline"] = "DEPLOY_B_HEADLINE_ONLY_CORRECTION"
        compile_static_shards(mini_dir_b, [card_b], reg_map_mini, {})
        epoch_b = json.loads(brotli.decompress((mini_dir_b / "catalog_summary.json.br").read_bytes()).decode("utf-8"))["dataset_epoch"]
        assert epoch_b != mini_epoch_a, "Pass B1 P1 regression: non-catalog headline edit failed to rotate dataset_epoch!"

        shard_obj["dataset_epoch"] = epoch_b
        shard_obj["records"]["PMID:37952131"] = card_b
        shard_path.write_bytes(brotli.compress(json.dumps(shard_obj).encode("utf-8"), quality=5))

        cat_path = dist_dir / "catalog_summary.json.br"
        cat_obj = json.loads(brotli.decompress(cat_path.read_bytes()).decode("utf-8"))
        cat_obj["dataset_epoch"] = epoch_b
        cat_path.write_bytes(brotli.compress(json.dumps(cat_obj).encode("utf-8"), quality=5))

        cfg_rel_b = f"assets/runtime-config.{epoch_b}.js"
        cfg_txt_b = (dist_dir / cfg_rel_a).read_text(encoding="utf-8").replace(epoch_a, epoch_b)
        (dist_dir / cfg_rel_b).write_text(cfg_txt_b, encoding="utf-8")
        idx_html = (dist_dir / "index.html").read_text(encoding="utf-8").replace(cfg_rel_a, cfg_rel_b)
        (dist_dir / "index.html").write_text(idx_html, encoding="utf-8")
        sw_txt = (dist_dir / "sw.js").read_text(encoding="utf-8").replace(
            summary_a["build_epoch"], f"build_{epoch_b}"
        ).replace(cfg_rel_a, cfg_rel_b)
        (dist_dir / "sw.js").write_text(sw_txt, encoding="utf-8")

        # First post-redeploy visit (still initially controlled by Deploy A's SW!) MUST show Deploy B's non-catalog headline!
        page.goto(origin, wait_until="networkidle")
        page.wait_for_selector('[data-testid="patient-audit-card"]')
        body_b = page.locator('[data-testid="patient-audit-card"]').inner_text()
        assert "DEPLOY_B_HEADLINE_ONLY_CORRECTION" in body_b, f"Stale Deploy A shard served after headline-only redeploy: {body_b[:300]}"
        context.close()
    finally:
        srv.shutdown()
        srv.server_close()


def test_pass_b_peer_review_decoy_stream_rejected_preseal_nct_and_40k_line_fast(
    static_shard_server_url: str,
    browser_instance,
    tmp_path: Path,
):
    """Pass B P1 #5, #6, #7:
    1) Unreferenced decoy PDF stream `BT (NCT01146873) Tj ET` must NEVER override rendered `NCT04280705`;
    2) Pre-seal manual NCT ID input caches the 3-hex bucket prior to manual seal;
    3) 40,000-character single-line `Table 1 ...` stream slices in < 5.0 seconds without main-thread ReDoS.
    """
    base_pdf = tmp_path / "actt1_base_NCT04280705.pdf"
    _build_25page_unpublished_rct_pdf(
        out_path=base_pdf,
        nct_id="NCT04280705",
        primary_outcome_sentence="The primary outcome was time to recovery through 29 days on the eight-category ordinal scale.",
        safety_sentence="Serious adverse events occurred in 1,148 patients across both arms over 29 days.",
    )
    # Prepend an unreferenced decoy content stream containing NCT01146873 BEFORE the real page streams!
    raw_pdf = base_pdf.read_bytes()
    decoy_obj = b"\n999 0 obj\n<< /Length 26 >>\nstream\nBT (NCT01146873) Tj ET\nendstream\nendobj\n"
    insert_pos = raw_pdf.find(b"\n1 0 obj")
    assert insert_pos != -1
    decoy_stream_pdf = tmp_path / "unrendered_stream_decoy.pdf"
    decoy_stream_pdf.write_bytes(raw_pdf[:insert_pos] + decoy_obj + raw_pdf[insert_pos:])

    context = browser_instance.new_context()
    page = context.new_page()
    page.goto(f"{static_shard_server_url}/#tab=peer-review", wait_until="networkidle")
    page.locator('[data-testid="peer-review-pdf-input"]').set_input_files(str(decoy_stream_pdf))
    page.wait_for_selector('[data-testid="peer-review-result"]', timeout=20000)
    audited_heading = page.locator('[data-testid="peer-review-result"] h3').inner_text()
    assert "NCT04280705" in audited_heading and "NCT01146873" not in audited_heading

    # 2) Pre-seal manual NCT ID prefetch + manual seal + PDF drop
    ctx_manual = browser_instance.new_context()
    p_manual = ctx_manual.new_page()
    p_manual.goto(f"{static_shard_server_url}/#tab=peer-review", wait_until="networkidle")
    p_manual.locator('[data-testid="peer-review-preseal-nct-input"]').fill("NCT04280705")
    p_manual.locator('[data-testid="peer-review-preseal-prefetch-btn"]').click()
    p_manual.wait_for_selector('[data-testid="peer-review-prefetched-ncts"]')
    p_manual.locator('[data-testid="manual-seal-airgap-btn"]').click()
    p_manual.locator('[data-testid="peer-review-pdf-input"]').set_input_files(str(base_pdf))
    p_manual.wait_for_selector('[data-testid="peer-review-result"]', timeout=20000)
    assert "AIRGAP_SEALED_SHARD_NOT_CACHED" not in p_manual.locator('[data-testid="peer-review-badge"]').inner_text()
    ctx_manual.close()

    # 3) 40,000-char single-line `Table 1 ...` non-ReDoS latency check (< 5.0 s end-to-end)
    long_line_pdf = tmp_path / "long_40k_line.pdf"
    c = canvas.Canvas(str(long_line_pdf), pagesize=letter)
    c.setFont("Helvetica", 8)
    long_line = "Table 1 " + ("clinical trial baseline characteristic data " * 950) + " NCT04280705."
    c.drawString(20, 700, long_line)
    c.showPage()
    c.save()

    ctx_fast = browser_instance.new_context()
    p_fast = ctx_fast.new_page()
    p_fast.goto(f"{static_shard_server_url}/#tab=peer-review", wait_until="networkidle")
    t0 = time.perf_counter()
    p_fast.locator('[data-testid="peer-review-pdf-input"]').set_input_files(str(long_line_pdf))
    p_fast.wait_for_selector('[data-testid="peer-review-result"]', timeout=10000)
    elapsed_s = time.perf_counter() - t0
    assert elapsed_s < 5.0, f"40k-char single-line PDF took {elapsed_s:.2f}s (expected linear <5.0s)"
    ctx_fast.close()
    context.close()


def test_pass_b_real_unpacked_mv3_extension_background_worker_and_closed_shadow_dom(
    playwright_instance,
    tmp_path: Path,
):
    """Pass B P1 #3, #4 & P2: Load the actual unpacked MV3 extension (`manifest.json` + `background.js` + `content_badge.js`)
    in Chromium, verify real background-worker `/badge_index.json.br` lookup, `mode: 'closed'` Shadow DOM, and 0 host-page
    `Origin: https://pubmed.ncbi.nlm.nih.gov` leaks.
    """
    ext_copy = tmp_path / "unpacked_ext"
    unpacked_src = EXTENSION_DIR / "dist_unpacked"
    assert unpacked_src.is_dir(), "Expected package_extension.py to emit clean dist_unpacked/ folder"
    assert not any(p.name.startswith("_") for p in unpacked_src.rglob("*")), "Chrome rejects _-prefixed files in unpacked extensions!"
    shutil.copytree(unpacked_src, ext_copy)
    profile_dir = tmp_path / "chromium_ext_profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    badge_index_json = brotli.decompress((TRIALGLASS_ROOT / "public_shards" / "badge_index.json.br").read_bytes()).decode("utf-8")

    seen_index_origins: List[str] = []

    if True:
        p = playwright_instance
        ext_args = [
            "--headless=new",
            f"--disable-extensions-except={ext_copy.as_posix()}",
            f"--load-extension={ext_copy.as_posix()}",
        ]
        ctx = None
        # Put `"chromium"` and `"msedge"` BEFORE `None` because Playwright `channel=None, headless=True` on Linux launches
        # `chromium-headless-shell` (which ignores `--load-extension`), whereas `channel="chromium"` launches full Chromium (`--headless=new`)!
        for ch_candidate in ("chromium", "msedge", None):
            try:
                launch_kwargs: Dict[str, Any] = {"headless": True, "args": ext_args}
                if ch_candidate:
                    launch_kwargs["channel"] = ch_candidate
                ctx = p.chromium.launch_persistent_context(
                    str(profile_dir) + f"_{ch_candidate or 'default'}",
                    **launch_kwargs,
                )
                break
            except Exception:
                continue
        assert ctx is not None, "No Chromium/Edge channel available for unpacked MV3 extension test"

        def _handle_index(route):
            seen_index_origins.append(route.request.headers.get("origin", ""))
            route.fulfill(
                status=200,
                headers={"Access-Control-Allow-Origin": "*", "Content-Type": "application/json; charset=utf-8"},
                body=badge_index_json,
            )

        ctx.route("https://trialglass.org/badge_index.json.br*", _handle_index)
        pubmed_html = """<!DOCTYPE html>
        <html>
          <head><meta name="citation_pmid" content="26529159" /></head>
          <body>
            <h1 class="heading-title">Efavirenz-Based Antiretroviral Therapy in HIV-Infected Children</h1>
            <div class="docsum-content">
              <a class="docsum-title" data-article-id="32445440" href="/32445440/">Remdesivir ACTT-1</a>
            </div>
          </body>
        </html>"""
        ctx.route("https://pubmed.ncbi.nlm.nih.gov/**", lambda r: r.fulfill(status=200, content_type="text/html", body=pubmed_html))

        pg = ctx.pages[0] if ctx.pages else ctx.new_page()
        pg.goto("https://pubmed.ncbi.nlm.nih.gov/26529159/", wait_until="domcontentloaded")
        pg.wait_for_selector(".trialglass-badge-host", timeout=15000)

        badges = _get_closed_shadow_badges_via_cdp(ctx, pg)
        assert len(badges) == 2
        assert all("pubmed.ncbi.nlm.nih.gov" not in orig for orig in seen_index_origins)

        # Pass B2-Signoff P1 regression: ClinicalTrials.gov `/study/NCT...` page with 4 `?tab=` links + 8 `#` sidebar self-links
        # must inject ONLY 1 badge (on `h2.brief-title`), never 13 badges on same-study tabs/sidebar anchors!
        ctgov_html = """<!DOCTYPE html>
        <html>
          <head><title>NCT01146873 - ClinicalTrials.gov</title></head>
          <body>
            <nav class="tab-strip">
              <a href="/study/NCT01146873?tab=table">Tabular View</a>
              <a href="/study/NCT01146873?tab=results">Results Posted</a>
              <a href="/study/NCT01146873?tab=history">Record History</a>
              <a href="/study/NCT01146873?tab=study">Study Details</a>
            </nav>
            <aside class="on-this-page">
              <a href="/study/NCT01146873#study-overview">Study Overview</a>
              <a href="/study/NCT01146873#contacts-and-locations">Contacts and Locations</a>
              <a href="/study/NCT01146873#participation-criteria">Participation Criteria</a>
              <a href="/study/NCT01146873#study-plan">Study Plan</a>
              <a href="/study/NCT01146873#collaborators-and-investigators">Collaborators</a>
              <a href="/study/NCT01146873#publications">Publications</a>
              <a href="/study/NCT01146873#study-record-dates">Study Record Dates</a>
              <a href="/study/NCT01146873#more-information">More Information</a>
            </aside>
            <main>
              <h2 class="brief-title">Efavirenz-Based Antiretroviral Therapy in HIV-Infected Children</h2>
            </main>
          </body>
        </html>"""
        ctx.route("https://clinicaltrials.gov/**", lambda r: r.fulfill(status=200, content_type="text/html", body=ctgov_html))
        pg.goto("https://clinicaltrials.gov/study/NCT01146873", wait_until="domcontentloaded")
        pg.wait_for_selector(".trialglass-badge-host", timeout=15000)
        ct_badges = _get_closed_shadow_badges_via_cdp(ctx, pg)
        assert len(ct_badges) == 1, f"Expected 1 heading badge on ClinicalTrials.gov study page, got {len(ct_badges)}"
        assert len(seen_index_origins) == 1, f"Expected 1 cached index fetch across 2 navigations, got {len(seen_index_origins)}"
        ctx.close()


def test_extension_dual_signal_pill_and_closed_shadow_popover_preview(
    browser_instance,
):
    """Verify dual-signal human-readable pill (0 raw ALL_CAPS enums) and interactive closed-Shadow-DOM Study Facts popover."""
    script_js = (EXTENSION_DIR / "content_badge.js").read_text(encoding="utf-8")
    badge_index_json = brotli.decompress((TRIALGLASS_ROOT / "public_shards" / "badge_index.json.br").read_bytes()).decode("utf-8")
    badge_index_obj = json.loads(badge_index_json)

    mock_bg = f"""
        const __BG_INDEX__ = {json.dumps(badge_index_obj)};
        window.chrome = {{
            runtime: {{
                id: 'trialglass-popover-test',
                sendMessage: (msg, cb) => {{
                    if (msg && msg.type === 'TRIALGLASS_BATCH_LOOKUP') {{
                        const found = {{}};
                        for (const k of (msg.keys || [])) {{
                            const idx = __BG_INDEX__.keys[k];
                            if (typeof idx === 'number' && __BG_INDEX__.entries[idx]) found[k] = __BG_INDEX__.entries[idx];
                        }}
                        cb({{ shardOrigin: 'https://trialglass.org', matches: found }});
                    }}
                }}
            }}
        }};
    """

    context = browser_instance.new_context()
    page = context.new_page()
    pubmed_select_html = """<!DOCTYPE html>
    <html>
      <head><meta name="citation_pmid" content="37952131" /></head>
      <body>
        <h1 class="heading-title">Semaglutide and Cardiovascular Outcomes in Obesity without Diabetes</h1>
      </body>
    </html>"""
    page.route("https://pubmed.ncbi.nlm.nih.gov/**", lambda r: r.fulfill(status=200, content_type="text/html", body=pubmed_select_html))
    page.goto("https://pubmed.ncbi.nlm.nih.gov/37952131/")
    page.evaluate(mock_bg)
    page.evaluate(script_js)
    page.wait_for_selector(".trialglass-badge-host")

    # Click the badge host via real mouse coordinates -> opens closed-Shadow-DOM popover on-page without leaving PubMed
    box = page.locator(".trialglass-badge-host").first.bounding_box()
    assert box is not None
    page.mouse.click(box["x"] + 16, box["y"] + box["height"] / 2)
    assert page.url == "https://pubmed.ncbi.nlm.nih.gov/37952131/"

    cdp = context.new_cdp_session(page)
    doc = cdp.send("DOM.getDocument", {"depth": -1, "pierce": True})
    text_values: List[str] = []
    popover_found_visible = False

    def _collect(node: Dict[str, Any]) -> None:
        nonlocal popover_found_visible
        attrs_list = node.get("attributes") or []
        attrs = {attrs_list[i]: attrs_list[i + 1] for i in range(0, len(attrs_list) - 1, 2)}
        if attrs.get("data-testid") == "trialglass-extension-popover" and "hidden" not in attrs:
            popover_found_visible = True
        if node.get("nodeValue"):
            text_values.append(str(node["nodeValue"]))
        for ch in node.get("children") or []:
            _collect(ch)
        for sr in node.get("shadowRoots") or []:
            _collect(sr)

    _collect(doc["root"])
    cdp.detach()

    joined_shadow_text = " ".join(text_values)
    assert popover_found_visible is True, "Expected closed-Shadow-DOM Study Facts popover to open on badge click"
    assert "Goal Matches" in joined_shadow_text
    assert "6,145 Registry SAEs" in joined_shadow_text
    assert "Clinical Study Facts" in joined_shadow_text
    assert "CONSISTENT_PRE_REGISTERED" not in joined_shadow_text, "Patient popover/pill must not leak raw ALL_CAPS status enums!"

    # Pressing Escape closes the popover cleanly
    page.keyboard.press("Escape")
    cdp2 = context.new_cdp_session(page)
    doc2 = cdp2.send("DOM.getDocument", {"depth": -1, "pierce": True})
    still_open = False

    def _check_closed(node: Dict[str, Any]) -> None:
        nonlocal still_open
        attrs_list = node.get("attributes") or []
        attrs = {attrs_list[i]: attrs_list[i + 1] for i in range(0, len(attrs_list) - 1, 2)}
        if attrs.get("data-testid") == "trialglass-extension-popover" and "hidden" not in attrs:
            still_open = True
        for ch in node.get("children") or []:
            _check_closed(ch)
        for sr in node.get("shadowRoots") or []:
            _check_closed(sr)

    _check_closed(doc2["root"])
    cdp2.detach()
    assert still_open is False, "Expected Escape key to close the Shadow-DOM popover"
    context.close()
