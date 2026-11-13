/**
 * Unified Document Cache Infrastructure for ResearchLens.
 *
 * Provides:
 * - Scoped query keys: [userId, category, documentId, revisionId]
 * - Multi-tier caching for:
 *     1. Extracted Figures (metadata + binary asset blobs in IndexedDB/memory)
 *     2. Extracted Tables (metadata + structured rows/columns, including valid empty results)
 *     3. Document Outline (hierarchical TOC items, including valid empty results)
 * - Automatic background prefetching on document ready
 * - Tenant/user isolation and atomic cache eviction on logout or document deletion
 * - Request deduplication for concurrent tab switches
 * - Safe error handling (failed requests are never cached as successful results)
 */

import {
  getDocumentFigures,
  getDocumentTables,
  getDocumentOutline,
  apiClient,
} from '../api/client';
import type {
  FigureItem,
  FiguresResponse,
  TableItem,
  TablesResponse,
  OutlineItem,
  DocumentOutlineResponse,
} from '../api/client';

export interface CacheOptions {
  staleTime?: number; // ms, default 5 mins
  gcTime?: number; // ms, default 30 mins
}

const DEFAULT_STALE_TIME = 5 * 60 * 1000; // 5 minutes
const DEFAULT_GC_TIME = 30 * 60 * 1000; // 30 minutes

export function getDefaultCacheTimes() {
  return { staleTime: DEFAULT_STALE_TIME, gcTime: DEFAULT_GC_TIME };
}

// ---------------------------------------------------------------------------
// 1. Figures Cache Structures
// ---------------------------------------------------------------------------
interface CachedFigureMetadata {
  figures: FigureItem[];
  count: number;
  timestamp: number;
  revisionId: string;
}

const figureMetadataCache = new Map<string, CachedFigureMetadata>();
const inflightFigures = new Map<string, Promise<FiguresResponse>>();

// In-memory Blob cache: key is `${userId}:${documentId}:${elementId}`
const blobMemoryCache = new Map<string, { blob: Blob; timestamp: number }>();
const inflightBlobs = new Map<string, Promise<Blob>>();

// ---------------------------------------------------------------------------
// 2. Tables Cache Structures (includes legitimate empty results)
// ---------------------------------------------------------------------------
interface CachedTableData {
  tables: TableItem[];
  count: number;
  timestamp: number;
  revisionId: string;
}

const tableDataCache = new Map<string, CachedTableData>();
const inflightTables = new Map<string, Promise<TablesResponse>>();

// ---------------------------------------------------------------------------
// 3. Outline Cache Structures (includes legitimate empty results)
// ---------------------------------------------------------------------------
interface CachedOutlineData {
  outline: OutlineItem[];
  timestamp: number;
  revisionId: string;
}

const outlineDataCache = new Map<string, CachedOutlineData>();
const inflightOutline = new Map<string, Promise<DocumentOutlineResponse>>();

// ---------------------------------------------------------------------------
// 4. Ask & Answer RAG Cache Structures
// ---------------------------------------------------------------------------
export interface CachedRagState {
  question: string;
  topK: number;
  answerState: {
    synthesis: any;
    evidencePassages: any[];
    activeCitationId: string | null;
    error: string | null;
    notice: string | null;
  };
  revisionId: string;
  timestamp: number;
}

const ragDataCache = new Map<string, CachedRagState>();

export function getCachedRagState(
  userId: string,
  documentId: string,
  revisionId?: string
): CachedRagState | null {
  const uid = userId || 'anonymous';
  const key = `${uid}:rag:${documentId}`;
  let cached = ragDataCache.get(key);
  if (!cached && typeof window !== 'undefined' && window.sessionStorage) {
    try {
      const raw = window.sessionStorage.getItem(`rl_rag_${key}`);
      if (raw) {
        cached = JSON.parse(raw);
        if (cached) {
          ragDataCache.set(key, cached);
        }
      }
    } catch {
      // ignore
    }
  }
  if (!cached) return null;
  if (
    revisionId &&
    cached.revisionId &&
    revisionId !== 'active' &&
    cached.revisionId !== 'active' &&
    cached.revisionId !== revisionId
  ) {
    return null;
  }
  return cached;
}

