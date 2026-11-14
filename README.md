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
  - **Jina AI Embeddings**: Sole provider `jina-embeddings-v5-text-small` (1024-dim) with task-specific adapters (`retrieval.passage` for documents, `retrieval.query` for search) (`src/embeddings.py`)
  - **Semantic Retrieval**: NumPy-based cosine similarity ranking with section-aware boosts and penalties (`src/retrieval.py`)
  - **Supabase Persistence**: Restricted PostgreSQL/pgvector, private Storage and recoverable ingestion (`src/cloud/`), preserving exact NumPy ranking, deterministic index integrity and partial vector resumption. Local storage utilities remain for isolated tests and research tooling.
  - **Grounded Research Q&A (RAG)**: Groq LLM answer generation with application-side citation validation (`src/generation.py`)
  - **Evaluation Suite**: Grounded evaluation dataset generator and relevance labeling (`src/evaluation.py`)

React + FastAPI is the sole supported application. The initial UI prototype and retired embedding adapter have been removed.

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
- **Cache Isolation**: Composite SHA-256 cache keys include model, dimension, content, chunk configuration and version; incompatible vectors cannot satisfy current-index readiness.
- **Visible Failure**: Missing Jina credentials or an upstream embedding failure produces a controlled error. There is no embedding provider fallback.
- **Shared Quota Budget**: The durable worker retains 75 RPM / 75,000 TPM and API query embedding retains 25 RPM / 25,000 TPM; both use the same Jina model and 1024 dimensions.

---

## Setup & Running the Application

The resource/access guardrails and verification boundaries are documented in [PHASE2_REPORT.md](PHASE2_REPORT.md). The Phase 2 migration is prepared, not applied to hosted Supabase. Linux isolation, offline model provisioning, gateway limits and actual Auth/Storage acceptance must be verified before public deployment. Existing document/evaluation data is preserved.

The supported FastAPI application is transitioning to Supabase with a fresh dataset. Read [SUPABASE_SETUP.md](SUPABASE_SETUP.md) for restricted database credentials, native Auth/Google/SMTP, private Storage and the independent worker. Both runtime connections and real-database readiness now pass. [SUPABASE_STATUS.md](SUPABASE_STATUS.md) gives the complete acceptance assessment; [PROGRESS.md](PROGRESS.md) records the checkpoint. Browser/paper/recovery acceptance remains pending, so the application is not deployment-ready.

### 1. Prerequisites
- Python 3.13+ installed with virtual environment `.venv`
- Node.js 22.12+ and `npm` (required by Vite 8)

### 2. Environment Configuration
Create the environment file only if it does not already exist:
```powershell
if (-not (Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
```
Edit `.env` privately using the current `.env.example` and `SUPABASE_SETUP.md`. Supabase runtime credentials are required in addition to the provider keys:
```env
# Jina AI API Key (required for embeddings and semantic search)
JINA_API_KEY=your_jina_api_key_here

# Groq API Key (required for grounded RAG answer synthesis)
GROQ_API_KEY=your_groq_api_key_here

# Restricted application and worker database logins; never use postgres here
DATABASE_URL=<restricted API connection with verified TLS>
WORKER_DATABASE_URL=<restricted worker connection with verified TLS>
SUPABASE_URL=https://odhvvdqecmqyapmlfqmk.supabase.co
SUPABASE_PUBLISHABLE_KEY=<public publishable key>
SUPABASE_SECRET_KEY=<server-only secret key>
```

The application loads the project-root `.env`, preserving host environment values; `.env.example` is not loaded. Restart processes after changes. Verified hosted PostgreSQL connections have a shipped public Supabase CA fallback; explicit `sslrootcert`/`PGSSLROOTCERT` settings take precedence. Run `.venv/Scripts/python.exe -B -m src.cloud.check --live` for a read-only, credential-free report.

