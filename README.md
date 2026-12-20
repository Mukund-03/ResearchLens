# ResearchLens

**ResearchLens** is a deployed, full-stack scientific paper analysis application built to parse, navigate, retrieve evidence from, and answer grounded questions about academic literature (IEEE, Springer, ACM, arXiv).

## Why ResearchLens Exists

Standard PDF extractors fail on academic manuscripts:
- **Two-column layouts** get interleaved into broken sentences.
- **Multi-row and multi-level tables** lose headers, units, and cell alignment.
- **Figures and equations** lose captions, page provenance, and bounding coordinates.
- **Exact technical terminology** (model IDs, hardware codes, `SHA-256`, `C++`, Greek symbols) can be missed by purely dense vector search.
- **Unverified LLM answers** risk hallucinated claims without verifiable source citations.

ResearchLens solves these problems with layout-aware Docling parsing, hybrid dense + sparse retrieval, and strict application-side citation validation.

---

## Main Capabilities

- **Structured Academic Reader**: Preserves canonical reading order (including Page 1 multi-column frontmatter normalization), page indicators, and interactive section outlines.
- **Tables & Progressive Figures**: Preserves ordered table cells and multi-level headers with CSV/Markdown/JSON export, and crops high-resolution PNG figures loaded progressively via bounded queues and private authenticated caches.
- **Hybrid Evidence Retrieval**: Combines Jina 1024-dimensional dense embeddings, NumPy cosine similarity, intent-driven section adjustments, request-local BM25, and Reciprocal Rank Fusion (RRF).
- **Grounded Research Q&A (RAG)**: Desktop split-pane Answer & Sources view (and mobile tabs) powered by Groq (`openai/gpt-oss-20b`) with clickable bracketed citations (`[1]`, `[2]`), positive raw-cosine/quarantine evidence gating, and multi-part question support.
- **Admin Operations & Usage Console (`/admin`)**: Backend `ADMIN`-authorized dashboard displaying dependency health probes, queue lease observations, and Groq token/prompt-cache/cost telemetry.
- **Offline Evaluation & Benchmarks**: Retrieval evaluation metrics, relevance labeling (`[0/1/2]`), CSV import/export, frozen hybrid retrieval comparisons, and an offline claim-support benchmark.

---

## Architecture & Deployment Topology

ResearchLens separates static UI delivery, authenticated API orchestration, persistent cloud data, and isolated background parsing:

| Layer | Technology | Production Host |
|---|---|---|
| **Frontend** | React 19, Vite 8, TypeScript, Tailwind CSS v4, Lucide Icons, Axios | **Vercel** |
| **Backend API** | FastAPI, Pydantic, Uvicorn (`--workers 1`), Python 3.13+ | **Render** |
| **Database, Auth & Storage** | Supabase PostgreSQL + `pgvector`, Supabase Auth + RLS, private Storage | **Supabase** |
| **Ingestion Worker** | Dockerized Python worker (`src/cloud/worker.py`) + Docling + PyPDFium2 | **Azure Ubuntu VM (Docker)** |
| **Embeddings** | Jina AI (`jina-embeddings-v5-text-small`, 1024 dimensions) | External API |
| **LLM Synthesis** | Groq (`openai/gpt-oss-20b`) | External API |

In the current external operator configuration, the Azure Ubuntu VM running the Dockerized ingestion worker is started and stopped manually to manage hosting costs, and its container starts automatically when the VM boots (these operational behaviors are externally configured rather than guaranteed by repository code). Uploaded papers remain queued safely in PostgreSQL while the worker VM is stopped.

---

## Hybrid Retrieval Pipeline

Every search (`/api/retrieval/{document_id}/search`) and synthesis (`/api/generation/{document_id}/synthesis`) request routes through `SemanticRetrievalService` using `HybridRetriever` (`src/hybrid_retrieval.py`):

