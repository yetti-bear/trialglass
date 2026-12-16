// trialglass/web/src/lib/dom_jsx.ts
function appendChildren(parent, children) {
  if (Array.isArray(children)) {
    for (const c of children) appendChildren(parent, c);
    return;
  }
  if (children === null || children === void 0 || typeof children === "boolean") {
    return;
  }
  if (children instanceof Node) {
    parent.appendChild(children);
  } else {
    parent.appendChild(document.createTextNode(String(children)));
  }
}
var SVG_NAMESPACE = "http://www.w3.org/2000/svg";
var SVG_TAGS = /* @__PURE__ */ new Set([
  "svg",
  "g",
  "path",
  "rect",
  "circle",
  "ellipse",
  "line",
  "polyline",
  "polygon",
  "text",
  "tspan",
  "defs",
  "linearGradient",
  "stop",
  "clipPath",
  "title",
  "desc"
]);
function h(tag, props, ...children) {
  if (typeof tag === "function") {
    return tag({
      ...props ?? {},
      children
    });
  }
  const isSvg = SVG_TAGS.has(tag);
  const el = isSvg ? document.createElementNS(SVG_NAMESPACE, tag) : document.createElement(tag);
  if (props) {
    for (const [k, v] of Object.entries(props)) {
      if (v === null || v === void 0 || v === false) continue;
      if (k === "className" || k === "class") {
        if (isSvg) {
          el.setAttribute("class", String(v));
        } else {
          el.className = String(v);
        }
      } else if (k === "style" && typeof v === "object") {
        Object.assign(el.style, v);
      } else if (k.startsWith("on") && typeof v === "function") {
        el.addEventListener(k.slice(2).toLowerCase(), v);
      } else if (k === "htmlFor") {
        el.setAttribute("for", String(v));
      } else if (k === "value" && (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement)) {
        el.value = String(v);
        el.setAttribute("value", String(v));
      } else if (k === "defaultValue" && (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement)) {
        el.defaultValue = String(v);
        el.value = String(v);
      } else if (v === true) {
        el.setAttribute(k, "");
      } else {
        el.setAttribute(k, String(v));
      }
    }
  }
  appendChildren(el, children);
  return el;
}
function mount(container, node) {
  container.replaceChildren(node);
}

// trialglass/web/src/lib/csp_airgap.ts
var PHASE2_AIRGAP_CSP = "connect-src 'none'; worker-src 'none'; form-action 'none'; img-src data: blob:; media-src 'none'; font-src 'none'; object-src 'none'; frame-src 'none';";
var sealPerfNow = null;
var sealIso = null;
function isCspAirGapSealed() {
  const meta = document.querySelector(`meta[http-equiv="Content-Security-Policy"][content*="connect-src 'none'"]`);
  return meta !== null;
}
function sealCspAirGap() {
  if (!isCspAirGapSealed()) {
    const meta = document.createElement("meta");
    meta.id = "trialglass-csp-airgap-seal";
    meta.setAttribute("http-equiv", "Content-Security-Policy");
    meta.setAttribute("content", PHASE2_AIRGAP_CSP);
    document.head.appendChild(meta);
    sealPerfNow = performance.now();
    sealIso = (/* @__PURE__ */ new Date()).toISOString();
    document.documentElement.dataset.cspAirgap = "sealed";
    document.documentElement.dataset.cspSealPerfMs = String(sealPerfNow);
  }
  return getAirGapAuditState();
}
function getAirGapAuditState() {
  const meta = document.querySelector(`meta[http-equiv="Content-Security-Policy"][content*="connect-src 'none'"]`);
  return {
    sealed: meta !== null,
    sealedAtPerfNow: sealPerfNow,
    sealedAtIso: sealIso,
    metaContent: meta ? meta.getAttribute("content") : null
  };
}

