# 🔬 ResearchLens

**ResearchLens** is a modern, full-stack NLP research paper analysis workspace designed to parse, inspect, and analyze academic literature. Unlike conventional PDF text extractors that interleave columns and mangle complex data, ResearchLens uses **Docling** for layout-aware reading order normalization, **Jina AI (`jina-embeddings-v5-text-small`)** for dense semantic retrieval, and **Groq (`openai/gpt-oss-20b`)** for grounded research Q&A with verified citations.

---

## Architecture Overview

ResearchLens is structured as a decoupled web application:
- **Primary Frontend**: React 19 + Vite 8 + TypeScript + Tailwind CSS v4 (`frontend/`)
- **Primary Backend**: Python 3.13 + FastAPI + Uvicorn (`src/api/`)
- **Core Processing Pipeline**:
  - **Docling & PyPDFium2**: Layout-aware parsing, table detection, formula extraction, and high-resolution figure cropping (`src/parser.py`, `src/extractor.py`)
  - **Layout-Aware Chunking**: Hierarchical text chunking respecting section headings and suppressing metadata fragments (`src/chunker.py`)
  - **Jina AI Embeddings**: Default `jina-embeddings-v5-text-small` (1024-dim) with task-specific adapters (`retrieval.passage` for documents, `retrieval.query` for search) (`src/embeddings.py`)
  - **Semantic Retrieval**: NumPy-based cosine similarity ranking with section-aware boosts and penalties (`src/retrieval.py`)
  - **Local Vector Storage**: Deterministic SHA-256 composite caching with partial batch resumption (`src/storage.py`)
  - **Grounded Research Q&A (RAG)**: Groq LLM answer generation with application-side citation validation (`src/generation.py`)
  - **Evaluation Suite**: Grounded evaluation dataset generator and relevance labeling (`src/evaluation.py`)
- **Legacy Prototype**: Streamlit (`app.py`, `src/ui/`) is preserved as an unmaintained initial prototype. **React + FastAPI is the sole actively maintained and supported application.**

---

## Current Capabilities

### 1. Interactive Academic Workspace (React)
- **Calm Scholarly Aesthetic**: Clean light academic palette (`#FDFCF8`), refined typography, and responsive persistent sidebar.
- **Desktop Split Ask & Answer (RAG)**: Two-column layout with evidence passages on the left and grounded synthesis on the right. Interactive citation chips (`[1]`, `[2]`) smoothly scroll to and highlight cited passages.
- **Structured Academic Reader**: Continuous distraction-free reading stream with page indicators and a mini-outline navigator.
- **Interactive Outline**: Navigable section tree derived from document structure.
- **Tables & Figures Gallery**: Interactive tabular DataFrames and high-resolution figure previews with click-to-enlarge modal dialogs.
- **Retrieval Evaluation Suite**: Summary metrics, relevance labeling (`[0/1/2]`), synthetic draft dataset generation, and CSV import/export.
- **Multi-Format Export**: Full JSON, Markdown, and CSV downloads.

### 2. Dense Semantic Retrieval & Rate-Limit Hardening (Jina AI)
- **Active Model**: `jina-embeddings-v5-text-small` producing 1024-dimensional normalized float vectors.
- **Asymmetric Tasks**: `retrieval.passage` for document indexing; `retrieval.query` for search queries.
- **High Quota & Pacing**: Configured for Jina's 100 RPM / 100,000 TPM tier with rolling-window rate-limiting, `Retry-After` parsing, and jittered backoff.
- **Cache Isolation**: Composite SHA-256 cache keys guarantee that Jina embeddings and legacy Voyage embeddings never mix.

---

## Setup & Running the Application

### 1. Prerequisites
- Python 3.13+ installed with virtual environment `.venv`
- Node.js 18+ and `npm`

### 2. Environment Configuration
Copy the example environment template:
```powershell
copy .env.example .env
```
Edit `.env` to configure your API keys:
```env
# Jina AI API Key (required for embeddings and semantic search)
JINA_API_KEY=your_jina_api_key_here

# Groq API Key (required for grounded RAG answer synthesis)
GROQ_API_KEY=your_groq_api_key_here

# Admin Key (required for accessing internal /admin/usage telemetry)
ADMIN_API_KEY=dev-admin-secret-key-change-in-prod
```

