# ResearchLens System Architecture

## A. System Overview

ResearchLens separates presentation, authenticated API orchestration, persistent cloud state, and isolated background PDF ingestion. Downstream components interact with normalized domain models (`src/models.py`) rather than raw parser outputs or third-party SDK objects.

```text
Browser (React 19 + Vite + TypeScript + Tailwind CSS on Vercel)
    | HTTPS (Bearer JWT / REST / SSE)
FastAPI + Uvicorn (Render, single worker process)
    | Restricted DB role (researchlens_api) + RLS + Supabase Auth verification
Supabase (PostgreSQL + pgvector, Auth, Private Storage)
    ^ Durable PostgreSQL job queue, fenced leases, immutable revisions
Dockerized Ingestion Worker (Azure Ubuntu VM, manual start/stop, auto-start on boot)
    | Restricted DB role (researchlens_worker) + isolated parser child process
    +-> Docling + PyPDFium2 -> Normalized domain models & chunks
    +-> Jina AI (jina-embeddings-v5-text-small, 1024-dim, retrieval.passage)
    +-> Supabase Storage (assets) & PostgreSQL pgvector (chunks + embeddings)

Query & Synthesis Flow:
Authorized READY revision + Jina query embedding (retrieval.query)
    -> HybridRetriever (NumPy cosine + section adjustments + request-local BM25 + RRF k=20)
    -> Evidence gating & budgeting -> Groq (openai/gpt-oss-20b)
    -> Citation & response validation -> React Workspace
```

### Deployment Topology & Process Separation
- **Frontend (Vercel)**: Static SPA build (`frontend/dist`) holding only public build-time configuration (`VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`, `VITE_AUTH_PERSIST_SESSION`).
- **Backend API (Render)**: Single-worker Uvicorn container serving FastAPI (`src/api/main.py`) with `APP_ENV=production`. Handles authentication, upload admission, status/SSE streaming, hybrid retrieval, grounded generation, figure streaming, and admin operations.
- **Database, Auth & Storage (Supabase)**: Managed PostgreSQL with `pgvector`, Supabase Auth (email/password + Google OAuth), and three private Storage buckets.
- **Ingestion Worker (Azure Ubuntu VM)**: Independent Docker container (`src/cloud/worker.py`) running on an Azure Ubuntu VM. In the current operational configuration, the VM is started and stopped manually for cost control and the container restarts automatically when the VM boots (these operational behaviors are externally configured rather than inferred from repository code). Claims queued ingestion jobs, runs isolated Docling parsing, uploads figure assets, generates Jina passage embeddings, and publishes `READY` revisions.
- **Local Research Tooling**: `src/api/state.py`, `LocalVectorStore` (`src/storage.py`), and `EvaluationStore` (`src/evaluation.py`) remain available for offline `unittest` suites and local evaluation scripts; the production API does not fall back to local storage.

---

## B. PDF Ingestion Pipeline

### 1. Upload Admission & Structural Preflight
- **Body & Concurrency Limits** (`src/cloud/limits.py`): `InputLimits` ASGI middleware enforces a `50,100,000`-byte body cap on `/api/documents/upload`, `2,100,000` bytes on `/api/me/avatar`, `1,100,000` bytes on `/api/evaluation/import`, and `64,000` bytes on other endpoints, plus `64` concurrent HTTP requests (excluding `/api/health` and `/api/system/status`; `/api/ready` remains counted) and `2` concurrent upload-class requests shared across `/upload`, `/avatar`, and `/import` (`POST`/`PUT`/`PATCH`). Upload body deadlines are `120` seconds (detached once the request body finishes so SSE listeners stay open).
- **Streamed File Validation** (`src/cloud/admission.py`): `consume_file` streams up to `50,000,000` bytes (`MAX_PDF_BYTES`), closing spooled files deterministically. `safe_pdf_filename` enforces valid `.pdf` basenames (1–180 chars), and `validate_signature` checks for a `%PDF-1.x` or `%PDF-2.x` header within the first 1,024 bytes.
- **Keyless PDFium Preflight** (`src/cloud/isolation.py`): Before database registration, the API runs a bounded `512` MB child process using `pypdfium2` to verify PDF structure, page count (`PARSER_MAX_PAGES=100`), page dimensions (`max_page_points=2000`), and render budgets without loading Docling weights or server secrets.
- **Atomic Registration & Quotas**: Registered atomically via PostgreSQL RPC with owner-scoped SHA-256 deduplication (`100` MB/user, `900` MB global Storage threshold, `400` MB PostgreSQL database-size threshold at upload admission via `accept_document()`—distinct from the `450` MB threshold enforced later by `job_parse()` and `save_evaluation()`, `2` pending jobs/user, `8` pending jobs globally). Upload/registration failures mark conditional `fail_upload` tombstones for cleanup.

