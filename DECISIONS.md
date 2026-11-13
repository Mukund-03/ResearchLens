# Technical Architecture & Design Decisions

This document records significant technical decisions made during the development of ResearchLens.

## RAG Guardrails Phase 2 — 2026-11-12

- Preserve Supabase Auth, owner RLS/private buckets, restricted API/worker database roles, exact retrieval and the durable database job system. The survey's older local-file recommendations do not override the cloud implementation.
- Retain decimal 50 MB upload and existing user/global storage/database/pending caps. Add native structural preflight before registration and conditional durable cleanup on upload failure. Retry admission uses the same transactional quota locks as initial admission.
- Enforce parser budgets in terminable processes, with platform-specific OS controls. Permit the Windows virtual-environment launcher plus its interpreter inside one aggregate-budget Job Object. Linux seccomp/Landlock fail closed; Windows native access confinement remains a documented hosting prerequisite.
- Use one application retry owner, explicit transport/operation budgets and safe categories. No extra answer repair call or provider/model changes. Keep abandoned API work counted until it exits; reserve authentication/status capacity and bound SSE subscriptions.
- Default automatic search evaluation recording to false. Keep explicit content-bearing evaluation workflows and existing data. Preserve existing 90-day metadata-only usage retention; research/evaluation retention needs a product decision. Never turn corrupt optional telemetry into an empty successful store.
- Phase 1 audit limitations are recorded rather than expanded into Phase 3: geometry validation, source-download checksums and every-claim citation association are incomplete. Query zero/float32-invalid vectors were rejected narrowly to satisfy G25 failure classification; valid ranking is unchanged. No semantic support verification or retrieval calibration was introduced.
- Tests distinguish local PostgreSQL lifecycle/RLS (vector type substituted in the disposable fixture), actual Windows parsing/budgets, mocked providers and unverified hosted Linux/Supabase/Auth delivery. The migration and Compose file are preparation only.

## Supabase continuation decisions — 2026-11-10

- **OAuth/session ownership:** Retain the installed Supabase SDK's automatic PKCE exchange, persistence and refresh. Callback routes wait for the verified application profile; avoid a duplicate manual exchange. Use exact redirect paths and tab-stored safe return destinations rather than expanding dashboard allowlists.
- **TLS/configuration:** Load the real root `.env` without replacing host-supplied values. Supply the official public Supabase CA for hosted verified connections only when no operator CA was supplied. Keep configured TLS modes and explicit roots; never disable verification or use an owner login to fix connectivity. Both restricted logins now work after the operator corrected the API password privately.
- **Native email scope:** Keep the existing Resend → Supabase SMTP integration and configured ResearchLens sender. Customize existing confirmation/recovery/email-change slots; preserve notification toggles and unsupported passwordless/invitation/MFA flows. No separate Resend API, email backend or custom verification URL is needed.
- **Parser boundary:** Shared PDF crop code belongs outside API modules. Disable dotenv loading in the secret-filtered parser child so figure fallback cannot reload server credentials. Preserve crop pixels/coordinates and close native PDFium resources.
- **Acceptance/reporting:** Distinguish schema/provider configuration, local deterministic or mocked tests, real-database read-only checks and completed browser/paper flows. The 263/20 passing tests and build do not complete live migration acceptance. Continue the existing scope through four acceptance/hardening gates in `SUPABASE_STATUS.md`; leave broader Phase 2 research explicitly separate.

## Supabase implementation decisions — 2026-11-09

- **Approved scope:** Start a fresh application dataset. Do not import, back up, convert or delete historical local PDFs/assets/vectors/evaluations/usage. The planning report's earlier legacy-import assumptions are superseded.
- **Identity and authorization:** Supabase Auth exclusively manages email/credentials, including native verified email changes. Profiles contain application data and USER/ADMIN roles. Operator-controlled ADMIN grants analytics access only; papers remain private to their owner. Shared admin API keys and development fallback authorization are removed.
- **Database access:** FastAPI uses a non-owner, non-BYPASSRLS restricted role with transaction-local verified identity and scoped write functions; a separate restricted worker role manages durable fenced jobs. All seven application tables have RLS. Privileged Storage/Auth keys stay server-side and their operations require ownership/lifecycle checks.
- **Retrieval compatibility:** PostgreSQL persists ordered float32-compatible 1024-dimensional Jina vectors and domain provenance. Initial retrieval reloads the owned revision into the existing exact NumPy cosine/section-ranking implementation. No HNSW, algorithm/model change, arbitrary threshold adjustment or legacy cache fallback.
- **Operations:** One API process and one persistent/recoverable ingestion worker initially; bounded parsing/resources/quotas and retryable deletion. Docker/Compose are preparation only, with model cache/operator secrets still required. Hosting remains undecided and no service was purchased.
- **Acceptance:** Automated tests verify deterministic boundaries and fixture parity. Live two-user RLS/Storage, delivered Auth/OAuth flows, crash/deletion races, adversarial RAG and Linux operational checks remain required before completion/deployment claims. See `PROGRESS.md` and `SUPABASE_SETUP.md`.

