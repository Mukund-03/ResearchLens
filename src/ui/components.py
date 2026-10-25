"""Streamlit UI components for rendering structured research papers.

Provides clean, modular presentation components that consume domain models.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Optional
import streamlit as st
import pandas as pd

from src.models import (
    DocumentElement,
    DocumentMetadata,
    ElementType,
    GeneratedAnswer,
    GroundedCitation,
    ParsedDocument,
    RetrievedPassage,
)
from src.embeddings import VoyageEmbeddingService
from src.evaluation import (
    DraftEvaluationCase,
    EvaluationStore,
    generate_draft_evaluation_dataset,
)
from src.generation import (
    DEFAULT_GROQ_MODEL,
    FALLBACK_GROQ_MODEL,
    GenerationService,
    GroqAPIKeyMissingError,
)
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
            "Please configure `VOYAGE_API_KEY` in your local `.env` file or environment variables."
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

        # Evaluation Set addition check & button
        eval_store = EvaluationStore()
        doc_id = doc.metadata.filename or "document.pdf"
        chunk_ids = [p.chunk_id for p in results]
        run_sig = eval_store.compute_signature(doc_id, last_q, chunk_ids)
        is_already_saved = eval_store.has_run_signature(run_sig)

        col_msg, col_eval_btn = st.columns([3, 2])
        with col_msg:
            st.success(f"Found {len(results)} ranked evidence passage(s)")
        with col_eval_btn:
            if is_already_saved:
                st.info("✅ **Added to Evaluation Set** (View in 🧪 Evaluation tab)")
            else:
                if st.button("➕ Add to Evaluation Set", type="secondary", key=f"btn_add_eval_{run_sig}", use_container_width=True):
                    eval_store.add_run(
                        document_id=doc_id,
                        document_filename=doc.metadata.filename or "document.pdf",
                        query_text=last_q,
                        passages=results,
                        query_intent=results[0].query_intent if results else None,
                    )
                    st.toast("Results added to Evaluation Set!", icon="✅")
                    st.rerun()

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


def render_rag_qa_tab(
    doc: ParsedDocument,
    retrieval_service: Optional[SemanticRetrievalService] = None,
    generation_service: Optional[GenerationService] = None,
) -> None:
    """Render the grounded Question & Answering (RAG) interface powered by Groq and Voyage AI."""
    st.markdown("### Research Paper Q&A")
    st.caption(
        "Ask research questions about the uploaded paper. Answers are synthesized strictly from "
        "retrieved evidence passages and cited with verified document provenance."
    )

    r_service = retrieval_service or SemanticRetrievalService(embedding_service=VoyageEmbeddingService())
    is_ready = r_service.is_document_ready(doc)

    groq_key = os.environ.get("GROQ_API_KEY", "").strip()

    if not groq_key:
        st.warning(
            "Groq API key not found in environment (`GROQ_API_KEY`). "
            "Please configure `GROQ_API_KEY` in your local `.env` file to enable question answering."
        )

    if not is_ready:
        st.info(
            "Document indexing is in progress or incomplete. "
            "Question answering will be enabled once indexing completes."
        )

    # Question input
    question = st.text_input(
        "Research Question:",
        placeholder="e.g., What algorithms are proposed and how were they evaluated?",
        key="rag_query_input",
        disabled=not is_ready,
    )

    # Control bar: Model, Top-K, and Submit
    col_model, col_k, col_btn = st.columns([3, 2, 2])
    with col_model:
        selected_model = st.selectbox(
            "Model",
            options=[DEFAULT_GROQ_MODEL, FALLBACK_GROQ_MODEL],
            index=0,
            key="rag_model_select",
            help="Groq LLM model used for grounded answer generation.",
        )
    with col_k:
        top_k = st.number_input(
            "Evidence Chunks",
            min_value=1,
            max_value=10,
            value=5,
            step=1,
            key="rag_top_k_input",
            disabled=not is_ready,
        )
    with col_btn:
        st.markdown("<div style='height: 1.7rem;'></div>", unsafe_allow_html=True)
        ask_clicked = st.button(
            "Ask Question",
            type="primary",
            use_container_width=True,
            disabled=not is_ready or not groq_key,
            key="rag_submit_btn",
        )

    # Session state management
    if "last_rag_answer" not in st.session_state:
        st.session_state.last_rag_answer = None
    if "last_rag_doc" not in st.session_state:
        st.session_state.last_rag_doc = None
    if "last_rag_q" not in st.session_state:
        st.session_state.last_rag_q = ""

    if ask_clicked:
        if not question or not question.strip():
            st.warning("Please enter a question to ask.")
            return

        g_service = generation_service or GenerationService(
            api_key=groq_key,
            model=selected_model,
        )

        try:
            with st.spinner("Retrieving evidence passages and synthesizing grounded answer..."):
                answer = g_service.ask_document(
                    question=question.strip(),
                    doc=doc,
                    retrieval_service=r_service,
                    top_k=int(top_k),
                )
                st.session_state.last_rag_answer = answer
                st.session_state.last_rag_doc = doc.metadata.filename
                st.session_state.last_rag_q = question.strip()
        except Exception as exc:
            st.error(f"Answer Generation Failed: {exc}")
            return

    # Render previous or newly generated answer
    if (
        st.session_state.last_rag_answer is not None
        and st.session_state.last_rag_doc == doc.metadata.filename
    ):
        answer: GeneratedAnswer = st.session_state.last_rag_answer
        last_q = st.session_state.get("last_rag_q", "")

        st.markdown("---")
        st.markdown(f"#### Answer for: *\"{last_q}\"*")

        if answer.is_insufficient_evidence:
            st.warning(
                "Insufficient Evidence in Document: The retrieved passages do not contain "
                "sufficient information to answer this question. The model refused to extrapolate without direct evidence."
            )

        # Meta tags bar
        model_badge = f'<span class="elem-tag tag-meta-model">Model: {answer.model}</span>'
        evidence_badge = f'<span class="elem-tag tag-section">{len(answer.retrieved_passages)} Passages Retrieved</span>'
        citations_badge = f'<span class="elem-tag tag-citation">{len(answer.citations)} Verified Citations</span>'

        # Formatted Answer Box (plain text, clean typography)
        st.markdown(
            f"""
            <div class="rag-answer-box">
                <div style="margin-bottom: 0.75rem;">{model_badge}{evidence_badge}{citations_badge}</div>
                <div class="rag-answer-text">{answer.answer_text}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Citations Section
        if answer.citations:
            st.markdown("##### Grounded Evidence Citations")
            for citation in answer.citations:
                p = citation.passage
                pages_str = ", ".join(str(pg) for pg in citation.page_numbers) if citation.page_numbers else str(citation.passage.page_no or "Unknown")
                sec_str = citation.section_heading or "Document Body"
                sim_str = f"{citation.relevance_score:.4f}"

                st.markdown(
                    f"""
                    <div class="citation-card">
                        <div class="citation-card-header">
                            <div>
                                <span class="elem-tag tag-citation">Citation [{citation.citation_id}]</span>
                                <span class="elem-tag tag-page">Page {pages_str}</span>
                                <span class="elem-tag tag-section">{sec_str}</span>
                            </div>
                            <span class="elem-tag tag-score">Cosine: {sim_str}</span>
                        </div>
                        <div class="citation-card-text">{p.text}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

        # Citation anomaly alert if any unmapped citations occurred
        if answer.invalid_citations:
            st.warning(
                f"Citation Anomaly Detected: The generated text referenced {', '.join(answer.invalid_citations)}, "
                "which did not correspond to any retrieved evidence passage. These markers were rejected from verified citations."
            )

        # Collapsible inspection of all retrieved passages
        with st.expander(f"Inspect All {len(answer.retrieved_passages)} Retrieved Evidence Chunks"):
            for idx, p in enumerate(answer.retrieved_passages, start=1):
                p_pages = ", ".join(str(pg) for pg in p.page_numbers) if p.page_numbers else str(p.page_no or "?")
                st.markdown(
                    f"**Evidence [{idx}]** — Page {p_pages} | {p.section_heading or 'Document Body'} "
                    f"*(Similarity: {p.similarity_score:.4f})*"
                )
                st.text(p.text)
                st.divider()


def _on_relevance_label_changed(run_id: str, record_id: str, widget_key: str) -> None:
    """Callback fired immediately upon selectbox change, persisting label to local storage."""
    chosen = st.session_state.get(widget_key, "Unlabeled")
    new_val: Optional[int] = None
    if chosen.startswith("2"):
        new_val = 2
    elif chosen.startswith("1"):
        new_val = 1
    elif chosen.startswith("0"):
        new_val = 0

    eval_store = EvaluationStore()
    eval_store.update_record_label(run_id, record_id, new_val)


def render_evaluation_tab(current_doc: Optional[ParsedDocument] = None) -> None:
    """Render the retrieval evaluation interface.

    Allows researchers to view past evaluation runs, assign ground-truth relevance labels (0, 1, 2),
    inspect individual retrieved evidence passages, delete runs, and export/import CSVs.
    """
    st.markdown("### 🧪 Retrieval Quality Evaluation")
    st.caption(
        "Review retrieval query runs, assign ground-truth relevance labels (0 = Irrelevant, 1 = Supporting Context, 2 = Direct Answer), "
        "and automatically evaluate evidence retrieval."
    )

    eval_store = EvaluationStore()
    all_runs = eval_store.get_all_runs()

    # Calculate summary metrics
    total_runs = len(all_runs)
    total_records = sum(len(r.records) for r in all_runs)
    labeled_records = sum(
        sum(1 for rec in r.records if rec.relevance_label is not None)
        for r in all_runs
    )
    unlabeled_records = total_records - labeled_records

    fully_labeled_runs = sum(
        1 for r in all_runs if r.records and all(rec.relevance_label is not None for rec in r.records)
    )
    unlabeled_runs = total_runs - fully_labeled_runs

    relevant_2 = sum(
        sum(1 for rec in r.records if rec.relevance_label == 2)
        for r in all_runs
    )
    partially_1 = sum(
        sum(1 for rec in r.records if rec.relevance_label == 1)
        for r in all_runs
    )
    irrelevant_0 = sum(
        sum(1 for rec in r.records if rec.relevance_label == 0)
        for r in all_runs
    )

    # 1. Summary Metrics Cards
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.markdown(
            f"""
            <div class="metric-box">
                <div class="metric-number">{fully_labeled_runs} / {total_runs}</div>
                <div class="metric-label">Questions Fully Labeled</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with col2:
        st.markdown(
            f"""
            <div class="metric-box">
                <div class="metric-number">{labeled_records} / {total_records}</div>
                <div class="metric-label">Passages Labeled</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with col3:
        st.markdown(
            f"""
            <div class="metric-box">
                <div class="metric-number" style="color: {'#b91c1c' if unlabeled_records > 0 else '#047857'};">{unlabeled_records}</div>
                <div class="metric-label">Passages Remaining</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with col4:
        st.markdown(
            f"""
            <div class="metric-box">
                <div class="metric-number">{relevant_2} <span style="font-size:0.85rem; font-weight:400; color:#047857;">(Rel)</span> / {partially_1} <span style="font-size:0.85rem; font-weight:400; color:#d97706;">(Part)</span> / {irrelevant_0} <span style="font-size:0.85rem; font-weight:400; color:#b91c1c;">(Irr)</span></div>
                <div class="metric-label">Label Breakdown (2 / 1 / 0)</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown("<div style='height: 0.8rem;'></div>", unsafe_allow_html=True)

    # 2. Automated Draft Dataset Generator (Section 3)
    with st.expander("🤖 Draft Evaluation Dataset Generator (Automated & Grounded)", expanded=False):
        st.markdown(
            "Automatically generate draft test cases from already indexed paper chunks without calling "
            "external APIs or incurring cost. Each case is generated from genuine paper content and "
            "records the expected source chunk ID for Top-5 retrieval verification."
        )

        doc_for_gen = current_doc
        if doc_for_gen is None and st.session_state.get("current_doc") is not None:
            doc_for_gen = st.session_state.current_doc

        if doc_for_gen is None:
            st.info("ℹ️ Upload a research paper or load the demo paper to generate a draft evaluation dataset from its chunks.")
        else:
            retrieval_service = SemanticRetrievalService(embedding_service=VoyageEmbeddingService())
            doc_id = doc_for_gen.metadata.filename or "document.pdf"
            cache_key = retrieval_service.get_cache_key(doc_for_gen)
            cached_data = retrieval_service.vector_store.load(doc_id, cache_key)

            if cached_data is None:
                st.warning("⚠️ This document is not indexed yet. Please wait for indexing to finish or visit the **🎯 Find Evidence** tab.")
            else:
                chunks, vectors, _ = cached_data
                col_g1, col_g2 = st.columns([3, 2])
                with col_g1:
                    max_gen_count = st.slider("Maximum draft cases to generate:", min_value=3, max_value=20, value=6, key="slider_max_cases")
                with col_g2:
                    st.write("")
                    st.write("")
                    btn_generate = st.button("⚡ Generate & Index Draft Test Cases", type="primary", use_container_width=True)

                if btn_generate:
                    with st.spinner(f"Generating draft evaluation queries for '{doc_id}'..."):
                        draft_cases = generate_draft_evaluation_dataset(
                            chunks=chunks,
                            document_id=doc_id,
                            document_filename=doc_id,
                            max_cases=max_gen_count,
                        )

                    if not draft_cases:
                        st.warning("Could not generate draft queries from the current document chunks.")
                    else:
                        # 1. Filter out already-generated draft cases to allow safe resumption and avoid redundant work
                        all_saved_runs = eval_store.get_all_runs()
                        existing_queries = {
                            r.query_text.strip().lower()
                            for r in all_saved_runs
                            if r.document_id == doc_id
                        }

                        pending_cases = [
                            c for c in draft_cases
                            if c.query_text.strip().lower() not in existing_queries
                        ]
                        already_done_cases = [
                            c for c in draft_cases
                            if c.query_text.strip().lower() in existing_queries
                        ]

                        created_count = 0
                        skipped_count = len(already_done_cases)
                        top5_matches = 0

                        # Calculate matches for already completed cases if present
                        for done_case in already_done_cases:
                            for r in all_saved_runs:
                                if r.document_id == doc_id and r.query_text.strip().lower() == done_case.query_text.strip().lower():
                                    if any(rec.chunk_id == done_case.expected_chunk_id for rec in r.records):
                                        top5_matches += 1
                                    break

                        if not pending_cases:
                            st.info(f"ℹ️ All {len(draft_cases)} draft cases have already been generated and indexed.")
                        else:
                            # 2. Batch retrieve evidence passages using existing document vectors
                            # Batching embeds all pending queries in one single API request (conserving 3 RPM quota)
                            queries_to_embed = [c.query_text for c in pending_cases]
                            progress_bar = st.progress(0, text=f"Embedding and retrieving {len(pending_cases)} draft queries (batched)...")

                            try:
                                batch_results = retrieval_service.retriever.retrieve_batch(
                                    queries=queries_to_embed,
                                    chunks=chunks,
                                    vectors=vectors,
                                    top_k=5,
                                    source_identifier=doc_id,
                                )

                                for i, (case, passages) in enumerate(zip(pending_cases, batch_results)):
                                    progress_bar.progress(
                                        (i + 1) / len(pending_cases),
                                        text=f"Persisting evaluation case {i + 1}/{len(pending_cases)}: \"{case.query_text[:40]}...\""
                                    )
                                    if passages:
                                        _, is_new = eval_store.add_run(
                                            document_id=case.document_id,
                                            document_filename=case.document_filename,
                                            query_text=case.query_text,
                                            passages=passages,
                                            query_intent=case.query_intent,
                                            origin="synthetic_draft",
                                            expected_chunk_id=case.expected_chunk_id,
                                        )
                                        if is_new:
                                            created_count += 1
                                        else:
                                            skipped_count += 1

                                        if any(p.chunk_id == case.expected_chunk_id for p in passages):
                                            top5_matches += 1

                            except Exception as exc:
                                logger.error("Draft evaluation generation failed partway: %s", exc)
                                st.error(
                                    f"⚠️ Generation stopped due to an error: {exc}. "
                                    f"Any cases completed prior to this error ({created_count} new) have been safely preserved. "
                                    "You can click 'Generate & Index Draft Test Cases' again to safely resume."
                                )
                            finally:
                                progress_bar.empty()

                        total_cases_evaluated = len(draft_cases)
                        match_pct = (top5_matches / total_cases_evaluated) * 100 if total_cases_evaluated else 0
                        st.success(
                            f"✅ Processed draft evaluation cases: **{created_count}** newly created, **{skipped_count}** existing/skipped. "
                            f"Top-5 Recall on expected seed chunks: **{top5_matches}/{total_cases_evaluated} ({match_pct:.0f}%)**."
                        )
                        st.rerun()

        # Option to clear synthetic draft runs
        draft_count = sum(1 for r in all_runs if r.origin == "synthetic_draft")
        if draft_count > 0:
            st.markdown("---")
            col_d1, col_d2 = st.columns([3, 2])
            with col_d1:
                st.caption(f"Currently managing **{draft_count}** draft evaluation runs.")
            with col_d2:
                if st.button("🗑️ Remove Only Draft Runs", type="secondary", use_container_width=True):
                    removed = eval_store.remove_draft_runs()
                    st.toast(f"Removed {removed} draft evaluation run(s).", icon="🗑️")
                    st.rerun()

    # 3. Action Bar: Export CSV, Import CSV, Clear All
    col_exp, col_imp, col_clear = st.columns([2, 2, 1])
    with col_exp:
        if total_records > 0:
            csv_data = eval_store.export_to_csv()
            timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
            st.download_button(
                label="📥 Export Evaluation CSV",
                data=csv_data,
                file_name=f"researchlens_evaluation_{timestamp_str}.csv",
                mime="text/csv",
                use_container_width=True,
            )
        else:
            st.button("📥 Export Evaluation CSV", disabled=True, use_container_width=True)

    with col_imp:
        show_import = st.checkbox("📤 Import / Sync CSV Labels", value=False)

    with col_clear:
        if total_runs > 0:
            confirm_clear = st.checkbox("Confirm clear", key="chk_clear_evals")
            if confirm_clear:
                if st.button("🗑️ Clear All", type="secondary", use_container_width=True):
                    eval_store.clear_all()
                    st.toast("Cleared all evaluation runs.", icon="🗑️")
                    st.rerun()

    if show_import:
        st.info(
            "Upload an edited evaluation CSV to sync updated `relevance_label` values. "
            "Passage texts, metadata, and origin information will be safely preserved."
        )
        uploaded_csv = st.file_uploader(
            "Choose CSV file",
            type=["csv"],
            key="eval_csv_uploader",
            label_visibility="collapsed",
        )
        if uploaded_csv is not None:
            csv_content = uploaded_csv.getvalue().decode("utf-8", errors="replace")
            up_count, new_count = eval_store.import_from_csv(csv_content)
            st.success(f"✅ CSV synced successfully: {up_count} labels updated, {new_count} records imported.")
            if st.button("🔄 Refresh View"):
                st.rerun()

    st.markdown("---")

    # 4. Runs History & Labeling Interface
    if total_runs == 0:
        st.info(
            "ℹ️ **No evaluation runs saved yet.**\n\n"
            "To build an evaluation set:\n"
            "1. Use the **🤖 Draft Evaluation Dataset Generator** above to auto-create test cases from indexed chunks.\n"
            "2. Or submit research questions in **🎯 Find Evidence** and click **➕ Add to Evaluation Set**."
        )
        return

    # Filter controls
    col_f1, col_f2, col_f3 = st.columns([2, 2, 2])
    with col_f1:
        doc_filter_options = ["All Documents"] + sorted(list(set(r.document_filename for r in all_runs)))
        selected_doc = st.selectbox("Filter by Document:", options=doc_filter_options, key="eval_filter_doc")
    with col_f2:
        status_filter_options = ["All Questions", "Questions with Unlabeled Passages", "Fully Labeled Questions"]
        selected_status = st.selectbox("Filter by Status:", options=status_filter_options, key="eval_filter_status")
    with col_f3:
        origin_filter_options = ["All Origins", "Manual Only", "Draft (Auto-Generated) Only"]
        selected_origin = st.selectbox("Filter by Origin:", options=origin_filter_options, key="eval_filter_origin")

    # Filter runs
    filtered_runs = all_runs
    if selected_doc != "All Documents":
        filtered_runs = [r for r in filtered_runs if r.document_filename == selected_doc]

    if selected_status == "Questions with Unlabeled Passages":
        filtered_runs = [r for r in filtered_runs if any(rec.relevance_label is None for rec in r.records)]
    elif selected_status == "Fully Labeled Questions":
        filtered_runs = [r for r in filtered_runs if all(rec.relevance_label is not None for rec in r.records)]

    if selected_origin == "Manual Only":
        filtered_runs = [r for r in filtered_runs if r.origin != "synthetic_draft"]
    elif selected_origin == "Draft (Auto-Generated) Only":
        filtered_runs = [r for r in filtered_runs if r.origin == "synthetic_draft"]

    if not filtered_runs:
        st.info("No evaluation runs match the selected filters.")
        return

    # Build options for question selector
    run_options_map: dict[str, EvaluationRun] = {}
    display_options: list[str] = []

    for idx, r in enumerate(filtered_runs, start=1):
        r_labeled = sum(1 for rec in r.records if rec.relevance_label is not None)
        r_total = len(r.records)
        status_symbol = "✅" if r_labeled == r_total else "⏳"
        origin_tag = "[Draft]" if r.origin == "synthetic_draft" else "[Manual]"
        label_text = f"#{idx} {status_symbol} {origin_tag} {r.query_text} ({r.document_filename})"
        display_options.append(label_text)
        run_options_map[label_text] = r

    # Keep selected question in session state
    if "eval_selected_run_id" not in st.session_state:
        st.session_state.eval_selected_run_id = filtered_runs[0].run_id

    # Determine default index
    default_index = 0
    for i, opt in enumerate(display_options):
        if run_options_map[opt].run_id == st.session_state.eval_selected_run_id:
            default_index = i
            break

    st.markdown("#### Select Question to Review & Label")
    chosen_label = st.selectbox(
        "Active Evaluation Question:",
        options=display_options,
        index=default_index,
        key="eval_active_question_selector",
        label_visibility="collapsed",
    )

    selected_run = run_options_map[chosen_label]
    st.session_state.eval_selected_run_id = selected_run.run_id

    # Run Header Details
    col_run_info, col_run_del = st.columns([5, 1])
    with col_run_info:
        run_labeled_count = sum(1 for rec in selected_run.records if rec.relevance_label is not None)
        run_total_count = len(selected_run.records)
        origin_badge = '<span class="elem-tag" style="background: rgba(245, 158, 11, 0.15); color: #d97706; font-weight: 600;">🤖 DRAFT / AUTO-GENERATED</span>' if selected_run.origin == "synthetic_draft" else '<span class="elem-tag" style="background: rgba(16, 185, 129, 0.15); color: #059669; font-weight: 600;">👤 MANUAL QUERY</span>'

        st.markdown(
            f"""
            <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 0.8rem 1rem; margin-top: 0.5rem; margin-bottom: 0.8rem;">
                <div style="font-size: 1.15rem; font-weight: 600; color: #1e293b; margin-bottom: 0.3rem;">
                    "{selected_run.query_text}"
                </div>
                <div>
                    {origin_badge}
                    <span class="elem-tag tag-page">📄 {selected_run.document_filename}</span>
                    <span class="elem-tag tag-section">🎯 Intent: {selected_run.query_intent or 'General'}</span>
                    <span class="elem-tag" style="background: rgba(99, 102, 241, 0.1); color: #4f46e5; font-weight: 600;">
                        {'✅ Fully Labeled' if run_labeled_count == run_total_count else f'⏳ {run_labeled_count}/{run_total_count} Passages Labeled'}
                    </span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if selected_run.origin == "synthetic_draft" and selected_run.expected_chunk_id:
            expected_found = any(rec.chunk_id == selected_run.expected_chunk_id for rec in selected_run.records)
            expected_rank = next((rec.rank for rec in selected_run.records if rec.chunk_id == selected_run.expected_chunk_id), None)
            if expected_found:
                st.info(f"🎯 **Expected Seed Evidence Chunk**: `{selected_run.expected_chunk_id}` retrieved at **Rank #{expected_rank}**.")
            else:
                st.warning(f"⚠️ **Expected Seed Evidence Chunk**: `{selected_run.expected_chunk_id}` was **not retrieved in Top-5**.")

    with col_run_del:
        st.write("")
        st.write("")
        if st.button("🗑️ Remove", key=f"del_selected_run_{selected_run.run_id}", type="secondary", use_container_width=True):
            eval_store.remove_run(selected_run.run_id)
            st.session_state.eval_selected_run_id = None
            st.toast(f"Removed run {selected_run.run_id}", icon="🗑️")
            st.rerun()

    # Stable 5 Retrieved Chunks Layout
    st.markdown("##### Retrieved Evidence Passages (Top 5)")

    for rec in selected_run.records:
        # Badges
        if rec.relevance_label == 2:
            label_badge = '<span class="elem-tag tag-relevant">★ 2: DIRECTLY RELEVANT</span>'
        elif rec.relevance_label == 1:
            label_badge = '<span class="elem-tag tag-partially-relevant">▲ 1: SUPPORTING CONTEXT</span>'
        elif rec.relevance_label == 0:
            label_badge = '<span class="elem-tag tag-irrelevant">✕ 0: IRRELEVANT</span>'
        else:
            label_badge = '<span class="elem-tag tag-unlabeled">○ UNLABELED</span>'

        score_info = f"Score: {rec.ranking_score:.4f}"
        if rec.raw_similarity is not None and abs(rec.ranking_score - rec.raw_similarity) > 1e-4:
            score_info += f" (Cosine: {rec.raw_similarity:.4f})"

        sec_badge = f'<span class="elem-tag tag-section">📌 {rec.section_heading or "Body"}</span>'
        if rec.section_type and rec.section_type != "other":
            sec_badge += f'<span class="elem-tag" style="background: rgba(99, 102, 241, 0.15); color: #818cf8; font-weight: 600;">🏷️ {rec.section_type.upper()}</span>'

        expected_badge = ""
        if selected_run.expected_chunk_id and rec.chunk_id == selected_run.expected_chunk_id:
            expected_badge = '<span class="elem-tag" style="background: rgba(16, 185, 129, 0.2); color: #047857; font-weight: 700;">🎯 EXPECTED SEED EVIDENCE</span>'

        badges_html = (
            f'<span class="elem-tag tag-score">#{rec.rank} • {score_info}</span>'
            f'<span class="elem-tag tag-page">📄 Page {rec.page_numbers or "?"}</span>'
            f'{sec_badge}'
            f'{expected_badge}'
            f'{label_badge}'
        )

        st.markdown(
            f"""
            <div class="evidence-card" style="margin-bottom: 0.6rem; padding: 0.8rem 1rem;">
                <div>{badges_html}</div>
                <div class="evidence-text" style="font-size: 0.92rem; margin-top: 0.4rem;">{rec.passage_text}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # In-app label selection with on_change callback for immediate local storage persistence
        col_sel, col_space = st.columns([3, 4])
        with col_sel:
            label_options = [
                "Unlabeled",
                "2 - Directly Relevant",
                "1 - Supporting Context",
                "0 - Irrelevant",
            ]
            current_idx = 0
            if rec.relevance_label == 2:
                current_idx = 1
            elif rec.relevance_label == 1:
                current_idx = 2
            elif rec.relevance_label == 0:
                current_idx = 3

            widget_key = f"label_select_{rec.record_id}"

            st.selectbox(
                f"Relevance for Rank #{rec.rank} (`{rec.chunk_id}`):",
                options=label_options,
                index=current_idx,
                key=widget_key,
                on_change=_on_relevance_label_changed,
                args=(selected_run.run_id, rec.record_id, widget_key),
            )

        st.markdown("<hr style='margin: 0.6rem 0; border: none; border-top: 1px dashed #e2e8f0;'/>", unsafe_allow_html=True)



