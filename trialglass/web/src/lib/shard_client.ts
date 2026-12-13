/**
 * `k`-Anonymous 12-Bit SHA-256 Prefix Shard Client & Local IndexedDB Cache (`MISSION_SPEC.md` §2).
 *
 * Never transmits a single-trial `NCT`, `PMID`, `DOI`, or drug query parameter over the network.
 * Normalizes `id` -> `sha256(utf8(id)).hexdigest()[0:3]` -> fetches `/pub_shard/{3_hex}.json.br`
 * or `/reg_shard/{3_hex}.json.br` and filters locally in volatile RAM / local IndexedDB.
 */

export interface Consort5Elements {
  domain: string;
  specific_measurement: string;
  specific_metric: string;
  aggregation_method: string;
  time_point: string;
  verbatim_quote: string;
  source_doc_hash: string;
}

export interface ArmSaeRow {
  group_id: string;
  title: string;
  is_summary_total_row?: boolean;
  deaths_affected: number;
  deaths_at_risk: number;
  serious_affected: number;
  serious_at_risk: number;
  other_affected: number;
  other_at_risk: number;
}

export interface PubAuditCard {
  pmid: string;
  pmcid: string;
  doi: string;
  nct_id: string;
  text_tier?: string;
  phases?: string[];
  paper_scope: string;
  sibling_publications: Array<{
    pmid: string;
    pmcid: string;
    paper_scope: string;
    scope_note: string;
  }>;
  title: string;
  journal: string;
  pub_year: string;
  trial_brief_title: string;
  lead_sponsor: string;
  condition_plain: string;
  drug_aliases: string[];
  overall_badge: "RED" | "YELLOW" | "GREEN";
  outcome_audit: {
    status: string;
    outcome_badge: "RED" | "YELLOW" | "GREEN";
    changed_elements: string[];
    rationale: string;
    study_first_submitted_date: string;
    primary_completion_date: string;
    registration_timing_class?: string;
    documented_amendment_date: string | null;
    documented_pre_unblinding_sap: boolean;
    documented_sap_citation: string | null;
    baseline_lag_days?: number | null;
    is_left_censored_baseline?: boolean;
    is_precompletion_publication?: boolean;
    v_baseline_5elements: Consort5Elements;
    v_final_5elements: Consort5Elements;
    published_5elements: Consort5Elements;
  };
  sae_audit: {
    status: string;
    sae_badge: "RED" | "YELLOW" | "GREEN";
    window_or_denominator_mismatch: boolean;
    window_comparison_note: string;
    registry: {
      time_frame: string;
      time_frame_days: number | null;
      num_at_risk: number;
      total_serious_affected: number;
      total_deaths_affected: number;
      arms: ArmSaeRow[];
      meddra_organ_totals: Array<{ organ_system: string; num_affected: number }>;
      top_serious_events: Array<{
        term: string;
        organ_system: string;
        num_affected: number;
        num_at_risk: number;
      }>;
    };
    publication: {
      time_frame: string;
      time_frame_days: number | null;
      denominator: number | null;
      abstract_has_numeric_sae_count: boolean;
      reported_sae_total: number | null;
      reported_sae_arm_counts: number[];
      verbatim_quote: string;
      source_doc_hash: string;
    };
    integer_sae_delta_registry_minus_pub: number | null;
  };
  patient_view_6th_grade: {
    traffic_light: "RED" | "YELLOW" | "GREEN";
    outcome_card: {
      badge: "RED" | "YELLOW" | "GREEN";
      headline: string;
      plain_explanation: string;
    };
    safety_card: {
      badge: "RED" | "YELLOW" | "GREEN";
      headline: string;
      plain_explanation: string;
    };
    questions_for_doctor: string[];
    statutory_notice: string;
    submit_sap_amendment_url: string;
  };
}

