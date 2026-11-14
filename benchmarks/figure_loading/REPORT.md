# Figure-image loading fix — 2026-11-14

## Outcome and acceptance boundary

Implemented shared, lazy, bounded figure loading with safe caching, automatic transient retries and an explicit manual retry state. Targeted backend admission no longer charges images to metadata reads or their two-slot profile/status allocation. Authentication checks, document ownership, deletion locks and private Storage remain enforced.

The relevant automated checks pass. A real READY paper containing 40 extracted figures was inspected and exported read-only; its PNGs verify successfully. Isolated HTTP tests loaded those 40 figures and a 100-image stress case without 429s or duplicated downloads. **Live authenticated browser scrolling/paint is not certified**: browser access was unavailable and native automation stopped because it could not verify the current browser URL. No deployment occurred.

## Diagnosis and evidence

| Finding | Evidence type | Details |
|---|---|---|
| Shared read admission rejected image bursts | Repository + pre-change HTTP reproduction | `@bounded("read")`, global 6/per-user 3; fourth concurrent read returns local 429, `Operation capacity exceeded. Retry shortly.`, `Retry-After: 5` |
| Fresh-profile admission could reject even three images | Repository + integration test | Cached Auth principals still perform a fresh profile read through `run_work("status")`, globally 4/per-user 2. The fix verifies all three image requests still check profiles |
| Generic HTTP ceiling also exists | Repository | `InputLimits`: 64 concurrent ordinary HTTP requests; overload can return 429 with `Server busy. Retry shortly.`; unchanged |
| Global work exhaustion differs | Repository | Eight shared executor slots; global operation exhaustion returns 503 with `Retry-After: 5`; unchanged |
| Network lazy loading was ineffective | Repository | The old component's effect fetched immediately; native `loading="lazy"` appeared only after the Blob download |
| Duplicate competing download paths existed | Repository | Independent caches in `figureCache.ts` and `documentCache.ts`; all mounted images fetched and background code also downloaded every image |
| Cache/retry defects prolonged failures | Repository | Revision missing from asset key; unbounded Blob maps/IndexedDB; first subscriber owned cancellation; no automatic retries; gallery unmounted failed image components |
| Downloads could lengthen admission occupancy | Repository + live Storage timing | New HTTP client per request; document `FOR UPDATE` storage lock held throughout the download; cold/network reads occupy slots longer |
| Supabase did not explain the reproduced local 429 | Repository + live samples | Old Storage adapter mapped upstream failures including 429 to generic 503. All 43 live image GETs in this inspection/export succeeded |

Pre-change 100 concurrent requests against the actual ASGI endpoint, with mocked Auth/150ms Storage work, produced **3 HTTP 200 and 97 HTTP 429**. `before.json` contains the exact response bodies, headers and timings. The supplied original live failing response body/header capture was unavailable, so a separate gateway/upstream incident cannot be ruled out for every historical log line.

## Supabase investigation

