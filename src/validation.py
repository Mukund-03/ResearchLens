"""Deterministic acceptance checks at extraction and vector boundaries."""

from __future__ import annotations

import math
import unicodedata
from typing import Any

from src.models import ElementType, ParsedDocument, TextChunk


def validate_vectors(vectors: Any, count: int, dimension: int) -> None:
    """Reject malformed vectors without padding, truncation, or numeric coercion."""
    if type(dimension) is not int or dimension <= 0:
        raise ValueError("Embedding dimension must be a positive integer.")
    if not isinstance(vectors, list) or len(vectors) != count:
        raise ValueError(f"Expected {count} embedding vectors.")
    for index, vector in enumerate(vectors):
        if not isinstance(vector, list) or len(vector) != dimension:
            raise ValueError(f"Vector {index} must have dimension {dimension}.")
        if any(type(value) not in (int, float) or not math.isfinite(value) for value in vector):
            raise ValueError(f"Vector {index} contains non-finite or nonnumeric values.")


def has_usable_text(text: str) -> bool:
    """A letter, number, or mathematical symbol is usable; layout punctuation is not."""
    return isinstance(text, str) and any(
        unicodedata.category(c)[0] in "LN" or unicodedata.category(c) == "Sm"
        for c in text
    )


def validate_extraction(doc: ParsedDocument, expected_pages: int | None = None) -> None:
    """Require complete page records and usable RAG content, not text on every page."""
    if doc.metadata.status != "success":
        raise ValueError(f"PDF conversion did not succeed: {doc.metadata.status}.")
    count = expected_pages if expected_pages is not None else doc.metadata.num_pages
    if type(count) is not int or count <= 0 or doc.metadata.num_pages != count:
        raise ValueError("Extraction page count is missing or inconsistent.")
    if set(doc.pages) != set(range(1, count + 1)) or any(
        type(p) is not int or info.page_no != p for p, info in doc.pages.items()
    ):
        raise ValueError("Extraction has incomplete or invalid page coverage.")
    ids: set[str] = set()
    usable = False
    for element in doc.elements:
        if not element.id or element.id in ids:
            raise ValueError("Extraction contains missing or duplicate element identifiers.")
        ids.add(element.id)
        if not isinstance(element.text, str) or "\x00" in element.text:
            raise ValueError(f"Extraction contains malformed text at {element.id}.")
        pages = [p.page_no for p in element.provenance] or [element.page_no]
        if any(type(p) is not int or p not in doc.pages for p in pages) or element.page_no != pages[0]:
            raise ValueError(f"Extraction has invalid page provenance at {element.id}.")
        if element.element_type in (ElementType.PAGE_HEADER, ElementType.PAGE_FOOTER):
            continue
        if element.element_type == ElementType.PICTURE:
            text = element.caption or ""
        elif element.element_type == ElementType.TABLE:
            text = element.table_markdown or ""
            if not text and element.table_data is not None and not element.table_data.empty:
                text = element.table_data.to_string(index=False)
            if not has_usable_text(text):
                raise ValueError(f"Table content extraction is unusable at {element.id}.")
        else:
            text = element.text
        usable |= has_usable_text(text)
    if not usable:
        raise ValueError("PDF extraction has no usable research content for retrieval. Scanned pages may require OCR.")


def validate_chunks(chunks: list[TextChunk], document_id: str | None = None) -> None:
    """Check ordered chunk records and their basic provenance before persistence."""
    if not isinstance(chunks, list) or not chunks:
        raise ValueError("A vector index must contain at least one chunk.")
    seen: set[str] = set()
    expected_id = document_id or chunks[0].document_id
    for chunk in chunks:
        if not isinstance(chunk.chunk_id, str) or not chunk.chunk_id or chunk.chunk_id in seen:
            raise ValueError("Missing or duplicate chunk identifier.")
        seen.add(chunk.chunk_id)
        if not expected_id or chunk.document_id != expected_id or not has_usable_text(chunk.text) or "\x00" in chunk.text:
            raise ValueError("Chunk document identity or text is invalid.")
        if not isinstance(chunk.page_numbers, list):
            raise ValueError("Chunk page list is malformed.")
        pages = chunk.page_numbers or [chunk.page_no]
        if not isinstance(pages, list) or any(type(p) is not int or p <= 0 for p in pages):
            raise ValueError("Chunk page provenance is missing or invalid.")
        if len(pages) != len(set(pages)) or chunk.page_no != pages[0]:
            raise ValueError("Chunk page provenance is inconsistent.")
        if not isinstance(chunk.element_ids, list) or any(not isinstance(i, str) or not i for i in chunk.element_ids):
            raise ValueError("Invalid chunk element mapping.")
        if len(set(chunk.element_ids)) != len(chunk.element_ids) or not isinstance(chunk.metadata, dict):
            raise ValueError("Invalid chunk metadata or duplicate element mapping.")
        if chunk.section_heading is not None and not isinstance(chunk.section_heading, str):
            raise ValueError("Invalid chunk section metadata.")
        if chunk.token_count is not None and (type(chunk.token_count) is not int or chunk.token_count <= 0):
            raise ValueError("Invalid chunk token count.")
