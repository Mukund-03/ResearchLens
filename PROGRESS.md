# ResearchLens Development Progress

## 1. Current Development Stage
**Stage**: RAG Guardrails Phase 1 — Deterministic Correctness & Reliability (Completed & Verified, 2026-11-08)

## 2. Completed Work
- [x] **RAG Guardrails Phase 1 — Deterministic Correctness & Reliability**:
  - Extraction accepts complete usable Docling output with source-page coverage/provenance checks; empty/partial/unusable results cannot silently become ready. Sparse equations, real tables, and image-heavy pages with usable content remain valid. Rejected results retain diagnostics.
  - Jina response validation enforces configured dimensions, finite numeric entries, exact count, and unique/ranged integer indices. Invalid responses never enter query cache or persisted indexes; oversized inputs fail without splitting logical vector mappings.
  - Full and partial vector caches now use validated format `2.0`, explicit ordered mappings, configuration identity, SHA-256 corruption checks, and atomic persistence with propagated errors. Current-document chunk/provenance comparison governs readiness and partial resumption. Cache-key version `v4_validated_index` invalidates older indexes; explicit reindexing rebuilds them.
  - Generation rejects malformed/empty/truncated/incomplete Groq responses and invalid citations with HTTP 502. Citation IDs and document/chunk/page/section provenance are validated against current evidence. This phase does not verify semantic claim support. Existing prompts, ranking, models, and fresh retrieval per question remain intact.
  - Frontend citation fields match the backend contract; all cited pages render. Runtime response validation and request-state resets prevent malformed responses or old answers/evidence being displayed as current results. Previous document sessions ignore late responses.
  - No new dependencies, services, models, schema migrations, or LLM calls. Architecture/acceptance decisions documented in `ARCHITECTURE.md` and `DECISIONS.md`.
  - Verification: **214 Python tests passed, zero failures/errors/skips**, using unittest discovery with external socket connections disabled and loopback permitted for FastAPI's in-process test infrastructure. The original real Docling PDF conversion test passed using installed local model assets. **8 frontend Node tests passed**; **frontend TypeScript/Vite production build passed**. Windows sandbox worker/temp-directory restrictions required verification outside the sandbox; no live Jina/Groq experiments, installs, or test deletions were used.
- [x] **Phase 4 Dedicated Admin API Usage Dashboard & Groq Prompt Caching Telemetry**:
  - **Zero-PII Backend Telemetry Store (`src/usage.py`)**:
    - Created normalized `UsageRecord` dataclass matching a future relational (PostgreSQL) schema: `id`, `timestamp`, `model`, `prompt_tokens`, `completion_tokens`, `total_tokens`, `cached_tokens`, `latency_ms`, `success`, `error_type`, `cost_estimate_usd`.
    - Strictly omitted all sensitive content: no user prompts, questions, paper text, or API credentials stored.
    - Built thread-safe, atomic file persistence (`data/usage/usage.json`) in `UsageStore`.
    - Analytical aggregation methods: `get_overview()`, `get_cache_stats()`, `get_model_stats()`, and `get_history()` (with pagination, status/model filters).
    - Configurable model pricing (`ModelPricing`) including Groq's 50% discount on cached input tokens.
  - **Failure-Isolated Generation Hook (`src/generation.py`)**:
    - Extracted `prompt_tokens`, `completion_tokens`, `total_tokens`, and `prompt_tokens_details.cached_tokens` from Groq responses.
    - Accurately timed end-to-end generation latency with `time.perf_counter()`.
    - Wrapped telemetry recording in isolated `try...except` blocks ensuring generation requests never fail if the telemetry store encounters an error.
    - Updated `GeneratedAnswer` domain model and schemas to pass structured usage metadata.
  - **Backend Admin Authorization Boundary (`src/api/auth.py`, `src/api/routers/admin.py`)**:
    - Secured admin endpoints (`/api/admin/usage/overview`, `/cache`, `/models`, `/history`) via `verify_admin_access` dependency.
    - Constant-time secret verification (`hmac.compare_digest`) against `ADMIN_API_KEY` with local fallback `dev-admin-secret-key-change-in-prod`.
    - Rejects unauthorized access with HTTP 401 and descriptive resolution guidance.
  - **Frontend Admin Dashboard (`frontend/src/pages/AdminUsagePage.tsx`)**:
    - Built dedicated administrative UI at isolated route `/admin/usage` (deliberately not linked in public main navigation).
    - Top bar with real-time refresh, API key management modal with local storage persistence, and connection status badge.
    - Overview KPIs: Total Requests, Token Consumption, Estimated Costs, Avg Generation Latency.
    - Dedicated Prompt Caching Analytics: Cache hit rate gauge, cached vs uncached tokens visual progress bar, and cumulative dollar savings.
    - Model Breakdown table with per-model tokens, success rates, and costs.
    - Request History log table with status badges, latency indicators, cache hit tags, error messages, and pagination controls.
  - **Automated Verification**:
    - 23 unit tests in `tests/test_usage.py` verifying usage parsing, cache hit rates, cost calculations, store persistence, pagination, failure isolation, and admin auth headers.
    - Total test suite: 177 unit tests passing 100% offline.
    - Production frontend build verified with zero TypeScript errors.
