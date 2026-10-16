# Technical Architecture & Design Decisions

This document records significant technical decisions made during the development of ResearchLens.

---

## Decision 1: Use of Docling as the Primary PDF Parsing Engine

- **Decision**: Adopt IBM's Docling (`docling` and `docling-core`) as the primary document reader and layout analysis engine.
- **Reason**: Academic research papers frequently employ complex two-column formats (IEEE, Springer, ACM), multi-row tables, mathematical formulas, and embedded figures. Standard tools like PyPDF, PDFMiner, or naive OCR flatten text streams sequentially, interleaving columns and destroying reading order. Docling provides state-of-the-art layout analysis that detects reading order, tables, headers, and element boundaries.
- **Alternatives Considered**:
  - *PyPDF / PDFPlumber*: Fast and lightweight, but lack neural layout analysis; they interleave columns in two-column academic papers.
  - *Unstructured*: Strong multi-format parsing, but introduces heavy external dependencies and API overhead.
  - *Nougat / Marker*: Strong for academic markdown, but resource-heavy and less modular for table-to-DataFrame conversions.
- **Trade-offs**: Docling relies on neural network models (`docling-ibm-models`, `docling-layout-heron`) which require initial model weights download and ~3-5s initial initialization overhead.
- **Revisit Conditions**: If deployment environments strictly require ultra-low memory footprints (<500MB RAM) without neural models, a lightweight fallback parser may be added as an alternative implementation of `DocumentParser`.

---

## Decision 2: Use of Streamlit for the User Interface

- **Decision**: Implement the user interface in Streamlit.
- **Reason**: Streamlit provides rapid, native Python interactive UI capabilities, built-in support for dataframes (`st.dataframe`), file uploaders, metrics, and markdown rendering without requiring a separate JavaScript frontend.
- **Alternatives Considered**:
  - *FastAPI + React/Next.js*: More customizable UI, but introduces dual-stack complexity, extra build pipelines, and slower development velocity during initial research paper exploration.
  - *Gradio*: Good for machine learning demos, but less flexible for complex multi-tab document reading workflows.
- **Trade-offs**: Streamlit re-runs scripts on widget interaction. This was mitigated by implementing `@st.cache_resource` for the parser engine and storing parsed document state in `st.session_state`.
- **Revisit Conditions**: If ResearchLens evolves into a multi-tenant SaaS application requiring fine-grained user authentication, persistent database multi-user state, or custom canvas PDF annotations.

---

## Decision 3: Intermediate Structured Document Representation (`ParsedDocument`, `DocumentElement`)

- **Decision**: Define explicit domain models (`src/models.py`) rather than passing raw Docling document objects or immediately flattening output into markdown/strings.
- **Reason**:
  - Future AI features (semantic chunking, RAG citation, summarization) require rich structural metadata: element types, section hierarchy levels, page numbers, and bounding coordinates.
  - Tables should be preserved as queryable tabular objects (`pandas.DataFrame`) rather than just raw markdown text.
  - Decouples downstream code from Docling's internal library changes.
- **Alternatives Considered**:
  - *Flat Markdown / String*: Simple to render, but loses table structures, per-page filtering, bounding coordinates, and element-type classification.
  - *Direct DoclingDocument coupling*: Avoids creating custom models, but tightly couples the entire application to Docling's specific schema versions.
- **Trade-offs**: Requires an explicit transformation step (`src/extractor.py`) to convert Docling items into domain models.
- **Revisit Conditions**: None expected. The domain model layer provides clean decoupling.

---

## Decision 4: Strict Separation of Document Parsing from Presentation Logic

- **Decision**: Separate the parsing and extraction pipeline into `src/parser.py` and `src/extractor.py`, isolating it entirely from `app.py` and `src/ui/`.
- **Reason**: Allows automated testing without running Streamlit, allows headless CLI or batch processing of papers, and ensures new parsers or backends can be plugged in without modifying UI code.
- **Alternatives Considered**: Placing parsing logic directly inside Streamlit callbacks or page functions.
- **Trade-offs**: Requires maintaining clean interfaces (`DocumentParser` abstract base class and `ParseResult`).
- **Revisit Conditions**: None. This is a foundational software engineering principle.

---

