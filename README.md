# 🔬 ResearchLens

**ResearchLens** is an NLP-based scientific paper analysis tool designed to parse, inspect, and analyze academic literature. Unlike conventional PDF text extractors that interleave columns and mangle complex data, ResearchLens uses **Docling** to perform layout analysis that preserves reading order, detects multi-row tables, associates figures with captions, and tracks exact page provenance.

---

## Current Capabilities

### Phase 1: Layout-Aware Document Reader
- **Layout-Aware PDF Ingestion**: Handles complex academic formats (IEEE, Springer, ACM, arXiv) without scrambling two-column reading order.
- **Structured Table Extraction**: Automatically converts detected tables into interactive pandas DataFrames with one-click CSV download.
- **Figure & Caption Association**: Isolates figure elements and their associated captions.
- **Multi-Modal Element Classification**: Automatically distinguishes titles, section headers, paragraphs, formulas, references, and headers/footers.
- **Page Provenance Tracking**: Tracks page numbers, bounding boxes, and character spans for accurate citation.
- **Interactive Multi-View UI**:
  - **Structured Reading View**: Sequential reading flow with page tags and heading levels.
  - **Tables Explorer**: Dedicated tabular viewer with dimensions and CSV export.
  - **Figures Explorer**: Dedicated visual figure viewer.
  - **Document Outline**: Automatic table of contents generated from section headers.
  - **Export Tab**: View and download full Markdown (`.md`) or structured JSON (`.json`).

### Phase 2: Semantic Evidence Retrieval & Rate-Limit Hardening (Voyage AI)
- **Voyage AI Embeddings (`voyage-4-large`)**: State-of-the-art dense semantic representations with default 1024-dimensional float embeddings.
- **Layout-Aware Text Chunking (`src/chunker.py`)**: Meaningful text chunks that preserve section hierarchy, exact original text, page provenance, and stable chunk IDs. Splits oversized elements cleanly without truncation.
- **Rate-Limit & Token Pacing Guardrails (`src/embeddings.py`)**:
  - `RollingWindowRateLimiter` strictly enforces 3 RPM and 10,000 TPM rolling-window constraints.
  - Safe 8,000 token batch budget prevents quota exhaustion.
  - Honors `Retry-After` response headers with jittered backoff.
  - Distinguishes rate limits from authentication and billing errors.
- **Automatic Indexing Lifecycle & Partial Batch Persistence (`src/retrieval.py`, `src/storage.py`)**:
  - Automatically triggers document indexing after extraction and chunking.
  - Persists partial batches so retrying an interrupted indexing job resumes from the last completed chunk without re-embedding earlier ones.
  - `is_document_ready` blocks searching during indexing and prevents document re-indexing on query execution.
- **Local Storage & Smart Invalidation (`src/storage.py`)**: Persists vectors locally alongside original text and metadata in `.cache/embeddings/`. Reuses cached embeddings automatically on identical documents and invalidates cache if document content, chunking parameters, or embedding model changes.
- **Cosine Similarity Ranking (`src/retrieval.py`)**: Ranks document passages by cosine similarity, returning the top-5 most relevant passages with similarity score, page number, section heading, source document, and exact original text.
- **Streamlit Processing UI & Rerun Safety (`app.py`, `src/ui/components.py`)**:
  - Displays multi-stage progress (extraction -> chunking -> embedding -> saving -> ready).
  - Shows chunk progress, percentages, and live rate-limit pacing wait messages.
  - Preserves stability across Streamlit widget reruns without restarting indexing.
- **Built-in Demo Paper**: Test document analysis and semantic search immediately without needing a local PDF file.

---

## Technology Stack