- [x] **Jina AI Ingestion Pipeline & Strict Provider Enforcement**:
  - **Single Active Provider**: Enforced `jina-embeddings-v5-text-small` (1024 dimensions) as the exclusive embedding provider in the active FastAPI backend (`src/api/state.py`), eliminating all Voyage AI runtime fallbacks.
  - **Explicit Failure Mode**: Resolved the silent failure where documents skipped embedding if the provider was unconfigured; pipeline now explicitly fails with `RuntimeError` and status `error`, exposing root cause.
  - **Cache & Re-Upload State Validation**: Updated document upload routing (`src/api/routers/documents.py`) and task reconstruction to check `retrieval_service.is_document_ready()` rather than blindly short-circuiting to `ready`.
  - **Structured Diagnostic Ingestion Logging**: Added comprehensive structured logs across pipeline stages (document start, layout elements/sections, chunks created, provider/model/dimension, request batching, vector counts received, cache storage completion) without leaking secrets.
  - **End-to-End Live Verification**: Verified full ingestion pipeline with Docling parsing, LayoutAwareChunker (21 chunks), live Jina API calls (`https://api.jina.ai/v1/embeddings`), 1024-dim vectors, local cache persistence, and semantic retrieval.
  - **Automated Test Suite**: 154 offline unit/integration tests passing (including 35 API tests, 23 embedding tests).
- [x] **Phase 1 Document Reader Baseline**:
  - Implemented domain models (`ParsedDocument`, `DocumentElement`, `DocumentMetadata`, `ElementType`, `BoundingBox`).
  - Implemented Docling parsing engine with `PyPdfiumDocumentBackend` for clean ligature decoding.
  - Implemented Page 1 multi-column front-matter reading-order normalization (`normalize_page1_frontmatter_reading_order`).
  - Implemented interactive Streamlit interface with 5 core tabs (Reading, Tables, Figures, Outline, Export).
