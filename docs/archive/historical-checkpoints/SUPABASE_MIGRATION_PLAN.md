# ResearchLens — Supabase Architecture and Migration Plan

> Historical document — preserved as a development record. Its implementation and deployment status reflect the date it was written and must not be treated as the current system specification.

**Status:** Historical planning record from 2026-11-09. The Supabase runtime has since been implemented; current configuration and acceptance boundaries are documented in README.md, ARCHITECTURE.md, SUPABASE_SETUP.md and SUPABASE_STATUS.md.

**Investigation date:** 2026-11-09.  
**Supabase project:** `odhvvdqecmqyapmlfqmk`.  
**Scope:** PostgreSQL, pgvector, private Storage, Supabase Auth, Google sign-in, USER/ADMIN authorization, and migration of existing functionality. At the original investigation, only this planning document was created. The inventory and recommendations below record that historical snapshot and do not override current runtime decisions.

## 1. Executive summary

Keep React and FastAPI as the supported application, and move durable state into Supabase. Preserve Docling/PyPDFium parsing, the normalized domain models, layout-aware chunking, Jina `jina-embeddings-v5-text-small` at 1024 dimensions, section-aware retrieval, Groq `openai/gpt-oss-20b`, and Phase 1 citation/response validation.

The recommended design is:

- Seven application tables: `profiles`, `documents`, `document_revisions`, `document_elements`, `document_chunks`, `evaluation_runs`, and `llm_usage_records`. Embeddings live on chunks; sections, figures, and tables are typed elements rather than three additional subsystems.
- Two private buckets: original PDFs and extracted assets. Store table contents in PostgreSQL, and images in Storage. Keep local files only as bounded, disposable processing scratch space.
- Supabase Auth handles email/password and Google OAuth/OIDC. The browser uses Supabase's JavaScript Auth client; FastAPI validates Supabase access tokens. No separate password database.
- A dedicated, non-owner PostgreSQL connection for API operations, with transaction-local identity, explicit ownership filters, and RLS. A restricted worker handles durable ingestion. A privileged Storage secret is confined to trusted background processing/cleanup where user tokens cannot safely survive a long-running job.
- Exact retrieval initially. First persist and reload vectors without changing NumPy ranking; subsequently move exact cosine calculation into PostgreSQL only after parity tests pass. Score **all chunks of the authorized document before section reranking and top-k selection**. No initial HNSW index.
- Retain the existing Groq dashboard UI and its four APIs, replacing the shared admin key with a fresh database-backed ADMIN check. ADMIN does not automatically gain access to other users' papers.
- Migrate through additive, gated stages. Retain original local data and a migration journal until validation and rollback rehearsals succeed. Do not make local storage an unauthenticated fallback after launch.

The project is reachable through MCP, but Supabase infrastructure is not yet application-ready: there are no application tables or application migrations, and pgvector is available but not installed. Storage/Auth administrative configuration, project plan, region, and signing-key settings remain unverified. Free-tier capacity is plausible for a small portfolio deployment; Docling hosting, email delivery, Storage growth, and backups need explicit decisions.

## 2. Evidence, assumptions, and boundaries

### 2.1 What was inspected

The investigation read [AGENTS.md](../../../AGENTS.md), [PROJECT.md](../../project/PROJECT.md), [ARCHITECTURE.md](../../architecture/ARCHITECTURE.md), [DECISIONS.md](../../architecture/DECISIONS.md), [PROGRESS.md](PROGRESS.md), and [README.md](../../../README.md), then checked the actual backend, frontend, models, parser/extractor, chunker, embedding/vector storage, retrieval, generation, usage, evaluation, and test implementations. Documentation is useful context, but the code governs the compatibility requirements below.

Read-only local inventory examined file counts, sizes, hashes, cache format/model/dimensions, and record counts. It did not call Jina/Groq, reparse PDFs, run the application, or run tests/builds. Those actions can generate files or incur API costs and belong to approved implementation/validation stages.

Supabase inspection used read-only MCP operations for table/extension/migration inspection, project URL, documentation, and security/performance advisors. No `execute_sql`, migration, extension, bucket, policy, provider, branch, deployment, or other write-capable MCP tool was used. Agent Skills were not installed.

### 2.2 Confirmed project state versus documented support

| Item | Verified observation | Consequence |
|---|---|---|
| Project API URL | `https://odhvvdqecmqyapmlfqmk.supabase.co` | Matches the requested project reference. |
| Application tables | None found in the inspected database schemas | Proposed tables are new, subject to approval. |
| Managed schemas | Auth, Storage, Vault, and Realtime tables exist | Managed tables must remain managed by Supabase. |
| Auth users / Storage | MCP table inspection reports zero rows for `auth.users`, `storage.buckets`, and `storage.objects` | No existing users or buckets were observed; this does not verify provider settings or policies. |
| Application migrations | Empty migration list | Managed Auth/Storage migration histories are separate and contain entries. |
| pgvector | `vector` version 0.8.2 is available; installation status is absent | A future approved migration must enable it before creating vector columns. |
| Other extensions | Installed examples: `plpgsql`, `pgcrypto`, `uuid-ossp`, `pg_stat_statements`, `supabase_vault` | Availability is not permission to change them. |
| Advisors | Security and performance inspection returned no notices | This is not an application security audit; there is no application schema yet. |
| Storage/Auth administration | No dedicated configuration-inspection tools exposed in this MCP session | Official documentation describes capabilities; Dashboard verification is still required. |
| Database configuration | Exact version/build, parameters, network restrictions, exposed schemas, connection endpoint settings, current compute/plan/region not established by available inspections | Verify these in the Connect dialog/Dashboard before implementation. No inferred Nano allocation or current quota is presented as project fact. |

Additional unresolved configuration: Google/email provider activation, email confirmation, SMTP, Site URL/redirect allowlist, password settings, JWT signing algorithm, bucket policies, file limits, and backup arrangements. Database support for managed Auth/Storage tables does not establish any of these settings.

### 2.3 Provisional planning assumptions

Questions about backend hosting, legacy-data ownership, and intended capacity have not yet been answered. This proposal is complete enough to review using these **unapproved assumptions**:

- A persistent FastAPI deployment with one ingestion worker initially; exact hosting remains undecided.
- Approximately 10 users and 100 papers initially, with a 25-user/250-paper scenario for capacity checks.
- Legacy data will be assigned to one explicitly selected Auth UUID. No owner is guessed from filenames, emails, or current local usage.
- No document sharing, cross-document RAG, chat-history persistence, or administrator access to private papers in the initial release.
- USER and ADMIN are the only application roles. Worker/database roles are infrastructure identities, not extra application roles.

The detailed original **RAG Guardrails Phase 2 — Security & Resource Protection** checklist was not found in the repository. Historical headings called “Phase 2” describe other roadmaps. The coverage mapping in section 15 is provisional until that original checklist is supplied.

## 3. Current architecture assessment

### 3.1 Backend and ingestion

[src/api/main.py](../../../src/api/main.py) constructs FastAPI and mounts document, retrieval, generation, evaluation, admin, and system routers under `/api`. Health/status are public. CORS currently includes `*` while credentials are enabled; deployment should replace this with explicit frontend origins.

[src/api/state.py](../../../src/api/state.py) contains a process-wide `AppState`, in-memory document/task dictionaries, and subscriber queues. Ingestion is started with `asyncio.create_task` and synchronous work runs through `asyncio.to_thread`. There is no durable job claim, restart-safe queue, or coordination between multiple API processes.

The five pipeline stages are validation/hash, Docling parsing, normalization/figure extraction, chunking, and indexing. PDFs are retained at `data/documents/{document_id}.pdf` with small metadata sidecars. The full `ParsedDocument` is **not** persisted. Restart restoration reparses local PDFs synchronously, making availability depend on local files, parser availability, and process lifetime.

The HTTP document identity is `doc_` followed by the first 16 hexadecimal characters of the PDF SHA-256. Deduplication is global. Separately, the chunker derives its domain document identity from the filename with spaces replaced by underscores, and chunks use that identity plus an ordinal suffix. Vector cache files use filename-based keys. These identities must be mapped explicitly; replacing a filename with a Storage UUID before parsing would change hashes/chunk identities and invalidate otherwise reusable embeddings.

[src/api/routers/documents.py](../../../src/api/routers/documents.py) implements upload, `/{document_id}/progress` SSE, status, detail/filtering, outline, tables, figures/images, and JSON/Markdown/text exports. Some documentation mentions `/events`; the implemented SSE path is `/progress`. There are currently **no document-list or delete endpoints**. Those are small, necessary additions for a persistent personal library, not already working features.

Upload currently reads the entire file without a backend byte limit. Figure fallback uses PyPDFium cropping and stores PNGs at `data/figures/{document_id}/{element_id}.png`. The figure-image endpoint can serve cached bytes before checking the document and uses public caching for a day. Authorization must occur before any cache lookup or response; private files must use private cache headers.

### 3.2 Parsing, structured content, and provenance

[src/parser.py](../../../src/parser.py) lazily creates a Docling converter with the PyPDFium document backend. Current settings disable OCR, enable page/picture image generation and table structure, and validate source page count and extraction acceptance. [src/extractor.py](../../../src/extractor.py) preserves canonical reading order, normalizes page-one frontmatter, creates ordered element IDs, and attaches page/bounding-box/character-span provenance. Tables retain DataFrames, Markdown, captions, and sometimes images; figures retain captions/images. Full Markdown is held in memory.

[src/models.py](../../../src/models.py) defines `ParsedDocument`, `DocumentElement`, `TextChunk`, `RetrievedPassage`, and generated-answer/citation models. `ParsedDocument.compute_content_hash()` includes filename, page count, full Markdown, and ordered element serialization with provenance. It excludes image availability. **Do not put new Storage references into legacy element `metadata`: that would change the embedding identity.** Store references in separate database columns and adapt them outside the canonical hash input.

The domain table serializer emits string columns and record dictionaries with missing values filled by empty strings; the table API emits ordered columns and a row matrix. A persistence codec must deliberately preserve column order, duplicate headings, cell values, null handling, indices/dtypes where needed, and the legacy hash serialization. JSON conversion is not automatically a faithful DataFrame round trip.

### 3.3 Chunking, embeddings, and retrieval

[src/chunker.py](../../../src/chunker.py) performs section-bounded layout-aware chunking, suppresses recurring headers/publication fragments and duplicate captions, uses table Markdown/figure captions, and preserves contributing element IDs/pages. Defaults are maximum 500, minimum 40, and configured overlap 40 tokens. The current loop does not actually apply overlap; the migration must not quietly activate it. Embedding input prefixes the section heading; displayed evidence text remains unchanged.

[src/embeddings.py](../../../src/embeddings.py) uses Jina as the active FastAPI provider: `jina-embeddings-v5-text-small`, 1024 dimensions, normalized vectors, `retrieval.passage` and `retrieval.query` tasks. It has synchronous httpx calls, validation, batching/retries, a process-local rolling limiter, and an in-memory query cache keyed by query text. Jina is now the only embedding implementation; retired compatibility code has been removed. The limiter/cache do not coordinate across processes; the cache can retain users' question text in process memory.

[src/storage.py](../../../src/storage.py) supplies a `VectorStore` abstraction and `LocalVectorStore` JSON persistence under `.cache/embeddings`. The validated format is `2.0`; the identity version is `v4_validated_index`. It validates composite cache/configuration identity, checksums, counts, ordered chunk mappings, dimensions, finite vectors, and chunk provenance. Atomic saves and partial-prefix resumption are working functionality to preserve.

[src/retrieval.py](../../../src/retrieval.py) computes float32 NumPy cosine similarity over **all chunks of a single document**, classifies query intent/section in Python, applies additive score adjustments, then selects top-k using float32 scores and `np.argsort(...)[::-1]`. Ready-only retrieval does not implicitly reindex. Full readiness checks reconstruct chunks and compare exact metadata. Raw similarity and adjusted ranking scores are distinct; compatibility aliases remain part of the API contract.

Current default adjustments are:

| Query / section | Adjustment |
|---|---:|
| References, ordinary queries | −0.05 |
| References, citation intent | +0.04 |
| Overview: abstract / introduction / conclusion | +0.03 / +0.015 / +0.01 |
| Methodology: matching methodology section | +0.03 |
| Results: matching results section | +0.03 |
| Limitations: limitations or conclusion | +0.03 |

Regex intent precedence and section classification, including section text fallback, matter. The maximum default adjustment difference is 0.09, so even a good raw-cosine candidate set can miss a chunk promoted by section ranking. User-supplied ranking configuration makes a fixed generic candidate bound still less defensible.

### 3.4 Generation and frontend

[src/generation.py](../../../src/generation.py) uses the OpenAI Python client against Groq, default model `openai/gpt-oss-20b`, temperature 0.1, and output limit 1024. It validates completed `stop` responses, evidence, usage, and bracketed citations. Insufficient-evidence refusal does not call Groq. A fallback model constant exists, but automatic fallback execution was not observed. Each question retrieves fresh evidence. Keep the Phase 1 deterministic boundaries; they do not prove semantic entailment of every answer sentence.

[frontend/src/App.tsx](../../../frontend/src/App.tsx) exposes `/`, `/workspace/:documentId`, and `/admin/usage` without Auth route gates. The Axios client has no user Bearer token. Landing/upload, processing modal, workspace/sidebar, Structured Reader, Outline, Tables/Figures, Ask/Answer, Export, and Evaluation views should be adapted, not rebuilt.

Three transport paths need special handling: native `EventSource` cannot set Bearer headers; ordinary image sources do not use Axios; direct download links do not use Axios. The Structured Reader reconstructs figure URLs, and the figure gallery/modal/download also has independent URL paths. Updating only the figure-list API response would leave leaks or broken views. Use authenticated fetch streaming for SSE, and authenticated Blob fetching for images/downloads, with abort/reconnect and object-URL cleanup. Preserve polling fallback, response validation, citation chips, and request-ID protections against stale answers.

### 3.5 Usage dashboard, evaluation, configuration, and tests

[src/api/auth.py](../../../src/api/auth.py) verifies a shared `X-Admin-Key` or Bearer key and has a known development fallback. [src/api/routers/admin.py](../../../src/api/routers/admin.py) protects four endpoints: `/api/admin/usage/overview`, `/cache`, `/models`, `/history`. [frontend/src/pages/AdminUsagePage.tsx](../../../frontend/src/pages/AdminUsagePage.tsx) already provides tabs, filters, pagination, refresh, and a key-entry modal. The client saves that key in localStorage. Preserve the dashboard metrics/components; remove the shared-key flow only during approved integration.

[src/usage.py](../../../src/usage.py) stores global JSON records at `data/usage/usage.json`, with atomic writes and a threading lock, not a cross-process lock. It records prompt/completion/total/cached tokens, latency, success, error classification, and estimated cost, without prompt/question/document contents. Code prices gpt-oss-20b output at **$0.30 per million tokens** while architecture documentation says $0.10. Preserve historical estimates and separately verify future pricing; neither value is asserted here as current Groq billing. Rejected responses can incur charges even though current failure records contain zero tokens/cost. Missing usage also produces zeros in telemetry; zero does not prove no provider charge.

[src/evaluation.py](../../../src/evaluation.py) persists runs and passage/label snapshots in `data/evaluation/evaluations.json`. Signatures use document ID, lowercased question, and ordered chunk IDs; labels are 0/1/2. CSV import can add records. All routes in [src/api/routers/evaluation.py](../../../src/api/routers/evaluation.py) are presently global/public, including label updates and import/export. These contain questions and full passage text, so they require the same ownership protection as documents. Draft question construction is local, but subsequent retrieval calls Jina for query embeddings; the whole draft workflow is not API-cost-free. Current API metrics are precision@1/3/5 and MRR; NDCG is not calculated by that endpoint.