### 3. Start Backend Server (FastAPI)
Run uvicorn through Python using the virtual environment:
```powershell
.\.venv\Scripts\python -m uvicorn src.api.main:app --host 0.0.0.0 --port 8000 --reload
```
- API Base URL: `http://localhost:8000`
- Interactive OpenAPI Docs: `http://localhost:8000/docs`

### 4. Start Frontend Application (React + Vite)
In a separate terminal:
```powershell
cd frontend
npm install
npm run dev
```
Open your browser at `http://localhost:5173`.

### 5. Accessing Admin API Usage Dashboard
- URL: `http://localhost:5173/admin/usage`
- This is an unlisted administrative console for monitoring Groq token consumption, prompt caching hit rates (50% discount savings), latency metrics, model breakdown, and generation failure logs.
- Authenticate via `X-Admin-Key` (defaults to `dev-admin-secret-key-change-in-prod` for local development).


---

## Running Automated Tests

Run the backend unit and integration test suite:
```powershell
python -m unittest discover tests
```
All tests run 100% offline with mocked external services, covering:
- Jina AI embedding service, task routing, batch budgeting, and retry handling
- Domain models and Docling layout extraction
- Section-aware chunking and split metadata fragment suppression
- Local vector storage, atomic caching, and multi-factor invalidation
- Cosine similarity ranking and section-aware score adjustments
- Groq answer synthesis and application-side citation validation
- Usage telemetry tracking, Groq prompt caching metrics, cost calculations, and admin authorization boundary
- FastAPI REST endpoints and Server-Sent Events (SSE)

Verify the frontend production build:
```powershell
npm --prefix frontend run build
```

---

## Project Structure

```
ResearchLens/
├── frontend/                   # Primary React application (Vite, TS, Tailwind v4)
│   ├── src/
│   │   ├── api/client.ts       # Typed Axios API client for FastAPI
│   │   ├── components/         # Workspace views, Dropzone, Modals, Navigation
│   │   ├── pages/              # LandingPage, WorkspacePage
│   │   ├── App.tsx             # React Router definitions
│   │   └── main.tsx            # Application entry point
│   └── package.json
├── src/                        # Core Python processing and API services
│   ├── api/                    # FastAPI backend layer
│   │   ├── main.py             # FastAPI entry point & CORS configuration
│   │   ├── schemas.py          # Pydantic request/response schemas
│   │   ├── state.py            # AppState singleton & background pipeline
│   │   └── routers/            # documents, retrieval, generation, evaluation, system
│   ├── models.py               # Domain models (ParsedDocument, TextChunk, RetrievedPassage)
│   ├── parser.py               # DoclingParser & PyPdfium2 backend
│   ├── extractor.py            # Layout normalization & frontmatter ordering
│   ├── chunker.py              # LayoutAwareChunker (section-bounded passages)
│   ├── embeddings.py           # JinaEmbeddingService (active) & VoyageEmbeddingService (fallback)
│   ├── storage.py              # LocalVectorStore (local disk storage and cache invalidation)
│   ├── retrieval.py            # SemanticRetriever (cosine similarity ranking & intent adjustments)
│   ├── generation.py           # GenerationService (Groq RAG & citation validation)
│   ├── evaluation.py           # EvaluationStore & synthetic draft generator
│   └── ui/                     # Legacy Streamlit UI components (unmaintained)
├── tests/                      # 100% offline automated unit test suite
├── app.py                      # Legacy Streamlit entry point (unmaintained prototype)
├── .env.example                # Environment variables template
├── AGENTS.md                   # Agent guidelines & project standards
├── ARCHITECTURE.md             # System architecture & data flow diagrams
├── DECISIONS.md                # Architectural Decision Records (ADRs)
├── PROGRESS.md                 # Development progress and milestones
└── README.md                   # Project documentation
```
