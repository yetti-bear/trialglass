/**
 * Deterministic Client-Side `PDF.js` Section Slicer (`MISSION_SPEC.md` §2 & `T7`).
 *
 * Architectural & Security Invariants:
 * 1. Pre-hydrates local same-origin `/assets/pdf.worker.min.mjs` during Phase 1 Boot so zero
 *    worker or network fetches are needed after Phase 2 `<meta connect-src 'none'>` seals egress.
 * 2. Provides `peekNctIdsBeforePdfJs()` using native browser `DecompressionStream('deflate')`
 *    in RAM to locate `NCT\d{8}` identifiers from PDF byte streams *before* `PDF.js` runs,
 *    allowing `/reg_shard/{3_hex}.json.br` to be fetched and `<meta connect-src 'none'>` to be
 *    injected into `document.head` **strictly BEFORE `PDF.js` parses the manuscript**.
 * 3. Deterministically slices *Abstract*, *Methods (Outcomes/Endpoints)*, and *Results/Safety Tables*
 *    and enforces a hard token ceiling of `<= 1,500 tokens` (`<= 2,000` max per `T7(d)`).
 */

import { isCspAirGapSealed } from "./csp_airgap.ts";

export interface SlicedManuscript {
  nctIds: string[];
  pageCount: number;
  totalRawTokens: number;
  slicedTokenCount: number;
  abstractSlice: string;
  methodsOutcomesSlice: string;
  safetyTablesSlice: string;
  combinedSliceText: string;
  cspSealedBeforePdfJs: boolean;
  pdfJsStartPerfNow: number;
}

// Dynamic module handle for same-origin `/assets/pdf.min.mjs`
// deno-lint-ignore no-explicit-any
let pdfjsLibPromise: Promise<any> | null = null;
let prewarmedWorker: Worker | null = null;

let workerFatalError: Error | null = null;

export async function hydratePdfJsRuntime(): Promise<void> {
  if (workerFatalError) {
    throw workerFatalError;
  }
  // Resolve build-stamped content-hashed PDF.js asset paths if injected by build_pages_dist.py (fallback to dev /assets/*)
  // deno-lint-ignore no-explicit-any
  const g = globalThis as Record<string, any>;
  const modulePath = typeof g.__TRIALGLASS_PDF_MODULE_URL__ === "string" && g.__TRIALGLASS_PDF_MODULE_URL__
    ? g.__TRIALGLASS_PDF_MODULE_URL__
    : "/assets/pdf.min.mjs";
  const workerPath = typeof g.__TRIALGLASS_PDF_WORKER_URL__ === "string" && g.__TRIALGLASS_PDF_WORKER_URL__
    ? g.__TRIALGLASS_PDF_WORKER_URL__
    : "/assets/pdf.worker.min.mjs";

  if (!pdfjsLibPromise) {
    const pdfModuleUrl = new URL(modulePath, globalThis.location.origin).href;
    pdfjsLibPromise = import(pdfModuleUrl).catch((err) => {
      pdfjsLibPromise = null;
      throw err;
    });
  }
  const pdfjs = await pdfjsLibPromise;
  if (!prewarmedWorker) {
    if (isCspAirGapSealed()) {
      throw new Error("Local PDF.js worker unavailable after Phase-2 CSP seal; reload tab to re-hydrate worker.");
    }
    const w = new Worker(workerPath, { type: "module" });
    w.addEventListener("error", (ev: ErrorEvent) => {
      workerFatalError = new Error(`Local PDF.js worker failed (${ev.message || "worker error"}); reload tab.`);
      if (prewarmedWorker === w) {
        prewarmedWorker = null;
      }
    });
    prewarmedWorker = w;
    pdfjs.GlobalWorkerOptions.workerPort = prewarmedWorker;
  }
}

export function isPdfJsRuntimeHydrated(): boolean {
  return prewarmedWorker !== null && workerFatalError === null;
}

export function estimateTokens(text: string): number {
  const trimmed = text.trim();
  if (!trimmed) return 0;
  return trimmed.split(/\s+/).length;
}

function capTextToTokens(text: string, maxTokens: number, maxChars: number = maxTokens * 10): string {
  const words = text.trim().split(/\s+/).filter(Boolean);
  const tokenCapped = words.length <= maxTokens ? words.join(" ") : words.slice(0, maxTokens).join(" ");
  return tokenCapped.length <= maxChars ? tokenCapped : tokenCapped.slice(0, maxChars);
}

