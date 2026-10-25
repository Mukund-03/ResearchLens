# ResearchLens System Architecture

## 1. Architectural Overview

ResearchLens is designed around a strictly decoupled, layered architecture. Ingestion, layout analysis, domain modeling, semantic embedding, local vector caching, retrieval, and presentation are completely isolated. Downstream NLP components interact exclusively with normalized domain models rather than raw parser internals or third-party SDK objects.

```
                    +------------------------------------+
                    |        Uploaded PDF / Bytes        |
                    +------------------------------------+
                                      |
                                      v
+--------------------------------------------------------------------------+
|                        Ingestion & Parsing Layer                         |
|                                                                          |
|  [DocumentParser (ABC)] <---+--- [DoclingParser]                         |
|                             |    - PDF Validation (%PDF magic bytes)     |
|                             |    - Error handling (empty, corrupt, etc.) |
|                             |    - PyPdfium2 backend & DoclingConverter  |
+--------------------------------------------------------------------------+
                                      |
                                      v (ConversionResult)
+--------------------------------------------------------------------------+
|                        Extraction & Mapping Layer                        |
|                                                                          |
|  [src/extractor.py: build_parsed_document]                               |
|   - Reading order traversal via doc.iterate_items()                      |
|   - Multi-column author normalization on Page 1                          |
|   - Structured table conversion to pandas DataFrame & Markdown           |
|   - Fine-grained provenance extraction (Page #, BBox, Charspan)          |
+--------------------------------------------------------------------------+
                                      |
                                      v
+--------------------------------------------------------------------------+
|                           Domain Model Layer                             |
|                                                                          |
|  [ParsedDocument]                                                        |
|   ├── DocumentMetadata (filename, pages, parse time, size)              |
|   ├── DocumentElement[] (id, type, text, level, bbox, DataFrame)         |
|   └── Pages Map (dimensions, element counts)                             |
|  [TextChunk] (chunk_id, doc_id, text, page_no, section_heading, meta)    |
|  [RetrievedPassage] (similarity_score, text, page_no, section, source)   |
+--------------------------------------------------------------------------+
         |                                                 |
         v                                                 v
+----------------------------------+   +-----------------------------------+
|      Semantic Chunking Layer     |   |      Embedding & Vector Layer     |
|                                  |   |                                   |
|  [src/chunker.py]                |   |  [src/embeddings.py]              |
|   ├── DocumentChunker (ABC)      |   |   ├── EmbeddingService (ABC)      |
|   └── LayoutAwareChunker         |   |   └── VoyageEmbeddingService      |
|       - Preserves exact text     |   |       - voyage-4-large (1024-dim) |
|       - Section heading tracking |   |       - input_type: doc / query   |
|       - Splits oversized cleanly |   |       - 1,000 / 120,000 limits    |
+----------------------------------+   +-----------------------------------+
         |                                                 |
         +------------------------+------------------------+
                                  |
                                  v
+--------------------------------------------------------------------------+
|                       Storage & Retrieval Layer                          |
|                                                                          |
|  [src/storage.py: LocalVectorStore]                                      |
|   ├── VectorStore (ABC)                                                  |
|   ├── Multi-Factor Cache Key: sha256(content :: config :: model :: dim) |
|   └── Atomic JSON vector persistence in .cache/embeddings/               |
|                                                                          |
|  [src/retrieval.py: SemanticRetriever]                                   |
|   ├── Retriever (ABC)                                                    |
|   ├── Cosine Similarity Ranking (float32 dot / norm)                     |
|   └── Top-5 Ranked Evidence Passages                                     |
+--------------------------------------------------------------------------+
                                  |
                                  v
+--------------------------------------------------------------------------+
|                           Presentation Layer                             |
|                                                                          |
|  [Streamlit UI: app.py, src/ui/components.py]                            |
|   ├── Cached Parser Engine (@st.cache_resource)                          |
|   ├── Sidebar Credentials (VOYAGE_API_KEY from .env or manual)           |
|   └── Multi-View Tabs:                                                   |
|       ├── 🎯 Find Evidence (Semantic Retrieval with voyage-4-large)     |
|       ├── 📖 Structured Reading View                                     |
|       ├── 📊 Tables Explorer (DataFrames + CSV Download)                 |
|       ├── 🖼️ Figures Explorer                                            |
|       ├── 📑 Document Outline (TOC)                                      |
|       └── 💾 Raw Markdown / JSON Export                                  |
+--------------------------------------------------------------------------+
```

---

## 2. Component Responsibilities

### Ingestion & Parsing (`src/parser.py`)
- **`DocumentParser` (ABC)**: Abstract interface specifying `parse(source, filename) -> ParseResult`.
- **`DoclingParser`**: Concrete implementation utilizing Docling with `PyPdfiumDocumentBackend`.
  - Performs defensive input validation (checks for 0-byte inputs and standard `%PDF` file signatures).
  - Configures pipeline options: `do_ocr`, `generate_page_images`, `do_table_structure`.
  - Wraps parsing exceptions in a structured `ParseResult` object.

