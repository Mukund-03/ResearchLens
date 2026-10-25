"""ResearchLens: Streamlit application entry point.

NLP-based research paper analysis tool using Docling for layout-aware document reading.
"""

from __future__ import annotations

import io
import logging
import os
from typing import Optional

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

import streamlit as st

from src.embeddings import VoyageEmbeddingService
from src.models import ElementType, ParsedDocument
from src.parser import DoclingParser
from src.retrieval import SemanticRetrievalService
from src.ui.components import (
    inject_custom_styles,
    render_evaluation_tab,
    render_evidence_retrieval_tab,
    render_export_tab,
    render_figures_tab,
    render_header,
    render_indexing_status_card,
    render_metrics_cards,
    render_outline_tab,
    render_rag_qa_tab,
    render_structured_reading_view,
    render_tables_tab,
)

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("researchlens")

# Streamlit Page Configuration
st.set_page_config(
    page_title="ResearchLens",
    page_icon="🔬",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_resource(show_spinner=False)
def get_parser(do_ocr: bool) -> DoclingParser:
    """Instantiate and cache DoclingParser to prevent reloading models across interactions."""
    logger.info("Initializing cached DoclingParser (do_ocr=%s)...", do_ocr)
    return DoclingParser(
        do_ocr=do_ocr,
        generate_page_images=True,
        do_table_structure=True,
    )


def create_sample_paper_bytes() -> bytes:
    """Generate a minimal valid sample PDF for immediate testing."""
    sample_pdf = b"""%PDF-1.4
1 0 obj
<< /Type /Catalog /Pages 2 0 R >>
endobj
2 0 obj
<< /Type /Pages /Kids [3 0 R] /Count 1 >>
endobj
3 0 obj
<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>
endobj
4 0 obj
<< /Length 260 >>
stream
BT
/F1 18 Tf
50 720 Td
(ResearchLens: Layout-Aware Document Analysis) Tj
/F1 14 Tf
0 -36 Td
(1. Introduction) Tj
/F1 11 Tf
0 -26 Td
(Scientific research papers commonly use multi-column layouts and structured tables.) Tj
/F1 14 Tf
0 -36 Td
(2. Methodology) Tj
/F1 11 Tf
0 -26 Td
(We apply Docling to parse complex documents while preserving canonical reading order.) Tj
ET
endstream
endobj
5 0 obj
<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>
endobj
xref
0 6
0000000000 65535 f 
0000000009 00000 n 
0000000058 00000 n 
0000000115 00000 n 
0000000244 00000 n 
0000000556 00000 n 
trailer
<< /Size 6 /Root 1 0 R >>
startxref
635
%%EOF
"""
    return sample_pdf


def main() -> None:
    """Main application loop."""
    inject_custom_styles()
    render_header()

    # Sidebar: Controls and Configuration
    st.sidebar.markdown("### ⚙️ Parser Settings")
    do_ocr = st.sidebar.checkbox(
        "Enable OCR",
        value=False,
        help="Run optical character recognition for scanned or image-only documents. Slower.",
    )
    show_provenance = st.sidebar.checkbox(
        "Show Page & Element Badges",
        value=True,
        help="Display page numbers and structural element badges beside content.",
    )

    st.sidebar.markdown("---")
    st.sidebar.markdown("### 🔌 API Services")
    voyage_configured = bool(os.environ.get("VOYAGE_API_KEY", "").strip())
    groq_configured = bool(os.environ.get("GROQ_API_KEY", "").strip())

    v_col1, v_col2 = st.sidebar.columns([3, 2])
    with v_col1:
        st.caption("Voyage AI")
    with v_col2:
        if voyage_configured:
            st.markdown('<span style="color: #059669; font-weight: 600; font-size: 0.8rem;">● Configured</span>', unsafe_allow_html=True)
        else:
            st.markdown('<span style="color: #dc2626; font-weight: 600; font-size: 0.8rem;">○ Missing</span>', unsafe_allow_html=True)

    g_col1, g_col2 = st.sidebar.columns([3, 2])
    with g_col1:
        st.caption("Groq AI")
    with g_col2:
        if groq_configured:
            st.markdown('<span style="color: #059669; font-weight: 600; font-size: 0.8rem;">● Configured</span>', unsafe_allow_html=True)
        else:
            st.markdown('<span style="color: #dc2626; font-weight: 600; font-size: 0.8rem;">○ Missing</span>', unsafe_allow_html=True)

    if not voyage_configured or not groq_configured:
        with st.sidebar.expander("Setup Instructions", expanded=False):
            st.caption(
                "Configure missing API credentials in your local `.env` file:\n\n"
                "- `VOYAGE_API_KEY`: Required for semantic document indexing\n"
                "- `GROQ_API_KEY`: Required for grounded answer generation\n\n"
                "Credentials are read automatically and never exposed in the UI."
            )

    st.sidebar.markdown("---")
    st.sidebar.markdown("### 📁 Upload Document")
    uploaded_file = st.sidebar.file_uploader(
        "Choose a PDF research paper",
        type=["pdf"],
        help="Upload a research paper in PDF format (IEEE, Springer, arXiv, ACM, etc.)",
    )

    demo_clicked = st.sidebar.button("📄 Load Demo Research Paper", use_container_width=True)

    # State management for parsed document
    if "current_doc" not in st.session_state:
        st.session_state.current_doc = None
    if "current_file_key" not in st.session_state:
        st.session_state.current_file_key = None

    # Handle document input
    active_bytes: Optional[bytes] = None
    active_filename: Optional[str] = None

    if uploaded_file is not None:
        file_key = f"{uploaded_file.name}_{uploaded_file.size}_{do_ocr}"
        if st.session_state.current_file_key != file_key:
            active_bytes = uploaded_file.getvalue()
            active_filename = uploaded_file.name
            st.session_state.current_file_key = file_key
    elif demo_clicked:
        active_bytes = create_sample_paper_bytes()
        active_filename = "demo_paper.pdf"
        st.session_state.current_file_key = f"demo_sample_{do_ocr}"

    # Parse document if new file loaded
    if active_bytes is not None and active_filename is not None:
        parser = get_parser(do_ocr=do_ocr)
        with st.spinner(f"Analyzing '{active_filename}' with Docling layout model..."):
            result = parser.parse(active_bytes, filename=active_filename)

        if result.success and result.document is not None:
            st.session_state.current_doc = result.document
            st.toast(f"Successfully parsed '{active_filename}'!", icon="✅")
        else:
            st.session_state.current_doc = None
            st.error(f"❌ **Parsing Failed**: {result.error_message}")
            if result.error_details:
                with st.expander("Technical Error Details"):
                    st.code(result.error_details)

    doc: Optional[ParsedDocument] = st.session_state.current_doc

    if doc is None:
        # Welcome / Empty State view
        render_welcome_state()
        return

    # Document Sidebar Metadata & Filters
    st.sidebar.markdown("---")
    st.sidebar.markdown("### 🔍 Filters & Navigation")

    # Page filter
    page_options = ["All Pages"] + [f"Page {p}" for p in sorted(doc.pages.keys())]
    selected_page_str = st.sidebar.selectbox("Filter by Page", options=page_options)

    # Element type filter
    type_filter_options = [
        "All Content",
        "Sections & Headings",
        "Paragraphs",
        "Tables",
        "Figures",
        "Formulas",
        "References",
    ]
    selected_type_filter = st.sidebar.selectbox(
        "Filter by Element Type", options=type_filter_options
    )

    # Display Sidebar Document Stats
    st.sidebar.markdown("---")
    st.sidebar.markdown("### 📋 Document Info")
    st.sidebar.text(f"File: {doc.metadata.filename}")
    st.sidebar.text(f"Size: {doc.metadata.file_size_display}")
    st.sidebar.text(f"Pages: {doc.metadata.num_pages}")
    st.sidebar.text(f"Parsing Time: {doc.metadata.parse_duration_seconds:.2f}s")

    # Main Area: Title Banner & Metrics
    st.markdown(f"### 📄 {doc.metadata.title or doc.metadata.filename}")
    render_metrics_cards(doc)
    st.markdown("<div style='height: 0.5rem'></div>", unsafe_allow_html=True)

    # Document Indexing Lifecycle Management
    retrieval_service = SemanticRetrievalService(embedding_service=VoyageEmbeddingService())
    cache_key = retrieval_service.get_cache_key(doc)

    if "last_indexed_key" not in st.session_state:
        st.session_state.last_indexed_key = None
    if "indexing_failed" not in st.session_state:
        st.session_state.indexing_failed = False
    if "indexing_error" not in st.session_state:
        st.session_state.indexing_error = None

    # Invalidate indexing state when a new/different document is loaded
    if st.session_state.last_indexed_key != cache_key:
        st.session_state.last_indexed_key = cache_key
        st.session_state.indexing_failed = False
        st.session_state.indexing_error = None

    is_ready = retrieval_service.is_document_ready(doc)

    # Automatic indexing trigger after extraction: run once if not ready and not failed
    if not is_ready and not st.session_state.indexing_failed:
        api_key = os.environ.get("VOYAGE_API_KEY")
        if not api_key:
            st.warning(
                "⚠️ **Voyage API Key Missing**: Semantic retrieval requires `VOYAGE_API_KEY`. "
                "Please configure your API key in your `.env` file or environment variables to enable semantic indexing."
            )
        else:
            status_container = st.container()
            with status_container:
                st.markdown("#### ⏳ Document Indexing Lifecycle in Progress")
                stage_text = st.empty()
                progress_bar = st.progress(0.1)
                wait_box = st.empty()

                def progress_cb(completed: int, total: int, status_msg: str) -> None:
                    pct = completed / max(1, total) if total > 0 else 0.1
                    progress_bar.progress(min(1.0, max(0.05, pct)))
                    stage_text.markdown(f"**Stage Progress**: {status_msg}")

                def wait_cb(wait_sec: float, reason: str) -> None:
                    wait_box.info(f"⏳ **Rate-Limit Pacing Active**: {reason}")

                try:
                    retrieval_service.index_document(
                        doc=doc,
                        progress_callback=progress_cb,
                        wait_callback=wait_cb,
                    )
                    st.session_state.indexing_failed = False
                    st.session_state.indexing_error = None
                    st.toast("Document indexed successfully! Semantic search is READY.", icon="✅")
                    st.rerun()
                except Exception as exc:
                    st.session_state.indexing_failed = True
                    st.session_state.indexing_error = str(exc)
                    st.error(f"❌ **Indexing Failed**: {exc}")

    # Render indexing status card
    render_indexing_status_card(doc, retrieval_service=retrieval_service)
    st.markdown("<div style='height: 0.5rem'></div>", unsafe_allow_html=True)

    # Filter elements according to user selection
    filtered_elements = doc.elements

    if selected_page_str != "All Pages":
        target_page = int(selected_page_str.split()[1])
        filtered_elements = [el for el in filtered_elements if el.page_no == target_page]

    if selected_type_filter == "Sections & Headings":
        filtered_elements = [
            el
            for el in filtered_elements
            if el.element_type in (ElementType.SECTION_HEADER, ElementType.TITLE)
        ]
    elif selected_type_filter == "Paragraphs":
        filtered_elements = [
            el for el in filtered_elements if el.element_type == ElementType.PARAGRAPH
        ]
    elif selected_type_filter == "Tables":
        filtered_elements = [
            el for el in filtered_elements if el.element_type == ElementType.TABLE
        ]
    elif selected_type_filter == "Figures":
        filtered_elements = [
            el for el in filtered_elements if el.element_type == ElementType.PICTURE
        ]
    elif selected_type_filter == "Formulas":
        filtered_elements = [
            el for el in filtered_elements if el.element_type == ElementType.FORMULA
        ]
    elif selected_type_filter == "References":
        filtered_elements = [
            el for el in filtered_elements if el.element_type == ElementType.REFERENCE
        ]

    # Tabs for distinct views: Grounded RAG Q&A + Evidence Retrieval + Document Views + Evaluation
    tab0, tab1, tab2, tab3, tab4, tab5, tab6, tab7 = st.tabs(
        [
            "💬 Grounded Q&A (RAG)",
            "🎯 Find Evidence",
            f"📖 Structured Reading View ({len(filtered_elements)})",
            f"📊 Tables ({len(doc.get_tables())})",
            f"🖼️ Figures ({len(doc.get_figures())})",
            f"📑 Document Outline ({len(doc.get_sections())})",
            "💾 Export & Raw Markdown",
            "🧪 Evaluation",
        ]
    )

    with tab0:
        render_rag_qa_tab(doc, retrieval_service=retrieval_service)

    with tab1:
        render_evidence_retrieval_tab(doc, retrieval_service=retrieval_service)

    with tab2:
        if (
            selected_page_str != "All Pages"
            or selected_type_filter != "All Content"
        ):
            st.caption(
                f"Showing filtered results for **{selected_page_str}** and "
                f"**{selected_type_filter}** ({len(filtered_elements)} items)."
            )
        render_structured_reading_view(
            filtered_elements, show_provenance=show_provenance
        )

    with tab3:
        render_tables_tab(doc)

    with tab4:
        render_figures_tab(doc)

    with tab5:
        render_outline_tab(doc)

    with tab6:
        render_export_tab(doc)

    with tab7:
        render_evaluation_tab(doc)



def render_welcome_state() -> None:
    """Render helpful initial state when no document is currently loaded."""
    st.markdown(
        """
        <div class="doc-card">
            <h3>Welcome to ResearchLens</h3>
            <p>
                ResearchLens is a high-precision document reader and evidence retrieval tool designed specifically for scientific papers.
                Unlike naive text extractors, ResearchLens leverages <b>Docling</b> to understand complex academic layouts and <b>Voyage AI (voyage-4-large)</b> for dense semantic retrieval.
            </p>
            <h4>Key Capabilities</h4>
            <ul>
                <li><b>Grounded AI Question Answering (RAG):</b> Ask questions and receive synthesized, factual answers powered by <b>Groq (llama-3.3-70b-versatile)</b> with verified citations linking directly to underlying paper passages.</li>
                <li><b>Semantic Evidence Retrieval:</b> Retrieve exact evidence passages ranked by cosine similarity with Voyage AI's flagship <code>voyage-4-large</code> model (1024-dim).</li>
                <li><b>Layout-Aware Reading Order:</b> Correctly navigates two-column IEEE, Springer, and ACM formats without interleaving columns.</li>
                <li><b>Structured Tables:</b> Detects rows, columns, and headers, rendering them as interactive DataFrames with CSV export.</li>
                <li><b>Provenance & Citation Tracking:</b> Retains page numbers, element types, and bounding coordinates for citation integrity.</li>
                <li><b>Multi-Modal Distinctions:</b> Distinguishes section headings, body paragraphs, figures, mathematical formulas, and references.</li>
            </ul>
            <p><i>To get started, upload a PDF paper from the sidebar or click <b>"Load Demo Research Paper"</b>.</i></p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    from src.evaluation import EvaluationStore

    if EvaluationStore().get_all_runs():
        st.markdown("---")
        with st.expander("🧪 View Previously Saved Evaluation Runs & Export CSV", expanded=False):
            render_evaluation_tab()



if __name__ == "__main__":
    main()