- [x] **Phase 2 Semantic Retrieval & Rate-Limit Hardening**:
  - **Voyage AI Embeddings & Rate-Limit Pacing (`src/embeddings.py`)**:
    - Replaced standard-tier 120,000-token batch assumption with conservative configurable `RateLimitConfig` defaulting to 8,000 tokens/batch.
    - Implemented `RollingWindowRateLimiter` enforcing rolling-window constraints for both 3 Requests Per Minute (RPM) and 10,000 Tokens Per Minute (TPM) with a safety margin (500 tokens).
    - Integrated accurate SDK token counting (`count_tokens`) with heuristic fallback.
    - Added clean recursive text splitting for oversized elements without silently truncating text.
    - Handled `RateLimitError` separately from `AuthenticationError`, `APIError` (billing/payment), and transient errors.
    - Extracted and respected `Retry-After` response headers, using configurable fallback (21.0s) and jitter for rate-limit backoff.
    - Never expose API keys or secrets in logs, representations, or exceptions.
  - **Automatic Indexing Lifecycle & Partial Batch Persistence (`src/retrieval.py`, `src/storage.py`)**:
    - Shifted indexing lifecycle from lazy (on first search) to automatic (immediately after PDF extraction and chunking).
    - Added partial-batch persistence (`save_partial`, `load_partial`, `delete_partial` in `LocalVectorStore`) so interrupted indexing resumes from the last completed batch without re-embedding earlier chunks.
    - Enforced that `find_evidence` queries only embed the new question (`input_type="query"`) against existing local vectors without re-indexing document chunks.
    - Added `is_document_ready()` validation preventing search while indexing is in progress or failed.
  - **Streamlit Indexing Progress UI & Rerun Safety (`app.py`, `src/ui/components.py`)**:
    - Added dedicated processing status card tracking the 5 stages: (1) PDF extraction, (2) Text chunking, (3) Document embedding generation, (4) Saving embeddings, (5) Ready to search.
    - Displaying completed chunks, total chunks, progress percentage, and active rate-limit wait notifications.
    - Secured Streamlit rerun safety: changing widgets or filters does not restart indexing; cached vectors survive reruns.
    - Failed indexing preserves the extracted document and provides a "🔄 Retry Indexing" action.
  - **Automated Testing Suite (50 Unit Tests Passing 100%)**:
    - `tests/test_models.py`: 4 tests
    - `tests/test_extractor.py`: 4 tests
    - `tests/test_parser.py`: 4 tests
    - `tests/test_chunker.py`: 15 tests (including split publication metadata fragment suppression, cross-page non-suppression, and legitimate numeric content retention)
    - `tests/test_embeddings.py`: 15 tests (mocked voyage-4-large, batch limits, rate-limit pacing, Retry-After header, billing error, token counting, key security)
    - `tests/test_storage.py`: 9 tests (full cache, partial batch persistence, resumption, cache invalidation, deletion)
    - `tests/test_retrieval.py`: 8 tests (cosine ranking, top-5 limit, lifecycle ready checks, search blocking, partial resumption, query-only embedding)
    - `tests/test_retrieval_evaluation.py`: 10 tests (section-aware ranking, overview favoring abstract/conclusion over references, citation retrieval, methodology/results queries, missing metadata safety, ranking disabled fallback)
    - `tests/test_models.py`: 5 tests (RetrievedPassage serialization, defaults, and provenance integrity)
    - `tests/test_evaluation.py`: 11 tests (EvaluationStore persistence, duplicate prevention, relevance labels, CSV export/import, quote/newline preservation, error handling)
    - Total: 81 offline unit tests executing in ~5 seconds with zero real API calls or network dependencies.
- [x] **Phase 2.3 Retrieval Evaluation & Results Export Feature**:
  - **Isolated Evaluation Layer (`src/evaluation.py`)**:
    - Built standalone `EvaluationRecord`, `EvaluationRun`, and `EvaluationStore` completely decoupled from core retrieval logic.
    - Persistent local storage in `data/evaluation/evaluations.json` with atomic file writes.
    - Deterministic query run signatures (`compute_signature`) preventing duplicate additions upon Streamlit reruns.
    - Full passage text preservation, page numbers, rank positions, section metadata, raw cosine similarities, and ranking scores.
  - **Relevance Labeling (0 / 1 / 2)**:
    - Added `relevance_label` support (2 = directly relevant, 1 = partially relevant, 0 = irrelevant, None = unlabeled).
    - Interactive in-app selectbox editor updating local storage reactively.
  - **Standardized CSV Export & Re-Import**:
    - Downloadable CSV containing all 17 canonical evaluation columns with RFC 4180 quote and newline escaping.
    - CSV sync uploader safely matching records by ID and updating relevance labels.
  - **Streamlit Evaluation Tab & Query Action**:
    - "➕ Add to Evaluation Set" button in the Evidence Search results view.
    - Dedicated "🧪 Evaluation" tab in Streamlit displaying summary metric cards, action bar (Export, Import, Clear), document/status filters, and run history.
    - Persistent access across app restarts, also viewable in the welcome state.