### Extraction & Normalization (`src/extractor.py`)
- **`build_parsed_document`**: Iterates over Docling's AST in reading order.
- **Author Normalization**: `normalize_page1_frontmatter_reading_order` prevents multi-column author blocks from being interleaved into the document body.
- **Table Transformation**: Detects `TableItem`, extracting both DataFrames and Markdown.
- **Provenance Resolution**: Tracks page numbers, bounding boxes (`BoundingBox`), and character spans.

### Domain Models (`src/models.py`)
- **`ParsedDocument`**: Document root holding metadata, page dimensions, and query helpers (`compute_content_hash()`).
- **`DocumentElement`**: Self-contained representation of a structural node in reading order.
- **`TextChunk`**: Discrete chunk retaining chunk ID, document ID, exact text, page numbers, section heading, and element IDs.
- **`RetrievedPassage`**: Search result containing exact text, cosine similarity score, page number, section heading, and source identifier.
- **`ChunkingConfig`**: Configurable chunking parameters with deterministic configuration hashing.

### Semantic Chunking (`src/chunker.py`)
- **`DocumentChunker` (ABC)** and **`LayoutAwareChunker`**:
  - Reuses the extracted document representation without reparsing the PDF.
  - Retains section headings and page provenance across elements.
  - Preserves exact original text for evidence display.
  - Splits oversized elements recursively on paragraph, newline, and sentence boundaries without truncating text.
  - Generates deterministic, stable chunk IDs (`{doc_id}_chunk_{index:04d}`).
  - Suppresses journal metadata even when the layout engine splits it into adjacent fragments (e.g. `"13"`, `"IV"`, `"April 2025"`), assembling same-page fragment runs and dropping them only when the joined text matches a known publication pattern.

### Voyage AI Embeddings & Rate-Limiter (`src/embeddings.py`)
- **`EmbeddingService` (ABC)** and **`VoyageEmbeddingService`**:
  - Official SDK integration using `voyage-4-large`.
  - Employs `input_type="document"` for chunks and `input_type="query"` for questions.
  - Default 1024-dimensional float output (`output_dimension=1024`).
  - Batching: Conservative configurable budget defaulting to 8,000 tokens/batch (`max_batch_tokens=8000`) and 1,000 inputs/batch.
  - Token counting: Uses SDK `client.count_tokens` when available, falling back to conservative character heuristics.
  - Oversized text handling: Cleanly splits oversized inputs without silent truncation.
  - Rate limiting & pacing: `RollingWindowRateLimiter` enforces both 3 RPM and 10,000 TPM (with safety margin) over 60s windows across both document and query embedding requests.
  - Error resilience: Distinguishes `RateLimitError`, `AuthenticationError`, `APIError` (billing), and transient network errors. Honors `Retry-After` response headers with jittered backoff.
  - Credential security: API key is loaded from `VOYAGE_API_KEY` and never exposed in `__repr__`, logs, or exceptions.

### Local Vector Storage & Partial Cache (`src/storage.py`)
- **`VectorStore` (ABC)** and **`LocalVectorStore`**:
  - Persists vectors, exact text chunks, and metadata locally in `.cache/embeddings/` (no hosted vector database).
  - Deterministic 5-factor composite cache key: `sha256(content_hash :: config_hash :: model :: dimension :: embedding_version)`.
  - Partial batch persistence: `save_partial`, `load_partial`, and `delete_partial` ensure interrupted indexing resumes without re-embedding completed batches.
  - Invalidation triggers: Automatically misses cache if document content changes, chunk parameters change, the embedding model changes, or `embedding_version` is bumped after a chunker output change.
  - Atomic write: Employs temporary file creation and atomic replacement to prevent corruption.

### Semantic Retrieval & Indexing Lifecycle (`src/retrieval.py`)
- **`Retriever` (ABC)** and **`SemanticRetriever`**:
  - Embeds query with `input_type="query"` and calculates cosine similarity using NumPy.
  - Intent-Driven Section-Aware Ranking:
    - `classify_section_type`: Heuristic normalization identifying `ABSTRACT`, `INTRODUCTION`, `METHODOLOGY`, `RESULTS`, `CONCLUSION`, `LIMITATIONS`, `REFERENCES`, and `OTHER`.
    - `classify_query_intent`: Pattern matching categorizing user queries into `OVERVIEW`, `METHODOLOGY`, `RESULTS`, `LIMITATIONS`, `CITATION`, or `GENERAL`.
    - `compute_section_adjustment`: Bounded additive score adjustment (penalty of -0.05 on references for non-citation queries; +0.03 for target section matches).
    - Preserves raw cosine similarity explicitly on `passage.raw_similarity`, while sorting on `ranking_score`.
    - Pure cosine similarity fallback when section metadata is absent or ranking adjustments are disabled.
  - Edge-case defenses: Handles empty queries, whitespace, empty documents, and zero vectors gracefully without calling external APIs.