## Phase 1 guardrail acceptance policy — 2026-11-08

- **Decision**: Enforce deterministic acceptance at extraction, provider responses, vector persistence/current-document loading, citation resolution, and frontend request boundaries. Keep existing Docling/Jina/Groq, JSON storage, plain-text prompts, and retrieval ranking.
- **Extraction rationale**: Full source-page records and coherent provenance are structural checks; word-count/density thresholds would incorrectly reject sparse or image-heavy research papers. Image-only documents without retrievable content cannot support the existing text RAG pipeline. Partial conversion or unusable table content blocks ingestion; optional presentation-export failures retain domain content and diagnostics.
- **Vector rationale**: Validate exact dimensions/cardinality/indices and finite entries before query caching or index writes. Indexed provider rows may arrive unordered, so mapping by already validated indices is required contract handling rather than repair. Reject oversized logical inputs rather than changing their cardinality.
- **Cache decision**: Bump the composite key to `v4_validated_index` and use file format `2.0`. Full/partial files require configuration identity, explicit ordered chunk mappings, a payload checksum, and strict validation on read and write. Recompare chunks with the current document before readiness/resumption. Atomic replacement prevents interrupted writes from appearing complete. Existing caches are deliberately invalidated; explicit reindexing incurs one-time Jina cost. SHA-256 is an accidental-corruption check, not a secret-key authenticity guarantee. No storage migration was introduced.
- **Generation decision**: Accept completed `stop` plain-text responses only, with consistent usage metadata when supplied. Reject truncation/invalid citation references with a controlled error rather than returning partial answers or automatically making another paid call. Repeated valid references across claims are legitimate; duplicates within one compound marker are malformed. Numeric bracket notation can be ambiguous in scientific prose; the existing numeric/Evidence citation convention remains, while nonnumeric scientific brackets are preserved.
- **Citation responsibility**: Index validation binds document/chunk provenance; generation binds returned evidence to that index; citation resolution binds numeric IDs to this retrieval's ordered evidence; serialization checks prevent later provenance mismatches. None of these demonstrates semantic entailment or catches every unsupported claim. Semantic verification remains outside Phase 1.
- **Frontend decision**: Correct the frontend types to the existing backend contract rather than rename backend fields. Validate received shapes and membership at the network boundary; clear results on submission and invalidate old document/request updates. Retain the explicit evidence-only failure path and existing visual design.
- **Trade-offs**: Read validation and deterministic re-chunk comparison add CPU/disk work proportional to the index. A readiness preflight does not eliminate read validation because files may change between requests. Low initial traffic favors these direct checks over a new storage/cache abstraction. Syntactically invalid answers are unavailable until the user retries/narrows their question; no hidden repair or extra model cost is incurred.
- **Validation**: Full Python unittest suite, including the unchanged real PDF conversion test, plus adversarial boundary fixtures and failed persistence fault injection; Node built-in tests cover response validation, citation rendering/selection, and the request-state reducer. Frontend build verifies integration. Live Jina/Groq calls are unnecessary for these deterministic checks.

---

## Decision 1: Use of Docling as the Primary PDF Parsing Engine

- **Decision**: Adopt IBM's Docling (`docling` and `docling-core`) as the primary document reader and layout analysis engine.
- **Reason**: Academic research papers frequently employ complex two-column formats (IEEE, Springer, ACM), multi-row tables, mathematical formulas, and embedded figures. Standard tools like PyPDF, PDFMiner, or naive OCR flatten text streams sequentially, interleaving columns and destroying reading order. Docling provides state-of-the-art layout analysis that detects reading order, tables, headers, and element boundaries.
- **Alternatives Considered**:
  - *PyPDF / PDFPlumber*: Fast and lightweight, but lack neural layout analysis; they interleave columns in two-column academic papers.
  - *Unstructured*: Strong multi-format parsing, but introduces heavy external dependencies and API overhead.
  - *Nougat / Marker*: Strong for academic markdown, but resource-heavy and less modular for table-to-DataFrame conversions.
