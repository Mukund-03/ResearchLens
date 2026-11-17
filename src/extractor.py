"""Extraction utilities to transform Docling conversion results into domain models.

Preserves reading order, structural hierarchy, page provenance, and element-specific
representations (e.g., DataFrames for tables).
"""

from __future__ import annotations

import logging
from typing import Any, Optional
import pandas as pd
from PIL import Image

from docling.datamodel.document import ConversionResult
from docling_core.types.doc import (
    DoclingDocument,
    TableItem,
    PictureItem,
    SectionHeaderItem,
    TextItem,
)
from src.models import (
    BoundingBox,
    DocumentElement,
    DocumentMetadata,
    ElementType,
    PageInfo,
    ParsedDocument,
    ProvenanceInfo,
)

logger = logging.getLogger(__name__)


def _extract_bounding_box(raw_bbox: Any) -> Optional[BoundingBox]:
    """Extract normalized BoundingBox from Docling BoundingBox model."""
    if raw_bbox is None:
        return None
    try:
        coord_origin = str(getattr(raw_bbox, "coord_origin", "BOTTOMLEFT"))
        return BoundingBox(
            left=float(getattr(raw_bbox, "l", 0.0)),
            top=float(getattr(raw_bbox, "t", 0.0)),
            right=float(getattr(raw_bbox, "r", 0.0)),
            bottom=float(getattr(raw_bbox, "b", 0.0)),
            coord_origin=coord_origin,
        )
    except Exception as exc:
        logger.debug('Bounding box extraction failed error_type=%s', type(exc).__name__)
        return None


def _extract_provenance(item: Any) -> list[ProvenanceInfo]:
    """Extract list of provenance locations (page, bbox, charspan) for an item."""
    provenances: list[ProvenanceInfo] = []
    raw_prov_list = getattr(item, "prov", None) or []
    for prov in raw_prov_list:
        try:
            raw_page = getattr(prov, 'page_no', None)
            # Preserve invalid/unknown locations as invalid; never truncate a
            # fractional page or coerce a boolean/string into a citation page.
            page_no = raw_page if type(raw_page) is int else 0
            bbox = _extract_bounding_box(getattr(prov, "bbox", None))
            charspan = getattr(prov, "charspan", None)
            charspan_tuple = (
                (int(charspan[0]), int(charspan[1]))
                if charspan and len(charspan) == 2
                else None
            )
            provenances.append(
                ProvenanceInfo(page_no=page_no, bbox=bbox, charspan=charspan_tuple)
            )
        except Exception as exc:
            logger.debug('Provenance extraction failed error_type=%s', type(exc).__name__)
    return provenances


