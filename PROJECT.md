# ResearchLens: Project Overview & Vision

## 1. Project Name & Purpose
**ResearchLens** is an open-source, layout-aware scientific paper analysis application designed to parse, inspect, and analyze complex academic research papers (such as IEEE, Springer, ACM, and arXiv publications).

## 2. Problem Statement
Academic research papers are notoriously difficult for standard text extraction tools:
- **Two-Column Formats**: Naive line-by-line or text-stream extraction interleaves left and right columns, destroying sentences and reading order.
- **Complex Multi-Row/Column Tables**: Tables contain merged headers, numeric metrics, and footnotes that flatten into unreadable strings in raw text extractors.
- **Figures & Captions**: Visual diagrams, graphs, and system architectures are decoupled from their contextual descriptions.
- **Mathematical Formats**: Equations with subscripts, superscripts, and Greek symbols get mangled into incoherent tokens.
- **Loss of Provenance**: Downstream AI/RAG systems struggle to provide reliable page-level citations without exact bounding coordinates.

ResearchLens solves these challenges by combining advanced layout analysis with modular NLP pipelines.

## 3. Target Users
- **Academic Researchers & Scientists**: Reviewing literature, comparing methodologies, and extracting tables/figures across papers.
- **Graduate Students & Literature Reviewers**: Navigating dense multi-column manuscripts and citing precise claims.
- **AI/NLP Engineers & Data Scientists**: Extracting structured, high-quality document elements for downstream retrieval-augmented generation (RAG) and document QA.

## 4. Current Architecture & Feature Status

ResearchLens has transitioned from an initial Python prototype to a decoupled React/FastAPI application with Supabase persistence:
- **Primary Frontend**: React 19 + Vite 8 + TypeScript + Tailwind CSS v4 (`frontend/`)
- **Primary Backend**: FastAPI + Uvicorn (`src/api/`)
- **Durable Persistence & Ingestion**: Supabase PostgreSQL + pgvector, private Storage, Auth/RLS, and an independent ingestion worker (`src/cloud/`). The initial UI prototype has been removed.

### Currently Implemented Features
- [x] **Document Reader Core**: Decoupled parsing engine leveraging Docling layout analysis and PyPDFium2.
- [x] **Preserved Reading Order**: Traversal of document structures honoring two-column and mixed-layout academic flows.
- [x] **Structured Table Extraction**: Automatic conversion of detected tables into interactive pandas DataFrames with CSV export.
- [x] **High-Resolution Figure Extraction**: On-demand and pre-extracted PNG figure crops with modal zoom.
- [x] **Multi-Modal Element Classification**: Automatic typing of titles, section headers, paragraphs, formulas, references, and headers/footers.
- [x] **Page Provenance Tracking**: Association of every element with its source page number and bounding coordinates.
- [x] **Dense Vector Embeddings (Jina AI)**: Sole provider `jina-embeddings-v5-text-small` (1024-dim) with task-specific adapters (`retrieval.passage` / `retrieval.query`). Missing credentials and upstream failures produce visible errors; there is no provider fallback.
- [x] **Intent-Driven Semantic Retrieval**: NumPy cosine similarity ranking with section-aware boosts and reference penalties.
- [x] **Grounded Research Q&A (RAG)**: Factually grounded answer generation with Groq (`openai/gpt-oss-20b`) and verified bracketed citations.
- [x] **Retrieval Evaluation Suite**: Offline evaluation dataset generator, relevance labeling (`[0/1/2]`), and CSV export/import.
- [x] **Defensive Error Handling**: Explicit validation for empty files, invalid file types, corrupted PDFs, and API rate-limiting with jittered backoff.

## 5. Technology Stack
- **Frontend**: React 19, Vite 8, TypeScript, Tailwind CSS v4, Lucide Icons, Axios
- **Backend API**: FastAPI, Pydantic, Uvicorn, Python 3.13+
- **Document Understanding Engine**: Docling (`docling`, `docling-core`), PyPDFium2, Pillow, Pandas
- **Embedding & Semantic Search**: Jina AI (`jina-embeddings-v5-text-small`, 1024-dim), NumPy
- **Vector Storage & Lifecycle**: Supabase PostgreSQL + pgvector, private Storage, Auth/RLS, durable worker and immutable document revisions
- **Grounded LLM Generation**: Groq API (`openai/gpt-oss-20b`)
- **Testing & Verification**: Python Standard Library `unittest` (all tests run 100% offline)

## 6. Known Limitations & Design Considerations
- **First-Load Model Latency**: The initial instantiation of Docling layout models requires loading neural network weights into memory (cached on subsequent runs).
- **OCR Overhead**: OCR on multi-page scanned documents is computationally intensive; OCR is disabled by default and toggleable when needed.
- **Complex Nested Formulas**: Inline mathematical expressions are extracted as text or LaTeX strings; advanced LaTeX rendering depends on PDF typesetting quality.
- **Free-Tier API Quotas**: Jina AI embeddings enforce 100 RPM / 100,000 TPM; Groq enforces standard free-tier rate limits. Both are managed defensively via rolling-window rate limiters.