Current configuration loads `.env` through dotenv and uses `JINA_API_KEY`, `GROQ_API_KEY`, `ADMIN_API_KEY`/`RESEARCHLENS_ADMIN_KEY`, and `VITE_API_BASE_URL`. Backend storage paths are defaults in `AppState`. Retired provider configuration has since been removed. A credential-like Jina value was found in `.env.example`; it is intentionally omitted from this plan. Verify whether it is real and, if so, rotate/remove it in separately approved security work before public deployment.

The inspected virtual environment includes FastAPI, Docling, docling-core, PyPDFium, httpx, NumPy, and dotenv. Psycopg/asyncpg/Supabase/PyJWT/cryptography were absent. No tracked root `requirements.txt`/`pyproject.toml` was found; reproducible backend dependency locking is a migration prerequisite. The actual Groq integration uses the OpenAI client rather than a separate Groq SDK.

Existing [tests](../../../tests) cover API, parser/extractor, models, chunker, embeddings, storage, retrieval/evaluation, generation, guardrails, usage, and evaluation. [frontend/tests/guardrails.test.mjs](../../../frontend/tests/guardrails.test.mjs) covers frontend safeguards. Backend validation uses standard-library unittest; frontend has `npm test`, TypeScript/Vite build, and lint scripts. No existing test success is newly claimed by this investigation.

### 3.6 Local and single-user dependencies to replace

| Dependency | Present role | Migration treatment |
|---|---|---|
| `data/documents` PDFs + sidecars | Source persistence and restart recovery | Private PDF bucket + documents row; retain backup until cutover accepted. |
| In-memory `ParsedDocument` | Reader, outline, table/figure responses and exports | Persist immutable revisions/elements; hydrate domain models without reparsing. |
| `data/figures` | Extracted/fallback PNG cache | Private assets bucket; authorize before any local cache read. |
| `.cache/embeddings` | Durable/partial vectors and identity checks | PostgreSQL chunks/revision manifest; optional bounded local LRU keyed by owner/document/revision/config. |
| `data/usage/usage.json` | Global Groq dashboard | Admin-only usage rows; preserve response contracts. |
| `data/evaluation/*.json` | Runs, questions, evidence, labels | Document-scoped evaluation snapshots; import backup only after review. |
| Task dictionaries / SSE queues | Processing lifecycle | Durable leased state + database-backed progress polling/streaming. |
| Global hash IDs/dedup | Shared document namespace | UUID HTTP identity, per-owner full-hash dedup, explicit legacy mapping. |
| Shared-key admin access | Dashboard authorization | Supabase JWT + fresh ADMIN lookup. |
| Provider limiter/query cache | Process-only optimization | Initially one bounded worker; scope/cache expiration and later distributed limits as needed. |
| Docling/model downloads and temp files | Processing runtime | Managed worker image/cache and bounded private scratch; never authoritative document storage. |
| Initial Python UI prototype | Historical local UI, subsequently removed | Shared processing and datasets remain; the supported API has no local UI bypass. |

Observed inventory: 9 distinct PDF hashes, 9 PDFs/sidecars totaling **8,697,755 PDF bytes**; 86 PNGs totaling **1,812,572 bytes**; 14 vector-cache JSON files totaling **7,513,446 bytes**. Only one cache is version 2.0, with 67 Jina vectors; its checksum was recomputed successfully. Thirteen version-1 caches contain current-model and retired-model vectors and are not proven compatible just because their vectors are finite and 1024-dimensional. Usage has 19 gpt-oss-20b records. `evaluations.json` has 9 runs, `evaluations_backup.json` has 1, with no shared run IDs. Backup intent and semantic duplicates remain unverified. A current parse/hash/provenance match has not yet been performed for any cache.

## 4. Proposed architecture and responsibility boundaries

```mermaid
flowchart LR
    Browser[React application] -->|Email/password and Google OAuth PKCE| Auth[Supabase Auth]
    Google[Google identity provider] --> Auth
    Auth -->|Supabase session| Browser
    Browser -->|Bearer JWT, upload, authenticated SSE and files| API[FastAPI application backend]
    API -->|Verified JWT, fresh profile and ownership| DB[(Supabase PostgreSQL and pgvector)]
    API -->|User JWT, private file reads/uploads| Storage[Private Supabase Storage]
    Worker[Bounded Docling ingestion worker] -->|Claim, lease, checkpoint, atomic publication| DB
    Worker -->|Restricted trusted operations| Storage
    Worker --> Parser[Docling and PyPDFium domain pipeline]
    Parser --> Jina[Jina passage embeddings]
    API -->|Query embeddings| Jina
    API --> Ranking[Exact cosine plus existing Python section ranking]
    DB --> Ranking
    Ranking --> API
    API -->|Grounded evidence and citation validation| Groq[Groq generation]
    API -->|Metadata-only usage recording| DB
```

React uses Auth directly; all research-document business operations remain in FastAPI. Database credentials, provider credentials, and Storage secret keys never reach the browser. Browser publishable keys identify the Supabase project and do not grant privileged access.

Introduce persistence adapters around domain objects and the existing `VectorStore`/evaluation/usage interfaces. A PostgreSQL adapter needs explicit owner/document/revision context because the legacy filename-only interface is not sufficient for isolation. Make this context immutable per operation; do not store a mutable “current user” on global services. Parser/chunker/ranking code should stay independent of API and database layers.

Use durable ingestion state in `documents`, not Redis/Celery/Edge Functions initially. A single worker can poll and claim jobs with short transactions and `FOR UPDATE SKIP LOCKED`, execute CPU work outside transactions, checkpoint batches, and renew a lease. If deployed in the same container, worker startup/shutdown and lease recovery must still be explicit. The database is the source of job truth; `asyncio.create_task` is only an execution mechanism.

Immutable revisions combine one canonical parse/chunk/index artifact. Re-indexing can copy a validated parse snapshot to a new revision without rerunning Docling. This repeats small parse metadata when configuration changes but avoids separate parse-version/index-version tables before there is a demonstrated need. Only the active ready revision is served. A failed rebuild leaves the last good active revision available.

## 5. PostgreSQL schema specification

### 5.1 Conventions and integrity

Use an application schema named `researchlens`, outside the Data API's exposed schemas. Keep Storage/Auth managed schemas untouched. This reduces direct browser attack surface; **RLS and SQL grants still apply**, and configuration must be explicitly verified. `auth.users` is the authoritative identity table; do not duplicate passwords, Google credentials, or email uniqueness in application tables.

Use server-generated UUIDs for HTTP/database identities, `timestamptz` in UTC, full lowercase SHA-256 text with a 64-hex CHECK, and bounded JSONB for genuinely structured artifacts. Unless marked nullable, columns below are NOT NULL. PK/UNIQUE constraints create their normal indexes; other indexes are listed separately. Defaults are proposals, not applied settings.

In the approved migration, install pgvector into the trusted `extensions` schema and either fully qualify its types/operators or use a fixed safe connection search path including that schema. The illustrative query and DBML use the shorter `vector(1024)` notation. Do not rely on a user-writable schema in function/operator resolution. Timestamp updates and lifecycle checks must be supplied by explicit reviewed triggers/functions, not assumed from column defaults.

Every application table has RLS. Ownership on child tables is derived through revision → document → profile; do not duplicate owner IDs on every element/chunk. All child FK paths have indexes. No cross-user deduplication, global unique filenames, or publicly exposed SHA hashes. A hash supports idempotency, not access control.

### 5.2 `profiles`

Necessary for a trusted application role and an immediately enforceable account-disable flag, independent of JWT refresh.

| Column | PostgreSQL type / default | Purpose |
|---|---|---|
| `user_id` | uuid, PK, FK `auth.users.id` | Same identity as Supabase Auth. |
| `role` | text, default `USER` | CHECK in `USER`, `ADMIN`. |
| `display_name` | text, nullable | Optional display data, never authorization. |
| `is_active` | boolean, default true | Operator-controlled application access gate. |
| `created_at`, `updated_at` | timestamptz, default now() | Lifecycle timestamps. |

FK deletion: **RESTRICT** deleting an Auth user until their application documents/objects are cleaned up and their profile is removed. Documents reference profiles with RESTRICT too. This deliberate account-deletion workflow prevents silent Storage orphaning. Usage owner references use SET NULL before profile removal. No additional role table/index is needed initially. RLS permits self profile SELECT; normal API users have no role/is_active writes. Start with no profile-edit endpoint, or later grant only explicitly permitted display columns.

### 5.3 `documents`

Necessary for a user's paper, source object, durable ingestion/deletion lifecycle, and active revision pointer.

| Column | Type / default | Purpose |
|---|---|---|
| `id` | uuid, PK | Public document ID; independent of hash/filename. |
| `owner_id` | uuid, FK `profiles.user_id` | Immutable owner. |
| `sha256` | text | Full source-byte hash. |
| `original_filename` | text | Sanitized display name; retain canonical legacy filename for existing papers. |
| `mime_type` | text, default `application/pdf` | Validated source type. |
| `size_bytes` | bigint | CHECK positive; application/bucket byte limits also apply. |
| `source_bucket` | text, default `research-pdfs` | CHECK approved source bucket. |
| `source_key` | text | Immutable expected Storage key. |
| `source_uploaded_at` | timestamptz, nullable | Source upload verification completed. |
| `active_revision_id` | uuid, nullable | Only a validated ready revision of this document. |
| `legacy_api_id` | text, nullable | Owner-scoped mapping for existing HTTP links/imports. |
| `ingestion_status` | text, default `pending_upload` | CHECK `pending_upload`, `queued`, `processing`, `ready`, `failed`, `deleting`. |
| `ingestion_task_id` | uuid, default generated UUID | Durable public task correlation; distinct from secret worker lease. |
| `progress_stage` | smallint, default 0 | CHECK 0–5; preserve five-stage UI. |
| `progress_value` | double precision, default 0 | CHECK finite 0–1; preserve current progress precision. |
| `progress_stage_name` | text, default `Validate & Hash` | Preserve stage/waiting display state. |
| `progress_message`, `last_error` | text, nullable | Bounded, sanitized UI diagnostics. |
| `attempt_count` | integer, default 0 | CHECK nonnegative. |
| `lease_token` | uuid, nullable | Worker fencing token; not a browser credential. |
| `lease_expires_at`, `next_retry_at` | timestamptz, nullable | Durable recovery/retry timing. |
| `asset_reserved_bytes` | bigint, default 0 | Nonnegative in-flight quota reservation. |
| `delete_requested_at` | timestamptz, nullable | Tombstone; immediately hides the paper. |
| `created_at`, `updated_at` | timestamptz, default now() | Library ordering and lifecycle. |

Constraints: UNIQUE `(owner_id, sha256)`; UNIQUE `(owner_id, legacy_api_id)` with NULL allowed; UNIQUE `(source_bucket, source_key)`; UNIQUE `ingestion_task_id`. Owner/source/hash updates are unavailable to client-controlled operations. Reupload returns the owner's existing paper; another owner's same bytes create a distinct document. Deleting/reupload races return a clear pending-deletion conflict until cleanup finishes.

Indexes: `(owner_id, created_at DESC, id)` for library lists; partial `(ingestion_status, next_retry_at, created_at)` for eligible jobs; partial `(lease_expires_at)` for processing recovery; partial `(delete_requested_at)` for cleanup. Partial definitions are specified in prose because DBML cannot encode them completely.

Relationship: documents 1→many revisions. Composite FK `(id, active_revision_id)` → `document_revisions(document_id, id)` ensures a revision belongs to its paper. Use **NO ACTION, DEFERRABLE INITIALLY DEFERRED** for this circular pointer; set it NULL when deliberately removing an active revision. A controlled publication function additionally requires revision state ready and a live owner/document. RLS gives active owners access; deleting rows are only available to the controlled cleanup path. ADMIN follows the same ownership rule.

### 5.4 `document_revisions`

Necessary for restart-safe parsed/index state, partial ingestion, cache identity, and reversible replacement without losing a good index.

| Column | Type / default | Purpose |
|---|---|---|
| `id` | uuid, PK | Revision identity. |
| `document_id` | uuid, FK `documents.id` | Parent paper. |
| `revision_no` | integer | CHECK positive; monotonic within paper. |
| `state` | text, default `building` | CHECK `building`, `ready`, `failed`. |
| `parse_metadata` | jsonb, default `{}` | Versioned DocumentMetadata snapshot: title, page count, parser duration, OCR/status/errors, etc. |
| `pages` | jsonb, default `{}` | Ordered page-number mapping with dimensions/counts. |
| `full_markdown` | text, default empty | Exact original canonical Markdown, also needed for hash/export. |
| `content_hash` | text, nullable while building | Existing ParsedDocument content hash. |
| `runtime_fingerprint` | jsonb, default `{}` | Codec/parser/chunker package versions and parser settings. |
| `chunk_config` | jsonb | Exact chunking configuration. |
| `chunk_config_hash` | text | Existing configuration hash. |
| `embedding_provider` | text, default `jina` | Provider identity. |
| `embedding_model` | text, default `jina-embeddings-v5-text-small` | Model identity. |
| `embedding_dimensions` | smallint, default 1024 | CHECK =1024 in this schema generation. |
| `passage_task` | text, default `retrieval.passage` | Input task compatibility. |
| `normalized` | boolean, default true | Provider normalization setting. |
| `index_version` | text, default `v4_validated_index` | Current invalidation identity. |
| `index_key` | text, nullable while building | Full composite cache key, not its filename prefix. |
| `chunk_manifest_hash`, `vector_checksum` | text, nullable while building | Ordered canonical chunk identity and float32 vector integrity. |
| `total_chunks` | integer, default 0 | Nonnegative expected final count. |
| `created_at` | timestamptz, default now() | Build start. |
| `completed_at` | timestamptz, nullable | Validated publication time. |

Constraints: UNIQUE `(document_id, revision_no)`, UNIQUE `(document_id, index_key)`, UNIQUE `(document_id, id)` for composite FKs. The per-document index key prevents duplicate builds of the same compatible artifact; retry the existing building revision. FK document deletion CASCADE. RLS derives owner from parent. Ready rows and their elements/chunks are immutable to ordinary operations. A ready-state gate validates all required fields, counts, non-null vectors, provenance, and checksums; application validation is essential for JSON/array content beyond simple CHECKs.

### 5.5 `document_elements`

Necessary to reconstruct the Structured Reader, Outline, Tables/Figures, and exports without reparsing. Store all canonical types in one ordered relation.

| Column | Type / default | Purpose |
|---|---|---|
| `revision_id` | uuid, FK `document_revisions.id` | Parent artifact. |
| `element_id` | text | Legacy/domain ID such as `elem_0001`. |
| `position` | integer | CHECK nonnegative; canonical reading order. |
| `element_type` | text | CHECK current `ElementType` values, including `unknown`. |
| `raw_label` | text | Original parser classification. |
| `text` | text, default empty | Exact normalized content. |
| `page_no` | integer, nullable | Primary page, CHECK positive when present. |
| `level` | smallint, nullable | Heading depth, nonnegative when present. |
| `provenance` | jsonb, default `[]` | Ordered page/bbox/origin/charspan locations. |
| `caption`, `table_markdown` | text, nullable | Original caption and table rendering. |
| `table_data` | jsonb, nullable | Versioned ordered table representation. |
| `metadata` | jsonb, default `{}` | Unmodified domain metadata. |
| `asset_bucket`, `asset_key`, `asset_mime_type`, `asset_sha256` | text, nullable | Optional one binary representation per element. |
| `asset_size_bytes` | bigint, nullable | Positive actual asset size. |

