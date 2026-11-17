# ResearchLens System Architecture

## RAG Guardrails Phase 2 boundaries — 2026-11-12

The supported Supabase architecture remains authoritative. Uploads are streamed under an ASGI body/file deadline and the existing 50,000,000-byte limit, then structurally preflighted in a keyless native child before atomic database admission. The durable worker alone parses and indexes jobs; database leases, fencing and immutable checkpoints remain the coordination system. The forward-only Phase 2 migration corrects retry admission, upload-failure cleanup and explicit transitions without widening RLS.

`src/api/execution.py` bounds expensive work with eight execution slots, per-operation/per-user caps, a 120-second operation budget, four reserved authentication/status slots and 16 SSE subscriptions (two per user). Cancellation retains capacity until an abandoned thread actually exits. PostgreSQL statement/lock/pool timeouts remain enforced. SSE polling runs off the event loop; the legacy/test thread bridge coalesces bounded queues on their owning loop. Application rate limits are per process; multiple API instances require matching gateway limits.

`src/provider_policy.py` owns Jina/Groq retry deadlines, jitter and bounded numeric/date Retry-After. OpenAI SDK retries are disabled. Socket reads/writes recompute the remaining operation budget, including slow streaming responses; DNS must have a bounded host resolver. Models/tasks/ranking remain unchanged.

The parser supervisor applies wall-time, aggregate Windows Job Object budgets and Linux resource limits. Linux additionally requires working seccomp and Landlock; unsupported isolation fails closed. Windows native filesystem/egress confinement requires an operator-provisioned restricted account/firewall/container. Staging, pages, dimensions, render pixels, artifacts and asset paths are bounded. Model caches are read-only/offline and parser credentials are filtered. No Linux/container or production verification is claimed here.

Operational events retain bounded metadata and safe codes. Ordinary searches default to no evaluation content recording; explicit evaluations remain owner-private research data. Existing 90-day usage retention is preserved; evaluations/documents receive no new automatic deletion policy. See [PHASE2_REPORT.md](PHASE2_REPORT.md) for the individual audit, tests and manual prerequisites.

## Supabase transition — implementation in progress

The approved fresh-start backend uses the `researchlens` PostgreSQL schema and private Storage, with Supabase Auth as the only credential/email authority. `src/cloud/` contains the restricted database boundary; normal connections must authenticate as `researchlens_api`, not a database owner. Writes are fixed-purpose functions deriving ownership from transaction-local verified identity. ADMIN grants analytics access only; document RLS remains owner-scoped.

Migration files are under `supabase/migrations/`. No HNSW search, legacy importer, or local-data fallback is part of the new application. Exact NumPy retrieval and domain provenance remain the compatibility boundary. Runtime integration and operational verification are ongoing; older architecture sections below describe the pre-migration application until updated.

The source integration now includes a request-scoped `CloudState`, native Auth verification and fresh profiles, private Storage adapters, a single PostgreSQL-claimed worker with fenced leases, persisted domain/vector codecs, owner-scoped evaluations and ADMIN-only usage analytics. Account deletion revokes access before asynchronous Storage/application/Auth cleanup. React protects all workspace routes and fetches private images/downloads/progress with authenticated requests. `SUPABASE_SETUP.md` describes the actual runtime and manual configuration; `PROGRESS.md` lists verification evidence and exact resume steps. Source/mocked-test completion does not establish live ownership, OAuth, deletion-race or deployment acceptance.

Cloud chunk serialization adds consecutive zero-based `position` metadata in the canonical chunker's list order; the domain `TextChunk` dictionary, embedding input and manifest remain unchanged. Worker admission and persisted decoding reject incomplete/reordered ordinals. The existing SQL NOT NULL/unique constraints, transactional parse checkpoint, fenced leases and bounded retry semantics remain authoritative. A real uploaded-paper retry now passed parsing, Jina vectors, READY publication and index reload; browser workflow and broader ownership/recovery acceptance remain pending.

The 2026-11-10 continuation keeps one persistent Supabase JS PKCE client as session authority. It automatically exchanges callback codes; React waits for SDK initialization and backend `/api/me` validation before entering the workspace. Provider redirects use exact allowlisted paths and a safe return destination in tab storage. FastAPI asks native Auth to verify the access token, then loads the active profile through a threadpool-backed restricted transaction; no Google token or decoded unsigned claim authorizes a user.