export interface RegShardRecord {
  nct_id: string;
  brief_title: string;
  official_title: string;
  lead_sponsor: string;
  conditions: string[];
  condition_plain: string;
  drug_aliases: string[];
  study_first_submitted_date: string;
  start_date: string;
  primary_completion_date: string;
  last_update_submitted_date: string;
  registration_timing_class?: string;
  documented_amendment_date: string | null;
  documented_pre_unblinding_sap: boolean;
  documented_sap_citation: string | null;
  historical_archive_url: string;
  cohort_source: string;
  v_baseline: {
    snapshot_date: string;
    source_type: string;
    source_doc_hash: string;
    primary_outcomes_5elements: Consort5Elements[];
  };
  v_final: {
    snapshot_date: string;
    source_type: string;
    source_doc_hash: string;
    primary_outcomes_5elements: Consort5Elements[];
  };
  adverse_events_summary: {
    has_posted_saes: boolean;
    time_frame: string;
    time_frame_days: number | null;
    arms: ArmSaeRow[];
    total_deaths_affected: number;
    total_deaths_at_risk: number;
    total_serious_affected: number;
    total_serious_at_risk: number;
    meddra_organ_totals: Array<{ organ_system: string; num_affected: number }>;
    top_serious_events: Array<{
      term: string;
      organ_system: string;
      num_affected: number;
      num_at_risk: number;
    }>;
  };
}

export interface CatalogItem {
  pmid: string;
  pmcid: string;
  doi: string;
  nct_id: string;
  text_tier?: string;
  phases?: string[];
  paper_scope: string;
  title: string;
  journal: string;
  pub_year: string;
  condition_plain: string;
  drug_aliases: string[];
  overall_badge: "RED" | "YELLOW" | "GREEN";
  outcome_status: string;
  sae_status: string;
  registry_serious_affected: number;
  registry_deaths_affected: number;
}

interface ShardEnvelope<T> {
  shard_type: string;
  shard_prefix: string;
  schema_version: string;
  dataset_epoch?: string;
  generated_at?: string;
  record_count: number;
  records: Record<string, T>;
}

const ramShardCache = new Map<string, unknown>();
const IDB_NAME = "TrialGlassKAnonCache";
const IDB_STORE = "shards";
let prunedStaleIdbEpochs = false;

function getDatasetEpoch(): string {
  // deno-lint-ignore no-explicit-any
  const g = globalThis as Record<string, any>;
  return typeof g.__TRIALGLASS_DATASET_EPOCH__ === "string" && g.__TRIALGLASS_DATASET_EPOCH__
    ? g.__TRIALGLASS_DATASET_EPOCH__
    : "dev";
}

function versionedIdbKey(rawKey: string): string {
  return `${getDatasetEpoch()}:${rawKey}`;
}

