"""Streamlit UI components for rendering structured research papers.

Provides clean, modular presentation components that consume domain models.
"""

from __future__ import annotations

import json
import os
from typing import Optional
import streamlit as st
import pandas as pd

from src.models import (
    DocumentElement,
    DocumentMetadata,
    ElementType,
    ParsedDocument,
    RetrievedPassage,
)
from src.embeddings import VoyageEmbeddingService
from src.retrieval import SemanticRetrievalService
from src.ui.styles import RESEARCHLENS_CSS


def inject_custom_styles() -> None:
    """Inject custom CSS into the Streamlit app."""
    st.markdown(RESEARCHLENS_CSS, unsafe_allow_html=True)


def render_header() -> None:
    """Render the application branding and header."""
    st.markdown('<h1 class="main-header">🔬 ResearchLens</h1>', unsafe_allow_html=True)
    st.markdown(
        '<p class="main-subtitle">'
        "Structured scientific document reader & layout analysis for research papers"
        "</p>",
        unsafe_allow_html=True,
    )


def render_metrics_cards(doc: ParsedDocument) -> None:
    """Render a responsive grid of document summary metrics."""
    meta = doc.metadata
    tables = doc.get_tables()
    figures = doc.get_figures()
    sections = doc.get_sections()

    col1, col2, col3, col4, col5 = st.columns(5)
    with col1:
        st.metric("Total Pages", meta.num_pages)
    with col2:
        st.metric("Total Elements", len(doc.elements))
    with col3:
        st.metric("Sections", len(sections))
    with col4:
        st.metric("Tables", len(tables))
    with col5:
        st.metric("Figures", len(figures))


def render_element(element: DocumentElement, show_provenance: bool = True) -> None:
    """Render a single DocumentElement according to its structural type."""
    page_tag = (
        f'<span class="elem-tag tag-page">Page {element.page_no}</span>'
        if show_provenance and element.page_no
        else ""
    )

    if element.element_type == ElementType.TITLE:
        st.markdown(f"### {element.text}")
        if page_tag:
            st.markdown(page_tag, unsafe_allow_html=True)

    elif element.element_type == ElementType.SECTION_HEADER:
        level = element.level or 2
        prefix = "#" * min(max(level, 2), 4)
        header_tag = f'<span class="elem-tag tag-header">H{level}</span>'
        st.markdown(f"{prefix} {element.text}")
        if show_provenance:
            st.markdown(f"{page_tag}{header_tag}", unsafe_allow_html=True)

    elif element.element_type == ElementType.TABLE:
        table_tag = '<span class="elem-tag tag-table">Table</span>'
        st.markdown(f"{page_tag}{table_tag}", unsafe_allow_html=True)

        if element.caption:
            st.caption(f"**Caption:** {element.caption}")

        if element.table_data is not None and not element.table_data.empty:
            st.dataframe(element.table_data, use_container_width=True)

            # Table download option
            csv_data = element.table_data.to_csv(index=False).encode("utf-8")
            st.download_button(
                label=f"📥 Download {element.id} as CSV",
                data=csv_data,
                file_name=f"{element.id}_table.csv",
                mime="text/csv",
                key=f"dl_{element.id}",
            )
        elif element.table_markdown:
            st.markdown(element.table_markdown)
        else:
            st.info("Table structure detected, but content could not be tabulated.")

        if element.image is not None:
            with st.expander("View Table Image"):
                st.image(element.image, caption=element.caption or element.id)

    elif element.element_type == ElementType.PICTURE:
        figure_tag = '<span class="elem-tag tag-figure">Figure</span>'
        st.markdown(f"{page_tag}{figure_tag}", unsafe_allow_html=True)

        if element.image is not None:
            st.image(element.image, caption=element.caption or "Extracted Figure")
        elif element.caption:
            st.info(f"🖼️ **Figure:** {element.caption}")
        else:
            st.markdown(f"*Figure ({element.id}) detected without preview image.*")

    elif element.element_type == ElementType.FORMULA:
        formula_tag = '<span class="elem-tag tag-formula">Formula</span>'
        st.markdown(f"{page_tag}{formula_tag}", unsafe_allow_html=True)
        cleaned_text = element.text.strip("$").strip()
        try:
            st.latex(cleaned_text)
        except Exception:
            st.code(element.text, language="latex")

    elif element.element_type == ElementType.REFERENCE:
        st.markdown(
            f'<div class="reference-item">{page_tag} {element.text}</div>',
            unsafe_allow_html=True,
        )

    elif element.element_type == ElementType.CODE:
        if page_tag:
            st.markdown(page_tag, unsafe_allow_html=True)
        st.code(element.text)

    elif element.element_type == ElementType.LIST_ITEM:
        st.markdown(f"* {element.text}")

    elif element.element_type in (ElementType.PAGE_HEADER, ElementType.PAGE_FOOTER):
        # Muted rendering for recurring page headers/footers
        with st.expander(f"Header/Footer ({element.raw_label} - Page {element.page_no})"):
            st.caption(element.text)

    else:
        # Standard paragraph or generic text
        st.write(element.text)