- **Trade-offs**: Docling relies on neural network models (`docling-ibm-models`, `docling-layout-heron`) which require initial model weights download and ~3-5s initial initialization overhead.
- **Revisit Conditions**: If deployment environments strictly require ultra-low memory footprints (<500MB RAM) without neural models, a lightweight fallback parser may be added as an alternative implementation of `DocumentParser`.

---

## Decision 2: Use of Streamlit for the User Interface

- **Decision**: Implement the user interface in Streamlit.
- **Reason**: Streamlit provides rapid, native Python interactive UI capabilities, built-in support for dataframes (`st.dataframe`), file uploaders, metrics, and markdown rendering without requiring a separate JavaScript frontend.
- **Alternatives Considered**:
  - *FastAPI + React/Next.js*: More customizable UI, but introduces dual-stack complexity, extra build pipelines, and slower development velocity during initial research paper exploration.
  - *Gradio*: Good for machine learning demos, but less flexible for complex multi-tab document reading workflows.
- **Trade-offs**: Streamlit re-runs scripts on widget interaction. This was mitigated by implementing `@st.cache_resource` for the parser engine and storing parsed document state in `st.session_state`.
- **Revisit Conditions**: If ResearchLens evolves into a multi-tenant SaaS application requiring fine-grained user authentication, persistent database multi-user state, or custom canvas PDF annotations.

---

## Decision 3: Intermediate Structured Document Representation (`ParsedDocument`, `DocumentElement`)

- **Decision**: Define explicit domain models (`src/models.py`) rather than passing raw Docling document objects or immediately flattening output into markdown/strings.
- **Reason**:
  - Future AI features (semantic chunking, RAG citation, summarization) require rich structural metadata: element types, section hierarchy levels, page numbers, and bounding coordinates.
  - Tables should be preserved as queryable tabular objects (`pandas.DataFrame`) rather than just raw markdown text.
  - Decouples downstream code from Docling's internal library changes.
- **Alternatives Considered**:
  - *Flat Markdown / String*: Simple to render, but loses table structures, per-page filtering, bounding coordinates, and element-type classification.
  - *Direct DoclingDocument coupling*: Avoids creating custom models, but tightly couples the entire application to Docling's specific schema versions.
- **Trade-offs**: Requires an explicit transformation step (`src/extractor.py`) to convert Docling items into domain models.
- **Revisit Conditions**: None expected. The domain model layer provides clean decoupling.

---

## Decision 4: Strict Separation of Document Parsing from Presentation Logic

- **Decision**: Separate the parsing and extraction pipeline into `src/parser.py` and `src/extractor.py`, isolating it entirely from `app.py` and `src/ui/`.
- **Reason**: Allows automated testing without running Streamlit, allows headless CLI or batch processing of papers, and ensures new parsers or backends can be plugged in without modifying UI code.
- **Alternatives Considered**: Placing parsing logic directly inside Streamlit callbacks or page functions.
- **Trade-offs**: Requires maintaining clean interfaces (`DocumentParser` abstract base class and `ParseResult`).
- **Revisit Conditions**: None. This is a foundational software engineering principle.

---

## Decision 5: Standard Library `unittest` for Verification Suite

- **Decision**: Use Python's built-in `unittest` module for test cases rather than introducing external test runner dependencies.
- **Reason**: Aligns with the core project instruction to avoid unnecessary dependencies. `python -m unittest discover tests` executes identically in any standard Python environment without requiring `pip install pytest`.
- **Alternatives Considered**: `pytest`.
- **Trade-offs**: Slightly more verbose test class syntax compared to bare pytest functions, but completely dependency-free.
- **Revisit Conditions**: If advanced testing features (e.g., complex parameterization matrices or distributed test runners) become necessary.

---

## Decision 6: Post-Processing Front-Matter Reading-Order Normalization on Page 1

- **Decision**: Introduce a localized, geometry-aware front-matter normalization step (`normalize_page1_frontmatter_reading_order`) in `src/extractor.py` prior to element extraction.
- **Reason**:
  - In academic layouts (e.g. IEEE, ACM), multiple authors are positioned horizontally across 2 or more columns beneath the full-width title.
  - Docling's object-detection model classifies author blocks as generic `text` (not dedicated author metadata). Consequently, Docling's column-based reading order algorithm groups Author 1 with Column 1 and Author 2 with Column 2, traversing Column 1 through the Abstract, Keywords, and Introduction all the way to the bottom of the page before visiting Author 2 in Column 2.
  - This erroneously injects Author 2 directly into the middle of an Introduction sentence where the body wraps from Column 1 into Column 2.
