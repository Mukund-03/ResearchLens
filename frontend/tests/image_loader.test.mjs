import test from 'node:test';
import assert from 'node:assert/strict';
import { loadTs } from './loadTs.mjs';

const { ImageLoader, IMAGE_LOADING, retryDelay, observeImage, imageKey } = loadTs('../src/cache/imageLoader.ts');
const tick = () => new Promise(resolve => setImmediate(resolve));
const blob = new Blob(['image'], { type: 'image/png' });
const failure = (status, retryAfter) => ({ response: { status, headers: { 'retry-after': retryAfter } } });

test('100 requests share three slots and FIFO queue; slots refill on completion', async () => {
  const pending = [];
  const loader = new ImageLoader((src, signal) => new Promise(resolve => pending.push({ src, signal, resolve })));
  const promises = Array.from({ length: 100 }, (_, i) => loader.load(String(i), String(i)));
  await tick(); assert.equal(pending.length, 3);
  let completed = 0;
  while (completed < 100) {
    const batch = pending.splice(0);
    assert.ok(batch.length <= 3);
    batch.forEach(p => p.resolve(blob)); completed += batch.length;
    await tick();
  }
  assert.equal((await Promise.all(promises)).length, 100);
  assert.equal(loader.stats.maxActive, 3); assert.equal(loader.stats.requests, 100);
});

test('shared subscribers and rerenders deduplicate without letting one unmount cancel another', async () => {
  let finish, signal;
  const loader = new ImageLoader((_src, s) => { signal = s; return new Promise(resolve => { finish = resolve; }); });
  const first = new AbortController(), second = new AbortController();
  const a = loader.load('same', 'url', first.signal).catch(e => e.name);
  const b = loader.load('same', 'url', second.signal);
  await tick(); first.abort(); assert.equal(signal.aborted, false);
  finish(blob); assert.equal(await a, 'AbortError'); assert.equal(await b, blob);
  assert.equal(await loader.load('same', 'url'), blob); assert.equal(loader.stats.requests, 1);
});

test('abandoned queued work never starts; last active subscriber cancels transport', async () => {
  const started = [];
  const loader = new ImageLoader((src, signal) => new Promise((_resolve, reject) => {
    started.push(src); signal.addEventListener('abort', () => reject({ code: 'ERR_CANCELED' }));
  }), 1);
  const a = new AbortController(), b = new AbortController();
  const p = loader.load('a', 'a', a.signal).catch(e => e.name);
  const q = loader.load('b', 'b', b.signal).catch(e => e.name);
  await tick(); b.abort(); a.abort();
  assert.equal(await p, 'AbortError'); assert.equal(await q, 'AbortError');
  await tick(); assert.deepEqual(started, ['a']);
});

test('StrictMode cleanup/remount before IO starts does not duplicate network requests', async () => {
  const loader = new ImageLoader(async () => blob);
  const a = new AbortController();
  const abandoned = loader.load('a', 'url', a.signal).catch(e => e.name);
  a.abort(); const current = loader.load('a', 'url');
  assert.equal(await abandoned, 'AbortError'); assert.equal(await current, blob);
  assert.equal(loader.stats.requests, 1);
});

test('cache isolation, LRU byte/entry limits, expiry and invalidation', async () => {
  const loader = new ImageLoader(async () => blob, 3, 10, 2, 30);
  const a = imageKey('u1', 'd', 'r1', 'e'), b = imageKey('u2', 'd', 'r1', 'e'), c = imageKey('u1', 'd', 'r2', 'e');
  await loader.load(a, 'a'); await loader.load(b, 'b'); await loader.load(c, 'c');
  assert.equal(loader.cached(a), null); assert.equal(loader.cached(b), blob);
  loader.clear(k => JSON.parse(k)[0] === 'u2'); assert.equal(loader.cached(b), null);
  await new Promise(resolve => setTimeout(resolve, 35)); assert.equal(loader.cached(c), null);
});

test('document/user invalidation cannot let late responses repopulate cache', async () => {
  let resolve;
  const loader = new ImageLoader(() => new Promise(r => { resolve = r; }));
  const pending = loader.load('a', 'url').catch(e => e.name);
  await tick(); loader.clear(); resolve(blob);
  assert.equal(await pending, 'AbortError'); await tick(); assert.equal(loader.cached('a'), null);
});

test('429 respects delta seconds and HTTP-date, with bounded exponential jitter', () => {
  assert.equal(retryDelay(failure(429, '5'), 0, () => 0), 5000);
  assert.equal(retryDelay(failure(503, 'Thu, 01 Jan 1970 00:00:05 GMT'), 0, () => 0, 0), 5000);
  assert.equal(retryDelay(failure(429, '999999'), 0), null);
  for (let attempt = 0; attempt < 8; attempt++) {
    const low = retryDelay(failure(500), attempt, () => 0), high = retryDelay(failure(500), attempt, () => 1);
    assert.ok(low <= high && high <= IMAGE_LOADING.maxBackoffMs + 500);
    assert.equal(low, Math.min(15_000, 750 * 2 ** attempt));
  }
});

