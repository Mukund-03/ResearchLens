# 🔬 ResearchLens

**ResearchLens** is an NLP-based scientific paper analysis tool designed to parse, inspect, and analyze academic literature. Unlike conventional PDF text extractors that interleave columns and mangle complex data, ResearchLens uses **Docling** to perform layout analysis that preserves reading order, detects multi-row tables, associates figures with captions, and tracks exact page provenance.

---

## Current Capabilities (Phase 1: Document Reader)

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
- **Defensive Error Handling**: Explicit validation for empty files, invalid file headers, corrupted documents, and parser exceptions.
- **Built-in Demo Paper**: Test the application immediately without needing a local PDF file.

---

## Technology Stack

- **Python**: 3.13+
- **Application Framework**: [Streamlit](https://streamlit.io/)
- **Document Understanding Engine**: [Docling](https://github.com/DS4SD/docling)
- **Data & Image Processing**: [Pandas](https://pandas.pydata.org/), [Pillow](https://python-pillow.org/), [PyPDFium2](https://pypdfium2.readthedocs.io/)
- **Testing**: Python Standard Library `unittest`

---

## Setup & Installation

### 1. Prerequisites
Ensure Python 3.13+ is installed on your machine.

### 2. Activate Virtual Environment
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

### 3. Running the Application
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
All 10 unit tests verify domain models, bounding box logic, error handling, and end-to-end PDF parsing.

---

## Project Structure

```
ResearchLens/
├── app.py                  # Streamlit application entry point
├── src/
│   ├── __init__.py
│   ├── models.py           # Domain models (ParsedDocument, DocumentElement, ElementType)
│   ├── parser.py           # DocumentParser interface & DoclingParser implementation
│   ├── extractor.py        # Mapping Docling outputs to domain models
│   └── ui/
│       ├── __init__.py
│       ├── components.py   # Streamlit UI renderers and tabs
│       └── styles.py       # Custom CSS styling
├── tests/
│   ├── __init__.py
│   ├── test_models.py      # Unit tests for domain models
│   ├── test_extractor.py   # Unit tests for extraction logic
│   └── test_parser.py      # Unit tests for parser and error validation
├── AGENTS.md               # Persistent AI agent instructions & conventions
├── PROJECT.md              # Project vision, problem statement, and scope
├── PROGRESS.md             # Development status, completed work, and roadmap
├── ARCHITECTURE.md         # Component architecture, data flow, and diagrams
├── DECISIONS.md            # Technical decisions, rationales, and trade-offs
├── README.md               # Quickstart guide and documentation
└── .gitignore              # Git exclusions
```

---

## Development Status & Limitations

- **Current Status**: Phase 1 (The Document Reader) is fully implemented and tested.
- **First Load Overhead**: The initial conversion loads PyTorch and Docling layout models into memory (~3-5 seconds). Subsequent conversions on the cached engine are faster.
- **OCR Toggle**: OCR is disabled by default for speed; it can be toggled on in the sidebar for scanned papers.
- **Next Planned Features**: Semantic chunking, vector database integration, and citation-backed LLM question answering (Phase 2 & 3).