- **Alternatives Considered**:
  - *Hardcoding two-column author extraction*: Strongly rejected; papers may have single-column, 3-column, or irregular author blocks.
  - *Attempting to retrain Docling models*: Impractical, resource-intensive, and introduces external model dependencies.
  - *Relying solely on PDF raw text streams*: Fails on complex layouts where text stream order does not match visual layout.
- **Solution & Trade-offs**:
  - The normalization detects the Page 1 body boundary (the Abstract or first major Section Header).
  - Any element on Page 1 physically located strictly above this boundary ($bbox.b \ge Y_{body\_start}$) that was scheduled after it in the traversal is identified as an out-of-order header element and restored to its natural position in the header section before the body starts.
  - Completely no-op on single-column documents or documents that are already correctly ordered.
- **Revisit Conditions**: If future versions of Docling incorporate a dedicated semantic `author_group` cluster or native multi-column header grouping model.

---

## Decision 7: Adoption of PyPdfiumDocumentBackend for PDF Ingestion

- **Decision**: Configure Docling's `PdfFormatOption` to use `PyPdfiumDocumentBackend` rather than the default `ThreadedDoclingParseDocumentBackend`.
- **Reason**:
  - Academic papers (e.g. IEEE Access) frequently embed subset PostScript Type 1 / OpenType CFF fonts without `/ToUnicode` CMaps or `/Encoding` dictionaries.
  - The default `docling-parse` C++ engine fails to decode typographic ligatures (such as `fi`, `fl`, `ff`, `ffi`) in these fonts, substituting them with the Unicode replacement character `\ufffd` (``) across words like `confidentiality` (`condentiality`), `modifications` (`modications`), and `findings` (`ndings`).
  - `PyPdfiumDocumentBackend` uses Google's Chromium PDFium engine with FreeType and the Adobe Glyph List (AGL), correctly resolving embedded ligature glyphs to clean UTF-8 text without producing `\ufffd`.
- **Alternatives Considered**:
  - *Heuristic dictionary/regex replacement*: Brittle, fails on obscure technical terms, and risks improper substitutions.
  - *OCR-only pipeline*: Drastically slower (3-5x runtime increase per page) and introduces OCR recognition noise.
- **Trade-offs**:
  - Marginal increase in processing time (~2s across 7 pages).
  - Minor tokenization variance where PDFium inserts whitespace around isolated hyphen glyphs (e.g. `Two - Stage` vs `Two-Stage`), but preserves accurate Unicode em-dashes (`U+2014`).
  - Introduces zero additional dependencies since `pypdfium2` is already a core installed package in the project.
- **Revisit Conditions**: If upstream `docling-parse` releases a CFF font decoder with native Adobe Glyph List support for embedded Type 1 fonts lacking `/ToUnicode` tables.

---

## Decision 8: Adoption of Voyage AI `voyage-4-large` for Dense Semantic Retrieval

- **Decision**: Adopt Voyage AI's `voyage-4-large` embedding model as the core dense semantic representation engine for ResearchLens.
- **Reason**:
  - Academic research papers demand high-precision semantic matching across dense domain jargon, mathematical notation, and complex multi-sentence formulations.
  - `voyage-4-large` is Voyage AI's flagship general-purpose embedding model, natively supporting up to 32,000 tokens per input, asymmetric search (`input_type="document"` vs `input_type="query"`), and high retrieval benchmark accuracy.
  - Default 1024-dimensional float output provides an optimal balance between retrieval accuracy and local vector memory footprints.
- **Alternatives Considered**:
  - *OpenAI text-embedding-3-large / text-embedding-3-small*: Widely used, but Voyage AI models demonstrate superior performance on scientific retrieval benchmarks and support specialized asymmetric document/query prompt semantics.
  - *Local HuggingFace Transformers (e.g. BGE / E5)*: Completely offline, but introduces substantial GPU/RAM memory footprint requirements (2-4GB VRAM) and slows local execution on consumer CPUs.
- **Trade-offs**: Requires external API connectivity and a `VOYAGE_API_KEY`. Mitigated by providing strict offline mocking for all automated unit tests and local vector caching to prevent redundant API calls.
- **Revisit Conditions**: If deployment requirements strictly dictate an air-gapped, zero-network environment.

---

## Decision 9: Local File-Based Vector Storage with Multi-Factor Deterministic Invalidation

