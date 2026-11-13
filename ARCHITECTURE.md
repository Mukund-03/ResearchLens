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

ResearchLens is built around a decoupled full-stack architecture. Ingestion, layout analysis, domain modeling, dense semantic embedding, local vector caching, retrieval, grounded generation, and presentation are completely isolated. Downstream NLP components interact exclusively with normalized domain models rather than raw parser internals or third-party SDK objects.

```
+-----------------------------------------------------------------------------------------+
|                                  Primary Presentation Layer                             |
|                                                                                         |
|  [React 19 Workspace (frontend/)]                                                       |
|   ├── Vite 8 + TypeScript + Tailwind CSS v4 + React Router v7                           |
|   ├── Views: Ask & Answer (Split RAG), Structured Reader, Outline, Tables, Figures,     |
|   │          Evaluation Suite, Multi-Format Export                                      |
|   └── Axios API Client: frontend/src/api/client.ts (communicates via HTTP REST & SSE)   |
+-----------------------------------------------------------------------------------------+
                                             |
                                             v (HTTP REST / SSE on Port 8000)
+-----------------------------------------------------------------------------------------+
|                                    Web API Layer                                        |
|                                                                                         |
|  [FastAPI Backend (src/api/)]                                                           |
|   ├── main.py (FastAPI entry point, CORS, exception handlers)                           |
|   ├── state.py (AppState singleton, task tracking, background threading)                |
|   └── routers: documents, retrieval, generation, evaluation, system                     |
+-----------------------------------------------------------------------------------------+
                                             |
                                             v
+-----------------------------------------------------------------------------------------+
|                                Core Processing Services                                 |
|                                                                                         |
|  [Parsing Layer (src/parser.py, src/extractor.py)]                                      |
|   └── DoclingParser (Docling + PyPDFium2 layout-aware parsing, frontmatter normalization)|
|                                                                                         |
|  [Domain Models (src/models.py)]                                                        |
|   └── ParsedDocument, DocumentElement, TextChunk, RetrievedPassage, GeneratedAnswer     |
|                                                                                         |
|  [Semantic Chunking (src/chunker.py)]                                                   |
|   └── LayoutAwareChunker (section-bounded, header-prefixed, metadata-suppressed)       |
|                                                                                         |
|  [Embedding Service (src/embeddings.py)]                                                |
|   ├── JinaEmbeddingService (ACTIVE: jina-embeddings-v5-text-small, 1024-dim, task LoRAs)|
|   └── VoyageEmbeddingService (INACTIVE FALLBACK: voyage-4-large)                         |
|   └── RollingWindowRateLimiter (thread-safe rolling-window RPM & TPM pacing)             |
|                                                                                         |
|  [Vector Storage & Cache (src/storage.py)]                                              |
|   └── LocalVectorStore (SHA-256 composite cache, atomic disk writes, partial resumption)|
|                                                                                         |
|  [Semantic Retrieval (src/retrieval.py)]                                                |
|   └── SemanticRetriever (NumPy cosine similarity, intent & section-aware ranking)       |
|                                                                                         |
|  [Grounded LLM Synthesis (src/generation.py)]                                           |
|   └── GenerationService (Groq openai/gpt-oss-20b, application-side citation validation) |
|                                                                                         |
|  [Offline Evaluation Suite (src/evaluation.py)]                                         |
|   └── EvaluationStore (persistent evaluation runs, synthetic dataset generation, CSV)  |
+-----------------------------------------------------------------------------------------+
```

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
- **`JinaEmbeddingService` (Active Provider)**:
  - Model: `jina-embeddings-v5-text-small` (677M parameters, 1024-dimensional normalized embeddings).
  - Synchronous API: `POST https://api.jina.ai/v1/embeddings`.
  - Task configuration: `task="retrieval.passage"` for document chunks; `task="retrieval.query"` for search queries.
  - Rate limiting & budgeting: Configured for Jina's 100 RPM and 100,000 TPM tier.
