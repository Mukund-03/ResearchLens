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

- [x] **Phase 2.4 Chunking Hygiene — Split Publication Metadata**:
  - **Problem**: Docling emits some journal stamps as separate elements (`"13"`, `"IV"`, `"April 2025"`), which bypassed per-element metadata filters and leaked page-1 boilerplate into retrieved evidence.
  - **Fragment Assembly (`src/chunker.py`)**: Added `is_publication_metadata_fragment()` and `find_split_publication_metadata()`. Same-page adjacent short fragments are assembled (max 4 fragments / 120 chars), with already-filtered elements such as DOIs treated as transparent. A run is suppressed only when joined text matches an existing publication metadata pattern.
  - **Cache Invalidation (`src/storage.py`)**: Bumped default `embedding_version` to `v3_split_metadata` so cached vectors generated from pre-fix chunk boundaries are not reused.
  - **Empirical Verification**: On the reference 9-page paper, 185 parsed elements produce 21 chunks; `"13"`, `"IV"`, and `"April 2025"` are suppressed while legitimate numeric content and reference DOIs remain.
  - **Regression Tests**: 4 new chunker tests covering suppression, fragment detection, safe retention of non-metadata numeric runs, and cross-page non-suppression (81 tests total, all passing).

## 3. Work In Progress
- [ ] No active code edits in progress. Split publication metadata suppression verified and complete.

## 4. Outstanding Tasks (Next Phases)
- [ ] **Phase 3: Grounded LLM Synthesis & Research Q&A**:
  - Synthesize direct answers to user queries grounded exclusively in retrieved evidence passages.
  - Interactive citation badges linking answers directly to source pages and bounding coordinates.
- [ ] **Phase 4: Advanced Cross-Referencing & Bibliography Resolution**:
  - Citation resolution linking in-text bracket references to bibliography items.
  - Formula rendering enhancements with KaTeX / MathJax normalization.

## 5. Known Limitations
- **Account Tier Limits**: Accounts without a payment method operate under 3 RPM and 10,000 TPM restrictions; automatic pacing pauses indexing between batches to adhere to these limits without errors.
- **Section Classification Heuristics**: Highly idiosyncratic non-standard section headers may be categorized as `OTHER`, gracefully falling back to pure cosine similarity without adjustments.

## 6. Immediate Next Step
- Solicit user feedback on the Evaluation interface and CSV export workflow.