- [x] **Phase 2.5 Evaluation Workflow Stability & Automated Draft Generation**:
  - **Durable Local Label Persistence**:
    - Relevance labels (`0 = Irrelevant`, `1 = Supporting Context`, `2 = Direct Answer`) are saved immediately to `data/evaluation/evaluations.json` via atomic file replacement upon widget interaction.
    - Wired `on_change` callback (`_on_relevance_label_changed`) directly to `EvaluationStore.update_record_label`, eliminating loss of labeling progress on app/browser restarts or unexpected reloads.
  - **Stable Question Selector Interface**:
    - Replaced the collapsible `st.expander` list with an active Question Selector (`st.selectbox`).
    - The selected question remains active across reruns and widget changes via stable session state keys (`eval_selected_run_id`).
    - Renders its 5 retrieved passages in a clean, stable layout without accordion collapsing or position jumps.
    - Added progress metrics: questions fully labeled, passages labeled, passages remaining, and label breakdown (2 / 1 / 0).
  - **Automated Grounded Draft Dataset Generation**:
    - Implemented `generate_draft_evaluation_dataset` in `src/evaluation.py` to extract grounded queries from indexed paper chunks without external API calls or cost.
    - Grounded in section headers, key scientific concepts, and section types; links questions to their `expected_chunk_id` for automated Top-5 Recall evaluation.
    - Explicitly labels test cases with `origin="synthetic_draft"` vs. `origin="manual"`, allowing users to review, filter, or clear draft cases independently.
- [x] **Phase 2.6 Evaluation Dataset Generator Hardening & Centralized Voyage Rate-Limiting**:
  - **Retrieval Interface Fix (`src/retrieval.py`, `src/ui/components.py`)**:
    - Fixed `AttributeError: 'SemanticRetrievalService' object has no attribute 'semantic_retriever'` by correctly utilizing `retrieval_service.retriever` and adding first-class `retrieve()` and `retrieve_batch()` methods on `SemanticRetrievalService`.
    - Directly reuses loaded document vectors (`cached_data[1]`) without re-generating document embeddings.
  - **Centralized Rolling-Window Rate-Limiter (`src/embeddings.py`)**:
    - Created a shared global singleton `_GLOBAL_RATE_LIMITER` ensuring all `VoyageEmbeddingService` instances share the exact same 3 RPM and 10,000 TPM rolling 60-second window across Streamlit reruns, background workers, and tabs.
    - Implemented batched query embedding `embed_queries(queries: list[str])` sending all draft questions in a single API call (~150 tokens), avoiding multiple discrete API calls and preventing rate-limit stalls.
    - Added an internal query embedding cache avoiding duplicate embedding requests for identical queries.
  - **Resilient Evaluation Dataset Generation & Resumption (`src/ui/components.py`)**:
    - Deduplicates draft queries against already stored evaluation runs before embedding or retrieving.
    - Resumes gracefully if interrupted without repeating completed embedding work or duplicating evaluation records.
  - **Regression Test Coverage**:
    - Added tests for `SemanticRetrievalService.retrieve_batch`, shared rate limiter singleton, batched `embed_queries` API requests, and draft generation resumption across `tests/test_retrieval.py`, `tests/test_embeddings.py`, and `tests/test_evaluation.py`.

- [x] **Phase 3 Grounded LLM Synthesis & Research Q&A (RAG Milestone 1 & 2)**:
  - **Groq Integration & Model Configuration (`src/generation.py`)**:
    - Direct OpenAI-compatible client integration connecting to official Groq API endpoint (`https://api.groq.com/openai/v1`).
    - Configured for `openai/gpt-oss-20b` default (with `openai/gpt-oss-120b` fallback).
    - API keys loaded purely from environment variables (`GROQ_API_KEY`, `VOYAGE_API_KEY`) and local `.env` files via `python-dotenv`.
    - Removed all raw API key input fields from the Streamlit sidebar; replaced with non-leaking Configured / Missing status indicators and setup guidance.
    - Placeholder-only `.env.example` committed; actual `.env` strictly git-ignored.
  - **Plain Text Answer Generation & Conservative Normalizer (`src/generation.py`)**:
    - System prompt strictly instructs model to avoid Markdown bold, italics, headings, decorative asterisks, and unnecessary quotes around ordinary phrases.
    - Implemented `clean_answer_markdown` function to conservatively clean accidental formatting while preserving mathematical expressions (`2 * x`), technical identifiers (`AES_256`), and citation brackets (`[1]`, `[2]`).
  - **Decoupled Architecture & Domain Models (`src/models.py`, `src/generation.py`)**:
    - `GroundedCitation` and `GeneratedAnswer` domain models maintain domain abstraction.
    - Application-side citation validation resolves claims against true document metadata, preventing hallucinations and detecting citation anomalies.
  - **Streamlined Professional RAG UI (`app.py`, `src/ui/components.py`, `src/ui/styles.py`)**:
    - Cohesive blue, white, and grey design direction avoiding excessive emojis and visual clutter.
    - Compact query submission layout: full-width question input with inline model selector, top-k number input, and submit button.
    - Clean typography in `.rag-answer-box` with readable line height.
    - Dedicated, compact `.citation-card` components displaying page provenance, section heading, cosine similarity, and exact passage text without excessive scrolling.
  - **Automated Testing Suite (112 Tests Passing 100% Offline)**:
    - 23 tests in `tests/test_generation.py` verifying prompt formatting, plain-text normalization, citation extraction and deduplication, out-of-bounds citation rejection, mocked generation, refusal handling, missing credential safety without remote calls, and verification that UI components never render or leak secret keys.
    - Full offline test suite: 112 tests passing in 7.4s with zero external network dependencies.