def render_structured_reading_view(
    elements: list[DocumentElement],
    show_provenance: bool = True,
) -> None:
    """Render a list of elements in sequence, preserving reading order."""
    if not elements:
        st.info("No elements match the current filter selection.")
        return

    for elem in elements:
        render_element(elem, show_provenance=show_provenance)
        st.markdown("<div style='height: 0.35rem'></div>", unsafe_allow_html=True)


def render_tables_tab(doc: ParsedDocument) -> None:
    """Dedicated explorer for extracted tables."""
    tables = doc.get_tables()
    if not tables:
        st.info("No tables were detected in this document.")
        return

    st.write(f"Found **{len(tables)}** structured table(s) in this document:")
    for idx, table in enumerate(tables, start=1):
        with st.container():
            st.markdown(f"#### Table {idx} (Page {table.page_no or 'Unknown'})")
            if table.caption:
                st.caption(f"**Caption:** {table.caption}")

            if table.table_data is not None and not table.table_data.empty:
                st.caption(
                    f"Shape: {table.table_data.shape[0]} rows × {table.table_data.shape[1]} columns"
                )
                st.dataframe(table.table_data, use_container_width=True)

                csv_bytes = table.table_data.to_csv(index=False).encode("utf-8")
                st.download_button(
                    label=f"📥 Download Table {idx} (CSV)",
                    data=csv_bytes,
                    file_name=f"table_{idx}.csv",
                    mime="text/csv",
                    key=f"tab_csv_{idx}",
                )
            elif table.table_markdown:
                st.markdown(table.table_markdown)
            else:
                st.warning("Table content could not be tabulated into a DataFrame.")

            if table.image is not None:
                st.image(table.image, caption=f"Table {idx} rendered image")

            st.divider()


def render_figures_tab(doc: ParsedDocument) -> None:
    """Dedicated explorer for extracted figures and captions."""
    figures = doc.get_figures()
    if not figures:
        st.info("No figures or picture elements were detected in this document.")
        return

    st.write(f"Found **{len(figures)}** figure element(s):")
    for idx, fig in enumerate(figures, start=1):
        with st.container():
            st.markdown(f"#### Figure {idx} (Page {fig.page_no or 'Unknown'})")
            if fig.caption:
                st.caption(f"**Caption:** {fig.caption}")
            if fig.image is not None:
                st.image(fig.image, caption=fig.caption or f"Figure {idx}")
            else:
                st.info(
                    "Figure detected in layout, but preview image was not rendered. "
                    "Ensure 'generate_page_images' is enabled if image previews are desired."
                )
            st.divider()


def render_outline_tab(doc: ParsedDocument) -> None:
    """Render document outline / table of contents from extracted headings."""
    sections = doc.get_sections()
    if not sections:
        st.info("No section headings were detected in this document.")
        return

    st.write(f"Detected **{len(sections)}** heading(s):")
    for s in sections:
        level = s.level or 2
        indent = "&nbsp;" * ((level - 1) * 4)
        page_badge = f"*(Page {s.page_no})*" if s.page_no else ""
        st.markdown(f"{indent} • **{s.text}** {page_badge}", unsafe_allow_html=True)


def render_export_tab(doc: ParsedDocument) -> None:
    """Render full markdown view and export options."""
    col1, col2 = st.columns(2)
    with col1:
        st.download_button(
            label="📥 Download Full Markdown (.md)",
            data=doc.full_markdown.encode("utf-8"),
            file_name=f"{doc.metadata.filename}.md",
            mime="text/markdown",
            use_container_width=True,
        )

    with col2:
        # Prepare structured JSON export
        export_data = {
            "metadata": doc.to_summary_dict(),
            "elements": [
                {
                    "id": el.id,
                    "type": el.element_type.value,
                    "page_no": el.page_no,
                    "text": el.text,
                    "caption": el.caption,
                    "level": el.level,
                    "provenance": [
                        {
                            "page_no": p.page_no,
                            "bbox": {
                                "left": p.bbox.left,
                                "top": p.bbox.top,
                                "right": p.bbox.right,
                                "bottom": p.bbox.bottom,
                                "coord_origin": p.bbox.coord_origin,
                            }
                            if p.bbox
                            else None,
                            "charspan": p.charspan,
                        }
                        for p in el.provenance
                    ],
                }
                for el in doc.elements
            ],
        }
        json_str = json.dumps(export_data, indent=2)
        st.download_button(
            label="📥 Download Structured JSON (.json)",
            data=json_str.encode("utf-8"),
            file_name=f"{doc.metadata.filename}_structured.json",
            mime="application/json",
            use_container_width=True,
        )

    st.markdown("### Markdown Preview")
    st.text_area(
        label="Docling Markdown Export",
        value=doc.full_markdown,
        height=500,
    )


