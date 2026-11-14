/**
 * Unified Document Cache Infrastructure for ResearchLens.
 *
 * Provides:
 * - Scoped query keys: [userId, category, documentId, revisionId]
 * - Multi-tier caching for:
 *     1. Extracted Figures (metadata + bounded session-only binary asset cache)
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

import { ImageLoader, imageKey } from './imageLoader';

export const figureImageLoader = new ImageLoader(async (src, signal) => {
  const response = await apiClient.get<Blob>(src, { responseType: 'blob', signal, timeout: 35_000 });
  return response.data instanceof Blob ? response.data : new Blob([response.data], { type: 'image/png' });
});

function clearAssets(userId?: string, documentId?: string): void {
  figureImageLoader.clear(key => {
    const [user, document] = JSON.parse(key) as string[];
    return (!userId || user === userId) && (!documentId || document === documentId);
  });
  // Retire the old unbounded, revision-less disk cache; new images stay session-only.
  try {
    if (typeof indexedDB !== 'undefined') indexedDB.deleteDatabase('researchlens_assets');
  } catch {
    // Restricted browser storage must not prevent logout or document invalidation.
  }
}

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

export function figureAssetKey(userId: string, documentId: string, elementId: string, revisionId = 'active') {
  return imageKey(userId, documentId, revisionId, elementId);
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
  const cacheKey = `${userId}:${documentId}:${revisionId}`;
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
  const cacheKey = `${userId}:${documentId}:${revisionId}`;
  const cached = figureMetadataCache.get(cacheKey);
  if (cached && cached.revisionId === revisionId) {
    return cached.figures;
  }
  return null;
}

export function fetchFigureAssetBlob(
  userId: string, documentId: string, elementId: string, srcUrl: string,
  signal?: AbortSignal, revisionId = 'active'
): Promise<Blob> {
  return figureImageLoader.load(figureAssetKey(userId, documentId, elementId, revisionId), srcUrl, signal);
}

export function getCachedFigureBlob(userId: string, documentId: string, elementId: string, revisionId = 'active'): Blob | null {
  return figureImageLoader.cached(figureAssetKey(userId, documentId, elementId, revisionId));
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
  const cacheKey = `${userId}:${documentId}:${revisionId}`;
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
  const cacheKey = `${userId}:${documentId}:${revisionId}`;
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
  const cacheKey = `${userId}:${documentId}:${revisionId}`;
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
  const cacheKey = `${userId}:${documentId}:${revisionId}`;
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
      // Leave the other profile/status slots available for visible image requests.
      await fetchFigureMetadata(userId, documentId, revisionId).catch(() => null);
      await fetchOutlineData(userId, documentId, revisionId).catch(() => null);
      await fetchTableData(userId, documentId, revisionId).catch(() => null);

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
  const prefix = `${userId}:${documentId}:`;
  for (const cache of [figureMetadataCache, tableDataCache, outlineDataCache]) {
    for (const key of cache.keys()) if (key.startsWith(prefix)) cache.delete(key);
  }
  clearAssets(userId, documentId);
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
    clearAssets(userId);
  } else {
    figureMetadataCache.clear();
    tableDataCache.clear();
    outlineDataCache.clear();
    clearAssets();
  }
}

// Backwards compatibility alias
export const clearUserFigureCache = clearUserDocumentCache;