- [x] **Phase 1 Migration: FastAPI Backend Layer**:
  - Implemented decoupled REST API in `src/api/` with FastAPI, Pydantic v2 schemas, and dependency-injected `AppState`.
  - Created endpoints for document upload, processing status, structured document retrieval, vector evidence retrieval, grounded Groq synthesis, and evaluation dataset management.
  - Added Server-Sent Events (SSE) `/api/documents/{id}/events` providing truthful 5-stage document lifecycle progress.
  - Tested with offline mocked unit tests in `tests/test_api.py`.
  - Preserved existing Streamlit application on port 8501.

- [x] **Phase 2 Migration: Frontend Foundation, Landing Page & Groq Resilience**:
  - **Groq Integration Investigation & Hardening (`src/generation.py`, `src/api/routers/generation.py`)**:
    - Identified root causes: runtime `.env` changes were ignored due to single initial evaluation; generic exceptions masked actual errors; synchronous network calls ran on FastAPI main event loop.
    - Implemented `load_dotenv()` reloading and dynamic environment checks in `GenerationService.is_configured()` and `_get_client()`.
    - Added dedicated exception subclasses: `GroqAuthenticationError` (401), `GroqRateLimitError` (429), `GroqModelNotFoundError` (404), `GroqConnectionError` (504), `GroqAPIKeyMissingError` (503).
    - Added `sanitize_api_error` masking API keys and bearer tokens from all logs and client responses.
    - Offloaded synthesis invocation via `asyncio.to_thread` for non-blocking FastAPI async execution.
    - Verified 23 unit tests in `tests/test_generation.py` pass cleanly offline.
  - **React + Vite + TypeScript Frontend (`frontend/`)**:
    - Initialized Vite + React 19 + TypeScript + Tailwind CSS v4 in `frontend/`.
    - Configured centralized API client (`frontend/src/api/client.ts`) referencing `VITE_API_BASE_URL` with typed schemas.
    - Configured CORS in FastAPI allowing local frontend dev ports (5173, 3000).
    - Preserved zero-secrets frontend contract (API keys strictly maintained on backend).
  - **Landing Page Design & Scientific Research Aesthetic**:
    - Implemented visual palette: Deep Navy (`#0b1120`, `#172554`), Cool White (`#f8fafc`), Teal (`#14b8a6`), slate accents.
    - Full-screen Hero section with background grid, clear scientific branding, and headline.
    - `Navbar.tsx` displaying live Voyage AI and Groq backend connection pills and a direct link to the Streamlit companion.
    - PDF Drag-and-Drop + File Picker `Dropzone.tsx` with MIME/extension and 50MB file size validation, selected file preview card, and duplicate submission locking.
    - 4 Technical Feature Pillars (`FeatureSections.tsx`): Evidence-Grounded Research Q&A, Structured Paper Reading & Layout Navigation, Tables/Figures & Document Insights, Research Evaluation & Benchmark Exports.
    - Academic `Footer.tsx` with architecture badges.
  - **Truthful Processing Experience (`ProcessingModal.tsx`)**:
    - Animated research lens / scanning document loader.
    - Real-time progress tracking actual backend states: Validate & Hash -> Docling Layout Analysis -> Structure Normalization -> Semantic Chunking -> Vector Indexing.
    - Integrated Server-Sent Events (`/api/documents/{id}/events`) with automatic fallback to polling `/api/documents/{id}/status`.
    - Graceful error recovery with user-friendly error banners and retry action.
  - **Minimal Workspace Scope (`WorkspacePlaceholder.tsx`)**:
    - Post-processing placeholder on `/workspace/:documentId`.
    - Displays confirmed document metadata (document ID, filename, pages, structured elements, tables, figures).
    - Direct handoff link to the Streamlit application on port 8501 for immediate deep interaction.
    - Clean call-to-action to upload another paper.
  - **Build Verification**:
    - `npm run build` succeeds cleanly with 0 TypeScript errors.
    - Vite dev server running on `http://localhost:5173/`.