- **`VoyageEmbeddingService` (Inactive Fallback)**:
  - Retained for backward compatibility when `VOYAGE_API_KEY` is present.
- **`RollingWindowRateLimiter`**: Centralized thread-safe rolling 60-second window rate limiter enforcing RPM and TPM limits with `Retry-After` header extraction and backoff jitter.

### Vector Storage & Caching Layer (`src/storage.py`)
- **`LocalVectorStore`**: Stores chunk text and 1024-d float vectors in `.cache/embeddings/`.
- **Composite SHA-256 Cache Keys**:
  $$\text{Key} = \text{SHA-256}(\text{DocHash} \mathbin{\Vert} \text{ConfigHash} \mathbin{\Vert} \text{ModelName} \mathbin{\Vert} \text{Dimension} \mathbin{\Vert} \text{Version})$$
  Ensures that embeddings generated with different models (e.g. Voyage vs. Jina) or chunking versions never collide.
- **Partial Batch Persistence**: Saves progress after chunk batches, allowing interrupted indexing to resume without re-embedding completed passages.

### Semantic Retrieval & Ranking Layer (`src/retrieval.py`)
- **`SemanticRetriever`**: Computes cosine similarity via NumPy matrix multiplication:
  $$\text{sim} = \frac{\mathbf{D} \vec{q}}{\|\mathbf{D}\|_2 \|\vec{q}\|_2}$$
- **Section-Aware Adjustments**: Classifies user query intent (`overview`, `methodology`, `results`, `limitations`, `citation`) and passage section types (`abstract`, `introduction`, `methodology`, `results`, `conclusion`, `references`).
  Applies bounded boosts (+0.03) or penalties (-0.05 on references for non-citation queries).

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
- **`UsageStore`**: Atomic file-persisted analytical telemetry store (`data/usage/usage.json`) with thread-safe file locking.
  - Aggregations: `get_overview()` (request counts, token sums, total costs, avg latency, failure rates), `get_cache_stats()` (cached vs uncached prompt tokens, hit rates, estimated cost savings), `get_model_stats()`, and `get_history()` (paginated, filtered by model/status/date).
- **Failure Isolation**: Generation operations never fail if the usage tracking store encounters an I/O error or permission failure (`try...except` wrapped).
- **Configurable Model Pricing (`ModelPricing`)**:
  - `openai/gpt-oss-20b`: \$0.075 / 1M prompt tokens, \$0.0375 / 1M cached prompt tokens (50% discount), \$0.10 / 1M completion tokens.
  - `openai/gpt-oss-120b`: \$0.15 / 1M prompt tokens, \$0.075 / 1M cached prompt tokens, \$0.60 / 1M completion tokens.
- **Admin Authorization Boundary (`src/api/auth.py`)**:
  - Validates `X-Admin-Key` header or `Authorization: Bearer <key>` using constant-time comparison (`hmac.compare_digest`).
  - Configurable via `ADMIN_API_KEY` (defaults to `dev-admin-secret-key-change-in-prod` for local development).
  - Protects all `/api/admin/usage/*` endpoints.

### Presentation Layer
- **Primary: React Workspace (`frontend/`)**: Modern responsive web application with persistent sidebar, desktop two-column split RAG, structured reader, outline navigator, interactive tables, figure zoom modals, and evaluation dashboard.
- **Admin Usage Dashboard (`/admin/usage`)**: Dedicated, non-public administrative console for the project owner to monitor Groq token consumption, prompt cache hit rates, cost savings, latency distributions, and recent generation logs.
- **Legacy: Streamlit Prototype (`app.py`, `src/ui/`)**: Initial prototype retained for historical reference; not maintained or used for primary development.

### Phase 1 deterministic acceptance boundaries (2026-11-08)