- **Decision**: Persist document embeddings, exact text chunks, and metadata in local atomic JSON files under `.cache/embeddings/` rather than introducing a hosted or external vector database.
- **Reason**:
  - Avoids introducing heavy vector database dependencies (e.g. ChromaDB, Milvus, Pinecone, Qdrant) for single-document or researcher-focused local workflows.
  - Researchers typically analyze one paper at a time or in small project collections (~10-100 chunks per paper). A standard 1024-dim float matrix for 50 chunks is ~200 KB in JSON, computing cosine similarities in NumPy in < 1 ms.
  - Local caching prevents costly re-embedding when the same document is re-opened or re-queried.
  - Deterministic 4-factor composite cache key: `sha256(content_hash :: config_hash :: model :: dimension)` guarantees automatic cache invalidation whenever the document text changes, chunking parameters change, or embedding model changes.
- **Alternatives Considered**:
  - *In-memory only (st.session_state)*: Lost across browser reloads or server restarts, forcing expensive re-embedding.
  - *Hosted Vector DB (Pinecone, Weaviate)*: Introduces cloud latency, authentication overhead, and recurring costs.
  - *Local ChromaDB / FAISS*: Additional binary dependencies with SQLite/C++ bindings that complicate cross-platform deployment.
- **Trade-offs**: Local JSON files are optimized for per-document retrieval rather than cross-collection searches over millions of papers.
- **Revisit Conditions**: When ResearchLens scales to cross-corpus multi-thousand document discovery in future phases.

---

## Decision 10: Rolling-Window Rate-Limit Pacing, Conservative Token Budgeting, and Partial-Batch Persistence

- **Decision**: Implement a client-side rolling-window rate limiter enforcing both Requests Per Minute (3 RPM default) and Tokens Per Minute (10,000 TPM default with safety margin), paired with conservative batch token budgets (8,000 max) and partial-batch persistence in `LocalVectorStore`.
- **Reason**:
  - Voyage AI accounts without an active billing payment method operate under strict rate limits: 3 RPM and 10,000 TPM.
  - Hardcoded standard-tier batch limits (120,000 tokens) and aggressive sub-second exponential backoffs caused immediate rate-limit rejections on first document indexing runs.
  - Pacing requests over a rolling 60-second window across both document and query embeddings ensures API calls strictly stay within allowable quotas.
  - Partial-batch persistence (`save_partial` after each completed batch) ensures that if indexing is interrupted or encounters an error, retrying resumes from the last completed batch without re-embedding earlier chunks.
  - Automatic indexing shifts execution to immediately follow document extraction, decoupling document indexing from user query submission.
- **Alternatives Considered**:
  - *Immediate fail on rate-limit error*: Unacceptable UX; forces researchers to wait and manually retry multiple times without guidance.
  - *Always require payment method*: Restricts accessibility and ignores the generous 200M free-token allowance provided by Voyage AI.
- **Trade-offs**: Indexing multi-page documents on the 3 RPM / 10K TPM tier paces batches across several 20-second intervals; mitigated by displaying live stage progress and clear rate-limit wait notifications in the UI.
- **Revisit Conditions**: When a user configures enterprise credentials or adds a payment method to unlock higher tiers (e.g. 300 RPM / 1M TPM).

---

## Decision 11: Intent-Driven Section-Aware Evidence Ranking & Score Transparency

- **Decision**: Introduce a configurable, intent-driven section adjustment layer in `SemanticRetriever` on top of raw cosine similarity, alongside transparent score presentation without misleading percentage formatting.
- **Reason**:
  - Dense academic reference lists cite numerous papers containing domain keywords ("Security Baseline", "SQL Injection", "Cybersecurity", "Database"), which artificially inflates raw cosine similarity against broad overview questions (e.g., *"what is this research paper about?"*), causing References to outrank the Abstract and Conclusion.
  - Applying a static global filter or deleting references would break citation queries (e.g., *"who authored the paper cited on MySQL security?"*).
  - Classifying query intent (`QueryIntent`: overview, methodology, results, limitations, citation, general) and canonical section types (`SectionType`: abstract, intro, method, results, conclusion, limitations, references) allows targeted, bounded adjustments (e.g. -0.05 penalty on references for non-citation queries; +0.03 boost for target sections).
  - Bounding adjustments to small values ($\le 0.05$) ensures that genuine high semantic relevance always dominates section bonuses.
  - Replacing percentage labels (`f"{score * 100:.1f}%"`) with explicit `Score: {score:.4f} (Cosine: {raw:.4f})` prevents confusing cosine similarities with probabilities or confidence intervals.