def normalize_page1_frontmatter_reading_order(doc: DoclingDocument) -> bool:
    """Normalize reading order of Page 1 front-matter elements (e.g., multi-column authors).

    When layout analysis encounters multi-column authors above a two-column body on Page 1,
    the column-based reading order algorithm often traverses Column 1 down into the body/abstract
    before reading Column 2's author block, mistakenly inserting the second author into the body.

    This function detects any elements on Page 1 that physically sit strictly above the start
    of the document body (Abstract or Introduction) but were ordered after it, and moves them
    into their rightful position in the header/author section before the body begins.

    Returns:
        True if reordering was applied, False otherwise.
    """
    if not hasattr(doc, "body") or not hasattr(doc.body, "children") or len(doc.body.children) <= 2:
        return False

    page1_indices: list[tuple[int, Any, Any]] = []
    for idx, ch in enumerate(doc.body.children):
        try:
            item = ch.resolve(doc) if hasattr(ch, "resolve") else ch
            prov = getattr(item, "prov", None) or []
            if prov and getattr(prov[0], "page_no", None) == 1:
                page1_indices.append((idx, ch, item))
        except Exception:
            continue

    if len(page1_indices) <= 2:
        return False

    # Find the body start element on Page 1 (Abstract or Section 1 / Introduction)
    body_start_pos: Optional[int] = None
    body_start_top: Optional[float] = None

    for pos in range(1, len(page1_indices)):
        orig_idx, ch, item = page1_indices[pos]
        text = str(getattr(item, "text", "")).strip().lower()
        raw_label = str(getattr(item, "label", "")).lower()
        prov = getattr(item, "prov", None) or []
        bbox = prov[0].bbox if prov else None

        is_abstract = text.startswith("abstract")
        is_intro_header = "section_header" in raw_label and any(
            intro in text for intro in ["introduction", "1.", "i.", "background"]
        )

        if (is_abstract or is_intro_header) and bbox is not None:
            body_start_pos = pos
            # Docling uses BOTTOMLEFT coord_origin for provenance bboxes; t is top, b is bottom
            body_start_top = float(bbox.t)
            break

    if body_start_pos is None or body_start_top is None:
        return False

    # Identify any elements after body_start_pos on Page 1 that physically sit above body_start_top
    misplaced: list[tuple[int, int, Any]] = []
    for pos in range(body_start_pos + 1, len(page1_indices)):
        orig_idx, ch, item = page1_indices[pos]
        prov = getattr(item, "prov", None) or []
        bbox = prov[0].bbox if prov else None
        if bbox is not None:
            # If bottom of element is >= body_start_top (with 2pt tolerance)
            if float(bbox.b) >= (body_start_top - 2.0):
                misplaced.append((pos, orig_idx, ch))

    if not misplaced:
        return False

    misplaced_orig_indices = set(orig_idx for _, orig_idx, _ in misplaced)
    misplaced_children = [ch for _, _, ch in misplaced]
    body_start_orig_idx = page1_indices[body_start_pos][0]

    prefix = []
    suffix = []
    for idx, ch in enumerate(doc.body.children):
        if idx in misplaced_orig_indices:
            continue
        if idx < body_start_orig_idx:
            prefix.append(ch)
        else:
            suffix.append(ch)

    doc.body.children = prefix + misplaced_children + suffix
    return True