export function setCachedRagState(
  userId: string,
  documentId: string,
  revisionId: string = 'active',
  data: Omit<CachedRagState, 'revisionId' | 'timestamp'>
): void {
  const uid = userId || 'anonymous';
  const rev = revisionId || 'active';
  const key = `${uid}:rag:${documentId}`;
  const record: CachedRagState = {
    ...data,
    revisionId: rev,
    timestamp: Date.now(),
  };
  ragDataCache.set(key, record);
  if (typeof window !== 'undefined' && window.sessionStorage) {
    try {
      window.sessionStorage.setItem(`rl_rag_${key}`, JSON.stringify(record));
    } catch {
      // ignore storage quota errors
    }
  }
}

export function clearRagCache(userId?: string, documentId?: string): void {
  const hasStorage = typeof window !== 'undefined' && Boolean(window.sessionStorage);
  if (userId && documentId) {
    const key = `${userId}:rag:${documentId}`;
    ragDataCache.delete(key);
    if (hasStorage) {
      try { window.sessionStorage.removeItem(`rl_rag_${key}`); } catch {}
    }
  } else if (userId) {
    const prefix = `${userId}:rag:`;
    for (const k of Array.from(ragDataCache.keys())) {
      if (k.startsWith(prefix)) ragDataCache.delete(k);
    }
    if (hasStorage) {
      try {
        for (let i = window.sessionStorage.length - 1; i >= 0; i--) {
          const k = window.sessionStorage.key(i);
          if (k && k.startsWith(`rl_rag_${prefix}`)) window.sessionStorage.removeItem(k);
        }
      } catch {}
    }
  } else if (documentId) {
    for (const k of Array.from(ragDataCache.keys())) {
      if (k.includes(`:rag:${documentId}`)) ragDataCache.delete(k);
    }
    if (hasStorage) {
      try {
        for (let i = window.sessionStorage.length - 1; i >= 0; i--) {
          const k = window.sessionStorage.key(i);
          if (k && k.includes(`:rag:${documentId}`)) window.sessionStorage.removeItem(k);
        }
      } catch {}
    }
  } else {
    ragDataCache.clear();
    if (hasStorage) {
      try {
        for (let i = window.sessionStorage.length - 1; i >= 0; i--) {
          const k = window.sessionStorage.key(i);
          if (k && k.startsWith('rl_rag_')) window.sessionStorage.removeItem(k);
        }
      } catch {}
    }
  }
}

// ---------------------------------------------------------------------------
// IndexedDB Persistence for Binary Assets
// ---------------------------------------------------------------------------
const DB_NAME = 'researchlens_assets';
const STORE_NAME = 'figure_blobs';
const DB_VERSION = 1;

let dbPromise: Promise<IDBDatabase | null> | null = null;

function getDb(): Promise<IDBDatabase | null> {
  if (typeof window === 'undefined' || !window.indexedDB) {
    return Promise.resolve(null);
  }
  if (!dbPromise) {
    dbPromise = new Promise((resolve) => {
      try {
        const req = window.indexedDB.open(DB_NAME, DB_VERSION);
        req.onupgradeneeded = () => {
          const db = req.result;
          if (!db.objectStoreNames.contains(STORE_NAME)) {
            db.createObjectStore(STORE_NAME);
          }
        };
        req.onsuccess = () => resolve(req.result);
        req.onerror = () => {
          console.warn('IndexedDB unavailable or blocked, falling back to memory cache');
          resolve(null);
        };
      } catch {
        resolve(null);
      }
    });
  }
  return dbPromise;
}