function splitOverlongLine(line: string, maxLineChars: number = 380): string[] {
  const capped = line.length > 250_000 ? line.slice(0, 250_000) : line;
  if (capped.length <= maxLineChars) return [capped];
  const chunks: string[] = [];
  let pos = 0;
  while (pos < capped.length) {
    let end = Math.min(capped.length, pos + maxLineChars);
    if (end < capped.length && end > pos + 80) {
      // Search strictly within `[pos + 80, end)` so even multi-megabyte space-free lines run in guaranteed O(N) time (`Pass B1 P2`)
      const relSpace = capped.slice(pos + 80, end).lastIndexOf(" ");
      if (relSpace >= 0) end = pos + 80 + relSpace;
    }
    const seg = capped.slice(pos, end).trim();
    if (seg.length >= 12) chunks.push(seg);
    pos = end + (capped[end] === " " ? 1 : 0);
  }
  return chunks;
}

async function tryInflateStream(compressed: Uint8Array, format: CompressionFormat): Promise<string> {
  if (typeof DecompressionStream === "undefined") return "";
  try {
    const ds = new DecompressionStream(format);
    const writer = ds.writable.getWriter();
    // Copy slice so underlying pdfBytes buffer stays un-detached; attach .catch to prevent unhandled rejections
    writer.write(compressed.slice()).catch(() => {});
    writer.close().catch(() => {});
    const reader = ds.readable.getReader();
    const chunks: Uint8Array[] = [];
    let total = 0;
    while (total < 262144) {
      const { done, value } = await reader.read();
      if (done || !value) break;
      chunks.push(value);
      total += value.byteLength;
    }
    const merged = new Uint8Array(total);
    let offset = 0;
    for (const c of chunks) {
      merged.set(c, offset);
      offset += c.byteLength;
    }
    return new TextDecoder("latin1").decode(merged);
  } catch {
    return "";
  }
}

function decodeAdobeAscii85(input: Uint8Array): Uint8Array | null {
  // Trim trailing whitespace and check for Adobe ASCII85 `~>` EOD marker
  let end = input.length;
  while (end > 0 && (input[end - 1] === 0x0a || input[end - 1] === 0x0d || input[end - 1] === 0x20 || input[end - 1] === 0x09)) {
    end--;
  }
  if (end < 2 || input[end - 2] !== 0x7e || input[end - 1] !== 0x3e) {
    return null; // Not `~>` terminated ASCII85
  }
  let start = 0;
  if (end >= 4 && input[0] === 0x3c && input[1] === 0x7e) {
    start = 2; // Optional `<~` prefix
  }
  const bodyEnd = end - 2;
  const out: number[] = [];
  const tuple: number[] = [];

  for (let i = start; i < bodyEnd; i++) {
    const ch = input[i];
    if (ch === 0x20 || ch === 0x09 || ch === 0x0a || ch === 0x0d || ch === 0x0c || ch === 0x00) {
      continue;
    }
    if (ch === 0x7a && tuple.length === 0) {
      // 'z' shorthand for four 0x00 bytes
      out.push(0, 0, 0, 0);
      continue;
    }
    if (ch < 33 || ch > 117) return null;
    tuple.push(ch - 33);
    if (tuple.length === 5) {
      const val =
        tuple[0] * 52200625 +
        tuple[1] * 614125 +
        tuple[2] * 7225 +
        tuple[3] * 85 +
        tuple[4];
      out.push((val >>> 24) & 0xff, (val >>> 16) & 0xff, (val >>> 8) & 0xff, val & 0xff);
      tuple.length = 0;
    }
  }

  if (tuple.length >= 2) {
    const rem = tuple.length;
    while (tuple.length < 5) tuple.push(84); // Pad with 'u' (84)
    const val =
      tuple[0] * 52200625 +
      tuple[1] * 614125 +
      tuple[2] * 7225 +
      tuple[3] * 85 +
      tuple[4];
    const bytes = [(val >>> 24) & 0xff, (val >>> 16) & 0xff, (val >>> 8) & 0xff, val & 0xff];
    for (let j = 0; j < rem - 1; j++) out.push(bytes[j]);
  }

  return new Uint8Array(out);
}