- **Alternatives Considered**:
  - *Completely filtering out References*: Prevents answering citation queries.
  - *Large static section boosts (e.g., +0.20 to Abstract)*: Causes irrelevant abstract passages to outrank genuinely relevant methodology or result evidence.
  - *Using an LLM to re-rank*: Violates zero-additional-latency and offline test constraints, introducing extra API cost.
- **Trade-offs**: Uses regex and keyword heuristics for section and query intent detection. If section metadata is missing or unrecognized, the system gracefully falls back to pure raw cosine similarity.
- **Revisit Conditions**: If cross-lingual research papers or complex non-standard academic formats require learned neural re-rankers (e.g., Cohere/Voyage reranker) in future phases.

---

## Decision 12: Decoupled Retrieval Evaluation Storage & Standardized CSV Export

- **Decision**: Isolate the retrieval evaluation subsystem (`src/evaluation.py`) from the core retrieval pipeline (`src/retrieval.py`), using a standalone persistent `EvaluationStore` in `data/evaluation/evaluations.json` with duplicate-prevention hashing and RFC 4180 CSV export/import.
- **Reason**:
  - Research evaluation is temporary tooling designed to measure and calibrate retrieval quality across diverse academic papers.
  - Keeping evaluation data models (`EvaluationRecord`, `EvaluationRun`) and persistence decoupled ensures that experimental evaluation features can be removed or modified without touching the core retrieval, chunking, or embedding infrastructure.
  - Using deterministic query signatures (`sha256(doc_id :: query :: chunk_ids)`) prevents duplicate records when Streamlit reruns on user interaction.
  - Storing complete passage text, page numbers, rank positions, raw similarities, and ranking scores provides a faithful audit trail for offline metrics computation (e.g. MRR@k, NDCG@k).
  - Explicit `relevance_label` (2 = directly relevant, 1 = partially relevant, 0 = irrelevant) allows both in-app labeling and external spreadsheet annotation via bidirectional CSV sync.
  - Evaluation files are persisted in `data/evaluation/` (gitignored), completely separate from embedding caches in `.cache/embeddings/`.
- **Alternatives Considered**:
  - *Coupling evaluation metadata into `RetrievedPassage`*: Tightly couples production domain models to temporary testing workflows.
  - *Storing evaluation runs in SQLite/PostgreSQL*: Violates the zero-external-dependencies principle and complicates local portability.
- **Trade-offs**: Local JSON storage requires in-memory deserialization, which is ideal for research workloads of hundreds of evaluation queries.
- **Revisit Conditions**: If evaluation sets grow to tens of thousands of continuous queries across distributed benchmark clusters.





---

## Decision 13: Same-Page Split Publication Metadata Suppression & Cache Version Bump

- **Decision**: Detect journal publication stamps that the PDF layout engine splits into separate elements (e.g. `"13"`, `"IV"`, `"April 2025"`), suppress them only when same-page adjacent fragments jointly match a known metadata pattern, and bump the vector cache `embedding_version` to `v3_split_metadata`.
- **Reason**:
  - Docling sometimes emits a single publication stamp as several short elements: a page/issue number, a Roman numeral volume, a DOI, and a month/year.
  - Individually, tokens such as `"13"`, `"IV"`, or `"2025"` are too ambiguous to filter safely; any per-element regex would also delete legitimate technical content.
  - Adjacent same-page fragment runs can be assembled and validated against the existing publication metadata patterns, so suppression is evidence-based rather than heuristic per token.
  - Elements already dropped by the per-element filter (such as the DOI between fragments) are treated as transparent, keeping the run intact.
  - A run is only suppressed when joined text matches a metadata pattern; otherwise all fragments are retained, preserving numeric or enumeration content.
  - Because suppression changes chunk boundaries and content, previously cached vectors are invalid for the same document; bumping `embedding_version` forces a clean re-index without requiring manual cache deletion.
- **Alternatives Considered**:
  - *Drop every short numeric/Roman-numeral element*: Would delete legitimate headings, figure enumerations, and numeric findings.
  - *Filter by vertical position on page 1*: Requires geometry tuning per publisher layout and breaks on two-column papers.
  - *Manually delete caches after the fix*: Fragile for existing users and does not invalidate automatically.
- **Trade-offs**: Runs are capped (4 fragments / 120 characters) and page-bounded to limit false positives; very unusual metadata stamps spanning page boundaries remain unsuppressed.
- **Revisit Conditions**: If additional publishers split metadata differently (e.g. across pages or interleaved with author affinities), extend fragment tokenization or add layout-aware signatures.