1. Load and validate the document's active `READY` revision chunks and 1024-dimensional vectors.
2. Embed the query (or explicit question parts) with Jina `retrieval.query`.
3. Compute exact NumPy cosine similarity across all chunks and apply bounded intent-driven section-aware adjustments (`SemanticRetriever`).
4. Select up to `40` deduplicated dense candidates.
5. Build a request-local in-memory `BM25Index` (`src/bm25.py`, `k1=1.2`, `b=0.75`, `technical_nfkc_casefold_v1` tokenization preserving technical identifiers without stemming or stop-word removal).
6. Select up to `40` sparse BM25 candidates.
7. Fuse the ≤`80` candidate union with **Reciprocal Rank Fusion (RRF, default `rrf_k=20`)** keyed by `(revision_id, chunk_id)`.
8. Deduplicate and select the final `top_k` (`1–20`) passages.
9. Apply `usable_for_synthesis` gates (requiring positive raw cosine similarity and excluding quarantined passages) and prompt token budgeting before Groq generation.

If BM25 indexing or scoring encounters an operational error or memory exhaustion, retrieval degrades gracefully to `dense_fallback` (`mode="dense_fallback"`, `degraded=True`) using the dense ranking directly.

---

## Grounded Q&A & Durable Document Ingestion

### Grounded Generation & Citations
- Evidence passages are passed to Groq (`openai/gpt-oss-20b`) in server-constructed JSON with immutable citation IDs.
- During `GenerationService.ask_document()` (`src/generation.py`), `extract_citations()` and completion validation ensure `finish_reason="stop"`, reject uncited factual answers, replace uncited refusals with controlled refusal text, and verify citation integrity (`GenerationValidationError` → HTTP `502`). Separately, `GeneratedAnswer.validate_citations()` (`src/models.py`) runs as a post-return consistency check in the generation router to verify citation/passage parity against the current retrieval result.

### Durable Ingestion Workflow
- **Upload Admission**: FastAPI streams up to `50,000,000` bytes (`MAX_PDF_BYTES`), verifies the PDF signature, and runs a keyless `512` MB PyPDFium2 structural preflight before atomic PostgreSQL registration.
- **Worker Execution**: The Azure VM Docker worker claims jobs via two-minute fenced leases with `25`-second heartbeats, parses inside an isolated offline Docling child process (`PARSER_MEMORY_MB=4096`, `PARSER_TIMEOUT_SECONDS=300`), persists checkpoints (`ordered-tables-v2`), uploads PNG figures to private Storage, embeds chunks in batches of `50` (`75` RPM / `75,000` TPM worker share), and publishes `READY` revisions atomically.
- **Recovery**: Interrupted jobs resume from intact Stage 3 checkpoints without re-downloading or re-parsing, and `Worker.persist_vectors` reconciles transient database write retries before writing missing vectors.

---

## Local Development Setup

### Prerequisites
- Python `3.13+` with a local virtual environment (`.venv`)
- Node.js `22.12+` and `npm`
- Access to a configured Supabase project plus `JINA_API_KEY` and `GROQ_API_KEY`

### 1. Environment Configuration
Create `.env` from `.env.example` only if it does not already exist:

```powershell
if (-not (Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
```

Populate `.env` privately with your `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`, restricted `DATABASE_URL` (`researchlens_api`), restricted `WORKER_DATABASE_URL` (`researchlens_worker`), `JINA_API_KEY`, and `GROQ_API_KEY`. See [docs/deployment/SUPABASE_SETUP.md](docs/deployment/SUPABASE_SETUP.md) for role and TLS configuration.

Run secret-safe connectivity checks:

```powershell
.venv/Scripts/python.exe -B -m src.cloud.check --live
```

### 2. Start the Backend API & Ingestion Worker
In terminal 1 (FastAPI at `http://127.0.0.1:8000`, OpenAPI docs at `/docs` in development):

```powershell
.\.venv\Scripts\python -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000 --reload
```

In terminal 2 (durable ingestion worker with local Docling cache):

```powershell
.\.venv\Scripts\python -m src.cloud.worker
```

### 3. Start the Frontend (`http://localhost:5173`)
Configure `frontend/.env` or `frontend/.env.local` from `frontend/.env.example` (`VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`), then:

```powershell
cd frontend
npm install
npm run dev
```

