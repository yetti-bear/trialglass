/**
 * Zero-Upload Local Peer-Review Manuscript Dropzone (`MISSION_SPEC.md` §2, Milestone 3b, & `T7`).
 *
 * Security & Execution Sequence on Dropped PDF:
 * 1. Reads local `File.arrayBuffer()` strictly inside volatile JS memory.
 * 2. Runs pure-RAM `peekNctIdsBeforePdfJs()` to detect `NCT\d{8}` and fetches ONLY the
 *    `k`-anonymous `/reg_shard/{sha256(nctId)[0:3]}.json.br` bucket (`0` requests to
 *    `clinicaltrials.gov`, `0` single-NCT leaks).
 * 3. Calls `sealCspAirGap()`, dynamically injecting
 *    `<meta http-equiv="Content-Security-Policy" content="connect-src 'none'">` into `<head>`
 *    **strictly BEFORE `PDF.js` parses the manuscript**.
 * 4. Runs pre-hydrated `PDF.js` section-slicing (`sliceManuscriptPdf`, capped to `<= 1,500 tokens`)
 *    and local Zarin/CONSORT 5-element diffing (`auditSlicedManuscriptLocally`) while completely air-gapped.
 */

import { h } from "../lib/dom_jsx.ts";
import { AirGapAuditState } from "../lib/csp_airgap.ts";
import { SlicedManuscript } from "../lib/pdf_slicer.ts";
import { PeerReviewAuditResult, WebGpuHydrationState } from "../lib/peer_review_gpu.ts";

export interface PeerReviewDropzoneProps {
  processing: boolean;
  sealingPending?: boolean;
  statusMessage: string;
  airGap: AirGapAuditState;
  webGpuHydration: WebGpuHydrationState;
  manualNctInput: string;
  manualNctNotice?: string | null;
  prefetchedNcts: string[];
  sliced: SlicedManuscript | null;
  audit: PeerReviewAuditResult | null;
  error: string | null;
  onManualNctInputChange: (val: string) => void;
  onPrefetchManualNct: () => void;
  onSelectRenderedNct: (nctId: string) => void;
  onDropPdfFile: (file: File) => void;
  onManualSealNow: () => void;
  onOptInWebGpuHydrate: () => void;
}