// trialglass/web/src/lib/shard_client.ts
var ramShardCache = /* @__PURE__ */ new Map();
var IDB_NAME = "TrialGlassKAnonCache";
var IDB_STORE = "shards";
var prunedStaleIdbEpochs = false;
function getDatasetEpoch() {
  const g = globalThis;
  return typeof g.__TRIALGLASS_DATASET_EPOCH__ === "string" && g.__TRIALGLASS_DATASET_EPOCH__ ? g.__TRIALGLASS_DATASET_EPOCH__ : "dev";
}
function versionedIdbKey(rawKey) {
  return `${getDatasetEpoch()}:${rawKey}`;
}
function openShardIdb() {
  if (typeof indexedDB === "undefined") return Promise.resolve(null);
  return new Promise((resolve) => {
    try {
      const req = indexedDB.open(IDB_NAME, 2);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains(IDB_STORE)) {
          db.createObjectStore(IDB_STORE);
        }
      };
      req.onsuccess = () => {
        const db = req.result;
        if (!prunedStaleIdbEpochs) {
          prunedStaleIdbEpochs = true;
          try {
            const activePrefix = `${getDatasetEpoch()}:`;
            const tx = db.transaction(IDB_STORE, "readwrite");
            const store = tx.objectStore(IDB_STORE);
            const keysReq = store.getAllKeys();
            keysReq.onsuccess = () => {
              for (const k of keysReq.result) {
                if (typeof k !== "string" || !k.startsWith(activePrefix)) {
                  store.delete(k);
                }
              }
            };
          } catch {
          }
        }
        resolve(db);
      };
      req.onerror = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
}
async function idbGet(key) {
  const db = await openShardIdb();
  if (!db) return null;
  const vKey = versionedIdbKey(key);
  return new Promise((resolve) => {
    try {
      const tx = db.transaction(IDB_STORE, "readonly");
      const req = tx.objectStore(IDB_STORE).get(vKey);
      req.onsuccess = () => resolve(req.result ?? null);
      req.onerror = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
}
async function idbSet(key, val) {
  const db = await openShardIdb();
  if (!db) return;
  const vKey = versionedIdbKey(key);
  return new Promise((resolve) => {
    try {
      const tx = db.transaction(IDB_STORE, "readwrite");
      tx.objectStore(IDB_STORE).put(val, vKey);
      tx.oncomplete = () => resolve();
      tx.onerror = () => resolve();
    } catch {
      resolve();
    }
  });
}
function normalizeLookupKey(rawInput, targetShard = "pub") {
  let k = rawInput.trim();
  const pmUrlMatch = k.match(/pubmed\.ncbi\.nlm\.nih\.gov\/(\d+)/i);
  if (pmUrlMatch) k = `PMID:${pmUrlMatch[1]}`;
  const pmcUrlMatch = k.match(/(PMC\d{5,10})/i);
  if (pmcUrlMatch && !pmUrlMatch) k = `PMCID:${pmcUrlMatch[1].toUpperCase()}`;
  const nctUrlMatch = k.match(/(NCT\d{8})/i);
  if (nctUrlMatch && !pmUrlMatch && !pmcUrlMatch) k = nctUrlMatch[1].toUpperCase();
  const doiUrlMatch = k.match(/(10\.\d{4,9}\/[^\s?#]+)/i);
  if (doiUrlMatch && !pmUrlMatch) k = `DOI:${doiUrlMatch[1].toLowerCase()}`;
  const up = k.toUpperCase();
  if (up.startsWith("PMID:")) return `PMID:${k.slice(5).trim()}`;
  if (up.startsWith("PMCID:")) {
    const v = up.slice(6).trim();
    return `PMCID:${v.startsWith("PMC") ? v : "PMC" + v}`;
  }
  if (up.startsWith("PMC") && /^\d+$/.test(up.slice(3).trim())) {
    return `PMCID:${up}`;
  }
  if (up.startsWith("DOI:")) return `DOI:${k.slice(4).trim().toLowerCase()}`;
  if (k.startsWith("10.") && k.includes("/")) return `DOI:${k.toLowerCase()}`;
  if (/^NCT\d{8}$/.test(up)) {
    return targetShard === "reg" ? up : `NCT:${up}`;
  }
  if (up.startsWith("NCT:") && /^NCT\d{8}$/.test(up.slice(4).trim())) {
    const cleanNct = up.slice(4).trim();
    return targetShard === "reg" ? cleanNct : `NCT:${cleanNct}`;
  }
  if (up.startsWith("DRUG:")) return `DRUG:${k.slice(5).trim().toLowerCase()}`;
  if (/^\d{5,10}$/.test(k)) return `PMID:${k}`;
  return `DRUG:${k.toLowerCase()}`;
}
async function computeShardPrefix(normalizedKey) {
  const bytes = new TextEncoder().encode(normalizedKey);
  const hashBuf = await crypto.subtle.digest("SHA-256", bytes);
  const hashArr = new Uint8Array(hashBuf);
  const hex0 = hashArr[0].toString(16).padStart(2, "0");
  const hex1 = hashArr[1].toString(16).padStart(2, "0");
  return (hex0 + hex1).slice(0, 3);
}
async function fetchShardEnvelope(shardFolder, prefix, baseUrl = "", persistToIndexedDb = true) {
  const epoch = getDatasetEpoch();
  const cacheKey = `${shardFolder}/${prefix}`;
  const epochRamKey = `${epoch}:${cacheKey}`;
  if (ramShardCache.has(epochRamKey)) {
    return ramShardCache.get(epochRamKey);
  }
  if (persistToIndexedDb) {
    const cached = await idbGet(cacheKey);
    if (cached && (epoch === "dev" || Boolean(cached.dataset_epoch) && cached.dataset_epoch === epoch)) {
      ramShardCache.set(epochRamKey, cached);
      return cached;
    }
  }
  const querySuffix = epoch !== "dev" ? `?e=${encodeURIComponent(epoch)}` : "";
  const url = `${baseUrl}/${shardFolder}/${prefix}.json.br${querySuffix}`;
  const fetchOpts = persistToIndexedDb ? {
    credentials: "omit"
  } : {
    credentials: "omit",
    cache: "no-store"
  };
  let resp = await fetch(url, fetchOpts);
  if (!resp.ok) {
    throw new Error(`Shard fetch failed (${resp.status}) for ${url}`);
  }
  let data = await resp.json();
  if (epoch !== "dev" && (!data.dataset_epoch || data.dataset_epoch !== epoch)) {
    const retryOpts = persistToIndexedDb ? {
      credentials: "omit",
      cache: "reload"
    } : {
      credentials: "omit",
      cache: "no-store"
    };
    resp = await fetch(url, retryOpts);
    if (!resp.ok) {
      throw new Error(`Epoch-reload shard fetch failed (${resp.status}) for ${url}`);
    }
    data = await resp.json();
    if (!data.dataset_epoch || data.dataset_epoch !== epoch) {
      throw new Error(`Dataset updated on server (expected epoch ${epoch}, received ${data.dataset_epoch ?? "missing"}); reload tab to sync.`);
    }
  }
  ramShardCache.set(epochRamKey, data);
  if (persistToIndexedDb && (epoch === "dev" || data.dataset_epoch === epoch)) {
    void idbSet(cacheKey, data);
  }
  return data;
}
async function lookupPubCard(query, baseUrl = "") {
  const normalizedKey = normalizeLookupKey(query, "pub");
  const shardPrefix = await computeShardPrefix(normalizedKey);
  const envelope = await fetchShardEnvelope("pub_shard", shardPrefix, baseUrl, true);
  const card = envelope.records[normalizedKey] ?? null;
  return {
    card,
    normalizedKey,
    shardPrefix,
    bucketRecordCount: envelope.record_count
  };
}
async function lookupRegHistory(nctId, baseUrl = "", persistToIndexedDb = false) {
  const normalizedKey = normalizeLookupKey(nctId, "reg");
  const shardPrefix = await computeShardPrefix(normalizedKey);
  const envelope = await fetchShardEnvelope("reg_shard", shardPrefix, baseUrl, persistToIndexedDb);
  const record = envelope.records[normalizedKey] ?? null;
  return {
    record,
    normalizedKey,
    shardPrefix,
    bucketRecordCount: envelope.record_count
  };
}
async function fetchCatalogSummary(baseUrl = "") {
  const epoch = getDatasetEpoch();
  const cacheKey = `${epoch}:catalog_summary`;
  if (ramShardCache.has(cacheKey)) {
    return ramShardCache.get(cacheKey);
  }
  const querySuffix = epoch !== "dev" ? `?e=${encodeURIComponent(epoch)}` : "";
  const resp = await fetch(`${baseUrl}/catalog_summary.json.br${querySuffix}`, {
    credentials: "omit"
  });
  if (!resp.ok) return [];
  const json = await resp.json();
  const items = json.items ?? [];
  if (epoch === "dev" || !json.dataset_epoch || json.dataset_epoch === epoch) {
    ramShardCache.set(cacheKey, items);
  }
  return items;
}

// trialglass/web/src/lib/pdf_slicer.ts
var pdfjsLibPromise = null;
var prewarmedWorker = null;
var workerFatalError = null;
async function hydratePdfJsRuntime() {
  if (workerFatalError) {
    throw workerFatalError;
  }
  const g = globalThis;
  const modulePath = typeof g.__TRIALGLASS_PDF_MODULE_URL__ === "string" && g.__TRIALGLASS_PDF_MODULE_URL__ ? g.__TRIALGLASS_PDF_MODULE_URL__ : "/assets/pdf.min.mjs";
  const workerPath = typeof g.__TRIALGLASS_PDF_WORKER_URL__ === "string" && g.__TRIALGLASS_PDF_WORKER_URL__ ? g.__TRIALGLASS_PDF_WORKER_URL__ : "/assets/pdf.worker.min.mjs";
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
    const w = new Worker(workerPath, {
      type: "module"
    });
    w.addEventListener("error", (ev) => {
      workerFatalError = new Error(`Local PDF.js worker failed (${ev.message || "worker error"}); reload tab.`);
      if (prewarmedWorker === w) {
        prewarmedWorker = null;
      }
    });
    prewarmedWorker = w;
    pdfjs.GlobalWorkerOptions.workerPort = prewarmedWorker;
  }
}
function isPdfJsRuntimeHydrated() {
  return prewarmedWorker !== null && workerFatalError === null;
}
function estimateTokens(text) {
  const trimmed = text.trim();
  if (!trimmed) return 0;
  return trimmed.split(/\s+/).length;
}
function capTextToTokens(text, maxTokens, maxChars = maxTokens * 10) {
  const words = text.trim().split(/\s+/).filter(Boolean);
  const tokenCapped = words.length <= maxTokens ? words.join(" ") : words.slice(0, maxTokens).join(" ");
  return tokenCapped.length <= maxChars ? tokenCapped : tokenCapped.slice(0, maxChars);
}
function splitOverlongLine(line, maxLineChars = 380) {
  const capped = line.length > 25e4 ? line.slice(0, 25e4) : line;
  if (capped.length <= maxLineChars) return [
    capped
  ];
  const chunks = [];
  let pos = 0;
  while (pos < capped.length) {
    let end = Math.min(capped.length, pos + maxLineChars);
    if (end < capped.length && end > pos + 80) {
      const relSpace = capped.slice(pos + 80, end).lastIndexOf(" ");
      if (relSpace >= 0) end = pos + 80 + relSpace;
    }
    const seg = capped.slice(pos, end).trim();
    if (seg.length >= 12) chunks.push(seg);
    pos = end + (capped[end] === " " ? 1 : 0);
  }
  return chunks;
}
async function tryInflateStream(compressed, format) {
  if (typeof DecompressionStream === "undefined") return "";
  try {
    const ds = new DecompressionStream(format);
    const writer = ds.writable.getWriter();
    writer.write(compressed.slice()).catch(() => {
    });
    writer.close().catch(() => {
    });
    const reader = ds.readable.getReader();
    const chunks = [];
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
function decodeAdobeAscii85(input) {
  let end = input.length;
  while (end > 0 && (input[end - 1] === 10 || input[end - 1] === 13 || input[end - 1] === 32 || input[end - 1] === 9)) {
    end--;
  }
  if (end < 2 || input[end - 2] !== 126 || input[end - 1] !== 62) {
    return null;
  }
  let start = 0;
  if (end >= 4 && input[0] === 60 && input[1] === 126) {
    start = 2;
  }
  const bodyEnd = end - 2;
  const out = [];
  const tuple = [];
  for (let i = start; i < bodyEnd; i++) {
    const ch = input[i];
    if (ch === 32 || ch === 9 || ch === 10 || ch === 13 || ch === 12 || ch === 0) {
      continue;
    }
    if (ch === 122 && tuple.length === 0) {
      out.push(0, 0, 0, 0);
      continue;
    }
    if (ch < 33 || ch > 117) return null;
    tuple.push(ch - 33);
    if (tuple.length === 5) {
      const val = tuple[0] * 52200625 + tuple[1] * 614125 + tuple[2] * 7225 + tuple[3] * 85 + tuple[4];
      out.push(val >>> 24 & 255, val >>> 16 & 255, val >>> 8 & 255, val & 255);
      tuple.length = 0;
    }
  }
  if (tuple.length >= 2) {
    const rem = tuple.length;
    while (tuple.length < 5) tuple.push(84);
    const val = tuple[0] * 52200625 + tuple[1] * 614125 + tuple[2] * 7225 + tuple[3] * 85 + tuple[4];
    const bytes = [
      val >>> 24 & 255,
      val >>> 16 & 255,
      val >>> 8 & 255,
      val & 255
    ];
    for (let j = 0; j < rem - 1; j++) out.push(bytes[j]);
  }
  return new Uint8Array(out);
}
function decodeHexStringsInBlock(block) {
  return block.replace(/<([0-9a-fA-F\s]{16,400})>/g, (_m, hexRaw) => {
    const clean = hexRaw.replace(/\s+/g, "");
    if (clean.length < 16) return " ";
    const even = clean.length % 2 === 0 ? clean : clean + "0";
    let ascii = "";
    for (let i = 0; i < even.length; i += 2) {
      const code = Number.parseInt(even.slice(i, i + 2), 16);
      if (code >= 32 && code <= 126) {
        ascii += String.fromCharCode(code);
      }
    }
    return ` ${ascii} `;
  });
}
function extractNctsFromBtEtTextBlocks(contentStreamText, out) {
  let searchFrom = 0;
  while (searchFrom < contentStreamText.length && out.size < 6) {
    const btIdx = contentStreamText.indexOf("BT", searchFrom);
    if (btIdx === -1) break;
    const etIdx = contentStreamText.indexOf("ET", btIdx + 2);
    const block = etIdx === -1 ? contentStreamText.slice(btIdx + 2) : contentStreamText.slice(btIdx + 2, etIdx);
    const unescaped = block.replace(/\\([0-7]{3})/g, (_m, oct) => String.fromCharCode(Number.parseInt(oct, 8))).replace(/\\\(/g, "(").replace(/\\\)/g, ")");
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
async function peekNctIdsBeforePdfJs(pdfBytes) {
  const found = /* @__PURE__ */ new Set();
  const latin = new TextDecoder("latin1").decode(pdfBytes);
  const streamRegex = /(?<!end)stream\r?\n/g;
  let match;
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
async function sliceManuscriptPdf(pdfBytes, maxTotalTokens = 1500) {
  await hydratePdfJsRuntime();
  const pdfjs = await pdfjsLibPromise;
  const cspSealedBeforePdfJs = isCspAirGapSealed();
  const pdfJsStartPerfNow = performance.now();
  const workerCopy = pdfBytes.slice();
  const loadingTask = pdfjs.getDocument({
    data: workerCopy,
    isEvalSupported: false,
    useSystemFonts: true,
    disableAutoFetch: true,
    disableStream: true
  });
  const doc = await Promise.race([
    loadingTask.promise,
    new Promise((_, reject) => {
      if (workerFatalError) {
        reject(workerFatalError);
        return;
      }
      prewarmedWorker?.addEventListener("error", () => reject(workerFatalError ?? new Error("Local PDF.js worker failed; reload tab.")), {
        once: true
      });
    })
  ]);
  const pageCount = doc.numPages;
  const nctSet = /* @__PURE__ */ new Set();
  const pageTexts = [];
  for (let p = 1; p <= pageCount; p++) {
    const page = await doc.getPage(p);
    const content = await page.getTextContent();
    const items = content.items.filter((it) => typeof it.str === "string" && it.str.length > 0);
    let lines = [];
    let currentLine = [];
    let lastY = null;
    for (const it of items) {
      const y = it.transform ? Math.round(it.transform[5]) : null;
      if (lastY !== null && y !== null && Math.abs(y - lastY) > 4) {
        if (currentLine.length) lines.push(currentLine.join(" ").replace(/\s+/g, " ").trim());
        currentLine = [];
      }
      currentLine.push(it.str);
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
  const rawParagraphs = fullText.split(/\n+/).map((l) => l.trim()).filter((l) => l.length >= 12);
  const paragraphs = [];
  for (const rp of rawParagraphs) {
    for (const seg of splitOverlongLine(rp, 380)) {
      paragraphs.push(seg);
      if (paragraphs.length >= 4e3) break;
    }
    if (paragraphs.length >= 4e3) break;
  }
  const abstractLines = [];
  const methodsOutcomesLines = [];
  const safetyLines = [];
  let activeSection = "HEADER_ABSTRACT";
  for (let i = 0; i < paragraphs.length; i++) {
    const line = paragraphs[i];
    const low = line.toLowerCase();
    if (/^(?:abstract|summary|background)\b/i.test(line)) {
      activeSection = "HEADER_ABSTRACT";
    } else if (/^(?:introduction)\b/i.test(line) && i > 4) {
      activeSection = "OTHER";
    } else if (/^(?:\d+\.?\s*)?(?:methods|patients and methods|study design|outcomes|end ?points|primary outcome|statistical analysis)\b/i.test(line)) {
      activeSection = "METHODS_OUTCOMES";
    } else if (/^(?:\d+\.?\s*)?(?:safety|adverse events|harms|table\s+\d{1,4}\b[^\r\n]{0,200}(?:adverse|safety))/i.test(line)) {
      activeSection = "RESULTS_SAFETY";
    } else if (/^(?:\d+\.?\s*)?(?:discussion|limitations|references|acknowledgments|funding)\b/i.test(line)) {
      activeSection = "OTHER";
    }
    const mentionsOutcome = /\b(?:primary (?:efficacy )?(?:outcome|end ?point|measure)|secondary (?:outcome|end ?point)|prespecified|NCT\d{8}|time[- ]frame|amendment|unblinding)\b/i.test(low);
    const mentionsSafety = /\b(?:serious adverse|adverse events?|deaths?|fatal|grade [345]|numAtRisk|safety population|hospitalization)\b/i.test(low);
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
  const abstractBudget = Math.floor(maxTotalTokens * 0.27);
  const methodsBudget = Math.floor(maxTotalTokens * 0.4);
  const safetyBudget = maxTotalTokens - abstractBudget - methodsBudget;
  const abstractSlice = capTextToTokens(abstractLines.join("\n"), abstractBudget);
  const methodsOutcomesSlice = capTextToTokens(methodsOutcomesLines.join("\n"), methodsBudget);
  const safetyTablesSlice = capTextToTokens(safetyLines.join("\n"), safetyBudget);
  const combinedRaw = [
    abstractSlice ? `[ABSTRACT]
${abstractSlice}` : "",
    methodsOutcomesSlice ? `[METHODS & ENDPOINTS]
${methodsOutcomesSlice}` : "",
    safetyTablesSlice ? `[SAFETY & HARMS]
${safetyTablesSlice}` : ""
  ].filter(Boolean).join("\n\n");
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
    pdfJsStartPerfNow
  };
}

// trialglass/web/src/lib/peer_review_gpu.ts
var MAX_WEBGPU_VRAM_MB = 1800;
var WEBGPU_MODEL_CACHE_NAME = "trialglass-webgpu-models-v1";
var DEFAMATION_BANLIST_RE = new RegExp("\\b(fr\\x61ud\\w*|f\\x61lsif\\w*|dish\\x6fnest\\w*|li\\x65d|ly\\x69ng|c\\x6frrupt\\w*|f\\x61bricat\\w*)\\b", "i");
var VramBudgetExceededError = class extends Error {
  constructor(modelId, requestedMb) {
    super(`VramBudgetExceededError: Model "${modelId}" requires ${requestedMb} MB VRAM, exceeding TrialGlass's <1.8 GB (${MAX_WEBGPU_VRAM_MB} MB) client ceiling.`);
    this.name = "VramBudgetExceededError";
  }
};
var QuoteVerificationError = class extends Error {
  constructor(message) {
    super(message);
    this.name = "QuoteVerificationError";
  }
};
var DEFAULT_WEBGPU_MODEL_SPEC = {
  modelId: "Qwen2.5-1.5B-Instruct-q4f16_1",
  estimatedVramMb: 1120,
  configUrl: "/models/qwen2.5-1.5b-instruct-q4f16_1/mlc-chat-config.json",
  runtimeModuleUrl: "/models/qwen2.5-1.5b-instruct-q4f16_1/runtime.mjs"
};
var hydratedEngine = null;
var hydrationState = {
  optedIn: false,
  status: "IDLE_OPT_OUT",
  modelId: DEFAULT_WEBGPU_MODEL_SPEC.modelId,
  estimatedVramMb: DEFAULT_WEBGPU_MODEL_SPEC.estimatedVramMb,
  webGpuSupported: false,
  cachedInStorage: false,
  hydratedBeforeCspSeal: false,
  adapterLabel: null,
  fallbackReason: null
};
function getWebGpuHydrationState() {
  return {
    ...hydrationState
  };
}
function resetWebGpuHydrationStateForTests() {
  hydratedEngine = null;
  hydrationState = {
    optedIn: false,
    status: "IDLE_OPT_OUT",
    modelId: DEFAULT_WEBGPU_MODEL_SPEC.modelId,
    estimatedVramMb: DEFAULT_WEBGPU_MODEL_SPEC.estimatedVramMb,
    webGpuSupported: false,
    cachedInStorage: false,
    hydratedBeforeCspSeal: false,
    adapterLabel: null,
    fallbackReason: null
  };
}
async function sha256Hex(text) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(buf)).map((b) => b.toString(16).padStart(2, "0")).join("");
}
async function detectLocalComputeBackend() {
  const nav = typeof navigator !== "undefined" ? navigator : null;
  if (nav && nav.gpu && typeof nav.gpu.requestAdapter === "function") {
    try {
      const adapter = await nav.gpu.requestAdapter();
      if (adapter) {
        const info = adapter.info ?? {};
        const adapterLabel = [
          info.vendor,
          info.architecture,
          info.description
        ].filter(Boolean).join(" ").trim() || "WebGPU Hardware Adapter";
        return {
          webGpuSupported: true,
          adapterLabel,
          label: "WebGPU Adapter Ready (<1.8 GB VRAM slot) \u2014 Executing Deterministic Local Zarin-5-Element + Byte-Exact Verifier (0 Cloud Bytes)"
        };
      }
    } catch {
    }
  }
  return {
    webGpuSupported: false,
    adapterLabel: null,
    label: "Deterministic Local TypeScript Zarin-5-Element + Byte-Exact Verifier (0 Cloud Bytes)"
  };
}
function verifyByteExactManuscriptQuote(quote, rawSliceText) {
  if (typeof quote !== "string" || quote.trim().length < 10) {
    throw new QuoteVerificationError("QuoteVerificationError: Empty or under-length verbatim quote rejected.");
  }
  if (!rawSliceText.includes(quote)) {
    throw new QuoteVerificationError(`QuoteVerificationError: Extracted quote (${JSON.stringify(quote.slice(0, 80))}) is NOT a byte-exact substring of sliced manuscript text.`);
  }
  if (DEFAMATION_BANLIST_RE.test(quote)) {
    throw new QuoteVerificationError("QuoteVerificationError: Quote contains banned conclusory term (`T5`).");
  }
}
async function hydrateOptInWebGpuExtractor(customSpec, customEngineFactory) {
  const spec = {
    ...DEFAULT_WEBGPU_MODEL_SPEC,
    ...customSpec ?? {}
  };
  if (spec.estimatedVramMb > MAX_WEBGPU_VRAM_MB || spec.estimatedVramMb <= 0) {
    throw new VramBudgetExceededError(spec.modelId, spec.estimatedVramMb);
  }
  const sealedAtCallTime = typeof document !== "undefined" ? isCspAirGapSealed() : false;
  const hw = await detectLocalComputeBackend();
  hydrationState = {
    optedIn: true,
    status: "HYDRATING_PHASE1",
    modelId: spec.modelId,
    estimatedVramMb: spec.estimatedVramMb,
    webGpuSupported: hw.webGpuSupported,
    cachedInStorage: false,
    hydratedBeforeCspSeal: !sealedAtCallTime,
    adapterLabel: hw.adapterLabel,
    fallbackReason: null
  };
  const winFactory = globalThis.__TRIALGLASS_WEBGPU_ENGINE_FACTORY__;
  const activeFactory = customEngineFactory ?? winFactory;
  if (activeFactory) {
    if (sealedAtCallTime) {
      hydratedEngine = null;
      hydrationState = {
        ...hydrationState,
        status: "FALLBACK_CPU_WASM",
        hydratedBeforeCspSeal: false,
        fallbackReason: "Phase-2 CSP connect-src 'none' was already sealed before opt-in WebGPU hydration; locked to deterministic CPU/WASM fallback."
      };
      return getWebGpuHydrationState();
    }
    try {
      const engine = await activeFactory(spec);
      if (engine.estimatedVramMb > MAX_WEBGPU_VRAM_MB) {
        throw new VramBudgetExceededError(engine.modelId, engine.estimatedVramMb);
      }
      let cachedOk = false;
      if (typeof caches !== "undefined") {
        try {
          const c = await caches.open(WEBGPU_MODEL_CACHE_NAME);
          await c.put(new Request(spec.configUrl), new Response(JSON.stringify({
            model_id: spec.modelId,
            estimated_vram_mb: spec.estimatedVramMb,
            hydrated_at: (/* @__PURE__ */ new Date()).toISOString()
          }), {
            headers: {
              "Content-Type": "application/json"
            }
          }));
          cachedOk = true;
        } catch {
          cachedOk = false;
        }
      }
      hydratedEngine = engine;
      hydrationState = {
        ...hydrationState,
        status: "READY_HYDRATED",
        webGpuSupported: true,
        cachedInStorage: cachedOk,
        hydratedBeforeCspSeal: true,
        fallbackReason: null
      };
      return getWebGpuHydrationState();
    } catch (err) {
      if (err instanceof VramBudgetExceededError) throw err;
      hydratedEngine = null;
      hydrationState = {
        ...hydrationState,
        status: "FALLBACK_CPU_WASM",
        fallbackReason: `Local WebGPU engine initialization failed (${err instanceof Error ? err.message : String(err)}); using deterministic CPU/WASM fallback.`
      };
      return getWebGpuHydrationState();
    }
  }
  let configCached = false;
  if (typeof caches !== "undefined") {
    try {
      const cache = await caches.open(WEBGPU_MODEL_CACHE_NAME);
      let matched = await cache.match(spec.configUrl);
      if (!matched && !sealedAtCallTime) {
        const resp = await fetch(spec.configUrl, {
          credentials: "omit"
        });
        if (resp.ok) {
          await cache.put(spec.configUrl, resp.clone());
          matched = resp;
        }
      }
      if (matched) {
        const cfgJson = await matched.json().catch(() => null);
        if (cfgJson && typeof cfgJson.estimated_vram_mb === "number" && cfgJson.estimated_vram_mb > MAX_WEBGPU_VRAM_MB) {
          throw new VramBudgetExceededError(spec.modelId, cfgJson.estimated_vram_mb);
        }
        configCached = true;
      }
    } catch (err) {
      if (err instanceof VramBudgetExceededError) throw err;
      configCached = false;
    }
  }
  if (!hw.webGpuSupported) {
    hydratedEngine = null;
    hydrationState = {
      ...hydrationState,
      status: "FALLBACK_CPU_WASM",
      cachedInStorage: configCached,
      fallbackReason: "Hardware WebGPU adapter unavailable in this browser; using deterministic CPU/WASM fallback."
    };
    return getWebGpuHydrationState();
  }
  if (configCached && spec.runtimeModuleUrl && !sealedAtCallTime) {
    try {
      const runtimeUrl = new URL(spec.runtimeModuleUrl, globalThis.location.origin).href;
      const mod = await import(runtimeUrl);
      if (mod && typeof mod.createLocalWebGpuEngine === "function") {
        hydratedEngine = await mod.createLocalWebGpuEngine(spec);
        hydrationState = {
          ...hydrationState,
          status: "READY_HYDRATED",
          cachedInStorage: true,
          hydratedBeforeCspSeal: true,
          fallbackReason: null
        };
        return getWebGpuHydrationState();
      }
    } catch {
    }
  }
  hydratedEngine = null;
  hydrationState = {
    ...hydrationState,
    status: "FALLBACK_CPU_WASM",
    cachedInStorage: configCached,
    fallbackReason: sealedAtCallTime ? "Phase-2 CSP connect-src 'none' already active; executing deterministic CPU/WASM extractor." : `Same-origin quantized weight shards (${spec.configUrl}) not staged on this static host; executing deterministic CPU/WASM extractor.`
  };
  return getWebGpuHydrationState();
}
var CLINICAL_ACRONYM_RULES = [
  [
    /\bsvr\s*(\d+)?\b/gi,
    "sustained virologic response $1 weeks"
  ],
  [
    /\bhba1c\b|\ba1c\b/gi,
    "glycated hemoglobin glycemic"
  ],
  [
    /\bmace\b/gi,
    "major adverse cardiac cardiovascular events"
  ],
  [
    /\bpfs\b/gi,
    "progression free survival"
  ],
  [
    /\bdfs\b/gi,
    "disease free survival"
  ],
  [
    /\befs\b/gi,
    "event free survival"
  ],
  [
    /\borr\b/gi,
    "objective tumor response"
  ],
  [
    /\blvesvi\b/gi,
    "left ventricular end systolic volume index"
  ],
  [
    /\blvef\b/gi,
    "left ventricular ejection fraction"
  ],
  [
    /\begfr\b/gi,
    "estimated glomerular filtration"
  ],
  [
    /\bfev1\b/gi,
    "forced expiratory volume"
  ],
  [
    /\bsbp\b/gi,
    "systolic blood pressure"
  ],
  [
    /\bdbp\b/gi,
    "diastolic blood pressure"
  ],
  [
    /\bldl(?:-?c)?\b/gi,
    "low density lipoprotein cholesterol"
  ],
  [
    /\bhdl(?:-?c)?\b/gi,
    "high density lipoprotein cholesterol"
  ]
];
function classifyDomain(low) {
  const rules = [
    [
      /progression[- ]free survival|\bpfs\b|disease[- ]free survival|\bdfs\b|event[- ]free survival|\befs\b/,
      "Progression / Disease-Free Survival"
    ],
    [
      /objective response|\borr\b|complete response|tumor response|recist/,
      "Oncologic Tumor Response"
    ],
    [
      /mitral|left ventricular|\blvesvi\b|\blvef\b|regurgitation|ventricular remodeling|ejection fraction/,
      "Cardiac Remodeling / Valve Function"
    ],
    [
      /major adverse cardiac|\bmace\b|myocardial infarction|acute coronary|stent thrombosis|revascularization|revascularisation|cardiovascular|stroke|heart failure/,
      "Cardiovascular Morbidity & Mortality"
    ],
    [
      /time to recovery|clinical recovery|ordinal scale|hospitalization|hospitalized|hospital admission/,
      "Clinical Recovery / Hospitalization"
    ],
    [
      /viral|hiv|hcv|hepatitis c|rna|virologic|\bsvr\d*\b|pcr[- ]confirmed|sars-cov-2|seroconversion/,
      "Virologic / Immunologic Response"
    ],
    [
      /overall survival|all[- ]cause mortality|\bdied\b|\bdeath\b|mortality|survival to hospital/,
      "Mortality / Overall Survival"
    ],
    [
      /hba1c|glycated hemoglobin|fasting plasma glucose|glycemic|glycaemic|glucose/,
      "Glycemic Control / Diabetes"
    ],
    [
      /ldl|hdl|cholesterol|lipid|triglyceride|apolipoprotein/,
      "Lipid / Cardiometabolic Control"
    ],
    [
      /\bblood pressure\b|\bsbp\b|\bdbp\b|systolic|diastolic|hypertension/,
      "Blood Pressure Control"
    ],
    [
      /steatohepatitis|\bnash\b|\bnafld\b|\bliver\b|hepat\w*|histolog\w*\s+(?:resolution|improvement|response)/,
      "Hepatic / Histologic Resolution"
    ],
    [
      /visual acuity|retinopathy|amblyopia|macular|etdrs/,
      "Visual Acuity / Ophthalmic Function"
    ],
    [
      /neurodevelopmental|wppsi|bayley|cognitive|dementia|alzheimer|brain/,
      "Neurodevelopmental / Cognitive Function"
    ],
    [
      /biomarker|c-reactive|troponin|blood[- ]marker|surrogate/,
      "Surrogate Biomarker / Laboratory Score"
    ]
  ];
  for (const [re, label] of rules) {
    if (re.test(low)) return label;
  }
  return "Clinical Efficacy Endpoint";
}
function decomposeLocal5Elements(sentence, docHash) {
  const low = sentence.toLowerCase();
  const domain = classifyDomain(low);
  let metric = "Measured value at assessment window";
  if (/change from baseline|relative to baseline|change in|reduction in/.test(low)) {
    metric = "Change from baseline";
  } else if (/time to |survival|first occurrence|event-free|progression-free/.test(low)) {
    metric = "Time-to-event";
  } else if (/proportion|percentage|percent|rate|incidence|ordinal|achieving|response/.test(low)) {
    metric = "Event or responder status at assessment";
  }
  let aggregation = "Group comparison statistic";
  if (/hazard ratio|survival|time to |first occurrence|kaplan-meier/.test(low)) {
    aggregation = "Time-to-event / hazard or cumulative incidence";
  } else if (/mean|median|average|score|level|auc/.test(low)) {
    aggregation = "Continuous group summary (mean / median)";
  } else if (/proportion|percentage|percent|rate|number of|incidence|ordinal/.test(low)) {
    aggregation = "Proportion / percentage of participants";
  }
  const tpMatch = sentence.match(/\b(?:through|at|after|within|over|up to|day|week|month|year)\s*\d+(?:\.\d+)?\s*(?:days?|weeks?|months?|years?)?\b/i);
  const timePoint = tpMatch ? tpMatch[0].trim() : "Manuscript primary assessment window";
  return {
    domain,
    specific_measurement: sentence.slice(0, 220),
    specific_metric: metric,
    aggregation_method: aggregation,
    time_point: timePoint,
    verbatim_quote: sentence,
    source_doc_hash: docHash
  };
}
function expandTokens(text) {
  const stop = /* @__PURE__ */ new Set([
    "the",
    "and",
    "for",
    "with",
    "from",
    "that",
    "this",
    "were",
    "was",
    "patients",
    "subjects",
    "participants",
    "primary",
    "secondary",
    "outcome",
    "outcomes",
    "endpoint",
    "endpoints",
    "study",
    "trial",
    "proportion",
    "percentage",
    "percent",
    "number",
    "rate",
    "efficacy",
    "treatment",
    "therapy"
  ]);
  const base = text.toLowerCase();
  const extras = [];
  for (const [re, repl] of CLINICAL_ACRONYM_RULES) {
    re.lastIndex = 0;
    if (re.test(base)) {
      re.lastIndex = 0;
      extras.push(base.replace(re, repl));
    }
  }
  const expanded = extras.length ? `${base} ${extras.join(" ")}` : base;
  const words = expanded.match(/[a-z0-9]{3,}/g) ?? [];
  const out = /* @__PURE__ */ new Set();
  for (const w of words) {
    if (stop.has(w) || /^\d+$/.test(w)) continue;
    out.add(w.length >= 7 ? w.slice(0, 6) : w);
  }
  return out;
}
function tokenJaccard(a, b) {
  const ta = expandTokens(a);
  const tb = expandTokens(b);
  if (!ta.size || !tb.size) return 0;
  let inter = 0;
  for (const w of ta) if (tb.has(w)) inter++;
  return inter / (ta.size + tb.size - inter);
}
function isAsciiDigit(ch) {
  return !!ch && ch >= "0" && ch <= "9";
}
function splitDecimalSafeSentences(sourceText) {
  const sentences = [];
  let start = 0;
  const n = sourceText.length;
  for (let i = 0; i < n; i++) {
    const ch = sourceText[i];
    const isBreak = ch === "\n" || ch === "." && !(isAsciiDigit(sourceText[i - 1]) && isAsciiDigit(sourceText[i + 1]));
    if (isBreak) {
      const seg = sourceText.slice(start, ch === "." ? i + 1 : i).trim();
      if (seg.length >= 20 && sourceText.includes(seg) && !DEFAMATION_BANLIST_RE.test(seg)) {
        sentences.push(seg);
      }
      start = i + 1;
    }
  }
  if (start < n) {
    const tail = sourceText.slice(start).trim();
    if (tail.length >= 20 && sourceText.includes(tail) && !DEFAMATION_BANLIST_RE.test(tail)) {
      sentences.push(tail);
    }
  }
  return sentences;
}
async function runPreHydratedWebGpuExtraction(engine, sourceText, docHash) {
  let rawParsed;
  if (typeof engine.extract5Elements === "function") {
    const out = await engine.extract5Elements(sourceText);
    rawParsed = typeof out === "string" ? JSON.parse(out) : out;
  } else if (engine.chat?.completions?.create) {
    const prompt = [
      "Extract the manuscript primary clinical outcome into strict JSON with keys:",
      "domain, specific_measurement, specific_metric, aggregation_method, time_point, verbatim_primary_quote, verbatim_safety_quote.",
      "CRITICAL INVARIANT: verbatim_primary_quote and verbatim_safety_quote MUST be 100% character-for-character substrings copied from the manuscript slice below.",
      "",
      sourceText
    ].join("\n");
    const completion = await engine.chat.completions.create({
      messages: [
        {
          role: "system",
          content: "You are a clinical trial CONSORT 5-element JSON extractor. Output JSON only."
        },
        {
          role: "user",
          content: prompt
        }
      ],
      temperature: 0,
      response_format: {
        type: "json_object"
      }
    });
    const content = completion.choices?.[0]?.message?.content ?? "";
    const firstBrace = content.indexOf("{");
    const lastBrace = content.lastIndexOf("}");
    if (firstBrace === -1 || lastBrace <= firstBrace) {
      throw new Error("WebGPU model output did not contain valid JSON object.");
    }
    rawParsed = JSON.parse(content.slice(firstBrace, lastBrace + 1));
  } else {
    throw new Error("Hydrated WebGPU engine exposes neither extract5Elements() nor chat.completions.create().");
  }
  verifyByteExactManuscriptQuote(rawParsed.verbatim_primary_quote, sourceText);
  if (rawParsed.verbatim_safety_quote) {
    verifyByteExactManuscriptQuote(rawParsed.verbatim_safety_quote, sourceText);
  }
  const baseDecomp = decomposeLocal5Elements(rawParsed.verbatim_primary_quote, docHash);
  const cleanField = (val, fallback, maxLen = 220) => {
    if (!val || !val.trim() || DEFAMATION_BANLIST_RE.test(val)) return fallback;
    return val.trim().slice(0, maxLen);
  };
  return {
    primary5El: {
      domain: cleanField(rawParsed.domain, baseDecomp.domain, 120),
      specific_measurement: cleanField(rawParsed.specific_measurement, baseDecomp.specific_measurement, 220),
      specific_metric: cleanField(rawParsed.specific_metric, baseDecomp.specific_metric, 120),
      aggregation_method: cleanField(rawParsed.aggregation_method, baseDecomp.aggregation_method, 120),
      time_point: cleanField(rawParsed.time_point, baseDecomp.time_point, 120),
      verbatim_quote: rawParsed.verbatim_primary_quote,
      source_doc_hash: docHash
    },
    safetyQuote: rawParsed.verbatim_safety_quote
  };
}
function parseCommaInt(raw) {
  if (!raw) return null;
  const digits = raw.replace(/,/g, "").trim();
  if (!/^\d{1,7}$/.test(digits)) return null;
  const val = Number.parseInt(digits, 10);
  return Number.isFinite(val) ? val : null;
}
async function auditSlicedManuscriptLocally(slice, nctId, shardPrefix, regRecord, airGapBlockedShardFetch = false) {
  const backend = await detectLocalComputeBackend();
  const sourceText = slice.combinedSliceText.slice(0, 16e3);
  const docHash = await sha256Hex(sourceText);
  const currentHydration = getWebGpuHydrationState();
  const effectiveGpuSupported = backend.webGpuSupported || currentHydration.webGpuSupported;
  if (sourceText.trim().length < 25) {
    return {
      nctId,
      shardPrefixFetched: shardPrefix,
      executionBackend: backend.label,
      extractorMode: "CPU_WASM_DETERMINISTIC_FALLBACK",
      webGpuSupported: effectiveGpuSupported,
      webGpuHydration: currentHydration,
      webGpuQuoteRejected: false,
      webGpuRejectionReason: null,
      manuscriptPrimary5Elements: {
        domain: "Unreadable / Scanned Image PDF",
        specific_measurement: "No extractable PDF text layer (>= 25 characters) detected",
        specific_metric: "N/A",
        aggregation_method: "N/A",
        time_point: "N/A",
        verbatim_quote: "",
        source_doc_hash: docHash
      },
      manuscriptSaeExtract: {
        reportedSaeCount: null,
        reportedDeathsCount: null,
        reportedDenominator: null,
        reportedTimeFrame: "N/A",
        verbatimSafetyQuote: ""
      },
      registryMatchStatus: "UNREADABLE_OR_SCANNED_IMAGE_PDF",
      badge: "YELLOW",
      findings: [
        "No machine-readable text layer (>= 25 characters) was detected in this PDF (image-only or scanned manuscript). Run local OCR before auditing."
      ],
      registryRecord: regRecord
    };
  }
  const sentences = splitDecimalSafeSentences(sourceText).map((s) => s.slice(0, 600));
  const cpuPrimaryQuote = sentences.find((s) => /\b(?:the\s+)?(?:prespecified\s+)?primary (?:efficacy |clinical |safety |composite )?(?:outcome|end ?point|measure)\b/i.test(s)) ?? sentences.find((s) => /\bco-primary (?:outcome|end ?point)s?\b/i.test(s)) ?? sentences.find((s) => /\bend ?point|outcome\b/i.test(s)) ?? sentences[0] ?? sourceText.trim().slice(0, Math.min(120, sourceText.trim().length));
  verifyByteExactManuscriptQuote(cpuPrimaryQuote, sourceText);
  const cpuSafetySentence = sentences.find((s) => /\bserious adverse events?\b/i.test(s)) ?? sentences.find((s) => /\badverse events?|deaths?\b/i.test(s)) ?? cpuPrimaryQuote;
  verifyByteExactManuscriptQuote(cpuSafetySentence, sourceText);
  let manuscript5El;
  let safetySentence = cpuSafetySentence;
  let extractorMode = "CPU_WASM_DETERMINISTIC_FALLBACK";
  let executionLabel = backend.label;
  let webGpuQuoteRejected = false;
  let webGpuRejectionReason = null;
  if (hydratedEngine && hydrationState.status === "READY_HYDRATED" && hydrationState.hydratedBeforeCspSeal) {
    try {
      const gpuOut = await runPreHydratedWebGpuExtraction(hydratedEngine, sourceText, docHash);
      manuscript5El = gpuOut.primary5El;
      if (gpuOut.safetyQuote) {
        safetySentence = gpuOut.safetyQuote;
      }
      extractorMode = "WEBGPU_QUANTIZED_MODEL";
      executionLabel = `Pre-Hydrated Local WebGPU (${hydratedEngine.modelId}, ${hydratedEngine.estimatedVramMb} MB < 1.8 GB VRAM) + Byte-Exact Substring Gate (0 Cloud Bytes)`;
    } catch (err) {
      webGpuQuoteRejected = true;
      webGpuRejectionReason = err instanceof Error ? err.message : String(err);
      manuscript5El = decomposeLocal5Elements(cpuPrimaryQuote, docHash);
      extractorMode = "CPU_WASM_DETERMINISTIC_FALLBACK";
      executionLabel = `Automatic Deterministic TypeScript Fallback (Rejected WebGPU output via Byte-Exact Quote Gate: ${webGpuRejectionReason.slice(0, 90)})`;
    }
  } else {
    manuscript5El = decomposeLocal5Elements(cpuPrimaryQuote, docHash);
  }
  const scrubbedSafety = safetySentence.replace(/\([^)]*\bgrade\s*[1-5][^)]*\)/gi, " ").replace(/\bgrade\s*>?=?[1-5](?:\s*(?:or\s+higher|to\s+[1-5]))?\b/gi, " ");
  const numTok = "(\\d{1,3}(?:,\\d{3})+|\\d{1,5})(?!\\s*%|\\.\\d|,\\d)";
  const saeMatch = scrubbedSafety.match(new RegExp(`\\bserious adverse events?\\s*(?:occurred\\s+in|were\\s+reported\\s+in|in|affected|:)?\\s*${numTok}\\s*(?:patients?|participants?|subjects?|events?)?\\b`, "i")) ?? scrubbedSafety.match(new RegExp(`\\b${numTok}\\s+(?:patients?|participants?|subjects?)\\s+(?:had|experienced|with)\\s+(?:at\\s+least\\s+one\\s+)?serious adverse`, "i"));
  const deathMatch = sourceText.match(new RegExp(`\\b${numTok}\\s+deaths?\\b`, "i"));
  const denomMatch = sourceText.match(new RegExp(`\\b(?:[Nn]\\s*=\\s*|enrolled\\s+|randomized\\s+)${numTok}\\b`));
  const winMatch = sourceText.match(/\b(?:through|at|over|for)\s+\d+(?:\.\d+)?\s*(?:days?|weeks?|months?|years?)\b/i);
  const manuscriptSae = {
    reportedSaeCount: parseCommaInt(saeMatch?.[1]),
    reportedDeathsCount: parseCommaInt(deathMatch?.[1]),
    reportedDenominator: parseCommaInt(denomMatch?.[1]),
    reportedTimeFrame: winMatch ? winMatch[0] : "Manuscript observation period",
    verbatimSafetyQuote: safetySentence
  };
  if (!nctId) {
    return {
      nctId: null,
      shardPrefixFetched: null,
      executionBackend: executionLabel,
      extractorMode,
      webGpuSupported: effectiveGpuSupported,
      webGpuHydration: currentHydration,
      webGpuQuoteRejected,
      webGpuRejectionReason,
      manuscriptPrimary5Elements: manuscript5El,
      manuscriptSaeExtract: manuscriptSae,
      registryMatchStatus: "NO_NCT_FOUND_IN_MANUSCRIPT",
      badge: "YELLOW",
      findings: [
        "No NCTxxxxxxxx registration identifier detected in manuscript text (check ICMJE trial-registration mandate)."
      ],
      registryRecord: null
    };
  }
  if (!regRecord) {
    if (airGapBlockedShardFetch) {
      const sealedFindings = [
        `Phase-2 W3C CSP air-gap (connect-src 'none') sealed before ${nctId}'s 12-bit prefix bucket (/reg_shard/) was cached (common for Chrome/Skia CID-font PDFs where pre-seal stream bytes encode custom glyph IDs).`,
        `Reload this tab, enter "${nctId}" in the Pre-Seal NCT ID Prefetch field to cache its 3-hex bucket prior to connect-src 'none', and re-select the PDF.`,
        `Extracted manuscript primary endpoint (${manuscript5El.domain} | ${manuscript5El.time_point}) verified byte-exact against local PDF slice.`
      ];
      if (webGpuQuoteRejected && webGpuRejectionReason) {
        sealedFindings.push(`Byte-exact quote gate rejected non-verbatim WebGPU candidate (${webGpuRejectionReason}) and fell back to deterministic CPU/WASM extraction.`);
      }
      return {
        nctId,
        shardPrefixFetched: shardPrefix,
        executionBackend: executionLabel,
        extractorMode,
        webGpuSupported: effectiveGpuSupported,
        webGpuHydration: currentHydration,
        webGpuQuoteRejected,
        webGpuRejectionReason,
        manuscriptPrimary5Elements: manuscript5El,
        manuscriptSaeExtract: manuscriptSae,
        registryMatchStatus: "AIRGAP_SEALED_SHARD_NOT_CACHED",
        badge: "YELLOW",
        findings: sealedFindings,
        registryRecord: null
      };
    }
    const unlistedFindings = [
      `Checked k-anonymous static shard /reg_shard/${shardPrefix}.json.br locally in RAM (0 external requests to clinicaltrials.gov).`,
      `${nctId} is not present in the current offline AACT registry shard snapshot (new, embargoed, or unregistered study ID).`,
      `Extracted manuscript primary endpoint (${manuscript5El.domain} | ${manuscript5El.time_point}) verified byte-exact against local PDF slice.`
    ];
    if (webGpuQuoteRejected && webGpuRejectionReason) {
      unlistedFindings.push(`Byte-exact quote gate rejected non-verbatim WebGPU candidate (${webGpuRejectionReason}) and fell back to deterministic CPU/WASM extraction.`);
    }
    return {
      nctId,
      shardPrefixFetched: shardPrefix,
      executionBackend: executionLabel,
      extractorMode,
      webGpuSupported: effectiveGpuSupported,
      webGpuHydration: currentHydration,
      webGpuQuoteRejected,
      webGpuRejectionReason,
      manuscriptPrimary5Elements: manuscript5El,
      manuscriptSaeExtract: manuscriptSae,
      registryMatchStatus: "UNLISTED_IN_PUBLIC_SNAPSHOT",
      badge: "YELLOW",
      findings: unlistedFindings,
      registryRecord: null
    };
  }
  const findings = [];
  if (webGpuQuoteRejected && webGpuRejectionReason) {
    findings.push(`Byte-exact quote gate rejected non-verbatim WebGPU candidate (${webGpuRejectionReason}) and fell back to deterministic CPU/WASM extraction.`);
  }
  const base5 = regRecord.v_baseline.primary_outcomes_5elements[0];
  const final5 = regRecord.v_final.primary_outcomes_5elements[0];
  const domainMatchesBaseline = base5.domain === manuscript5El.domain || tokenJaccard(base5.specific_measurement, manuscript5El.specific_measurement) >= 0.2;
  let status = "CONSISTENT_WITH_BASELINE";
  let badge = "GREEN";
  if (regRecord.registration_timing_class === "RETROSPECTIVELY_REGISTERED") {
    status = "RETROSPECTIVELY_REGISTERED";
    badge = "YELLOW";
    findings.push(`Federal record ${nctId} was first submitted (${regRecord.study_first_submitted_date}) after primary completion (${regRecord.primary_completion_date}); displayed without pre-registration endorsement.`);
  } else if (regRecord.registration_timing_class === "POST_COMPLETION_ARCHIVE_ONLY") {
    status = "NO_ARCHIVED_PRE_COMPLETION_BASELINE";
    badge = "YELLOW";
    findings.push(`Federal record ${nctId} was submitted (${regRecord.study_first_submitted_date}) on or before primary completion (${regRecord.primary_completion_date}), but no pre-completion primary-outcome snapshot was present in monthly CTTI AACT archives.`);
  } else if (!domainMatchesBaseline) {
    if (regRecord.documented_pre_unblinding_sap && final5.domain === manuscript5El.domain) {
      status = "AMENDED_PRE_COMPLETION";
      badge = "YELLOW";
      findings.push(`Pre-unblinding SAP amendment (${regRecord.documented_amendment_date}): baseline registered "${base5.specific_measurement}" (${base5.time_point}), amended prior to completion (${regRecord.primary_completion_date}) to "${final5.specific_measurement}".`);
    } else {
      status = "PRIMARY_ENDPOINT_DISCREPANCY_DETECTED";
      badge = "RED";
      findings.push(`Primary endpoint discrepancy vs. AACT v_baseline (${regRecord.v_baseline.snapshot_date}): registry listed "${base5.specific_measurement}" (${base5.domain}, ${base5.time_point}), whereas manuscript states "${manuscript5El.specific_measurement}" (${manuscript5El.domain}, ${manuscript5El.time_point}).`);
    }
  } else {
    findings.push(`Manuscript primary outcome domain (${manuscript5El.domain}) aligns with pre-registered ${nctId} v_baseline record (${regRecord.v_baseline.snapshot_date}).`);
  }
  const regSaeTotal = regRecord.adverse_events_summary.total_serious_affected;
  const regDeaths = regRecord.adverse_events_summary.total_deaths_affected;
  if (regSaeTotal > 0) {
    if (manuscriptSae.reportedSaeCount === null) {
      if (badge === "GREEN") badge = "YELLOW";
      if (status === "CONSISTENT_WITH_BASELINE") status = "SAE_COUNT_OR_WINDOW_DISCORDANCE";
      findings.push(`Federal registry safety table (${nctId}) lists ${regSaeTotal} participants with serious adverse events and ${regDeaths} deaths (N=${regRecord.adverse_events_summary.total_serious_at_risk}, window: "${regRecord.adverse_events_summary.time_frame}"), while no explicit integer SAE total was detected in the manuscript safety slice.`);
    } else if (Math.abs(manuscriptSae.reportedSaeCount - regSaeTotal) > Math.max(2, Math.round(regSaeTotal * 0.05))) {
      if (badge === "GREEN") badge = "YELLOW";
      if (status === "CONSISTENT_WITH_BASELINE") status = "SAE_COUNT_OR_WINDOW_DISCORDANCE";
      findings.push(`Integer SAE delta: federal registry (${nctId}) lists ${regSaeTotal} participants with serious adverse events (N=${regRecord.adverse_events_summary.total_serious_at_risk}, "${regRecord.adverse_events_summary.time_frame}") vs. ${manuscriptSae.reportedSaeCount} in manuscript ("${manuscriptSae.reportedTimeFrame}").`);
    }
  }
  return {
    nctId,
    shardPrefixFetched: shardPrefix,
    executionBackend: executionLabel,
    extractorMode,
    webGpuSupported: effectiveGpuSupported,
    webGpuHydration: currentHydration,
    webGpuQuoteRejected,
    webGpuRejectionReason,
    manuscriptPrimary5Elements: manuscript5El,
    manuscriptSaeExtract: manuscriptSae,
    registryMatchStatus: status,
    badge,
    findings,
    registryRecord: regRecord
  };
}

// trialglass/web/src/lib/doctor_pdf_generator.ts
function sanitizePdfAscii(text) {
  return text.replace(/[\u2018\u2019]/g, "'").replace(/[\u201C\u201D]/g, '"').replace(/[\u2010\u2011\u2012\u2013\u2014\u2212]/g, "-").replace(/\u2122/g, "(TM)").replace(/\u00AE/g, "(R)").replace(/\u00A7/g, "Sec.").replace(/\u00B1/g, "+/-").replace(/\u00B7/g, "*").replace(/\u2265/g, ">=").replace(/\u2264/g, "<=").replace(/\u00D7/g, "x").replace(/\u00DF/g, "ss").replace(/[\u03BC\u00B5]/g, "u").replace(/[\u0394\u2206]/g, "Delta ").replace(/\u03B1/g, "alpha").replace(/\u03B2/g, "beta").replace(/\u03B3/g, "gamma").replace(/\u03B4/g, "delta").replace(/\u03B5/g, "epsilon").replace(/\u03C4/g, "tau").replace(/\u00C5/g, "A").replace(/\u221E/g, "inf").replace(/\u00B0/g, " deg").replace(/\u2192/g, "->").replace(/\u2248/g, "~").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").replace(/[^\x20-\x7E]/g, " ").replace(/\s+/g, " ").trim();
}
function escapePdfString(text) {
  return sanitizePdfAscii(text).replace(/\\/g, "\\\\").replace(/\(/g, "\\(").replace(/\)/g, "\\)");
}
function wrapText(text, maxChars) {
  const words = sanitizePdfAscii(text).split(" ").filter(Boolean);
  const lines = [];
  let cur = "";
  for (const rawWord of words) {
    const chunks = [];
    if (rawWord.length <= maxChars) {
      chunks.push(rawWord);
    } else {
      for (let i = 0; i < rawWord.length; i += maxChars - 2) {
        chunks.push(rawWord.slice(i, i + maxChars - 2));
      }
    }
    for (const w of chunks) {
      if (!cur) {
        cur = w;
      } else if (cur.length + 1 + w.length <= maxChars) {
        cur += " " + w;
      } else {
        lines.push(cur);
        cur = w;
      }
    }
  }
  if (cur) lines.push(cur);
  return lines;
}
function capChars(s, maxLen) {
  const clean = sanitizePdfAscii(s);
  return clean.length <= maxLen ? clean : clean.slice(0, maxLen - 3).trimEnd() + "...";
}
function generateDoctorQuestionPdfBytes(card) {
  const enc = new TextEncoder();
  const ops = [];
  const footerLines = wrapText(card.patient_view_6th_grade.statutory_notice, 108);
  const boxHeight = Math.max(36, footerLines.length * 9 + 10);
  const boxBottom = 16;
  const bodyFloorY = boxBottom + boxHeight + 10;
  ops.push("0.09 0.16 0.28 rg");
  ops.push("36 728 540 44 re f");
  ops.push("1 1 1 rg");
  ops.push(`BT /F2 13.5 Tf 46 752 Td (${escapePdfString("TrialGlass - 1-Page Questions for My Clinician")}) Tj ET`);
  const citeLine = capChars(`Federal Registry ID: ${card.nct_id} | Published Study: PMID:${card.pmid} (${card.journal}, ${card.pub_year})`, 96);
  ops.push(`BT /F1 8.5 Tf 46 737 Td (${escapePdfString(citeLine)}) Tj ET`);
  let y = 710;
  const writeHeading = (heading) => {
    if (y < bodyFloorY + 14) return;
    ops.push("0.08 0.20 0.36 rg");
    ops.push(`BT /F2 10.2 Tf 42 ${y.toFixed(1)} Td (${escapePdfString(capChars(heading, 88))}) Tj ET`);
    y -= 13;
  };
  const writeBodyParagraph = (paragraph, maxChars = 94, font = "/F1", size = 8.6, leading = 11) => {
    ops.push("0.12 0.14 0.18 rg");
    for (const ln of wrapText(paragraph, maxChars)) {
      if (y < bodyFloorY) break;
      ops.push(`BT ${font} ${size} Tf 46 ${y.toFixed(1)} Td (${escapePdfString(ln)}) Tj ET`);
      y -= leading;
    }
    y -= 2.5;
  };
  writeHeading(`Study Overview (${capChars(card.condition_plain, 64)})`);
  writeBodyParagraph(`Article Title: ${capChars(card.title, 260)}`);
  writeBodyParagraph(`Evidence Summary Status: ${card.overall_badge} | Outcome Check: ${card.outcome_audit.status} | Safety Table Check: ${card.sae_audit.status}`, 92, "/F2", 8.5, 10.8);
  writeHeading("1. Plain-Language Federal Registry vs. Published Study Summary");
  writeBodyParagraph(`Study Goal (${card.patient_view_6th_grade.outcome_card.badge}): ${card.patient_view_6th_grade.outcome_card.headline} - ${capChars(card.patient_view_6th_grade.outcome_card.plain_explanation, 360)}`);
  writeBodyParagraph(`Safety Table (${card.patient_view_6th_grade.safety_card.badge}): ${card.patient_view_6th_grade.safety_card.headline} - ${capChars(card.patient_view_6th_grade.safety_card.plain_explanation, 320)}`);
  writeHeading("2. Official Numbers Side-by-Side (ClinicalTrials.gov vs. Article)");
  const reg = card.sae_audit.registry;
  const pub = card.sae_audit.publication;
  writeBodyParagraph(`U.S. ClinicalTrials.gov (${card.nct_id}): ${reg.total_serious_affected} participants with Serious Adverse Events, ${reg.total_deaths_affected} deaths across N=${reg.num_at_risk} participants (Time Frame: ${capChars(reg.time_frame, 110)}).`);
  writeBodyParagraph(`Published Article (PMID:${card.pmid}): Abstract includes numeric SAE total = ${pub.abstract_has_numeric_sae_count ? "Yes" : "No"}; Parsed article SAE count = ${pub.reported_sae_total ?? "Not tabulated as single total"} (Observation window: ${capChars(pub.time_frame, 110)}).`);
  writeHeading("3. Questions to Discuss With Your Doctor");
  for (const q of card.patient_view_6th_grade.questions_for_doctor) {
    writeBodyParagraph(capChars(q, 520), 94, "/F1", 8.5, 10.6);
  }
  ops.push("0.94 0.95 0.97 rg");
  ops.push(`36 ${boxBottom} 540 ${boxHeight.toFixed(1)} re f`);
  ops.push("0.25 0.28 0.33 rg");
  let fy = boxBottom + boxHeight - 10;
  for (const fl of footerLines) {
    if (fy < boxBottom + 3) break;
    ops.push(`BT /F1 7.3 Tf 44 ${fy.toFixed(1)} Td (${escapePdfString(fl)}) Tj ET`);
    fy -= 9;
  }
  const streamContent = ops.join("\n");
  const streamByteLen = enc.encode(streamContent).byteLength;
  const objects = [
    "1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
    "2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
    "3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >>\nendobj\n",
    "4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    "5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n",
    `6 0 obj
<< /Length ${streamByteLen} >>
stream
${streamContent}
endstream
endobj
`
  ];
  const chunks = [];
  let byteCursor = 0;
  const pushStr = (s) => {
    const b = enc.encode(s);
    chunks.push(b);
    byteCursor += b.byteLength;
  };
  pushStr("%PDF-1.4\n");
  const offsets = [
    0
  ];
  for (const obj of objects) {
    offsets.push(byteCursor);
    pushStr(obj);
  }
  const xrefOffset = byteCursor;
  pushStr(`xref
0 ${objects.length + 1}
`);
  pushStr("0000000000 65535 f \n");
  for (let i = 1; i < offsets.length; i++) {
    pushStr(`${String(offsets[i]).padStart(10, "0")} 00000 n 
`);
  }
  pushStr(`trailer
<< /Size ${objects.length + 1} /Root 1 0 R >>
startxref
${xrefOffset}
%%EOF
`);
  const out = new Uint8Array(byteCursor);
  let pos = 0;
  for (const c of chunks) {
    out.set(c, pos);
    pos += c.byteLength;
  }
  return out;
}
function triggerDoctorPdfDownload(card) {
  const bytes = generateDoctorQuestionPdfBytes(card);
  const blob = new Blob([
    bytes.slice().buffer
  ], {
    type: "application/pdf"
  });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `TrialGlass_Doctor_Questions_${card.nct_id}_PMID${card.pmid}.pdf`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 3e3);
}

// trialglass/web/src/components/ClinicalVisuals.tsx
function humanOutcomeLabel(status) {
  switch (status) {
    case "CONSISTENT_PRE_REGISTERED":
      return "Primary Goal Matches Pre-Registration";
    case "AMENDED_PRE_COMPLETION":
      return "Updated in Registry Before Completion";
    case "PRIMARY_ENDPOINT_DIFFERS_FROM_BASELINE":
      return "Published Goal Differs From Initial Baseline";
    case "SECONDARY_SUBSTUDY_SCOPE":
      return "Secondary / Sub-Study Analysis Scope";
    case "NO_ARCHIVED_PRE_COMPLETION_BASELINE":
      return "Registered After Primary Completion Cutoff";
    default:
      return "Registry vs. Publication Outcome Comparison";
  }
}
function humanSaeLabel(status, totalSae) {
  switch (status) {
    case "CONSISTENT_SAE_REPORTING":
      return totalSae > 0 ? `Safety Counts Reported (${totalSae.toLocaleString()} SAEs)` : "Safety Counts Reported Consistently";
    case "ABSTRACT_OMITS_NUMERIC_SAES":
      return `${totalSae.toLocaleString()} Federal SAEs (Not in Abstract)`;
    case "ABSTRACT_OMITS_SAES_AND_WINDOW_DIFFERS":
      return `${totalSae.toLocaleString()} Federal SAEs (Abstract Omits Count)`;
    case "WINDOW_OR_DENOMINATOR_DIFFERS":
      return "Follow-Up Window or Denominator Differs";
    case "NO_POSTED_REGISTRY_SAES":
      return "No Federal Safety Table Posted";
    default:
      return totalSae > 0 ? `${totalSae.toLocaleString()} Federal Registry SAEs` : "Federal Safety Table Check";
  }
}
function humanOverallBannerText(card) {
  const oa = card.outcome_audit.status;
  const sa = card.sae_audit.status;
  if (card.overall_badge === "RED") {
    return "Primary Study Goal Differs From Earliest Pre-Completion Registry Baseline";
  }
  if (oa === "AMENDED_PRE_COMPLETION") {
    return "Primary Goal Updated Before Trial Completion";
  }
  if (oa === "CONSISTENT_PRE_REGISTERED" && (sa === "ABSTRACT_OMITS_NUMERIC_SAES" || sa === "ABSTRACT_OMITS_SAES_AND_WINDOW_DIFFERS")) {
    return "Primary Goal Matches Registry \u2022 Abstract Omits Federal SAE Count";
  }
  if (card.overall_badge === "YELLOW") {
    return "Additional Registry Context or Window Difference Noted";
  }
  return "Primary Goal & Safety Counts Align With Federal Registry";
}
function formatReadableQuote(rawQuote, fallbackMeasure) {
  const trimmed = (rawQuote ?? "").trim();
  if (!trimmed) {
    return {
      cleanText: fallbackMeasure || "\u2014",
      wasRawJson: false
    };
  }
  if (trimmed.startsWith("{") && trimmed.includes('"protocolSection"')) {
    return {
      cleanText: fallbackMeasure && fallbackMeasure.trim() ? `${fallbackMeasure} (archived from structured ClinicalTrials.gov JSON record)` : "Structured ClinicalTrials.gov protocol/results JSON record anchor",
      wasRawJson: true
    };
  }
  return {
    cleanText: trimmed.replace(/^ARCHIVED_PRIMARY_\d+:\s*/i, "").replace(/^PRIMARY_OUTCOME_\d+:\s*/i, "").replace(/^measure=/i, ""),
    wasRawJson: false
  };
}
function SafetyFactsVisual(props) {
  const { card, showPerArm } = props;
  const reg = card.sae_audit.registry;
  const atRisk = reg.num_at_risk;
  const serious = reg.total_serious_affected;
  const deaths = reg.total_deaths_affected;
  if (!atRisk || atRisk <= 0 || card.sae_audit.status === "NO_POSTED_REGISTRY_SAES") {
    return /* @__PURE__ */ h("div", {
      className: "safety-visual-box",
      "data-testid": "harding-safety-visual"
    }, /* @__PURE__ */ h("p", {
      className: "rationale-note",
      style: "margin:0;"
    }, "No summable participant denominator or Serious Adverse Event table is posted in the public", " ", /* @__PURE__ */ h("code", null, "ClinicalTrials.gov"), " results section for ", /* @__PURE__ */ h("code", null, card.nct_id), "."));
  }
  const pct = Math.min(100, Math.max(0, serious / atRisk * 100));
  const perThousand = Math.round(serious / atRisk * 1e3);
  const nonSummaryArms = (reg.arms || []).filter((a) => !a.is_summary_total_row && a.serious_at_risk > 0);
  return /* @__PURE__ */ h("div", {
    className: "safety-visual-box",
    "data-testid": "harding-safety-visual"
  }, /* @__PURE__ */ h("div", {
    className: "freq-headline"
  }, /* @__PURE__ */ h("span", null, /* @__PURE__ */ h("strong", null, serious.toLocaleString()), " of ", /* @__PURE__ */ h("strong", null, atRisk.toLocaleString()), " participants (", /* @__PURE__ */ h("strong", null, pct.toFixed(1), "%"), " \u2022 ", /* @__PURE__ */ h("strong", null, perThousand, " per 1,000"), ")"), /* @__PURE__ */ h("span", null, "All-cause deaths recorded: ", /* @__PURE__ */ h("strong", null, deaths.toLocaleString()))), /* @__PURE__ */ h("div", {
    className: "freq-bar-track",
    role: "img",
    "aria-label": `${pct.toFixed(1)} percent of trial participants experienced a serious adverse event in the federal safety table`
  }, /* @__PURE__ */ h("div", {
    className: "freq-bar-fill",
    style: `width: ${Math.max(pct > 0 ? 1.5 : 0, pct).toFixed(1)}%;`
  })), /* @__PURE__ */ h("div", {
    style: "display:flex;flex-wrap:wrap;justify-content:space-between;gap:0.35rem 1rem;font-size:0.76rem;color:var(--muted);margin-top:0.35rem;"
  }, /* @__PURE__ */ h("span", null, "Abstract states numeric SAE count:", " ", /* @__PURE__ */ h("strong", null, card.sae_audit.publication.abstract_has_numeric_sae_count ? "Yes" : "No")), reg.time_frame && /* @__PURE__ */ h("span", null, "Registry window: ", reg.time_frame.slice(0, 56))), showPerArm && nonSummaryArms.length > 0 && nonSummaryArms.length <= 5 && /* @__PURE__ */ h("div", {
    className: "arm-bars-list"
  }, nonSummaryArms.slice(0, 4).map((arm) => {
    const armPct = arm.serious_at_risk > 0 ? Math.min(100, arm.serious_affected / arm.serious_at_risk * 100) : 0;
    return /* @__PURE__ */ h("div", {
      className: "arm-bar-row"
    }, /* @__PURE__ */ h("div", {
      className: "arm-bar-meta"
    }, /* @__PURE__ */ h("span", null, arm.title.slice(0, 48)), /* @__PURE__ */ h("span", null, /* @__PURE__ */ h("strong", null, arm.serious_affected.toLocaleString()), " / ", arm.serious_at_risk.toLocaleString(), " (", armPct.toFixed(1), "%)")), /* @__PURE__ */ h("div", {
      className: "arm-bar-track"
    }, /* @__PURE__ */ h("div", {
      className: "arm-bar-fill",
      style: `width: ${Math.max(armPct > 0 ? 1.5 : 0, armPct).toFixed(1)}%;`
    })));
  })));
}
function formatShortJournal(journal) {
  const j = (journal || "").trim();
  const low = j.toLowerCase();
  if (low.includes("new england journal of medicine")) return "NEJM";
  if (low === "lancet (london, england)" || low === "the lancet") return "The Lancet";
  if (low.includes("jama internal medicine")) return "JAMA Intern Med";
  if (low.includes("jama network open")) return "JAMA Netw Open";
  if (j.length <= 28) return j;
  const cut = j.slice(0, 27);
  const lastSpace = cut.lastIndexOf(" ");
  return `${(lastSpace > 12 ? cut.slice(0, lastSpace) : cut).trimEnd()}\u2026`;
}
function LongitudinalTimelineSvg(props) {
  const { card } = props;
  const oa = card.outcome_audit;
  const baseDate = oa.study_first_submitted_date || "Archived Baseline";
  const amendDate = oa.documented_amendment_date || (oa.status === "AMENDED_PRE_COMPLETION" ? "Pre-Completion Update" : null);
  const compDate = oa.primary_completion_date || "Completion Cutoff";
  const pubLabel = `${formatShortJournal(card.journal)} (${card.pub_year || "Pub"})`;
  const strokeColor = oa.outcome_badge === "RED" ? "#d92d20" : oa.outcome_badge === "YELLOW" ? "#dc6803" : "#079455";
  const nodes = amendDate ? [
    {
      x: 95,
      title: "1. Initial Baseline",
      date: baseDate,
      color: "var(--timeline-base-node, #0c233c)"
    },
    {
      x: 290,
      title: "2. Pre-Completion Update",
      date: amendDate,
      color: "#f59e0b"
    },
    {
      x: 485,
      title: "3. Primary Completion",
      date: compDate,
      color: "#3b82f6"
    },
    {
      x: 670,
      title: "4. Published Article",
      date: pubLabel,
      color: strokeColor
    }
  ] : [
    {
      x: 115,
      title: "1. Pre-Completion Baseline",
      date: baseDate,
      color: "var(--timeline-base-node, #0c233c)"
    },
    {
      x: 385,
      title: "2. Primary Completion",
      date: compDate,
      color: "#3b82f6"
    },
    {
      x: 655,
      title: "3. Published Article",
      date: pubLabel,
      color: strokeColor
    }
  ];
  const firstX = nodes[0].x;
  const lastX = nodes[nodes.length - 1].x;
  return /* @__PURE__ */ h("div", {
    className: "timeline-card",
    "data-testid": "longitudinal-timeline-card"
  }, /* @__PURE__ */ h("div", {
    className: "timeline-card-header"
  }, /* @__PURE__ */ h("h4", null, "Longitudinal Federal Registry-to-Publication Trajectory (", card.nct_id, ")"), /* @__PURE__ */ h("span", {
    className: `badge-tag badge-${oa.outcome_badge.toLowerCase()}`
  }, humanOutcomeLabel(oa.status))), /* @__PURE__ */ h("svg", {
    className: "timeline-svg",
    viewBox: "0 0 760 104",
    role: "img",
    "aria-label": `Longitudinal clinical trial timeline for ${card.nct_id}`
  }, /* @__PURE__ */ h("line", {
    x1: firstX,
    y1: "44",
    x2: lastX,
    y2: "44",
    stroke: "var(--timeline-track, #cbd5e1)",
    "stroke-width": "4",
    "stroke-linecap": "round"
  }), /* @__PURE__ */ h("line", {
    x1: nodes[nodes.length - 2].x,
    y1: "44",
    x2: lastX,
    y2: "44",
    stroke: strokeColor,
    "stroke-width": "4",
    "stroke-linecap": "round"
  }), nodes.map((nd) => /* @__PURE__ */ h("g", null, /* @__PURE__ */ h("circle", {
    cx: String(nd.x),
    cy: "44",
    r: "9",
    fill: "var(--surface)",
    stroke: nd.color,
    "stroke-width": "4"
  }), /* @__PURE__ */ h("text", {
    x: String(nd.x),
    y: "22",
    "text-anchor": "middle",
    fill: "var(--ink)",
    "font-size": "11.5",
    "font-weight": "700"
  }, nd.title), /* @__PURE__ */ h("text", {
    x: String(nd.x),
    y: "74",
    "text-anchor": "middle",
    fill: "var(--muted)",
    "font-size": "11"
  }, nd.date)))));
}

// trialglass/web/src/components/PatientView.tsx
var SHOWCASE_CATEGORIES = {
  household_safety: {
    label: "Household-Name Drugs & Safety Context",
    description: "Landmark trials where the primary study goal matched pre-registration, while thousands of Serious Adverse Events recorded on ClinicalTrials.gov were not stated as numeric totals in the article abstract.",
    items: [
      {
        pmid: "37952131",
        nctId: "NCT03574597",
        name: "Semaglutide (Wegovy \u2014 SELECT Obesity CV Trial)",
        journalYear: "NEJM \u2022 2023",
        participantsLabel: "17,604 participants",
        goalChip: "\u2713 Goal Matches",
        goalTone: "green",
        saeChip: "6,145 Federal SAEs \u2022 831 Deaths",
        saeTone: "yellow",
        takeaway: "3-point MACE cardiovascular primary goal matched 2018 registration; abstract omits the 6,145-participant federal SAE count."
      },
      {
        pmid: "41406444",
        nctId: "NCT04255433",
        name: "Tirzepatide vs. Dulaglutide (Mounjaro / Trulicity \u2014 SURPASS-CVOT)",
        journalYear: "NEJM \u2022 2025",
        participantsLabel: "13,299 participants",
        goalChip: "\u2713 Goal Matches",
        goalTone: "green",
        saeChip: "4,238 Federal SAEs \u2022 1,238 Deaths",
        saeTone: "yellow",
        takeaway: "MACE-3 cardiovascular goal matched 2020 registration; 4,238 participants with SAEs tabulated on ClinicalTrials.gov."
      },
      {
        pmid: "26551272",
        nctId: "NCT01206062",
        name: "Intensive Blood-Pressure Control (NIH SPRINT)",
        journalYear: "NEJM \u2022 2015",
        participantsLabel: "9,361 participants",
        goalChip: "\u2713 Goal Matches",
        goalTone: "green",
        saeChip: "3,529 Federal SAEs \u2022 365 Deaths",
        saeTone: "yellow",
        takeaway: "Composite cardiovascular goal matched 2010 baseline across multi-paper follow-up; 3,529 participants had posted SAEs."
      },
      {
        pmid: "26412456",
        nctId: "NCT01673867",
        name: "Nivolumab vs. Docetaxel (Opdivo \u2014 CheckMate 057)",
        journalYear: "NEJM \u2022 2015",
        participantsLabel: "615 participants",
        goalChip: "\u2713 Goal Matches",
        goalTone: "green",
        saeChip: "348 Federal SAEs \u2022 540 Deaths",
        saeTone: "yellow",
        takeaway: "Overall survival primary endpoint matched pre-registration; federal safety table details 348 SAE-affected participants."
      }
    ]
  },
  goal_differences: {
    label: "Primary Study Goal Differences",
    description: "Verified randomized trials where the published primary endpoint measurement or follow-up horizon differed from the earliest archived pre-completion ClinicalTrials.gov record.",
    items: [
      {
        pmid: "34807241",
        nctId: "NCT04377711",
        name: "Inhaled Ciclesonide for Outpatient COVID-19",
        journalYear: "JAMA Intern Med \u2022 2022",
        participantsLabel: "400 participants",
        goalChip: "\u25CF Goal Differs",
        goalTone: "red",
        saeChip: "10 Federal SAEs \u2022 0 Deaths",
        saeTone: "yellow",
        takeaway: "May 2020 baseline registered Day-30 hospital admission or death; published primary endpoint evaluated time to symptom alleviation."
      },
      {
        pmid: "26529159",
        nctId: "NCT01146873",
        name: "Pediatric HIV Efavirenz Switch (COMPare Benchmark)",
        journalYear: "JAMA \u2022 2015",
        participantsLabel: "298 participants",
        goalChip: "\u25CF Goal Differs",
        goalTone: "red",
        saeChip: "2 Federal SAEs \u2022 0 Deaths",
        saeTone: "yellow",
        takeaway: "2010 registry baseline specified viral rebound >1,000 copies/mL at 24 weeks; article reported >50 copies/mL at 48 weeks."
      },
      {
        pmid: "34015342",
        nctId: "NCT03926117",
        name: "Ziltivekimab IL-6 Inhibition in CKD (RESCUE)",
        journalYear: "The Lancet \u2022 2021",
        participantsLabel: "261 participants",
        goalChip: "\u25CF Window Differs",
        goalTone: "red",
        saeChip: "40 Federal SAEs \u2022 1 Death",
        saeTone: "yellow",
        takeaway: "2019 pre-completion archive listed CRP inflammation at 24 weeks; published primary analysis evaluated hs-CRP at 12 weeks."
      },
      {
        pmid: "37060545",
        nctId: "NCT03788434",
        name: "VE303 Microbiome Consortium for C. difficile",
        journalYear: "JAMA \u2022 2023",
        participantsLabel: "78 participants",
        goalChip: "\u25CF Window Differs",
        goalTone: "red",
        saeChip: "7 Federal SAEs \u2022 0 Deaths",
        saeTone: "yellow",
        takeaway: "2019 archive recorded Phase 3 dose selection / CDI recurrence over 24 weeks; published primary evaluated recurrence at 8 weeks."
      }
    ]
  },
  early_updates: {
    label: "Transparent Early Updates",
    description: "Trials whose investigators updated the primary endpoint on ClinicalTrials.gov prior to primary completion/unblinding \u2014 showing how 118 monthly AACT archives distinguish early protocol updates from post-completion shifts.",
    items: [
      {
        pmid: "32445440",
        nctId: "NCT04280705",
        name: "Remdesivir for COVID-19 (Veklury \u2014 NIH ACTT-1)",
        journalYear: "NEJM \u2022 2020",
        participantsLabel: "1,062 participants",
        goalChip: "\u25B2 Updated Pre-Completion",
        goalTone: "yellow",
        saeChip: "\u2713 294 SAEs Reported in Both",
        saeTone: "green",
        takeaway: "Updated April 2, 2020 prior to unblinding from Day-15 ordinal distribution to time to recovery through 28 days."
      },
      {
        pmid: "38848477",
        nctId: "NCT05576662",
        name: "Nirmatrelvir-Ritonavir for Long COVID (Paxlovid \u2014 STOP-PASC)",
        journalYear: "JAMA Intern Med \u2022 2024",
        participantsLabel: "155 participants",
        goalChip: "\u25B2 Updated Pre-Completion",
        goalTone: "yellow",
        saeChip: "4 Federal SAEs \u2022 0 Deaths",
        saeTone: "yellow",
        takeaway: "Updated in pre-completion AACT snapshot from Week-10 PROMIS Fatigue score to pooled severity of 6 Long COVID symptoms."
      },
      {
        pmid: "41772149",
        nctId: "NCT05616013",
        name: "Bimagrumab + Semaglutide Combination for Obesity",
        journalYear: "Nature Medicine \u2022 2026",
        participantsLabel: "501 participants",
        goalChip: "\u25B2 Updated Pre-Completion",
        goalTone: "yellow",
        saeChip: "62 Federal SAEs \u2022 0 Deaths",
        saeTone: "yellow",
        takeaway: "Updated prior to primary completion cutoff from Week-48 waist circumference (cm) to Week-48 body weight change."
      }
    ]
  }
};
var TOP_JOURNAL_PATTERNS = [
  "new england journal of medicine",
  "jama",
  "lancet",
  "bmj",
  "nature medicine",
  "annals of internal medicine"
];
var OUTCOME_FACET_MAP = {
  goal_diff: "PRIMARY_ENDPOINT_DIFFERS_FROM_BASELINE",
  early_update: "AMENDED_PRE_COMPLETION",
  goal_match: "CONSISTENT_PRE_REGISTERED"
};
function matchesSelectedFacets(it, selectedFacets) {
  if (selectedFacets.length === 0) return true;
  const outcomePills = selectedFacets.filter((f) => f === "goal_diff" || f === "early_update" || f === "goal_match");
  if (outcomePills.length > 0) {
    const matchesAnyOutcome = outcomePills.some((f) => it.outcome_status === OUTCOME_FACET_MAP[f]);
    if (!matchesAnyOutcome) return false;
  }
  if (selectedFacets.includes("sae_gap")) {
    const hasGap = (it.sae_status === "ABSTRACT_OMITS_NUMERIC_SAES" || it.sae_status === "ABSTRACT_OMITS_SAES_AND_WINDOW_DIFFERS") && it.registry_serious_affected > 0;
    if (!hasGap) return false;
  }
  if (selectedFacets.includes("top_journals")) {
    const j = (it.journal || "").toLowerCase();
    if (!TOP_JOURNAL_PATTERNS.some((pat) => j.includes(pat))) return false;
  }
  return true;
}
function sortCatalogItems(items, sortKey) {
  if (sortKey === "default") return items;
  const copy = items.slice();
  if (sortKey === "sae_desc") {
    copy.sort((a, b) => b.registry_serious_affected - a.registry_serious_affected || b.registry_deaths_affected - a.registry_deaths_affected);
  } else if (sortKey === "sae_asc") {
    copy.sort((a, b) => a.registry_serious_affected - b.registry_serious_affected || a.nct_id.localeCompare(b.nct_id));
  } else if (sortKey === "deaths_desc") {
    copy.sort((a, b) => b.registry_deaths_affected - a.registry_deaths_affected || b.registry_serious_affected - a.registry_serious_affected);
  } else if (sortKey === "year_desc") {
    copy.sort((a, b) => Number(b.pub_year || 0) - Number(a.pub_year || 0) || b.registry_serious_affected - a.registry_serious_affected);
  }
  return copy;
}
function readablePaperScope(scope) {
  if (scope === "PRIMARY") return "Primary Trial Report";
  if (scope === "SECONDARY_SUBSTUDY") return "Secondary / Sub-Study Article";
  return scope;
}
function PatientView(props) {
  const { audienceMode, showcaseCategory, selectedFacets, selectedBadges, catalogSort, selectedFromTablePmid, factsFlashActive, actionFeedback, query, loading, error, activeCard, lastShardPrefix, lastNormalizedKey, catalog, catalogFilter, catalogVisibleLimit, onAudienceModeChange, onShowcaseCategoryChange, onToggleCatalogFacet, onToggleCatalogBadge, onCatalogSortChange, onResetAllCatalogFilters, onSelectFromTable, onJumpBackToTableRow, onExportJson, onCopyCitation, onSearch, onCatalogFilterChange, onCatalogShowMore } = props;
  const isClinician = audienceMode === "clinician";
  const trimmedFilter = catalogFilter.trim().toLowerCase();
  const baseFilteredCatalog = catalog.filter((it) => {
    if (selectedBadges.length > 0 && !selectedBadges.includes(it.overall_badge)) return false;
    if (!matchesSelectedFacets(it, selectedFacets)) return false;
    if (!trimmedFilter) return true;
    return it.nct_id.toLowerCase().includes(trimmedFilter) || it.pmid.includes(trimmedFilter) || it.condition_plain.toLowerCase().includes(trimmedFilter) || it.title.toLowerCase().includes(trimmedFilter) || it.journal.toLowerCase().includes(trimmedFilter) || it.overall_badge.toLowerCase() === trimmedFilter || it.drug_aliases.some((a) => a.toLowerCase().includes(trimmedFilter));
  });
  const filteredCatalog = sortCatalogItems(baseFilteredCatalog, catalogSort);
  const visibleCatalog = filteredCatalog.slice(0, catalogVisibleLimit);
  const distinctRctCount = new Set(catalog.map((it) => it.nct_id)).size || 8294;
  const activeShowcase = SHOWCASE_CATEGORIES[showcaseCategory];
  const activePmid = activeCard?.pmid ?? "";
  const handleSubmit = (ev) => {
    ev.preventDefault();
    const form = ev.currentTarget;
    const input = form.querySelector("input[name='trial_query']");
    if (input && input.value.trim()) {
      onSearch(input.value.trim());
    }
  };
  const changedSet = new Set((activeCard?.outcome_audit.changed_elements ?? []).map((x) => x.toLowerCase()));
  const baseQuoteFmt = activeCard ? formatReadableQuote(activeCard.outcome_audit.v_baseline_5elements.verbatim_quote, activeCard.outcome_audit.v_baseline_5elements.specific_measurement) : null;
  const finalQuoteFmt = activeCard ? formatReadableQuote(activeCard.outcome_audit.v_final_5elements.verbatim_quote, activeCard.outcome_audit.v_final_5elements.specific_measurement) : null;
  const pubQuoteFmt = activeCard ? formatReadableQuote(activeCard.outcome_audit.published_5elements.verbatim_quote, activeCard.outcome_audit.published_5elements.specific_measurement) : null;
  return /* @__PURE__ */ h("section", {
    className: "panel",
    "data-testid": "patient-view-panel"
  }, /* @__PURE__ */ h("div", {
    className: "hero-box"
  }, /* @__PURE__ */ h("div", {
    className: "hero-top-row"
  }, /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("div", {
    className: "hero-kicker"
  }, isClinician ? "2017\u20132026 U.S. Federal Randomized Trial Census \u2022 118 Monthly CTTI AACT Archives" : "Independent Public Medical Study Facts Observatory"), /* @__PURE__ */ h("h2", null, isClinician ? "Longitudinal Outcome-Switching & Federal Safety-Table Lookup" : "Compare Published Medical Studies With Official Federal Trial Records")), /* @__PURE__ */ h("div", {
    className: "corpus-stat-strip",
    "aria-label": "Observatory census scale"
  }, /* @__PURE__ */ h("span", null, /* @__PURE__ */ h("strong", null, distinctRctCount.toLocaleString()), " Completed RCTs"), /* @__PURE__ */ h("span", null, "\u2022"), /* @__PURE__ */ h("span", null, /* @__PURE__ */ h("strong", null, (catalog.length || 12017).toLocaleString()), " Linked Articles"), /* @__PURE__ */ h("span", null, "\u2022"), /* @__PURE__ */ h("span", null, /* @__PURE__ */ h("strong", null, "0"), " Tracking Cookies"))), /* @__PURE__ */ h("p", {
    className: "subtitle"
  }, isClinician ? /* @__PURE__ */ h("span", null, "Search by ", /* @__PURE__ */ h("strong", null, "NCT ID"), ", ", /* @__PURE__ */ h("strong", null, "PubMed PMID / URL"), ", ", /* @__PURE__ */ h("strong", null, "DOI"), ", or", " ", /* @__PURE__ */ h("strong", null, "Drug / Intervention Alias"), ". Lookups hash locally into a 12-bit", " ", /* @__PURE__ */ h("code", null, "/pub_shard/{3_hex}.json.br"), " bucket so zero single-study query strings reach the CDN.") : /* @__PURE__ */ h("span", null, "Enter a ", /* @__PURE__ */ h("strong", null, "Medication Name"), " (such as ", /* @__PURE__ */ h("em", null, "semaglutide"), " [Wegovy], ", /* @__PURE__ */ h("em", null, "tirzepatide"), " ", "[Mounjaro], ", /* @__PURE__ */ h("em", null, "nivolumab"), " [Opdivo], or ", /* @__PURE__ */ h("em", null, "remdesivir"), " [Veklury]), a", " ", /* @__PURE__ */ h("strong", null, "PubMed link / PMID"), ", or a ", /* @__PURE__ */ h("strong", null, "ClinicalTrials.gov NCT ID"), " to see whether the published main goal matches the original U.S. registry plan and inspect the full federal Serious Adverse Event table.")), /* @__PURE__ */ h("form", {
    className: "search-bar",
    onSubmit: handleSubmit
  }, /* @__PURE__ */ h("input", {
    type: "text",
    name: "trial_query",
    "data-testid": "patient-search-input",
    value: query,
    placeholder: "Search by generic or brand drug name (semaglutide, tirzepatide, nivolumab, remdesivir), PMID, DOI, or NCT ID...",
    "aria-label": "Search clinical trial by drug name, PMID, DOI, or NCT ID"
  }), /* @__PURE__ */ h("button", {
    type: "submit",
    className: "btn-primary",
    "data-testid": "patient-search-btn",
    disabled: loading
  }, loading ? "Loading Study..." : "Look Up Study")), /* @__PURE__ */ h("div", {
    className: "showcase-wrap",
    "data-testid": "showcase-section"
  }, /* @__PURE__ */ h("div", {
    className: "showcase-header"
  }, /* @__PURE__ */ h("span", {
    className: "showcase-title"
  }, "Featured Major-Journal Case Studies:"), /* @__PURE__ */ h("div", {
    className: "showcase-tabs",
    role: "tablist",
    "aria-label": "Featured clinical trial categories"
  }, Object.keys(SHOWCASE_CATEGORIES).map((catId) => /* @__PURE__ */ h("button", {
    type: "button",
    role: "tab",
    "data-testid": `showcase-tab-${catId}`,
    "aria-selected": String(showcaseCategory === catId),
    className: showcaseCategory === catId ? "showcase-tab-btn active" : "showcase-tab-btn",
    onClick: () => onShowcaseCategoryChange(catId)
  }, SHOWCASE_CATEGORIES[catId].label)))), /* @__PURE__ */ h("p", {
    className: "rationale-note",
    style: "margin: 0 0 0.7rem;"
  }, activeShowcase.description), /* @__PURE__ */ h("div", {
    className: "showcase-grid"
  }, activeShowcase.items.map((sc) => /* @__PURE__ */ h("button", {
    type: "button",
    className: activePmid === sc.pmid ? "showcase-card selected" : "showcase-card",
    "data-testid": `showcase-card-PMID:${sc.pmid}`,
    onClick: () => onSearch(`PMID:${sc.pmid}`)
  }, /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("div", {
    className: "sc-top"
  }, /* @__PURE__ */ h("span", {
    className: "sc-journal"
  }, sc.journalYear), /* @__PURE__ */ h("span", null, sc.participantsLabel)), /* @__PURE__ */ h("div", {
    className: "sc-name",
    style: "margin-top:0.25rem;"
  }, sc.name), /* @__PURE__ */ h("div", {
    className: "sc-takeaway",
    style: "margin-top:0.28rem;"
  }, sc.takeaway)), /* @__PURE__ */ h("div", {
    className: "sc-chips"
  }, /* @__PURE__ */ h("span", {
    className: `mini-badge badge-${sc.goalTone}`
  }, sc.goalChip), /* @__PURE__ */ h("span", {
    className: `mini-badge badge-${sc.saeTone}`
  }, sc.saeChip))))))), lastShardPrefix && /* @__PURE__ */ h("div", {
    className: "privacy-receipt",
    "data-testid": "kanon-receipt"
  }, isClinician ? /* @__PURE__ */ h("span", null, /* @__PURE__ */ h("strong", null, "k-Anonymous Shard Receipt:"), " Key ", /* @__PURE__ */ h("code", null, lastNormalizedKey), " hashed locally to prefix", " ", /* @__PURE__ */ h("code", null, "/pub_shard/", lastShardPrefix, ".json.br"), " (0 single-study query parameters transmitted).") : /* @__PURE__ */ h("span", null, /* @__PURE__ */ h("strong", null, "Private Lookup Active:"), " Your search (", /* @__PURE__ */ h("code", null, lastNormalizedKey), ") was matched inside a grouped static bundle (", /* @__PURE__ */ h("code", null, lastShardPrefix), ") in your browser \u2014 no server logs which condition you viewed."), /* @__PURE__ */ h("button", {
    type: "button",
    className: "btn-subtle",
    onClick: () => onAudienceModeChange(isClinician ? "patient" : "clinician")
  }, isClinician ? "Switch to Plain-Language Patient View" : "Switch to Clinician & Researcher Proof")), error && /* @__PURE__ */ h("div", {
    className: "alert-card badge-yellow",
    "data-testid": "search-error"
  }, /* @__PURE__ */ h("strong", null, "Study Lookup Notice:"), " ", error), activeCard && /* @__PURE__ */ h("div", {
    className: factsFlashActive ? "facts-box-shell facts-focus-flash" : "facts-box-shell",
    "data-testid": "patient-audit-card"
  }, /* @__PURE__ */ h("div", {
    className: "facts-header"
  }, /* @__PURE__ */ h("div", {
    className: "facts-super"
  }, /* @__PURE__ */ h("span", {
    className: "facts-box-label"
  }, "Clinical Study Facts"), /* @__PURE__ */ h("span", {
    className: `badge-tag badge-${activeCard.overall_badge.toLowerCase()}`,
    "data-testid": "overall-traffic-badge"
  }, activeCard.overall_badge, " \u2014 ", humanOverallBannerText(activeCard))), /* @__PURE__ */ h("h3", {
    "data-testid": "card-study-title"
  }, activeCard.title), /* @__PURE__ */ h("p", {
    className: "meta-line"
  }, /* @__PURE__ */ h("strong", null, "Journal:"), " ", /* @__PURE__ */ h("em", null, activeCard.journal), " (", activeCard.pub_year, ") \u2022", " ", /* @__PURE__ */ h("strong", null, "Condition:"), " ", activeCard.condition_plain, " \u2022", " ", /* @__PURE__ */ h("strong", null, "U.S. Registry:"), " ", /* @__PURE__ */ h("a", {
    href: `https://clinicaltrials.gov/study/${encodeURIComponent(activeCard.nct_id)}`,
    target: "_blank",
    rel: "noopener noreferrer",
    style: "color: var(--brand-accent); font-weight: 700;"
  }, /* @__PURE__ */ h("code", null, activeCard.nct_id)), " ", "\u2022 ", /* @__PURE__ */ h("strong", null, "PubMed:"), " ", /* @__PURE__ */ h("a", {
    href: `https://pubmed.ncbi.nlm.nih.gov/${encodeURIComponent(activeCard.pmid)}/`,
    target: "_blank",
    rel: "noopener noreferrer",
    style: "color: var(--brand-accent); font-weight: 700;"
  }, /* @__PURE__ */ h("code", null, "PMID:", activeCard.pmid)), activeCard.lead_sponsor ? ` \u2022 Sponsor: ${activeCard.lead_sponsor}` : "")), /* @__PURE__ */ h("div", {
    className: "facts-action-toolbar",
    "data-testid": "facts-action-toolbar"
  }, /* @__PURE__ */ h("button", {
    type: "button",
    className: "btn-doctor-pdf",
    "data-testid": "download-doctor-pdf-btn",
    onClick: () => triggerDoctorPdfDownload(activeCard)
  }, "Download 1-Page Doctor Questions (PDF)"), /* @__PURE__ */ h("a", {
    className: "btn-outline",
    "data-testid": "submit-sap-link",
    href: /^https:\/\//i.test(activeCard.patient_view_6th_grade.submit_sap_amendment_url || "") ? activeCard.patient_view_6th_grade.submit_sap_amendment_url : "https://github.com/yetti-bear/trialglass/issues",
    target: "_blank",
    rel: "noopener noreferrer"
  }, "Submit Verified Protocol / SAP Link"), isClinician && /* @__PURE__ */ h("button", {
    type: "button",
    className: "btn-outline",
    "data-testid": "copy-citation-btn",
    onClick: () => onCopyCitation(activeCard)
  }, "Copy Citation"), isClinician && /* @__PURE__ */ h("button", {
    type: "button",
    className: "btn-outline",
    "data-testid": "export-json-btn",
    onClick: () => onExportJson(activeCard)
  }, "Export JSON"), actionFeedback && /* @__PURE__ */ h("span", {
    style: "font-size:0.79rem;color:var(--green-ink);font-weight:700;",
    "data-testid": "action-feedback"
  }, actionFeedback)), /* @__PURE__ */ h("div", {
    className: "screening-disclaimer-bar"
  }, /* @__PURE__ */ h("span", null, /* @__PURE__ */ h("strong", null, "Neutral Public-Record Screening:"), " Automated comparison of archived", " ", /* @__PURE__ */ h("code", null, "ClinicalTrials.gov"), " records and published text. Differences may reflect documented protocol/SAP updates explained in the full paper; not medical advice.")), /* @__PURE__ */ h("div", {
    className: "facts-body"
  }, isClinician && /* @__PURE__ */ h(LongitudinalTimelineSvg, {
    card: activeCard
  }), /* @__PURE__ */ h("div", {
    className: "traffic-grid"
  }, /* @__PURE__ */ h("article", {
    className: `traffic-card rail-${activeCard.patient_view_6th_grade.outcome_card.badge.toLowerCase()}`,
    "data-testid": "plain-outcome-card"
  }, /* @__PURE__ */ h("div", {
    className: "card-kicker-row"
  }, /* @__PURE__ */ h("span", {
    className: "card-kicker"
  }, "1. Primary Study Goal Check"), /* @__PURE__ */ h("span", {
    className: `mini-badge badge-${activeCard.patient_view_6th_grade.outcome_card.badge.toLowerCase()}`
  }, humanOutcomeLabel(activeCard.outcome_audit.status))), /* @__PURE__ */ h("h4", null, activeCard.patient_view_6th_grade.outcome_card.headline), /* @__PURE__ */ h("p", null, activeCard.patient_view_6th_grade.outcome_card.plain_explanation), !isClinician && baseQuoteFmt && pubQuoteFmt && /* @__PURE__ */ h("div", {
    className: "plain-goal-compare"
  }, /* @__PURE__ */ h("div", {
    className: "goal-mini-row"
  }, /* @__PURE__ */ h("span", {
    className: "goal-mini-label"
  }, "Initial U.S. Federal Registry Plan (", activeCard.outcome_audit.study_first_submitted_date || "Archived", ")"), /* @__PURE__ */ h("span", null, baseQuoteFmt.cleanText)), /* @__PURE__ */ h("div", {
    className: "goal-mini-row"
  }, /* @__PURE__ */ h("span", {
    className: "goal-mini-label"
  }, "Published Journal Article Main Goal (", activeCard.pub_year, ")"), /* @__PURE__ */ h("span", null, pubQuoteFmt.cleanText)))), /* @__PURE__ */ h("article", {
    className: `traffic-card rail-${activeCard.patient_view_6th_grade.safety_card.badge.toLowerCase()}`,
    "data-testid": "plain-safety-card"
  }, /* @__PURE__ */ h("div", {
    className: "card-kicker-row"
  }, /* @__PURE__ */ h("span", {
    className: "card-kicker"
  }, "2. Official Federal Safety Table"), /* @__PURE__ */ h("span", {
    className: `mini-badge badge-${activeCard.patient_view_6th_grade.safety_card.badge.toLowerCase()}`
  }, humanSaeLabel(activeCard.sae_audit.status, activeCard.sae_audit.registry.total_serious_affected))), /* @__PURE__ */ h("h4", null, activeCard.patient_view_6th_grade.safety_card.headline), /* @__PURE__ */ h("p", null, activeCard.patient_view_6th_grade.safety_card.plain_explanation), /* @__PURE__ */ h(SafetyFactsVisual, {
    card: activeCard,
    showPerArm: true
  }))), activeCard.sibling_publications.length > 1 && /* @__PURE__ */ h("div", {
    className: "sibling-box",
    "data-testid": "multi-paper-siblings"
  }, /* @__PURE__ */ h("strong", null, "Related Articles Linked to Trial ", activeCard.nct_id, " (", activeCard.sibling_publications.length, " indexed publications):"), /* @__PURE__ */ h("div", {
    className: "quick-pills",
    style: "margin-top:0.5rem;"
  }, activeCard.sibling_publications.map((sib) => /* @__PURE__ */ h("button", {
    type: "button",
    className: sib.pmid === activeCard.pmid ? "pill-btn active" : "pill-btn",
    onClick: () => onSearch(`PMID:${sib.pmid}`)
  }, "PMID:", sib.pmid, " \u2014 ", readablePaperScope(sib.paper_scope))))), !isClinician && /* @__PURE__ */ h("div", {
    className: "doctor-questions-box",
    "data-testid": "doctor-questions-box"
  }, /* @__PURE__ */ h("h4", null, "Questions to Discuss With Your Doctor"), /* @__PURE__ */ h("ul", null, activeCard.patient_view_6th_grade.questions_for_doctor.map((q) => /* @__PURE__ */ h("li", null, q)))), !isClinician && /* @__PURE__ */ h("div", {
    className: "privacy-receipt",
    style: "background: var(--surface-warm);",
    "data-testid": "clinician-depth-callout"
  }, /* @__PURE__ */ h("span", null, /* @__PURE__ */ h("strong", null, "Looking for technical registry proof?"), " View the longitudinal registry timeline, CONSORT 5-element diff matrix, per-arm integer safety tables, and SHA-256 provenance anchors."), /* @__PURE__ */ h("button", {
    type: "button",
    className: "btn-outline",
    "data-testid": "inline-switch-to-clinician-btn",
    onClick: () => onAudienceModeChange("clinician")
  }, "Open Clinician & Researcher Proof \u2192")), isClinician && /* @__PURE__ */ h("div", {
    className: "proof-section"
  }, /* @__PURE__ */ h("div", {
    className: "proof-header-row"
  }, /* @__PURE__ */ h("h4", null, "Verbatim Federal Record vs. Published Article Matrix (Zarin / CONSORT 5 Elements)"), /* @__PURE__ */ h("span", {
    className: "mini-badge badge-yellow",
    style: "font-family:var(--font-mono);"
  }, activeCard.text_tier === "FULLTEXT_PMC_JATS_XML" ? "Full-Text PMC JATS XML" : "PubMed Structured XML")), /* @__PURE__ */ h("p", {
    className: "rationale-note",
    "data-testid": "outcome-status-code"
  }, "Classification: ", /* @__PURE__ */ h("code", null, activeCard.outcome_audit.status), " \u2014 ", activeCard.outcome_audit.rationale), /* @__PURE__ */ h("div", {
    className: "table-scroll"
  }, /* @__PURE__ */ h("table", {
    className: "proof-table",
    "data-testid": "verbatim-outcome-table"
  }, /* @__PURE__ */ h("thead", null, /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("th", null, "CONSORT Element"), /* @__PURE__ */ h("th", null, "Pre-Completion Archive (", /* @__PURE__ */ h("code", null, "v_baseline"), ",", " ", activeCard.outcome_audit.study_first_submitted_date || "N/A", ")"), /* @__PURE__ */ h("th", null, "Final Registry State (", /* @__PURE__ */ h("code", null, "v_final"), ")"), /* @__PURE__ */ h("th", null, "Published Paper (", /* @__PURE__ */ h("code", null, "PMID:", activeCard.pmid), ")"))), /* @__PURE__ */ h("tbody", null, /* @__PURE__ */ h("tr", {
    className: changedSet.has("domain") ? "diff-row-changed" : ""
  }, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "1. Domain"), changedSet.has("domain") && /* @__PURE__ */ h("span", {
    className: "diff-chip"
  }, "Differs")), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.v_baseline_5elements.domain), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.v_final_5elements.domain), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.published_5elements.domain)), /* @__PURE__ */ h("tr", {
    className: changedSet.has("specific_measurement") || changedSet.has("measurement") ? "diff-row-changed" : ""
  }, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "2. Specific Measurement"), (changedSet.has("specific_measurement") || changedSet.has("measurement")) && /* @__PURE__ */ h("span", {
    className: "diff-chip"
  }, "Differs")), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.v_baseline_5elements.specific_measurement), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.v_final_5elements.specific_measurement), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.published_5elements.specific_measurement)), /* @__PURE__ */ h("tr", {
    className: changedSet.has("specific_metric") || changedSet.has("metric") ? "diff-row-changed" : ""
  }, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "3. Specific Metric"), (changedSet.has("specific_metric") || changedSet.has("metric")) && /* @__PURE__ */ h("span", {
    className: "diff-chip"
  }, "Differs")), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.v_baseline_5elements.specific_metric), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.v_final_5elements.specific_metric), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.published_5elements.specific_metric)), /* @__PURE__ */ h("tr", {
    className: changedSet.has("aggregation_method") || changedSet.has("aggregation") ? "diff-row-changed" : ""
  }, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "4. Aggregation"), (changedSet.has("aggregation_method") || changedSet.has("aggregation")) && /* @__PURE__ */ h("span", {
    className: "diff-chip"
  }, "Differs")), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.v_baseline_5elements.aggregation_method), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.v_final_5elements.aggregation_method), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.published_5elements.aggregation_method)), /* @__PURE__ */ h("tr", {
    className: changedSet.has("time_point") ? "diff-row-changed" : ""
  }, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "5. Time-Point"), changedSet.has("time_point") && /* @__PURE__ */ h("span", {
    className: "diff-chip"
  }, "Differs")), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.v_baseline_5elements.time_point), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.v_final_5elements.time_point), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.published_5elements.time_point)), /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "Verbatim Anchor Quote")), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("q", null, baseQuoteFmt?.cleanText)), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("q", null, finalQuoteFmt?.cleanText), finalQuoteFmt?.wasRawJson && /* @__PURE__ */ h("details", {
    style: "margin-top:0.3rem;font-size:0.75rem;"
  }, /* @__PURE__ */ h("summary", {
    style: "cursor:pointer;color:var(--brand-accent);"
  }, "Show raw JSON anchor"), /* @__PURE__ */ h("code", null, activeCard.outcome_audit.v_final_5elements.verbatim_quote))), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("q", null, pubQuoteFmt?.cleanText))), /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "Source SHA-256")), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("code", null, activeCard.outcome_audit.v_baseline_5elements.source_doc_hash.slice(0, 16), "\u2026")), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("code", null, activeCard.outcome_audit.v_final_5elements.source_doc_hash.slice(0, 16), "\u2026")), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("code", null, activeCard.outcome_audit.published_5elements.source_doc_hash.slice(0, 16), "\u2026"))))))), isClinician && /* @__PURE__ */ h("div", {
    className: "proof-section"
  }, /* @__PURE__ */ h("h4", null, "Deterministic Integer Serious Adverse Event (SAE) Accounting (", activeCard.nct_id, ")"), /* @__PURE__ */ h("p", {
    className: "rationale-note"
  }, "Status: ", /* @__PURE__ */ h("code", null, activeCard.sae_audit.status), " \u2014 ", activeCard.sae_audit.window_comparison_note), /* @__PURE__ */ h("div", {
    className: "table-scroll"
  }, /* @__PURE__ */ h("table", {
    className: "proof-table",
    "data-testid": "integer-sae-table"
  }, /* @__PURE__ */ h("thead", null, /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("th", null, "Source / Study Arm"), /* @__PURE__ */ h("th", null, "Observation Time-Frame"), /* @__PURE__ */ h("th", null, "Denominator (At Risk)"), /* @__PURE__ */ h("th", null, "Participants With SAEs"), /* @__PURE__ */ h("th", null, "All-Cause Deaths"))), /* @__PURE__ */ h("tbody", null, /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "ClinicalTrials.gov Non-Overlapping Total (", activeCard.nct_id, ")")), /* @__PURE__ */ h("td", null, activeCard.sae_audit.registry.time_frame || "Posted registry window"), /* @__PURE__ */ h("td", null, activeCard.sae_audit.registry.num_at_risk.toLocaleString()), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, activeCard.sae_audit.registry.total_serious_affected.toLocaleString())), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, activeCard.sae_audit.registry.total_deaths_affected.toLocaleString()))), activeCard.sae_audit.registry.arms.map((arm) => /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("td", null, "\xA0\xA0\u2022 ", arm.title, " ", arm.is_summary_total_row ? /* @__PURE__ */ h("em", null, "(summary row excluded from sum)") : null), /* @__PURE__ */ h("td", null, activeCard.sae_audit.registry.time_frame || "\u2014"), /* @__PURE__ */ h("td", null, arm.serious_at_risk.toLocaleString()), /* @__PURE__ */ h("td", null, arm.serious_affected.toLocaleString()), /* @__PURE__ */ h("td", null, arm.deaths_affected.toLocaleString()))), /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "Published Article (PMID:", activeCard.pmid, ")")), /* @__PURE__ */ h("td", null, activeCard.sae_audit.publication.time_frame || "See article text"), /* @__PURE__ */ h("td", null, activeCard.sae_audit.publication.denominator !== null ? activeCard.sae_audit.publication.denominator.toLocaleString() : "See quote"), /* @__PURE__ */ h("td", null, activeCard.sae_audit.publication.reported_sae_total !== null ? activeCard.sae_audit.publication.reported_sae_total.toLocaleString() : "Not tabulated as single total", " ", "(Abstract numeric: ", activeCard.sae_audit.publication.abstract_has_numeric_sae_count ? "Yes" : "No", ")"), /* @__PURE__ */ h("td", null, "See article text"))))), activeCard.sae_audit.registry.top_serious_events && activeCard.sae_audit.registry.top_serious_events.length > 0 && /* @__PURE__ */ h("div", {
    style: "margin-top:0.8rem;"
  }, /* @__PURE__ */ h("strong", {
    style: "font-size:0.82rem;color:var(--heading-ink);"
  }, "Top Posted MedDRA Serious Adverse Event Terms (", activeCard.nct_id, "):"), /* @__PURE__ */ h("div", {
    className: "quick-pills",
    style: "margin-top:0.4rem;"
  }, activeCard.sae_audit.registry.top_serious_events.slice(0, 6).map((ev) => /* @__PURE__ */ h("span", {
    className: "pill-btn",
    style: "cursor:default;background:var(--surface-muted);color:var(--ink);border-color:var(--border);"
  }, ev.term, " (", ev.organ_system, "): ", /* @__PURE__ */ h("strong", null, ev.num_affected.toLocaleString()))))), activeCard.sae_audit.publication.verbatim_quote && /* @__PURE__ */ h("p", {
    className: "quote-box"
  }, /* @__PURE__ */ h("strong", null, "Verbatim Article Safety Quote:"), " ", /* @__PURE__ */ h("q", null, activeCard.sae_audit.publication.verbatim_quote))), isClinician && /* @__PURE__ */ h("div", {
    className: "doctor-questions-box",
    "data-testid": "doctor-questions-box"
  }, /* @__PURE__ */ h("h4", null, "Shared Decision-Making Discussion Prompts (Patient Handout Preview)"), /* @__PURE__ */ h("ul", null, activeCard.patient_view_6th_grade.questions_for_doctor.map((q) => /* @__PURE__ */ h("li", null, q)))), /* @__PURE__ */ h("footer", {
    className: "statutory-footer",
    "data-testid": "statutory-notice"
  }, activeCard.patient_view_6th_grade.statutory_notice))), /* @__PURE__ */ h("div", {
    className: "catalog-section",
    id: "census-explorer-section",
    "data-testid": "census-explorer-section"
  }, /* @__PURE__ */ h("div", {
    className: "hero-top-row",
    style: "margin-bottom:0.65rem;"
  }, /* @__PURE__ */ h("h3", {
    style: "margin:0;font-family:var(--font-serif);color:var(--heading-ink);"
  }, "Explore the 2017\u20132026 U.S. Federal Trial Census (", catalog.length.toLocaleString(), " Linked Publications Across", " ", distinctRctCount.toLocaleString(), " Completed RCTs)")), /* @__PURE__ */ h("form", {
    className: "search-bar",
    style: "margin-bottom: 0.55rem;",
    onSubmit: (ev) => {
      ev.preventDefault();
      const f = ev.currentTarget;
      const inp = f.querySelector("input[name='catalog_filter']");
      onCatalogFilterChange(inp ? inp.value : "");
    }
  }, /* @__PURE__ */ h("input", {
    type: "text",
    name: "catalog_filter",
    "data-testid": "catalog-filter-input",
    value: catalogFilter,
    placeholder: "Sample filter ideas: semaglutide, breast cancer, JAMA, NCT04280705, PMID:37952131, or asthma...",
    "aria-label": "Filter audited clinical trial catalog locally"
  }), /* @__PURE__ */ h("button", {
    type: "submit",
    className: "btn-outline",
    "data-testid": "catalog-filter-btn"
  }, "Filter Census"), (catalogFilter || selectedFacets.length > 0 || selectedBadges.length > 0 || catalogSort !== "default") && /* @__PURE__ */ h("button", {
    type: "button",
    className: "btn-outline",
    "data-testid": "catalog-reset-all-btn",
    onClick: onResetAllCatalogFilters
  }, "Reset Filters")), /* @__PURE__ */ h("div", {
    className: "catalog-pill-toolbar",
    "data-testid": "catalog-facet-chips"
  }, /* @__PURE__ */ h("div", {
    className: "pill-group-row"
  }, /* @__PURE__ */ h("span", {
    className: "pill-group-label"
  }, "Status:"), /* @__PURE__ */ h("button", {
    type: "button",
    "data-testid": "badge-pill-ALL",
    "aria-pressed": String(selectedBadges.length === 0),
    className: selectedBadges.length === 0 ? "pill-btn active" : "pill-btn",
    onClick: () => onToggleCatalogBadge("ALL")
  }, "All Statuses"), [
    [
      "RED",
      "\u25CF Red (Goal Differs)",
      "pill-dot-red"
    ],
    [
      "YELLOW",
      "\u25B2 Yellow (Context / SAE Gap)",
      "pill-dot-yellow"
    ],
    [
      "GREEN",
      "\u2713 Green (Aligned)",
      "pill-dot-green"
    ]
  ].map(([bId, bLabel, extraCls]) => {
    const isSelected = selectedBadges.includes(bId);
    return /* @__PURE__ */ h("button", {
      type: "button",
      "data-testid": `badge-pill-${bId}`,
      "aria-pressed": String(isSelected),
      className: `pill-btn ${extraCls} ${isSelected ? "active" : ""}`.trim(),
      onClick: () => onToggleCatalogBadge(bId),
      title: isSelected ? "Click again to deactivate filter" : "Click to add status filter"
    }, bLabel);
  })), /* @__PURE__ */ h("div", {
    className: "pill-group-row"
  }, /* @__PURE__ */ h("span", {
    className: "pill-group-label"
  }, "Filters:"), /* @__PURE__ */ h("button", {
    type: "button",
    "data-testid": "facet-chip-all",
    "aria-pressed": String(selectedFacets.length === 0),
    className: selectedFacets.length === 0 ? "pill-btn active" : "pill-btn",
    onClick: () => onToggleCatalogFacet("all")
  }, "All Checks"), [
    [
      "goal_diff",
      "Goal Differs From Baseline"
    ],
    [
      "early_update",
      "Updated Pre-Completion"
    ],
    [
      "goal_match",
      "Goal Matches Registry"
    ],
    [
      "sae_gap",
      "Abstract Omits SAEs"
    ],
    [
      "top_journals",
      "NEJM / JAMA / Lancet / BMJ"
    ]
  ].map(([fId, fLabel]) => {
    const isSelected = selectedFacets.includes(fId);
    return /* @__PURE__ */ h("button", {
      type: "button",
      "data-testid": `facet-chip-${fId}`,
      "aria-pressed": String(isSelected),
      className: isSelected ? "pill-btn active" : "pill-btn",
      onClick: () => onToggleCatalogFacet(fId),
      title: isSelected ? "Click again to deactivate filter" : "Click to combine filter"
    }, fLabel);
  })), /* @__PURE__ */ h("div", {
    className: "pill-group-row"
  }, /* @__PURE__ */ h("span", {
    className: "pill-group-label"
  }, "Sort Table:"), [
    [
      "default",
      "Default Order"
    ],
    [
      "sae_desc",
      "Highest SAEs \u2193"
    ],
    [
      "sae_asc",
      "Lowest SAEs \u2191"
    ],
    [
      "deaths_desc",
      "Most Deaths \u2193"
    ],
    [
      "year_desc",
      "Newest Year \u2193"
    ]
  ].map(([sId, sLabel]) => {
    const isSelected = catalogSort === sId;
    return /* @__PURE__ */ h("button", {
      type: "button",
      "data-testid": `sort-pill-${sId}`,
      "aria-pressed": String(isSelected),
      className: isSelected ? "pill-btn active" : "pill-btn",
      onClick: () => onCatalogSortChange(sId !== "default" && isSelected ? "default" : sId)
    }, sLabel);
  }))), /* @__PURE__ */ h("p", {
    className: "rationale-note",
    "data-testid": "catalog-pagination-summary"
  }, "Showing ", /* @__PURE__ */ h("strong", null, visibleCatalog.length.toLocaleString()), " of", " ", /* @__PURE__ */ h("strong", null, filteredCatalog.length.toLocaleString()), " matching audited studies (click any row to jump up to its Clinical Study Facts Box)."), /* @__PURE__ */ h("div", {
    className: "catalog-table-viewport",
    "data-testid": "catalog-table-viewport"
  }, /* @__PURE__ */ h("table", {
    className: "proof-table compact-table",
    "data-testid": "seed-catalog-table"
  }, /* @__PURE__ */ h("thead", null, /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("th", null, "Status"), /* @__PURE__ */ h("th", null, "Registry / PMID"), /* @__PURE__ */ h("th", null, "Journal & Study"), /* @__PURE__ */ h("th", null, "Primary Goal Check"), /* @__PURE__ */ h("th", null, /* @__PURE__ */ h("button", {
    type: "button",
    className: "sortable-th-btn",
    "data-testid": "sort-col-sae",
    title: "Click to sort by Federal Registry Serious Adverse Event count",
    onClick: () => {
      const nextSort = catalogSort === "sae_desc" ? "sae_asc" : catalogSort === "sae_asc" ? "default" : "sae_desc";
      onCatalogSortChange(nextSort);
    }
  }, /* @__PURE__ */ h("span", null, "Federal Safety Table"), /* @__PURE__ */ h("span", null, catalogSort === "sae_desc" ? "\u2193" : catalogSort === "sae_asc" ? "\u2191" : "\u21C5"))))), /* @__PURE__ */ h("tbody", null, visibleCatalog.map((item) => {
    const isRowActive = item.pmid === activePmid;
    return /* @__PURE__ */ h("tr", {
      className: isRowActive ? "clickable-row active-table-row" : "clickable-row",
      "data-row-pmid": item.pmid,
      "data-active-row": isRowActive ? "true" : "false",
      onClick: () => onSelectFromTable(item.pmid)
    }, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("span", {
      className: `mini-badge badge-${item.overall_badge.toLowerCase()}`
    }, item.overall_badge), isRowActive && /* @__PURE__ */ h("div", {
      style: "font-size:0.68rem;font-weight:800;color:var(--brand-accent);margin-top:0.2rem;"
    }, "Viewing \u2191")), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("code", null, item.nct_id), /* @__PURE__ */ h("br", null), /* @__PURE__ */ h("span", {
      style: "font-size:0.76rem;color:var(--muted);"
    }, "PMID:", item.pmid)), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("span", {
      style: "font-size:0.78rem;color:var(--heading-ink);font-weight:700;"
    }, item.journal, " (", item.pub_year, ")"), /* @__PURE__ */ h("br", null), /* @__PURE__ */ h("strong", null, item.condition_plain), " \u2014 ", item.title.slice(0, 76), item.title.length > 76 ? "\u2026" : ""), /* @__PURE__ */ h("td", null, isClinician ? /* @__PURE__ */ h("code", null, item.outcome_status) : humanOutcomeLabel(item.outcome_status)), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, item.registry_serious_affected.toLocaleString()), " SAEs /", " ", item.registry_deaths_affected.toLocaleString(), " deaths"));
  })))), visibleCatalog.length < filteredCatalog.length && /* @__PURE__ */ h("div", {
    style: "margin-top: 0.85rem; text-align: center;"
  }, /* @__PURE__ */ h("button", {
    type: "button",
    className: "btn-outline",
    "data-testid": "catalog-show-more-btn",
    onClick: () => onCatalogShowMore()
  }, "Show 200 More Studies (", (filteredCatalog.length - visibleCatalog.length).toLocaleString(), " remaining)"))), activeCard && (selectedFromTablePmid === activeCard.pmid || catalog.some((c) => c.pmid === activeCard.pmid)) && /* @__PURE__ */ h("button", {
    type: "button",
    className: "floating-table-return-btn",
    "data-testid": "floating-back-to-table-btn",
    onClick: onJumpBackToTableRow,
    title: "Scroll down and highlight the active study inside the Census Table"
  }, /* @__PURE__ */ h("span", null, "\u2193"), /* @__PURE__ */ h("span", null, selectedFromTablePmid === activeCard.pmid ? `Back to ${activeCard.nct_id} in Table` : `Locate ${activeCard.nct_id} in Table`)));
}

