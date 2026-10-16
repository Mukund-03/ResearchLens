"""Streamlit UI components for rendering structured research papers.

Provides clean, modular presentation components that consume domain models.
"""

from __future__ import annotations

import json
from typing import Optional
import streamlit as st
import pandas as pd

from src.models import DocumentElement, DocumentMetadata, ElementType, ParsedDocument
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
