# Antigravity Persistent Project Instructions: ResearchLens

## 1. Project Purpose & Current Scope
ResearchLens is an NLP-based scientific paper analysis tool designed to parse, analyze, and extract insights from academic literature (IEEE, Springer, ACM, arXiv).
The current scope is strictly limited to **Part 1 & 2: The Document Reader**—high-fidelity, layout-aware parsing of PDF research papers, preserving reading order, structured tables, figures, formulas, and page provenance. AI features (summarization, Q&A, embeddings) are explicitly planned for subsequent phases and must not be implemented yet.

## 2. Technology Stack
- **Language**: Python 3.13+
- **Application Framework**: Streamlit
- **Document Layout & Parsing Engine**: Docling (`docling`, `docling-core`)
- **Data Structures & Processing**: Pandas, Pillow, PyPDFium2
- **Testing**: Python Standard Library `unittest` (avoids unnecessary third-party test dependencies)

## 3. Core Architectural Principles & Conventions
- **Decoupled Architecture**: Keep parser/processing logic (`src/parser.py`, `src/extractor.py`) strictly isolated from the UI presentation layer (`app.py`, `src/ui/`).
- **Domain Abstraction**: Downstream components must interact only with normalized domain models (`ParsedDocument`, `DocumentElement`, `DocumentMetadata`) defined in `src/models.py`, never directly with raw internal parser objects.
- **Preserve Structure & Provenance**: Always retain canonical reading order, element classifications, page numbers, and bounding coordinates for citation integrity.
- **Type Hints & Clean Code**: Use type annotations across all function and class signatures.

## 4. Development & Maintenance Guidelines
- **Inspect Before Modifying**: Always read and understand existing code and documentation before making changes.
- **Zero Unnecessary Dependencies**: Do not introduce additional packages unless explicitly approved or strictly required.
- **Never Overwrite Working Implementations**: Do not destroy or replace existing working functionality without a clear, verified rationale.
- **Defensive Error Handling**: Gracefully handle invalid inputs, empty documents, corrupted PDFs, and parser edge cases without crashing.
- **Empirical Verification**: Verify changes with automated tests (`python -m unittest discover tests`) or running processes. Do not claim something works without verifying it.
- **Documentation Hygiene**: Whenever meaningful architectural or implementation changes occur, update `PROGRESS.md`, `ARCHITECTURE.md`, or `DECISIONS.md` accordingly.
- **Version Control Safety**: Do not commit or push changes to Git unless explicitly requested by the user. Keep `.venv/`, caches, and model weights excluded.
