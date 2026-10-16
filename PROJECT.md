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

## 4. Feature Status

### Currently Implemented
- [x] **Document Reader Core**: Decoupled parsing engine leveraging Docling layout analysis.
- [x] **Preserved Reading Order**: Traversal of document structures honoring two-column and mixed-layout academic flows.
- [x] **Structured Table Extraction**: Automatic conversion of detected tables into interactive pandas DataFrames with CSV export.
- [x] **Figure & Caption Association**: Identification of visual figures and their associated captions.
- [x] **Multi-Modal Element Classification**: Automatic typing of titles, section headers, paragraphs, formulas, references, and headers/footers.
- [x] **Page Provenance Tracking**: Association of every element with its source page number and bounding coordinates.
- [x] **Interactive Streamlit Interface**: Clean UI with multi-view tabs (Reading View, Table Explorer, Figure Explorer, Document Outline, Export).
- [x] **Defensive Error Handling**: Explicit validation for empty files, invalid file types, corrupted PDFs, and parser failures.
- [x] **Configurable Processing**: Sidebar controls for OCR toggling, page filtering, element filtering, and provenance badges.

### Planned Features (Future Phases)
- [ ] **Semantic Chunking & Embedding Pipeline**: Provenance-aware chunking for vector search.
- [ ] **Paper Summarization**: Section-by-section and executive summaries using LLMs.
- [ ] **Contextual Research Q&A**: Interactive chat grounded in extracted document elements with page citations.
- [ ] **Formula & Citation Cross-Referencing**: Automatic linking between in-text citations and the bibliography.
- [ ] **Comparative Paper Analysis**: Side-by-side comparison of methodologies and benchmark tables across multiple papers.

## 5. Technology Stack
- **Core Language**: Python 3.13+
- **Application Framework**: Streamlit
- **Document Understanding Engine**: Docling (`docling`, `docling-core`)
- **Data & Image Processing**: Pandas, Pillow, PyPDFium2
- **Testing & Verification**: Python Standard Library `unittest`

## 6. Functional & Non-Functional Requirements
- **Reliability**: Graceful handling of diverse PDF types (digital-born, scanned, malformed) without application crashes.
- **Modularity**: Clean separation of parser logic, data models, and UI components.
- **Performance**: Caching model instances across Streamlit reruns to prevent repeated PyTorch weight loads.
- **Accuracy**: Avoiding naive string flattening; preserving structured data objects (DataFrames, hierarchies).
- **Minimal Dependencies**: Relying on installed core libraries rather than introducing extraneous tools.

## 7. Known Limitations & Design Considerations
- **First-Load Model Latency**: The initial instantiation of Docling layout models requires loading neural network weights into memory (cached on subsequent runs).
- **OCR Overhead**: OCR on multi-page scanned documents is computationally intensive; OCR is disabled by default and toggleable when needed.
- **Complex Nested Formulas**: Inline mathematical expressions are extracted as text or LaTeX strings; advanced LaTeX rendering depends on PDF typesetting quality.
- **Vector / In-Memory Footprint**: Generating page images for extremely long documents (e.g., 100+ pages) requires significant memory.