Official [Storage error documentation](https://supabase.com/docs/guides/storage/debugging/error-codes) explicitly describes legacy Storage 429 when concurrent clients exhaust the pooler's `max_clients`, and `SlowDown` throttling as 503. Supabase therefore has relevant resource/throttling limits; there is no claim of unlimited Storage requests.

The actual `research-assets` bucket configuration was read via its authenticated administration API: **private**, **10,000,000-byte file limit**, **image/png only**. Three sampled authenticated-object responses were 200 with `Cache-Control: private, no-cache`, `CF-Cache-Status: HIT`, and no Retry-After. These were operator-credential reads, not browser user-token/RLS acceptance tests. No bucket, policy, pooler or plan setting was changed.

The current dashboard plan, pooler `max_clients`, current organization egress utilization and historical Storage error logs were not accessible. [Storage bandwidth documentation](https://supabase.com/docs/guides/storage/serving/bandwidth) currently lists Free organization allowances of 5GB cached plus 5GB uncached; that is a plan allowance, not evidence of a per-second request quota or this project's subscribed plan. [Auth limits](https://supabase.com/docs/guides/auth/rate-limits) govern authentication endpoints separately. Existing token verification/single-flight caching and fresh profile authorization were preserved.

Private authenticated-object delivery remains consistent with [Supabase serving documentation](https://supabase.com/docs/guides/storage/serving/downloads). Browser/server caches reduce repeat downloads without signed URLs, public buckets, a new CDN or another service. [Supabase optimization guidance](https://supabase.com/docs/guides/storage/production/scaling) supports reducing repeat asset transfers; shared HTTP caching was deliberately not enabled for these private endpoints.

## Frontend changes

- One `ImageLoader` instance is shared by gallery, structured reader, combined view and enlarged previews, including both cache facades. The internal concurrency is **3**; pending work is queued.
- IntersectionObserver uses a **400px vertical root margin**. Figures far outside the viewport do not request image bytes. Explicit enlargement loads eagerly. Unsupported observers use the same bounded queue.
- Keys include **user/document/revision/element**. The workspace propagates actual active revision IDs; requests bind that revision explicitly. A changed identity immediately hides previous URLs before effects run.
- Successful Blobs use a **64MiB / 128-entry / five-minute LRU session cache**. Old revision-less IndexedDB data is retired; failures are not cached. Browser storage denial cannot block invalidation. Document deletion and logout invalidate the shared image loader.
- Subscribers share inflight work. One unmount does not abort another consumer; the last subscriber cancels queued/active client work. StrictMode cleanup/remount before IO starts does not duplicate the request. Object URLs belong to component effects and are revoked on cleanup.
- Automatic retries: at most **three retries after the first attempt** for 408/429, selected transient 5xx and recognized network/timeouts. No repeated 401/403/404 or other permanent failures. Retry-After supports seconds and HTTP dates; otherwise exponential delay starts at **750ms**, caps at **15s**, and adds at most **500ms jitter**. 429 creates a shared queue cooldown. Retry-After beyond the two-minute automatic-wait bound stops automatic work without sending requests early.
- Failed previews offer **Retry image** directly. Stable inline/expanded preview heights, skeletons, spinners and contained image dimensions avoid loading-driven height changes. Existing colors, cards and captions are retained.
- Background prefetch now fetches only metadata, sequentially, leaving status capacity available for visible images; it never prefetches the entire image list. Existing test assertions were retained; their TS loaders now resolve local module graphs/singletons.

## Backend policy and efficiency

| Admission/resource | Policy after change |
|---|---|
| Figure work | 3 globally / 3 per user; within the unchanged shared total of 8 |
| Fresh figure profile checks | 3 globally / 3 per user; within the unchanged reserved status total/executor of 4 |
| Ordinary reads/status | Read 6/3, status 4/2, unchanged |
| Figure minute request budget | 180 per user / 360 globally; separate from upload, ingestion, retrieval and generation quotas |
| Deployment topology | Dockerfile explicitly uses one Uvicorn worker; counters/cache are process-local, consistent with existing admission architecture |
| Server asset cache | 32MiB / 128 entries / 120-second TTL, keyed by user/document/revision/element/SHA-256 |
| Storage transport | One reusable, thread-safe figure client per runtime; credentials/timeouts supplied per request; up to 4 transport connections, figure work limited to 3 |

The image minute budget admits 100 initial image reads plus 80 retries/reopens per minute before throttling. It protects fast repeat reads as well as slow requests; it is not a raised global API quota. Deploying multiple workers/instances requires a matching distributed gateway limiter, as already required by the existing architecture. This change does not claim process-local counters are distributed.

Every image request still runs normal authentication and fresh account checks. The read adapter checks ownership, locks document storage, selects only active READY picture elements, checks any requested revision, and validates bucket/key/MIME/size/hash metadata. Bytes must match stored size and SHA-256 before caching. Cache hits repeat authorization/active-revision/metadata checks and retain the deletion lock. No schema or lock semantics were weakened. The lock still serializes cold downloads for a given document and consumes a database connection while Storage is read; this remains a latency limitation under slow upstream service.

The admission middleware only selects the profile-work allocation for figure GET paths; **`src/api/auth.py` is unchanged**. It does not cache profiles, skip checks, grant authority, or enlarge the status executor.

Image-specific 429 codes distinguish `figure_capacity_exceeded`, `figure_rate_limited` and upstream `storage_rate_limited`. Retry-After is supplied on local admission failures and safely propagated for upstream figure throttling. Permanent upstream 4xx are preserved with generic messages; upstream transient failures stay controlled 503. Client traces/keys/provider bodies are not exposed. CORS exposes Retry-After and Server-Timing. Server-Timing measures total figure-read work; safe Storage events record duration and status category without document text or storage paths.

## Measurements

The selected live READY paper was **Systematic and Critical Review of RSA Based Public Key Cryptographic Schemes: Past and Present Status**, document `dd4d12b4-b9d5-440e-926f-57cafe3ecc06`, revision `c5af7acf-6c9e-4759-84ca-c32f9a9c971d`. Its 40 PNGs total **513,327 bytes**; all hashes and PIL image verification passed. The 100 case repeats these bytes under distinct fixture IDs; it is not presented as a second real 100-figure paper.

| Measurement | Before, 100-request burst | After, 40 real images | After, 100-image stress |
|---|---:|---:|---:|
| Client request concurrency | 100 offered | 3 maximum | 3 maximum |
| Successful image requests | 3 | 40 | 100 |
| HTTP 429 | 97 | 0 | 0 |
| Duplicate HTTP downloads | Not measured | 0 | 0 |
| Automatic retries | None available | 0 | 0 |
| Requests on complete remount | Not measured | 0 | 0 |
| First received Blob | Not measured | 166ms | 171ms |
| All progressively eligible Blobs received | 97 failed | 3.27s | 8.09s |
| Average / p95 HTTP latency | See raw before results | 167 / 173ms | 164 / 173ms |
| Average / p95 four-card batch | Not measured | 327 / 338ms | 324 / 340ms |
| Average backend work | 150ms configured delay | 152ms | 152ms |

These are **isolated loopback HTTP measurements**, with mocked authorization/storage delay and simulated viewport batches. They are not browser first-paint measurements or live end-to-end timings. The separate post-change 100-request endpoint run with concurrency 3 succeeded 100/100 in 5.38s; `after.json` stores every response. One hundred simultaneous abusive requests would still be throttled by design.

Live Storage measurements are separate: three samples took **1,155 / 712 / 741ms**; the subsequent 40-image sequential export averaged **762ms** per object. Connection reuse is enabled in the export, but no paired old-client/new-client live benchmark was performed, so no numerical speedup is attributed to pooling. The export made 40 GETs and the initial samples made 3 GETs, transferring **520,765 image bytes**, plus one small bucket-configuration GET. There were zero Storage 429s in these 43 image requests. No Jina/Groq, upload, reprocessing, or embedding calls were made by this investigation/fixture. Existing backend tests use provider mocks; parser tests may contact HuggingFace metadata for already cached models.

## Validation and remaining limits

- Focused backend figure tests: **12 passed**, covering admission, retained fresh profile checks, ownership/element/revision validation, warm-cache deletion/supersession, private upstream failures, headers, cache bounds and credential isolation.
- Full backend suite: **434 tests ran, OK, one platform skip**. An earlier Windows sandbox run denied temporary directories; another run intermittently failed initializing the disposable SQL cluster. The final unrestricted run completed successfully without changing tests or application configuration.
- Frontend suite: **63 tests passed**, including queue, cache, cancellation, StrictMode, viewport gating, bounded Retry-After/backoff, permanent errors, manual retry, identity changes, URL cleanup and sequential metadata prefetch.
- Frontend production build passed. The pre-existing bundle-size warning remains.
- Git diff/whitespace review found no unrelated task edits. Existing uncommitted hybrid changes were preserved. Authentication source, parsing/ingestion/chunking/retrieval/embedding implementation, database schemas/migrations/RLS, Storage policies/configuration and original dense benchmark artifacts were not changed by this task. Existing migrations were exercised only by the disposable SQL test fixture.
- No service subscription, external search provider, dependency, commit, push or deployment was introduced. Added caching uses bounded existing CPU/RAM and reduces repeated Storage egress; no extra monthly service was provisioned.
- Actual browser scrolling, first painted image time, visual layout and user-token Supabase end-to-end loading remain the acceptance gap. The local browser fixture and execution instructions are available in `README.md`.

## File inventory

Modified application files: `src/api/execution.py`, `src/api/main.py`, `src/api/routers/documents.py`, `src/cloud/repository.py`, `src/cloud/runtime.py`, `src/cloud/storage.py`, `frontend/src/cache/figureCache.ts`, `frontend/src/cache/documentCache.ts`, `frontend/src/components/PrivateImage.tsx`, `frontend/src/components/workspace/FiguresView.tsx`, `frontend/src/components/workspace/StructuredReaderView.tsx`, `frontend/src/components/workspace/TablesFiguresView.tsx`, `frontend/src/pages/WorkspacePage.tsx`.

Modified existing tests: `frontend/tests/figure_cache.test.mjs`, `frontend/tests/document_cache.test.mjs`, `frontend/tests/views_resilience.test.mjs` (shared TS module loading infrastructure only; existing assertions preserved). `ARCHITECTURE.md` received an appended description of this image path.

Created application/test files: `src/cloud/figure_assets.py`, `tests/test_figure_images.py`, `frontend/src/cache/imageLoader.ts`, `frontend/tests/image_loader.test.mjs`, `frontend/tests/private_image.test.mjs`, `frontend/tests/loadTs.mjs`, `frontend/tests/fixtures/figure-loading.html`, `frontend/tests/fixtures/figure-loading.tsx`.

All investigation scripts, raw measurements, reports, 43 PNG exports and corpus/bucket metadata live under `benchmarks/figure_loading/`. `file_inventory.json` enumerates their exact paths, including ignored private exports, and lists generated test/build log files separately. None of the preceding hybrid baseline files belongs to this change.
