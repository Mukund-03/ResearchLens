# Antigravity Persistent Project Instructions: ResearchLens

## 1. Project Purpose & Current Scope
ResearchLens is an NLP-based scientific paper analysis tool designed to parse, analyze, and extract insights from academic literature (IEEE, Springer, ACM, arXiv).
The application features:
- **Layout-Aware PDF Document Reader**: High-fidelity parsing of research papers preserving reading order, structured tables, figures, formulas, and page provenance via Docling and PyPDFium2.
- **Dense Semantic Retrieval**: Vector embeddings and intent-driven, section-aware passage retrieval using Jina AI (`jina-embeddings-v5-text-small`) with 1024 dimensions.
- **Grounded Research Q&A (RAG)**: Factually grounded answer generation with verified bracketed citations using Groq (`openai/gpt-oss-20b`).
- **Offline Evaluation Suite**: Retrieval evaluation metrics, relevance labeling, synthetic test dataset generation, and CSV import/export.

## 2. Technology Stack & Topology
- **Primary Frontend**: React 19, Vite 8, TypeScript, Tailwind CSS v4, Lucide Icons, Axios (located in `frontend/`)
- **Primary Backend**: FastAPI, Pydantic, Uvicorn, Python 3.13+ (located in `src/api/`)
- **Document Layout & Parsing Engine**: Docling (`docling`, `docling-core`), PyPDFium2, Pillow, Pandas
- **Dense Embeddings & Retrieval**: Jina AI (`jina-embeddings-v5-text-small`, 1024 dimensions) exclusively, NumPy cosine similarity, Supabase PostgreSQL + pgvector
- **Grounded LLM Generation**: Groq API (`openai/gpt-oss-20b`) with application-side citation validation
- **Testing**: Python Standard Library `unittest` (avoids unnecessary third-party test dependencies)
- **Supported Application**: React + FastAPI with a durable ingestion worker, Supabase Auth/RLS and private Storage. Local storage utilities remain for offline tests and research tooling.

## 3. Core Architectural Principles & Conventions
- **Decoupled Architecture**: Keep parser/processing logic (`src/parser.py`, `src/extractor.py`, `src/embeddings.py`, `src/retrieval.py`, `src/generation.py`) strictly isolated from the UI layer (`frontend/` and `src/api/`).
- **Domain Abstraction**: Downstream components must interact only with normalized domain models (`ParsedDocument`, `DocumentElement`, `TextChunk`, `RetrievedPassage`, `GeneratedAnswer`) defined in `src/models.py`.
- **Preserve Structure & Provenance**: Always retain canonical reading order, element classifications, page numbers, and bounding coordinates for citation integrity.
- **Type Hints & Clean Code**: Use type annotations across all function and class signatures.

## 4. Development & Maintenance Guidelines
- **Inspect Before Modifying**: Always read and understand existing code and documentation before making changes.
- **Zero Unnecessary Dependencies**: Do not introduce additional packages unless explicitly approved or strictly required.
- **Never Overwrite Working Implementations**: Do not destroy or replace existing working functionality without a clear, verified rationale.
- **Defensive Error Handling**: Gracefully handle invalid inputs, empty documents, corrupted PDFs, and API errors without crashing.
- **Empirical Verification**: Verify changes with automated tests (`python -m unittest discover tests`) or frontend builds (`npm --prefix frontend run build`). Do not claim something works without verifying it.
- **Documentation Hygiene**: Whenever meaningful architectural or implementation changes occur, update `PROGRESS.md`, `ARCHITECTURE.md`, or `DECISIONS.md` accordingly.
- **Version Control Safety**: Do not commit or push changes to Git unless explicitly requested by the user. Keep `.venv/`, caches, and model weights excluded.