// trialglass/web/src/components/PeerReviewDropzone.tsx
function PeerReviewDropzone(props) {
  const { processing, sealingPending, statusMessage, airGap, webGpuHydration, manualNctInput, manualNctNotice, prefetchedNcts, sliced, audit, error, onManualNctInputChange, onPrefetchManualNct, onSelectRenderedNct, onDropPdfFile, onManualSealNow, onOptInWebGpuHydrate } = props;
  const handleFileChange = (ev) => {
    const input = ev.currentTarget;
    const f = input.files?.[0];
    if (f) onDropPdfFile(f);
  };
  const handleDragOver = (ev) => {
    ev.preventDefault();
  };
  const handleDrop = (ev) => {
    ev.preventDefault();
    const f = ev.dataTransfer?.files?.[0];
    if (f) onDropPdfFile(f);
  };
  return /* @__PURE__ */ h("section", {
    className: "panel",
    "data-testid": "peer-review-panel"
  }, /* @__PURE__ */ h("div", {
    className: "dropzone-box",
    "data-testid": "manuscript-dropzone",
    onDragOver: handleDragOver,
    onDrop: handleDrop
  }, /* @__PURE__ */ h("div", {
    className: "airgap-pill-strip"
  }, /* @__PURE__ */ h("span", null, airGap.sealed ? "\u{1F512} Air-Gap Sealed (connect-src 'none' Active)" : "\u{1F6E1}\uFE0F Zero-Upload Local Browser Audit")), /* @__PURE__ */ h("h3", null, "Check an Unpublished Clinical-Trial Manuscript PDF Privately"), /* @__PURE__ */ h("p", {
    style: "max-width: 66ch; margin: 0 auto; color: var(--ink-secondary); font-size: 0.94rem;"
  }, "Your manuscript never leaves this device. TrialGlass locks browser network connections before parsing your PDF, slices ", /* @__PURE__ */ h("em", null, "Abstract"), ", ", /* @__PURE__ */ h("em", null, "Methods"), ", and ", /* @__PURE__ */ h("em", null, "Safety"), " sections locally (\u2264 1,500 tokens), and compares them against archived pre-completion ", /* @__PURE__ */ h("code", null, "ClinicalTrials.gov"), " baselines."), /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("label", {
    className: "btn-primary file-label",
    htmlFor: "peer-review-pdf-input"
  }, processing ? "Auditing Locally in Browser Memory..." : "Select Confidential Manuscript PDF"), /* @__PURE__ */ h("input", {
    id: "peer-review-pdf-input",
    "data-testid": "peer-review-pdf-input",
    type: "file",
    accept: "application/pdf,.pdf",
    onChange: handleFileChange
  })), statusMessage && /* @__PURE__ */ h("p", {
    className: "status-line",
    "data-testid": "peer-review-progress"
  }, statusMessage)), error && /* @__PURE__ */ h("div", {
    className: "alert-card badge-red",
    "data-testid": "peer-review-error"
  }, /* @__PURE__ */ h("strong", null, "Local PDF Audit Error:"), " ", error), sliced && audit && /* @__PURE__ */ h("div", {
    className: "facts-box-shell",
    "data-testid": "peer-review-result"
  }, /* @__PURE__ */ h("div", {
    className: "facts-header"
  }, /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("div", {
    className: "facts-super"
  }, /* @__PURE__ */ h("span", {
    className: "facts-box-label"
  }, "Confidential Peer-Review Report"), /* @__PURE__ */ h("span", {
    className: `badge-tag badge-${audit.badge.toLowerCase()}`,
    "data-testid": "peer-review-badge"
  }, audit.badge, " \u2014 ", audit.registryMatchStatus)), /* @__PURE__ */ h("h3", null, "Manuscript Registry Check: ", /* @__PURE__ */ h("code", null, audit.nctId ?? "No NCT Detected")), /* @__PURE__ */ h("p", {
    className: "meta-line"
  }, /* @__PURE__ */ h("strong", null, "Pages Parsed:"), " ", /* @__PURE__ */ h("span", {
    "data-testid": "pdf-page-count"
  }, sliced.pageCount), " \u2022", " ", /* @__PURE__ */ h("strong", null, "Raw Tokens:"), " ", /* @__PURE__ */ h("span", {
    "data-testid": "pdf-raw-tokens"
  }, sliced.totalRawTokens), " \u2022", " ", /* @__PURE__ */ h("strong", null, "Section-Sliced Tokens:"), " ", /* @__PURE__ */ h("strong", {
    "data-testid": "pdf-sliced-tokens"
  }, sliced.slicedTokenCount), " (\u2264 1,500 cap) \u2022", " ", /* @__PURE__ */ h("strong", null, "CSP Sealed Before PDF.js:"), " ", /* @__PURE__ */ h("code", {
    "data-testid": "csp-sealed-before-pdfjs"
  }, String(sliced.cspSealedBeforePdfJs))), /* @__PURE__ */ h("p", {
    className: "meta-line"
  }, /* @__PURE__ */ h("strong", null, "k-Anonymous Bucket Fetched:"), " ", /* @__PURE__ */ h("code", {
    "data-testid": "fetched-reg-shard"
  }, audit.shardPrefixFetched ? `/reg_shard/${audit.shardPrefixFetched}.json.br` : "none"), " ", "\u2022 ", /* @__PURE__ */ h("strong", null, "Extractor:"), " ", /* @__PURE__ */ h("code", {
    "data-testid": "peer-review-extractor-mode"
  }, audit.extractorMode), " ", "\u2022 ", /* @__PURE__ */ h("strong", null, "Engine:"), " ", audit.executionBackend), manualNctNotice && /* @__PURE__ */ h("p", {
    className: "meta-line",
    "data-testid": "peer-review-manual-nct-notice"
  }, /* @__PURE__ */ h("strong", null, "NCT Selection Notice:"), " ", manualNctNotice), sliced.nctIds.length > 1 && /* @__PURE__ */ h("div", {
    className: "quick-pills",
    style: "margin-top:0.5rem;",
    "data-testid": "peer-review-rendered-nct-pills"
  }, /* @__PURE__ */ h("span", {
    style: "font-size:0.83rem;margin-right:0.35rem;"
  }, "Rendered NCTs in PDF:"), sliced.nctIds.map((id) => /* @__PURE__ */ h("button", {
    type: "button",
    className: "pill-btn",
    "data-testid": `peer-review-select-${id}`,
    onClick: () => onSelectRenderedNct(id)
  }, id))), audit.webGpuQuoteRejected && /* @__PURE__ */ h("p", {
    className: "meta-line",
    "data-testid": "webgpu-quote-gate-notice"
  }, /* @__PURE__ */ h("strong", null, "Byte-Exact Quote Gate Active:"), " Non-verbatim WebGPU quote rejected (", /* @__PURE__ */ h("code", null, audit.webGpuRejectionReason), ") \u2192 automatic deterministic CPU/WASM fallback verified."))), audit.registryMatchStatus === "AIRGAP_SEALED_SHARD_NOT_CACHED" && /* @__PURE__ */ h("div", {
    className: "facts-action-toolbar"
  }, /* @__PURE__ */ h("button", {
    type: "button",
    className: "btn-outline",
    "data-testid": "reload-airgap-prefetch-btn",
    onClick: () => globalThis.location.reload()
  }, "Reload Tab & Enter ", audit.nctId ?? "NCT ID", " in Pre-Seal Field")), /* @__PURE__ */ h("div", {
    className: "facts-body"
  }, /* @__PURE__ */ h("div", {
    className: "doctor-questions-box",
    "data-testid": "peer-review-findings"
  }, /* @__PURE__ */ h("h4", null, "Automated Peer-Reviewer Findings"), /* @__PURE__ */ h("ul", null, audit.findings.map((f) => /* @__PURE__ */ h("li", null, f)))), /* @__PURE__ */ h("div", {
    className: "proof-section"
  }, /* @__PURE__ */ h("h4", null, "Extracted Manuscript vs. Longitudinal AACT Registry 5-Element Comparison"), /* @__PURE__ */ h("div", {
    className: "table-scroll",
    style: "margin-top:0.65rem;"
  }, /* @__PURE__ */ h("table", {
    className: "proof-table",
    "data-testid": "peer-review-diff-table"
  }, /* @__PURE__ */ h("thead", null, /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("th", null, "CONSORT Element"), /* @__PURE__ */ h("th", null, "AACT Historical Baseline (", /* @__PURE__ */ h("code", null, "v_baseline"), ")"), /* @__PURE__ */ h("th", null, "Current Registry (", /* @__PURE__ */ h("code", null, "v_final"), ")"), /* @__PURE__ */ h("th", null, "Dropped Unpublished Manuscript PDF"))), /* @__PURE__ */ h("tbody", null, /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "1. Domain")), /* @__PURE__ */ h("td", null, audit.registryRecord?.v_baseline.primary_outcomes_5elements[0]?.domain ?? "N/A (Unlisted NCT)"), /* @__PURE__ */ h("td", null, audit.registryRecord?.v_final.primary_outcomes_5elements[0]?.domain ?? "N/A (Unlisted NCT)"), /* @__PURE__ */ h("td", null, audit.manuscriptPrimary5Elements.domain)), /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "2. Measurement")), /* @__PURE__ */ h("td", null, audit.registryRecord?.v_baseline.primary_outcomes_5elements[0]?.specific_measurement ?? "N/A (Unlisted NCT)"), /* @__PURE__ */ h("td", null, audit.registryRecord?.v_final.primary_outcomes_5elements[0]?.specific_measurement ?? "N/A (Unlisted NCT)"), /* @__PURE__ */ h("td", null, audit.manuscriptPrimary5Elements.specific_measurement)), /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "3. Metric")), /* @__PURE__ */ h("td", null, audit.registryRecord?.v_baseline.primary_outcomes_5elements[0]?.specific_metric ?? "\u2014"), /* @__PURE__ */ h("td", null, audit.registryRecord?.v_final.primary_outcomes_5elements[0]?.specific_metric ?? "\u2014"), /* @__PURE__ */ h("td", null, audit.manuscriptPrimary5Elements.specific_metric)), /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "4. Aggregation")), /* @__PURE__ */ h("td", null, audit.registryRecord?.v_baseline.primary_outcomes_5elements[0]?.aggregation_method ?? "\u2014"), /* @__PURE__ */ h("td", null, audit.registryRecord?.v_final.primary_outcomes_5elements[0]?.aggregation_method ?? "\u2014"), /* @__PURE__ */ h("td", null, audit.manuscriptPrimary5Elements.aggregation_method)), /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "5. Time-Point")), /* @__PURE__ */ h("td", null, audit.registryRecord?.v_baseline.primary_outcomes_5elements[0]?.time_point ?? "\u2014"), /* @__PURE__ */ h("td", null, audit.registryRecord?.v_final.primary_outcomes_5elements[0]?.time_point ?? "\u2014"), /* @__PURE__ */ h("td", null, audit.manuscriptPrimary5Elements.time_point)), /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "Byte-Exact Quote")), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("q", null, audit.registryRecord?.v_baseline.primary_outcomes_5elements[0]?.verbatim_quote ?? "\u2014")), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("q", null, audit.registryRecord?.v_final.primary_outcomes_5elements[0]?.verbatim_quote ?? "\u2014")), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("q", null, audit.manuscriptPrimary5Elements.verbatim_quote))))))), /* @__PURE__ */ h("details", {
    className: "slice-preview"
  }, /* @__PURE__ */ h("summary", null, "Inspect Deterministic Section-Sliced Token Input (", sliced.slicedTokenCount, " tokens)"), /* @__PURE__ */ h("pre", {
    "data-testid": "sliced-text-preview"
  }, sliced.combinedSliceText)), /* @__PURE__ */ h("footer", {
    className: "statutory-footer",
    "data-testid": "peer-review-statutory-notice"
  }, "Non-device educational & research software notice: Not intended for medical diagnosis or treatment, and not a medical device under 21 U.S.C. Section 321(h) or 21st Century Cures Act Section 3060(a) (21 U.S.C. Section 360j(o)). Displays neutral, verbatim side-by-side comparisons of archived public federal clinical-trial records against manuscript text."))), /* @__PURE__ */ h("div", {
    className: "hero-box",
    "data-testid": "webgpu-optin-box",
    style: "padding: 1.05rem 1.3rem;"
  }, /* @__PURE__ */ h("div", {
    className: "airgap-banner",
    "data-testid": "airgap-status-banner",
    style: "margin-top:0; margin-bottom: 0.85rem;"
  }, /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("strong", {
    style: "font-size:0.88rem;"
  }, airGap.sealed ? "Phase-2 W3C CSP Air-Gap Sealed (connect-src 'none' & worker-src 'none' Active)" : "Phase-1 Two-Phase CSP Ready (Same-Origin PDF.js Worker + 12-Bit Prefix Bucket Only)"), /* @__PURE__ */ h("p", null, "Before ", /* @__PURE__ */ h("code", null, "PDF.js"), " parses pages under its dedicated Worker ", /* @__PURE__ */ h("code", null, "connect-src 'none'"), " policy, TrialGlass prefetches only the 3-hex ", /* @__PURE__ */ h("code", null, "/reg_shard/{3_hex}.json.br"), " bucket and seals browser egress.")), !airGap.sealed && /* @__PURE__ */ h("button", {
    type: "button",
    className: "btn-outline",
    "data-testid": "manual-seal-airgap-btn",
    disabled: Boolean(sealingPending),
    onClick: onManualSealNow
  }, sealingPending ? "Sealing..." : "Seal connect-src 'none' Now")), /* @__PURE__ */ h("div", {
    style: "display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:0.75rem;"
  }, /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("strong", {
    style: "font-size:0.86rem;color:var(--heading-ink);"
  }, "Advanced Pre-Seal Prefetch & Optional Local WebGPU Extractor (", /* @__PURE__ */ h("code", null, webGpuHydration.modelId), " \u2022", " ", webGpuHydration.estimatedVramMb, " MB < 1.8 GB)"), /* @__PURE__ */ h("p", {
    className: "rationale-note",
    style: "margin:0.2rem 0 0;",
    "data-testid": "webgpu-hydration-status"
  }, "Engine Status: ", /* @__PURE__ */ h("code", null, webGpuHydration.status), webGpuHydration.hydratedBeforeCspSeal && webGpuHydration.status === "READY_HYDRATED" ? " \u2014 Local WebGPU hydrated prior to CSP seal (100% gated by byte-exact quote verifier)." : webGpuHydration.fallbackReason ? ` \u2014 ${webGpuHydration.fallbackReason}` : " \u2014 Default: deterministic local TypeScript Zarin-5-element extractor (0 external weights downloaded).")), !airGap.sealed && webGpuHydration.status !== "READY_HYDRATED" && /* @__PURE__ */ h("button", {
    type: "button",
    className: "btn-subtle",
    "data-testid": "webgpu-optin-btn",
    disabled: processing || webGpuHydration.status === "HYDRATING_PHASE1",
    onClick: onOptInWebGpuHydrate
  }, webGpuHydration.status === "HYDRATING_PHASE1" ? "Hydrating Local WebGPU..." : "Opt-In: Pre-Hydrate Local WebGPU")), !airGap.sealed && /* @__PURE__ */ h("form", {
    className: "search-bar",
    style: "margin: 0.65rem 0 0;",
    onSubmit: (ev) => {
      ev.preventDefault();
      onPrefetchManualNct();
    }
  }, /* @__PURE__ */ h("input", {
    type: "text",
    "data-testid": "peer-review-preseal-nct-input",
    value: manualNctInput,
    placeholder: "Optional Pre-Seal NCT ID (e.g., NCT04280705 \u2014 useful for Chrome/Edge CID-font PDFs before manual seal)",
    "aria-label": "Optional Pre-Seal NCT ID to prefetch 3-hex registry bucket prior to connect-src none",
    onInput: (ev) => onManualNctInputChange(ev.currentTarget.value),
    style: "padding: 0.55rem 0.85rem; font-size: 0.88rem;"
  }), /* @__PURE__ */ h("button", {
    type: "submit",
    className: "btn-outline",
    "data-testid": "peer-review-preseal-prefetch-btn",
    disabled: processing,
    style: "padding: 0.55rem 0.95rem; font-size: 0.84rem;"
  }, "Prefetch 3-Hex Bucket")), prefetchedNcts.length > 0 && /* @__PURE__ */ h("p", {
    className: "rationale-note",
    style: "margin:0.4rem 0 0;",
    "data-testid": "peer-review-prefetched-ncts"
  }, "Pre-cached 3-hex buckets in volatile RAM: ", /* @__PURE__ */ h("code", null, prefetchedNcts.join(", ")))));
}

