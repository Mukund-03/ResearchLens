# ResearchLens System Architecture

## 1. Architectural Overview

ResearchLens is designed around a strictly decoupled, layered architecture. The ingestion, layout analysis, domain modeling, and user presentation layers are isolated to ensure that future NLP components (such as embeddings, semantic search, summarizers, and LLM reasoning) can consume parsed documents without depending on the UI.

```
                    +------------------------------------+
                    |        Uploaded PDF / Bytes        |
                    +------------------------------------+
                                      |
                                      v
+--------------------------------------------------------------------------+
|                        Ingestion & Parsing Layer                         |
|                                                                          |
|  [DocumentParser (ABC)] <---+--- [DoclingParser]                         |
|                             |    - PDF Validation (%PDF magic bytes)     |
|                             |    - Error handling (empty, corrupt, etc.) |
|                             |    - Docling DocumentConverter engine      |
+--------------------------------------------------------------------------+
                                      |
                                      v (ConversionResult)
+--------------------------------------------------------------------------+
|                        Extraction & Mapping Layer                        |
|                                                                          |
|  [src/extractor.py: build_parsed_document]                               |
|   - Reading order traversal via doc.iterate_items()                      |
|   - Structured table conversion to pandas DataFrame                      |
|   - Image extraction & caption association                               |
|   - Fine-grained provenance extraction (Page #, BBox, Charspan)          |
+--------------------------------------------------------------------------+
                                      |
                                      v
+--------------------------------------------------------------------------+
|                           Domain Model Layer                             |
|                                                                          |
|  [ParsedDocument]                                                        |
|   ├── DocumentMetadata (filename, pages, parse time, size)              |
|   ├── DocumentElement[] (id, type, text, level, bbox, DataFrame)         |
|   └── Pages Map (dimensions, element counts)                             |
+--------------------------------------------------------------------------+
                                      |
                                      v
+--------------------------------------------------------------------------+
|                           Presentation Layer                             |
|                                                                          |
|  [Streamlit UI: app.py]                                                  |
|   ├── Cached Parser Engine (@st.cache_resource)                          |
|   ├── Dynamic Sidebar Controls (OCR, Filters, Badges)                    |
|   └── Multi-View Tabs:                                                   |
|       ├── Structured Reading View                                        |
|       ├── Tables Explorer (DataFrames + CSV Download)                    |
|       ├── Figures Explorer                                               |
|       ├── Document Outline (TOC)                                         |
|       └── Raw Markdown / JSON Export                                     |
+--------------------------------------------------------------------------+
```

---

## 2. Component Responsibilities

### Ingestion & Parsing (`src/parser.py`)
- **`DocumentParser` (ABC)**: Abstract interface specifying `parse(source, filename) -> ParseResult`. Allows testing with mocks and future multi-parser orchestration.
- **`DoclingParser`**: Concrete implementation utilizing Docling's `DocumentConverter`.
  - Performs defensive input validation (checks for 0-byte inputs and standard `%PDF` file signatures).
  - Configures pipeline options: `do_ocr`, `generate_page_images`, `do_table_structure`.
  - Wraps parsing exceptions in a structured `ParseResult` object so errors are surfaced cleanly without crashes.

### Extraction & Normalization (`src/extractor.py`)
- **`build_parsed_document`**: Iterates over Docling's internal AST using `iterate_items(with_groups=False)` to guarantee canonical reading order.
- **Table Transformation**: Detects `TableItem`, invoking `export_to_dataframe()` and `export_to_markdown()`.
- **Figure & Caption Association**: Extracts `PictureItem`, capturing images and associating nearby or attached captions.
- **Provenance Resolution**: Resolves page numbers, bounding boxes (`BoundingBox(left, top, right, bottom)`), and character spans.

### Domain Models (`src/models.py`)
- **`ElementType`**: Unified enum covering titles, section headers, paragraphs, tables, pictures, formulas, references, footnotes, and code.
- **`DocumentElement`**: Self-contained representation of a structural node in reading order.
- **`ParsedDocument`**: Document root holding metadata, page dimensions, and query helpers (`get_tables()`, `get_figures()`, `get_sections()`, `get_elements_by_page()`).
- **`ParseResult`**: Standardized response wrapper containing success status, parsed document, and error messages.

### Presentation Layer (`app.py`, `src/ui/`)
- **`app.py`**: Streamlit application entry point managing user interactions and session state.
  - Caches `DoclingParser` using `@st.cache_resource` to avoid reloading neural network weights across widget interactions.
  - Caches document state in `st.session_state` so filtering and tab navigation do not trigger re-parsing.
- **`src/ui/components.py`**: Presentation renderers for individual element types, summary metrics cards, table viewers with CSV download, and outline generation.
- **`src/ui/styles.py`**: CSS enhancements for badges, cards, and academic paper typography.

---

## 3. Data Flow

1. **Upload**: User selects a PDF file via Streamlit's `st.file_uploader` (or clicks "Load Demo Research Paper").
2. **Validation**: `DoclingParser.validate_pdf_bytes()` checks file length and checks for the `%PDF` signature.
3. **Execution**: Bytes are wrapped into a Docling `DocumentStream` and processed by `DocumentConverter.convert()`.
4. **Mapping**: `build_parsed_document()` walks the resulting `DoclingDocument` in reading order, instantiating `DocumentElement` objects.
5. **Session Storage**: The completed `ParsedDocument` is stored in `st.session_state.current_doc`.
6. **Rendering**: The UI applies active sidebar filters (page number, element type) and renders the elements across the appropriate tabs.

---

## 4. Extension Points & Proposed Future Architecture

- **Semantic Chunker (`src/chunker.py` - Proposed)**: Will consume `ParsedDocument.elements` to generate hierarchy-aware chunks that do not cut across tables or mid-sentence boundaries.
- **Vector Store Connector (`src/vector_store.py` - Proposed)**: Will index chunks with page provenance for semantic search and RAG retrieval.
- **LLM Synthesis Service (`src/llm/` - Proposed)**: Will provide document question-answering and summarization with clickable citations.