### 2. Durable Job Handling & Worker Lifecycle
- **Job Claiming & Leases** (`src/cloud/worker.py`): The worker polls PostgreSQL (`claim_job`), acquiring a fenced two-minute lease and spawning a heartbeat thread that calls `job_progress` every `25` seconds within `INGESTION_TIMEOUT_SECONDS` (default `1200`s, bounded `60–1800`s). Up to `3` attempts are permitted; expired final attempts transition to `failed`.
- **Graceful Shutdown & Sweeps**: `SIGINT`/`SIGTERM` sets `worker.stop`, cancelling active operation budgets and reaping child parser processes. Startup and periodic cycles clean stale staging directories (`cleanup_staging`), delete tombstoned documents/accounts from Storage and PostgreSQL (`cleanup()`), and enforce `90`-day usage retention (`retention_cleanup`).

### 3. Isolated Docling Parsing & Resource Limits
- **Subprocess Confinement** (`src/cloud/isolation.py`, `src/cloud/parser_security.py`): `parse_isolated` runs Docling (`PyPdfiumDocumentBackend`) in a dedicated child process with a filtered environment (no server `.env` or API secrets), offline Hugging Face flags (`HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`), and `PARSER_MODEL_CACHE=/models/huggingface`.
- **Resource & Output Caps**: Enforces `PARSER_TIMEOUT_SECONDS=300`, `PARSER_CPU_SECONDS=300`, `PARSER_MEMORY_MB=4096` (on Linux, additionally capped below cgroup limits with `768` MB parent headroom), `max_parser_output_bytes=64,000,000`, `max_staging_bytes=200,000,000`, `max_assets=512`, `max_asset_bytes=10,000,000`, `max_page_pixels=16,000,000`, and `max_render_pixels=200,000,000`.
- **OS Isolation**: Linux applies `RLIMIT_AS`/`RLIMIT_CPU`, parent-death signal, seccomp process-creation denial, and Landlock filesystem rules (failing closed with `parser_isolation_unavailable` if unsupported). Windows uses aggregate Job Objects for process-tree memory, CPU, and termination.
- **Deterministic Extraction Acceptance** (`src/parser.py`, `src/extractor.py`, `src/validation.py`): Requires successful Docling conversion, verified source page records, coherent provenance (missing provenance is never coerced to page 1), usable tables, and retrievable content. `normalize_page1_frontmatter_reading_order` preserves multi-column frontmatter before body columns.

### 4. Chunking, Checkpoints, Embeddings & Publication
- **Layout-Aware Chunking** (`src/chunker.py`): `LayoutAwareChunker` uses configured `40–500` token targets (`ChunkingConfig`: `min_tokens=40`, `max_tokens=500`, `overlap_tokens=40`) translated into approximate character budgets (`3.8` chars/token) rather than exact token-count guarantees. It halts at section boundaries, suppresses recurring headers/footers and split publication metadata stamps under the active `phase3-v2` chunk policy (`v4_validated_index` index version, preserving `legacy-v1` fallback compatibility via `chunker_for_revision()`), repeats table headers/units across split tables, and retains neighbor context source spans.
- **Ingestion Stages & Checkpoints**:
  - **Stage 1**: Checkpoint lookup (`job_snapshot`); if absent, lock document storage, download source PDF, and verify byte length and SHA-256.
  - **Stage 2**: Run `parse_isolated`, validate chunk positions, compute `content_hash` (`ordered-tables-v2` policy; legacy revisions retain `legacy-v1` hashes), `chunk_config_hash`, `index_key`, and per-chunk `embedding_input_hash`, and prepare `research-assets` PNG metadata.
  - **Stage 3**: Atomically commit revision, elements, and ordered chunks (`position` `0..N-1`) via `job_parse`, then upload figure PNGs. On retry, intact checkpoints resume at Stage 3 without re-downloading or re-parsing; `ensure_assets` verifies stored PNG SHA-256 hashes and only re-parses if an asset is missing/corrupted.
  - **Stage 4**: Embed chunks missing vectors in batches of `50` using `JinaEmbeddingService` (`jina-embeddings-v5-text-small`, `retrieval.passage`, `1024` dims, worker limiter `75` RPM / `75,000` TPM). `Worker.persist_vectors` validates `float32` vectors and performs up to `3` lease-fenced write attempts (`90`s budget) with checkpoint reconciliation before writing missing vectors.
  - **Stage 5**: Reload `job_snapshot`, validate all `float32` vectors, and atomically publish `READY` via `job_publish` with chunk-list and vector digests.