// trialglass/web/src/main.tsx
var DEFAULT_SHOWCASE_QUERY = "PMID:37952131";
var state = {
  activeTab: "patient",
  audienceMode: "patient",
  theme: "light",
  showcaseCategory: "household_safety",
  selectedFacets: [],
  selectedBadges: [],
  catalogSort: "default",
  selectedFromTablePmid: null,
  factsFlashActive: false,
  resetTableScrollOnNextRender: false,
  actionFeedback: null,
  query: DEFAULT_SHOWCASE_QUERY,
  loading: false,
  searchError: null,
  activeCard: null,
  lastShardPrefix: null,
  lastNormalizedKey: null,
  catalog: [],
  catalogFilter: "",
  catalogVisibleLimit: 100,
  prProcessing: false,
  prSealingPending: false,
  prStatus: "",
  prError: null,
  prManualNctNotice: null,
  prManualNctInput: "",
  prPrefetchedByNct: {},
  prSliced: null,
  prAudit: null,
  webGpuHydration: getWebGpuHydrationState()
};
function syncAudienceModeInHash(nextMode) {
  state.audienceMode = nextMode;
  try {
    if (globalThis.history?.replaceState) {
      const hashRaw = (globalThis.location.hash || "").replace(/^#\/?/, "");
      const params = new URLSearchParams(hashRaw);
      if (params.has("q") || params.has("tab") || nextMode === "clinician") {
        params.set("mode", nextMode);
        const serialized = params.toString();
        globalThis.history.replaceState(null, "", `${globalThis.location.pathname}${globalThis.location.search}${serialized ? `#${serialized}` : ""}`);
      }
    }
  } catch {
  }
  renderApp();
}
function handleExportAuditJson(card) {
  try {
    const blob = new Blob([
      JSON.stringify(card, null, 2)
    ], {
      type: "application/json;charset=utf-8"
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `TrialGlass_${card.nct_id}_PMID_${card.pmid}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1e3);
    state.actionFeedback = `Exported ${card.nct_id} JSON`;
    renderApp();
  } catch {
    state.actionFeedback = "Export unavailable in current browser context";
    renderApp();
  }
}
async function handleCopyCitation(card) {
  const summary = `TrialGlass Public-Record Comparison: ${card.title} (${card.journal} ${card.pub_year}; PMID:${card.pmid}; ${card.nct_id}). Outcome status: ${card.outcome_audit.status}. Federal safety table: ${card.sae_audit.registry.total_serious_affected} participants with SAEs / ${card.sae_audit.registry.num_at_risk} at risk (${card.sae_audit.registry.total_deaths_affected} deaths). https://trialglass.org/#q=PMID:${card.pmid}&mode=clinician`;
  try {
    await navigator.clipboard.writeText(summary);
    state.actionFeedback = "Copied citation & summary to clipboard";
  } catch {
    state.actionFeedback = `Share link: https://trialglass.org/#q=PMID:${card.pmid}&mode=clinician`;
  }
  renderApp();
}
function applyDocumentTheme(nextTheme) {
  state.theme = nextTheme;
  if (typeof document !== "undefined" && document.documentElement) {
    document.documentElement.setAttribute("data-theme", nextTheme);
  }
}
function measureStickyHeaderOffsetPx() {
  if (typeof document === "undefined") return 20;
  const navEl = document.querySelector(".top-nav");
  if (!navEl) return 20;
  const computed = globalThis.getComputedStyle?.(navEl);
  if (computed && computed.position !== "sticky" && computed.position !== "fixed") {
    return 16;
  }
  const h2 = Math.ceil(navEl.getBoundingClientRect().height);
  const offset = h2 > 0 ? h2 + 16 : 96;
  document.documentElement?.style.setProperty("--sticky-nav-offset", `${offset}px`);
  return offset;
}
async function handleSelectStudyFromTable(pmid) {
  state.selectedFromTablePmid = pmid;
  await runPatientSearch(`PMID:${pmid}`);
  state.factsFlashActive = true;
  renderApp();
  const scrollFactsIntoClearView = () => {
    const factsEl = document.querySelector('[data-testid="patient-audit-card"]');
    if (!factsEl) return;
    const offsetPx = measureStickyHeaderOffsetPx();
    const rect = factsEl.getBoundingClientRect();
    const targetY = Math.max(0, globalThis.scrollY + rect.top - offsetPx);
    globalThis.scrollTo({
      top: targetY,
      behavior: "smooth"
    });
  };
  if (typeof globalThis.requestAnimationFrame === "function") {
    globalThis.requestAnimationFrame(() => scrollFactsIntoClearView());
  } else {
    scrollFactsIntoClearView();
  }
  setTimeout(() => {
    if (state.factsFlashActive) {
      state.factsFlashActive = false;
      renderApp();
    }
  }, 1150);
}
function handleJumpBackToTableRow() {
  const activePmid = state.activeCard?.pmid;
  if (!activePmid) return;
  let rowEl = document.querySelector(`[data-row-pmid="${activePmid}"]`);
  if (!rowEl) {
    const idxInAll = state.catalog.findIndex((c) => c.pmid === activePmid);
    if (idxInAll >= 0) {
      state.selectedBadges = [];
      state.selectedFacets = [];
      state.catalogFilter = "";
      state.catalogSort = "default";
      if (idxInAll >= state.catalogVisibleLimit) {
        state.catalogVisibleLimit = idxInAll + 50;
      }
      renderApp();
      rowEl = document.querySelector(`[data-row-pmid="${activePmid}"]`);
    }
  }
  const sectionEl = document.getElementById("census-explorer-section");
  if (sectionEl) {
    const offsetPx = measureStickyHeaderOffsetPx();
    const sRect = sectionEl.getBoundingClientRect();
    const targetPageY = Math.max(0, globalThis.scrollY + sRect.top - offsetPx);
    globalThis.scrollTo({
      top: targetPageY,
      behavior: "smooth"
    });
  }
  const viewportEl = document.querySelector(".catalog-table-viewport");
  if (viewportEl && rowEl) {
    const targetScrollTop = Math.max(0, rowEl.offsetTop - viewportEl.clientHeight / 2 + rowEl.offsetHeight / 2);
    viewportEl.scrollTo({
      top: targetScrollTop,
      behavior: "smooth"
    });
  }
}
function renderApp() {
  const root = document.getElementById("app");
  if (!root) return;
  const prevViewport = root.querySelector(".catalog-table-viewport");
  const savedTableScrollTop = state.resetTableScrollOnNextRender ? 0 : prevViewport ? prevViewport.scrollTop : null;
  state.resetTableScrollOnNextRender = false;
  applyDocumentTheme(state.theme);
  const airGap = getAirGapAuditState();
  const isClinician = state.audienceMode === "clinician";
  const view = /* @__PURE__ */ h("div", {
    className: "app-shell",
    "data-audience-mode": state.audienceMode
  }, /* @__PURE__ */ h("header", {
    className: "top-nav"
  }, /* @__PURE__ */ h("div", {
    className: "top-nav-inner"
  }, /* @__PURE__ */ h("div", {
    className: "brand"
  }, /* @__PURE__ */ h("span", {
    className: "brand-mark"
  }, "TG"), /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("h1", null, "TrialGlass\u2122"), /* @__PURE__ */ h("p", null, isClinician ? "Longitudinal ClinicalTrials.gov / AACT Outcome & Deterministic SAE Observatory" : "Plain-Language Clinical Study Facts & Official U.S. Federal Safety Records"))), /* @__PURE__ */ h("div", {
    className: "header-controls"
  }, /* @__PURE__ */ h("div", {
    className: "audience-switch",
    role: "group",
    "aria-label": "Select reading audience mode",
    "data-testid": "audience-mode-switch"
  }, /* @__PURE__ */ h("span", {
    className: "audience-label"
  }, "View:"), /* @__PURE__ */ h("button", {
    type: "button",
    "data-testid": "mode-btn-patient",
    "aria-pressed": String(state.audienceMode === "patient"),
    className: state.audienceMode === "patient" ? "mode-btn active" : "mode-btn",
    onClick: () => syncAudienceModeInHash("patient")
  }, "Patient & Public"), /* @__PURE__ */ h("button", {
    type: "button",
    "data-testid": "mode-btn-clinician",
    "aria-pressed": String(state.audienceMode === "clinician"),
    className: state.audienceMode === "clinician" ? "mode-btn active" : "mode-btn",
    onClick: () => syncAudienceModeInHash("clinician")
  }, "Clinician & Researcher")), /* @__PURE__ */ h("button", {
    type: "button",
    "data-testid": "theme-toggle-btn",
    "aria-pressed": String(state.theme === "dark"),
    "aria-label": state.theme === "dark" ? "Switch to light mode" : "Switch to dark mode",
    className: "theme-toggle-btn",
    onClick: () => {
      applyDocumentTheme(state.theme === "dark" ? "light" : "dark");
      renderApp();
    }
  }, state.theme === "dark" ? "\u2600\uFE0F Light" : "\u{1F319} Dark"), /* @__PURE__ */ h("nav", {
    className: "tab-switcher",
    role: "tablist"
  }, /* @__PURE__ */ h("button", {
    type: "button",
    role: "tab",
    "data-testid": "tab-patient-view",
    "aria-selected": String(state.activeTab === "patient"),
    className: state.activeTab === "patient" ? "tab-btn active" : "tab-btn",
    onClick: () => {
      state.activeTab = "patient";
      renderApp();
    }
  }, "Published Studies"), /* @__PURE__ */ h("button", {
    type: "button",
    role: "tab",
    "data-testid": "tab-peer-review",
    "aria-selected": String(state.activeTab === "peer_review"),
    className: state.activeTab === "peer_review" ? "tab-btn active" : "tab-btn",
    onClick: () => {
      state.activeTab = "peer_review";
      void hydratePdfJsRuntime();
      renderApp();
    }
  }, "Peer-Review PDF Check"))))), /* @__PURE__ */ h("main", {
    className: "main-container"
  }, state.activeTab === "patient" ? /* @__PURE__ */ h(PatientView, {
    audienceMode: state.audienceMode,
    showcaseCategory: state.showcaseCategory,
    selectedFacets: state.selectedFacets,
    selectedBadges: state.selectedBadges,
    catalogSort: state.catalogSort,
    selectedFromTablePmid: state.selectedFromTablePmid,
    factsFlashActive: state.factsFlashActive,
    actionFeedback: state.actionFeedback,
    query: state.query,
    loading: state.loading,
    error: state.searchError,
    activeCard: state.activeCard,
    lastShardPrefix: state.lastShardPrefix,
    lastNormalizedKey: state.lastNormalizedKey,
    catalog: state.catalog,
    catalogFilter: state.catalogFilter,
    catalogVisibleLimit: state.catalogVisibleLimit,
    onAudienceModeChange: (m) => syncAudienceModeInHash(m),
    onShowcaseCategoryChange: (cat) => {
      state.showcaseCategory = cat;
      renderApp();
    },
    onToggleCatalogFacet: (facet) => {
      if (facet === "all") {
        state.selectedFacets = [];
      } else if (state.selectedFacets.includes(facet)) {
        state.selectedFacets = state.selectedFacets.filter((f) => f !== facet);
      } else {
        state.selectedFacets = [
          ...state.selectedFacets,
          facet
        ];
      }
      state.catalogVisibleLimit = 100;
      state.resetTableScrollOnNextRender = true;
      renderApp();
    },
    onToggleCatalogBadge: (badge) => {
      if (badge === "ALL") {
        state.selectedBadges = [];
      } else if (state.selectedBadges.includes(badge)) {
        state.selectedBadges = state.selectedBadges.filter((b) => b !== badge);
      } else {
        state.selectedBadges = [
          ...state.selectedBadges,
          badge
        ];
      }
      state.catalogVisibleLimit = 100;
      state.resetTableScrollOnNextRender = true;
      renderApp();
    },
    onCatalogSortChange: (sortKey) => {
      state.catalogSort = sortKey;
      state.catalogVisibleLimit = 100;
      state.resetTableScrollOnNextRender = true;
      renderApp();
    },
    onResetAllCatalogFilters: () => {
      state.selectedBadges = [];
      state.selectedFacets = [];
      state.catalogSort = "default";
      state.catalogFilter = "";
      state.catalogVisibleLimit = 100;
      state.resetTableScrollOnNextRender = true;
      renderApp();
    },
    onSelectFromTable: (pmid) => void handleSelectStudyFromTable(pmid),
    onJumpBackToTableRow: () => handleJumpBackToTableRow(),
    onExportJson: (card) => handleExportAuditJson(card),
    onCopyCitation: (card) => void handleCopyCitation(card),
    onSearch: (q) => void runPatientSearch(q),
    onCatalogFilterChange: (val) => {
      state.catalogFilter = val;
      state.catalogVisibleLimit = 100;
      state.resetTableScrollOnNextRender = true;
      renderApp();
    },
    onCatalogShowMore: () => {
      state.catalogVisibleLimit += 200;
      renderApp();
    }
  }) : /* @__PURE__ */ h(PeerReviewDropzone, {
    audienceMode: state.audienceMode,
    processing: state.prProcessing,
    sealingPending: state.prSealingPending,
    statusMessage: state.prStatus,
    airGap,
    webGpuHydration: state.webGpuHydration,
    manualNctInput: state.prManualNctInput,
    manualNctNotice: state.prManualNctNotice,
    prefetchedNcts: Object.keys(state.prPrefetchedByNct),
    sliced: state.prSliced,
    audit: state.prAudit,
    error: state.prError,
    onManualNctInputChange: (val) => {
      state.prManualNctInput = val;
    },
    onPrefetchManualNct: () => void handlePrefetchManualNct(),
    onSelectRenderedNct: (nctId) => void handleSelectRenderedNct(nctId),
    onDropPdfFile: (file) => void handlePeerReviewPdf(file),
    onManualSealNow: () => {
      if (isPdfJsRuntimeHydrated()) {
        sealCspAirGap();
        renderApp();
      } else {
        state.prSealingPending = true;
        renderApp();
        void hydratePdfJsRuntime().catch((err) => {
          state.prError = err instanceof Error ? err.message : String(err);
        }).finally(() => {
          state.prSealingPending = false;
          sealCspAirGap();
          renderApp();
        });
      }
    },
    onOptInWebGpuHydrate: () => void handleOptInWebGpuHydrate()
  })), /* @__PURE__ */ h("footer", {
    className: "statutory-footer",
    "data-testid": "creator-license-footer",
    style: "max-width: 1220px; margin: 1.5rem auto 2.25rem; padding: 0.9rem 1.35rem; text-align: center;"
  }, /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("strong", null, "TrialGlass\u2122"), " \u2014 Created & Authored by ", /* @__PURE__ */ h("strong", null, "Jordan R.D. Yettick"), " \u2022", " ", "Software: ", /* @__PURE__ */ h("code", null, "AGPL-3.0-only"), " (Commercial Dual-License Reserved) \u2022", " ", "Dataset: ", /* @__PURE__ */ h("code", null, "CC-BY-NC-4.0"), " \u2022", " ", /* @__PURE__ */ h("a", {
    href: "/downloads/trialglass-mv3-v2.0.0.zip",
    style: "color: inherit;"
  }, "Browser Extension (.zip)"), " \u2022", " ", /* @__PURE__ */ h("a", {
    href: "/privacy",
    style: "color: inherit;"
  }, "Privacy Policy"), " \u2022", " ", /* @__PURE__ */ h("a", {
    href: "https://github.com/yetti-bear/trialglass",
    target: "_blank",
    rel: "noopener noreferrer",
    style: "color: inherit;"
  }, "GitHub")), /* @__PURE__ */ h("div", {
    style: "margin-top: 0.35rem; font-size: 0.75rem; color: var(--muted);"
  }, "Third-party medication names are the property of their respective owners and are referenced solely for nominative identification of public clinical-trial records; TrialGlass\u2122 is independent and unaffiliated with any pharmaceutical sponsor.")));
  mount(root, view);
  measureStickyHeaderOffsetPx();
  if (savedTableScrollTop !== null && savedTableScrollTop > 0) {
    const nextViewport = root.querySelector(".catalog-table-viewport");
    if (nextViewport) {
      nextViewport.scrollTop = savedTableScrollTop;
    }
  }
}
async function runPatientSearch(rawQuery) {
  state.query = rawQuery;
  state.loading = true;
  state.searchError = null;
  state.actionFeedback = null;
  renderApp();
  try {
    const res = await lookupPubCard(rawQuery);
    state.lastNormalizedKey = res.normalizedKey;
    state.lastShardPrefix = res.shardPrefix;
    if (res.card) {
      state.activeCard = res.card;
    } else {
      const lowQ = rawQuery.trim().toLowerCase();
      const fuzzy = state.catalog.find((it) => it.condition_plain.toLowerCase().includes(lowQ) || it.title.toLowerCase().includes(lowQ) || it.drug_aliases.some((a) => a.toLowerCase().includes(lowQ)));
      if (fuzzy) {
        const res2 = await lookupPubCard(`PMID:${fuzzy.pmid}`);
        state.lastNormalizedKey = res2.normalizedKey;
        state.lastShardPrefix = res2.shardPrefix;
        state.activeCard = res2.card;
      } else {
        state.activeCard = null;
        state.searchError = state.audienceMode === "clinician" ? `No trial card matched "${rawQuery}" in shard /pub_shard/${res.shardPrefix}.json.br.` : `No completed trial in the 2017\u20132026 U.S. Federal Census matched "${rawQuery}". Try a drug name (e.g., Semaglutide, Tirzepatide, Opdivo), NCT ID, or PubMed PMID.`;
      }
    }
  } catch (err) {
    state.searchError = err instanceof Error ? err.message : String(err);
  } finally {
    state.loading = false;
    renderApp();
  }
}
async function handleOptInWebGpuHydrate() {
  state.prError = null;
  state.webGpuHydration = {
    ...getWebGpuHydrationState(),
    optedIn: true,
    status: "HYDRATING_PHASE1"
  };
  renderApp();
  try {
    state.webGpuHydration = await hydrateOptInWebGpuExtractor();
  } catch (err) {
    state.prError = err instanceof Error ? err.message : String(err);
    state.webGpuHydration = getWebGpuHydrationState();
  } finally {
    renderApp();
  }
}
function parseExplicitNct(raw) {
  const m = (raw || "").trim().match(/\b(NCT\d{8})\b/i);
  return m ? m[1].toUpperCase() : null;
}
async function handlePrefetchManualNct() {
  state.prError = null;
  const nct = parseExplicitNct(state.prManualNctInput);
  if (!nct) {
    state.prError = "Enter a valid 11-character ClinicalTrials.gov ID (e.g., NCT04280705) before prefetching.";
    renderApp();
    return;
  }
  if (isCspAirGapSealed()) {
    state.prError = "Phase-2 connect-src 'none' is already sealed; reload tab to prefetch a new 3-hex bucket.";
    renderApp();
    return;
  }
  try {
    const lookup = await lookupRegHistory(nct);
    state.prPrefetchedByNct[nct] = {
      shardPrefix: lookup.shardPrefix,
      record: lookup.record
    };
    state.prStatus = `Prefetched 12-bit prefix bucket /reg_shard/${lookup.shardPrefix}.json.br for ${nct} in volatile RAM.`;
  } catch (err) {
    state.prError = err instanceof Error ? err.message : String(err);
  } finally {
    renderApp();
  }
}
async function handleSelectRenderedNct(nctId) {
  if (!state.prSliced) return;
  state.prManualNctNotice = null;
  let shardPrefix = null;
  let regRecord = null;
  let airGapBlockedShardFetch = false;
  const pre = state.prPrefetchedByNct[nctId];
  if (pre) {
    shardPrefix = pre.shardPrefix;
    regRecord = pre.record;
  } else {
    try {
      const cached = await lookupRegHistory(nctId);
      shardPrefix = cached.shardPrefix;
      regRecord = cached.record;
    } catch {
      airGapBlockedShardFetch = true;
    }
  }
  state.prAudit = await auditSlicedManuscriptLocally(state.prSliced, nctId, shardPrefix, regRecord, airGapBlockedShardFetch);
  renderApp();
}
async function handlePeerReviewPdf(file) {
  state.prProcessing = true;
  state.prError = null;
  state.prManualNctNotice = null;
  state.prSliced = null;
  state.prAudit = null;
  state.prStatus = "Step 1/4: Hydrating local PDF.js Web Worker from same-origin...";
  renderApp();
  try {
    await hydratePdfJsRuntime();
    if (state.prSealingPending) {
      state.prSealingPending = false;
      sealCspAirGap();
    }
    const buf = await file.arrayBuffer();
    const pdfBytes = new Uint8Array(buf);
    state.prStatus = "Step 2/4: Scanning local ArrayBuffer for candidate NCT IDs & prefetching 12-bit /reg_shard/{3_hex}...";
    renderApp();
    const manualNct = parseExplicitNct(state.prManualNctInput);
    const peekedNcts = await peekNctIdsBeforePdfJs(pdfBytes);
    const candidatesToPrefetch = Array.from(new Set([
      manualNct,
      ...peekedNcts.slice(0, 4)
    ].filter((x) => Boolean(x))));
    for (const candNct of candidatesToPrefetch) {
      if (state.prPrefetchedByNct[candNct]) continue;
      if (!isCspAirGapSealed()) {
        const lookup = await lookupRegHistory(candNct);
        state.prPrefetchedByNct[candNct] = {
          shardPrefix: lookup.shardPrefix,
          record: lookup.record
        };
      } else {
        try {
          const lookup = await lookupRegHistory(candNct);
          state.prPrefetchedByNct[candNct] = {
            shardPrefix: lookup.shardPrefix,
            record: lookup.record
          };
        } catch {
        }
      }
    }
    state.prStatus = "Step 3/4: Injecting dynamic <meta Content-Security-Policy connect-src 'none'; worker-src 'none'> air-gap lock...";
    sealCspAirGap();
    renderApp();
    state.prStatus = "Step 4/4: Running air-gapped PDF.js section-slicer (<=1,500 tokens) & local CONSORT 5-element diff...";
    renderApp();
    const sliced = await sliceManuscriptPdf(pdfBytes, 1500);
    let resolvedNct = null;
    if (manualNct && (sliced.nctIds.length === 0 || sliced.nctIds.includes(manualNct))) {
      resolvedNct = manualNct;
    } else if (sliced.nctIds.length > 0) {
      resolvedNct = sliced.nctIds[0];
      if (manualNct && !sliced.nctIds.includes(manualNct)) {
        state.prManualNctNotice = `Entered pre-seal ID ${manualNct} was not found in rendered PDF text; auditing rendered ${resolvedNct} instead.`;
      }
    }
    let shardPrefix = null;
    let regRecord = null;
    let airGapBlockedShardFetch = false;
    if (resolvedNct) {
      const pre = state.prPrefetchedByNct[resolvedNct];
      if (pre) {
        shardPrefix = pre.shardPrefix;
        regRecord = pre.record;
      } else {
        try {
          const cachedLookup = await lookupRegHistory(resolvedNct);
          shardPrefix = cachedLookup.shardPrefix;
          regRecord = cachedLookup.record;
        } catch {
          airGapBlockedShardFetch = true;
        }
      }
    }
    const audit = await auditSlicedManuscriptLocally(sliced, resolvedNct, shardPrefix, regRecord, airGapBlockedShardFetch);
    state.prSliced = sliced;
    state.prAudit = audit;
    state.webGpuHydration = getWebGpuHydrationState();
    state.prStatus = "Complete \u2014 0 manuscript PDF bytes uploaded; registry lookup used 12-bit prefix bucket.";
  } catch (err) {
    state.prError = err instanceof Error ? err.message : String(err);
    state.prStatus = "";
  } finally {
    state.prProcessing = false;
    renderApp();
  }
}
async function bootstrap() {
  globalThis.__TrialGlassWebGpuApi = {
    MAX_WEBGPU_VRAM_MB,
    getWebGpuHydrationState,
    hydrateOptInWebGpuExtractor: async (...args) => {
      const next = await hydrateOptInWebGpuExtractor(...args);
      state.webGpuHydration = next;
      renderApp();
      return next;
    },
    verifyByteExactManuscriptQuote,
    resetWebGpuHydrationStateForTests: () => {
      resetWebGpuHydrationStateForTests();
      state.webGpuHydration = getWebGpuHydrationState();
      renderApp();
    }
  };
  if ("serviceWorker" in navigator) {
    try {
      await navigator.serviceWorker.register("/sw.js", {
        scope: "/"
      });
    } catch {
    }
  }
  const hashRaw = (globalThis.location.hash || "").replace(/^#\/?/, "");
  const hashParams = new URLSearchParams(hashRaw);
  const searchParams = new URLSearchParams(globalThis.location.search);
  const requestedTab = hashParams.get("tab") ?? searchParams.get("tab");
  const requestedQuery = hashParams.get("q");
  const requestedMode = hashParams.get("mode");
  if (requestedMode === "clinician" || requestedMode === "patient") {
    state.audienceMode = requestedMode;
  }
  const requestedTheme = hashParams.get("theme");
  if (requestedTheme === "dark" || requestedTheme === "light") {
    applyDocumentTheme(requestedTheme);
  }
  if (searchParams.has("q") && globalThis.history?.replaceState) {
    searchParams.delete("q");
    const qs = searchParams.toString();
    globalThis.history.replaceState(null, "", `${globalThis.location.pathname}${qs ? `?${qs}` : ""}${globalThis.location.hash}`);
  }
  globalThis.addEventListener?.("hashchange", () => {
    const nextHash = new URLSearchParams((globalThis.location.hash || "").replace(/^#\/?/, ""));
    const nextMode = nextHash.get("mode");
    if ((nextMode === "clinician" || nextMode === "patient") && nextMode !== state.audienceMode) {
      state.audienceMode = nextMode;
      renderApp();
    }
    const hq = nextHash.get("q");
    if (hq && hq !== state.query) {
      state.activeTab = "patient";
      void runPatientSearch(hq);
    }
  });
  globalThis.addEventListener?.("resize", () => {
    measureStickyHeaderOffsetPx();
  });
  if (requestedTab === "peer-review" || requestedTab === "peer_review") {
    state.activeTab = "peer_review";
    await hydratePdfJsRuntime();
    renderApp();
    return;
  }
  renderApp();
  state.catalog = await fetchCatalogSummary();
  await runPatientSearch(requestedQuery ?? state.query);
}
void bootstrap();