function decodeHexStringsInBlock(block: string): string {
  // Decode `<4e435430...>` ASCII-hex and `<004e00430054...>` UTF-16BE hex strings inside BT..ET blocks (`Pass B P1 #6`)
  return block.replace(/<([0-9a-fA-F\s]{16,400})>/g, (_m, hexRaw: string) => {
    const clean = hexRaw.replace(/\s+/g, "");
    if (clean.length < 16) return " ";
    const even = clean.length % 2 === 0 ? clean : clean + "0";
    let ascii = "";
    for (let i = 0; i < even.length; i += 2) {
      const code = Number.parseInt(even.slice(i, i + 2), 16);
      if (code >= 0x20 && code <= 0x7e) {
        ascii += String.fromCharCode(code);
      }
    }
    return ` ${ascii} `;
  });
}

function extractNctsFromBtEtTextBlocks(contentStreamText: string, out: Set<string>): void {
  // Scan only `BT ... ET` text blocks (never `/Info` or `<x:xmpmeta>` metadata dictionaries — M2);
  // post-seal `sliceManuscriptPdf()` MUST still confirm that a peeked NCT was actually rendered by `PDF.js`!
  let searchFrom = 0;
  while (searchFrom < contentStreamText.length && out.size < 6) {
    const btIdx = contentStreamText.indexOf("BT", searchFrom);
    if (btIdx === -1) break;
    const etIdx = contentStreamText.indexOf("ET", btIdx + 2);
    const block = etIdx === -1
      ? contentStreamText.slice(btIdx + 2)
      : contentStreamText.slice(btIdx + 2, etIdx);
    const unescaped = block
      .replace(/\\([0-7]{3})/g, (_m, oct: string) => String.fromCharCode(Number.parseInt(oct, 8)))
      .replace(/\\\(/g, "(")
      .replace(/\\\)/g, ")");
    for (const nm of unescaped.matchAll(/NCT\d{8}/gi)) {
      out.add(nm[0].toUpperCase());
    }
    const collapsedTj = unescaped.replace(/\)\s*(?:-?\d+(?:\.\d+)?\s*)?\(/g, "");
    for (const nm of collapsedTj.matchAll(/NCT\d{8}/gi)) {
      out.add(nm[0].toUpperCase());
    }
    if (block.includes("<")) {
      const hexDecoded = decodeHexStringsInBlock(block);
      for (const nm of hexDecoded.matchAll(/NCT\d{8}/gi)) {
        out.add(nm[0].toUpperCase());
      }
    }
    if (etIdx === -1) break;
    searchFrom = etIdx + 2;
  }
}

/**
 * Pure-RAM pre-parse `NCT\d{8}` candidate scan over `BT ... ET` content streams (`FlateDecode` / `ASCII85Decode` + uncompressed,
 * strictly ignoring `/Info` and `<x:xmpmeta>` metadata — M2) so candidate `/reg_shard/{3_hex}.json.br` buckets can be prefetched
 * BEFORE locking `<meta connect-src 'none'>`. Authoritative trial selection strictly awaits `PDF.js` rendered `sliced.nctIds`!
 */
export async function peekNctIdsBeforePdfJs(pdfBytes: Uint8Array): Promise<string[]> {
  const found = new Set<string>();
  const latin = new TextDecoder("latin1").decode(pdfBytes);

  // Inspect up to 120 PDF `stream ... endstream` blocks in RAM without stopping on the first hit (so decoy/citation streams cannot mask the trial NCT)
  const streamRegex = /(?<!end)stream\r?\n/g;
  let match: RegExpExecArray | null;
  let inspected = 0;
  while ((match = streamRegex.exec(latin)) !== null && inspected < 120 && found.size < 6) {
    const startOffset = match.index + match[0].length;
    const endIdx = latin.indexOf("endstream", startOffset);
    if (endIdx === -1) break;
    let endOffset = endIdx;
    if (latin[endOffset - 1] === "\n") endOffset--;
    if (latin[endOffset - 1] === "\r") endOffset--;
    const rawSlice = pdfBytes.subarray(startOffset, endOffset);
    if (rawSlice.byteLength > 8 && rawSlice.byteLength < 524288) {
      // Skip raw XMP XML metadata streams (`<x:xmpmeta` / `<?xpacket`) even when preceded by whitespace padding > 128 bytes
      const headPreview = latin.slice(startOffset, Math.min(endOffset, startOffset + 2048));
      if (headPreview.includes("xmpmeta") || headPreview.includes("<?xpacket")) {
        continue;
      }
      inspected++;
      if (headPreview.includes("BT") || latin.slice(startOffset, Math.min(endOffset, startOffset + 4096)).includes("BT")) {
        extractNctsFromBtEtTextBlocks(latin.slice(startOffset, endOffset), found);
      }
      const a85Decoded = decodeAdobeAscii85(rawSlice);
      const flateCandidate = a85Decoded ?? rawSlice;
      let inflated = await tryInflateStream(flateCandidate, "deflate");
      if (!inflated) inflated = await tryInflateStream(flateCandidate, "deflate-raw");
      if (inflated && !inflated.includes("xmpmeta") && !inflated.includes("<?xpacket")) {
        extractNctsFromBtEtTextBlocks(inflated, found);
      }
    }
  }

  return Array.from(found);
}