- [x] **Phase 3.5 Academic Visual & Architectural Redesign (Completed & Verified)**:
  - **Light Academic Research Design System (`#FDFCF8` Aesthetic)**:
    - Replaced the dark navy/cyan dashboard with a calm, scholarly academic palette:
      - Application background: `#FDFCF8`
      - Surface: `#FFFFFF`
      - Primary text: `#252821`
      - Secondary text: `#73766F`
      - Primary accent: `#626B45` (olive green)
      - Subtle gold accent: `#E9DFC0`
      - Muted surface: `#F5F4EE`
      - Border: `#EAE8E0`
    - Restrained 4–8px corner radii, zero emojis, refined typographic hierarchy.
    - Updated `Navbar.tsx`, `Footer.tsx`, `LandingPage.tsx`, `Dropzone.tsx`, `ProcessingModal.tsx`, `FeatureSections.tsx`, and `WorkspaceSidebar.tsx`.
  - **Genuine Desktop Split Ask & Answer (`AskAnswerView.tsx`)**:
    - Replaced vertical stack with genuine desktop two-column split layout:
      - Top: Compact query bar with input, Top-K selector, and "Ask Paper" button.
      - Left column (~45%): Supporting Evidence Passages with independent scroll, cosine similarity ranks, and section provenance.
      - Right column (~55%): Grounded Synthesis with independent scroll, model details, and verified bracket citations.
    - Interactive citation links: clicking citation chip `[1]`, `[2]` in synthesis smoothly scrolls to and highlights the corresponding evidence passage in the left column.
  - **Real Figure Extraction & Serving Endpoint (`documents.py`, `TablesFiguresView.tsx`)**:
    - Implemented `GET /api/documents/{document_id}/figures/{element_id}/image` endpoint with regex ID validation, disk cache (`data/figures/{doc_id}/{elem_id}.png`), and high-resolution on-demand extraction via `pypdfium2`.
    - Enabled `generate_picture_images = True` in `DoclingParser`.
    - Replaced placeholder bounding box cards in `TablesFiguresView.tsx` with real `<img>` rendering, click-to-enlarge modal dialog, and direct image download.
  - **Academic Structured Reader Flow (`StructuredReaderView.tsx`)**:
    - Replaced artificial paragraph cards with a clean continuous academic reading stream (standard paragraph spacing and typography).
    - Added collapsible left mini outline sidebar for rapid section jumping.
    - Clear page transition indicators (`Page N`) and clean formula block styling.
  - **Verification & Test Coverage**:
    - `npm run build` succeeds cleanly in 207ms with zero errors.
    - All 140 backend unit and integration tests passing 100% offline.