Server configuration loads the explicit project-root `.env` with host-environment precedence. Hosted Supabase verified PostgreSQL connections use the shipped public CA only when the operator supplied no CA; explicit `sslrootcert`/`PGSSLROOTCERT` and TLS mode remain authoritative. Connection/pool errors are sanitized before retry logging. `/api/health` is liveness, while `/api/ready` checks current configuration and restricted database connectivity. The parser uses `src/pdf_images.py` without importing API modules and cannot reload dotenv secrets in its filtered subprocess environment.

Both runtime logins, the schema/bucket configuration, an existing Google USER profile, running local readiness and one complete cloud-worker ingestion/index reload are now verified. Browser Auth/workflow, real query/Groq, multi-user ownership/recovery and the Linux deployment environment remain pending. [SUPABASE_STATUS.md](SUPABASE_STATUS.md) records the current functionality-by-functionality acceptance boundary.


## 1. Architectural Overview

ResearchLens separates presentation, authenticated API orchestration, durable ingestion and core document processing. Downstream components consume normalized domain models rather than raw parser internals or third-party SDK objects.

```text
React 19 + Vite + TypeScript + Tailwind CSS
    | authenticated REST / SSE
FastAPI + native Supabase Auth validation + current profile checks
    | restricted transactions with owner identity and RLS
Supabase PostgreSQL + pgvector + private PDF/asset Storage
    | durable jobs, leases, immutable revisions and validated checkpoints
Independent ingestion worker
    | isolated Docling / PyPDFium2 -> normalized domain models
    | layout-aware chunking -> Jina passage embeddings (1024 dimensions)
    +-> PostgreSQL revision chunks and vectors

Authorized document vectors + Jina query embedding
    -> existing exact NumPy cosine / section-aware ranking
    -> Groq openai/gpt-oss-20b -> citation/evidence validation -> React
```

`src/cloud/` owns the supported repository, storage and worker lifecycle. The shared `src/api/state.py`, `LocalVectorStore` and `EvaluationStore` utilities remain available for isolated offline tests and local research tooling; the supported API never restores local prototype records.

---

## 2. Component Subsystems

### Ingestion & Parsing Subsystem (`src/parser.py`, `src/extractor.py`)
- **`DoclingParser`**: Parses PDF bytes using `PyPdfiumDocumentBackend` to correctly handle ligature decoding and structural detection.
- **`build_parsed_document`**: Normalizes Docling extraction into domain models.
- **`normalize_page1_frontmatter_reading_order`**: Traverses Page 1 frontmatter across both columns before proceeding down individual text columns.

### Domain Model Layer (`src/models.py`)
- **`ParsedDocument`**: Canonical document representation with metadata, structural elements, and page provenance.
- **`DocumentElement`**: Individual structural components (paragraphs, section headers, tables, figures, formulas) with bounding boxes and page numbers.
- **`TextChunk`**: Semantic text chunk with section heading metadata and stable identifier.
- **`RetrievedPassage`**: Search result with cosine similarity, ranking score, and page provenance.
- **`GeneratedAnswer` & `GroundedCitation`**: Grounded answers paired with application-verified citation markers (`[1]`, `[2]`).

### Semantic Chunking (`src/chunker.py`)
- **`LayoutAwareChunker`**: Partitions documents into 40–500 token passages. Halts at section headers so content from different sections is never blended. Cleans out recurring headers, footers, duplicate figure captions, and split publication metadata stamps.
- Prefixes active section headings to chunk text for contextualized embedding generation (`TextChunk.get_embedding_text()`).