export function PeerReviewDropzone(props: PeerReviewDropzoneProps): Node {
  const {
    processing,
    sealingPending,
    statusMessage,
    airGap,
    webGpuHydration,
    manualNctInput,
    manualNctNotice,
    prefetchedNcts,
    sliced,
    audit,
    error,
    onManualNctInputChange,
    onPrefetchManualNct,
    onSelectRenderedNct,
    onDropPdfFile,
    onManualSealNow,
    onOptInWebGpuHydrate,
  } = props;

  const handleFileChange = (ev: Event) => {
    const input = ev.currentTarget as HTMLInputElement;
    const f = input.files?.[0];
    if (f) onDropPdfFile(f);
  };

  const handleDragOver = (ev: DragEvent) => {
    ev.preventDefault();
  };

  const handleDrop = (ev: DragEvent) => {
    ev.preventDefault();
    const f = ev.dataTransfer?.files?.[0];
    if (f) onDropPdfFile(f);
  };

  return (
    <section className="panel" data-testid="peer-review-panel">
      <div className="airgap-banner" data-testid="airgap-status-banner">
        <div>
          <strong>
            {airGap.sealed
              ? "PHASE 2 W3C CSP AIR-GAP SEALED (connect-src 'none' ACTIVE)"
              : "PHASE 1 HYDRATION READY (Same-Origin Worker + k-Anonymous Shard Only)"}
          </strong>
          <p>
            Manuscript PDF bytes are parsed strictly in local browser memory (0 PDF bytes uploaded). Before{" "}
            <code>PDF.js</code> runs under its dedicated Worker <code>connect-src 'none'</code> CSP, TrialGlass prefetches
            only the 12-bit 3-hex prefix <code>/reg_shard/&#123;3_hex&#125;.json.br</code> bucket (median 2 census RCTs/bucket)
            and injects dynamic{" "}
            <code>&lt;meta http-equiv="Content-Security-Policy" content="connect-src 'none'; worker-src 'none'"&gt;</code>.
            Authoritative trial selection requires post-render <code>PDF.js</code> text confirmation.
          </p>
        </div>
        {!airGap.sealed && (
          <button
            type="button"
            className="btn-outline"
            data-testid="manual-seal-airgap-btn"
            disabled={Boolean(sealingPending)}
            onClick={onManualSealNow}
          >
            {sealingPending ? "Hydrating Worker & Sealing..." : "Seal connect-src 'none' Immediately"}
          </button>
        )}
      </div>

      <div className="hero-box" data-testid="webgpu-optin-box">
        <div className="overall-banner" style="padding:0.75rem 1rem;">
          <div>
            <strong>
              Deterministic Local TypeScript Extractor + Opt-In Pre-Hydrated WebGPU Hook (
              <code>{webGpuHydration.modelId}</code> &bull; {webGpuHydration.estimatedVramMb} MB &lt; 1.8 GB VRAM)
            </strong>
            <p className="rationale-note" style="margin:0.25rem 0 0;" data-testid="webgpu-hydration-status">
              Status: <code>{webGpuHydration.status}</code>
              {webGpuHydration.hydratedBeforeCspSeal && webGpuHydration.status === "READY_HYDRATED"
                ? " — Local WebGPU engine hydrated prior to Phase-2 connect-src 'none' seal (gated 100% by byte-exact quote verifier)."
                : webGpuHydration.fallbackReason
                ? ` — ${webGpuHydration.fallbackReason}`
                : " — Default: 100% deterministic local TypeScript Zarin-5-element extractor (static web bundle omits 1.1 GB model weights by default; opt-in loads same-origin /models/... or local engine factory prior to Phase-2 CSP seal)."}
            </p>
          </div>
          {!airGap.sealed && webGpuHydration.status !== "READY_HYDRATED" && (
            <button
              type="button"
              className="btn-outline"
              data-testid="webgpu-optin-btn"
              disabled={processing || webGpuHydration.status === "HYDRATING_PHASE1"}
              onClick={onOptInWebGpuHydrate}
            >
              {webGpuHydration.status === "HYDRATING_PHASE1"
                ? "Hydrating Local WebGPU..."
                : "Opt-In: Pre-Hydrate Local WebGPU (<1.8 GB)"}
            </button>
          )}
        </div>
        {!airGap.sealed && (
          <form
            className="search-bar"
            style="margin-top:0.65rem;"
            onSubmit={(ev: Event) => {
              ev.preventDefault();
              onPrefetchManualNct();
            }}
          >
            <input
              type="text"
              data-testid="peer-review-preseal-nct-input"
              value={manualNctInput}
              placeholder="Optional Pre-Seal NCT ID (e.g. NCT04280705 — recommended for Chrome/Edge Skia CID-font PDFs)"
              aria-label="Optional Pre-Seal NCT ID to prefetch 3-hex registry bucket prior to connect-src none"
              onInput={(ev: Event) => onManualNctInputChange((ev.currentTarget as HTMLInputElement).value)}
            />
            <button
              type="submit"
              className="btn-outline"
              data-testid="peer-review-preseal-prefetch-btn"
              disabled={processing}
            >
              Prefetch 3-Hex Bucket
            </button>
          </form>
        )}
        {prefetchedNcts.length > 0 && (
          <p className="rationale-note" style="margin:0.4rem 0 0;" data-testid="peer-review-prefetched-ncts">
            Pre-cached 3-hex buckets in volatile RAM: <code>{prefetchedNcts.join(", ")}</code>
          </p>
        )}
      </div>

      <div
        className="dropzone-box"
        data-testid="manuscript-dropzone"
        onDragOver={handleDragOver}
        onDrop={handleDrop}
      >
        <h3>Drop Confidential Unpublished RCT Manuscript PDF Here</h3>
        <p>
          Deterministic <code>PDF.js</code> section-slicer isolates <em>Abstract</em>, <em>Methods (Endpoints)</em>, and{" "}
          <em>Safety Tables</em> into <strong>&le; 1,500 tokens</strong> so 4–8 GB laptops never OOM.
        </p>
        <label className="btn-primary file-label" htmlFor="peer-review-pdf-input">
          {processing ? "Auditing Locally in RAM..." : "Select Unpublished Manuscript PDF"}
        </label>
        <input
          id="peer-review-pdf-input"
          data-testid="peer-review-pdf-input"
          type="file"
          accept="application/pdf,.pdf"
          onChange={handleFileChange}
        />
        {statusMessage && (
          <p className="status-line" data-testid="peer-review-progress">
            {statusMessage}
          </p>
        )}
      </div>

      {error && (
        <div className="alert-card badge-red" data-testid="peer-review-error">
          <strong>Local PDF Audit Error:</strong> {error}
        </div>
      )}

      {sliced && audit && (
        <div className="audit-result" data-testid="peer-review-result">
          <div className={`overall-banner badge-${audit.badge.toLowerCase()}`}>
            <div>
              <span className="badge-tag" data-testid="peer-review-badge">
                {audit.badge} — {audit.registryMatchStatus}
              </span>
              <h3>
                Confidential Manuscript Audit: <code>{audit.nctId ?? "No NCT Detected"}</code>
              </h3>
              <p className="meta-line">
                <strong>Pages Parsed:</strong> <span data-testid="pdf-page-count">{sliced.pageCount}</span> &bull;{" "}
                <strong>Raw Manuscript Tokens:</strong> <span data-testid="pdf-raw-tokens">{sliced.totalRawTokens}</span> &bull;{" "}
                <strong>Section-Sliced Tokens:</strong>{" "}
                <strong data-testid="pdf-sliced-tokens">{sliced.slicedTokenCount}</strong> (&le; 1,500 cap) &bull;{" "}
                <strong>CSP Sealed Before PDF.js:</strong>{" "}
                <code data-testid="csp-sealed-before-pdfjs">{String(sliced.cspSealedBeforePdfJs)}</code>
              </p>
              <p className="meta-line">
                <strong>k-Anonymous Shard Fetched:</strong>{" "}
                <code data-testid="fetched-reg-shard">
                  {audit.shardPrefixFetched ? `/reg_shard/${audit.shardPrefixFetched}.json.br` : "none"}
                </code>{" "}
                &bull; <strong>Extractor Mode:</strong>{" "}
                <code data-testid="peer-review-extractor-mode">{audit.extractorMode}</code>{" "}
                &bull; <strong>Compute Engine:</strong> {audit.executionBackend}
              </p>
              {manualNctNotice && (
                <p className="meta-line" data-testid="peer-review-manual-nct-notice">
                  <strong>NCT Selection Notice:</strong> {manualNctNotice}
                </p>
              )}
              {sliced.nctIds.length > 1 && (
                <div className="quick-pills" style="margin-top:0.45rem;" data-testid="peer-review-rendered-nct-pills">
                  <span style="font-size:0.85rem;margin-right:0.4rem;">Rendered NCTs in PDF:</span>
                  {sliced.nctIds.map((id) => (
                    <button
                      type="button"
                      className="pill-btn"
                      data-testid={`peer-review-select-${id}`}
                      onClick={() => onSelectRenderedNct(id)}
                    >
                      {id}
                    </button>
                  ))}
                </div>
              )}
              {audit.webGpuQuoteRejected && (
                <p className="meta-line" data-testid="webgpu-quote-gate-notice">
                  <strong>Byte-Exact Quote Gate Active:</strong> Non-verbatim WebGPU quote rejected (
                  <code>{audit.webGpuRejectionReason}</code>) &rarr; automatic deterministic CPU/WASM fallback verified.
                </p>
              )}
            </div>
            {audit.registryMatchStatus === "AIRGAP_SEALED_SHARD_NOT_CACHED" && (
              <button
                type="button"
                className="btn-outline"
                data-testid="reload-airgap-prefetch-btn"
                onClick={() => globalThis.location.reload()}
              >
                Reload Tab &amp; Enter {audit.nctId ?? "NCT ID"} in Pre-Seal Field
              </button>
            )}
          </div>

          <div className="doctor-questions-box" data-testid="peer-review-findings">
            <h4>Automated Peer-Reviewer Findings</h4>
            <ul>
              {audit.findings.map((f) => (
                <li>{f}</li>
              ))}
            </ul>
          </div>

          <div className="proof-section">
            <h4>Extracted Manuscript vs. Longitudinal AACT Registry 5-Element Comparison</h4>
            <div className="table-scroll">
              <table className="proof-table" data-testid="peer-review-diff-table">
                <thead>
                  <tr>
                    <th>CONSORT Element</th>
                    <th>
                      AACT Historical Baseline (<code>v_baseline</code>)
                    </th>
                    <th>
                      Current Registry (<code>v_final</code>)
                    </th>
                    <th>Dropped Unpublished Manuscript PDF</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td><strong>1. Domain</strong></td>
                    <td>{audit.registryRecord?.v_baseline.primary_outcomes_5elements[0]?.domain ?? "N/A (Unlisted NCT)"}</td>
                    <td>{audit.registryRecord?.v_final.primary_outcomes_5elements[0]?.domain ?? "N/A (Unlisted NCT)"}</td>
                    <td>{audit.manuscriptPrimary5Elements.domain}</td>
                  </tr>
                  <tr>
                    <td><strong>2. Measurement</strong></td>
                    <td>
                      {audit.registryRecord?.v_baseline.primary_outcomes_5elements[0]?.specific_measurement ??
                        "N/A (Unlisted NCT)"}
                    </td>
                    <td>
                      {audit.registryRecord?.v_final.primary_outcomes_5elements[0]?.specific_measurement ??
                        "N/A (Unlisted NCT)"}
                    </td>
                    <td>{audit.manuscriptPrimary5Elements.specific_measurement}</td>
                  </tr>
                  <tr>
                    <td><strong>3. Metric</strong></td>
                    <td>{audit.registryRecord?.v_baseline.primary_outcomes_5elements[0]?.specific_metric ?? "—"}</td>
                    <td>{audit.registryRecord?.v_final.primary_outcomes_5elements[0]?.specific_metric ?? "—"}</td>
                    <td>{audit.manuscriptPrimary5Elements.specific_metric}</td>
                  </tr>
                  <tr>
                    <td><strong>4. Aggregation</strong></td>
                    <td>{audit.registryRecord?.v_baseline.primary_outcomes_5elements[0]?.aggregation_method ?? "—"}</td>
                    <td>{audit.registryRecord?.v_final.primary_outcomes_5elements[0]?.aggregation_method ?? "—"}</td>
                    <td>{audit.manuscriptPrimary5Elements.aggregation_method}</td>
                  </tr>
                  <tr>
                    <td><strong>5. Time-Point</strong></td>
                    <td>{audit.registryRecord?.v_baseline.primary_outcomes_5elements[0]?.time_point ?? "—"}</td>
                    <td>{audit.registryRecord?.v_final.primary_outcomes_5elements[0]?.time_point ?? "—"}</td>
                    <td>{audit.manuscriptPrimary5Elements.time_point}</td>
                  </tr>
                  <tr>
                    <td><strong>Byte-Exact Quote</strong></td>
                    <td>
                      <q>{audit.registryRecord?.v_baseline.primary_outcomes_5elements[0]?.verbatim_quote ?? "—"}</q>
                    </td>
                    <td>
                      <q>{audit.registryRecord?.v_final.primary_outcomes_5elements[0]?.verbatim_quote ?? "—"}</q>
                    </td>
                    <td>
                      <q>{audit.manuscriptPrimary5Elements.verbatim_quote}</q>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <details className="slice-preview">
            <summary>Inspect Deterministic Section-Sliced Token Input ({sliced.slicedTokenCount} tokens)</summary>
            <pre data-testid="sliced-text-preview">{sliced.combinedSliceText}</pre>
          </details>

          <footer className="statutory-footer" data-testid="peer-review-statutory-notice">
            Non-device educational &amp; research software notice: Not intended for medical diagnosis or treatment, and not a
            medical device under 21 U.S.C. Section 321(h) or 21st Century Cures Act Section 3060(a) (21 U.S.C. Section
            360j(o)). Displays neutral, verbatim side-by-side comparisons of archived public federal clinical-trial records
            against manuscript text.
          </footer>
        </div>
      )}
    </section>
  );
}