/**
 * Run pre-hydrated `PDF.js` over the manuscript bytes (strictly AFTER `connect-src 'none'` is active!)
 * and deterministically slice *Abstract / Methods-Outcomes / Safety Tables* into `<= 1,500 tokens`.
 */
export async function sliceManuscriptPdf(
  pdfBytes: Uint8Array,
  maxTotalTokens: number = 1500,
): Promise<SlicedManuscript> {
  await hydratePdfJsRuntime();
  const pdfjs = await pdfjsLibPromise;

  const cspSealedBeforePdfJs = isCspAirGapSealed();
  const pdfJsStartPerfNow = performance.now();

  // Clone buffer because PDF.js transfers the ArrayBuffer to its pre-hydrated Worker via postMessage
  const workerCopy = pdfBytes.slice();
  const loadingTask = pdfjs.getDocument({
    data: workerCopy,
    isEvalSupported: false,
    useSystemFonts: true,
    disableAutoFetch: true,
    disableStream: true,
  });
  const doc = await Promise.race([
    loadingTask.promise,
    new Promise<never>((_, reject) => {
      if (workerFatalError) {
        reject(workerFatalError);
        return;
      }
      prewarmedWorker?.addEventListener(
        "error",
        () => reject(workerFatalError ?? new Error("Local PDF.js worker failed; reload tab.")),
        { once: true },
      );
    }),
  ]);
  const pageCount: number = doc.numPages;

  const nctSet = new Set<string>();
  const pageTexts: string[] = [];

  for (let p = 1; p <= pageCount; p++) {
    const page = await doc.getPage(p);
    const content = await page.getTextContent();
    // Reconstruct lines preserving reading order via PDF `(x, y)` transform coordinates
    const items = (content.items as Array<{ str?: string; transform?: number[] }>).filter(
      (it) => typeof it.str === "string" && it.str.length > 0,
    );
    let lines: string[] = [];
    let currentLine: string[] = [];
    let lastY: number | null = null;
    for (const it of items) {
      const y = it.transform ? Math.round(it.transform[5]) : null;
      if (lastY !== null && y !== null && Math.abs(y - lastY) > 4) {
        if (currentLine.length) lines.push(currentLine.join(" ").replace(/\s+/g, " ").trim());
        currentLine = [];
      }
      currentLine.push(it.str!);
      if (y !== null) lastY = y;
    }
    if (currentLine.length) lines.push(currentLine.join(" ").replace(/\s+/g, " ").trim());
    lines = lines.filter(Boolean);

    const pText = lines.join("\n");
    pageTexts.push(pText);
    for (const m of pText.matchAll(/NCT\d{8}/gi)) {
      nctSet.add(m[0].toUpperCase());
    }
  }

  const fullText = pageTexts.join("\n\n");
  const totalRawTokens = estimateTokens(fullText);

  // Deterministically classify lines/paragraphs into Abstract, Methods-Outcomes, and Safety-Tables.
  // Bound every line to <= 380 chars BEFORE regex testing so single-line 40k-char Flate streams remain strictly O(N) (`Pass B P1 #7`).
  const rawParagraphs = fullText
    .split(/\n+/)
    .map((l) => l.trim())
    .filter((l) => l.length >= 12);
  const paragraphs: string[] = [];
  for (const rp of rawParagraphs) {
    for (const seg of splitOverlongLine(rp, 380)) {
      paragraphs.push(seg);
      if (paragraphs.length >= 4000) break;
    }
    if (paragraphs.length >= 4000) break;
  }

  const abstractLines: string[] = [];
  const methodsOutcomesLines: string[] = [];
  const safetyLines: string[] = [];

  let activeSection: "HEADER_ABSTRACT" | "METHODS_OUTCOMES" | "RESULTS_SAFETY" | "OTHER" = "HEADER_ABSTRACT";

  for (let i = 0; i < paragraphs.length; i++) {
    const line = paragraphs[i];
    const low = line.toLowerCase();

    if (/^(?:abstract|summary|background)\b/i.test(line)) {
      activeSection = "HEADER_ABSTRACT";
    } else if (/^(?:introduction)\b/i.test(line) && i > 4) {
      activeSection = "OTHER";
    } else if (
      /^(?:\d+\.?\s*)?(?:methods|patients and methods|study design|outcomes|end ?points|primary outcome|statistical analysis)\b/i.test(
        line,
      )
    ) {
      activeSection = "METHODS_OUTCOMES";
    } else if (/^(?:\d+\.?\s*)?(?:safety|adverse events|harms|table\s+\d{1,4}\b[^\r\n]{0,200}(?:adverse|safety))/i.test(line)) {
      activeSection = "RESULTS_SAFETY";
    } else if (/^(?:\d+\.?\s*)?(?:discussion|limitations|references|acknowledgments|funding)\b/i.test(line)) {
      activeSection = "OTHER";
    }

    const mentionsOutcome =
      /\b(?:primary (?:efficacy )?(?:outcome|end ?point|measure)|secondary (?:outcome|end ?point)|prespecified|NCT\d{8}|time[- ]frame|amendment|unblinding)\b/i.test(
        low,
      );
    const mentionsSafety =
      /\b(?:serious adverse|adverse events?|deaths?|fatal|grade [345]|numAtRisk|safety population|hospitalization)\b/i.test(
        low,
      );

    if (mentionsOutcome) {
      methodsOutcomesLines.push(line);
    } else if (mentionsSafety) {
      safetyLines.push(line);
    } else if (activeSection === "HEADER_ABSTRACT" && i < 35) {
      abstractLines.push(line);
    } else if (activeSection === "METHODS_OUTCOMES") {
      methodsOutcomesLines.push(line);
    } else if (activeSection === "RESULTS_SAFETY") {
      safetyLines.push(line);
    }
  }

  // Budget tokens deterministically across the 3 forensic slices (`400 + 600 + 500 = 1,500 tokens max`)
  const abstractBudget = Math.floor(maxTotalTokens * 0.27); // ~405 tokens
  const methodsBudget = Math.floor(maxTotalTokens * 0.40); // ~600 tokens
  const safetyBudget = maxTotalTokens - abstractBudget - methodsBudget; // ~495 tokens

  const abstractSlice = capTextToTokens(abstractLines.join("\n"), abstractBudget);
  const methodsOutcomesSlice = capTextToTokens(methodsOutcomesLines.join("\n"), methodsBudget);
  const safetyTablesSlice = capTextToTokens(safetyLines.join("\n"), safetyBudget);

  const combinedRaw = [
    abstractSlice ? `[ABSTRACT]\n${abstractSlice}` : "",
    methodsOutcomesSlice ? `[METHODS & ENDPOINTS]\n${methodsOutcomesSlice}` : "",
    safetyTablesSlice ? `[SAFETY & HARMS]\n${safetyTablesSlice}` : "",
  ]
    .filter(Boolean)
    .join("\n\n");

  const combinedSliceText = capTextToTokens(combinedRaw, maxTotalTokens);
  const slicedTokenCount = estimateTokens(combinedSliceText);

  if (typeof loadingTask.destroy === "function") {
    await loadingTask.destroy();
  }

  return {
    nctIds: Array.from(nctSet),
    pageCount,
    totalRawTokens,
    slicedTokenCount,
    abstractSlice,
    methodsOutcomesSlice,
    safetyTablesSlice,
    combinedSliceText,
    cspSealedBeforePdfJs,
    pdfJsStartPerfNow,
  };
}
