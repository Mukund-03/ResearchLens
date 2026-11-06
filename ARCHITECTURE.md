# ResearchLens System Architecture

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
- Application-side citation verification (`extract_citations`) maps generated brackets to source passages and flags out-of-bounds citations.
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