### Dense Embedding Layer (`src/embeddings.py`)
- **`EmbeddingService` (ABC)**: Common abstract contract for embedding engines.
- **`JinaEmbeddingService` (Sole Provider)**:
  - Model: `jina-embeddings-v5-text-small` (677M parameters, 1024-dimensional normalized embeddings).
  - Synchronous API: `POST https://api.jina.ai/v1/embeddings`.
  - Task configuration: `task="retrieval.passage"` for document chunks; `task="retrieval.query"` for search queries.
  - Rate limiting & budgeting: Default 100 RPM / 100,000 TPM, 30,000 batch tokens and 1,000 inputs. The durable worker retains 75 RPM / 75,000 TPM; API query embedding retains 25 RPM / 25,000 TPM, 20,000 batch tokens and 50 inputs.
  - Missing credentials, rejected responses and exhausted upstream retries produce controlled, visible errors. There is no embedding provider fallback.
- **`RollingWindowRateLimiter`**: Thread-safe rolling 60-second window RPM/TPM pacing. Worker and API limiters are process-local; `src/provider_policy.py` owns bounded retries, `Retry-After` parsing and jitter.

### Vector Storage & Caching Layer (`src/cloud/`, `src/storage.py`)
- **Supported runtime**: Supabase PostgreSQL + pgvector stores owner-scoped chunks and 1024-dimensional vectors under immutable document revisions. The durable worker alone claims ingestion jobs and checkpoints validated batches. Private Storage retains PDFs and extracted assets; existing Auth/RLS, fencing and cleanup rules remain authoritative.
- **`LocalVectorStore`**: Shared cache-key/integrity utilities and local storage for isolated tests and research tooling. The supported cloud runtime does not restore local prototype data.
- **Composite SHA-256 Cache Keys**:
  $$\text{Key} = \text{SHA-256}(\text{DocHash} \mathbin{\Vert} \text{ConfigHash} \mathbin{\Vert} \text{ModelName} \mathbin{\Vert} \text{Dimension} \mathbin{\Vert} \text{Version})$$
  Ensures that incompatible embedding metadata or chunking versions cannot authorize the current Jina index.
- **Partial Batch Persistence**: Saves progress after chunk batches, allowing interrupted indexing to resume without re-embedding completed passages.

### Cloud checkpoint serialization and recovery (2026-11-13)

- Character spans remain tuples in domain provenance and serialize as JSON lists. Phase 3 chunk provenance uses this same serialization, so persisted chunks and reconstructed chunks compare exactly after a JSON/PostgreSQL round trip. Content, provenance and chunk parity validation remain mandatory.
- Domain/API tables expose ordered row arrays. Cloud `ordered-v2` table payloads retain every positional cell, duplicate labels, multi-level column/index axes, axis names and blank cells. Captions, units and source element identifiers remain in their existing domain fields; table/chunk protections G08/G09 are unchanged.
- New parses use document hash policy `ordered-tables-v2`, recorded in the existing revision runtime fingerprint. Every table cell participates in the hash. Unmarked revisions use the original `legacy-v1` hash policy; their chunks, hashes, keys, assets and valid vectors are never rewritten to upgrade serialization. New and original cloud table payloads remain readable. Missing-asset recovery validates reparsed content against the checkpoint's original hash policy before restoring matching assets.
- Progress stages are 1 (checkpoint lookup/source download), 2 (Docling parsing and parse validation), 3 (document persistence, asset verification/recovery and chunk validation), 4 (Jina embedding checkpoints), and 5 (validated publication). An intact checkpoint resumes at stage 3 without another source download, parse or upload. Existing vectors remain reusable.
- Internal worker events identify job/document/revision, stage name/number, operation/source function, safe exception class/message and retry/checkpoint counts. Unknown driver/SDK bodies are withheld to avoid logging extracted text. End users retain the controlled `analysis_failed` response. No embedding provider, retrieval policy, authentication/RLS or revision lifecycle changes accompany this correction.

