/**
 * Dropzone-First Zero-Upload Local Peer-Review Manuscript Check (`web/src/components/PeerReviewDropzone.tsx`).
 *
 * Security & Execution Sequence on Dropped PDF:
 * 1. Reads local `File.arrayBuffer()` strictly inside volatile JS memory (`0` PDF bytes uploaded).
 * 2. Runs pure-RAM `peekNctIdsBeforePdfJs()` on content streams to detect `NCT\d{8}` and fetches ONLY the
 *    `k`-anonymous `/reg_shard/{sha256(nctId)[0:3]}.json.br` bucket (`0` requests to `clinicaltrials.gov`).
 * 3. Calls `sealCspAirGap()`, dynamically injecting `<meta http-equiv="Content-Security-Policy" content="connect-src 'none'">`
 *    into `<head>` strictly BEFORE `PDF.js` parses the manuscript.
 * 4. Runs pre-hydrated `PDF.js` section-slicing (`<= 1,500 tokens`) and local Zarin/CONSORT 5-element diffing while air-gapped.
 */

import { h } from "../lib/dom_jsx.ts";
import { AirGapAuditState } from "../lib/csp_airgap.ts";
import { SlicedManuscript } from "../lib/pdf_slicer.ts";
import { PeerReviewAuditResult, WebGpuHydrationState } from "../lib/peer_review_gpu.ts";
import { AudienceMode } from "./PatientView.tsx";

export interface PeerReviewDropzoneProps {
  audienceMode?: AudienceMode;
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
      {/* Primary Focal Point #1: Clean Confidential Manuscript PDF Dropzone */}
      <div
        className="dropzone-box"
        data-testid="manuscript-dropzone"
        onDragOver={handleDragOver}
        onDrop={handleDrop}
      >
        <div className="airgap-pill-strip">
          <span>{airGap.sealed ? "🔒 Air-Gap Sealed (connect-src 'none' Active)" : "🛡️ Zero-Upload Local Browser Audit"}</span>
        </div>
        <h3>Check an Unpublished Clinical-Trial Manuscript PDF Privately</h3>
        <p style="max-width: 66ch; margin: 0 auto; color: var(--ink-secondary); font-size: 0.94rem;">
          Your manuscript never leaves this device. TrialGlass locks browser network connections before parsing your PDF,
          slices <em>Abstract</em>, <em>Methods</em>, and <em>Safety</em> sections locally (&le; 1,500 tokens), and
          compares them against archived pre-completion <code>ClinicalTrials.gov</code> baselines.
        </p>
        <div>
          <label className="btn-primary file-label" htmlFor="peer-review-pdf-input">
            {processing ? "Auditing Locally in Browser Memory..." : "Select Confidential Manuscript PDF"}
          </label>
          <input
            id="peer-review-pdf-input"
            data-testid="peer-review-pdf-input"
            type="file"
            accept="application/pdf,.pdf"
            onChange={handleFileChange}
          />
        </div>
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