PK `(revision_id, element_id)`; UNIQUE `(revision_id, position)`; UNIQUE `(asset_bucket, asset_key)`. Paired asset fields must be all absent or fully populated, with approved bucket and valid key/hash. Parent deletion CASCADE **after** Storage cleanup has succeeded. Indexes `(revision_id, element_type, position)` and `(revision_id, page_no, position)`. RLS follows revision ownership, with building rows unavailable to browser/business readers.

The first page is a convenient indexed field; the complete provenance JSON remains authoritative for multi-page content. Arrays/bounding boxes are document artifacts rather than independently managed business entities. A future multiple-image-per-element feature would justify an assets child table; present functionality does not.

### 5.6 `document_chunks`

Necessary for exact evidence, embedding persistence, and provenance-compatible retrieval. A separate embeddings table is unnecessary when each revision has one embedding per chunk.

| Column | Type / default | Purpose |
|---|---|---|
| `revision_id` | uuid, FK `document_revisions.id` | Parent index artifact. |
| `chunk_id` | text | Unchanged domain chunk identifier. |
| `position` | integer | Nonnegative original vector/chunk order. |
| `domain_document_id` | text | Preserve filename-derived domain identity independently of HTTP UUID. |
| `text` | text | Exact evidence text. |
| `page_no` | integer, nullable | Primary page. |
| `page_numbers` | integer[], default empty array | Ordered contributing pages. |
| `element_ids` | text[], default empty array | Ordered contributing element IDs. |
| `section_heading` | text, nullable | Original heading used by ranking and embedding input. |
| `token_count` | integer, nullable | Nonnegative estimated count. |
| `metadata` | jsonb, default `{}` | Exact existing chunk metadata. |
| `embedding_input_hash` | text | Hash of exact heading-prefixed passage input. |
| `embedding` | vector(1024), nullable during building | Float32 pgvector value; required for every ready chunk. |

PK `(revision_id, chunk_id)`; UNIQUE `(revision_id, position)`. Parent deletion CASCADE. The position uniqueness index supports scoped ordered reads; do not add a duplicate index with the same prefix without evidence. No initial ANN/GIN index. RLS follows revision/document ownership. Readiness validation checks all `element_ids` resolve in the same revision and all pages exist; these ordered arrays intentionally avoid a many-to-many join table. They are validated artifact provenance, not freely editable relationships.

### 5.7 `evaluation_runs`

Necessary to preserve existing retrieval-evaluation storage, labels, CSV, and metrics, which would otherwise remain a local data leak.

| Column | Type / default | Purpose |
|---|---|---|
| `id` | uuid, PK | New persistent run identity. |
| `document_id` | uuid | Owning paper, composite FK below. |
| `revision_id` | uuid | Exact evaluated index. |
| `query_text`, `query_signature` | text | Question and full dedup signature. |
| `query_intent` | text | Captured classifier result. |
| `origin` | text | Preserve `manual` / `synthetic_draft` / accepted import origin. |
| `retrieval_config` | jsonb, default `{}` | Snapshot of ranking/top-k settings. |
| `records` | jsonb, default `[]` | Bounded ordered passage/score/provenance/label snapshots. |
| `legacy_run_id`, `legacy_signature` | text, nullable | Preserve old CSV IDs and import traceability. |
| `created_at`, `updated_at` | timestamptz | Original run time and last label change. |

Composite FK `(document_id, revision_id)` → `document_revisions(document_id, id)` with CASCADE. UNIQUE `(document_id, query_signature)` and `(document_id, legacy_run_id)`. Index `(document_id, created_at DESC, id)` and FK index `(document_id, revision_id)`. RLS via parent document; no global user-visible runs/metrics/export. Run records remain historical snapshots, not live FKs to chunks whose ranking/text could later change. Pruning a revision removes its evaluations; keep revisions that have evaluations unless the owner explicitly deletes those runs or approves archival first.

Use a versioned JSONB array because current results are bounded top-k snapshots and labels mutate within one run. Lock the run row for a label update to prevent lost changes. Validate unique record IDs/ranks, finite scores, label domain, owned revision, pages, chunk IDs, and size limits on imports. This is less normalized than a run-record table, but avoids an extra table and retains complete historical evidence. Split records into a table only if large-scale per-passage analytics or concurrent bulk annotation becomes a real requirement.

For new runs, use a full SHA-256 signature over document UUID, revision, normalized question, ordered chunk IDs, and retrieval configuration. Preserve legacy signatures separately; changing dedup identity is limited to persistence accuracy, not retrieval ranking. Imported aliases remain owner/document scoped. Unmapped old revisions must be quarantined rather than falsely attached to a new index.

### 5.8 `llm_usage_records`

Necessary for durable admin-only Groq telemetry. One provider column supports future providers without rebuilding the dashboard; initial endpoints always filter `provider='groq'`.

| Column | Type / default | Purpose |
|---|---|---|
| `id` | uuid, PK | Preserve valid existing IDs or map invalid legacy IDs in the migration journal. |
| `owner_id` | uuid, nullable, FK `profiles.user_id` | Attribution for future calls; NULL for unknown historical user. |
| `document_id` | uuid, nullable, FK `documents.id` | Optional attribution; no document text. |
| `timestamp` | timestamptz | Request record time. |
| `provider` | text, default `groq` | Provider namespace. |
| `model` | text | Actual returned/requested model under existing validation. |
| `prompt_tokens`, `completion_tokens`, `total_tokens`, `cached_tokens` | bigint, default 0 | Nonnegative counts; cached <= prompt. |
| `latency_ms` | double precision | Finite, nonnegative latency. |
| `success` | boolean | Current logical invocation success definition. |
| `error_type` | text, nullable | Sanitized classification only. |
| `cost_estimate_usd` | numeric(18,10), nullable | Nonnegative estimated cost; NULL means unavailable. |
| `cost_basis` | jsonb, nullable | Future rates/version used; no fabricated historic basis. |
| `usage_reported` | boolean, nullable | True/false for new observed usage, NULL if legacy status unknown. |
| `provider_request_id` | text, nullable | Provider ID when supplied. |
| `app_request_id` | uuid, nullable | Server-generated request correlation. |
| `attempt_no` | smallint, default 1 | Positive logical attempt sequence where visible. |

Owner/document deletion SET NULL, retaining content-free global accounting until retention expiry. Indexes `(provider, timestamp DESC, id)`, `(provider, model, timestamp)`, `(owner_id, timestamp)` for future admin filters, and `(document_id)` for its FK. UNIQUE `(provider, provider_request_id)` and `(app_request_id, attempt_no, provider)` with normal NULL semantics prevent duplicate retry writes when IDs exist. Hidden SDK/network retries are not necessarily individually visible; this preserves logical-invocation telemetry, not an asserted billing ledger.

RLS: active ADMIN can SELECT; normal USER cannot read even their own rows. Only trusted instrumentation can insert, with validated server identity/doc context. No user INSERT/UPDATE/DELETE grants and no normal endpoint accepts arbitrary usage records. Restricted retention operation can DELETE expired rows; application roles cannot edit historical costs.

### 5.9 Why elements/JSONB instead of more tables

An outline is a projection of ordered title/section-header elements and their level, so a separate sections table would duplicate hierarchy the parser already supplies. Tables/figures are elements with shared text/caption/provenance; separate relations would complicate canonical order and reader joins. Store their structured variable payloads in JSONB and binary objects in Storage.

One giant parsed-document JSONB would be simpler to save, but inefficient for page/type filtering and per-element assets and would make updates large. The proposed element rows plus bounded JSONB preserve flexible parser output while providing useful relational keys/indexes. JSONB has no inherent object-key order: persist reading order and row/column order as explicit positions/arrays. None of these JSONB fields may contain executable/pickled Python objects.

No initial chat table, citation table, permissions framework, general job table, pricing table, object registry, or shared-paper relation is required. Citations are validated against the immutable current retrieval result; they are not currently durable standalone entities.

## 6. Complete DBML for dbdiagram.io

Paste the following into dbdiagram.io. `auth.users` is a **reference-only stub for an existing managed table**, not a proposed eighth application table. Checks, RLS, partial indexes, publication functions, and deferrable constraints are specified above/in notes and must be implemented explicitly in later reviewed migrations; DBML is a relationship diagram, not an executable migration.

```dbml
Project ResearchLens {
  database_type: 'PostgreSQL'
  Note: 'Planning only. Seven application tables; auth.users is managed by Supabase. All researchlens tables require RLS.'
}

Table auth.users {
  id uuid [pk, note: 'Existing managed Auth table; do not create or alter from this diagram.']
}

Table researchlens.profiles {
  user_id uuid [pk]
  role text [not null, default: 'USER', note: 'CHECK USER or ADMIN; only trusted operator may change.']
  display_name text
  is_active boolean [not null, default: true]
  created_at timestamptz [not null, default: `now()`]
  updated_at timestamptz [not null, default: `now()`]
  Note: 'RLS: self SELECT; no public role or active-state writes. Auth deletion requires completed application cleanup.'
}

Table researchlens.documents {
  id uuid [pk, default: `gen_random_uuid()`]
  owner_id uuid [not null]
  sha256 text [not null, note: 'CHECK full lowercase 64-hex SHA-256.']
  original_filename text [not null]
  mime_type text [not null, default: 'application/pdf']
  size_bytes bigint [not null, note: 'CHECK > 0; backend and bucket cap also apply.']
  source_bucket text [not null, default: 'research-pdfs']
  source_key text [not null]
  source_uploaded_at timestamptz
  active_revision_id uuid
  legacy_api_id text
  ingestion_status text [not null, default: 'pending_upload', note: 'CHECK pending_upload, queued, processing, ready, failed, deleting.']
  ingestion_task_id uuid [not null, default: `gen_random_uuid()`]
  progress_stage smallint [not null, default: 0, note: 'CHECK 0..5.']
  progress_value double [not null, default: 0, note: 'Finite 0..1; PostgreSQL double precision.']
  progress_stage_name text [not null, default: 'Validate & Hash']
  progress_message text
  last_error text
  attempt_count integer [not null, default: 0]
  lease_token uuid
  lease_expires_at timestamptz
  next_retry_at timestamptz
  asset_reserved_bytes bigint [not null, default: 0]
  delete_requested_at timestamptz
  created_at timestamptz [not null, default: `now()`]
  updated_at timestamptz [not null, default: `now()`]
  indexes {
    (owner_id, sha256) [unique]
    (owner_id, legacy_api_id) [unique]
    (source_bucket, source_key) [unique]
    ingestion_task_id [unique]
    (owner_id, created_at, id) [name: 'documents_owner_library']
  }
  Note: 'RLS: active owner; ADMIN also owner-only. Add partial queue/lease/deletion indexes. Active-revision composite FK must be DEFERRABLE INITIALLY DEFERRED; publish only validated ready artifacts.'
}

Table researchlens.document_revisions {
  id uuid [pk, default: `gen_random_uuid()`]
  document_id uuid [not null]
  revision_no integer [not null]
  state text [not null, default: 'building', note: 'CHECK building, ready, failed.']
  parse_metadata jsonb [not null, default: '{}']
  pages jsonb [not null, default: '{}']
  full_markdown text [not null, default: '']
  content_hash text
  runtime_fingerprint jsonb [not null, default: '{}']
  chunk_config jsonb [not null]
  chunk_config_hash text [not null]
  embedding_provider text [not null, default: 'jina']
  embedding_model text [not null, default: 'jina-embeddings-v5-text-small']
  embedding_dimensions smallint [not null, default: 1024, note: 'CHECK = 1024.']
  passage_task text [not null, default: 'retrieval.passage']
  normalized boolean [not null, default: true]
  index_version text [not null, default: 'v4_validated_index']
  index_key text
  chunk_manifest_hash text
  vector_checksum text
  total_chunks integer [not null, default: 0]
  created_at timestamptz [not null, default: `now()`]
  completed_at timestamptz
  indexes {
    (document_id, revision_no) [unique]
    (document_id, index_key) [unique]
    (document_id, id) [unique]
  }
  Note: 'RLS through document. Ready artifacts immutable. Publication validates hashes, provenance, count and every vector. Reuse parse snapshots for configuration-only rebuilds.'
}

Table researchlens.document_elements {
  revision_id uuid [not null]
  element_id text [not null]
  position integer [not null]
  element_type text [not null, note: 'CHECK current ElementType values.']
  raw_label text [not null]
  text text [not null, default: '']
  page_no integer
  level smallint
  provenance jsonb [not null, default: '[]']
  caption text
  table_markdown text
  table_data jsonb
  metadata jsonb [not null, default: '{}']
  asset_bucket text
  asset_key text
  asset_mime_type text
  asset_sha256 text
  asset_size_bytes bigint
  indexes {
    (revision_id, element_id) [pk]
    (revision_id, position) [unique]
    (asset_bucket, asset_key) [unique]
    (revision_id, element_type, position)
    (revision_id, page_no, position)
  }
  Note: 'RLS through ready revision/document; workers have fenced building access. Asset fields all NULL or fully populated. Delete Storage objects before final database cascade.'
}

Table researchlens.document_chunks {
  revision_id uuid [not null]
  chunk_id text [not null]
  position integer [not null]
  domain_document_id text [not null]
  text text [not null]
  page_no integer
  page_numbers integer[] [not null, default: `'{}'`]
  element_ids text[] [not null, default: `'{}'`]
  section_heading text
  token_count integer
  metadata jsonb [not null, default: '{}']
  embedding_input_hash text [not null]
  embedding vector(1024) [note: 'Nullable only while building. Every ready chunk requires a validated finite nonzero vector. No initial ANN index.']
  indexes {
    (revision_id, chunk_id) [pk]
    (revision_id, position) [unique]
  }
  Note: 'RLS through revision/document. Preserve array order and legacy domain IDs; validate all element/page references before publication.'
}

Table researchlens.evaluation_runs {
  id uuid [pk, default: `gen_random_uuid()`]
  document_id uuid [not null]
  revision_id uuid [not null]
  query_text text [not null]
  query_signature text [not null]
  query_intent text [not null]
  origin text [not null]
  retrieval_config jsonb [not null, default: '{}']
  records jsonb [not null, default: '[]']
  legacy_run_id text
  legacy_signature text
  created_at timestamptz [not null]
  updated_at timestamptz [not null]
  indexes {
    (document_id, query_signature) [unique]
    (document_id, legacy_run_id) [unique]
    (document_id, created_at, id)
    (document_id, revision_id)
  }
  Note: 'RLS through document; records are bounded historical snapshots. Lock run for label changes. Revision pruning must respect evaluation retention.'
}

Table researchlens.llm_usage_records {
  id uuid [pk, default: `gen_random_uuid()`]
  owner_id uuid
  document_id uuid
  timestamp timestamptz [not null]
  provider text [not null, default: 'groq']
  model text [not null]
  prompt_tokens bigint [not null, default: 0]
  completion_tokens bigint [not null, default: 0]
  total_tokens bigint [not null, default: 0]
  cached_tokens bigint [not null, default: 0]
  latency_ms double [not null, note: 'PostgreSQL double precision.']
  success boolean [not null]
  error_type text
  cost_estimate_usd numeric(18,10)
  cost_basis jsonb
  usage_reported boolean
  provider_request_id text
  app_request_id uuid
  attempt_no smallint [not null, default: 1]
  indexes {
    (provider, provider_request_id) [unique]
    (app_request_id, attempt_no, provider) [unique]
    (provider, timestamp, id)
    (provider, model, timestamp)
    (owner_id, timestamp)
    document_id
  }
  Note: 'RLS: active ADMIN SELECT only; trusted telemetry INSERT and retention DELETE. Nonnegative finite counts/latency/cost, cached <= prompt. No prompt/evidence/error bodies.'
}

Ref: researchlens.profiles.user_id > auth.users.id [delete: restrict]
Ref: researchlens.documents.owner_id > researchlens.profiles.user_id [delete: restrict]
Ref: researchlens.document_revisions.document_id > researchlens.documents.id [delete: cascade]
Ref: researchlens.documents.(id, active_revision_id) > researchlens.document_revisions.(document_id, id) [delete: no action]
Ref: researchlens.document_elements.revision_id > researchlens.document_revisions.id [delete: cascade]
Ref: researchlens.document_chunks.revision_id > researchlens.document_revisions.id [delete: cascade]
Ref: researchlens.evaluation_runs.(document_id, revision_id) > researchlens.document_revisions.(document_id, id) [delete: cascade]
Ref: researchlens.llm_usage_records.owner_id > researchlens.profiles.user_id [delete: set null]
Ref: researchlens.llm_usage_records.document_id > researchlens.documents.id [delete: set null]
```