## Decision 5: Standard Library `unittest` for Verification Suite

- **Decision**: Use Python's built-in `unittest` module for test cases rather than introducing external test runner dependencies.
- **Reason**: Aligns with the core project instruction to avoid unnecessary dependencies. `python -m unittest discover tests` executes identically in any standard Python environment without requiring `pip install pytest`.
- **Alternatives Considered**: `pytest`.
- **Trade-offs**: Slightly more verbose test class syntax compared to bare pytest functions, but completely dependency-free.
- **Revisit Conditions**: If advanced testing features (e.g., complex parameterization matrices or distributed test runners) become necessary.

---

## Decision 6: Post-Processing Front-Matter Reading-Order Normalization on Page 1

- **Decision**: Introduce a localized, geometry-aware front-matter normalization step (`normalize_page1_frontmatter_reading_order`) in `src/extractor.py` prior to element extraction.
- **Reason**:
  - In academic layouts (e.g. IEEE, ACM), multiple authors are positioned horizontally across 2 or more columns beneath the full-width title.
  - Docling's object-detection model classifies author blocks as generic `text` (not dedicated author metadata). Consequently, Docling's column-based reading order algorithm groups Author 1 with Column 1 and Author 2 with Column 2, traversing Column 1 through the Abstract, Keywords, and Introduction all the way to the bottom of the page before visiting Author 2 in Column 2.
  - This erroneously injects Author 2 directly into the middle of an Introduction sentence where the body wraps from Column 1 into Column 2.
- **Alternatives Considered**:
  - *Hardcoding two-column author extraction*: Strongly rejected; papers may have single-column, 3-column, or irregular author blocks.
  - *Attempting to retrain Docling models*: Impractical, resource-intensive, and introduces external model dependencies.
  - *Relying solely on PDF raw text streams*: Fails on complex layouts where text stream order does not match visual layout.
- **Solution & Trade-offs**:
  - The normalization detects the Page 1 body boundary (the Abstract or first major Section Header).
  - Any element on Page 1 physically located strictly above this boundary ($bbox.b \ge Y_{body\_start}$) that was scheduled after it in the traversal is identified as an out-of-order header element and restored to its natural position in the header section before the body starts.
  - Completely no-op on single-column documents or documents that are already correctly ordered.
- **Revisit Conditions**: If future versions of Docling incorporate a dedicated semantic `author_group` cluster or native multi-column header grouping model.

---

## Decision 7: Adoption of PyPdfiumDocumentBackend for PDF Ingestion

- **Decision**: Configure Docling's `PdfFormatOption` to use `PyPdfiumDocumentBackend` rather than the default `ThreadedDoclingParseDocumentBackend`.
- **Reason**:
  - Academic papers (e.g. IEEE Access) frequently embed subset PostScript Type 1 / OpenType CFF fonts without `/ToUnicode` CMaps or `/Encoding` dictionaries.
  - The default `docling-parse` C++ engine fails to decode typographic ligatures (such as `fi`, `fl`, `ff`, `ffi`) in these fonts, substituting them with the Unicode replacement character `\ufffd` (``) across words like `confidentiality` (`condentiality`), `modifications` (`modications`), and `findings` (`ndings`).
  - `PyPdfiumDocumentBackend` uses Google's Chromium PDFium engine with FreeType and the Adobe Glyph List (AGL), correctly resolving embedded ligature glyphs to clean UTF-8 text without producing `\ufffd`.
- **Alternatives Considered**:
  - *Heuristic dictionary/regex replacement*: Brittle, fails on obscure technical terms, and risks improper substitutions.
  - *OCR-only pipeline*: Drastically slower (3-5x runtime increase per page) and introduces OCR recognition noise.
- **Trade-offs**:
  - Marginal increase in processing time (~2s across 7 pages).
  - Minor tokenization variance where PDFium inserts whitespace around isolated hyphen glyphs (e.g. `Two - Stage` vs `Two-Stage`), but preserves accurate Unicode em-dashes (`U+2014`).
  - Introduces zero additional dependencies since `pypdfium2` is already a core installed package in the project.
- **Revisit Conditions**: If upstream `docling-parse` releases a CFF font decoder with native Adobe Glyph List support for embedded Type 1 fonts lacking `/ToUnicode` tables.