      {/* Audit Findings & 5-Element Diff Result */}
      {sliced && audit && (
        <div className="facts-box-shell" data-testid="peer-review-result">
          <div className="facts-header">
            <div>
              <div className="facts-super">
                <span className="facts-box-label">Confidential Peer-Review Report</span>
                <span className={`badge-tag badge-${audit.badge.toLowerCase()}`} data-testid="peer-review-badge">
                  {audit.badge} &mdash; {audit.registryMatchStatus}
                </span>
              </div>
              <h3>
                Manuscript Registry Check: <code>{audit.nctId ?? "No NCT Detected"}</code>
              </h3>
              <p className="meta-line">
                <strong>Pages Parsed:</strong> <span data-testid="pdf-page-count">{sliced.pageCount}</span> &bull;{" "}
                <strong>Raw Tokens:</strong> <span data-testid="pdf-raw-tokens">{sliced.totalRawTokens}</span> &bull;{" "}
                <strong>Section-Sliced Tokens:</strong>{" "}
                <strong data-testid="pdf-sliced-tokens">{sliced.slicedTokenCount}</strong> (&le; 1,500 cap) &bull;{" "}
                <strong>CSP Sealed Before PDF.js:</strong>{" "}
                <code data-testid="csp-sealed-before-pdfjs">{String(sliced.cspSealedBeforePdfJs)}</code>
              </p>
              <p className="meta-line">
                <strong>k-Anonymous Bucket Fetched:</strong>{" "}
                <code data-testid="fetched-reg-shard">
                  {audit.shardPrefixFetched ? `/reg_shard/${audit.shardPrefixFetched}.json.br` : "none"}
                </code>{" "}
                &bull; <strong>Extractor:</strong>{" "}
                <code data-testid="peer-review-extractor-mode">{audit.extractorMode}</code>{" "}
                &bull; <strong>Engine:</strong> {audit.executionBackend}
              </p>
              {manualNctNotice && (
                <p className="meta-line" data-testid="peer-review-manual-nct-notice">
                  <strong>NCT Selection Notice:</strong> {manualNctNotice}
                </p>
              )}
              {sliced.nctIds.length > 1 && (
                <div className="quick-pills" style="margin-top:0.5rem;" data-testid="peer-review-rendered-nct-pills">
                  <span style="font-size:0.83rem;margin-right:0.35rem;">Rendered NCTs in PDF:</span>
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
          </div>
          {audit.registryMatchStatus === "AIRGAP_SEALED_SHARD_NOT_CACHED" && (
            <div className="facts-action-toolbar">
              <button
                type="button"
                className="btn-outline"
                data-testid="reload-airgap-prefetch-btn"
                onClick={() => globalThis.location.reload()}
              >
                Reload Tab &amp; Enter {audit.nctId ?? "NCT ID"} in Pre-Seal Field
              </button>
            </div>
          )}

          <div className="facts-body">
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
              <div className="table-scroll" style="margin-top:0.65rem;">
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
        </div>
      )}

      {/* Compact Secondary Technical Verification & Pre-Seal Controls Card (Below Dropzone) */}
      <div className="hero-box" data-testid="webgpu-optin-box" style="padding: 1.05rem 1.3rem;">
        <div
          className="airgap-banner"
          data-testid="airgap-status-banner"
          style="margin-top:0; margin-bottom: 0.85rem;"
        >
          <div>
            <strong style="font-size:0.88rem;">
              {airGap.sealed
                ? "Phase-2 W3C CSP Air-Gap Sealed (connect-src 'none' & worker-src 'none' Active)"
                : "Phase-1 Two-Phase CSP Ready (Same-Origin PDF.js Worker + 12-Bit Prefix Bucket Only)"}
            </strong>
            <p>
              Before <code>PDF.js</code> parses pages under its dedicated Worker <code>connect-src 'none'</code> policy,
              TrialGlass prefetches only the 3-hex <code>/reg_shard/&#123;3_hex&#125;.json.br</code> bucket and seals browser
              egress.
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
              {sealingPending ? "Sealing..." : "Seal connect-src 'none' Now"}
            </button>
          )}
        </div>

        <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:0.75rem;">
          <div>
            <strong style="font-size:0.86rem;color:var(--heading-ink);">
              Advanced Pre-Seal Prefetch &amp; Optional Local WebGPU Extractor (<code>{webGpuHydration.modelId}</code> &bull;{" "}
              {webGpuHydration.estimatedVramMb} MB &lt; 1.8 GB)
            </strong>
            <p className="rationale-note" style="margin:0.2rem 0 0;" data-testid="webgpu-hydration-status">
              Engine Status: <code>{webGpuHydration.status}</code>
              {webGpuHydration.hydratedBeforeCspSeal && webGpuHydration.status === "READY_HYDRATED"
                ? " — Local WebGPU hydrated prior to CSP seal (100% gated by byte-exact quote verifier)."
                : webGpuHydration.fallbackReason
                ? ` — ${webGpuHydration.fallbackReason}`
                : " — Default: deterministic local TypeScript Zarin-5-element extractor (0 external weights downloaded)."}
            </p>
          </div>
          {!airGap.sealed && webGpuHydration.status !== "READY_HYDRATED" && (
            <button
              type="button"
              className="btn-subtle"
              data-testid="webgpu-optin-btn"
              disabled={processing || webGpuHydration.status === "HYDRATING_PHASE1"}
              onClick={onOptInWebGpuHydrate}
            >
              {webGpuHydration.status === "HYDRATING_PHASE1"
                ? "Hydrating Local WebGPU..."
                : "Opt-In: Pre-Hydrate Local WebGPU"}
            </button>
          )}
        </div>

        {!airGap.sealed && (
          <form
            className="search-bar"
            style="margin: 0.65rem 0 0;"
            onSubmit={(ev: Event) => {
              ev.preventDefault();
              onPrefetchManualNct();
            }}
          >
            <input
              type="text"
              data-testid="peer-review-preseal-nct-input"
              value={manualNctInput}
              placeholder="Optional Pre-Seal NCT ID (e.g., NCT04280705 — useful for Chrome/Edge CID-font PDFs before manual seal)"
              aria-label="Optional Pre-Seal NCT ID to prefetch 3-hex registry bucket prior to connect-src none"
              onInput={(ev: Event) => onManualNctInputChange((ev.currentTarget as HTMLInputElement).value)}
              style="padding: 0.55rem 0.85rem; font-size: 0.88rem;"
            />
            <button
              type="submit"
              className="btn-outline"
              data-testid="peer-review-preseal-prefetch-btn"
              disabled={processing}
              style="padding: 0.55rem 0.95rem; font-size: 0.84rem;"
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
    </section>
  );
}