---

## C. Persistence & Storage

- **PostgreSQL + `pgvector`** (`supabase/migrations/`, `src/cloud/database.py`): Seven RLS-protected tables in `researchlens` (`profiles`, `documents`, `document_revisions`, `document_elements`, `document_chunks`, `evaluation_runs`, `llm_usage_records`). Chunks store `vector(1024)` embeddings alongside ordered `position` ordinals and `embedding_input_hash`.
- **Immutable Document Revisions**: `job_parse()` creates a `building` revision (`revision_no = 1`); retries after Stage 3 resume that existing `building` revision rather than creating a new revision for every ingestion attempt. Only one `READY` active revision serves queries, reader views, figures, and exports. `chunker_for_revision()` preserves legacy chunk policies (`legacy-v1`) for older revisions without rewriting vectors in place.
- **Restricted Database Roles & Pools**:
  - `DATABASE_URL` authenticates as `researchlens_api` (pool max `4`, no `BYPASSRLS`, no superuser/owner privileges). Every request sets transaction-local verified identity.
  - `WORKER_DATABASE_URL` authenticates as `researchlens_worker` (pool max `2`) for durable job claiming, checkpoints, and cleanup.
  - Statement (`15`s), lock (`5`s), and idle-in-transaction (`60`s) timeouts are enforced; prepared statements are disabled for transaction/session pooler compatibility.
- **Private Storage Buckets** (`src/cloud/storage.py`):
  - `research-pdfs` (`50,000,000`-byte cap): original PDFs (`<owner>/<document>/source.pdf`).
  - `research-assets` (`10,000,000`-byte cap): extracted PNG figures (`<owner>/<document>/<revision>/<element>.png`).
  - `profile-avatars` (`2,000,000`-byte cap): normalized RGB PNG avatars (`<owner>/<uuid>.png`, stripped metadata, scaled to `512`px).
  - Storage downloads verify owner/revision access under `lock_document_storage` and check exact byte size and SHA-256 checksums.

---

## D. Hybrid Retrieval Architecture

Both `POST /api/retrieval/{document_id}/search` and `POST /api/generation/{document_id}/synthesis` route through `SemanticRetrievalService` (`src/retrieval.py`), which defaults `self.retriever` to `HybridRetriever` (`src/hybrid_retrieval.py`) operating strictly on the validated active `READY` revision.

### Execution Order (`HybridRetriever.rank_queries`)
1. **Load & Validate Revision Index**: `SemanticRetrievalService.load_validated_index` retrieves chunks and 1024-dim vectors from the active `READY` revision and verifies integrity/parity.
2. **Query Embedding**: `JinaEmbeddingService` embeds the query (or explicit sub-questions from `question_parts(query)`, max `4` parts) via `POST https://api.jina.ai/v1/embeddings` (`task="retrieval.query"`, API limiter `25` RPM / `25,000` TPM, `90`s operation budget).
3. **Dense Cosine Scoring & Section Adjustments**: `SemanticRetriever.rank_vectors(..., top_k=len(chunks), deduplicate=False)` computes exact NumPy cosine similarity:
   $$\text{sim} = \frac{\mathbf{D}\vec{q}}{\|\mathbf{D}\|_2 \|\vec{q}\|_2}$$
   It then classifies query intent (`overview`, `methodology`, `results`, `limitations`, `citation`, `general`) and chunk section type (`abstract`, `introduction`, `methodology`, `results`, `conclusion`, `limitations`, `references`), applying bounded adjustments (e.g., `+0.03` target section boost, `-0.05` reference penalty on non-citation queries). Adjustments apply **only** inside the dense branch before fusion.
4. **Dense Candidate Selection**: `diverse_passages(dense_all, 40)` selects up to `40` deduplicated dense candidates.
5. **Request-Local BM25 Index** (`src/bm25.py`): Builds an in-memory inverted index over all chunks (`max_chunks=5000`, `k1=1.2`, `b=0.75`, positive-smoothed IDF) once per request/multipart batch. Tokenization (`technical_nfkc_casefold_v1`) applies Unicode NFKC normalization, casefolding, and dash normalization while preserving technical identifiers (`C++`, `SHA-256`, `DS18B20`, Greek symbols) with no stemming or stop-word removal.
6. **Sparse Candidate Selection**: `BM25Index.ranked` selects up to `40` sparse candidates.
7. **Reciprocal Rank Fusion (RRF)**: `reciprocal_rank_fusion` merges the ≤`80` candidate union by `(revision_id, chunk_id)` using one-based ranks and default `rrf_k=20`:
   $$\text{RRF}(d) = \sum_{b \in \{\text{dense}, \text{sparse}\}} \frac{1}{k + \text{rank}_b(d)}$$
   Conflicting candidate identities, text, or provenance abort immediately.