- **Python**: 3.13+
- **Application Framework**: [Streamlit](https://streamlit.io/)
- **Document Understanding Engine**: [Docling](https://github.com/DS4SD/docling)
- **Embedding & Semantic Search**: [Voyage AI](https://docs.voyageai.com/reference/embeddings-api) (`voyage-4-large`, `voyageai` SDK)
- **Data & Image Processing**: [Pandas](https://pandas.pydata.org/), [Pillow](https://python-pillow.org/), [PyPDFium2](https://pypdfium2.readthedocs.io/), [NumPy](https://numpy.org/)
- **Testing**: Python Standard Library `unittest` (all 50 tests run offline with mock Voyage responses)

---

## Setup & Installation

### 1. Prerequisites
Ensure Python 3.13+ is installed on your machine.

### 2. Configure Voyage AI API Key
Copy the example environment file and add your Voyage AI API key:
```powershell
copy .env.example .env
```
Edit `.env` and set your key:
```env
VOYAGE_API_KEY=pa-your-voyage-api-key
```
*(Alternatively, enter your key securely in the sidebar under **Voyage AI Credentials** at runtime.)*

### 3. Activate Virtual Environment
Activate the existing virtual environment in the repository root:

**On Windows (PowerShell):**
```powershell
.\.venv\Scripts\Activate.ps1
```

**On Windows (Command Prompt):**
```cmd
.\.venv\Scripts\activate.bat
```

**On macOS / Linux:**
```bash
source .venv/bin/activate
```

### 4. Running the Application
Launch the Streamlit web interface:
```powershell
streamlit run app.py
```
Open your browser at `http://localhost:8501`.

---

## Running Automated Tests

Run the comprehensive unit test suite:
```powershell
python -m unittest discover tests
```
All 40 unit tests run 100% offline using mocked Voyage API responses, verifying:
- Domain data models and geometry calculations
- Docling extraction, provenance tracking, and reading order
- Layout-aware text chunking and section hierarchy
- Voyage AI embedding service, batch limits (1,000 inputs / 120,000 tokens), and retry backoff
- Local vector storage, atomic caching, and multi-factor invalidation
- Cosine similarity ranking and top-k evidence retrieval

---

## Project Structure

```
ResearchLens/
├── app.py                  # Streamlit application entry point
├── src/
│   ├── __init__.py
│   ├── models.py           # Domain models (ParsedDocument, DocumentElement, TextChunk, RetrievedPassage)
│   ├── parser.py           # DocumentParser interface & DoclingParser implementation
│   ├── extractor.py        # Mapping Docling outputs to domain models
│   ├── chunker.py          # LayoutAwareChunker (preserves exact text, headers, and provenance)
│   ├── embeddings.py       # VoyageEmbeddingService (voyage-4-large, batch limits, retries)
│   ├── storage.py          # LocalVectorStore (local disk storage and cache invalidation)
│   ├── retrieval.py        # SemanticRetriever (cosine similarity ranking)
│   └── ui/
│       ├── __init__.py
│       ├── components.py   # Streamlit UI renderers (Evidence Retrieval, Reading, Tables, Figures, Outline)
│       └── styles.py       # Custom CSS styling (badges, evidence cards, layout)
├── tests/
│   ├── __init__.py
│   ├── test_models.py      # Unit tests for domain models
│   ├── test_extractor.py   # Unit tests for extraction logic
│   ├── test_parser.py      # Unit tests for parser and error validation
│   ├── test_chunker.py     # Unit tests for layout-aware chunking
│   ├── test_embeddings.py  # Unit tests for Voyage AI embeddings and batching
│   ├── test_storage.py     # Unit tests for local caching and invalidation
│   └── test_retrieval.py   # Unit tests for cosine ranking and top-k retrieval
├── .env.example            # Environment variables template (VOYAGE_API_KEY)
├── AGENTS.md               # Persistent AI agent instructions & conventions
├── PROJECT.md              # Project vision, problem statement, and scope
├── PROGRESS.md             # Development status, completed work, and roadmap
├── ARCHITECTURE.md         # Component architecture, data flow, and diagrams
├── DECISIONS.md            # Technical decisions, rationales, and trade-offs
├── README.md               # Quickstart guide and documentation
└── .gitignore              # Git exclusions (.env, .cache, models, caches)
```

---

## Development Status & Limitations

- **Current Status**:
  - Phase 1 (Layout-Aware Document Reader): Fully implemented and verified.
  - Phase 2 (Semantic Evidence Retrieval): Milestone 1 completed using Voyage AI's `voyage-4-large` with local caching and cosine similarity ranking.
- **First Load Overhead**: The initial PDF conversion loads PyTorch and Docling layout models into memory (~3-5 seconds). Subsequent interactions on cached models are instantaneous.
- **Embedding Cache**: Document embeddings are automatically cached locally under `.cache/embeddings/`. Re-embedding is only triggered if document content, chunking parameters, or the model changes.
- **No LLM Generation Yet**: Phase 2 strictly retrieves and ranks exact original evidence passages. Grounded LLM answer generation and citation synthesis are scheduled for Phase 3.