async function idbGet(key: string): Promise<Blob | null> {
  const db = await getDb();
  if (!db) return null;
  return new Promise((resolve) => {
    try {
      const tx = db.transaction(STORE_NAME, 'readonly');
      const store = tx.objectStore(STORE_NAME);
      const req = store.get(key);
      req.onsuccess = () => {
        const res = req.result;
        if (!res) return resolve(null);
        if (res instanceof Blob) return resolve(res);
        try {
          resolve(new Blob([res], { type: 'image/png' }));
        } catch {
          resolve(null);
        }
      };
      req.onerror = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
}

async function idbSet(key: string, value: Blob): Promise<void> {
  const db = await getDb();
  if (!db) return;
  return new Promise((resolve) => {
    try {
      const tx = db.transaction(STORE_NAME, 'readwrite');
      const store = tx.objectStore(STORE_NAME);
      store.put(value, key);
      tx.oncomplete = () => resolve();
      tx.onerror = () => resolve();
    } catch {
      resolve();
    }
  });
}

async function idbDeletePrefix(prefix: string): Promise<void> {
  const db = await getDb();
  if (!db) return;
  return new Promise((resolve) => {
    try {
      const tx = db.transaction(STORE_NAME, 'readwrite');
      const store = tx.objectStore(STORE_NAME);
      const req = store.openCursor();
      req.onsuccess = (e) => {
        const cursor = (e.target as IDBRequest<IDBCursorWithValue>).result;
        if (cursor) {
          if (typeof cursor.key === 'string' && cursor.key.startsWith(prefix)) {
            cursor.delete();
          }
          cursor.continue();
        } else {
          resolve();
        }
      };
      req.onerror = () => resolve();
    } catch {
      resolve();
    }
  });
}

async function idbClear(): Promise<void> {
  const db = await getDb();
  if (!db) return;
  return new Promise((resolve) => {
    try {
      const tx = db.transaction(STORE_NAME, 'readwrite');
      const store = tx.objectStore(STORE_NAME);
      store.clear();
      tx.oncomplete = () => resolve();
      tx.onerror = () => resolve();
    } catch {
      resolve();
    }
  });
}

// ---------------------------------------------------------------------------
// Cache Key Helpers
// ---------------------------------------------------------------------------
export function figureQueryKey(userId: string, documentId: string, revisionId: string = 'v1') {
  return [userId, 'figures', documentId, revisionId] as const;
}

export function tableQueryKey(userId: string, documentId: string, revisionId: string = 'v1') {
  return [userId, 'tables', documentId, revisionId] as const;
}

export function outlineQueryKey(userId: string, documentId: string, revisionId: string = 'v1') {
  return [userId, 'outline', documentId, revisionId] as const;
}

export function figureAssetKey(userId: string, documentId: string, elementId: string) {
  return `${userId}:${documentId}:${elementId}`;
}

// ---------------------------------------------------------------------------
// Figures API & Cache
// ---------------------------------------------------------------------------
export async function fetchFigureMetadata(
  userId: string,
  documentId: string,
  revisionId: string = 'v1',
  opts?: CacheOptions
): Promise<FigureItem[]> {
  const cacheKey = `${userId}:${documentId}`;
  const staleTime = opts?.staleTime ?? DEFAULT_STALE_TIME;
  const now = Date.now();

  const cached = figureMetadataCache.get(cacheKey);
  if (cached && cached.revisionId === revisionId && now - cached.timestamp < staleTime) {
    return cached.figures;
  }

  let inflight = inflightFigures.get(cacheKey);
  if (!inflight) {
    inflight = getDocumentFigures(documentId)
      .then((resp) => {
        figureMetadataCache.set(cacheKey, {
          figures: resp.figures,
          count: resp.count,
          timestamp: Date.now(),
          revisionId,
        });
        return resp;
      })
      .finally(() => {
        inflightFigures.delete(cacheKey);
      });
    inflightFigures.set(cacheKey, inflight);
  }

  const res = await inflight;
  return res.figures;
}

export function getCachedFigureMetadata(
  userId: string,
  documentId: string,
  revisionId: string = 'v1'
): FigureItem[] | null {
  const cacheKey = `${userId}:${documentId}`;
  const cached = figureMetadataCache.get(cacheKey);
  if (cached && cached.revisionId === revisionId) {
    return cached.figures;
  }
  return null;
}

export async function fetchFigureAssetBlob(
  userId: string,
  documentId: string,
  elementId: string,
  srcUrl: string,
  signal?: AbortSignal
): Promise<Blob> {
  const assetKey = figureAssetKey(userId, documentId, elementId);

  // 1. Check in-memory blob cache
  const memoryHit = blobMemoryCache.get(assetKey);
  if (memoryHit) {
    return memoryHit.blob;
  }

  // 2. Check IndexedDB
  const idbHit = await idbGet(assetKey);
  if (idbHit) {
    blobMemoryCache.set(assetKey, { blob: idbHit, timestamp: Date.now() });
    return idbHit;
  }

  // 3. Deduplicate in-flight fetch
  let inflight = inflightBlobs.get(assetKey);
  if (!inflight) {
    inflight = apiClient
      .get<Blob>(srcUrl, { responseType: 'blob', signal })
      .then((resp) => {
        let blob = resp.data;
        if (!(blob instanceof Blob)) {
          try {
            blob = new Blob([blob], { type: 'image/png' });
          } catch {
            // Keep as is
          }
        }
        blobMemoryCache.set(assetKey, { blob, timestamp: Date.now() });
        void idbSet(assetKey, blob);
        return blob;
      })
      .finally(() => {
        inflightBlobs.delete(assetKey);
      });
    inflightBlobs.set(assetKey, inflight);
  }

  return inflight;
}

export function getCachedFigureBlob(
  userId: string,
  documentId: string,
  elementId: string
): Blob | null {
  const assetKey = figureAssetKey(userId, documentId, elementId);
  return blobMemoryCache.get(assetKey)?.blob ?? null;
}

// ---------------------------------------------------------------------------
// Tables API & Cache (Supports Empty Result Caching)
// ---------------------------------------------------------------------------
export async function fetchTableData(
  userId: string,
  documentId: string,
  revisionId: string = 'v1',
  opts?: CacheOptions
): Promise<TableItem[]> {
  const cacheKey = `${userId}:${documentId}`;
  const staleTime = opts?.staleTime ?? DEFAULT_STALE_TIME;
  const now = Date.now();

  const cached = tableDataCache.get(cacheKey);
  if (cached && cached.revisionId === revisionId && now - cached.timestamp < staleTime) {
    return cached.tables;
  }

  let inflight = inflightTables.get(cacheKey);
  if (!inflight) {
    inflight = getDocumentTables(documentId)
      .then((resp) => {
        // Successfully resolved response (even with count: 0 and tables: []) is cached!
        tableDataCache.set(cacheKey, {
          tables: resp.tables || [],
          count: resp.count ?? (resp.tables ? resp.tables.length : 0),
          timestamp: Date.now(),
          revisionId,
        });
        return resp;
      })
      .finally(() => {
        inflightTables.delete(cacheKey);
      });
    inflightTables.set(cacheKey, inflight);
  }

  const res = await inflight;
  return res.tables || [];
}

export function getCachedTableData(
  userId: string,
  documentId: string,
  revisionId: string = 'v1'
): { tables: TableItem[]; count: number } | null {
  const cacheKey = `${userId}:${documentId}`;
  const cached = tableDataCache.get(cacheKey);
  if (cached && cached.revisionId === revisionId) {
    return { tables: cached.tables, count: cached.count };
  }
  return null;
}

// ---------------------------------------------------------------------------
// Paper Outline API & Cache (Supports Empty Result Caching)
// ---------------------------------------------------------------------------
export async function fetchOutlineData(
  userId: string,
  documentId: string,
  revisionId: string = 'v1',
  opts?: CacheOptions
): Promise<OutlineItem[]> {
  const cacheKey = `${userId}:${documentId}`;
  const staleTime = opts?.staleTime ?? DEFAULT_STALE_TIME;
  const now = Date.now();

  const cached = outlineDataCache.get(cacheKey);
  if (cached && cached.revisionId === revisionId && now - cached.timestamp < staleTime) {
    return cached.outline;
  }

  let inflight = inflightOutline.get(cacheKey);
  if (!inflight) {
    inflight = getDocumentOutline(documentId)
      .then((resp) => {
        // Successfully resolved response (even with empty outline: []) is cached!
        outlineDataCache.set(cacheKey, {
          outline: resp.outline || [],
          timestamp: Date.now(),
          revisionId,
        });
        return resp;
      })
      .finally(() => {
        inflightOutline.delete(cacheKey);
      });
    inflightOutline.set(cacheKey, inflight);
  }

  const res = await inflight;
  return res.outline || [];
}

export function getCachedOutlineData(
  userId: string,
  documentId: string,
  revisionId: string = 'v1'
): { outline: OutlineItem[] } | null {
  const cacheKey = `${userId}:${documentId}`;
  const cached = outlineDataCache.get(cacheKey);
  if (cached && cached.revisionId === revisionId) {
    return { outline: cached.outline };
  }
  return null;
}

// ---------------------------------------------------------------------------
// Background Prefetching for All Document Views
// ---------------------------------------------------------------------------
/**
 * Prefetches figures, tables, and outline metadata in the background once document reaches READY.
 * Non-blocking and never throws into main UI loop.
 */
export function prefetchDocumentAssets(
  userId: string,
  documentId: string,
  revisionId: string = 'v1'
): void {
  if (!userId || !documentId) return;

  setTimeout(async () => {
    try {
      // 1. Prefetch tables and outline in parallel
      const tablesPromise = fetchTableData(userId, documentId, revisionId).catch(() => null);
      const outlinePromise = fetchOutlineData(userId, documentId, revisionId).catch(() => null);

      // 2. Prefetch figure metadata and image assets
      const figuresPromise = fetchFigureMetadata(userId, documentId, revisionId)
        .then(async (figures) => {
          for (const fig of figures) {
            if (fig.has_image && fig.image_url) {
              const assetKey = figureAssetKey(userId, documentId, fig.element_id);
              if (!blobMemoryCache.has(assetKey)) {
                const idbBlob = await idbGet(assetKey);
                if (idbBlob) {
                  blobMemoryCache.set(assetKey, { blob: idbBlob, timestamp: Date.now() });
                } else {
                  await fetchFigureAssetBlob(userId, documentId, fig.element_id, fig.image_url).catch(() => null);
                }
              }
            }
          }
        })
        .catch(() => null);

      await Promise.all([tablesPromise, outlinePromise, figuresPromise]);
    } catch {
      // Background prefetch errors are non-critical
    }
  }, 100);
}

// Alias for backwards compatibility
export const prefetchFigureAssets = prefetchDocumentAssets;

// ---------------------------------------------------------------------------
// Invalidation & Cache Cleanup
// ---------------------------------------------------------------------------
/**
 * Invalidate all cached data for a specific document (figures, tables, outline, blobs).
 */
export function invalidateDocumentCache(userId: string, documentId: string): void {
  const cacheKey = `${userId}:${documentId}`;
  figureMetadataCache.delete(cacheKey);
  tableDataCache.delete(cacheKey);
  outlineDataCache.delete(cacheKey);
  clearRagCache(userId || undefined, documentId);

  const prefix = `${userId}:${documentId}:`;
  for (const k of Array.from(blobMemoryCache.keys())) {
    if (k.startsWith(prefix)) {
      blobMemoryCache.delete(k);
    }
  }
  void idbDeletePrefix(prefix);
}

// Backwards compatibility alias
export const invalidateFigureCache = invalidateDocumentCache;

/**
 * Wipe all cached document data for a user on sign-out or account switch.
 */
export function clearUserDocumentCache(userId?: string): void {
  if (userId) {
    const userPrefix = `${userId}:`;
    for (const k of Array.from(figureMetadataCache.keys())) {
      if (k.startsWith(userPrefix)) figureMetadataCache.delete(k);
    }
    for (const k of Array.from(tableDataCache.keys())) {
      if (k.startsWith(userPrefix)) tableDataCache.delete(k);
    }
    for (const k of Array.from(outlineDataCache.keys())) {
      if (k.startsWith(userPrefix)) outlineDataCache.delete(k);
    }
    for (const k of Array.from(blobMemoryCache.keys())) {
      if (k.startsWith(userPrefix)) blobMemoryCache.delete(k);
    }
    clearRagCache(userId);
    void idbDeletePrefix(userPrefix);
  } else {
    figureMetadataCache.clear();
    tableDataCache.clear();
    outlineDataCache.clear();
    blobMemoryCache.clear();
    clearRagCache();
    void idbClear();
  }
}

// Backwards compatibility alias
export const clearUserFigureCache = clearUserDocumentCache;