### Semantic Retrieval & Ranking Layer (`src/retrieval.py`)
- **Production hybrid retrieval**: `SemanticRetrievalService` defaults to `HybridRetriever` (`src/hybrid_retrieval.py`) for search, grounded synthesis, multipart evidence selection and synthetic draft evaluation. It operates only on the selected validated active READY revision. Cloud revision identity comes from the existing revision-bound vector store; offline adapters use a request-local scope.
- **Sparse branch** (`src/bm25.py`): request-local inverted-index BM25 with positive-smoothed IDF, k1=1.2 and b=0.75. Document length is the actual lexical token count. `technical_nfkc_casefold_v1` applies NFKC/casefold and dash normalization, preserves whole identifiers including C++, SHA-256, DS18B20 and Greek characters, and uses no stemming or stop-word removal. Build once per request/batch and reuse across explicit question parts; no persistent cache or database index.
- **Fusion**: up to 40 dense and 40 sparse candidates, at most 80 in the union, merged by `(revision_id, chunk_id)`. RRF uses one-based ranks and default k=20 (internally configurable). Exact-content deduplication follows fusion; conflicting identities/content/provenance abort. Existing API final K remains 1–20.
- **`SemanticRetriever`**: Computes cosine similarity via NumPy matrix multiplication:
  $$\text{sim} = \frac{\mathbf{D} \vec{q}}{\|\mathbf{D}\|_2 \|\vec{q}\|_2}$$
- **Section-Aware Adjustments**: Classifies user query intent (`overview`, `methodology`, `results`, `limitations`, `citation`) and passage section types (`abstract`, `introduction`, `methodology`, `results`, `conclusion`, `references`).
  Applies bounded boosts (+0.03) or penalties (-0.05 on references for non-citation queries).
  These adjustments stay inside the dense branch before RRF and are never applied again to fused scores. The dense primitive remains independently available, and its cosine/adjusted rankings reproduce the frozen original baseline.
- **Scores and grounding**: raw cosine, dense adjusted score, BM25 score and RRF score are retained separately. None is calibrated confidence. Synthesis still requires positive raw cosine and excludes quarantined passages; neither a sparse nor fused score can bypass that gate. Citation validation and source provenance are unchanged.
- **Failure and diagnostics**: only explicit `BM25OperationalError` categories or sparse-stage memory exhaustion permit dense-only fallback. Responses mark `mode=dense_fallback`, `degraded=true` and a bounded category, with a frontend notice. Authentication, revision/chunk integrity, dense/provider failure and deadline exhaustion abort. Shared operation budgets span embedding and ranking, and sparse loops check cancellation/deadlines. Diagnostics contain configuration, candidate counts and stage timings, without document text, secrets, paths or exception bodies. Multipart plans and prompt budgeting retain the diagnostics.
- **Frozen evaluation**: `benchmarks/hybrid_retrieval_baseline/compare_retrievers.py` compares dense, BM25 and RRF k=10/20/60 using unchanged questions, provisional labels, revisions and real cached Jina query vectors. Each comparison creates a new immutable run; original baseline artifacts are hash-verified and never overwritten. No embedding, provider or database calls are needed.

### Grounded Answer Synthesis (RAG) (`src/generation.py`)
- **`GenerationService`**: Communicates with Groq API (`openai/gpt-oss-20b`) via OpenAI-compatible endpoints.
- Strict system prompt enforcing factual grounding, plain text formatting, and bracket citations (`[1]`, `[2]`).
- Application-side citation resolution (`extract_citations`) maps generated brackets to source passages; invalid or malformed references block answer delivery.
- Non-blocking execution via `asyncio.to_thread` for FastAPI concurrency.
- Built-in failure-isolated hook into `UsageStore` recording token metadata, latency, and cache hits without exposing sensitive prompt text or user queries.

### API Usage Tracking & Cost Estimation Subsystem (`src/usage.py`, `src/api/auth.py`)
- **`UsageRecord`**: Analytical telemetry model matching a normalized relational schema (1:1 PostgreSQL/TimescaleDB migration ready).
  - Captures: `id`, `timestamp`, `model`, `prompt_tokens`, `completion_tokens`, `total_tokens`, `cached_tokens`, `latency_ms`, `success`, `error_type`, `cost_estimate_usd`.
  - **Zero-PII Guarantees**: Does NOT log user questions, document text, retrieved passages, or API credentials.
- **Persistence**: The supported application writes owner-scoped usage metadata to PostgreSQL. `UsageStore` provides atomic local telemetry storage for isolated tests and research tooling.
  - Aggregations: `get_overview()` (request counts, token sums, total costs, avg latency, failure rates), `get_cache_stats()` (cached vs uncached prompt tokens, hit rates, estimated cost savings), `get_model_stats()`, and `get_history()` (paginated, filtered by model/status/date).