8. **Final Deduplication & Top-K**: `diverse_passages(fused, top_k)` returns `1–20` passages. Raw cosine, dense adjusted score, BM25 score, and RRF score are stored separately; none is presented as calibrated probability.
9. **Graceful Dense Fallback**: If `BM25OperationalError` (`index_unavailable`, `resource_unavailable`) or `MemoryError` occurs during sparse indexing/scoring, `HybridRetriever` falls back to `diverse_passages(dense_all, top_k)`, emits `retrieval_degraded`, and sets `mode="dense_fallback"`, `degraded=True` in diagnostics (including across all parts of a multipart response). Authentication, integrity, dense/provider, and deadline errors abort rather than degrading.

### Evidence Selection & Validation (`src/evidence.py`)
- Before LLM synthesis, `usable_for_synthesis` requires finite scores, **positive raw cosine** (`raw_similarity > 0`), non-empty text, and `quarantined=False`. Sparse/RRF scores cannot bypass this gate.
- `possible_conflicts` flags matching condition/metric templates with differing measurements so competing passages are budgeted together.
- `plan_evidence` and prompt budgeting enforce UTF-8 byte token upper bounds, dropping whole passages or competing groups while preserving multipart coverage rather than truncating passages mid-text.

---

## E. Grounded Generation (RAG)

- **Groq Integration** (`src/generation.py`, `src/api/routers/generation.py`): Calls Groq's OpenAI-compatible endpoint with `openai/gpt-oss-20b` (requests for other models are rejected with HTTP 400). OpenAI SDK automatic retries are disabled; `src/provider_policy.py` owns deadlines (`60`s Groq default), exponential jitter, and `Retry-After` handling.
- **Prompt & Evidence Boundaries**: System instructions mandate plain text, strict grounding in supplied passages, and bracketed citations (`[1]`, `[2]`). Evidence is passed as server-constructed JSON records with immutable citation IDs and escaped document fields.
- **Citation & Completion Validation**:
  - Responses must have `finish_reason="stop"`, non-empty text, no tool calls, and consistent usage metadata.
  - `extract_citations()` in `src/generation.py` (invoked within `GenerationService.ask_document`) parses bracketed citations against the current ordered `retrieved_passages`, verifying `chunk_id`, `page_numbers`, and `section_heading` parity; unknown IDs, duplicate IDs within a single compound citation, or malformed markers fail deterministically with `GenerationValidationError` (mapped to HTTP `502`). Separately, `GeneratedAnswer.validate_citations()` in `src/models.py` runs as a post-return consistency check in the generation router, raising `ValueError` (HTTP `500`) if citation/passage integrity is violated.
  - Uncited factual answers are rejected; uncited model refusals are replaced with controlled server refusal text so mixed factual/refusal text cannot bypass validation.
- **Frontend Contract**: `frontend/src/api/responseValidation.ts` validates response keys (`citation_id`, `page_numbers`, `passage`, `chunk_id`, `section_heading`, `relevance_score`) and `AskAnswerView` remounts on owner/document/revision changes to prevent stale answer leakage.
- **Usage Telemetry** (`src/usage.py`): Owner-scoped metadata (`model`, token counts, `cached_tokens`, `latency_ms`, `cost_estimate_usd`, `success`, `error_type`) is recorded to PostgreSQL without storing questions, passages, or PDF text. Telemetry write errors are isolated and never fail synthesis.

---

## F. Authentication & Authorization