def render_indexing_status_card(
    doc: ParsedDocument,
    retrieval_service: Optional[SemanticRetrievalService] = None,
) -> None:
    """Render the document indexing lifecycle status component.

    Displays stages:
    1. PDF extraction
    2. Text chunking
    3. Document embedding generation
    4. Saving embeddings
    5. Ready to search
    """
    service = retrieval_service or SemanticRetrievalService(embedding_service=VoyageEmbeddingService())
    is_ready = service.is_document_ready(doc)
    doc_id = doc.metadata.filename or "document.pdf"
    cache_key = service.get_cache_key(doc)

    if is_ready:
        cached = service.vector_store.load(doc_id, cache_key)
        chunk_count = len(cached[0]) if cached else 0
        st.markdown(
            f"""
            <div style="background: rgba(16, 185, 129, 0.08); border: 1px solid rgba(16, 185, 129, 0.35); border-radius: 8px; padding: 12px 18px; margin-bottom: 16px; display: flex; align-items: center; justify-content: space-between;">
                <div>
                    <span style="font-weight: 700; color: #10b981; font-size: 0.95rem;">✅ READY TO SEARCH</span>
                    <span style="color: #64748b; font-size: 0.85rem; margin-left: 10px;">
                        • All {chunk_count} layout-aware passages indexed with Voyage AI (voyage-4-large, 1024-dim)
                    </span>
                </div>
                <span class="elem-tag tag-score" style="margin: 0; background: rgba(16, 185, 129, 0.2); color: #10b981; font-weight: 600;">100% Indexed</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    failed = st.session_state.get("indexing_failed", False)
    error_msg = st.session_state.get("indexing_error", None)

    if failed:
        st.error(f"❌ **Document Indexing Failed**: {error_msg or 'Unknown error'}")
        st.info(
            "Extracted layout elements, tables, and text remain fully functional in the other tabs. "
            "Previously completed embedding batches are preserved in local cache."
        )
        if st.button("🔄 Retry Indexing", type="primary", key="retry_indexing_card_btn"):
            st.session_state.indexing_failed = False
            st.session_state.indexing_error = None
            st.rerun()
    else:
        st.warning(
            "⏳ **Document Indexing Incomplete**: Semantic retrieval requires document embeddings. "
            "Indexing will run automatically once API credentials are provided."
        )


def render_evidence_retrieval_tab(
    doc: ParsedDocument,
    retrieval_service: Optional[SemanticRetrievalService] = None,
) -> None:
    """Render the semantic retrieval and evidence search interface.

    Enforces that documents must be fully indexed and marked READY before searches run.
    Querying embeds only the question and retrieves stored document vectors without re-indexing.
    """
    st.markdown("### 🎯 Semantic Evidence Search")
    st.caption(
        "Retrieve exact passages from the paper ranked by semantic similarity using "
        "Voyage AI's **voyage-4-large** embedding model (1024-dimension vectors, cosine similarity)."
    )

    service = retrieval_service or SemanticRetrievalService(embedding_service=VoyageEmbeddingService())
    is_ready = service.is_document_ready(doc)

    # Question input and top-k selection
    col_input, col_k = st.columns([4, 1])
    with col_input:
        query = st.text_input(
            "Research Question or Evidence Query:",
            placeholder="e.g., What encryption algorithms and key sizes were evaluated?",
            key="retrieval_query",
            disabled=not is_ready,
        )
    with col_k:
        top_k = st.number_input(
            "Top Passages",
            min_value=1,
            max_value=10,
            value=5,
            step=1,
            key="retrieval_top_k",
            disabled=not is_ready,
        )

    # Check API key status
    api_key = os.environ.get("VOYAGE_API_KEY")
    if not api_key:
        st.warning(
            "⚠️ **Voyage API Key Missing**: Semantic retrieval requires `VOYAGE_API_KEY`. "
            "Please add `VOYAGE_API_KEY=your_key` to `.env` or sidebar credentials."
        )

    if not is_ready:
        st.info("ℹ️ **Search Disabled**: Document indexing is in progress or has not completed. Search will be enabled once indexing completes.")
        find_clicked = st.button("🔍 Find Evidence", type="primary", use_container_width=True, disabled=True)
        if st.session_state.get("indexing_failed", False):
            if st.button("🔄 Retry Indexing", type="secondary", key="retry_indexing_tab_btn"):
                st.session_state.indexing_failed = False
                st.session_state.indexing_error = None
                st.rerun()
        return
    else:
        find_clicked = st.button("🔍 Find Evidence", type="primary", use_container_width=True)

    # Initialize session state for retrieval caching
    if "last_retrieval" not in st.session_state:
        st.session_state.last_retrieval = None
    if "last_retrieval_doc" not in st.session_state:
        st.session_state.last_retrieval_doc = None
    if "last_query" not in st.session_state:
        st.session_state.last_query = ""

    if find_clicked:
        if not query or not query.strip():
            st.warning("Please enter a research question or query to search.")
            return

        if not api_key:
            st.error("Cannot proceed: `VOYAGE_API_KEY` is not configured.")
            return

        try:
            with st.spinner("Embedding query and ranking evidence with voyage-4-large..."):
                # Queries ONLY embed the query vector and compare against stored document vectors
                results = service.find_evidence(query=query, doc=doc, top_k=int(top_k), require_ready=True)
                st.session_state.last_retrieval = results
                st.session_state.last_retrieval_doc = doc.metadata.filename
                st.session_state.last_query = query.strip()
        except Exception as exc:
            st.error(f"❌ **Retrieval Failed**: {exc}")
            return

    # Display results if available for current document
    if (
        st.session_state.last_retrieval is not None
        and st.session_state.last_retrieval_doc == doc.metadata.filename
    ):
        results = st.session_state.last_retrieval
        last_q = st.session_state.get("last_query", "")

        st.markdown(f"#### Ranked Evidence for: *\"{last_q}\"*")
        if not results:
            st.info("No relevant evidence passages found for this query.")
            return

        st.success(f"Found {len(results)} ranked evidence passage(s)")

        for rank, passage in enumerate(results, start=1):
            page_text = f"Page {passage.page_no}" if passage.page_no else "Page ?"
            sec_text = passage.section_heading or "Document Body"

            raw_sim = (
                passage.raw_similarity
                if passage.raw_similarity is not None
                else passage.similarity_score
            )
            has_adjustment = abs(passage.similarity_score - raw_sim) > 1e-4

            if has_adjustment:
                score_badge_text = (
                    f"#{rank} • Score: {passage.similarity_score:.4f} (Cosine: {raw_sim:.4f})"
                )
            else:
                score_badge_text = f"#{rank} • Cosine Score: {passage.similarity_score:.4f}"

            badges = [
                f'<span class="elem-tag tag-score">{score_badge_text}</span>',
                f'<span class="elem-tag tag-page">📄 {page_text}</span>',
                f'<span class="elem-tag tag-section">📌 {sec_text}</span>',
            ]
            if passage.section_type and passage.section_type != "other":
                badges.append(
                    f'<span class="elem-tag" style="background: rgba(99, 102, 241, 0.15); color: #818cf8; font-weight: 600;">🏷️ {passage.section_type.upper()}</span>'
                )
            badges.append(f'<span class="elem-tag tag-source">📁 {passage.source_identifier}</span>')

            badges_html = "".join(badges)

            # Preserve exact original text for evidence display
            st.markdown(
                f"""
                <div class="evidence-card">
                    <div>{badges_html}</div>
                    <div class="evidence-text">{passage.text}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            with st.expander(f"Provenance & Metadata for Passage #{rank} ({passage.chunk_id})"):
                st.json({
                    "chunk_id": passage.chunk_id,
                    "ranking_score": round(passage.similarity_score, 4),
                    "raw_cosine_similarity": round(raw_sim, 4),
                    "score_adjustment": round(passage.similarity_score - raw_sim, 4),
                    "section_type": passage.section_type or "other",
                    "detected_query_intent": passage.query_intent or "general",
                    "page_number": passage.page_no,
                    "pages_spanned": passage.page_numbers,
                    "section_heading": passage.section_heading,
                    "source_identifier": passage.source_identifier,
                    "character_count": len(passage.text),
                    "metadata": passage.metadata,
                })