- **Failure Isolation**: Generation operations never fail if the usage tracking store encounters an I/O error or permission failure (`try...except` wrapped).
- **Configurable Model Pricing (`ModelPricing`)**:
  - `openai/gpt-oss-20b`: \$0.075 / 1M prompt tokens, \$0.0375 / 1M cached prompt tokens (50% discount), \$0.10 / 1M completion tokens.
  - `openai/gpt-oss-120b`: \$0.15 / 1M prompt tokens, \$0.075 / 1M cached prompt tokens, \$0.60 / 1M completion tokens.
- **Admin Authorization Boundary (`src/api/auth.py`)**:
  - Validates native Supabase Auth access tokens and loads the current active profile through a restricted database transaction.
  - Requires the operator-provisioned ADMIN role; there is no shared admin key. ADMIN receives no automatic access to another user's private papers.
  - Protects all `/api/admin/usage/*` endpoints.

### Presentation Layer
- **Primary: React Workspace (`frontend/`)**: Responsive research workspace with an account sidebar/mobile drawer, desktop split Answer/Sources and mobile tabs, structured reader, outline, scrolling tables and accessible figure dialogs. Evaluation remains a backend/offline capability; legacy frontend links redirect.
- **Admin Dashboard (`/admin`, `/admin/usage` alias)**: Backend ADMIN-protected operational observations, bounded safe API events and existing Groq usage/cache/cost-estimate history. Provider configuration is separate from observed health; idle worker liveness remains Unknown.

### Product/session and operational presentation — 2026-11-17

The frontend retains the existing React/router/domain/API architecture. Shared account actions, product error mapping and processing-stage labels replace engineering details in normal views. Initial unresolved identity loads once; routine same-user refresh retains the verified workspace. In-client session/refresh reads coalesce, account validation results are fenced, and 401 requests get at most one same-user replay. `VITE_AUTH_PERSIST_SESSION` controls SDK persistence; provider JWT/rotation/inactivity/max-session enforcement is not controlled by frontend environment values.

`src/api/operations.py` records actual, bounded dependency observations under existing admission/operation limits. External checks are explicit and stale observations become Unknown. Safe API-process event retention is bounded at 100 and resets on restart; independent worker diagnostic logs remain on the worker host. ADMIN authorization is enforced by the backend's current active profile on all operational/usage APIs. Global queue observations require the prepared, unapplied `researchlens_private.admin_operations()` function; execution is API-role-only and internally ADMIN-gated. It exposes read-only operational metadata without widening document RLS/private Storage access. No additional service, model or dependency was introduced.

Validation, exact commands and hosted limitations are recorded in `UI_IMPLEMENTATION.md`, `ADMIN_ACCESS.md` and `SESSION_CONFIGURATION.md`. Browser fixtures establish responsive rendering, not live provider/session acceptance.

### Phase 1 deterministic acceptance boundaries (2026-11-08)