The DBML library indexes omit DESC syntax for portability; SQL migrations must implement the descending history/library ordering described above. `double` in the diagram maps to PostgreSQL `double precision`. The PK/FK on `profiles.user_id` enforces at most one profile per Auth user even though the generic FK connector is drawn with `>`. This diagram has been structurally reviewed; it has not been submitted to the external dbdiagram.io service or validated with an installed DBML parser.

## 7. pgvector retrieval design

### 7.1 Type, operator, and initial search strategy

Use `vector(1024)`, retaining 32-bit components rather than `halfvec`, binary quantization, or reduced dimensions. pgvector's cosine distance operator is `<=>`; cosine similarity is `1 - distance`. Exact search is the initial recommendation. HNSW would use `vector_cosine_ops` if later justified. A 1024-dimensional vector fits the documented 2000-dimensional ANN vector limit. [Supabase vector indexes](https://supabase.com/docs/guides/ai/vector-indexes), [pgvector extension](https://supabase.com/docs/guides/database/extensions/pgvector).

The transition has two separate gates:

1. **Persistence parity:** PostgreSQL stores vectors/chunks, then an owner-scoped adapter loads them in original position order and the unchanged NumPy retriever runs. This isolates storage migration from scoring differences. A small bounded memory cache may avoid repeated downloads; check current owner/active revision/readiness on every request.
2. **Exact SQL cosine:** after parity fixtures exist, calculate distance for every chunk in the authorized active ready revision. Return position, chunk identity, metadata, and raw score; retain existing Python classification, additive adjustments, float32 sorting, score serialization, evidence assembly, and citations. SQL reduces vector transfer/egress but can introduce small floating-point differences.

Illustrative **future read query**, not executed during planning; all parameters are server-bound and subject to RLS:

```sql
SELECT c.chunk_id, c.position, c.text, c.page_no, c.page_numbers,
       c.element_ids, c.section_heading, c.metadata,
       1 - (c.embedding <=> %(query_vector)s::vector(1024)) AS raw_similarity
FROM researchlens.documents AS d
JOIN researchlens.document_revisions AS r
  ON r.document_id = d.id AND r.id = d.active_revision_id
JOIN researchlens.document_chunks AS c ON c.revision_id = r.id
WHERE d.id = %(document_id)s
  AND d.owner_id = %(verified_user_id)s
  AND d.delete_requested_at IS NULL
  AND r.state = 'ready'
  AND r.embedding_provider = 'jina'
  AND r.embedding_model = 'jina-embeddings-v5-text-small'
  AND r.embedding_dimensions = 1024
  AND r.index_version = %(approved_index_version)s
  AND c.embedding IS NOT NULL
ORDER BY c.position;
```

The query deliberately has no raw-distance top-k limit. Model/task/config/manifest checks happen before scoring; a mismatched index returns the existing not-ready behaviour and does not call Jina to rebuild behind the user's request. Per-document B-tree filtering is the useful initial index. There is no all-users vector search followed by post-filtering in Python.

### 7.2 Behaviour and score compatibility

Keep query embedding generation/validation, regex intent precedence, section classification using heading and text, configured boosts/penalties, final top-k logic, and passage/citation validation in Python. PostgreSQL owns durable identity, vector integrity, ownership, ready-revision selection, and optionally exact cosine arithmetic. Do not translate regex ranking to SQL merely to make a generic RPC look simpler.

Cosine can be negative; adjusted ranking scores can exceed 1. Do not convert to Euclidean scores, clamp all ranking scores to [0,1], or change existing score aliases. Validate finite values and preserve raw similarity versus adjusted score. Preserve retrieval `top_k` semantics; any public-resource cap is an explicit security/product decision, not a silent ranking rewrite.

NumPy and pgvector both store float32 components, but their accumulation/normalization can differ. Current ordering also casts final scores to float32 while serialized adjusted values retain Python arithmetic. Compare raw/final scores with an agreed tolerance (initial test target 1e-5), and compare ordered chunk IDs/citation provenance exactly on representative frozen queries. Test near ties separately. If tied ordering differs, keep NumPy for those cases or retain NumPy as the default until the reviewer approves a deterministic tie rule. Do not claim mathematical equality guarantees identical floating-point order.

### 7.3 Readiness, cache identities, and model changes

Persist the full existing cache key, content/config hashes, model, dimensions, task, normalization, ordered chunk mapping, and input hashes. Checkpoints may contain a verified contiguous vector prefix; only a complete validated revision can become active. Ready artifacts cannot be edited in place by API users. Rehydration must round-trip domain objects and pass the existing validation, not trust a database `ready` flag alone.

PostgreSQL rounds imported JSON components to float32. Verify the original version-2 checksum **before** conversion and retain it in the migration journal/runtime import metadata. The old JSON checksum is not expected to match a reconstructed float32 JSON file. Define a new deterministic ordered-vector checksum over little-endian float32 bytes, plus a canonical chunk manifest; validate that checksum after database round trip. Parser identity remains the existing hash computed through its legacy serialization, not an arbitrary hash of JSONB storage formatting.

Keep canonical filenames/domain chunk IDs stable when adopting UUID HTTP IDs. Use owner + UUID + revision to disambiguate identical legacy chunk IDs across papers/users. Expose the HTTP UUID where the API currently expects document identity, but retain legacy `TextChunk.document_id` and source identifiers through a documented adapter and contract tests; do not indiscriminately replace every `document_id` string inside domain records.

The model name alone may not identify an immutable provider build. Record the model name, task, dimensions, index version, provider settings, creation time, and available version information; never invent a Jina version guarantee. If the provider/model/task/chunker changes, build a separate revision and query it only with a compatible query embedding. Same-dimension changes fit this schema; changing dimensions requires a separately approved column/table strategy because `vector(1024)` cannot store other dimensions. Avoid mixed model spaces in one search.

### 7.4 Exact versus approximate performance

Initial single-paper searches likely score tens to hundreds of chunks, occasionally thousands. At 100 chunks × 1024 components, arithmetic is about 102,400 component operations and raw vector payload is roughly 0.41 MB. At 1000 chunks this is roughly 1.02 million component operations/4.1 MB. Exact scans after document filtering are appropriate at this scale.

**Planning targets, not benchmarks:** aim for a warm database retrieval component below 100 ms p95 for ordinary papers in the same region, with end-to-end query time dominated by Jina/Groq/network. Nano shared CPU/disk, cold caches, network placement, and RLS joins can materially change that. Benchmark 100/1000/5000-chunk papers and modest concurrent traffic before selecting a service-level target. The NumPy persistence stage transfers full vectors; the SQL-cosine stage avoids that per-query transfer.