def build_parsed_document(
    conversion_result: ConversionResult,
    filename: str,
    file_size_bytes: int,
    duration_seconds: float,
    ocr_enabled: bool,
) -> ParsedDocument:
    """Transform Docling ConversionResult into a structured ParsedDocument.

    Iterates through items in the document's canonical reading order as produced
    by Docling's layout engine, with front-matter normalization applied to preserve
    author reading order on Page 1.
    """
    doc: DoclingDocument = conversion_result.document

    # Normalize front-matter reading order if multi-column authors were split by column traversal
    normalize_page1_frontmatter_reading_order(doc)

    # 1. Page Info Map
    pages_map: dict[int, PageInfo] = {}
    if hasattr(doc, "pages") and isinstance(doc.pages, dict):
        for page_no, page_obj in doc.pages.items():
            if type(page_no) is not int or page_no <= 0:
                raise ValueError('Extraction page map contains an invalid source page.')
            width = float(getattr(page_obj.size, "width", 0.0)) if page_obj.size else 0.0
            height = float(getattr(page_obj.size, "height", 0.0)) if page_obj.size else 0.0
            pages_map[int(page_no)] = PageInfo(
                page_no=int(page_no),
                width=width,
                height=height,
                element_count=0,
            )

    # 2. Iterate items in reading order
    elements: list[DocumentElement] = []
    extraction_errors = [str(e) for e in conversion_result.errors]
    detected_title: Optional[str] = None
    item_counter = 0

    for item, level in doc.iterate_items(with_groups=False):
        item_counter += 1
        elem_id = f"elem_{item_counter:04d}"
        raw_label = str(getattr(item, "label", "text")).lower()
        elem_type = ElementType.from_docling_label(raw_label)

        prov_list = _extract_provenance(item)
        page_no = prov_list[0].page_no if prov_list else None

        # Track page element count
        for p in {prov.page_no for prov in prov_list}:
            if p in pages_map:
                pages_map[p].element_count += 1

        element_text = ""
        table_df: Optional[pd.DataFrame] = None
        table_md: Optional[str] = None
        caption_str: Optional[str] = None
        img: Optional[Image.Image] = None
        item_level = level

        # Process by item type
        if isinstance(item, TableItem):
            elem_type = ElementType.TABLE
            try:
                caption_str = item.caption_text(doc) if hasattr(item, "caption_text") else None
            except Exception:
                caption_str = None

            try:
                table_df = item.export_to_dataframe(doc)
            except Exception as exc:
                logger.warning('Table DataFrame export failed error_type=%s', type(exc).__name__)
                extraction_errors.append(f"{elem_id}: table DataFrame export failed: {exc}")

            try:
                table_md = item.export_to_markdown(doc)
            except Exception as exc:
                logger.warning('Table Markdown export failed error_type=%s', type(exc).__name__)
                extraction_errors.append(f"{elem_id}: table Markdown export failed: {exc}")

            if table_md is None and (table_df is None or table_df.empty):
                extraction_errors.append(f"{elem_id}: table content could not be extracted")

            try:
                img = item.get_image(doc)
            except Exception:
                img = None

            element_text = table_md or (caption_str or "Table")

        elif isinstance(item, PictureItem):
            elem_type = ElementType.PICTURE
            try:
                caption_str = item.caption_text(doc) if hasattr(item, "caption_text") else None
            except Exception:
                caption_str = None

            try:
                img = item.get_image(doc)
            except Exception:
                img = None

            element_text = caption_str or "Figure"

        elif isinstance(item, SectionHeaderItem):
            elem_type = ElementType.SECTION_HEADER
            element_text = getattr(item, "text", "").strip()
            item_level = getattr(item, "level", level)
            if not detected_title and raw_label == "title":
                detected_title = element_text

        elif isinstance(item, TextItem):
            element_text = getattr(item, "text", "").strip()
            if not detected_title and raw_label == "title":
                detected_title = element_text

        else:
            # Generic fallback for any other NodeItem
            element_text = getattr(item, "text", "").strip()

        # If title hasn't been set yet and element is TITLE or first section header
        if not detected_title and elem_type == ElementType.TITLE and element_text:
            detected_title = element_text

        doc_elem = DocumentElement(
            id=elem_id,
            element_type=elem_type,
            raw_label=raw_label,
            text=element_text,
            page_no=page_no,
            level=item_level,
            provenance=prov_list,
            table_data=table_df,
            table_markdown=table_md,
            caption=caption_str,
            image=img,
            metadata={"docling_type": type(item).__name__},
        )
        elements.append(doc_elem)

    # 3. Export Markdown representation
    try:
        full_md = doc.export_to_markdown()
    except Exception as exc:
        logger.warning('Full Markdown export failed error_type=%s', type(exc).__name__)
        extraction_errors.append(f"Full Markdown export failed; structured elements retained: {exc}")
        full_md = "\n\n".join(e.text for e in elements if e.text)

    # Determine num pages
    num_pages = len(pages_map)
    if hasattr(doc, "num_pages") and callable(doc.num_pages):
        try:
            num_pages = doc.num_pages()
        except Exception:
            pass

    metadata = DocumentMetadata(
        filename=filename,
        file_size_bytes=file_size_bytes,
        num_pages=num_pages,
        title=detected_title or filename,
        parse_duration_seconds=duration_seconds,
        ocr_enabled=ocr_enabled,
        status=("partial_success" if conversion_result.errors else
                getattr(conversion_result.status, "value", str(conversion_result.status))),
        errors=extraction_errors,
    )

    return ParsedDocument(
        metadata=metadata,
        elements=elements,
        pages=pages_map,
        full_markdown=full_md,
    )