---

## Decision 14: React + Vite Decoupled Frontend Foundation & Tailwind CSS v4

- **Decision**: Adopt a standalone React + Vite + TypeScript frontend located in `frontend/`, styled with Tailwind CSS v4, connected to the FastAPI backend via Axios, and preserving the companion Streamlit app on port 8501.
- **Reason**:
  - Academic research workflows require granular UI controls (interactive PDF document viewer, split-pane reading, citation click-to-scroll, and responsive layout) that exceed Streamlit's script-rerun execution model.
  - Decoupling the frontend keeps the UI completely independent of the Python environment, allowing modern web development tooling, hot module replacement, and production asset bundling.
  - Preserving Streamlit on port 8501 ensures zero downtime or disruption to ongoing research evaluations and manual data labeling while the web UI is phased in.
  - Zero-secrets contract: all API keys (Groq, Voyage AI) remain strictly on the Python backend; the frontend communicates exclusively through `VITE_API_BASE_URL`.
- **Alternatives Considered**:
  - *Next.js / SSR*: Unnecessary complexity and server requirements for a local research workbench; Vite SPA provides fast builds and minimal footprint.
  - *Replacing Streamlit immediately*: High risk of workflow disruption for existing evaluation tasks.
- **Trade-offs**: Requires running two processes during local development (FastAPI on 8000 and Vite on 5173).
- **Revisit Conditions**: If server-side rendering or static generation becomes necessary for public paper indexing.

---

## Decision 15: Groq Synthesis Security, Resilience & Dynamic Environment Loading

- **Decision**: Harden Groq RAG synthesis with dynamic environment variable reloading (`load_dotenv()`), typed exception subclasses (`GroqAuthenticationError`, `GroqRateLimitError`, `GroqModelNotFoundError`, `GroqConnectionError`), automated secret scrubbing (`sanitize_api_error`), and async thread offloading (`asyncio.to_thread`).
- **Reason**:
  - Previously, `GROQ_API_KEY` was evaluated once at instantiation time, ignoring subsequent `.env` file updates or environment variable additions at runtime.
  - Exceptions from upstream APIs were previously caught as generic errors or exposed raw exception strings, risking secret exposure in client responses or terminal logs.
  - Direct synchronous SDK calls on FastAPI async routes blocked the event loop during LLM synthesis.
  - The default model `openai/gpt-oss-20b` is preserved as the primary fast, accurate model.
- **Alternatives Considered**:
  - *Hardcoding or passing keys via request headers*: Violates the zero-secret frontend security principle.
  - *Switching LLM providers*: Unnecessary; Groq provides sub-second latency for grounded academic synthesis.
- **Trade-offs**: None. Significantly enhances reliability, security, and developer ergonomics.
- **Revisit Conditions**: If migrating to streaming LLM token generation (Server-Sent Events) in Phase 3.

---

## Decision 16: Phase 3 Full Interactive Research Workspace Component Architecture

- **Decision**: Implement a persistent multi-view React workspace layout (`WorkspaceSidebar`, `AskAnswerView`, `StructuredReaderView`, `OutlineView`, `TablesFiguresView`, `EvaluationView`, `ExportView`) strictly bound to existing FastAPI contracts.
- **Reason**:
  - Replaces the temporary roadmap placeholder with genuine, functional scientific document reading, evidence retrieval, and evaluation tooling.
  - Keeps the sidebar persistent and pinned to prevent loss of document context or route flickering.
  - Maintains domain integrity: uses existing FastAPI endpoints without inventing or mocking features that the backend doesn't support (e.g. clearly indicating layout coordinate preservation for figures rather than inventing fake OCR images).
  - Preserves dual-mode research exploration in Ask & Answer: if Groq credentials are missing or encounter upstream API issues, the system automatically falls back to displaying retrieved Voyage AI vector evidence passages so researchers can still explore relevant passages.
  - Provides real-time reactive updates for evaluation relevance labeling (2 / 1 / 0 / clear) with immediate backend persistence via `POST /api/evaluation/records/{id}/label`.
- **Alternatives Considered**:
  - *Monolithic single-page workspace*: Hard to maintain and cluttered.
  - *Faking missing features with mock data*: Strictly prohibited by project principles.
- **Trade-offs**: None. Cleanly decouples view presentation from backend API services.
- **Revisit Conditions**: When adding split-pane synchronized side-by-side view with PDF canvas highlighting in future phases.

---

## Decision 17: Retirement of Streamlit in Favor of React + FastAPI as Sole Supported Application