### 3. Start Backend Server (FastAPI)
Run uvicorn through Python using the virtual environment:
```powershell
.\.venv\Scripts\python -m uvicorn src.api.main:app --host 0.0.0.0 --port 8000 --reload
```
- API Base URL: `http://localhost:8000`
- Interactive OpenAPI Docs: `http://localhost:8000/docs`

Start one ingestion worker in a separate terminal after provisioning its local Docling model cache:

```powershell
.\.venv\Scripts\python -m src.cloud.worker
```

### 4. Start Frontend Application (React + Vite)
In a separate terminal:
```powershell
cd frontend
npm install
npm run dev
```
Open your browser at `http://localhost:5173`.

Configure `frontend/.env` or `frontend/.env.local` with `VITE_API_BASE_URL`, `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` as described in `SUPABASE_SETUP.md`. The local file overrides the base file. Vite values are public: never place database passwords, secret/service-role keys or provider secrets there. The homepage is public; sign-in and an active verified profile are required for the library/workspace.

### 5. Accessing Admin API Usage Dashboard
- URL: `http://localhost:5173/admin/usage`
- This is an unlisted administrative console for monitoring Groq token consumption, prompt caching hit rates (50% discount savings), latency metrics, model breakdown, and generation failure logs.
- Sign in as an operator-provisioned ADMIN. Every dashboard API request checks the current backend profile role. Shared `X-Admin-Key` authentication has been removed; ADMIN has no automatic access to other users' private papers.


---

## Running Automated Tests

Run the backend unit and integration test suite:
```powershell
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
.venv/Scripts/python.exe -B -X pycache_prefix=.cache/cleanup-bytecode -m unittest discover tests
```
External application services are mocked in the automated tests. The real Docling conversion test uses installed model assets and may request Hugging Face revision metadata unless offline model mode is set. Tests cover:
- Jina AI embedding service, task routing, batch budgeting, and retry handling
- Domain models and Docling layout extraction
- Section-aware chunking and split metadata fragment suppression
- Local vector storage, atomic caching, and multi-factor invalidation
- Cosine similarity ranking and section-aware score adjustments
- Groq answer synthesis and application-side citation validation
- Usage telemetry tracking, Groq prompt caching metrics, cost calculations, and admin authorization boundary
- FastAPI REST endpoints and Server-Sent Events (SSE)

Verify frontend tests, lint, TypeScript and the production build:
```powershell
npm --prefix frontend test
npm --prefix frontend run lint
frontend/node_modules/.bin/tsc.cmd -b frontend/tsconfig.json --pretty false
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
│   │   ├── state.py            # Isolated local test/research pipeline utilities
│   │   └── routers/            # documents, retrieval, generation, evaluation, system
│   ├── models.py               # Domain models (ParsedDocument, TextChunk, RetrievedPassage)
│   ├── parser.py               # DoclingParser & PyPdfium2 backend
│   ├── extractor.py            # Layout normalization & frontmatter ordering
│   ├── chunker.py              # LayoutAwareChunker (section-bounded passages)
│   ├── cloud/                  # Supabase repository, Auth/RLS, private Storage, durable worker
│   ├── embeddings.py           # JinaEmbeddingService (sole embedding provider)
│   ├── storage.py              # LocalVectorStore (local disk storage and cache invalidation)
│   ├── retrieval.py            # SemanticRetriever (cosine similarity ranking & intent adjustments)
│   ├── generation.py           # GenerationService (Groq RAG & citation validation)
│   └── evaluation.py           # EvaluationStore & synthetic draft generator
├── tests/                      # 100% offline automated unit test suite
├── supabase/                   # Forward-only SQL migrations and Auth email templates
├── .env.example                # Environment variables template
├── AGENTS.md                   # Agent guidelines & project standards
├── ARCHITECTURE.md             # System architecture & data flow diagrams
├── DECISIONS.md                # Architectural Decision Records (ADRs)
├── PROGRESS.md                 # Development progress and milestones
└── README.md                   # Project documentation
```