---

## Testing & Verification Commands

All automated backend unit tests run offline with mocked external providers:

```powershell
# Backend unit & integration suite
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
.venv/Scripts/python.exe -B -m unittest discover tests

# Hybrid retrieval benchmark integrity & comparison tests
.venv/Scripts/python.exe -B -m unittest discover -s benchmarks/hybrid_retrieval_baseline -p test_*.py

# Frontend tests, lint, TypeScript check, and production build
npm --prefix frontend test
npm --prefix frontend run lint
node frontend/node_modules/typescript/bin/tsc -p frontend/tsconfig.app.json --noEmit --incremental false
node frontend/node_modules/typescript/bin/tsc -p frontend/tsconfig.node.json --noEmit --incremental false
npm --prefix frontend run build
```

---

## Documentation Navigation

- **Project & Architecture**
  - [Project Overview & Vision](docs/project/PROJECT.md)
  - [System Architecture](docs/architecture/ARCHITECTURE.md)
  - [Architectural Decision Records (ADRs)](docs/architecture/DECISIONS.md)
  - [Agent Instructions](AGENTS.md)
- **Deployment & Operations**
  - [Production Deployment & Azure VM Worker Guide](docs/deployment/DEPLOYMENT.md)
  - [Supabase Setup & Configuration](docs/deployment/SUPABASE_SETUP.md)
  - [Administrator Access & Dashboard](docs/deployment/ADMIN_ACCESS.md)
  - [Auth Session Configuration](docs/deployment/SESSION_CONFIGURATION.md)
- **Component & Benchmark Documentation**
  - [Frontend README](frontend/README.md)
  - [Supabase Auth Email Templates](supabase/email-templates/README.md)
  - [Supabase CA Certificate Provenance](src/cloud/certs/README.md)
  - [Hybrid Retrieval Baseline & Comparison](benchmarks/hybrid_retrieval_baseline/HYBRID_COMPARISON.md)
  - [Figure Loading Validation](benchmarks/figure_loading/REPORT.md)
  - [Semantic Verification Experiment](benchmarks/semantic_verification/README.md)
- **Historical Archive**
  - [Phase Reports](docs/archive/phase-reports/PHASE2_REPORT.md) | [Implementation Reports](docs/archive/implementation-reports/DEPLOYMENT_IMPLEMENTATION.md) | [Historical Checkpoints](docs/archive/historical-checkpoints/PROGRESS.md)

---

## Repository Structure

```text
ResearchLens/
├── frontend/                   # React 19 + Vite 8 + TypeScript + Tailwind v4 SPA (Vercel)
├── src/                        # Core Python processing, FastAPI, and cloud runtime
│   ├── api/                    # FastAPI app, Auth verification, execution limits, routers
│   ├── cloud/                  # Restricted DB pool, private Storage, isolation, durable worker
│   ├── bm25.py                 # Request-local technical BM25 index
│   ├── hybrid_retrieval.py     # Dense + BM25 + RRF hybrid retriever & fallback
│   ├── retrieval.py            # SemanticRetrievalService, SemanticRetriever, intent ranking
│   ├── embeddings.py           # JinaEmbeddingService (sole embedding provider)
│   ├── generation.py           # Groq grounded RAG synthesis & citation validation
│   ├── evidence.py             # Multipart splitting, deduplication, gating, conflict checks
│   ├── parser.py / extractor.py / chunker.py / models.py
│   └── evaluation.py / evaluation_metrics.py / usage.py
├── supabase/                   # Forward-only SQL migrations and Auth email templates
├── deployment/                 # Production env templates (api.env.example, worker.env.example)
├── docs/                       # Structured architecture, deployment, project, and archive docs
├── benchmarks/                 # Frozen hybrid baseline, figure loading, semantic experiment
├── scratch/                    # Local offline evaluation tooling
├── tests/                      # Python unittest suite
├── Dockerfile                  # Multi-target runtime/worker/api/isolation-tests image
├── compose.yaml                # Hardened local/operator container orchestration
├── README.md
└── AGENTS.md
```