- **Decision**: Retire Streamlit as an actively maintained application. React + FastAPI is the sole primary application going forward. Existing Streamlit files (`app.py`, `src/ui/`) are preserved as an unmaintained legacy prototype, but no new features, bug fixes, or embedding integrations are ported to it.
- **Reason**:
  - The React frontend (`frontend/`) and FastAPI backend (`src/api/`) have achieved complete feature parity with Streamlit and surpassed it in usability, UX, desktop two-column split RAG, figure modal zooming, and asynchronous SSE processing.
  - Maintaining two distinct user interfaces causes duplicate implementation overhead, testing fragmentation, and inconsistent state management.
  - React + FastAPI is production-ready, performant, and suitable for professional portfolio and deployment demonstration.
- **Alternatives Considered**:
  - *Maintaining both interfaces indefinitely*: High overhead and risk of desynchronization.
  - *Deleting Streamlit files immediately*: Unnecessary; keeping them as an unmaintained legacy reference preserves historical context without complicating the primary workflow.
- **Trade-offs**: None for the primary application.

---

## Decision 18: Migration to Jina AI Embeddings (`jina-embeddings-v5-text-small`)

- **Decision**: Adopt Jina AI's `jina-embeddings-v5-text-small` (1024 dimensions) via the synchronous `POST https://api.jina.ai/v1/embeddings` endpoint as the active embedding provider, replacing Voyage AI.
- **Reason**:
  - Voyage AI free-tier rate limits (3 RPM / 10,000 TPM) created significant indexing bottlenecks, often requiring 1–2 minutes of rate-limit pacing per academic paper.
  - Jina AI provides significantly higher free-tier limits (100 RPM / 100,000 TPM) and state-of-the-art multilingual performance (Qwen3 backbone, 677M parameters).
  - Native 1024 output dimensions perfectly match the existing vector storage and NumPy cosine similarity pipeline without requiring changes to matrix mathematics or downstream retrieval scoring.
  - Task-specific LoRA adapters (`task="retrieval.passage"` for documents and `task="retrieval.query"` for search) optimize asymmetric retrieval performance natively.
  - Built-in composite SHA-256 cache keys include the model name (`jina-embeddings-v5-text-small`), automatically isolating new Jina vector caches from legacy Voyage caches without manual cache clearing.
- **Alternatives Considered**:
  - *Jina Batch API (`/v1/batch/embeddings`)*: Rejected to avoid asynchronous polling complexity; synchronous endpoint easily satisfies performance needs.
  - *Voyage AI paid tier*: Unnecessary recurring cost when Jina provides high quotas and superior benchmark performance.
- **Trade-offs**: None. Legacy Voyage integration is retained in `src/embeddings.py` as an inactive fallback.

---

## Decision 19: Dedicated Internal API Usage Dashboard & Groq Prompt Caching Telemetry

- **Decision**: Implement an internal-only administrative dashboard and backend telemetry store (`src/usage.py`, `src/api/auth.py`, `src/api/routers/admin.py`, `frontend/src/pages/AdminUsagePage.tsx`) to track Groq token usage, prompt caching effectiveness, generation latencies, and estimated costs.
- **Reason**:
  - Monitoring Groq API consumption, cache hit rates (at 50% pricing discount on cached prompt tokens), latency trends, and errors is critical for operational observability.
  - Public users should never have access to operational telemetry or token counters; the dashboard is unlisted and secured behind admin authentication.
  - Zero PII policy: telemetry logs must record operational statistics without saving sensitive user questions, retrieved passages, or PDF content.
  - Failure isolation: tracking or persistence issues in `UsageStore` must never bubble up or interrupt the core RAG answer generation workflow.
  - Relational migration readiness: `UsageRecord` schema is structured 1:1 with standard relational columns (PostgreSQL / TimescaleDB).
- **Alternatives Considered**:
  - *Integrating third-party SaaS observability (e.g. LangSmith, Helicone)*: Introduces external dependencies, third-party network calls, external latency, and potential data privacy leaks.
  - *Adding SQLite or full PostgreSQL immediately*: Unnecessary dependency overhead for the current phase; local thread-safe atomic JSON file store (`data/usage/usage.json`) mirrors the existing `EvaluationStore` design pattern and avoids extra runtime services.
- **Trade-offs**: Administrative key (`X-Admin-Key`) must be provided for API access, which is preconfigured with a local default for seamless developer ergonomics.
- **Revisit Conditions**: When migrating the entire application persistence layer to PostgreSQL + pgvector for multi-tenant production deployments.



