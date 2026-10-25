# ResearchLens Development Progress

## 1. Current Development Stage
**Stage**: Phase 2 — Semantic Retrieval Milestone 1 (Completed & Verified)

## 2. Completed Work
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

## 3. Work In Progress
- [ ] Ready for user review and validation of Groq-powered Grounded RAG Q&A in the Streamlit UI.

## 4. Outstanding Tasks (Next Phases)
- [ ] **Phase 3.2: Enhanced Grounded Generation & Interactive Highlighting**:
  - Direct bounding box coordinate highlighting for cited passages.
  - In-answer interactive click-to-scroll to reading view elements.
- [ ] **Phase 4: Advanced Cross-Referencing & Bibliography Resolution**:
  - Citation resolution linking in-text bracket references to bibliography items.
  - Formula rendering enhancements with KaTeX / MathJax normalization.

## 5. Known Limitations
- **Account Tier Limits**: Voyage AI operates under 3 RPM and 10,000 TPM restrictions; centralized pacing pauses requests across instances to adhere to these limits without HTTP 429 errors.
- **Groq API Rate Limits**: Free tier Groq accounts operate with standard TPM/RPM rate limits per model.

## 6. Immediate Next Step
- Solicit user feedback on the Grounded Q&A (RAG) feature and test with user questions on research papers.