HNSW adds construction/storage/RAM/maintenance costs and approximate recall. Filtered ANN can return too few matches if filtering occurs after candidate selection; iterative scans help but do not restore exact ranking by themselves. At the initial scale there is no measured need. Revisit only if authorized document-scoped exact scoring is a measured bottleneck, with section-reranking recall evaluation and an exact fallback. Do not optimize for millions of documents the product does not have. [pgvector search/index behaviour](https://github.com/pgvector/pgvector).

## 8. Private Supabase Storage design

### 8.1 Buckets and naming

| Bucket | Visibility | Contents | Proposed configuration |
|---|---|---|---|
| `research-pdfs` | Private | Original validated PDFs | `application/pdf`; cap at 50,000,000 bytes or lower Dashboard setting. |
| `research-assets` | Private | Extracted figure/table crops and genuinely used binary images | Initially PNG/JPEG only; generated asset size/total budget enforced by worker. |

Two buckets allow distinct MIME/size/lifecycle policies with little complexity. A single private bucket with `pdf/` and `assets/` prefixes is feasible, but combines controls for uploads and generated images. Recommend two; neither should be public. Do not persist unused page images simply because Docling can produce them. Persist all binary content the reader/gallery actually uses; keep parser internals temporary.

Object keys are immutable and contain no original filename:

```text
research-pdfs:   {owner_uuid}/{document_uuid}/source.pdf
research-assets: {owner_uuid}/{document_uuid}/{revision_uuid}/{element_id}.png
```

Validate/encode element IDs and extensions against a safe allowlist. User UUID/doc/revision come from trusted records, not a user-supplied prefix. Bucket/key references are application metadata, **not FKs to `storage.objects`**; Storage deletion must use the Storage API, not SQL removal of managed metadata. [Storage access control](https://supabase.com/docs/guides/storage/security/access-control).

### 8.2 Upload and ingestion saga

1. FastAPI authenticates first, streams the PDF to a unique private scratch path while enforcing bytes, validates PDF content/page acceptance, calculates full SHA-256, and reserves user/global quota. Original filename is display/domain metadata only, never a filesystem path.
2. A short transaction creates/returns the owner-scoped document with expected source key and `pending_upload`. No duplicate document is created for a same-owner hash.
3. Upload through Storage REST with the publishable project key and the user's Bearer token. Storage INSERT policy only permits the exact expected PDF key for that owner's pending-upload record. Avoid upsert/overwrite; an ambiguous retry checks the existing object's size/hash through trusted verification rather than replacing it blindly.
4. Verify upload, set `source_uploaded_at`, change to `queued`, and release the scratch copy when safe. Storage failure leaves a resumable pending row; database failure after upload leaves an identifiable expected object for reconciliation.
5. Worker claims a lease, downloads the source to bounded scratch, runs unchanged parsing/chunking, saves a building revision/elements, uploads generated images to immutable revision keys, and checkpoints validated embedding batches.
6. Before publishing, verify required object presence/checksums, full chunk/vector/provenance manifests, owner activity, current lease, and no deletion tombstone. Atomically mark the revision ready and switch `active_revision_id`; then release reservation/scratch. Late workers cannot publish after lease replacement or deletion.

This is a saga because PostgreSQL and object storage cannot share an ACID transaction. Do not keep database transactions open while uploading, parsing, calling Jina, or waiting on provider limits. Preserve partial-vector resumption to avoid duplicate Jina calls; exactly-once external API execution cannot be guaranteed across a crash between response and checkpoint.

Current Dropzone uses 50 MiB while Supabase documents a Free-plan 50 MB ceiling. Make UI/backend/bucket share one exact byte cap that is within the verified Dashboard limit; recommend 50,000,000 bytes initially. Standard uploads are recommended for smaller files; the official guide recommends resumable uploads above roughly 6 MB for reliability. Initial backend upload can remain simple if tested over the supported cap, but large-file retry/timeout behaviour is a release gate; TUS/direct signed uploads are a later option requiring the same finalize/hash/ownership checks. [File limits](https://supabase.com/docs/guides/storage/uploads/file-limits), [upload guidance](https://supabase.com/docs/guides/storage/uploads/standard-uploads).

### 8.3 Download/viewing and authorization

FastAPI first resolves `(document_uuid, verified owner_uuid)` and current revision, then serves authenticated original/figure bytes from private Storage. The frontend fetches with Bearer authentication and displays Blob object URLs; exports use authenticated fetch/download. Close/revoke Blob URLs on document/account change. Apply private caching (or no-store for sensitive exports/processing responses), never the existing public figure cache policy. HTTP range handling for a future original-PDF viewer must enforce the same identity and byte-serving rules; the current Structured Reader is extracted-content based.

Optional short-lived signed URLs (recommended lifetime 2–5 minutes if adopted) reduce backend bandwidth and make native image/PDF downloads easier. They are bearer capabilities: someone holding the URL may use it until expiry, and application role revocation does not recall already-issued links. Browser/CDN copies already downloaded cannot be recalled either. Use HTTPS, avoid URL logging/referrer exposure, and do not persist signed URLs in database rows. Generate fresh URLs only after ownership checks. Recommend authenticated proxy/Blob access initially; approve signed URLs separately if bandwidth/UX needs justify them.

Storage RLS policy contract:

- SELECT requires `auth.uid()` matching an active owner **and an exact database object reference** for a live document. Asset references must belong to the active ready revision. Prefix checks alone are insufficient.
- PDF INSERT permits only the owner's allocated pending source key. Clients cannot upload into arbitrary folders or replace a ready source.
- No authenticated-client asset INSERT/UPDATE or source UPDATE. Worker operations use trusted credentials with separately enforced exact bucket/key and lease checks.
- No direct client DELETE initially. Deletion goes through FastAPI's tombstone/cleanup workflow to prevent stale database references.
- The application does not depend on broad Storage listing. Any SELECT/list access remains limited to owned referenced objects; anonymous access is denied. Default Storage denial is not evidence that proposed policies exist yet.

Private, fixed-purpose ownership helper functions can bridge Storage policies to the unexposed application schema. They take bucket/key, read `auth.uid()` themselves, return only an ownership decision, and have a fixed search path and narrowly granted execution. No arbitrary SQL, user-role arguments, or global document-returning helper.

Workers recompute the downloaded source SHA-256 before parsing; MIME, object name, caller metadata and an object-store ETag alone do not prove source integrity. Re-indexing from a stored parse snapshot copies existing image bytes to new revision keys where needed, with explicit references and quota accounting; it does not require reparsing. Current per-element asset uniqueness avoids shared-object deletion ambiguity but means retained revisions can duplicate binary bytes.

### 8.4 Tables, deletion, failure cleanup, and quotas

Structured table content stays in `document_elements.table_data` with schema version, ordered columns and row matrix; preserve Markdown and captions. A crop is optional for current visual fidelity, not a replacement for structured table data. Keep cell text/type/null semantics tested against API/export and the old content hash.

Deleting a document first sets a tombstone and revokes active processing publication. Reads, SSE, search, generation, and assets immediately deny access. A controlled cleaner removes source and all revision assets via Storage API, treating already-absent objects as success. Only after verified removal does it finalize database cascade. Retry failures with bounded backoff; retain the row/keys until cleanup succeeds. In-flight Groq work may finish/bill even after deletion; do not publish its response or resurrect document/evaluation state.

Run periodic reconciliation of stale pending uploads, expired leases, failed revisions, and tombstones. Compare objects and references under controlled owner/document prefixes, with a grace window (proposal: 24 hours for abandoned uploads/builds). Quarantine/report unknown objects before removing them; migration backups are not automatically disposable. Do not delete an asset of an active revision. Old unreferenced revisions can be removed after an approved recovery window, but evaluation-bearing revisions need explicit retention handling.

Proposed initial budgets requiring approval: 100 MB per user, an application soft threshold at 800 MB and admission stop around 900 MB, and 10 MB reserved extracted-assets budget per in-flight paper. These are application budgets, not claimed Supabase policy settings or guarantees. Shared organization usage can reduce available headroom. Reserve quota in a serialized transaction before accepting concurrent uploads; reconcile reservations to actual bytes and release failed-job reservations safely. A fixed-purpose global-admission function may inspect totals without exposing other users' usage. Stop with a clear limit message instead of silently omitting required assets or changing image quality. Quotas should be configurable without adding a billing/entitlement framework.

## 9. Supabase Auth and Google OAuth/OIDC

### 9.1 Email/password and session lifecycle

Use Supabase Auth's sign-up, password sign-in, sign-out, password-reset email, and password-update flows. Supabase owns password hashing/credential storage. A trusted Auth-user-created trigger creates exactly one profile with role USER; profile-trigger failure can block registration and must be tested/monitored. Optional display metadata must never determine role or ownership.

Recommend verified email for email/password signup and provider-verified identity for Google. Registration UX must distinguish “check your email” from an authenticated session; unconfirmed signup must not enter the workspace. Password reset routes establish a recovery session, let the user choose a new password through Auth, then clear/re-establish session state as appropriate. Use generic user-facing reset responses and resend cooldowns.

For the existing React SPA, recommend one browser Supabase JS client with OAuth **PKCE**, SDK-managed refresh, `onAuthStateChange`, and standard persistent session storage. This is a product/security choice requiring approval: browser-readable persistent tokens improve returning-user UX but are exposed to successful XSS. SessionStorage reduces persistence to the tab; memory-only storage requires sign-in after reload; a FastAPI session/BFF with HttpOnly cookies offers a different security boundary but adds refresh handling, CSRF protection, and infrastructure/session state. Do not implement two competing session systems. If the cookie/BFF alternative is selected, redesign file/SSE transport and callback ownership before implementation.

For the recommended SPA, retain tokens in the Auth client's supported storage only, attach current access tokens to Axios/fetch, never put them in URL query parameters, and let the SDK coordinate refresh. On 401 refresh/retry once when appropriate; do not automatically replay non-idempotent uploads/generation after an ambiguous network failure. On logout/account change abort SSE/requests, clear private caches/document views, revoke object URLs, and reset Phase 1 answer state. Distinguish app authentication failure from a Groq credential error so Axios does not refresh an unrelated user session.

Supabase sessions use short-lived JWTs and rotating refresh tokens. Offline JWT verification does not immediately revoke a token on logout. Default access-token validity is commonly one hour; exact project expiry is unverified. The Free plan does not include the documented advanced time-box/inactivity/single-session controls. For immediate app suspension, check `profiles.is_active`; for sensitive admin operations, add a narrow session-validity check if immediate sign-out invalidation is required. Do not promise global instant logout through JWT/RLS alone. [Auth sessions](https://supabase.com/docs/guides/auth/sessions).

The built-in email sender is not appropriate for public registration/reset: current docs restrict it to organization-team addresses and a very low rate (2/hour). Configure custom SMTP before real email onboarding, with domain authentication and verified delivery; SMTP cost/provider selection remains unresolved. Google can be tested separately while email is not ready, but email/password is not considered complete without delivery verification. [Custom SMTP](https://supabase.com/docs/guides/auth/auth-smtp).

### 9.2 Google configuration and flow

Google authentication goes through Supabase, using OAuth 2.0 with OpenID identity scopes. FastAPI accepts the resulting **Supabase access token**, not a Google access/ID token. Request only `openid`, email, and profile; no Drive access, offline Google refresh token, or Google API token persistence is needed. Supabase owns the confidential Google code exchange; Google client credentials stay in provider configuration. [Google's OAuth credential/redirect guidance](https://developers.google.com/identity/protocols/oauth2/web-server).

| Configuration owner | Required manual actions after approval |
|---|---|
| Google Cloud Console | Select/create Cloud project; configure Google Auth Platform branding, audience, support/contact information, appropriate test users while in testing, and basic identity scopes; create a Web application OAuth client. Configure allowed JavaScript origins for the local frontend and production origin. Store client ID/secret securely. Move to production audience/complete any applicable Google verification before public launch. |
| Google redirect URI | For this hosted Supabase project: `https://odhvvdqecmqyapmlfqmk.supabase.co/auth/v1/callback`. Copy/check the Dashboard provider callback. This is different from the React callback. |
| Supabase Dashboard | Enable Google provider with Google client ID/secret; retain provider security checks. Configure Site URL and exact app redirect allowlist. Verify email provider, email confirmation, password policy, SMTP/templates, API keys, and signing keys. |
| Local frontend | Prefer one canonical origin `http://localhost:5173`; allow `/auth/callback` and `/auth/reset-password` there. If `127.0.0.1` is used, explicitly configure its distinct origin/routes too. Local React can use hosted Supabase; this does not use the local Supabase callback port. |
| Production frontend | HTTPS canonical origin, exact callback/reset routes, SPA host rewrites for these routes. Do not leave unrestricted production wildcards or arbitrary external `next` redirects. |
| Optional local Supabase stack | Its provider callback is `http://127.0.0.1:54321/auth/v1/callback`; use separate local secrets/config and a separate Google client if appropriate. No stack/CLI installation is authorized by this planning task. |
| Backend | Supabase URL/issuer/audience, verification mode and JWKS/Auth endpoint, DB connection settings; no Google client secret is needed by FastAPI for this design. |

The browser starts `signInWithOAuth` for Google with an allowlisted React callback. The callback exchanges the one-time code with the PKCE verifier exactly once, handles cancellation/expiry safely, fetches `/api/me`, and navigates to a validated relative return route. Clear the callback code from the address bar and avoid logging it. React StrictMode/remounts must not cause duplicate code exchange. Google first login creates an Auth user/profile; returning login resolves the existing Auth UUID. [Official Google setup and PKCE callback](https://supabase.com/docs/guides/auth/social-sign-in/auth-google).

Supabase documents automatic linking for appropriate same-email identities with protections around unconfirmed identities; manual identity linking is an authenticated, configurable feature. Let Supabase enforce this policy. Do not merge application profiles/documents by comparing emails and do not accept a frontend-selected owner UUID. Email/password then Google, Google then password, unconfirmed email conflicts, cancellation, and already-linked identities all require test cases. Recommend no manual linking UI initially; add it only using the supported authenticated flow after reviewing current provider behaviour. Data ownership always remains Auth `sub`, including after email changes. [Identity linking](https://supabase.com/docs/guides/auth/auth-identity-linking).

### 9.3 Proposed environment responsibilities

Names below are a proposed future configuration contract; no variables were changed or secrets fetched for this plan.

| Location | Variables / values | Exposure |
|---|---|---|
| Frontend build | `VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY` | Public build values; only publishable key. |
| FastAPI | `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `DATABASE_URL`, approved pool size/timeouts, explicit `ALLOWED_ORIGINS`, JWT issuer/audience/verification configuration | Backend-only; DB password in secret storage. JWKS URL derived from fixed trusted project URL. |
| Worker/cleaner | Restricted worker `DATABASE_URL`/separate connection identity, `SUPABASE_SECRET_KEY` where unavoidable, scratch/quota/concurrency settings | Server-only secret, isolated from user-facing code paths and logs. |
| Provider runtime | Existing `JINA_API_KEY`, `GROQ_API_KEY` | Backend/worker secret storage; preserve models and current integration. |
| Supabase provider settings | Google client ID/secret and SMTP credentials | Dashboard/secret configuration only; never `VITE_*`. |

Prefer modern publishable/secret API keys where supported; these are distinct from Auth JWT signing keys and direct database credentials. Confirm actual project key types before adopting configuration. Remove the development admin-key mechanism only after authenticated admin access passes tests; never keep it as a production fallback. [Supabase API keys](https://supabase.com/docs/guides/getting-started/api-keys).

## 10. USER/ADMIN authorization and RLS

### 10.1 Trusted role model

`profiles.role` is a text CHECK with two values. An enum is also valid but adds migration friction for little value; a roles/join table is unnecessary without multiple simultaneous roles or permission management. Supabase JWT `role='authenticated'` is a database/API role and **does not mean application USER or ADMIN**.

New Auth users receive USER from a trusted minimal trigger, ignoring any `role`, `is_admin`, or owner value in signup metadata. The first ADMIN signs up/verifies identity normally; an operator verifies their Auth UUID through Dashboard and promotes that specific profile in a separately approved administrative action. Do not match a hardcoded email as the authorization rule. Initially role changes and account disable/enable remain operator-only, with a recorded operational audit; no self-service promotion or public role-change API.

FastAPI fetches the current profile role/active state on each authorized request; frontend `/api/me` uses that result for navigation. Do not use user_metadata, frontend state, editable profile fields, or an unverified JWT claim for privileges. Avoid long-lived role caches; demotion must take effect on the next request even if the access token is still valid. The admin RLS predicate also reads the current profile. If role claims/hooks are added later, they are an optimization with refresh/staleness implications, not a replacement for this authority. [RLS and authorization metadata](https://supabase.com/docs/guides/database/postgres/row-level-security).

### 10.2 Route authorization matrix

| Route/function group | Required access | Scope |
|---|---|---|
| Minimal health, landing, Auth entry/callback | Public | No private document/configuration detail. |
| `/api/me` and private library | Authenticated active USER or ADMIN | Own profile/documents. |
| Upload/list/detail/status/progress/outline/tables/figures/images/exports/delete | Authenticated active USER or ADMIN | Resolve owned live document **before** cache, task, or Storage access. |
| Retrieval status/search and synthesis | Authenticated active USER or ADMIN | Own active ready compatible revision; authorize before provider calls. |
| All evaluation records/labels/metrics/draft/import/export | Authenticated active USER or ADMIN | Own documents, including requests without a document filter. |
| All four `/api/admin/usage/*` APIs and `/admin/usage` route | Active ADMIN | Global Groq metadata only. |
| Ingestion/cleanup/retention | Dedicated infrastructure identity | Only defined job/object operations; not an application ADMIN session. |

Return 401 for missing/invalid authentication and 403 for a valid non-admin session at admin APIs. Return indistinguishable 404 for unknown versus foreign documents, revisions, elements, tasks, or evaluation records. Reject IDs in query/body/path/CSV unless every parent belongs to the verified caller. UUID opacity helps avoid guessing but is not an authorization control.

ADMIN gets USER access to **their own papers**, plus global usage dashboard access. No “admin OR owner” policy is allowed on papers, chunks, evaluations, or assets. A later support-access feature would require explicit authorization and auditing.

### 10.3 Database identity propagation and policy contract

Create a separate migration/table-owner identity and a dedicated API login, provisionally `researchlens_api`, that owns no tables, has no `BYPASSRLS`, cannot create schemas/roles/functions, and cannot assume privileged roles. Review default privileges and revoke public/anon access. Keep application schema outside the Data API allowlist; authenticated Storage callers receive only required helper execution, not unrestricted table CRUD.

For each short API database transaction:

1. Validate the token independently, obtaining immutable subject/session identity.
2. Borrow a connection and begin a transaction. Set a small validated `request.jwt.claims` payload with `set_config(..., true)` (transaction-local), including the verified `sub` and appropriate authenticated identity. Never forward raw user-supplied claims or role values to database settings.
3. Check current active profile. Run parameterized queries with explicit owner/document/revision predicates. RLS independently requires `auth.uid()`/ownership and an active profile.
4. Commit/rollback before returning the connection. No session-global user setting and no autocommit queries that lose the local identity.

RLS must use `USING` for visibility/modification and `WITH CHECK` for inserted/updated ownership, with column grants or controlled functions preventing owner/source/role changes. RLS alone cannot prevent an owner from changing a trusted status field if UPDATE grants are too broad. Profile role/is_active writes are unavailable to the API login. Publication/lease/state mutation uses reviewed fixed-purpose functions; normal users cannot make a revision ready by posting JSON.

Telemetry can use a fixed-purpose insert function callable only by the backend database login, which assigns the owner from its verified transaction context and checks any document attribution. This avoids granting usage-table INSERT to browser/database `authenticated` users or adding a broadly privileged telemetry connection. Its counters/cost fields come from trusted provider instrumentation; no frontend API accepts these fields.

Use FORCE RLS on application tables where appropriate, and ensure real tests use the actual non-owner runtime login; migration-owner tests can conceal bypasses. Helper functions for self/admin/Storage predicates must avoid policy recursion. A self-profile SELECT can support a current-role helper without granting visibility to other profiles. Security-definer helpers have fixed search paths, fully qualified objects, restricted execute grants, and no user-controlled SQL/role switching.

Worker access necessarily processes multiple owners, but must be narrower than a general service-role connection. A NOLOGIN operational function owner can have explicitly scoped queue access. The worker login executes a claim function returning only one job's document/owner/revision and fencing token, then uses job-scoped operations that verify the active lease, expected document, permitted state, and owner activity. No worker endpoint accepts arbitrary SQL or arbitrary bucket/object prefixes. Its RLS/grants permit only the claimed job's artifact access; queue selection/cleanup functions are carefully reviewed privileged exceptions. A stale worker may not overwrite a replacement worker's checkpoints/publication.

All user-side DB and Storage checks are complementary: backend checks prevent unauthorized operations/provider costs, database RLS prevents cross-user rows on a missed filter, Storage policies prevent bypass through direct object requests, and grants prevent privilege escalation through trusted columns. A backend/worker credential compromise remains a material boundary; RLS cannot turn a trusted processor into an untrusted client.

## 11. FastAPI integration strategy

### 11.1 Approach comparison

| Approach | Benefits | Costs/risks | Recommended use |
|---|---|---|---|
| Direct PostgreSQL | Explicit transactions, joins, exact vector queries, checkpoint/lease semantics, controlled pool | Must implement verified identity/RLS correctly; generic owner connections bypass protections | Primary application persistence through restricted Psycopg connections. |
| Supabase Python SDK / Data API | Convenient Auth/Storage API wrappers; forwarding user JWT enables gateway RLS | Multiple HTTP calls are not one transaction; vector/RPC design still needed; mutable shared auth clients risk cross-user sessions; additional dependencies | Optional narrow wrapper if justified, not the default database layer. |
| Hybrid | Direct SQL where transactional; Auth client in browser; existing httpx for Storage/Auth REST | More than one protocol, requiring explicit adapters/error contracts | Recommended; preserves FastAPI and minimizes unnecessary libraries. |

Propose reviewed Psycopg 3 with a small pool and a pgvector parameter/codec strategy. Use async pool/API queries or offload synchronous DB work to avoid blocking the event loop; worker may use synchronous connections. Parameterize vector values using a supported registered codec or validated vector literal bound as a parameter with `::vector(1024)`, never SQL string concatenation. Benchmark serialization before adding another library solely for vector encoding.

New dependencies are limited to the approved DB driver/pool, frontend Supabase Auth client, and reviewed JWT cryptography library where needed. An ORM, Redis, Celery, a separate Groq SDK, and a backend Supabase SDK are not necessary for this initial design. Record versions in a reproducible dependency manifest during implementation, including current parser versions to protect migration compatibility.

### 11.2 Token verification

Preferred: if Dashboard confirms asymmetric signing keys, validate with a maintained JWT library and the fixed project's JWKS endpoint:

`https://odhvvdqecmqyapmlfqmk.supabase.co/auth/v1/.well-known/jwks.json`

Validate signature with a configured algorithm allowlist, expected issuer `https://odhvvdqecmqyapmlfqmk.supabase.co/auth/v1`, authenticated audience, expiry/not-before, UUID subject, and valid user-token context. Reject anonymous/service-role/API-key tokens and algorithm confusion. Cache public keys with bounded expiry and refresh once for an unknown key ID; never fetch a token-provided JWKS URL. Key rotation/revocation needs tests. If the project uses legacy/symmetric keys, use a server-confirmed Auth `/user` lookup with httpx and cross-check validated identity/required claims rather than collecting a JWT signing secret casually. Fail closed on validation uncertainty. [Signing-key guidance](https://supabase.com/docs/guides/auth/signing-keys).

Browser session data is useful for sending tokens but is not server authorization evidence. Auth `/user` can refresh the user record when required; do not assume an offline verified token proves current account/session existence. Recommend a restricted session-existence check for admin endpoints using verified `session_id` and `sub`, with no broad API grants to `auth.sessions`; normal requests still use active-profile/expiry checks. This gives clearer admin logout invalidation while keeping ordinary requests lightweight. Exact behaviour must be tested against the project's Auth configuration.

### 11.3 Connections, transactions, and runtime lifecycle

For a persistent IPv6-capable server, prefer direct PostgreSQL. For IPv4-only persistent hosts, use Supavisor session pooling. Transaction pooling suits ephemeral/serverless DB clients; confirm prepared-statement compatibility and disable client automatic preparation where required. All request identity state stays inside an explicit transaction, which is compatible with transaction-local settings. Choose the actual endpoint/custom-login syntax from the Dashboard after hosting is decided. Use SSL certificate/hostname verification where supported; do not disable TLS validation to make a connection work. [Database connection modes](https://supabase.com/docs/guides/database/connecting-to-postgres).

Initial **application** pool proposal: one API process with maximum 4 connections and a worker pool maximum 2, minimum 0–1, bounded acquisition timeout. These are not Supabase server defaults. Multiplying API workers multiplies client pools; reserve headroom for Auth/Storage/system connections. Release DB connections while Docling/Jina/Groq runs and while SSE is idle. Set statement/lock/idle-transaction timeouts and graceful shutdown/recovery. No long-lived SSE transaction or session-level advisory lock that assumes a stable pooled server connection.

Use transactions for owner/hash dedup + quota reservation, revision/checkpoint insertion, publication pointer switch, evaluation label mutation, and deletion tombstone. Object upload/removal is an idempotent outside-transaction operation with reconciliation. Pass identity/usage context explicitly across `asyncio.to_thread`; do not assume mutable globals or request-local state follows background jobs automatically.

Provider/storage/database failures must have separate error classes. Preserve useful Phase 1 errors while removing raw credentials/SQL/private paths/provider internals from user responses. Retry transient operations only where idempotent; an ambiguous Groq call must not be blindly replayed. On database failure private read/write endpoints return unavailable, not content from an unscoped old local cache. Usage/evaluation telemetry remains failure-isolated from otherwise successful retrieval/generation, with observable errors instead of silent permanent data loss.

### 11.4 API/frontend adaptation contract

Preserve existing document, retrieval, synthesis, outline/table/figure, export, progress, and admin response shapes where possible. Add `GET /api/me`, owner-scoped paginated `GET /api/documents`, and `DELETE /api/documents/{id}` with asynchronous deletion status. Persist `ingestion_task_id` separately from the fencing token. Map new internal status names to current UI `pending`/`processing`/`ready`/`error` and retain progress in 0–1 with current precision, stage names, details, and five stages.

A ready active revision may remain usable during a rebuild, even while rebuild progress is processing/failed. Retrieval readiness is derived from active revision compatibility, not only the latest document status. Record this distinction in API tests. Legacy links are resolved only within the authenticated owner's mapping and redirect to the UUID workspace; never expose a global hash lookup endpoint.

Frontend changes are Auth entry/reset/callback pages, session context, `/api/me`, library navigation, route gates, Bearer propagation, authenticated SSE/Blob transport, and hiding admin navigation for non-admins. Keep existing workspace views and dashboard tabs. Route guards improve UX; backend/RLS remain the security boundary. All private in-memory UI caches are cleared on identity change, including gallery modals and exports.

## 12. Groq dashboard persistence and admin integration

Keep `/admin/usage`, the four existing dashboard endpoints, existing tabs/charts/filter/pagination/refresh, and current response schema fields. Replace the key-entry modal/localStorage admin credential with normal session expiry/access-denied UX. Each endpoint independently requires active ADMIN and the database admin RLS predicate; hiding the menu is insufficient.

Record new logical Groq invocations in `llm_usage_records` with server-owned user/document/request context. Never record prompt content, questions, evidence text, raw provider errors, credentials, or bearer tokens. Preserve returned token validation and failure-isolated recording. Persist cost estimates rather than recomputing old records from a changed price table. New `cost_basis`/`usage_reported` fields make future reporting more honest without changing existing UI.

Implement SQL aggregation matching current semantics:

- Overview: success/failure/all request counts, token totals, cached/uncached prompt totals, cached-token share of prompt tokens, successful requests with cache hits, request cache-hit percentage, estimated-cost availability, and average **positive** latency.
- Cache tab: existing counts and UTC daily timeline, with the current success-only timeline logic and denominators preserved.
- Models: group by model after Groq provider filter; maintain success/failure counts, token/cache/cost/latency metrics and ordering.
- History: current model/status/date filters, inclusive end-of-day semantics, newest first, bounded page size (currently <=100), record count/total pages. Add stable ID tiebreaking for identical timestamps without rebuilding the UI.

Use NULL/empty/zero cost handling to match `pricing_available` rather than treating missing estimates as free requests. Failure records with zero provider usage retain their historical meaning. Current telemetry is an estimate of logical calls, not authoritative billed spend, and may undercount rejected/missing-usage responses or invisible SDK retries.

Import the 19 existing records preserving timestamps/model/counts/latency/success/errors/cost. User/document attribution is NULL because local telemetry never recorded it. Do not attribute all old costs to the first ADMIN merely because they import them. Validate overview/cache/models/history against the original JSON as a fixed fixture.

Recommend global Groq reporting visible only to ADMIN, while capturing user/document attribution for future admin diagnosis. Keep endpoint/UI Groq-specific for now and provider-aware storage underneath. Normal USER has no usage-table select grant or personal analytics endpoint. Initial retention proposal is 90 days, approved before cleanup; export content-free historical records before expiry if long-term totals matter. Retention means dashboard all-time totals cover retained records; do not silently claim lifetime totals after deletion. No aggregate-rollup table is necessary at initial traffic.

## 13. Legacy data migration and recovery

### 13.1 Treatment by data type

| Existing data | Recommended handling | Validation / reason |
|---|---|---|
| PDFs + sidecars | Direct byte-preserving upload; owner/UUID mapping | Full SHA-256, size, filename and original creation time; no global-owner inference. |
| Parsed metadata/elements/full Markdown | Reconstruct by parsing source PDFs with pinned current-compatible runtime, unless a complete trusted snapshot exists | Existing sidecars/chunk caches are insufficient to rebuild Structured Reader. Reparse is not re-embed. |
| Current chunks | Reconstruct from canonical parse and compare to cached ordered chunks | Exact text, heading-prefixed embedding input, page/element provenance, IDs/order/config. |
| Version-2 compatible Jina embeddings | Reuse only after checksum **and** identity/provenance validation | The observed 67-vector cache passes checksum but is not yet proven to match a current parse. |
| Version-1 Jina embeddings | Offline compatibility assessment; reuse only if model/task/normalization/input/provenance can be proven | Numeric dimensions alone are insufficient; otherwise selectively re-embed affected papers. |
| Retired-model or mismatched Jina vectors | Do not activate in Jina index | Different embedding spaces/configurations require current-model vectors. Retain originals in backup. |
| Figure PNGs | Direct reuse when corresponding element/provenance matches; otherwise reconstruct crop/image | Filenames alone do not establish revision identity. Validate bytes/hash and visual alignment. |
| Structured tables | Reconstruct DataFrame/Markdown from parse; store versioned JSONB | Preserve reader/API/export and canonical hash serialization. |
| Obsolete/orphan caches | Exclude from active import; archive initially | Cache keys may refer to prior inputs with no source PDF. Delete only in separately approved cleanup. |
| Groq usage | Direct content-free record import | Preserve estimates; unknown user remains NULL. |
| Evaluation main file | Import only runs with mapped owned document and validated revision | Keep labels/question/evidence snapshot; quarantine unresolved references. |
| Evaluation backup | Review separately, not automatic union | No shared run IDs observed, but user intent and semantic duplication unknown. |
| Query cache, process tasks, parser intermediates | Disposable; reconstruct state as needed | Not authoritative persistent data. Do not migrate transient questions/cache into shared public state. |

### 13.2 Migration procedure after approval

1. **Freeze and back up:** make an immutable, encrypted off-site/local snapshot of PDFs, sidecars, figures, caches, usage, evaluations, source revision, and dependency versions. Do not delete originals. Pause local writes for the final snapshot; exploratory dry runs can use earlier snapshots.
2. **Create an import manifest/journal:** assign an approved owner Auth UUID; map full PDF hash + source path → document UUID, canonical filename, legacy API/domain IDs, revision UUID, expected object keys, cache choice, statuses, and source checksums. The importer is a separately authorized operator tool, not a user API.
3. **Dry run with no provider calls:** validate source PDFs/sidecars, parse/chunk locally in pinned environment, compare caches, choose only one proven compatible index per paper, and report reuse/reparse/re-embed/quarantine decisions and estimated Jina tokens. Avoid constructing a service that automatically embeds during readiness checks. Get explicit approval for any required re-embedding cost before executing it.
4. **Trial import:** process one representative paper in a local/test Supabase environment, including reader, tables, figures, index, usage fixture, and owned evaluations. Validate object hashes and DB round trip. Do not use paid branching automatically.
5. **Idempotent batches:** create records/reservations, upload immutable objects, insert building revisions/elements/chunks, validate, then publish. Journal every operation; use owner/hash and document/index-key uniqueness. Resume missing batches without overwriting a ready artifact. Use source record IDs/journal mapping to avoid duplicate usage/evaluation records.
6. **Selective reconstruction:** only unproven/missing vectors trigger Jina passage embedding after approval. Successful validated prefixes survive retries. Do not embed all 14 cache files or every paper blindly. Model dimensions/configuration must remain unchanged.
7. **Reconcile and compare:** counts, source/asset hashes, metadata, ordered elements/chunks, content/config/input manifests, vector float32 checksums, reader/table/outline/export responses, query rankings/scores/citations, evaluation labels/metrics, and dashboard aggregates. Sample visually unusual tables and page provenance. Confirm no foreign-owner access with two users.
8. **Cutover:** freeze legacy writes, apply any final verified delta, switch the authenticated deployment to Supabase, and retain the legacy snapshot/journal through a defined recovery period. No uncontrolled dual writes, and no global local-cache fallback.

### 13.3 Failure handling and rollback

Each paper is independently resumable; incomplete building revisions never become queryable. A source object uploaded before a failed DB step can be matched by its manifest/expected path and reconciled. Failed asset/index checkpoints stay associated with the revision until retry or approved cleanup. A partial migration can be rerun without duplicate papers because full owner-scoped hashes and revision keys are stable.

Before public cutover, rollback means pointing the isolated test deployment back to the untouched legacy snapshot or restoring its known working runtime. After multi-user launch, rollback **cannot** safely mean exposing the old unauthenticated single-user server. Disable affected functions or restore the last secure Supabase-compatible deployment/active revision. Preserve/export newly created cloud data before any broader recovery. Logical database backups alone do not include Storage binaries; restore plans must account for both.

Recommend retaining legacy originals and the import journal for at least 30 days after acceptance, then explicitly approving disposal. Any account/document deletion during that period must also be handled in retained backups according to the chosen recovery/privacy policy; do not promise physical eradication while backups intentionally retain copies.

## 14. Costs, capacity, and deployment constraints

### 14.1 Current published Free-plan limits

These are **official published limits checked on 2026-11-09**, not confirmation that this project currently uses Free. Verify billing/organization usage before deployment. Quotas may change and some allowances are shared at organization level.

| Resource | Published Free allowance / behaviour | Practical effect |
|---|---|---|
| Subscription | $0/month; up to 2 active Free projects | A second isolated test project may fit, if an available slot exists. Do not create paid branches automatically. |
| Database | 500 MB per project | Includes application text/JSON/vectors/indexes and managed schema overhead; monitor real DB size, not only source PDF bytes. |
| Storage | 1 GB | Original PDFs and persisted extracted binaries share the allowance; local caches do not consume it unless imported. |
| Egress | 5 GB uncached and 5 GB cached, separate allowances | Not a freely interchangeable 10 GB quota. DB/pooler responses and private downloads can consume uncached egress. |
| Auth | 50,000 monthly active users | Email/password and Google through Supabase are normal Supabase Auth, not a separate app credential store. MAU is unlikely to be the first bottleneck. |
| Maximum file upload | Free global maximum 50 MB; bucket limits may be smaller | Backend/client exact-byte cap must match the actual bucket/global setting. |
| Compute | Nano shared CPU, up to approximately 0.5 GB RAM | Database memory only; it does not host FastAPI/Docling. Avoid unnecessary HNSW RAM/build pressure. |
| Nano connection settings | Published 60 database connections, 200 pooler client connections, default pool size 15 | Not 200 simultaneously active server queries. Small application pools leave managed-service headroom. |
| Nano disk | Published baseline 5 MB/s throughput | Cold scans/imports and large duplicated vector revisions can be slow; do not infer latency from warm arithmetic alone. |
| Inactivity | Low activity over 7 days can cause pausing | Portfolio demos need an operational resume check; no always-on guarantee. Current guide documents restoration within 1 year after pausing. |
| Backups | Free projects should make their own regular exports/off-site backups | Do not assume paid daily-backup/PITR protections or Storage-binary restoration. |
| Email/session restrictions | Built-in sender restrictions; advanced session lifetime controls require paid plans | Use custom SMTP and application active-profile/expiry checks rather than assuming public email or advanced session controls work. |

Sources: [pricing](https://supabase.com/pricing), [billing/quota scope](https://supabase.com/docs/guides/platform/billing-on-supabase), [compute/connections/disk](https://supabase.com/docs/guides/platform/compute-and-disk), [egress](https://supabase.com/docs/guides/platform/manage-your-usage/egress), [pausing/restoration](https://supabase.com/docs/guides/platform/free-project-pausing), [backups](https://supabase.com/docs/guides/platform/backups). Auth endpoint-specific rate limits also apply; verify current settings rather than treating MAU or unlimited API requests as unlimited authentication throughput. [Auth rate limits](https://supabase.com/docs/guides/auth/rate-limits).

### 14.2 Practical sizing

A pgvector value uses `4 × dimensions + 8` bytes, so `vector(1024)` is **4104 bytes** before row/TOAST/index/page overhead. Ten thousand vectors are about 41.0 MB (39.1 MiB); 25,000 are about 102.6 MB. JSON vectors are substantially larger on disk and on the wire. [pgvector storage reference](https://github.com/pgvector/pgvector).

| Scenario (assumption) | Raw vectors | Estimated total application DB | PDFs + used images | Assessment |
|---|---:|---:|---:|---|
| 10 users, 100 papers, 100 chunks/paper | 41 MB | Roughly 85–170 MB | 250 MB at 2 MB PDF + 0.5 MB assets/paper | Plausibly within Free with headroom; measure actual element/text sizes. |
| 25 users, 250 papers, 100 chunks/paper | 103 MB | Roughly 210–400 MB | 625 MB at same asset assumption | Near DB/Storage headroom once revisions, managed tables, evaluations and backups are considered. |
| 250 papers, 250 chunks/paper | 257 MB | Could exceed 500 MB after text/elements/overhead | 1.75 GB if 5 MB PDF + 2 MB assets/paper | Free likely insufficient without retention/capacity decisions. |

These ranges assume one active revision per paper, no ANN index, moderate structured content, and bounded evaluation snapshots. They are not measured database allocations. Retaining a previous full revision can roughly double that paper's vector/text footprint. Actual current PDFs+PNGs are about **10.51 MB** total; the one proven-format cache has only 67 vectors (~275 KB raw pgvector payload). The other caches are not a prediction of future cloud size.

For egress intuition, downloading 1000 uncached 2 MB PDFs is ~2 GB; downloading 10,000 chunks' full vectors on every query can consume the allowance much faster than returning a handful of passages. SQL cosine and bounded owner/revision caches help without changing ranking. An authenticated proxy can also incur separate backend-host bandwidth costs; Supabase egress and host egress are distinct bills.

Usage/evaluation history is small now but grows with questions and stored passage snapshots. Use pagination, retention, and size/import caps. Measure `pg_total_relation_size`/Dashboard DB size, Storage bytes, egress, pool waits, query latency, and ingestion memory during implementation. A weekly capacity review is enough initially; no monitoring SaaS is required.

### 14.3 Hosting and upgrade policy

Supabase replaces persistence/Auth; it does not remove the need to host FastAPI and the Docling runtime. Heavy parsing, model initialization/downloads, image generation, and CPU work are poor matches for short-lived request-only/Edge Function execution. Prefer a persistent container/VM with a bounded worker, persistent model cache or prebuilt runtime image, and private disposable scratch. A 2–4 GB worker-memory target is a starting hypothesis to benchmark, not a proven requirement or instruction to buy hosting. Existing hardware can support a controlled demo; an always-available production service requires a chosen hosting/uptime arrangement.

Start with one ingestion at a time and small API/DB pools. Existing Jina limits are process-local, so increasing process count can multiply provider requests. Do not assume provider free credits, Groq account quotas, or a Supabase upgrade fixes Jina/Groq rate limits. Migration dry runs should estimate embedding token volume; preserve compatible vectors to minimize calls. Existing Groq cost estimates should remain labeled estimates until separately checked against official provider pricing/account billing.

No paid Supabase upgrade is recommended upfront. Upgrade only for measured DB/Storage/egress pressure, reliable non-pausing availability/backups, or compute contention after simple improvements. Current Pro pricing starts at **$25/month**, with additional project/compute/usage charges possible; this is not an all-inclusive budget for FastAPI hosting or SMTP. Avoid paid IPv4 add-ons when the included session pooler meets the host's needs, and avoid paid custom domains/branches/image transforms without a concrete requirement. [Current pricing](https://supabase.com/pricing).

Maintain encrypted database exports and separate Storage-object backups with a manifest. Rehearse restore into an isolated environment and verify PDFs/images and ownership, not just row counts. Free is acceptable for a portfolio pilot with acknowledged recovery/availability limits; it is not a substitute for a tested recovery plan.

## 15. Security scope and original Phase 2 coverage

### 15.1 Required migration safeguards

Identity validation, immediate role lookup, owner-scoped SQL/RLS, private object policies, admin-only analytics, evaluation isolation, explicit CORS, no user-controlled privileged columns, secure secret placement, safe storage paths, and authorization before caches/provider calls are requirements of this migration. They cannot be deferred while claiming multi-user isolation.

Before a pilot, also require enforced upload byte/type limits, bounded ingestion concurrency/scratch/assets, controlled quota reservation, bounded import/page-size handling, parameterized SQL, and rejection of malformed IDs. These are the minimum operational envelope for introducing remote persistence, not the entire Phase 2 programme. Safe user/profile/data deletion and stuck-job cleanup are part of ownership lifecycle.

Untrusted PDFs, questions, captions, tables, and Markdown must remain data. Do not execute SQL/code suggested by documents or grant an LLM privileged database access. React should escape paper text; any HTML/Markdown renderer must be reviewed for XSS and unsafe links. Never cache private API responses in public CDN/service-worker routes. Cookies would require explicit CSRF design; Bearer requests still require HTTPS, XSS controls, and a restricted origin/redirect policy.

Current API allows generation model/temperature and ranking overrides. Preserve the default models/algorithms. Before public registration, decide whether to restrict those overrides to server-approved values and bounds; this can change optional UI/API behaviour and needs approval. Do not let a user select arbitrary expensive models or unbounded ranking/resource parameters simply because authentication exists.

### 15.2 Provisional mapping to Phase 2

| Security/resource concern | Migration coverage | Work still required after migration |
|---|---|---|
| Authentication / credentials | Supabase email/Google, JWT validation, verified signup flow | Full abuse/login/reset testing, SMTP operations and any chosen advanced session controls. |
| Document/data ownership | Backend authorization + RLS + private Storage + cache isolation + evaluation ownership | Ongoing penetration/regression tests and future sharing/support-access policies. |
| Admin access | USER/ADMIN model, fresh ADMIN checks, all usage APIs protected | Future admin functionality requires explicit authorization and audit scope. |
| Secret exposure | Backend-only provider/DB/worker keys, no privileged frontend values | Verify/rotate the credential-like example value; complete repository/log secret audit under separate approval. |
| Upload limits / cleanup | Exact byte cap, private paths, basic validation, leased jobs, quotas, deletion reconciliation | Parser process isolation, page/time/memory/pixel limits, malicious-PDF robustness and cancellation hardening. |
| API/provider cost protection | Authorize before calls; reuse valid vectors; bounded ingestion | Per-user/IP request limits, daily token/spend budgets, generation concurrency and cross-process provider pacing. |
| Input validation | Schema IDs, imports, finite vectors, preserved Phase 1 checks | Query length/top-k/config/model allowlists, request-body limits for all endpoints, deeper CSV/Markdown/XSS testing. |
| Errors / availability | No unscoped fallback; retry-safe jobs, sanitized persistence errors | Comprehensive provider-error redaction, upstream failure handling, load/backpressure testing and abuse responses. |
| RAG correctness / prompt injection | Preserve existing deterministic citation/evidence acceptance | Semantic entailment and prompt-injection defences are not guaranteed by Supabase/RLS and remain separate roadmap work. |

This is a coverage assessment, not a claim to have implemented Phase 2. Reconcile with the actual original checklist before resuming that phase. Until the remaining public-resource/abuse gates are addressed, launch as a controlled pilot rather than unrestricted public registration.

## 16. Staged implementation roadmap

Every stage below is **future work requiring explicit implementation approval**. Keep production application/database changes separate from the current planning deliverable. Use a local/test environment first, existing dependency-free unit-testing conventions where practical, and small reviewable changes. No stage authorizes commits/pushes without a separate request.

### Stage 0 — Approve architecture and freeze compatibility evidence

| Item | Plan |
|---|---|
| Objective | Resolve material decisions and capture a reproducible baseline before changes. |
| Components affected | Plan, dependency/runtime inventory, source/data snapshots, test fixtures. |
| Database changes | None. |
| Backend changes | None until implementation approval; then establish reproducible dependency manifest and baseline harness. |
| Frontend changes | None. |
| Supabase configuration | Read/verify plan/region, network/connect dialog, keys, Auth/SMTP/redirects, DB/Storage settings; choose isolated test environment. |
| Tests required | Capture existing unittest/frontend test/build baseline in approved workspace; create frozen retrieval/table/reader/dashboard fixture expectations without paid calls. |
| Manual verification | Select hosting, legacy owner UUID, capacity, session/download/retention policies; review detailed Phase 2 checklist. |
| Dependencies | User architecture approval and access to required manual configuration. |
| Risks | Parser version drift and missing original configuration can invalidate legacy cache compatibility. |
| Rollback | No production changes; keep baseline/source snapshots. |
| Completion criteria | Decisions recorded, baseline reproducible, test environment/cost scope approved. |

### Stage 1 — Database foundation and permission boundary

| Item | Plan |
|---|---|
| Objective | Establish reviewed schema/RLS/grants without changing live retrieval behaviour. |
| Components affected | New migration/persistence configuration layer and isolated database. |
| Database changes | Seven tables, constraints/indexes, approved vector extension activation, profile trigger, role/ownership helpers, restricted API/worker roles and publication/lease primitives. |
| Backend changes | Minimal approved driver/pool, settings validation, restricted transactional identity adapter; no replacement of current pipeline yet. |
| Frontend changes | None. |
| Supabase configuration | Confirm unexposed application schema, SSL/connection mode, actual pool settings; no bucket/Auth-provider configuration needed in this stage. |
| Tests required | Migration apply/rollback rehearsal in isolation; FK/uniqueness/state checks; real-runtime-role RLS and pool identity-leak tests; malicious role/owner/status writes denied. |
| Manual verification | Inspect resulting schema, granted roles/functions and advisors; verify anonymous/direct Data API access denied. |
| Dependencies | Stage 0; explicitly approved dependencies and test database changes. |
| Risks | Testing with table-owner credentials masks RLS; recursive helpers or a broken Auth trigger can block signup. |
| Rollback | Revert isolated schema/deployment to snapshot; production remains on baseline. Never drop production data to “rollback” a reviewed migration. |
| Completion criteria | Schema/grants/RLS/function tests pass with actual login identities; no application features regressed. |

### Stage 2 — Auth sessions and USER/ADMIN access

| Item | Plan |
|---|---|
| Objective | Introduce working email/Google sessions and trusted roles in a closed test deployment. |
| Components affected | Auth dependencies, `/api/me`, route authorization, React session/callback/reset/navigation, dashboard gate. |
| Database changes | Validate profile creation/backfill in test environment; operator provisions first ADMIN by verified UUID. No user role-write API. |
| Backend changes | JWT/JWKS or online Auth verification, active profile/admin dependency, explicit CORS and authorization scaffolding. Existing local-data deployment stays isolated; no public multi-user legacy storage. |
| Frontend changes | Auth forms/PKCE callback/reset, session context, route gates, token propagation; preserve existing UI. Remove shared admin-key controls only when new checks work. |
| Supabase configuration | Operator configures email/Google provider, SMTP/confirmation/templates, exact redirects and signing keys; Google Cloud client/audience/scopes. |
| Tests required | Signup/confirmation/login/logout/refresh/reset, provider cancellation/account linking, forged/expired/wrong-project tokens, role escalation/demotion, admin direct API denial. |
| Manual verification | Use one ADMIN and two USER test accounts; email delivery and both Google/new-returning flows; reload/expiry and protected route behaviour. |
| Dependencies | Stage 1; manual Google/SMTP/origin settings and chosen session policy. |
| Risks | SMTP restrictions, duplicate callback exchange, redirect errors, stale roles, tokens left in UI/cache. |
| Rollback | Disable new Auth paths in isolated deployment and return to baseline demo; do not reopen public legacy data or development-key access. |
| Completion criteria | Both Auth methods work, profiles are trusted, all admin APIs deny USER, and no unauthenticated private test surface remains. |

### Stage 3 — Storage, parsed persistence, and durable ingestion lifecycle

| Item | Plan |
|---|---|
| Objective | Persist PDF/structured artifacts and recover jobs without process/local-file dependence. |
| Components affected | Upload/state/document persistence, worker, parser/extractor adapters, source/asset transport, progress modal, private library. |
| Database changes | Documents/building revisions/elements, quota reservations and lease/checkpoint operations; no ready publication before stage 4 completes vectors. |
| Backend changes | Streaming upload, per-owner dedup, private Storage adapter, bounded scratch/worker, durable progress/status, owned list/delete/tombstone/cleaner. Hydrate/test domain snapshots. |
| Frontend changes | Personal library, authenticated fetch SSE/poll fallback, authenticated image/export Blob paths in Reader/gallery/modal; exact-byte upload limit. |
| Supabase configuration | Create two approved private buckets, MIME/size limits and exact-reference policies; isolate worker secret. |
| Tests required | Two-user object denial, cache-before-auth regression, partial upload/assets, DB failure after upload, lease expiry/stale-worker writes, duplicate upload race, deletion/reconciliation, DataFrame/hash round trip. |
| Manual verification | Upload/table/outline/figure/export smoke checks; restart worker/API, observe job recovery and private download behaviour. Use internal fixtures for building artifacts; do not expose incomplete revisions. |
| Dependencies | Stages 1–2 and approved file/quota/deletion policy. |
| Risks | Storage/DB atomicity gap, parser RAM/temporary disk, filename-induced content hash drift, missing frontend image paths. |
| Rollback | Stop test worker/admission, retain object references and building artifacts, return isolated demo to baseline; retries use durable journal/state. |
| Completion criteria | Source/artifacts survive restart, all transports enforce ownership, lifecycle failure tests pass; jobs can pause at indexing for the next stage. |

### Stage 4 — PostgreSQL embeddings and exact retrieval parity

| Item | Plan |
|---|---|
| Objective | Complete persistent RAG indexes while preserving retrieval/citation behaviour. |
| Components affected | PostgreSQL vector-store adapter, readiness/hydration, existing retriever/generation integration. |
| Database changes | Populate chunk/vector checkpoints and manifests; atomic ready publication/pointer switch; no HNSW. |
| Backend changes | First load persisted vectors into unchanged NumPy retriever. Then add exact SQL-cosine path behind an internal gate after parity tests; keep Python ranking/citation assembly. Preserve partial resumption and no implicit reindex. |
| Frontend changes | Existing retrieval/Ask/Answer contracts retained; only status/ownership adaptation if needed. |
| Supabase configuration | No extra services or paid indexes. Confirm vector schema/codec and role permissions. |
| Tests required | Cache/content/config/version mismatch denial, corrupt/missing/wrong-dimension/zero vectors, ordered prefix recovery, all intents/boosts, score aliases, float32/ties, exact IDs/pages/elements/citations, no-evidence/no-Groq call. |
| Manual verification | Ask representative overview/method/results/limitations/reference questions; compare evidence, pages and brackets to baseline; restart without reparse/re-embed. |
| Dependencies | Stage 3, frozen compatible query/vector fixtures, approved numerical tolerance. |
| Risks | Premature ready state, vector rounding/checksum drift, generic raw-top-k reranking, stale active revision. |
| Rollback | Keep PostgreSQL persistence and NumPy path if SQL scoring differs; switch to previous active compatible revision if rebuild fails. Never fall back to another user's/global legacy cache. |
| Completion criteria | Persistent pipeline works end-to-end; NumPy parity passes; SQL default only if ordered output/tolerance gates pass or explicitly reviewed tie differences are approved. |

### Stage 5 — Evaluation ownership and admin-only Groq telemetry

| Item | Plan |
|---|---|
| Objective | Remove remaining global local stores without rebuilding working views. |
| Components affected | Evaluation/usage adapters and routers, existing Evaluation view and AdminUsagePage. |
| Database changes | Populate/run scoped evaluation snapshots and trusted usage rows; enable approved retention operation. |
| Backend changes | Scope every evaluation read/write/import/export/metric/draft to owned revisions; persist usage with validated identity and preserved aggregations. |
| Frontend changes | Keep existing dashboard tabs and evaluation UX; replace key modal, keep pagination/filter contracts and secure CSV downloads. |
| Supabase configuration | Verify usage RLS/helper grants and worker/telemetry insert authority. No normal-user usage SELECT. |
| Tests required | All dashboard fixture aggregates/filters, USER direct access denial, mislabeled/foreign CSV IDs, concurrent labels, duplicate telemetry retries, missing usage/cost, failure-isolated recording and retention semantics. |
| Manual verification | Compare all four admin tabs to legacy JSON, label/export/import own evaluations, confirm USER sees neither admin menu nor admin data. |
| Dependencies | Stages 2–4; approved usage/evaluation retention. |
| Risks | Global no-filter evaluation endpoints, imported historical IDs, recomputed costs, lost JSON label updates. |
| Rollback | Restore prior secure adapter/deployment snapshot in isolation; retain rows/journal. Public launch remains closed if evaluation isolation is incomplete. |
| Completion criteria | All durable data types are scoped correctly; UI/metric contracts preserved; no authoritative local usage/evaluation store remains. |

### Stage 6 — Validated legacy import

| Item | Plan |
|---|---|
| Objective | Bring selected local papers/telemetry/evaluations into the approved owner account without avoidable embedding calls. |
| Components affected | Separately authorized importer, snapshots, journal and validation reports. |
| Database changes | Idempotent owner/document/revision/chunk/usage/evaluation inserts under controlled operator authority. |
| Backend changes | Migration-only adapters/reporting; no algorithm/model change. |
| Frontend changes | No rebuild; inspect imported library/workspaces/dashboard. |
| Supabase configuration | No new services; verify available quota before importing. |
| Tests required | Dry-run matching, byte/hash manifests, reparse/cache compatibility, one-paper trial, repeated/partial import, CSV aliases, dashboard counts, retrieval/citation/visual comparisons. |
| Manual verification | Approve owner UUID, backup-file handling and any selective Jina calls; review quarantine report and sample all content types. |
| Dependencies | Stages 0–5; selected owner, backup/recovery policy and cost authorization. |
| Risks | Legacy identity ambiguity, version-1 cache incompatibility, missing artifacts, accidental duplicate/imported evidence mismatch. |
| Rollback | Keep original snapshot; unpublish/revert imported revisions using journal and secure test environment. Reconcile objects before final row removal. |
| Completion criteria | Every selected source is imported/validated or explicitly reported as quarantined; reusable compatible embeddings reused; counts/metrics and ownership match. |

### Stage 7 — Secure cutover and controlled pilot

| Item | Plan |
|---|---|
| Objective | Make Supabase authoritative and validate real deployment reliability with limited users. |
| Components affected | Deployment, secrets/origins, complete React/FastAPI pipeline and operations. |
| Database changes | Final verified delta import; no destructive schema cleanup required. |
| Backend changes | Enable approved Supabase adapters; disable authoritative/unscoped local fallbacks; keep one bounded worker and small pools. |
| Frontend changes | Deploy Auth/library/secure transport flow with existing workspace/dashboard. |
| Supabase configuration | Production HTTPS redirects/origins, closed pilot admission, actual capacity checks, operator secrets, backup schedule/resume procedure. Google testing users/invited email accounts must match the pilot strategy. |
| Tests required | Full regression, two-user authorization matrix, browser end-to-end, concurrency/latency/resource checks, restart/expired session/provider/Storage/DB outage tests and restore rehearsal. |
| Manual verification | Complete registration→upload→reader→RAG→evaluation→delete journey; ADMIN telemetry; cross-user denial; check Dashboard usage and private caching. |
| Dependencies | Stages 1–6, chosen hosting/SMTP, verified backups and operational owner. |
| Risks | Free pausing, compute cold starts, quota/egress, unseen provider limits, partial rollout or secret exposure. |
| Rollback | Deploy previous secure Supabase-compatible build, retain cloud writes, restore last good revision/snapshot where needed, or disable admission/functions. Never expose unauthenticated legacy server. |
| Completion criteria | Multi-user persistence/Auth/admin analytics work, all acceptance gates pass, operational limits/rollback documented, no unrelated app functionality regressed. |

### Stage 8 — Migration acceptance and return to original Phase 2

| Item | Plan |
|---|---|
| Objective | Accept the migration and reconcile remaining Security & Resource Protection tasks. |
| Components affected | Reviewed migration results and the original roadmap. |
| Database changes | None unless a separately approved follow-up is necessary; deferred cleanup requires explicit consent. |
| Backend changes | No automatic Phase 2 implementation. |
| Frontend changes | None automatically. |
| Supabase configuration | None automatically. |
| Tests required | Acceptance report from completed stages; preserve security/retrieval regression suites. |
| Manual verification | User reviews migration acceptance, backup expiry/disposal and exact original Phase 2 coverage. |
| Dependencies | Stage 7 and original Phase 2 checklist. |
| Risks | Assuming Auth/quota basics eliminate provider-spend and parser-abuse risks. |
| Rollback | Keep pilot limited and retain recovery copies until explicitly accepted. |
| Completion criteria | Supabase migration accepted; remaining Phase 2 work explicitly scoped/approved before unrestricted launch. |

## 17. Testing and validation strategy

Use existing unittest and frontend testing/build conventions; add tests for meaningful security/data-integrity boundaries rather than mirroring SQL implementation. Tests run in isolated databases/temp storage and mock paid providers by default. Approved external smoke tests are a separate small budget. Suggested implementation checks are `python -m unittest discover tests`, `npm --prefix frontend test`, `npm --prefix frontend run build`, and the repository's lint command where applicable. None were run during this planning task.

| Test layer | Required evidence |
|---|---|
| Baseline contract | Reader/detail/outline/tables/figures/export schemas, progress 0–1 semantics, score aliases, citations and dashboard fields match frozen current fixtures. |
| Domain persistence | Full Markdown, canonical filename/element order, DataFrame round trip including duplicate headers/missing cells, provenance origin/bboxes/charspans, content/config hashes and chunk input hashes survive storage/hydration. |
| Vector/retrieval | Model/dimension/task matching, validated vector prefix/order, float32 checksum, exact NumPy parity, all query intents, ranking overrides/ties/negative raw scores, ready-only/no silent reindex. |
| RAG Phase 1 | Fresh evidence each question, completed-response/usage/citation checks, no-evidence refusal makes no Groq call, frontend response validation and stale-request protection unchanged. |
| JWT/roles | Signature/issuer/audience/expiry/algorithm/wrong-project/anon/secret rejection, refresh/callback errors, no signup ADMIN, immediate demotion/disable, admin sign-out/session handling. |
| Backend authorization | For USER A/USER B/ADMIN/anonymous, exercise every documents/progress/image/export/retrieval/synthesis/evaluation/admin route; ADMIN remains owner-only for papers. Check no provider calls on foreign IDs. |
| RLS/grants/direct access | Actual runtime roles, forged owner/status/role attempts, no Data API grants/exposure, policy helper permission/recursion, transaction-pool identity isolation after commit/rollback/errors, no broad worker query privilege. |
| Storage | Foreign path/object denied, unexpected source upload blocked, no client overwrite/asset insertion/deletion, authorization before cached bytes, signed-URL expiry if approved, no public response cache. |
| Lifecycle/recovery | Crash before/after Storage upload/DB checkpoint, stale lease fencing, duplicate concurrent upload, deletion during parse/generation, retry cleanup/orphan reconciliation, no queryable partial revision. |
| Evaluation/admin | CSV foreign IDs/unmapped revisions/import-size limits, concurrent label locking, current precision@k/MRR semantics, all dashboard denominators/UTC/date/page filters, historical costs unchanged, no USER usage access. |
| Browser flow | Email verification/reset/Google cancellation/new-returning/linking, reload/refresh/account switch, SSE reconnect/abort/polling, all Reader/gallery/modal image paths, downloads, hidden/denied admin route, object URL cleanup. |
| Capacity/operations | Controlled concurrent requests, one ingestion worker, realistic large/corrupt PDFs, pool wait/DB p95, Docling peak RAM/scratch, quota races, Free-pause/recovery messaging, database+binary restore rehearsal. |

Release acceptance requires exact ownership denial across the full route matrix, no privileged frontend keys, secure provider configuration, persistent ready state after process restart without implicit reparse/re-embed, preserved retrieval/citations/reader/dashboard, accounted import/quarantine results, successful restore rehearsal, and an acknowledged closed-pilot resource envelope. SQL-cosine parity is an independent gate; the application can retain the unchanged NumPy scorer with PostgreSQL persistence if numerical ordering is unresolved.

## 18. Risks, limitations, and approval decisions

### 18.1 Material risks

| Risk / limitation | Mitigation or next verification |
|---|---|
| Storage/Auth/compute settings are not fully observable through MCP | Verify Dashboard manually before configuration; distinguish empty tables from enabled providers. |
| Canonical filename and legacy IDs affect cache identity | Preserve source metadata and map UUIDs outside domain records; dry-run parse/chunk comparison. |
| Most local caches are legacy/unproven | Reuse only proven model/input/provenance; selective re-embedding needs cost approval. |
| DataFrame/PIL objects do not directly serialize to PostgreSQL | Versioned table codec plus separate binary references and exact hash/reader tests. |
| Privileged DB/Storage identities can defeat RLS | Non-owner API login, restricted worker functions, separate secrets and direct-runtime-role tests. Worker compromise remains privileged. |
| DB/Storage jobs are not atomically transactional | Immutable keys, leases/fencing, checkpoints, tombstones and reconciliation. |
| JWT/signature checks alone do not immediately revoke sessions | Fresh active role/profile checks; admin session check; document accepted token-lifetime trade-off. |
| Persistent SPA tokens can be stolen by XSS | Approve storage policy; escape paper data/CSP/safe renderer; BFF is a material alternative. |
| Exact SQL and NumPy have floating-point/tie differences | Persist first, gate SQL scoring independently, keep NumPy fallback. |
| Free capacity and availability are limited | Measure actual DB/Storage/egress; keep pilot bounded; backups/resume procedure; upgrades only on evidence. |
| Existing telemetry may undercount actual provider spend | Preserve historical data and label estimates; add usage-present/cost-basis metadata; separate billing reconciliation. |
| Migration does not finish all Phase 2 abuse protection | Closed pilot; explicitly scope provider budgets, request limits and parser isolation afterward. |
| Current reproducible dependency manifest is missing | Establish approved manifest and pinned parser runtime before import. |

### 18.2 Decisions requiring review

Approval of this document is **architecture approval only** unless the user explicitly authorizes implementation. Recommendations below are proposals, not implicit permission to configure accounts, write data, install dependencies, or spend money.

| Decision | Alternatives and trade-offs | Recommendation | Approval required? |
|---|---|---|---|
| Backend/worker hosting | Persistent host supports warm Docling/leases; ephemeral server needs durable execution and tighter time/memory planning; existing local host is cheapest but not always available. | Persistent FastAPI container/VM and one bounded worker; choose provider after benchmarking. | **Yes; unresolved host, region/network and budget.** |
| Legacy owner/data scope | First ADMIN owns old papers; designated USER owns them; start fresh/archive all. Old usage has no user attribution. | Select one verified Auth UUID for papers/evaluations; keep usage attribution NULL. | **Yes; no owner inferred.** |
| Initial capacity/quota | Small pilot versus larger library affects PDF/asset/DB headroom; restrictive caps affect uploads. | Plan 10 users/100 papers, test 250-paper scenario; exact 50 MB file cap, 100 MB/user and global headroom budgets as proposed. | **Yes; confirm capacity and cap UX.** |
| Session storage | Persistent SPA storage gives convenient returning sessions but XSS exposure; sessionStorage/memory reduce persistence; BFF HttpOnly requires different refresh/CSRF/file architecture. | Supabase JS PKCE with persistent SPA session for this portfolio, conditional on XSS controls. | **Yes; security/UX boundary.** |
| Email provider/delivery/admission | Built-in sender supports limited testing; custom SMTP supports public verification/reset; open signup expands resource abuse surface. | Custom SMTP, verified email, closed pilot first; Google basic scopes. | **Yes; SMTP provider/domain/cost and admission policy.** |
| ADMIN document scope and provisioning | Admin-only global analytics versus broad private-paper access; operator promotion versus public management UI. | ADMIN owns only their papers, global Groq analytics; operator-only role changes by UUID. | **Yes; confirm security semantics.** |
| SQL connection/RLS strategy | Generic privileged DB login is easy but bypasses row security; Data API/RPC simplifies gateway identity but complicates transactions; restricted direct SQL needs careful grants/context. | Hybrid with non-owner direct PostgreSQL API login and narrow worker/Storage privileged operations. | **Yes; approve trust boundary and minimal dependencies.** |
| Schema/revision snapshots | Separate parse/index/entity tables reduce duplication for many versions but add complexity; seven-table versioned artifacts are simpler initially. | Seven tables, elements for sections/tables/figures, inline vectors, bounded evaluation JSONB. | **Yes, as architecture approval; routine field naming need not be separately approved.** |
| Retrieval backend | NumPy with persisted vectors guarantees best behavioural continuity; exact SQL reduces egress with numerical differences; ANN changes recall. | NumPy persistence gate, then exact SQL only after parity; no HNSW. | **Yes for scorer default/tie-policy changes; no separate approval needed for a routine index name.** |
| Private file delivery | Authenticated proxy/Blob gives per-request control but backend bandwidth; signed URLs simplify downloads but are transferable until expiry. | Proxy/Blob initially; two private buckets. | **Yes; approve bucket/delivery model, signed URLs only if later selected.** |
| Asset/revision/history retention | Keep every crop/revision/history for recovery versus storage cost; discard unused parser images; JSON evaluation snapshots contain private questions/passages. | Persist used images/structured tables; retain old good revision briefly, preserve evaluation-bearing revisions; 90-day usage, 30-day legacy recovery copies, 24-hour abandoned-build grace as initial proposals. | **Yes; confirm data ownership, deletion and history policy.** |
| Re-embedding and backup-file import | Reuse proven cache saves API calls; unproven cache risks stale evidence; backup evaluation file may be intentionally separate. | Dry-run classification, approve selective Jina costs; review backup independently. | **Yes before paid/external reconstruction and backup merge.** |
| Model/config overrides | Keep current optional caller overrides versus server allowlist/bounds for a public application. | Preserve defaults; restrict expensive/unbounded overrides before unrestricted launch. | **Yes for optional API behaviour changes.** |
| Paid infrastructure | Upgrade for guaranteed availability/capacity versus remain Free with a limited demo; paid branching/custom domain adds recurring costs. | Free initially, no automatic paid branch/upgrade/domain; benchmark and justify any purchase. | **Yes before cost commitments.** |
| Exact Phase 2 scope | Infer from title versus reconcile original requirements. | Obtain original checklist, mark migration-covered requirements and separately approve remaining work. | **Yes before Phase 2 implementation resumes.** |

Routine adapter boundaries, parameterized queries, immutable owner IDs, current-role checks, transaction-local settings, finite-vector validation, and authorization tests follow the approved architecture and should not require repeated permission requests during an authorized implementation stage. Any change to the material choices above should be brought back for review.

### 18.3 Review order

The most useful first answers are hosting/capacity, legacy-data owner, session/download model, and SMTP/admission policy. Review the schema and retrieval preservation next. Once architecture and a specific stage are explicitly approved, implementation can begin incrementally. Until then, this file is the only deliverable; the existing working ResearchLens application and Supabase project configuration remain unchanged.