- **Extraction** (`src/parser.py`, `src/extractor.py`, `src/validation.py`): Docling conversion status/errors are retained. Success requires a verified source page count, every source page record, coherent element identifiers/provenance, and usable retrievable content. Missing provenance is never assigned page 1. Partial conversion, unusable table extraction, and empty/image-only output fail acceptance. Sparse formulas, real tables, captions, and image-heavy pages alongside usable text are accepted without per-page word-count or density thresholds. A rejected domain document remains in `ParseResult.document` for diagnostics; `success=False` prevents ingestion/indexing. Optional Markdown export failure retains structured elements and an error diagnostic. AppState checks acceptance on ingestion/restoration and requires a validated nonempty index before ready.
- **Embedding responses** (`src/embeddings.py`, `src/validation.py`): Each Jina batch must return exactly one vector per input with the configured dimension (1024 in production), finite numeric entries, and unique integer indices covering `0..n-1`. Valid unordered provider rows map by their explicit indices. Malformed responses are rejected without repair or retry through weaker behavior. Oversized logical inputs are rejected instead of splitting one input into multiple vectors. Query cache entries are populated only after successful validation.
- **Vector persistence** (`src/storage.py`): Full and partial caches use JSON format `2.0` and cache-key version `v4_validated_index`. Required configuration metadata is `model`, `dimension`, `content_hash`, and `config_hash`; the document identifier, ordered chunk/vector mapping, count, chunk provenance, numeric vectors, and SHA-256 payload checksum must agree. Document hashes include canonical element structure/provenance even when Markdown is available. Writes validate first, serialize without NaN, flush/fsync a temporary file in the cache directory, and atomically replace the destination. Failures propagate and preserve the previous file; temporary files are cleaned up. The checksum detects accidental corruption, not forgery by an attacker with filesystem write access.
- **Current-document readiness** (`src/retrieval.py`): Storage validation owns file/vector integrity; retrieval additionally compares cached chunks and configuration against the current document and actual chunker configuration. Partial resumption requires an exact content/provenance prefix. Invalid/old caches become misses for explicit indexing and are rebuilt through the existing embedding service. Ready-only search fails clearly if the cache is invalid; it never reindexes implicitly. Every question still invokes retrieval. Each disk read is validated so a prior readiness check cannot authorize subsequently corrupted data.
- **Generation and citations** (`src/generation.py`, `src/models.py`): Before generation, returned passages must match the current indexed chunks by document/chunk identity, text, pages, and section. Groq must supply one usable plain-text completion with `finish_reason="stop"`; length truncation, missing/unknown finish reasons, unexpected tool output, empty/malformed content, and inconsistent supplied token metadata fail deterministically. Usage metadata may be absent; telemetry storage failures remain isolated. Numeric/Evidence citation syntax is resolved against this question's ordered evidence; unknown IDs, duplicate IDs within a compound reference, and malformed citation-like tokens block delivery. Reusing a valid citation across sentences remains supported. Cleaning must preserve citation resolution. Serialized citation metadata must match its passage, and answer citations must belong to the current retrieval result. These checks establish identity/provenance, not semantic support or completeness of factual citations. Validation failures use `GenerationValidationError` and HTTP 502, without another model call or automatic regeneration.
- **Frontend contract and request lifecycle** (`frontend/src/api/responseValidation.ts`, `answerState.ts`, `AskAnswerView.tsx`, `CitationChips.tsx`): The existing backend keys `citation_id`, `page_numbers`, `passage`, `chunk_id`, `section_heading`, and `relevance_score` are authoritative; no synthesis JSON keys changed. Runtime checks reject incomplete responses and citation/evidence mismatches. Beginning a request clears prior synthesis, evidence, errors/notices, and active citation. Request IDs ignore late updates; keyed document sessions and unmount cleanup invalidate previous document requests. A synthesis failure may explicitly show newly retrieved evidence alongside the error, with no old answer. Chips show all cited pages and select the matching chunk.
- **Cost and scope**: No dependencies, external services, models, or additional LLM calls were added. Prompts, chunking strategy, and ranking remain unchanged. Validation adds local linear scans/hashing and deterministic chunk comparison at index reads. Old caches require one-time re-embedding when explicitly indexed; there is no unsafe legacy-format fallback.


## Private figure-image admission and progressive loading - 2026-11-14

Figure GETs use a shared frontend queue with three concurrent requests, a 400px IntersectionObserver preload margin, subscriber-aware cancellation/deduplication, bounded Retry-After/backoff, stable previews and manual retry. Figure metadata and image assets now share one cache across gallery/reader/modal and both existing cache facades. The session Blob cache is bounded to 64MiB, 128 entries and five minutes, scoped by user/document/active revision/element; old revision-less IndexedDB persistence is retired. Background prefetch requests metadata sequentially and never downloads all images. Component cleanup revokes object URLs; document/revision changes hide old bytes immediately.

The figure operation has three global/per-user slots within the existing eight-work executor and its own 180-per-user/360-global minute budget. Unchanged authentication still verifies the session and freshly reads the profile. Figure GET admission assigns these fresh-profile reads to three figure-auth slots within the existing four-slot status executor; ordinary status remains 4/2 and ordinary reads 6/3. This avoids the earlier shared read/profile concurrency limits without caching profiles or enlarging the global executors. The checked-in deployment remains one Uvicorn worker; multi-instance deployments still require matching distributed gateway admission.

