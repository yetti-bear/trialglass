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
function h(tag, props, ...children) {
  if (typeof tag === "function") {
    return tag({
      ...props ?? {},
      children
    });
  }
  const el = document.createElement(tag);
  if (props) {
    for (const [k, v] of Object.entries(props)) {
      if (v === null || v === void 0 || v === false) continue;
      if (k === "className" || k === "class") {
        el.className = String(v);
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
  writeHeading("3. Three Calm Questions for Today's Appointment");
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

// trialglass/web/src/components/PatientView.tsx
function badgeLabel(badge) {
  if (badge === "RED") return "DISCREPANCY FLAGGED";
  if (badge === "YELLOW") return "CONTEXT / PARTIAL DIFFERENCE";
  return "ALIGNED WITH REGISTRY";
}
function PatientView(props) {
  const { query, loading, error, activeCard, lastShardPrefix, lastNormalizedKey, catalog, catalogFilter, catalogVisibleLimit, onSearch, onCatalogFilterChange, onCatalogShowMore } = props;
  const trimmedFilter = catalogFilter.trim().toLowerCase();
  const filteredCatalog = trimmedFilter ? catalog.filter((it) => it.nct_id.toLowerCase().includes(trimmedFilter) || it.pmid.includes(trimmedFilter) || it.condition_plain.toLowerCase().includes(trimmedFilter) || it.title.toLowerCase().includes(trimmedFilter) || it.overall_badge.toLowerCase() === trimmedFilter || it.drug_aliases.some((a) => a.toLowerCase().includes(trimmedFilter))) : catalog;
  const visibleCatalog = filteredCatalog.slice(0, catalogVisibleLimit);
  const distinctRctCount = new Set(catalog.map((it) => it.nct_id)).size || catalog.length;
  const quickExamples = [
    {
      label: "Pediatric HIV Efavirenz (NCT01146873 \u2014 Endpoint Discrepancy)",
      q: "PMID:26529159"
    },
    {
      label: "ACTT-1 Remdesivir (NCT04280705 \u2014 Pre-Unblinding SAP)",
      q: "remdesivir"
    },
    {
      label: "Opdivo / Nivolumab (CheckMate 057)",
      q: "Opdivo"
    },
    {
      label: "SPRINT Blood Pressure (Multi-Paper NCT01206062)",
      q: "PMID:26551272"
    },
    {
      label: "SPRINT Brain MRI Sub-Study (T3 Scope)",
      q: "PMID:42614618"
    },
    {
      label: "GAS Infant Anesthesia (NCT00756600)",
      q: "PMID:26507180"
    }
  ];
  const handleSubmit = (ev) => {
    ev.preventDefault();
    const form = ev.currentTarget;
    const input = form.querySelector("input[name='trial_query']");
    if (input && input.value.trim()) {
      onSearch(input.value.trim());
    }
  };
  return /* @__PURE__ */ h("section", {
    className: "panel",
    "data-testid": "patient-view-panel"
  }, /* @__PURE__ */ h("div", {
    className: "hero-box"
  }, /* @__PURE__ */ h("h2", null, "Plain-Language Study & Federal Safety Check"), /* @__PURE__ */ h("p", {
    className: "subtitle"
  }, "Paste a ", /* @__PURE__ */ h("strong", null, "Drug Name"), " (e.g., ", /* @__PURE__ */ h("em", null, "Opdivo"), ", ", /* @__PURE__ */ h("em", null, "remdesivir"), ", ", /* @__PURE__ */ h("em", null, "Vraylar"), "),", " ", /* @__PURE__ */ h("strong", null, "PubMed PMID / link"), ", ", /* @__PURE__ */ h("strong", null, "DOI"), ", or ", /* @__PURE__ */ h("strong", null, "NCT ID"), ". Queries fetch a", " ", /* @__PURE__ */ h("code", null, "k"), "-anonymous 3-hex-prefix static shard so no server sees which condition you looked up."), /* @__PURE__ */ h("form", {
    className: "search-bar",
    onSubmit: handleSubmit
  }, /* @__PURE__ */ h("input", {
    type: "text",
    name: "trial_query",
    "data-testid": "patient-search-input",
    value: query,
    placeholder: "Try: Opdivo, remdesivir, PMID:26529159, NCT04280705, or paste a PubMed URL...",
    "aria-label": "Search clinical trial by drug name, PMID, DOI, or NCT ID"
  }), /* @__PURE__ */ h("button", {
    type: "submit",
    className: "btn-primary",
    "data-testid": "patient-search-btn",
    disabled: loading
  }, loading ? "Checking Shard..." : "Check Study")), /* @__PURE__ */ h("div", {
    className: "quick-pills",
    "aria-label": "Verified real clinical trial examples"
  }, quickExamples.map((ex) => /* @__PURE__ */ h("button", {
    type: "button",
    className: "pill-btn",
    "data-testid": `quick-pill-${ex.q}`,
    onClick: () => onSearch(ex.q)
  }, ex.label)))), lastShardPrefix && /* @__PURE__ */ h("div", {
    className: "privacy-receipt",
    "data-testid": "kanon-receipt"
  }, /* @__PURE__ */ h("span", null, /* @__PURE__ */ h("strong", null, "k-Anonymous Shard Receipt:"), " Key ", /* @__PURE__ */ h("code", null, lastNormalizedKey), " hashed locally to prefix", " ", /* @__PURE__ */ h("code", null, "/pub_shard/", lastShardPrefix, ".json.br"), " (0 single-study query parameters transmitted).")), error && /* @__PURE__ */ h("div", {
    className: "alert-card badge-yellow",
    "data-testid": "search-error"
  }, /* @__PURE__ */ h("strong", null, "Not in current seed shard:"), " ", error), activeCard && /* @__PURE__ */ h("div", {
    className: "audit-result",
    "data-testid": "patient-audit-card"
  }, /* @__PURE__ */ h("div", {
    className: `overall-banner badge-${activeCard.overall_badge.toLowerCase()}`
  }, /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("span", {
    className: "badge-tag",
    "data-testid": "overall-traffic-badge"
  }, activeCard.overall_badge, " \u2014 ", badgeLabel(activeCard.overall_badge)), /* @__PURE__ */ h("h3", {
    "data-testid": "card-study-title"
  }, activeCard.title), /* @__PURE__ */ h("p", {
    className: "meta-line"
  }, /* @__PURE__ */ h("strong", null, "Federal Registry:"), " ", /* @__PURE__ */ h("code", null, activeCard.nct_id), " \u2022", " ", /* @__PURE__ */ h("strong", null, "PubMed:"), " ", /* @__PURE__ */ h("code", null, "PMID:", activeCard.pmid), " ", "(", activeCard.pmcid ? activeCard.pmcid : "PubMed XML", ") \u2022", " ", /* @__PURE__ */ h("strong", null, "Journal:"), " ", activeCard.journal, " (", activeCard.pub_year, ") \u2022", " ", /* @__PURE__ */ h("strong", null, "Condition:"), " ", activeCard.condition_plain)), /* @__PURE__ */ h("div", {
    className: "banner-actions"
  }, /* @__PURE__ */ h("button", {
    type: "button",
    className: "btn-doctor-pdf",
    "data-testid": "download-doctor-pdf-btn",
    onClick: () => triggerDoctorPdfDownload(activeCard)
  }, "Download 1-Page Questions for My Doctor (PDF)"), /* @__PURE__ */ h("a", {
    className: "btn-outline",
    "data-testid": "submit-sap-link",
    href: /^https:\/\//i.test(activeCard.patient_view_6th_grade.submit_sap_amendment_url || "") ? activeCard.patient_view_6th_grade.submit_sap_amendment_url : "https://github.com/yetti-bear/trialglass/issues",
    target: "_blank",
    rel: "noopener noreferrer"
  }, "Submit Verified SAP / Protocol Amendment Link"))), /* @__PURE__ */ h("div", {
    className: "traffic-grid"
  }, /* @__PURE__ */ h("article", {
    className: `traffic-card badge-${activeCard.patient_view_6th_grade.outcome_card.badge.toLowerCase()}`,
    "data-testid": "plain-outcome-card"
  }, /* @__PURE__ */ h("div", {
    className: "card-kicker"
  }, "Study Goal Check (", activeCard.patient_view_6th_grade.outcome_card.badge, ")"), /* @__PURE__ */ h("h4", null, activeCard.patient_view_6th_grade.outcome_card.headline), /* @__PURE__ */ h("p", null, activeCard.patient_view_6th_grade.outcome_card.plain_explanation)), /* @__PURE__ */ h("article", {
    className: `traffic-card badge-${activeCard.patient_view_6th_grade.safety_card.badge.toLowerCase()}`,
    "data-testid": "plain-safety-card"
  }, /* @__PURE__ */ h("div", {
    className: "card-kicker"
  }, "Official Safety Table Check (", activeCard.patient_view_6th_grade.safety_card.badge, ")"), /* @__PURE__ */ h("h4", null, activeCard.patient_view_6th_grade.safety_card.headline), /* @__PURE__ */ h("p", null, activeCard.patient_view_6th_grade.safety_card.plain_explanation))), /* @__PURE__ */ h("div", {
    className: "doctor-questions-box",
    "data-testid": "doctor-questions-box"
  }, /* @__PURE__ */ h("h4", null, "Three Calm Questions for Your Clinician Appointment"), /* @__PURE__ */ h("ul", null, activeCard.patient_view_6th_grade.questions_for_doctor.map((q) => /* @__PURE__ */ h("li", null, q)))), activeCard.sibling_publications.length > 1 && /* @__PURE__ */ h("div", {
    className: "sibling-box",
    "data-testid": "multi-paper-siblings"
  }, /* @__PURE__ */ h("strong", null, "Multi-Paper Trial Notice (", activeCard.nct_id, " has ", activeCard.sibling_publications.length, " linked articles):"), /* @__PURE__ */ h("div", {
    className: "quick-pills"
  }, activeCard.sibling_publications.map((sib) => /* @__PURE__ */ h("button", {
    type: "button",
    className: "pill-btn",
    onClick: () => onSearch(`PMID:${sib.pmid}`)
  }, "PMID:", sib.pmid, " (", sib.paper_scope, ")")))), /* @__PURE__ */ h("div", {
    className: "proof-section"
  }, /* @__PURE__ */ h("h4", null, "Verbatim Federal Record vs. Published Article Proof Table (CONSORT 5 Elements)"), /* @__PURE__ */ h("p", {
    className: "rationale-note",
    "data-testid": "outcome-status-code"
  }, "Classification: ", /* @__PURE__ */ h("code", null, activeCard.outcome_audit.status), " \u2014 ", activeCard.outcome_audit.rationale), /* @__PURE__ */ h("div", {
    className: "table-scroll"
  }, /* @__PURE__ */ h("table", {
    className: "proof-table",
    "data-testid": "verbatim-outcome-table"
  }, /* @__PURE__ */ h("thead", null, /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("th", null, "CONSORT Element"), /* @__PURE__ */ h("th", null, "Archived Pre-Completion Baseline (", /* @__PURE__ */ h("code", null, "v_baseline"), ", submitted", " ", activeCard.outcome_audit.study_first_submitted_date || "N/A", ")"), /* @__PURE__ */ h("th", null, "Final Registry State (", /* @__PURE__ */ h("code", null, "v_final"), ")"), /* @__PURE__ */ h("th", null, "Published Paper (", /* @__PURE__ */ h("code", null, "PMID:", activeCard.pmid), ")"))), /* @__PURE__ */ h("tbody", null, /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "1. Domain")), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.v_baseline_5elements.domain), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.v_final_5elements.domain), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.published_5elements.domain)), /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "2. Measurement")), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.v_baseline_5elements.specific_measurement), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.v_final_5elements.specific_measurement), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.published_5elements.specific_measurement)), /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "3. Metric")), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.v_baseline_5elements.specific_metric), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.v_final_5elements.specific_metric), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.published_5elements.specific_metric)), /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "4. Aggregation")), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.v_baseline_5elements.aggregation_method), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.v_final_5elements.aggregation_method), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.published_5elements.aggregation_method)), /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "5. Time-Point")), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.v_baseline_5elements.time_point), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.v_final_5elements.time_point), /* @__PURE__ */ h("td", null, activeCard.outcome_audit.published_5elements.time_point)), /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "Byte-Exact Verbatim Quote")), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("q", null, activeCard.outcome_audit.v_baseline_5elements.verbatim_quote)), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("q", null, activeCard.outcome_audit.v_final_5elements.verbatim_quote)), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("q", null, activeCard.outcome_audit.published_5elements.verbatim_quote))), /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "Source SHA-256")), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("code", null, activeCard.outcome_audit.v_baseline_5elements.source_doc_hash.slice(0, 16), "\u2026")), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("code", null, activeCard.outcome_audit.v_final_5elements.source_doc_hash.slice(0, 16), "\u2026")), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("code", null, activeCard.outcome_audit.published_5elements.source_doc_hash.slice(0, 16), "\u2026"))))))), /* @__PURE__ */ h("div", {
    className: "proof-section"
  }, /* @__PURE__ */ h("h4", null, "Deterministic Integer Serious Adverse Event (SAE) Comparison (", activeCard.nct_id, ")"), /* @__PURE__ */ h("p", {
    className: "rationale-note"
  }, "Status: ", /* @__PURE__ */ h("code", null, activeCard.sae_audit.status), " \u2014 ", activeCard.sae_audit.window_comparison_note), /* @__PURE__ */ h("div", {
    className: "table-scroll"
  }, /* @__PURE__ */ h("table", {
    className: "proof-table",
    "data-testid": "integer-sae-table"
  }, /* @__PURE__ */ h("thead", null, /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("th", null, "Source / Arm"), /* @__PURE__ */ h("th", null, "Observation Time-Frame"), /* @__PURE__ */ h("th", null, "Denominator (At Risk)"), /* @__PURE__ */ h("th", null, "Serious Adverse Events"), /* @__PURE__ */ h("th", null, "Deaths Recorded"))), /* @__PURE__ */ h("tbody", null, /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "ClinicalTrials.gov Total (", activeCard.nct_id, ")")), /* @__PURE__ */ h("td", null, activeCard.sae_audit.registry.time_frame), /* @__PURE__ */ h("td", null, activeCard.sae_audit.registry.num_at_risk), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, activeCard.sae_audit.registry.total_serious_affected)), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, activeCard.sae_audit.registry.total_deaths_affected))), activeCard.sae_audit.registry.arms.map((arm) => /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("td", null, "\xA0\xA0\u2022 Registry Arm: ", arm.title), /* @__PURE__ */ h("td", null, activeCard.sae_audit.registry.time_frame), /* @__PURE__ */ h("td", null, arm.serious_at_risk), /* @__PURE__ */ h("td", null, arm.serious_affected), /* @__PURE__ */ h("td", null, arm.deaths_affected))), /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, "Published Paper (PMID:", activeCard.pmid, ")")), /* @__PURE__ */ h("td", null, activeCard.sae_audit.publication.time_frame), /* @__PURE__ */ h("td", null, activeCard.sae_audit.publication.denominator ?? "See quote"), /* @__PURE__ */ h("td", null, activeCard.sae_audit.publication.reported_sae_total ?? "Not tabulated as single total", " (Abstract numeric:", " ", activeCard.sae_audit.publication.abstract_has_numeric_sae_count ? "Yes" : "No", ")"), /* @__PURE__ */ h("td", null, "See article text"))))), /* @__PURE__ */ h("p", {
    className: "quote-box"
  }, /* @__PURE__ */ h("strong", null, "Verbatim Article Safety Quote:"), " ", /* @__PURE__ */ h("q", null, activeCard.sae_audit.publication.verbatim_quote))), /* @__PURE__ */ h("footer", {
    className: "statutory-footer",
    "data-testid": "statutory-notice"
  }, activeCard.patient_view_6th_grade.statutory_notice)), /* @__PURE__ */ h("div", {
    className: "catalog-section"
  }, /* @__PURE__ */ h("h3", null, "Audited Real Clinical Trial Corpus (", catalog.length.toLocaleString(), " Audited Publications Across", " ", distinctRctCount.toLocaleString(), " Completed RCTs)"), /* @__PURE__ */ h("form", {
    className: "search-bar",
    style: "margin-bottom: 0.75rem;",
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
    placeholder: "Filter 10,000+ trial catalog locally by condition, drug, NCT ID, PMID, or RED/YELLOW/GREEN...",
    "aria-label": "Filter audited clinical trial catalog locally"
  }), /* @__PURE__ */ h("button", {
    type: "submit",
    className: "btn-outline",
    "data-testid": "catalog-filter-btn"
  }, "Filter Table"), catalogFilter && /* @__PURE__ */ h("button", {
    type: "button",
    className: "btn-outline",
    onClick: () => onCatalogFilterChange("")
  }, "Clear")), /* @__PURE__ */ h("p", {
    className: "rationale-note",
    "data-testid": "catalog-pagination-summary"
  }, "Showing ", /* @__PURE__ */ h("strong", null, visibleCatalog.length.toLocaleString()), " of", " ", /* @__PURE__ */ h("strong", null, filteredCatalog.length.toLocaleString()), " matching audited studies (100% local in-memory filter)."), /* @__PURE__ */ h("div", {
    className: "table-scroll"
  }, /* @__PURE__ */ h("table", {
    className: "proof-table compact-table",
    "data-testid": "seed-catalog-table"
  }, /* @__PURE__ */ h("thead", null, /* @__PURE__ */ h("tr", null, /* @__PURE__ */ h("th", null, "Badge"), /* @__PURE__ */ h("th", null, "NCT ID"), /* @__PURE__ */ h("th", null, "PMID"), /* @__PURE__ */ h("th", null, "Study / Condition"), /* @__PURE__ */ h("th", null, "Outcome Audit"), /* @__PURE__ */ h("th", null, "Registry SAEs / Deaths"))), /* @__PURE__ */ h("tbody", null, visibleCatalog.map((item) => /* @__PURE__ */ h("tr", {
    className: "clickable-row",
    onClick: () => onSearch(`PMID:${item.pmid}`)
  }, /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("span", {
    className: `mini-badge badge-${item.overall_badge.toLowerCase()}`
  }, item.overall_badge)), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("code", null, item.nct_id)), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("code", null, item.pmid)), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("strong", null, item.condition_plain), " \u2014 ", item.title.slice(0, 72), "\u2026"), /* @__PURE__ */ h("td", null, /* @__PURE__ */ h("code", null, item.outcome_status)), /* @__PURE__ */ h("td", null, item.registry_serious_affected, " SAEs / ", item.registry_deaths_affected, " deaths")))))), visibleCatalog.length < filteredCatalog.length && /* @__PURE__ */ h("div", {
    style: "margin-top: 0.75rem; text-align: center;"
  }, /* @__PURE__ */ h("button", {
    type: "button",
    className: "btn-outline",
    "data-testid": "catalog-show-more-btn",
    onClick: () => onCatalogShowMore()
  }, "Show 200 More Trials (", (filteredCatalog.length - visibleCatalog.length).toLocaleString(), " remaining)"))));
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
    className: "airgap-banner",
    "data-testid": "airgap-status-banner"
  }, /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("strong", null, airGap.sealed ? "PHASE 2 W3C CSP AIR-GAP SEALED (connect-src 'none' ACTIVE)" : "PHASE 1 HYDRATION READY (Same-Origin Worker + k-Anonymous Shard Only)"), /* @__PURE__ */ h("p", null, "Manuscript PDF bytes are parsed strictly in local browser memory (0 PDF bytes uploaded). Before", " ", /* @__PURE__ */ h("code", null, "PDF.js"), " runs under its dedicated Worker ", /* @__PURE__ */ h("code", null, "connect-src 'none'"), " CSP, TrialGlass prefetches only the 12-bit 3-hex prefix ", /* @__PURE__ */ h("code", null, "/reg_shard/{3_hex}.json.br"), " bucket (median 2 census RCTs/bucket) and injects dynamic", " ", /* @__PURE__ */ h("code", null, `<meta http-equiv="Content-Security-Policy" content="connect-src 'none'; worker-src 'none'">`), ". Authoritative trial selection requires post-render ", /* @__PURE__ */ h("code", null, "PDF.js"), " text confirmation.")), !airGap.sealed && /* @__PURE__ */ h("button", {
    type: "button",
    className: "btn-outline",
    "data-testid": "manual-seal-airgap-btn",
    disabled: Boolean(sealingPending),
    onClick: onManualSealNow
  }, sealingPending ? "Hydrating Worker & Sealing..." : "Seal connect-src 'none' Immediately")), /* @__PURE__ */ h("div", {
    className: "hero-box",
    "data-testid": "webgpu-optin-box"
  }, /* @__PURE__ */ h("div", {
    className: "overall-banner",
    style: "padding:0.75rem 1rem;"
  }, /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("strong", null, "Deterministic Local TypeScript Extractor + Opt-In Pre-Hydrated WebGPU Hook (", /* @__PURE__ */ h("code", null, webGpuHydration.modelId), " \u2022 ", webGpuHydration.estimatedVramMb, " MB < 1.8 GB VRAM)"), /* @__PURE__ */ h("p", {
    className: "rationale-note",
    style: "margin:0.25rem 0 0;",
    "data-testid": "webgpu-hydration-status"
  }, "Status: ", /* @__PURE__ */ h("code", null, webGpuHydration.status), webGpuHydration.hydratedBeforeCspSeal && webGpuHydration.status === "READY_HYDRATED" ? " \u2014 Local WebGPU engine hydrated prior to Phase-2 connect-src 'none' seal (gated 100% by byte-exact quote verifier)." : webGpuHydration.fallbackReason ? ` \u2014 ${webGpuHydration.fallbackReason}` : " \u2014 Default: 100% deterministic local TypeScript Zarin-5-element extractor (static web bundle omits 1.1 GB model weights by default; opt-in loads same-origin /models/... or local engine factory prior to Phase-2 CSP seal).")), !airGap.sealed && webGpuHydration.status !== "READY_HYDRATED" && /* @__PURE__ */ h("button", {
    type: "button",
    className: "btn-outline",
    "data-testid": "webgpu-optin-btn",
    disabled: processing || webGpuHydration.status === "HYDRATING_PHASE1",
    onClick: onOptInWebGpuHydrate
  }, webGpuHydration.status === "HYDRATING_PHASE1" ? "Hydrating Local WebGPU..." : "Opt-In: Pre-Hydrate Local WebGPU (<1.8 GB)")), !airGap.sealed && /* @__PURE__ */ h("form", {
    className: "search-bar",
    style: "margin-top:0.65rem;",
    onSubmit: (ev) => {
      ev.preventDefault();
      onPrefetchManualNct();
    }
  }, /* @__PURE__ */ h("input", {
    type: "text",
    "data-testid": "peer-review-preseal-nct-input",
    value: manualNctInput,
    placeholder: "Optional Pre-Seal NCT ID (e.g. NCT04280705 \u2014 recommended for Chrome/Edge Skia CID-font PDFs)",
    "aria-label": "Optional Pre-Seal NCT ID to prefetch 3-hex registry bucket prior to connect-src none",
    onInput: (ev) => onManualNctInputChange(ev.currentTarget.value)
  }), /* @__PURE__ */ h("button", {
    type: "submit",
    className: "btn-outline",
    "data-testid": "peer-review-preseal-prefetch-btn",
    disabled: processing
  }, "Prefetch 3-Hex Bucket")), prefetchedNcts.length > 0 && /* @__PURE__ */ h("p", {
    className: "rationale-note",
    style: "margin:0.4rem 0 0;",
    "data-testid": "peer-review-prefetched-ncts"
  }, "Pre-cached 3-hex buckets in volatile RAM: ", /* @__PURE__ */ h("code", null, prefetchedNcts.join(", ")))), /* @__PURE__ */ h("div", {
    className: "dropzone-box",
    "data-testid": "manuscript-dropzone",
    onDragOver: handleDragOver,
    onDrop: handleDrop
  }, /* @__PURE__ */ h("h3", null, "Drop Confidential Unpublished RCT Manuscript PDF Here"), /* @__PURE__ */ h("p", null, "Deterministic ", /* @__PURE__ */ h("code", null, "PDF.js"), " section-slicer isolates ", /* @__PURE__ */ h("em", null, "Abstract"), ", ", /* @__PURE__ */ h("em", null, "Methods (Endpoints)"), ", and", " ", /* @__PURE__ */ h("em", null, "Safety Tables"), " into ", /* @__PURE__ */ h("strong", null, "\u2264 1,500 tokens"), " so 4\u20138 GB laptops never OOM."), /* @__PURE__ */ h("label", {
    className: "btn-primary file-label",
    htmlFor: "peer-review-pdf-input"
  }, processing ? "Auditing Locally in RAM..." : "Select Unpublished Manuscript PDF"), /* @__PURE__ */ h("input", {
    id: "peer-review-pdf-input",
    "data-testid": "peer-review-pdf-input",
    type: "file",
    accept: "application/pdf,.pdf",
    onChange: handleFileChange
  }), statusMessage && /* @__PURE__ */ h("p", {
    className: "status-line",
    "data-testid": "peer-review-progress"
  }, statusMessage)), error && /* @__PURE__ */ h("div", {
    className: "alert-card badge-red",
    "data-testid": "peer-review-error"
  }, /* @__PURE__ */ h("strong", null, "Local PDF Audit Error:"), " ", error), sliced && audit && /* @__PURE__ */ h("div", {
    className: "audit-result",
    "data-testid": "peer-review-result"
  }, /* @__PURE__ */ h("div", {
    className: `overall-banner badge-${audit.badge.toLowerCase()}`
  }, /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("span", {
    className: "badge-tag",
    "data-testid": "peer-review-badge"
  }, audit.badge, " \u2014 ", audit.registryMatchStatus), /* @__PURE__ */ h("h3", null, "Confidential Manuscript Audit: ", /* @__PURE__ */ h("code", null, audit.nctId ?? "No NCT Detected")), /* @__PURE__ */ h("p", {
    className: "meta-line"
  }, /* @__PURE__ */ h("strong", null, "Pages Parsed:"), " ", /* @__PURE__ */ h("span", {
    "data-testid": "pdf-page-count"
  }, sliced.pageCount), " \u2022", " ", /* @__PURE__ */ h("strong", null, "Raw Manuscript Tokens:"), " ", /* @__PURE__ */ h("span", {
    "data-testid": "pdf-raw-tokens"
  }, sliced.totalRawTokens), " \u2022", " ", /* @__PURE__ */ h("strong", null, "Section-Sliced Tokens:"), " ", /* @__PURE__ */ h("strong", {
    "data-testid": "pdf-sliced-tokens"
  }, sliced.slicedTokenCount), " (\u2264 1,500 cap) \u2022", " ", /* @__PURE__ */ h("strong", null, "CSP Sealed Before PDF.js:"), " ", /* @__PURE__ */ h("code", {
    "data-testid": "csp-sealed-before-pdfjs"
  }, String(sliced.cspSealedBeforePdfJs))), /* @__PURE__ */ h("p", {
    className: "meta-line"
  }, /* @__PURE__ */ h("strong", null, "k-Anonymous Shard Fetched:"), " ", /* @__PURE__ */ h("code", {
    "data-testid": "fetched-reg-shard"
  }, audit.shardPrefixFetched ? `/reg_shard/${audit.shardPrefixFetched}.json.br` : "none"), " ", "\u2022 ", /* @__PURE__ */ h("strong", null, "Extractor Mode:"), " ", /* @__PURE__ */ h("code", {
    "data-testid": "peer-review-extractor-mode"
  }, audit.extractorMode), " ", "\u2022 ", /* @__PURE__ */ h("strong", null, "Compute Engine:"), " ", audit.executionBackend), manualNctNotice && /* @__PURE__ */ h("p", {
    className: "meta-line",
    "data-testid": "peer-review-manual-nct-notice"
  }, /* @__PURE__ */ h("strong", null, "NCT Selection Notice:"), " ", manualNctNotice), sliced.nctIds.length > 1 && /* @__PURE__ */ h("div", {
    className: "quick-pills",
    style: "margin-top:0.45rem;",
    "data-testid": "peer-review-rendered-nct-pills"
  }, /* @__PURE__ */ h("span", {
    style: "font-size:0.85rem;margin-right:0.4rem;"
  }, "Rendered NCTs in PDF:"), sliced.nctIds.map((id) => /* @__PURE__ */ h("button", {
    type: "button",
    className: "pill-btn",
    "data-testid": `peer-review-select-${id}`,
    onClick: () => onSelectRenderedNct(id)
  }, id))), audit.webGpuQuoteRejected && /* @__PURE__ */ h("p", {
    className: "meta-line",
    "data-testid": "webgpu-quote-gate-notice"
  }, /* @__PURE__ */ h("strong", null, "Byte-Exact Quote Gate Active:"), " Non-verbatim WebGPU quote rejected (", /* @__PURE__ */ h("code", null, audit.webGpuRejectionReason), ") \u2192 automatic deterministic CPU/WASM fallback verified.")), audit.registryMatchStatus === "AIRGAP_SEALED_SHARD_NOT_CACHED" && /* @__PURE__ */ h("button", {
    type: "button",
    className: "btn-outline",
    "data-testid": "reload-airgap-prefetch-btn",
    onClick: () => globalThis.location.reload()
  }, "Reload Tab & Enter ", audit.nctId ?? "NCT ID", " in Pre-Seal Field")), /* @__PURE__ */ h("div", {
    className: "doctor-questions-box",
    "data-testid": "peer-review-findings"
  }, /* @__PURE__ */ h("h4", null, "Automated Peer-Reviewer Findings"), /* @__PURE__ */ h("ul", null, audit.findings.map((f) => /* @__PURE__ */ h("li", null, f)))), /* @__PURE__ */ h("div", {
    className: "proof-section"
  }, /* @__PURE__ */ h("h4", null, "Extracted Manuscript vs. Longitudinal AACT Registry 5-Element Comparison"), /* @__PURE__ */ h("div", {
    className: "table-scroll"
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
  }, "Non-device educational & research software notice: Not intended for medical diagnosis or treatment, and not a medical device under 21 U.S.C. Section 321(h) or 21st Century Cures Act Section 3060(a) (21 U.S.C. Section 360j(o)). Displays neutral, verbatim side-by-side comparisons of archived public federal clinical-trial records against manuscript text.")));
}