- **`SemanticRetrievalService`**: Orchestrator coordinating automatic indexing, partial batch caching, readiness checks (`is_document_ready`), and query-only retrieval.
  - Automatic indexing shifts document chunking and embedding to run immediately following extraction.
  - Guarantees that query execution never triggers document re-indexing for an already ready document.


### Retrieval Evaluation & Results Export Subsystem (`src/evaluation.py`)
- **`EvaluationRecord` & `EvaluationRun`**:
  - Independent data models capturing query, intent, complete passage text, rank position, page numbers, section metadata, raw cosine similarity, ranking score, and ground-truth relevance label (0, 1, 2, or None).
- **`EvaluationStore`**:
  - Thread-safe local persistence in `data/evaluation/evaluations.json` with atomic file writes.
  - Deterministic signature generation (`compute_signature`) preventing duplicate records on Streamlit reruns.
  - Bidirectional RFC 4180 CSV export and import/sync preserving labels and multiline quoted passage text.

### Grounded Generation Layer (`src/generation.py`)
- **`GenerationService`**:
  - Direct OpenAI-compatible integration with Groq API endpoint (`https://api.groq.com/openai/v1`).
  - Flagship model default: `llama-3.3-70b-versatile` (with `llama-3.1-8b-instant` fallback option).
  - Credentials secured via `GROQ_API_KEY` environment variable and Streamlit sidebar input.
  - Prompt Engineering: Strict scientific grounding prompt prohibiting external hallucination and instructing explicit numeric citations `[1]`, `[2]`.
  - Application-Side Citation Verification:
    - `extract_citations` scans generated text for citation patterns (`[1]`, `[1, 2]`, `[Evidence 1]`).
    - Resolves citations against actual `RetrievedPassage` objects using application-level metadata (page numbers, section headings, similarity scores).
    - Detects and rejects/flags hallucinated or out-of-bounds citations.
    - Flags refusal answers when evidence passages are insufficient.
  - Domain models: `GroundedCitation`, `GeneratedAnswer`.

### Presentation Layer (`app.py`, `src/ui/`)
- **`app.py`**: Entry point managing session state, sidebar controls, and multi-view navigation across 7 tabs (including `🧪 Evaluation`).
- **`src/ui/components.py`**:
  - `render_evidence_retrieval_tab`: Question input, "Find Evidence" action, top-k slider, evidence cards with similarity badges, and "➕ Add to Evaluation Set" action.
  - `render_evaluation_tab`: Evaluation metrics dashboard, CSV export download, CSV sync uploader, clear-all action, document/status filters, and in-app relevance label selectbox editor.
  - Existing reading, table, figure, outline, and export tabs preserved completely.
- **`src/ui/styles.py`**: Custom CSS classes for evidence cards, tags, badges, and relevance label indicators.

---

## 3. Data Flow

1. **Document Upload & Parsing**: User uploads PDF -> `DoclingParser` validates and parses -> `build_parsed_document` extracts canonical elements -> `ParsedDocument` saved in session state.
2. **Evidence Query Submission**: User enters query in "Find Evidence" tab and clicks "Find Evidence".
3. **Cache Evaluation**: `SemanticRetrievalService` computes a 5-factor cache key from `ParsedDocument.compute_content_hash()`, chunk config, model info, dimension, and `embedding_version` (bumped whenever chunker output changes).
4. **Embedding Generation / Hit**:
   - On cache hit: vectors and chunks are loaded directly from local disk in milliseconds.
   - On cache miss: `LayoutAwareChunker` chunks document -> `VoyageEmbeddingService` embeds chunks (batch limits enforced) -> `LocalVectorStore` saves cache atomically.
5. **Query Embedding & Ranking**: `VoyageEmbeddingService.embed_query(query)` generates query vector -> `SemanticRetriever` calculates cosine similarity against document chunk vectors.
6. **Evidence Presentation**: Top-5 ranked passages are rendered with similarity score, page badges, section headings, and exact original text.

---

## 4. Extension Points & Future Phases

- **Phase 3: Grounded LLM Synthesis & Research Q&A**:
  - Grounded answer generation using top evidence passages as citation context.
  - Interactive citation badges linking back to source pages and bounding coordinates.
- **Phase 4: Advanced Cross-Referencing & Bibliography Resolution**:
  - Citation resolution linking in-text bracket references to bibliography entries.
  - Formula rendering enhancements with KaTeX / MathJax normalization.