test('permanent failures, cancellations and programming errors are never retried', async () => {
  for (const status of [400, 401, 403, 404, 409, 422]) {
    const loader = new ImageLoader(async () => { throw failure(status); });
    await assert.rejects(loader.load('a', 'url')); assert.equal(loader.stats.requests, 1);
    assert.equal(retryDelay(failure(status), 0), null);
  }
  assert.equal(retryDelay(new Error('bug'), 0), null);
  assert.equal(retryDelay({ code: 'ERR_CANCELED' }, 0), null);
  assert.ok(retryDelay({ code: 'ERR_NETWORK' }, 0) >= 750);
});

test('long Retry-After stops queued requests instead of retrying before the server allows', async () => {
  const loader = new ImageLoader(async () => { throw failure(429, '3600'); }, 1);
  await Promise.all([assert.rejects(loader.load('a','a')),assert.rejects(loader.load('b','b'))]);
  assert.equal(loader.stats.requests, 1);
  await assert.rejects(loader.load('manual','manual')); assert.equal(loader.stats.requests, 1);
});

test('bounded retries, shared 429 cooldown and explicit retry after exhaustion', async () => {
  const original = IMAGE_LOADING.baseDelayMs; IMAGE_LOADING.baseDelayMs = 1;
  const random = Math.random; Math.random = () => 0;
  try {
    let fails = true;
    const loader = new ImageLoader(async () => { if (fails) throw failure(429, '0.01'); return blob; }, 1);
    await assert.rejects(loader.load('a', 'url'));
    assert.equal(loader.stats.requests, 4); assert.equal(loader.stats.retries, 3);
    assert.equal(loader.cached('a'), null); fails = false;
    assert.equal(await loader.load('a', 'url'), blob);
  } finally { IMAGE_LOADING.baseDelayMs = original; Math.random = random; }
});

test('lazy observer does not fetch before viewport approach and disconnects on visibility/unmount', () => {
  let callback, observed = 0, disconnected = 0, visible = 0;
  const old = globalThis.IntersectionObserver;
  globalThis.IntersectionObserver = class {
    constructor(cb, options) { callback = cb; assert.equal(options.rootMargin, '400px 0px'); }
    observe() { observed++; } disconnect() { disconnected++; }
  };
  try {
    const stop = observeImage({}, () => visible++);
    assert.equal(observed, 1); assert.equal(visible, 0);
    callback([{ isIntersecting: false }]); assert.equal(visible, 0);
    callback([{ isIntersecting: true }]); assert.equal(visible, 1);
    stop(); assert.equal(disconnected, 2);
  } finally { globalThis.IntersectionObserver = old; }
});

test('both cache facades share the same image loader and document invalidation', async () => {
  let calls = 0;
  const client = { apiClient: { get: async () => { calls++; return { data: blob }; } } };
  const modules = new Map();
  const figures = loadTs('../src/cache/figureCache.ts', { '../api/client': client }, modules);
  const documents = loadTs('../src/cache/documentCache.ts', { '../api/client': client }, modules);
  await Promise.all([figures.fetchFigureAssetBlob('u', 'd', 'e', 'url'), documents.fetchFigureAssetBlob('u', 'd', 'e', 'url')]);
  assert.equal(calls, 1); documents.invalidateDocumentCache('u', 'd');
  assert.equal(figures.getCachedFigureBlob('u', 'd', 'e'), null);
});

test('background prefetch requests only metadata and leaves profile capacity for visible images', async () => {
  let active=0, maximum=0, images=0;
  const order=[];
  const metadata = (kind,result) => async () => {
    order.push(kind); active++; maximum=Math.max(maximum,active);
    await new Promise(resolve=>setTimeout(resolve,2)); active--; return result;
  };
  const client={getDocumentFigures:metadata('figures',{figures:[{element_id:'e',has_image:true,image_url:'url'}],count:1}),
    getDocumentOutline:metadata('outline',{outline:[]}),getDocumentTables:metadata('tables',{tables:[],count:0}),
    apiClient:{get:async()=>{images++;return {data:blob};}}};
  const cache=loadTs('../src/cache/documentCache.ts',{'../api/client':client});
  cache.prefetchDocumentAssets('u','d','revision');
  await new Promise(resolve=>setTimeout(resolve,140));
  assert.deepEqual(order,['figures','outline','tables']); assert.equal(maximum,1); assert.equal(images,0);
});

test('blocked browser disk storage does not prevent image-cache invalidation', () => {
  const old=globalThis.indexedDB;
  globalThis.indexedDB={deleteDatabase:()=>{throw new Error('Storage unavailable');}};
  try {
    const cache=loadTs('../src/cache/figureCache.ts',{'../api/client':{}});
    assert.doesNotThrow(()=>cache.clearUserDocumentCache('u'));
  } finally { globalThis.indexedDB=old; }
});
