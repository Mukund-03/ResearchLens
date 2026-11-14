/** Session-only binary cache and subscriber-aware queue shared by all private figure views. */
export const IMAGE_LOADING = {
  concurrency: 3, maxRetries: 3, baseDelayMs: 750, maxBackoffMs: 15_000,
  maxRetryAfterMs: 120_000, maxEntries: 128, maxBytes: 64 * 1024 * 1024,
  ttlMs: 5 * 60_000, rootMargin: '400px 0px',
};

type ImageFailure = { code?: string; response?: { status: number; headers?: Record<string, unknown> } };
type Transport = (src: string, signal: AbortSignal) => Promise<Blob>;
type Subscriber = { resolve: (blob: Blob) => void; reject: (error: unknown) => void; cleanup: () => void };
type Job = { key: string; src: string; controller: AbortController; subscribers: Set<Subscriber>;
  attempts: number; readyAt: number; active: boolean };

function retryAfterMs(error: unknown, now: number): number | undefined {
  const value = (error as ImageFailure)?.response?.headers?.['retry-after'];
  if (typeof value !== 'string' && typeof value !== 'number') return undefined;
  const seconds = Number(value);
  const delay = String(value).trim() && Number.isFinite(seconds)
    ? Math.max(0, seconds * 1000) : Math.max(0, Date.parse(String(value)) - now);
  return Number.isFinite(delay) ? Number(delay) : undefined;
}

export function retryDelay(error: unknown, attempt: number, random = Math.random, now = Date.now()): number | null {
  const e = error as ImageFailure;
  if (e?.code === 'ERR_CANCELED') return null;
  const status = e?.response?.status;
  if (status !== undefined && ![408, 429, 500, 502, 503, 504].includes(status)) return null;
  // An error with no response is retryable only when it is a transport failure.
  if (status === undefined && !['ERR_NETWORK', 'ECONNABORTED', 'ETIMEDOUT'].includes(e?.code || '')) return null;
  const retryAfter = retryAfterMs(error, now);
  // Never retry earlier than a long Retry-After; require manual retry instead.
  if (retryAfter !== undefined && retryAfter > IMAGE_LOADING.maxRetryAfterMs) return null;
  const backoff = Math.min(IMAGE_LOADING.maxBackoffMs, IMAGE_LOADING.baseDelayMs * 2 ** attempt);
  const jitter = Math.max(0, Math.min(1, random())) * Math.min(500, backoff / 2);
  return Math.max(retryAfter ?? 0, backoff) + jitter;
}

export function observeImage(element: Element, visible: () => void): () => void {
  if (typeof IntersectionObserver === 'undefined') { visible(); return () => {}; }
  const observer = new IntersectionObserver(entries => {
    if (entries.some(e => e.isIntersecting)) { observer.disconnect(); visible(); }
  }, { rootMargin: IMAGE_LOADING.rootMargin });
  observer.observe(element);
  return () => observer.disconnect();
}

export function imageKey(user: string, document: string, revision: string, element: string): string {
  return JSON.stringify([user, document, revision, element]);
}

export class ImageLoader {
  private jobs = new Map<string, Job>();
  private cache = new Map<string, { blob: Blob; expires: number }>();
  private bytes = 0;
  private active = 0;
  private cooldown = 0;
  private cooldownError: unknown;
  private timer?: ReturnType<typeof setTimeout>;
  readonly stats = { requests: 0, retries: 0, rateLimited: 0, cacheHits: 0, joined: 0, maxActive: 0 };
  private transport: Transport;
  private limit: number;
  private cacheBytes: number;
  private cacheEntries: number;
  private ttl: number;

  constructor(transport: Transport, limit = IMAGE_LOADING.concurrency,
    cacheBytes = IMAGE_LOADING.maxBytes, cacheEntries = IMAGE_LOADING.maxEntries,
    ttl = IMAGE_LOADING.ttlMs) {
    if (!Number.isInteger(limit) || limit < 1) throw new Error('Invalid image concurrency');
    this.transport = transport; this.limit = limit; this.cacheBytes = cacheBytes;
    this.cacheEntries = cacheEntries; this.ttl = ttl;
  }

  cached(key: string): Blob | null {
    this.prune();
    const hit = this.cache.get(key);
    if (!hit) return null;
    this.cache.delete(key); this.cache.set(key, hit); // LRU
    return hit.blob;
  }