Every backend cache access follows ownership validation, the existing document Storage lock, READY active-revision/picture selection and metadata scope checks. Downloads must match stored size/SHA-256. A 32MiB/128-entry/120-second server cache keys user/document/revision/element/hash. The figure-only HTTP client reuses connections with request-scoped credentials/deadlines and a 10MB response limit; ingestion Storage defaults remain unchanged. Private no-store HTTP policy remains in force. Safe upstream 429/503 handling preserves Retry-After, with specific image admission/storage codes and CORS-visible Retry-After/Server-Timing. Cold reads retain the deletion lock throughout Storage access, so slow Storage still consumes database capacity.

[Figure loading report](benchmarks/figure_loading/REPORT.md) records the reproduced local 429, the read-only 40-figure RSA corpus, successful isolated 40/100-image HTTP tests, real Storage timings, tests and file inventory. Live authenticated browser scrolling/paint remains unverified because browser automation stopped when the current URL could not be verified. No schema, migration, RLS, ingestion, parsing, chunking, embedding or retrieval changes were made for this image task; existing hybrid work and its dense baseline were preserved.

## Production execution and optional semantic experiment — 2026-11-16

`APP_ENV=production` uses host-provided secrets only, verified PostgreSQL hostname/TLS, explicit HTTPS frontend origins and startup configuration checks. Public API schema pages are disabled. Docker targets separate the API, worker with preloaded public Docling weights, and isolation test fixtures; model provisioning runs at build time, while parser processes remain offline and keyless. Compose retains the prior CPU/memory/admission budgets and adds init/reaping, stop grace periods and bounded resolver options. Render/Modal must independently establish equivalent hard filesystem/temp/resource constraints; Compose settings are not automatically hosted controls. See `DEPLOYMENT.md` for acceptance commands and limitations.

Provider Retry-After remains a minimum wait; a wait that cannot fit the operation deadline ends the operation rather than issuing an early retry. Uncited factual synthesis is rejected; an uncited provider refusal is replaced with controlled server refusal text so unrelated factual assertions cannot pass with a refusal phrase. Valid citations still bind to the same ordered, current evidence. This is deterministic acceptance, not every-claim entailment. Answer sessions now key on owner/document/revision, preventing the previous revision's in-memory answer from persisting across identity changes. Source downloads additionally verify registered size/SHA-256; unknown/malformed source page values remain invalid.

`src/semantic_verification.py` is imported only by standalone offline evaluation tooling. It uses the existing Groq client/transport/retry/deadline policy, submits only the cited passage subset, rejects malformed/truncated verdicts and measures four-way support classification, false acceptance/rejection, latency and token/cost estimates. The hand-authored 24-case dataset is separate from the frozen hybrid/dense benchmark. Human review and live semantic results remain pending; no synchronous verification or new provider/model was introduced.

## Database failure diagnostics and ingestion persistence retries — 2026-11-16

`Database.transaction()` records connection acquisition, transaction setup, RPC execution and commit phases. Driver failures cross the boundary as sanitized `DatabaseFailure`/`DatabaseUnavailable` exceptions containing an original class, SQLSTATE, controlled category, elapsed time and `database_*` code. Only an explicit transient allowlist enables local retries; permanent data, authentication, permission and SQL validation errors do not. Existing HTTP quota/lifecycle mappings remain intact. Operational logs accept these bounded metadata fields without raw SQL diagnostics or parameters.

`Worker.persist_vectors()` keeps one validated embedding batch in memory for a maximum of three write attempts. Each retry first calls the existing lease-fenced `job_snapshot`, compares immutable revision/chunk/asset metadata, checks committed vectors against the retained float32 batch and writes only missing vectors through the unchanged `job_vectors` function. A lost final commit acknowledgement permits one reconciliation read, never a fourth write. Backoff and retries share a 90-second local budget capped by the existing ingestion deadline; all database timeouts remain unchanged. Asset checks are reused only during this uninterrupted attempt with unchanged checkpoint metadata. Normal whole-job retries/restarts retain existing asset verification, checkpoint recovery and lease fencing. No durable embedding cache or schema change was added. Offline fault simulations pass; native/hosted fault injection remains pending as recorded in `PROGRESS.md`.
