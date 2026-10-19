"""Layout-aware text chunking for scientific research papers.

Transforms ParsedDocument domain models into semantic TextChunk objects while
preserving reading order, section hierarchies, exact original text, and page provenance.
"""

from __future__ import annotations

import logging
import re
from abc import ABC, abstractmethod
from typing import Optional

from src.models import (
    ChunkingConfig,
    DocumentElement,
    ElementType,
    ParsedDocument,
    TextChunk,
)

logger = logging.getLogger(__name__)


def estimate_token_count(text: str) -> int:
    """Estimate token count for a text string.

    Uses a robust ~3.8 characters per token heuristic for scientific text.
    """
    if not text:
        return 0
    return max(1, round(len(text) / 3.8))


def split_text_cleanly(text: str, max_chars: int) -> list[str]:
    """Split an oversized text string cleanly into pieces under max_chars without losing characters.

    Attempts splitting on double newlines, then single newlines, then sentence boundaries,
    then whitespace, and finally hard character boundaries as a last resort.
    """
    if len(text) <= max_chars:
        return [text]

    # 1. Try splitting on paragraph breaks (\n\n)
    if "\n\n" in text:
        parts = text.split("\n\n")
        recombined: list[str] = []
        buf: list[str] = []
        buf_len = 0
        for part in parts:
            part_len = len(part) + (2 if buf else 0)
            if buf_len + part_len > max_chars and buf:
                recombined.append("\n\n".join(buf))
                buf = [part]
                buf_len = len(part)
            else:
                buf.append(part)
                buf_len += part_len
        if buf:
            recombined.append("\n\n".join(buf))

        # Check if all parts are within max_chars
        all_ok = all(len(p) <= max_chars for p in recombined)
        if all_ok:
            return recombined
        # If any part still exceeds max_chars, recursively split those parts
        final_pieces: list[str] = []
        for piece in recombined:
            if len(piece) > max_chars:
                final_pieces.extend(split_text_cleanly(piece, max_chars))
            else:
                final_pieces.append(piece)
        return final_pieces

    # 2. Try splitting on single newlines (\n)
    if "\n" in text:
        lines = text.split("\n")
        recombined = []
        buf = []
        buf_len = 0
        for line in lines:
            line_len = len(line) + (1 if buf else 0)
            if buf_len + line_len > max_chars and buf:
                recombined.append("\n".join(buf))
                buf = [line]
                buf_len = len(line)
            else:
                buf.append(line)
                buf_len += line_len
        if buf:
            recombined.append("\n".join(buf))
        final_pieces = []
        for piece in recombined:
            if len(piece) > max_chars:
                final_pieces.extend(split_text_cleanly(piece, max_chars))
            else:
                final_pieces.append(piece)
        return final_pieces

    # 3. Try splitting on sentence boundaries
    sentence_splits = re.split(r"(?<=[.!?])\s+", text)
    if len(sentence_splits) > 1:
        recombined = []
        buf = []
        buf_len = 0
        for s in sentence_splits:
            s_len = len(s) + (1 if buf else 0)
            if buf_len + s_len > max_chars and buf:
                recombined.append(" ".join(buf))
                buf = [s]
                buf_len = len(s)
            else:
                buf.append(s)
                buf_len += s_len
        if buf:
            recombined.append(" ".join(buf))
        final_pieces = []
        for piece in recombined:
            if len(piece) > max_chars:
                final_pieces.extend(split_text_cleanly(piece, max_chars))
            else:
                final_pieces.append(piece)
        return final_pieces

    # 4. Fallback: split on whitespace words
    words = text.split(" ")
    if len(words) > 1:
        recombined = []
        buf = []
        buf_len = 0
        for w in words:
            w_len = len(w) + (1 if buf else 0)
            if buf_len + w_len > max_chars and buf:
                recombined.append(" ".join(buf))
                buf = [w]
                buf_len = len(w)
            else:
                buf.append(w)
                buf_len += w_len
        if buf:
            recombined.append(" ".join(buf))
        final_pieces = []
        for piece in recombined:
            if len(piece) > max_chars:
                # 5. Hard slice if a single unbroken token exceeds max_chars
                for i in range(0, len(piece), max_chars):
                    final_pieces.append(piece[i : i + max_chars])
            else:
                final_pieces.append(piece)
        return final_pieces

    # 5. Hard slice if no whitespace
    return [text[i : i + max_chars] for i in range(0, len(text), max_chars)]


class DocumentChunker(ABC):
    """Abstract interface for document chunking strategies."""

    @abstractmethod
    def chunk(
        self,
        doc: ParsedDocument,
        config: Optional[ChunkingConfig] = None,
    ) -> list[TextChunk]:
        """Convert a ParsedDocument into a list of TextChunks.

        Args:
            doc: Structured parsed document.
            config: Optional ChunkingConfig overrides.

        Returns:
            List of TextChunk domain models.
        """
        pass