// trialglass/web/src/main.tsx
var state = {
  activeTab: "patient",
  query: "PMID:26529159",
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
function renderApp() {
  const root = document.getElementById("app");
  if (!root) return;
  const airGap = getAirGapAuditState();
  const view = /* @__PURE__ */ h("div", {
    className: "app-shell"
  }, /* @__PURE__ */ h("header", {
    className: "top-nav"
  }, /* @__PURE__ */ h("div", {
    className: "brand"
  }, /* @__PURE__ */ h("span", {
    className: "brand-mark"
  }, "TG"), /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("h1", null, "TrialGlass\u2122"), /* @__PURE__ */ h("p", null, "Global Clinical-Trial Outcome-Switching & Serious-Adverse-Event Counter-Protocol"))), /* @__PURE__ */ h("nav", {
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
  }, "Plain-Language Patient & Clinician View"), /* @__PURE__ */ h("button", {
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
  }, "Air-Gapped Local Peer-Review PDF Tab"))), /* @__PURE__ */ h("main", {
    className: "main-container"
  }, state.activeTab === "patient" ? /* @__PURE__ */ h(PatientView, {
    query: state.query,
    loading: state.loading,
    error: state.searchError,
    activeCard: state.activeCard,
    lastShardPrefix: state.lastShardPrefix,
    lastNormalizedKey: state.lastNormalizedKey,
    catalog: state.catalog,
    catalogFilter: state.catalogFilter,
    catalogVisibleLimit: state.catalogVisibleLimit,
    onSearch: (q) => void runPatientSearch(q),
    onCatalogFilterChange: (val) => {
      state.catalogFilter = val;
      state.catalogVisibleLimit = 100;
      renderApp();
    },
    onCatalogShowMore: () => {
      state.catalogVisibleLimit += 200;
      renderApp();
    }
  }) : /* @__PURE__ */ h(PeerReviewDropzone, {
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
    style: "max-width: 1120px; margin: 1.5rem auto 2rem; padding: 0.75rem 1.25rem; text-align: center;"
  }, /* @__PURE__ */ h("strong", null, "TrialGlass\u2122"), " \u2014 Created & Authored by ", /* @__PURE__ */ h("strong", null, "Jordan R.D. Yettick"), " \u2022", " ", "Code: ", /* @__PURE__ */ h("code", null, "AGPL-3.0-only"), " (Commercial Dual-License Reserved) \u2022", " ", "Dataset: ", /* @__PURE__ */ h("code", null, "CC-BY-NC-4.0"), " \u2022", " ", /* @__PURE__ */ h("a", {
    href: "/privacy",
    style: "color: inherit;"
  }, "Privacy Policy"), " \u2022", " ", /* @__PURE__ */ h("a", {
    href: "https://github.com/yetti-bear/trialglass",
    target: "_blank",
    rel: "noopener noreferrer",
    style: "color: inherit;"
  }, "GitHub")));
  mount(root, view);
}
async function runPatientSearch(rawQuery) {
  state.query = rawQuery;
  state.loading = true;
  state.searchError = null;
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
        state.searchError = `No trial card matched "${rawQuery}" in shard /pub_shard/${res.shardPrefix}.json.br.`;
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
  if (searchParams.has("q") && globalThis.history?.replaceState) {
    searchParams.delete("q");
    const qs = searchParams.toString();
    globalThis.history.replaceState(null, "", `${globalThis.location.pathname}${qs ? `?${qs}` : ""}${globalThis.location.hash}`);
  }
  globalThis.addEventListener?.("hashchange", () => {
    const nextHash = new URLSearchParams((globalThis.location.hash || "").replace(/^#\/?/, ""));
    const hq = nextHash.get("q");
    if (hq && hq !== state.query) {
      state.activeTab = "patient";
      void runPatientSearch(hq);
    }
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
