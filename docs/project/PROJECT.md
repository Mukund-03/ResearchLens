# ResearchLens: Project Overview & Vision

## 1. Project Name & Purpose
**ResearchLens** is a deployed, layout-aware scientific paper analysis application designed to parse, inspect, and analyze complex academic research papers (such as IEEE, Springer, ACM, and arXiv publications).

## 2. Problem Statement
Academic research papers are notoriously difficult for standard text extraction tools:
- **Two-Column Formats**: Naive line-by-line or text-stream extraction interleaves left and right columns, destroying sentences and reading order.
- **Complex Multi-Row/Column Tables**: Tables contain merged headers, numeric metrics, and footnotes that flatten into unreadable strings in raw text extractors.
- **Figures & Captions**: Visual diagrams, graphs, and system architectures are decoupled from their contextual descriptions.
- **Mathematical Formats**: Equations with subscripts, superscripts, and Greek symbols get mangled into incoherent tokens.
- **Technical Identifiers & Exact Terminology**: Purely dense retrieval can miss exact symbol names, model identifiers, and hardware codes (such as `SHA-256`, `C++`, or `DS18B20`) without lexical matching.
- **Loss of Provenance**: Downstream AI/RAG systems struggle to provide reliable page-level citations without exact bounding coordinates.

ResearchLens addresses these challenges by combining layout-aware parsing, hybrid dense-and-sparse retrieval, and grounded answer synthesis with strict provenance tracking.

## 3. Target Users
- **Academic Researchers & Scientists**: Reviewing literature, comparing methodologies, and extracting tables/figures across papers.
- **Graduate Students & Literature Reviewers**: Navigating dense multi-column manuscripts and verifying claims against source passages.
- **AI/NLP Engineers & Data Scientists**: Extracting structured, high-quality document elements and evaluating hybrid retrieval and grounded generation pipelines.

## 4. Current Architecture & Capabilities

ResearchLens is a deployed web application with separated presentation, API orchestration, persistent storage, and isolated background ingestion:
- **Frontend**: React 19 + Vite 8 + TypeScript + Tailwind CSS v4 (`frontend/`), hosted on **Vercel**.
- **Backend API**: FastAPI + Uvicorn (`src/api/`), hosted on **Render**.
- **Database, Auth & Storage**: **Supabase** PostgreSQL + `pgvector`, Supabase Auth with Row-Level Security (RLS), and private Storage buckets (`src/cloud/`).
- **Durable Ingestion Worker**: Dockerized Python worker (`src/cloud/worker.py`) running on an **Azure Ubuntu VM** (started and stopped manually for cost control, with container auto-start on VM boot).

### Core Capabilities
- **Layout-Aware Document Reader**: Docling (`PyPdfiumDocumentBackend`) parsing preserving two-column reading order, page numbers, and bounding-box provenance.
- **Structured Table & Figure Extraction**: Ordered cell/axis table representation (`DataFrame`/CSV/Markdown) and high-resolution PNG figure crops stored privately and loaded progressively with bounded concurrency.
- **Multi-Modal Element Classification**: Automatic classification of titles, section headers, paragraphs, formulas, tables, figures, references, and headers/footers.
- **Dense Embeddings (`Jina AI`)**: Sole embedding provider `jina-embeddings-v5-text-small` (1024 dimensions) with task-specific adapters (`retrieval.passage` / `retrieval.query`).
- **Hybrid Semantic + Lexical Retrieval**: Combines Jina dense cosine similarity and intent-driven section-aware adjustments with request-local BM25 (`technical_nfkc_casefold_v1`), fused via Reciprocal Rank Fusion (RRF, default `k=20`), with graceful dense fallback.
- **Grounded Research Q&A (RAG)**: Factually grounded answer generation via Groq (`openai/gpt-oss-20b`) with application-side citation resolution, positive raw-cosine/quarantine evidence gating, and multi-part question support.
- **Operational Visibility & Telemetry**: Admin-only Groq token/cache usage analytics and dependency health snapshots protected by fresh profile role checks.
- **Offline Evaluation & Benchmarks**: Retrieval evaluation metrics, relevance labeling (`[0/1/2]`), CSV import/export, frozen dense/hybrid comparison tooling, and an offline semantic-verification benchmark suite.

## 5. Technology Stack
- **Frontend**: React 19, Vite 8, TypeScript, Tailwind CSS v4, Lucide Icons, Axios (Vercel)
- **Backend API**: FastAPI, Pydantic, Uvicorn, Python 3.13+ (Render)
- **Document Understanding**: Docling (`docling`, `docling-core`), PyPDFium2, Pillow, Pandas
- **Embeddings & Retrieval**: Jina AI (`jina-embeddings-v5-text-small`, 1024-dim), NumPy cosine similarity, request-local BM25, Reciprocal Rank Fusion (RRF)
- **Database, Auth & Storage**: Supabase PostgreSQL + `pgvector`, Supabase Auth + RLS, Supabase private Storage
- **Grounded LLM Generation**: Groq API (`openai/gpt-oss-20b`)
- **Ingestion Worker**: Dockerized worker on Azure Ubuntu VM
- **Testing**: Python Standard Library `unittest` and Node built-in test runner

## 6. Known Limitations & Design Considerations
- **Worker VM Lifecycle**: To manage hosting costs, the Azure Ubuntu VM running the ingestion worker is started and stopped manually; documents remain queued in PostgreSQL until the worker VM is running.
- **First-Load & OCR Trade-offs**: Docling neural layout models are pre-provisioned inside the worker Docker image for offline execution; OCR on scanned documents is disabled by default due to CPU/memory overhead.
- **Complex Nested Formulas**: Equations are extracted as text or LaTeX strings; rendering fidelity depends on the source PDF's typesetting.
- **API Quota & Concurrency Ceilings**: Jina AI free/standard rate limits are partitioned across the worker (75 RPM / 75,000 TPM) and API queries (25 RPM / 25,000 TPM) using rolling-window limiters; Groq usage is similarly bounded by process-level deadlines and retry policies.
- **Uncalibrated Similarity & Heuristic Signals**: Cosine, BM25, and RRF scores are ranking signals rather than calibrated probabilities; citation validation verifies identity and provenance rather than full semantic entailment.