function openShardIdb(): Promise<IDBDatabase | null> {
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
            // Ignore read-only/private-mode IDB pruning errors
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

async function idbGet<T>(key: string): Promise<T | null> {
  const db = await openShardIdb();
  if (!db) return null;
  const vKey = versionedIdbKey(key);
  return new Promise((resolve) => {
    try {
      const tx = db.transaction(IDB_STORE, "readonly");
      const req = tx.objectStore(IDB_STORE).get(vKey);
      req.onsuccess = () => resolve((req.result as T) ?? null);
      req.onerror = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
}

async function idbSet(key: string, val: unknown): Promise<void> {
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

/**
 * Canonicalize user search / DOM identifier identically to Python `shard_compiler.normalize_lookup_key`.
 */
export function normalizeLookupKey(rawInput: string, targetShard: "pub" | "reg" = "pub"): string {
  let k = rawInput.trim();
  // Strip PubMed / ClinicalTrials.gov / DOI URLs pasted directly by panicked 2-AM patients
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

export async function computeShardPrefix(normalizedKey: string): Promise<string> {
  const bytes = new TextEncoder().encode(normalizedKey);
  const hashBuf = await crypto.subtle.digest("SHA-256", bytes);
  const hashArr = new Uint8Array(hashBuf);
  const hex0 = hashArr[0].toString(16).padStart(2, "0");
  const hex1 = hashArr[1].toString(16).padStart(2, "0");
  return (hex0 + hex1).slice(0, 3);
}

async function fetchShardEnvelope<T>(
  shardFolder: "pub_shard" | "reg_shard",
  prefix: string,
  baseUrl: string = "",
  persistToIndexedDb: boolean = true,
): Promise<ShardEnvelope<T>> {
  const epoch = getDatasetEpoch();
  const cacheKey = `${shardFolder}/${prefix}`;
  const epochRamKey = `${epoch}:${cacheKey}`;
  if (ramShardCache.has(epochRamKey)) {
    return ramShardCache.get(epochRamKey) as ShardEnvelope<T>;
  }
  if (persistToIndexedDb) {
    const cached = await idbGet<ShardEnvelope<T>>(cacheKey);
    if (cached && (epoch === "dev" || (Boolean(cached.dataset_epoch) && cached.dataset_epoch === epoch))) {
      ramShardCache.set(epochRamKey, cached);
      return cached;
    }
  }

  const querySuffix = epoch !== "dev" ? `?e=${encodeURIComponent(epoch)}` : "";
  const url = `${baseUrl}/${shardFolder}/${prefix}.json.br${querySuffix}`;
  const fetchOpts: RequestInit = persistToIndexedDb
    ? { credentials: "omit" }
    : { credentials: "omit", cache: "no-store" };
  let resp = await fetch(url, fetchOpts);
  if (!resp.ok) {
    throw new Error(`Shard fetch failed (${resp.status}) for ${url}`);
  }
  let data = (await resp.json()) as ShardEnvelope<T>;
  // Defense-in-depth (`B10`): if a stale intermediary/SW returned an envelope from a prior dataset_epoch, force network reload
  if (epoch !== "dev" && (!data.dataset_epoch || data.dataset_epoch !== epoch)) {
    const retryOpts: RequestInit = persistToIndexedDb
      ? { credentials: "omit", cache: "reload" }
      : { credentials: "omit", cache: "no-store" };
    resp = await fetch(url, retryOpts);
    if (!resp.ok) {
      throw new Error(`Epoch-reload shard fetch failed (${resp.status}) for ${url}`);
    }
    data = (await resp.json()) as ShardEnvelope<T>;
    if (!data.dataset_epoch || data.dataset_epoch !== epoch) {
      throw new Error(
        `Dataset updated on server (expected epoch ${epoch}, received ${data.dataset_epoch ?? "missing"}); reload tab to sync.`,
      );
    }
  }
  ramShardCache.set(epochRamKey, data);
  if (persistToIndexedDb && (epoch === "dev" || data.dataset_epoch === epoch)) {
    void idbSet(cacheKey, data);
  }
  return data;
}

export async function lookupPubCard(
  query: string,
  baseUrl: string = "",
): Promise<{ card: PubAuditCard | null; normalizedKey: string; shardPrefix: string; bucketRecordCount: number }> {
  const normalizedKey = normalizeLookupKey(query, "pub");
  const shardPrefix = await computeShardPrefix(normalizedKey);
  const envelope = await fetchShardEnvelope<PubAuditCard>("pub_shard", shardPrefix, baseUrl, true);
  const card = envelope.records[normalizedKey] ?? null;
  return {
    card,
    normalizedKey,
    shardPrefix,
    bucketRecordCount: envelope.record_count,
  };
}

export async function lookupRegHistory(
  nctId: string,
  baseUrl: string = "",
  persistToIndexedDb: boolean = false,
): Promise<{ record: RegShardRecord | null; normalizedKey: string; shardPrefix: string; bucketRecordCount: number }> {
  const normalizedKey = normalizeLookupKey(nctId, "reg");
  const shardPrefix = await computeShardPrefix(normalizedKey);
  const envelope = await fetchShardEnvelope<RegShardRecord>("reg_shard", shardPrefix, baseUrl, persistToIndexedDb);
  const record = envelope.records[normalizedKey] ?? null;
  return {
    record,
    normalizedKey,
    shardPrefix,
    bucketRecordCount: envelope.record_count,
  };
}

export async function fetchCatalogSummary(baseUrl: string = ""): Promise<CatalogItem[]> {
  const epoch = getDatasetEpoch();
  const cacheKey = `${epoch}:catalog_summary`;
  if (ramShardCache.has(cacheKey)) {
    return ramShardCache.get(cacheKey) as CatalogItem[];
  }
  const querySuffix = epoch !== "dev" ? `?e=${encodeURIComponent(epoch)}` : "";
  const resp = await fetch(`${baseUrl}/catalog_summary.json.br${querySuffix}`, { credentials: "omit" });
  if (!resp.ok) return [];
  const json = (await resp.json()) as { dataset_epoch?: string; items: CatalogItem[] };
  const items = json.items ?? [];
  if (epoch === "dev" || !json.dataset_epoch || json.dataset_epoch === epoch) {
    ramShardCache.set(cacheKey, items);
  }
  return items;
}