  load(key: string, src: string, signal?: AbortSignal): Promise<Blob> {
    if (signal?.aborted) return Promise.reject(new DOMException('Cancelled', 'AbortError'));
    const hit = this.cached(key);
    if (hit) { this.stats.cacheHits++; return Promise.resolve(hit); }
    if (this.cooldown - Date.now() > IMAGE_LOADING.maxRetryAfterMs) return Promise.reject(this.cooldownError);
    let job = this.jobs.get(key);
    if (job) {
      if (job.src !== src) return Promise.reject(new Error('Image identity conflict'));
      this.stats.joined++;
    } else {
      job = { key, src, controller: new AbortController(), subscribers: new Set(), attempts: 0, readyAt: 0, active: false };
      this.jobs.set(key, job);
    }
    const current = job;
    return new Promise((resolve, reject) => {
      const abort = () => {
        current.subscribers.delete(subscriber); subscriber.cleanup();
        reject(new DOMException('Cancelled', 'AbortError'));
        if (!current.subscribers.size) {
          current.controller.abort();
          if (this.jobs.get(key) === current) this.jobs.delete(key);
          this.pump();
        }
      };
      const subscriber: Subscriber = { resolve, reject, cleanup: () => signal?.removeEventListener('abort', abort) };
      current.subscribers.add(subscriber);
      signal?.addEventListener('abort', abort, { once: true });
      // Allows StrictMode's mount/cleanup/remount to settle before starting IO.
      queueMicrotask(() => this.pump());
    });
  }

  clear(matches: (key: string) => boolean = () => true): void {
    for (const [key, value] of this.cache) if (matches(key)) {
      this.bytes -= value.blob.size; this.cache.delete(key);
    }
    for (const [key, job] of this.jobs) if (matches(key)) {
      job.controller.abort(); this.finish(job, undefined, new DOMException('Cancelled', 'AbortError'));
    }
    this.pump();
  }

  forget(key: string): void {
    const hit = this.cache.get(key);
    if (hit) { this.bytes -= hit.blob.size; this.cache.delete(key); }
  }

  private prune(): void {
    const now = Date.now();
    for (const [key, value] of this.cache) if (value.expires <= now) {
      this.bytes -= value.blob.size; this.cache.delete(key);
    }
    while (this.bytes > this.cacheBytes || this.cache.size > this.cacheEntries) {
      const first = this.cache.entries().next().value;
      if (!first) break;
      this.bytes -= first[1].blob.size; this.cache.delete(first[0]);
    }
  }

  private finish(job: Job, blob?: Blob, error?: unknown): void {
    if (this.jobs.get(job.key) === job) this.jobs.delete(job.key);
    for (const s of job.subscribers) { s.cleanup(); if (blob) s.resolve(blob); else s.reject(error); }
    job.subscribers.clear();
  }

  private pump(): void {
    if (this.timer) { clearTimeout(this.timer); this.timer = undefined; }
    const now = Date.now();
    let next = Infinity;
    for (const job of this.jobs.values()) {
      if (job.active || !job.subscribers.size) continue;
      if (this.cooldown - now > IMAGE_LOADING.maxRetryAfterMs) {
        this.finish(job, undefined, this.cooldownError); continue;
      }
      const ready = Math.max(job.readyAt, this.cooldown);
      if (ready > now) { next = Math.min(next, ready); continue; }
      if (this.active >= this.limit) break;
      job.active = true; this.active++; this.stats.requests++;
      this.stats.maxActive = Math.max(this.stats.maxActive, this.active);
      void this.execute(job);
    }
    if (next < Infinity) this.timer = setTimeout(() => this.pump(), Math.max(1, next - now));
  }

  private async execute(job: Job): Promise<void> {
    try {
      const blob = await this.transport(job.src, job.controller.signal);
      if (!job.controller.signal.aborted && job.subscribers.size) {
        if (blob.size <= this.cacheBytes) {
          this.cache.set(job.key, { blob, expires: Date.now() + this.ttl }); this.bytes += blob.size; this.prune();
        }
        this.finish(job, blob);
      }
    } catch (error) {
      const limited = (error as ImageFailure)?.response?.status === 429;
      if (limited) this.stats.rateLimited++;
      const delay = retryDelay(error, job.attempts);
      if (limited) {
        this.cooldownError = error;
        this.cooldown = Math.max(this.cooldown, Date.now() + (retryAfterMs(error, Date.now()) ?? delay ?? IMAGE_LOADING.baseDelayMs));
      }
      if (!job.controller.signal.aborted && job.subscribers.size && job.attempts < IMAGE_LOADING.maxRetries && delay !== null) {
        job.attempts++; this.stats.retries++; job.readyAt = Date.now() + delay;
        if (limited) this.cooldown = Math.max(this.cooldown, job.readyAt);
      } else this.finish(job, undefined, error);
    } finally {
      job.active = false; this.active--; this.pump();
    }
  }
}