class LayoutAwareChunker(DocumentChunker):
    """Layout-aware chunker that respects document structure, headings, and tables.

    - Reuses extracted document representation without re-parsing.
    - Retains page numbers, section headings, document ID, and stable chunk IDs.
    - Preserves exact original text for citation and evidence display.
    - Splits oversized elements cleanly without truncation.
    """

    def __init__(self, default_config: Optional[ChunkingConfig] = None) -> None:
        self.default_config = default_config or ChunkingConfig()

    def _extract_element_text(self, el: DocumentElement) -> Optional[str]:
        """Extract representative original text from an element, or None if non-textual."""
        # Skip page headers and footers to avoid noise in retrieval
        if el.element_type in (ElementType.PAGE_HEADER, ElementType.PAGE_FOOTER):
            return None

        # Titles and section headers define structural hierarchy (section_heading metadata)
        # rather than body evidence text
        if el.element_type in (ElementType.SECTION_HEADER, ElementType.TITLE):
            return None

        # Table elements: prefer markdown representation or caption + markdown
        if el.element_type == ElementType.TABLE:
            md = el.table_markdown or el.text
            if not md:
                return None
            if el.caption:
                return f"Table: {el.caption}\n\n{md}"
            return md

        # Pictures: include caption if present
        if el.element_type == ElementType.PICTURE:
            if el.caption:
                return f"Figure: {el.caption}"
            if el.text:
                return el.text
            return None

        # Textual elements, formulas, references, code, list items
        text = el.text.strip() if el.text else ""
        return text if text else None

    def chunk(
        self,
        doc: ParsedDocument,
        config: Optional[ChunkingConfig] = None,
    ) -> list[TextChunk]:
        """Chunk the document while preserving hierarchy and original text."""
        cfg = config or self.default_config
        max_chars = max(200, int(cfg.max_tokens * 3.8))
        min_chars = max(40, int(cfg.min_tokens * 3.8))

        doc_id = (doc.metadata.filename or "doc").replace(" ", "_")
        chunks: list[TextChunk] = []
        chunk_idx = 0

        current_section: Optional[str] = None
        # Accumulated elements for current chunk
        acc_texts: list[str] = []
        acc_pages: list[int] = []
        acc_element_ids: list[str] = []
        acc_chars = 0

        def finalize_chunk() -> None:
            nonlocal chunk_idx, acc_texts, acc_pages, acc_element_ids, acc_chars
            if not acc_texts:
                return

            joined_text = "\n\n".join(acc_texts).strip()
            if not joined_text:
                acc_texts = []
                acc_pages = []
                acc_element_ids = []
                acc_chars = 0
                return

            # Distinct preserved page numbers in order
            unique_pages: list[int] = []
            for p in acc_pages:
                if p not in unique_pages:
                    unique_pages.append(p)

            primary_page = unique_pages[0] if unique_pages else None
            cid = f"{doc_id}_chunk_{chunk_idx:04d}"
            tokens = estimate_token_count(joined_text)

            chunk = TextChunk(
                chunk_id=cid,
                document_id=doc_id,
                text=joined_text,
                page_no=primary_page,
                page_numbers=unique_pages,
                section_heading=current_section,
                element_ids=list(acc_element_ids),
                token_count=tokens,
                metadata={
                    "source_filename": doc.metadata.filename,
                    "element_count": len(acc_element_ids),
                },
            )
            chunks.append(chunk)
            chunk_idx += 1

            acc_texts = []
            acc_pages = []
            acc_element_ids = []
            acc_chars = 0

        for el in doc.elements:
            # 1. Update section heading when hitting titles or headers
            if el.element_type in (ElementType.SECTION_HEADER, ElementType.TITLE):
                header_text = (el.text or "").strip()
                if header_text:
                    # Finalize any pending chunk before starting a new section
                    if acc_texts:
                        finalize_chunk()
                    current_section = header_text

            text = self._extract_element_text(el)
            if not text:
                continue

            page = el.page_no or (
                el.provenance[0].page_no if el.provenance else 1
            )

            # 2. Check if this single element is oversized and must be split
            if len(text) > max_chars:
                # Finalize pending buffer first
                if acc_texts:
                    finalize_chunk()

                sub_pieces = split_text_cleanly(text, max_chars)
                for piece in sub_pieces:
                    piece_trimmed = piece.strip()
                    if not piece_trimmed:
                        continue
                    tokens = estimate_token_count(piece_trimmed)
                    cid = f"{doc_id}_chunk_{chunk_idx:04d}"
                    chunk = TextChunk(
                        chunk_id=cid,
                        document_id=doc_id,
                        text=piece_trimmed,
                        page_no=page,
                        page_numbers=[page],
                        section_heading=current_section,
                        element_ids=[el.id],
                        token_count=tokens,
                        metadata={
                            "source_filename": doc.metadata.filename,
                            "split_from_oversized": True,
                        },
                    )
                    chunks.append(chunk)
                    chunk_idx += 1
                continue

            # 3. Accumulate with current chunk
            added_chars = len(text) + (2 if acc_texts else 0)
            if acc_chars + added_chars > max_chars and acc_chars >= min_chars:
                finalize_chunk()

            acc_texts.append(text)
            acc_pages.append(page)
            acc_element_ids.append(el.id)
            acc_chars += added_chars

        # Finalize any remaining accumulated content
        if acc_texts:
            finalize_chunk()

        logger.info(
            "Created %d layout-aware chunks for document '%s'",
            len(chunks),
            doc_id,
        )
        return chunks