- **Supabase Auth Verification** (`src/api/auth.py`): Every protected endpoint requires a Supabase Bearer access token, verified server-side via `GET /auth/v1/user` (checking issuer, audience/role, expiration, subject, and verified email). `TokenValidationCache` caches cryptographic validation for up to `30`s (bounded by JWT `exp` and `500` entries), keyed by SHA-256 token fingerprint.
- **Fresh Profile & Role Enforcement**: Even on cache hit, `require_user` loads the current `researchlens.profiles` row via `researchlens_api` so deactivation (`is_active=false`, `deletion_requested_at IS NOT NULL`) or `ADMIN` demotion takes effect on the next request.
- **ADMIN Authorization**: `verify_admin_access` enforces `profile.role == 'ADMIN'` on `/api/admin/usage/*`, `/api/admin/operations*`, and `/api/system/status`. There is no shared `ADMIN_API_KEY` or client-side role trust, and `ADMIN` grants **no** cross-user access to private documents or Storage objects. Global queue visibility optionally calls the `ADMIN`-gated read-only `researchlens_private.admin_operations()` SQL function defined in `supabase/migrations/20261117090000_researchlens_admin_operations.sql` (degrading queue status to `unknown` if absent; whether that migration is applied in hosted Supabase must be verified independently).
- **Frontend Session Flow** (`frontend/src/auth/`): A single Supabase JS PKCE client owns `/auth/callback`, `/reset-password`, single-flight session reads/refreshes, and at most one same-user 401 replay. `VITE_AUTH_PERSIST_SESSION` defaults to `true`.
- **Account Deletion**: Tombstones the profile and all owned documents atomically; the worker deletes Storage prefixes (`research-assets`, `research-pdfs`, `profile-avatars`), relational rows, and finally the Supabase Auth user via the Admin API.

---

## G. Figure & Table Handling

- **Table Extraction & Serialization** (`src/table_serialization.py`, `src/models.py`): Tables preserve positional cell arrays, duplicate and multi-level headers, axis names, captions, units, and blank cells (`ordered-v2` cloud payload). Split tables repeat headers/captions/units with logical row ranges and all source page numbers.
- **Figure Extraction & Private Storage**: Figures are cropped during isolated Docling parsing, checked against `max_asset_bytes` (`10` MB), and uploaded to `research-assets` with stored SHA-256 digests.
- **Backend Admission & Server Caching** (`src/api/execution.py`, `src/api/routers/documents.py`):
  - `FigureReadAdmission` scopes profile checks for `GET /api/documents/{id}/figures/{element_id}/image` into dedicated `figure_auth` slots (`3` global / `3` per-user inside `status_executor`), preventing figure bursts from exhausting ordinary `read` (`6/3`) or `status` (`4/2`) pools.
  - Figure downloads acquire `lock_document_storage`, verify ownership/active `READY` revision/picture element, validate stored byte size and SHA-256, and use a `32` MiB / `128`-entry / `120`s server cache keyed by user, document, revision, element, and hash, returning `Cache-Control: private, no-store`.
- **Frontend Progressive Loading**: A shared frontend image queue enforces `3` concurrent requests, `400`px `IntersectionObserver` preloading, in-flight deduplication, bounded `Retry-After`/backoff, manual retry states, and a `64` MiB / `128`-entry / `5`-minute session Blob cache scoped by user, document, active revision, and element ID.

---

## H. Security & Operational Boundaries

- **Server-Side Secrets**: `SUPABASE_SECRET_KEY`, `DATABASE_URL`, `WORKER_DATABASE_URL`, `JINA_API_KEY`, and `GROQ_API_KEY` never leave backend/worker environments. Frontend validation rejects server secret names or credentialed URLs in `VITE_*` variables.
- **Production Mode Enforcement** (`src/cloud/settings.py`): When `APP_ENV=production`, `.env` file loading is disabled across all loaders, startup verifies required keys, exact HTTPS `FRONTEND_ORIGINS` (no wildcards/paths), and `sslmode=verify-full` for both PostgreSQL URLs (falling back to the bundled public `src/cloud/certs/supabase-prod-ca-2021.crt` if no `sslrootcert`/`PGSSLROOTCERT` is configured). `/docs`, `/redoc`, and `/openapi.json` are disabled.
- **API Execution & Rate Limits** (`src/api/execution.py`, `src/provider_policy.py`): `8` synchronous work slots (`generation: 2/1`, `retrieval: 2/1`, `draft: 1/1`, `upload: 2/1`, `read: 6/3`, `figure: 3/3`, `evaluation: 2/1`, `profile: 2/1`), `4` status/figure-auth slots, `16` SSE slots (`2`/user), and `120`s operation deadlines. Abandoned threads retain their capacity slot until they exit. Limits are process-local (one Uvicorn worker).
- **Error Sanitization & Privacy** (`src/observability.py`): Database failures emit controlled `database_*` codes, SQLSTATE, category, phase, and duration without SQL parameters or connection strings. Worker/API logs exclude PDF text, queries, and credentials. `RECORD_SEARCH_EVALUATIONS` defaults to `false`; API process retains at most `100` in-memory safe operational events for the Admin dashboard.