- [x] **Phase 3.6 Bug-Fixing & Data-Correctness Pass (Completed & Verified)**:
  - **Bug 1: Real Figure Extraction & Serving Pipeline**:
    - Root Cause 1: `DocumentElement` lacked a `.bbox` convenience property mapping `self.provenance[0].bbox`, causing `has_img` checks to evaluate to False. Added `@property def bbox(self) -> Optional[BoundingBox]` to `DocumentElement` in `src/models.py`.
    - Root Cause 2: Vite lacked an `/api` proxy in `frontend/vite.config.ts`, returning SPA `index.html` (text/html) instead of delegating to FastAPI on `:8000`, which caused the browser `<img>` to fail loading. Added `proxy: { '/api': { target: 'http://localhost:8000', changeOrigin: true } }`.
    - Root Cause 3: Uploaded PDF bytes and parsed documents were purely in-memory in `AppState`. Added durable disk persistence in `src/api/state.py` (`data/documents/{doc_id}.pdf` and `{doc_id}.meta.json`), background pre-extraction of figure images (`data/figures/{doc_id}/{elem_id}.png`), and automated recovery on server restarts.
    - Secure figure serving: `GET /api/documents/{document_id}/figures/{element_id}/image` in `src/api/routers/documents.py` validates path traversal, checks regex identifier safety, and delivers cached PNGs or extracts dynamically with `pypdfium2`.
    - Frontend figure components: `TablesFiguresView.tsx` and `StructuredReaderView.tsx` updated with real image rendering, spinners, error retry fallbacks, and modal enlargements.
  - **Bug 2 & 3: Container Constraints & Vertical Scrolling**:
    - Root Cause: In `frontend/src/pages/WorkspacePage.tsx`, the content view container `<div className="flex-1 overflow-hidden">` lacked flex column layout and `min-h-0`. Child view containers used `flex-1 overflow-y-auto` which expanded to full content height inside an unconstrained flex item, causing the outer container to clip all scrolling.
    - Added `min-h-0 flex flex-col` to `WorkspacePage.tsx` and ensured outer wrapper containers in `OutlineView.tsx`, `TablesFiguresView.tsx`, `EvaluationView.tsx`, and `ExportView.tsx` use `<div className="flex-1 min-h-0 h-full overflow-y-auto w-full">` with inner constrained content wrappers (`max-w-4xl mx-auto`).
    - Verified smooth vertical scrolling across all tabs without horizontal overflow.
  - **Bug 4: Cosine Similarity Scoring & Serialized Field Mapping**:
    - Root Cause: In `src/models.py`, `RetrievedPassage.to_dict()` serialized `similarity_score`, `raw_similarity`, and `ranking_score`, but the frontend expected `cosine_similarity`. As a result, `(passage.cosine_similarity ?? passage.score ?? 0)` evaluated both to `undefined` and fell back to `0.00`.
    - Added `"cosine_similarity": self.raw_similarity` and `"score": self.ranking_score` to `RetrievedPassage.to_dict()` in `src/models.py` and `EvaluationRecord.to_dict()` in `src/evaluation.py`.
    - Updated TypeScript interfaces in `frontend/src/api/client.ts` to include optional fields `cosine_similarity`, `raw_similarity`, `similarity_score`, `score`.
    - Replaced hardcoded `0.00` fallbacks in `AskAnswerView.tsx` and `EvaluationView.tsx` with robust checks `{typeof val === 'number' && !isNaN(val) ? val.toFixed(3) : 'N/A'}` and relabeled metric header to `Cosine:`.
  - **Table Extraction Validation**:
    - Inspected `ReasearchPaper2doc.pdf` (`media_1792414403138.pdf`) across all 10 pages; verified it contains 37 figures and genuinely 0 tabular elements.
    - Added unit test in `tests/test_api.py` (`test_get_document_tables_structured_columns_rows`) verifying that papers with tables parse columns and rows correctly into structured JSON.
    - Provided informative empty-state feedback in `TablesFiguresView.tsx` when papers contain no tables.
  - **Verification & Empirical Validation**:
    - 145 unit tests passing 100% offline (`python -m unittest discover tests`).
    - Frontend production build (`npm run build`) builds cleanly with zero errors.
    - Live end-to-end verification against running FastAPI (`:8000`) and Vite (`:5173`) confirmed 37 figures extracted, HTTP 200 PNG image delivery, and real cosine similarities (e.g. 0.5812, 0.5452, 0.5425) with zero Voyage rate-limit violations.

