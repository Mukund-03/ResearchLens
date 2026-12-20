# Antigravity Persistent Project Instructions: ResearchLens

## 1. Project Purpose & Current Scope
ResearchLens is a deployed, layout-aware scientific paper analysis application designed to parse, analyze, and extract insights from academic literature (IEEE, Springer, ACM, arXiv).
The application features:
- **Layout-Aware PDF Document Reader**: High-fidelity parsing preserving reading order, structured tables, figures, formulas, and page provenance via Docling (`PyPdfiumDocumentBackend`) and PyPDFium2.
- **Hybrid Retrieval**: Combines Jina AI dense embeddings (`jina-embeddings-v5-text-small`, 1024 dimensions), NumPy cosine similarity, intent-driven section-aware adjustments, request-local BM25 (`technical_nfkc_casefold_v1`), and Reciprocal Rank Fusion (RRF, default `k=20`), with graceful dense fallback.
- **Grounded Research Q&A (RAG)**: Factually grounded answer generation with verified bracketed citations and positive raw-cosine/quarantine evidence gating using Groq (`openai/gpt-oss-20b`).
- **Durable Ingestion & Cloud Persistence**: Isolated worker ingestion with fenced PostgreSQL leases, checkpoints, Supabase Auth/RLS, and private Storage.
- **Offline Evaluation & Benchmarks**: Retrieval evaluation metrics, relevance labeling, CSV import/export, frozen hybrid retrieval comparisons, and an offline semantic verification suite.

## 2. Technology Stack & Deployment Topology
- **Frontend**: React 19, Vite 8, TypeScript, Tailwind CSS v4, Lucide Icons, Axios (`frontend/`), deployed on **Vercel**.
- **Backend API**: FastAPI, Pydantic, Uvicorn (`--workers 1`), Python 3.13+ (`src/api/`), deployed on **Render**.
- **Database, Auth & Storage**: **Supabase** PostgreSQL + `pgvector`, Supabase Auth with Row-Level Security (RLS), and private Storage buckets (`research-pdfs`, `research-assets`, `profile-avatars`).
- **Ingestion Worker**: Dockerized worker (`src/cloud/worker.py`) running on an **Azure Ubuntu VM** (started and stopped manually for cost control; container auto-starts on VM boot).
- **Document Layout & Parsing Engine**: Docling (`docling`, `docling-core`), PyPDFium2, Pillow, Pandas.
- **Embeddings & Hybrid Retrieval**: Jina AI (`jina-embeddings-v5-text-small`, 1024 dimensions) exclusively, NumPy cosine similarity, request-local BM25 (`src/bm25.py`), and RRF (`src/hybrid_retrieval.py`).
- **Grounded LLM Generation**: Groq API (`openai/gpt-oss-20b`) with application-side citation validation (`src/generation.py`, `src/evidence.py`).
- **Testing**: Python Standard Library `unittest` (`tests/`) and Node built-in test runner (`frontend/tests/`). Local storage utilities (`src/api/state.py`, `LocalVectorStore`, `EvaluationStore`) remain for offline tests and research tooling.

## 3. Core Architectural Principles & Conventions
- **Decoupled Architecture**: Keep parser/processing logic (`src/parser.py`, `src/extractor.py`, `src/chunker.py`, `src/embeddings.py`, `src/bm25.py`, `src/hybrid_retrieval.py`, `src/retrieval.py`, `src/evidence.py`, `src/generation.py`) strictly isolated from the API/UI layers (`frontend/` and `src/api/`).
- **Domain Abstraction**: Downstream components must interact only with normalized domain models (`ParsedDocument`, `DocumentElement`, `TextChunk`, `RetrievedPassage`, `GeneratedAnswer`) defined in `src/models.py`.
- **Preserve Structure & Provenance**: Always retain canonical reading order, element classifications, page numbers, and bounding coordinates for citation integrity.
- **Security & Role Boundaries**: Keep secrets server-side, maintain restricted database roles (`researchlens_api`, `researchlens_worker`), preserve `APP_ENV=production` `sslmode=verify-full` requirements, and never bypass RLS or `ADMIN` fresh-profile checks.
- **Type Hints & Clean Code**: Use type annotations across all function and class signatures.

## 4. Development & Maintenance Guidelines
- **Inspect Before Modifying**: Always read and understand existing code and documentation before making changes.
- **Zero Unnecessary Dependencies**: Do not introduce additional packages unless explicitly approved or strictly required.
- **Never Overwrite Working Implementations**: Do not destroy or replace existing working functionality without a clear, verified rationale.
- **Defensive Error Handling**: Gracefully handle invalid inputs, empty documents, corrupted PDFs, and API errors without crashing.
- **Empirical Verification**: Verify changes with automated tests (`python -m unittest discover tests`) and frontend checks (`npm --prefix frontend test`, `npm --prefix frontend run build`). Do not claim something works without verifying it.
- **Documentation Locations & Hygiene**:
  - Current system architecture: [docs/architecture/ARCHITECTURE.md](docs/architecture/ARCHITECTURE.md)
  - Architectural decisions: [docs/architecture/DECISIONS.md](docs/architecture/DECISIONS.md)
  - Deployment & operations: [docs/deployment/DEPLOYMENT.md](docs/deployment/DEPLOYMENT.md), [docs/deployment/SUPABASE_SETUP.md](docs/deployment/SUPABASE_SETUP.md), [docs/deployment/ADMIN_ACCESS.md](docs/deployment/ADMIN_ACCESS.md), [docs/deployment/SESSION_CONFIGURATION.md](docs/deployment/SESSION_CONFIGURATION.md)
  - Project overview: [docs/project/PROJECT.md](docs/project/PROJECT.md)
  - Historical reports live under `docs/archive/` and must not be treated as current system specifications. Whenever meaningful architectural or implementation changes occur, update `docs/architecture/ARCHITECTURE.md` and `docs/architecture/DECISIONS.md` accordingly.
- **Version Control Safety**: Do not commit or push changes to Git unless explicitly requested by the user. Keep `.venv/`, `.venv-new/`, caches, `.env*`, and model weights excluded.