- **Extraction** (`src/parser.py`, `src/extractor.py`, `src/validation.py`): Docling conversion status/errors are retained. Success requires a verified source page count, every source page record, coherent element identifiers/provenance, and usable retrievable content. Missing provenance is never assigned page 1. Partial conversion, unusable table extraction, and empty/image-only output fail acceptance. Sparse formulas, real tables, captions, and image-heavy pages alongside usable text are accepted without per-page word-count or density thresholds. A rejected domain document remains in `ParseResult.document` for diagnostics; `success=False` prevents ingestion/indexing. Optional Markdown export failure retains structured elements and an error diagnostic. AppState checks acceptance on ingestion/restoration and requires a validated nonempty index before ready.
- **Embedding responses** (`src/embeddings.py`, `src/validation.py`): Each Jina batch must return exactly one vector per input with the configured dimension (1024 in production), finite numeric entries, and unique integer indices covering `0..n-1`. Valid unordered provider rows map by their explicit indices. Malformed responses are rejected without repair or retry through weaker behavior. Oversized logical inputs are rejected instead of splitting one input into multiple vectors. Query cache entries are populated only after successful validation.
- **Vector persistence** (`src/storage.py`): Full and partial caches use JSON format `2.0` and cache-key version `v4_validated_index`. Required configuration metadata is `model`, `dimension`, `content_hash`, and `config_hash`; the document identifier, ordered chunk/vector mapping, count, chunk provenance, numeric vectors, and SHA-256 payload checksum must agree. Document hashes include canonical element structure/provenance even when Markdown is available. Writes validate first, serialize without NaN, flush/fsync a temporary file in the cache directory, and atomically replace the destination. Failures propagate and preserve the previous file; temporary files are cleaned up. The checksum detects accidental corruption, not forgery by an attacker with filesystem write access.
- **Current-document readiness** (`src/retrieval.py`): Storage validation owns file/vector integrity; retrieval additionally compares cached chunks and configuration against the current document and actual chunker configuration. Partial resumption requires an exact content/provenance prefix. Invalid/old caches become misses for explicit indexing and are rebuilt through the existing embedding service. Ready-only search fails clearly if the cache is invalid; it never reindexes implicitly. Every question still invokes retrieval. Each disk read is validated so a prior readiness check cannot authorize subsequently corrupted data.
- **Generation and citations** (`src/generation.py`, `src/models.py`): Before generation, returned passages must match the current indexed chunks by document/chunk identity, text, pages, and section. Groq must supply one usable plain-text completion with `finish_reason="stop"`; length truncation, missing/unknown finish reasons, unexpected tool output, empty/malformed content, and inconsistent supplied token metadata fail deterministically. Usage metadata may be absent; telemetry storage failures remain isolated. Numeric/Evidence citation syntax is resolved against this question's ordered evidence; unknown IDs, duplicate IDs within a compound reference, and malformed citation-like tokens block delivery. Reusing a valid citation across sentences remains supported. Cleaning must preserve citation resolution. Serialized citation metadata must match its passage, and answer citations must belong to the current retrieval result. These checks establish identity/provenance, not semantic support or completeness of factual citations. Validation failures use `GenerationValidationError` and HTTP 502, without another model call or automatic regeneration.
- **Frontend contract and request lifecycle** (`frontend/src/api/responseValidation.ts`, `answerState.ts`, `AskAnswerView.tsx`, `CitationChips.tsx`): The existing backend keys `citation_id`, `page_numbers`, `passage`, `chunk_id`, `section_heading`, and `relevance_score` are authoritative; no synthesis JSON keys changed. Runtime checks reject incomplete responses and citation/evidence mismatches. Beginning a request clears prior synthesis, evidence, errors/notices, and active citation. Request IDs ignore late updates; keyed document sessions and unmount cleanup invalidate previous document requests. A synthesis failure may explicitly show newly retrieved evidence alongside the error, with no old answer. Chips show all cited pages and select the matching chunk.
- **Cost and scope**: No dependencies, external services, models, or additional LLM calls were added. Prompts, chunking strategy, and ranking remain unchanged. Validation adds local linear scans/hashing and deterministic chunk comparison at index reads. Old caches require one-time re-embedding when explicitly indexed; there is no unsafe legacy-format fallback.