- [x] **Phase 3.7 Jina AI Embedding Migration & Streamlit Retirement (Completed & Verified)**:
  - **Streamlit Retirement**:
    - Officially retired Streamlit as an actively maintained application. React + FastAPI established as the sole primary application.
    - Preserved `app.py` and `src/ui/` as an unmaintained legacy prototype without adding dependencies or modifying its Voyage integration.
    - Cleaned up primary documentation (`README.md`, `PROJECT.md`, `AGENTS.md`, `ARCHITECTURE.md`, `DECISIONS.md`) to guide users exclusively to React + FastAPI.
  - **Jina AI Embeddings (`jina-embeddings-v5-text-small`) Integration**:
    - Implemented `JinaEmbeddingService` in `src/embeddings.py` adhering to `EmbeddingService(ABC)`.
    - Integrated with synchronous `POST https://api.jina.ai/v1/embeddings` using `httpx`.
    - Configured 1024 output dimensions, `"normalized": True`, and asymmetric task LoRA routing (`retrieval.passage` for document chunks, `retrieval.query` for search questions).
    - Configured rolling-window rate-limiting and token budgeting for Jina's 100 RPM and 100,000 TPM tier with `Retry-After` header extraction and jittered backoff.
    - Preserved `VoyageEmbeddingService` as an inactive fallback without dual-execution bloat.
  - **Cache Isolation**:
    - Deterministic composite SHA-256 cache keys incorporate the model name (`jina-embeddings-v5-text-small`), guaranteeing that new Jina vectors and legacy Voyage vectors remain cleanly segregated on disk without manual cache purging.
  - **FastAPI State & System Status**:
    - Updated `AppState.get_embedding_service()` in `src/api/state.py` to activate `JinaEmbeddingService` by default.
    - Updated `SystemStatusResponse` in `src/api/schemas.py` and `src/api/routers/system.py` to provide generic `embedding_*` fields alongside backward-compatible aliases.
  - **React Frontend Reflection**:
    - Updated `SystemStatus` interface in `frontend/src/api/client.ts`.
    - Updated `WorkspaceSidebar.tsx`, `Navbar.tsx`, `ProcessingModal.tsx`, `FeatureSections.tsx`, `LandingPage.tsx`, and `Footer.tsx` to display Jina AI status accurately.
  - **Verification & Test Coverage**:
    - Added unit test suite `TestJinaEmbeddingService` in `tests/test_embeddings.py` covering request construction, task routing, query caching, authentication errors, rate-limit retries, and cache isolation.
    - Verified all 153 tests pass 100% offline via `python -m unittest discover tests`.
    - Verified frontend production build succeeds cleanly via `npm --prefix frontend run build`.

## 3. Work In Progress
- [ ] Phase 3.7 complete. System is verified end-to-end.

## 4. Outstanding Tasks (Phase 4 Roadmap)
- [ ] **Phase 4: Advanced Cross-Referencing & Enhanced Visuals**:
  - Split-pane side-by-side reading view with synchronized PDF canvas annotations.
  - Direct bounding box coordinate highlighting for cited passages.
  - In-text bracket references linked to bibliography items.
  - Formula rendering enhancements with KaTeX / MathJax normalization.

## 5. Startup and Configuration Instructions

### Prerequisites
- Python 3.13+ virtual environment in `.venv/`
- Node.js v18+ with `npm`

### Backend Startup (FastAPI)
```powershell
.\.venv\Scripts\python -m uvicorn src.api.main:app --host 0.0.0.0 --port 8000 --reload
```
- API Base URL: `http://localhost:8000`
- Interactive API Docs: `http://localhost:8000/docs`

### Frontend Startup (React + Vite)
```powershell
cd frontend
npm install
npm run dev
```
- Frontend URL: `http://localhost:5173`

### Environment Configuration (.env)
Place the following keys in your root `.env` file (never commit this file):
```bash
# Jina AI API key (required for semantic chunking & retrieval)
JINA_API_KEY="your-jina-api-key-here"

# Groq API key (required for grounded RAG answer synthesis)
GROQ_API_KEY="your-groq-api-key-here"

# Admin API Key (required for accessing /admin/usage telemetry)
ADMIN_API_KEY="dev-admin-secret-key-change-in-prod"
```
Frontend `.env` in `frontend/.env`:
```bash
VITE_API_BASE_URL="http://localhost:8000"
```

### Accessing Admin Usage Dashboard
- Admin Dashboard URL: `http://localhost:5173/admin/usage`
- The dashboard is intentionally unlisted in the navigation menu.
- Configure or enter the `ADMIN_API_KEY` in the key settings modal inside the dashboard.

## 6. Known Limitations
- **Jina AI Free Tier Limits**: 100 RPM and 100,000 TPM restrictions enforced by centralized global rate limiter.
- **Groq Free Tier Rate Limits**: Standard TPM/RPM limits apply per model. Model defaults to `openai/gpt-oss-20b`.
- **Legacy Streamlit Prototype**: `app.py` is unmaintained and retained solely for historical reference.



