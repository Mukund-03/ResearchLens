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


_PUBLICATION_METADATA_PATTERNS = [
    re.compile(r"^\s*ISS[BN](?:\s*Online)?\s*:\s*[\d\s\-X]+", re.IGNORECASE),
    re.compile(r"^\s*(?:DOI\s*:\s*|https?://(?:dx\.)?doi\.org/)?10\.\d{4,9}/", re.IGNORECASE),
    re.compile(r"^\s*Volume\s+\d+\s+Issue\s+[\w\d]+.*Available\s+at\b", re.IGNORECASE),
    re.compile(r"^\s*Vol\.\s*\d+,\s*No\.\s*\d+", re.IGNORECASE),
    re.compile(
        r"(?:IC\s*Value|SJ\s*Impact\s*Factor|ISRA\s*Journal\s*Impact\s*Factor|Impact\s*Factor)\s*:\s*[\d\.]+",
        re.IGNORECASE,
    ),
    re.compile(r"^\s*(?:©|\(c\)|copyright)\s*[\w\s&.,|:;–\-]+(?:all\s+rights\s+reserved|reserved)", re.IGNORECASE),
    re.compile(r"^\s*\d{4}\s*;\s*IC\s*Value", re.IGNORECASE),
    re.compile(r"^\s*[-–—]\s*$", re.IGNORECASE),
    re.compile(r"^\s*Call\s*:\s*[\d\s+()\-]+.*E-?mail", re.IGNORECASE),
    re.compile(
        r"^\s*\d+\s+[IVXLCDM]+\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{4}",
        re.IGNORECASE,
    ),
]


def is_publication_metadata(text: str) -> bool:
    """Detect whether a text fragment matches known academic publication/journal metadata patterns."""
    if not text:
        return False
    clean = text.strip()
    for pattern in _PUBLICATION_METADATA_PATTERNS:
        if pattern.search(clean):
            return True
    return False


_FRAGMENT_MONTH_PATTERN = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|"
    r"Nov(?:ember)?|Dec(?:ember)?)"
)

_METADATA_FRAGMENT_PATTERN = re.compile(
    rf"^(?:\d{{1,4}}|[IVXLCDM]{{1,6}}|{_FRAGMENT_MONTH_PATTERN}(?:\s+\d{{4}})?)$",
    re.IGNORECASE,
)


def is_publication_metadata_fragment(text: str) -> bool:
    """Return True for a short element that may be one fragment of a split metadata stamp.

    Publication stamps are sometimes split by the layout engine into separate
    elements (e.g. ``"13"``, ``"IV"``, ``"April 2025"``). Individually these do
    not match :func:`is_publication_metadata`, so they are only suppressed when
    adjacent fragments are assembled and jointly match a known metadata pattern.
    """
    normalized = " ".join((text or "").split())
    if not normalized or len(normalized) > 40:
        return False
    return bool(_METADATA_FRAGMENT_PATTERN.fullmatch(normalized))


def _element_page_no(el: DocumentElement) -> int:
    """Return the page number for an element, falling back to its first provenance entry."""
    return el.page_no or (el.provenance[0].page_no if el.provenance else 1)


def find_split_publication_metadata(
    doc: ParsedDocument,
    max_fragments: int = 4,
    max_run_chars: int = 120,
) -> set[str]:
    """Identify element IDs whose adjacent fragments jointly form publication metadata.

    Only elements that are short metadata-like fragments (numbers, Roman numerals,
    month/year tokens) participate in a run. Elements that are already filtered
    individually (e.g. a DOI between the fragments) are treated as transparent.
    A run is suppressed only when its joined text matches a known publication
    metadata pattern on the same page, so legitimate technical content is retained.
    """
    suppressed: set[str] = set()
    elements = doc.elements
    total = len(elements)
    i = 0

    while i < total:
        first = elements[i]
        first_text = " ".join((first.text or "").split())
        if (
            first.element_type in (ElementType.SECTION_HEADER, ElementType.TITLE)
            or not is_publication_metadata_fragment(first_text)
        ):
            i += 1
            continue

        page = _element_page_no(first)
        run_ids = [first.id]
        run_texts = [first_text]
        j = i + 1
        matched = False

        while j < total and len(run_ids) < max_fragments:
            el = elements[j]
            if _element_page_no(el) != page:
                break

            text = " ".join((el.text or "").split())
            if (
                el.element_type not in (ElementType.SECTION_HEADER, ElementType.TITLE)
                and is_publication_metadata_fragment(text)
            ):
                trial = " ".join(run_texts + [text])
                if len(trial) > max_run_chars:
                    break
                run_ids.append(el.id)
                run_texts.append(text)
                if is_publication_metadata(trial):
                    suppressed.update(run_ids)
                    matched = True
                    break
                j += 1
                continue

            if text and is_publication_metadata(text):
                # This element is dropped by the per-element filter anyway, so it
                # is transparent when deciding whether the surrounding fragments
                # belong to the same metadata stamp.
                j += 1
                continue

            break

        i = j + 1 if matched else i + 1

    return suppressed


def _legacy_recurring_headers_and_footers(
    doc: ParsedDocument,
    min_page_occurrences: int = 2,
    max_len: int = 300,
) -> set[str]:
    """Identify text recurring across multiple distinct pages as running headers/footers.

    Academic journals routinely place running headers (journal name, issue, running title)
    and footers (copyright, ISSN, page numbers) at the margins of multiple pages.
    Detecting these across pages allows layout-agnostic suppression.
    """
    from collections import defaultdict

    text_to_pages: dict[str, set[int]] = defaultdict(set)
    for el in doc.elements:
        t = " ".join((el.text or "").strip().split()).lower()
        if 0 < len(t) <= max_len:
            p = el.page_no or (el.provenance[0].page_no if el.provenance else 1)
            text_to_pages[t].add(p)

    recurring: set[str] = set()
    for t, pages in text_to_pages.items():
        if len(pages) >= min_page_occurrences:
            recurring.add(t)

    return recurring


def is_standalone_figure_placeholder(text: str) -> bool:
    """Return True if text is a meaningless standalone figure placeholder like 'Figure'."""
    t = (text or "").strip().lower()
    return t in ("figure", "fig", "fig.", "image", "picture") or bool(re.match(r"^(?:figure|fig\.?)\s*$", t))


def normalize_caption_text(text: str) -> str:
    """Normalize figure caption text for robust duplicate comparison."""
    if not text:
        return ""
    cleaned = re.sub(r"^(?:Figure|Fig)\s*[:.]?\s*(?:Fig\s*[:.]?\s*\d+[\w.]*\s*[:.]?)?", "", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"^Fig(?:ure)?\.?\s*\d+[\w.]*\s*[:.]?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"[^\w\s]", " ", cleaned).lower()
    return " ".join(cleaned.split())


class LegacyLayoutAwareChunker(DocumentChunker):
    """Layout-aware chunker that respects document structure, headings, and tables.

    - Reuses extracted document representation without re-parsing.
    - Retains page numbers, section headings, document ID, and stable chunk IDs.
    - Preserves exact original text for citation and evidence display.
    - Suppresses recurring publication headers, journal stamps, and repeated footers.
    - Suppresses split publication metadata fragments (e.g. "13", "IV", "April 2025").
    - Deduplicates consecutive figure captions and removes meaningless figure placeholders.
    - Splits oversized elements cleanly without truncation.
    """

    def __init__(self, default_config: Optional[ChunkingConfig] = None) -> None:
        self.default_config = default_config or ChunkingConfig(policy_version="legacy-v1")

    def _is_running_header_or_metadata(
        self,
        el: DocumentElement,
        recurring_headers: set[str],
    ) -> bool:
        """Check if an element is a running header, footer, or publication metadata."""
        if el.element_type in (ElementType.PAGE_HEADER, ElementType.PAGE_FOOTER):
            return True

        raw_text = (el.text or "").strip()
        if not raw_text:
            return False

        t_clean = " ".join(raw_text.split()).lower()
        if t_clean in recurring_headers:
            return True

        if is_publication_metadata(raw_text):
            return True

        return False

    def _extract_element_text(self, el: DocumentElement) -> Optional[str]:
        """Extract representative original text from an element, or None if non-textual."""
        # Skip page headers and footers to avoid noise in retrieval
        if el.element_type in (ElementType.PAGE_HEADER, ElementType.PAGE_FOOTER):
            return None

        # Titles and section headers define structural hierarchy (section_heading metadata)
        # rather than body evidence text
        if el.element_type in (ElementType.SECTION_HEADER, ElementType.TITLE):
            return None

        # Check for publication metadata patterns
        if el.text and is_publication_metadata(el.text):
            return None

        # Table elements: prefer markdown representation or caption + markdown
        if el.element_type == ElementType.TABLE:
            md = el.table_markdown or el.text
            if not md:
                return None
            if el.caption:
                return f"Table: {el.caption}\n\n{md}"
            return md

        # Pictures: include caption if present; drop standalone figure placeholders
        if el.element_type == ElementType.PICTURE:
            if el.caption and not is_standalone_figure_placeholder(el.caption):
                clean_cap = el.caption.strip()
                if re.match(r"^(?:Figure|Fig)\b", clean_cap, flags=re.IGNORECASE):
                    return clean_cap
                return f"Figure: {clean_cap}"
            if el.text and not is_standalone_figure_placeholder(el.text):
                return el.text.strip()
            return None

        # Captions: drop standalone figure placeholders
        if el.element_type == ElementType.CAPTION:
            if el.text and not is_standalone_figure_placeholder(el.text):
                return el.text.strip()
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

        recurring_headers = _legacy_recurring_headers_and_footers(doc)
        split_metadata_ids = find_split_publication_metadata(doc)
        last_caption_norm: Optional[str] = None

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
            # 1. Skip split publication metadata fragments (e.g. separate
            # "13", "IV", "April 2025" elements).
            if el.id in split_metadata_ids:
                continue

            # 2. Skip recurring publication headers, footers, and metadata
            # This MUST happen before section header processing to prevent them
            # from overwriting legitimate section headings or prematurely finalizing chunks.
            if self._is_running_header_or_metadata(el, recurring_headers):
                continue

            # 3. Update section heading when hitting legitimate titles or headers
            if el.element_type in (ElementType.SECTION_HEADER, ElementType.TITLE):
                header_text = (el.text or "").strip()
                if header_text:
                    # Finalize any pending chunk before starting a new section
                    if acc_texts:
                        finalize_chunk()
                    current_section = header_text
                continue

            text = self._extract_element_text(el)
            if not text:
                continue

            # 4. Deduplicate consecutive figure captions
            if el.element_type in (ElementType.PICTURE, ElementType.CAPTION):
                cnorm = normalize_caption_text(text)
                if cnorm and last_caption_norm and cnorm == last_caption_norm:
                    logger.debug("Suppressing duplicate consecutive caption: %s", text)
                    continue
                if cnorm:
                    last_caption_norm = cnorm
            else:
                last_caption_norm = None

            page = _element_page_no(el)

            # 5. Check if this single element is oversized and must be split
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

            # 6. Accumulate with current chunk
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


class ChunkBoundaryError(ValueError):
    """A structure cannot be indexed safely within the chunk boundary."""


def split_source_spans(text: str, max_chars: int) -> list[tuple[str, int, int]]:
    """Bounded exact slices, preferring paragraph/sentence boundaries over whitespace."""
    pieces: list[tuple[str, int, int]] = []
    start = 0
    while start < len(text):
        while start < len(text) and text[start].isspace():
            start += 1
        if start == len(text):
            break
        end = min(len(text), start + max_chars)
        if end < len(text):
            window = text[start:end]
            for pattern in (r"\n\s*\n", r"(?<=[.!?])\s+", r"\n", r"\s+"):
                boundaries = list(re.finditer(pattern, window))
                if boundaries:
                    end = start + boundaries[-1].start()
                    break
        trimmed_end = end
        while trimmed_end > start and text[trimmed_end - 1].isspace():
            trimmed_end -= 1
        if trimmed_end == start:
            end = min(len(text), start + max_chars)
            trimmed_end = end
        pieces.append((text[start:trimmed_end], start, trimmed_end))
        start = end
    return pieces


def find_recurring_headers_and_footers(
    doc: ParsedDocument, min_page_occurrences: int = 2, max_len: int = 300,
) -> set[str]:
    """Recurrence is evidence only for parser-classified margins, never body text."""
    from collections import defaultdict
    pages: dict[str, set[int]] = defaultdict(set)
    for el in doc.elements:
        if el.element_type in (ElementType.PAGE_HEADER, ElementType.PAGE_FOOTER):
            text = " ".join(el.text.split()).lower()
            if 0 < len(text) <= max_len:
                pages[text].add(_element_page_no(el))
    return {text for text, locations in pages.items() if len(locations) >= min_page_occurrences}


def _pure_publication_metadata(text: str) -> bool:
    """Narrow full-fragment patterns; mentioning metadata in prose is not boilerplate."""
    return bool(re.fullmatch(
        r"(?:ISS[BN](?:\s+Online)?\s*:\s*[\d Xx-]+|"
        r"ISSN:\s*[\d-]+(?:;\s*(?:IC Value|SJ Impact Factor):\s*[\d.]+)+|"
        r"Volume\s+\d+\s+Issue\s+\w+\s+\w+\s+\d{4}\s*-?\s*Available at\s+(?:www\.|https?://)\S+|"
        r"(?:DOI\s*:\s*|https?://(?:dx\.)?doi\.org/)?10\.\d{4,9}/\S+|"
        r"(?:©|\(c\)|copyright)\s*\d{4}[^\n]{0,150}all rights reserved\.?|"
        r"\d+\s+[IVXLCDM]+\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{4})",
        text.strip(), re.IGNORECASE,
    ))


def chunker_for_revision(revision: dict) -> DocumentChunker:
    """Keep immutable indexes/checkpoints on their original deterministic policy."""
    fingerprint = revision.get("runtime_fingerprint") or {}
    policy = fingerprint.get("chunk_policy", "legacy-v1")
    cfg = ChunkingConfig(policy_version=policy)
    if policy not in ("legacy-v1", "phase3-v2") or revision.get("chunk_config_hash") != cfg.compute_config_hash():
        raise ChunkBoundaryError("Unsupported revision chunk policy")
    return LegacyLayoutAwareChunker(cfg) if policy == "legacy-v1" else LayoutAwareChunker(cfg)


class LayoutAwareChunker(LegacyLayoutAwareChunker):
    """Versioned conservative suppression, bounded structures and source coverage."""

    def __init__(self, default_config: Optional[ChunkingConfig] = None) -> None:
        self.default_config = default_config or ChunkingConfig()
        self.diagnostics: dict = {}

    def _extract_element_text(self, el: DocumentElement) -> Optional[str]:
        if el.element_type in (ElementType.PAGE_HEADER, ElementType.PAGE_FOOTER,
                               ElementType.SECTION_HEADER, ElementType.TITLE):
            return None
        if el.element_type == ElementType.TABLE:
            md = el.table_markdown
            if not md and el.table_data is not None and not el.table_data.empty:
                md = el.table_data.to_markdown(index=False)
            md = md or el.text
            return (f"Table: {el.caption}\n\n{md}" if el.caption else md) or None
        if el.element_type in (ElementType.PICTURE, ElementType.CAPTION):
            text = el.caption or el.text
            return text.strip() if text and not is_standalone_figure_placeholder(text) else None
        return el.text.strip() or None

    @staticmethod
    def _table_pieces(text: str, max_chars: int) -> list[tuple[str, dict]]:
        lines = text.splitlines()
        delimiter = next((i for i, line in enumerate(lines)
                          if re.fullmatch(r"\s*\|?[\s:|-]+\|?\s*", line) and "---" in line), None)
        if delimiter is None:
            raise ChunkBoundaryError("Oversized table has no reliable column header")
        prefix = "\n".join(lines[:delimiter + 1])
        if len(prefix) + 2 >= max_chars:
            raise ChunkBoundaryError("Table header exceeds chunk budget")
        pieces: list[tuple[str, dict]] = []
        rows: list[str] = []
        start = 0
        for index, row in enumerate(lines[delimiter + 1:]):
            if len(prefix) + 1 + len(row) > max_chars:
                raise ChunkBoundaryError("Table row exceeds chunk budget")
            if len(prefix) + 1 + len("\n".join(rows + [row])) > max_chars and rows:
                pieces.append((prefix + "\n" + "\n".join(rows), {"table_row_range": [start, index], "repeated_table_header": True}))
                rows = []
                start = index
            rows.append(row)
        if rows:
            pieces.append((prefix + "\n" + "\n".join(rows), {"table_row_range": [start, start + len(rows)], "repeated_table_header": True}))
        if not pieces:
            raise ChunkBoundaryError("Table has no usable rows")
        return pieces

    def chunk(self, doc: ParsedDocument, config: Optional[ChunkingConfig] = None) -> list[TextChunk]:
        cfg = config or self.default_config
        if cfg.policy_version == "legacy-v1":
            return LegacyLayoutAwareChunker(cfg).chunk(doc, cfg)
        if (cfg.policy_version != "phase3-v2"
                or any(type(value) is not int for value in (cfg.max_tokens, cfg.min_tokens, cfg.overlap_tokens))
                or cfg.max_tokens < 1 or cfg.min_tokens < 0 or cfg.overlap_tokens < 0):
            raise ChunkBoundaryError("Invalid chunk policy")
        max_chars = max(1, int(cfg.max_tokens * 3.8))
        doc_id = (doc.metadata.filename or "doc").replace(" ", "_")
        chunks: list[TextChunk] = []
        excluded: list[dict] = []
        eligible: set[str] = set()
        source_chars = 0
        source_nonspace = 0
        emitted_nonspace = 0
        self.diagnostics = {}
        section: Optional[str] = None
        acc: list[tuple[DocumentElement, str]] = []
        split_metadata = find_split_publication_metadata(doc)

        def emit(items: list[tuple[DocumentElement, str]], extra: Optional[dict] = None) -> None:
            pages = list(dict.fromkeys(p for el, _ in items for p in
                                      ([el.page_no] if el.page_no else []) + [v.page_no for v in el.provenance]))
            text = "\n\n".join(t for _, t in items)
            if not text or len(text) > max_chars:
                raise ChunkBoundaryError("Emitted chunk exceeds the configured character budget")
            chunks.append(TextChunk(
                chunk_id=f"{doc_id}_chunk_{len(chunks):04d}", document_id=doc_id,
                text=text, page_no=pages[0] if pages else None, page_numbers=pages,
                section_heading=section, element_ids=[el.id for el, _ in items],
                token_count=estimate_token_count(text), metadata={
                    "source_filename": doc.metadata.filename, "element_count": len(items),
                    "chunk_policy": cfg.policy_version,
                    "source_locations": {el.id: [p.to_dict() for p in el.provenance] for el, _ in items},
                    "quarantined": any(el.metadata.get("quarantined", False) for el, _ in items),
                    "injection_risk": next((el.metadata.get("injection_risk") for el, _ in items if el.metadata.get("injection_risk")), "unassessed"),
                    **(extra or {}),
                }))

        for el in doc.elements:
            reason = None
            if el.id in split_metadata:
                reason = "publisher_stamp_fragments"
            elif el.element_type in (ElementType.PAGE_HEADER, ElementType.PAGE_FOOTER):
                reason = "parser_classified_margin"
            elif _pure_publication_metadata(el.text):
                reason = "publisher_metadata_full_match"
            if reason:
                excluded.append({"element_id": el.id, "page": el.page_no, "reason": reason, "characters": len(el.text)})
                continue
            if el.element_type in (ElementType.SECTION_HEADER, ElementType.TITLE):
                if acc:
                    emit(acc); acc = []
                section = el.text.strip() or section
                excluded.append({"element_id": el.id, "page": el.page_no, "reason": "section_metadata", "characters": len(el.text)})
                continue
            text = self._extract_element_text(el)
            if not text:
                excluded.append({"element_id": el.id, "page": el.page_no, "reason": "no_textual_evidence", "characters": len(el.text)})
                continue
            eligible.add(el.id)
            source_chars += len(text)
            nonspace = len(re.sub(r"\s+", "", text))
            source_nonspace += nonspace
            if len(text) > max_chars:
                if acc:
                    emit(acc); acc = []
                if el.element_type == ElementType.TABLE:
                    pieces = self._table_pieces(text, max_chars)
                elif el.element_type == ElementType.FORMULA:
                    raise ChunkBoundaryError("Formula exceeds chunk budget; unsafe to split")
                else:
                    pieces = []
                    reserve = min(120, int(max(0, cfg.overlap_tokens) * 3.8), max_chars // 4)
                    previous = ""
                    previous_end = 0
                    for piece, start, end in split_source_spans(text, max_chars - reserve - (1 if reserve else 0)):
                        extra = {"source_char_range": [start, end]}
                        # Only immediate explanatory/qualifying continuations get local context.
                        last_sentence = re.split(r"(?<=[.!?])\s+", previous)[-1] if previous else ""
                        if last_sentence and len(last_sentence) <= reserve and re.match(r"(?:where\b|however\b|this\b|under\b|provided\b)", piece, re.I):
                            extra["local_context_characters"] = len(last_sentence)
                            extra["local_context_char_range"] = [previous_end - len(last_sentence), previous_end]
                            piece = last_sentence + "\n" + piece
                        pieces.append((piece, extra))
                        previous = text[start:extra["source_char_range"][1]]
                        previous_end = end
                    reconstructed = ''.join(text[extra['source_char_range'][0]:extra['source_char_range'][1]] for _, extra in pieces)
                    if re.sub(r"\s+", "", reconstructed) != re.sub(r"\s+", "", text):
                        raise ChunkBoundaryError("Source characters lost during splitting")
                for piece, extra in pieces:
                    emit([(el, piece)], {"split_from_oversized": True, **extra})
                emitted_nonspace += nonspace
                continue
            if acc and len("\n\n".join(t for _, t in acc)) + 2 + len(text) > max_chars:
                emit(acc); acc = []
            acc.append((el, text))
            emitted_nonspace += nonspace
        if acc:
            emit(acc)
        emitted = {identifier for c in chunks for identifier in c.element_ids}
        missing = sorted(eligible - emitted)
        excluded_chars = sum(e["characters"] for e in excluded if e["reason"] not in ("section_metadata", "no_textual_evidence"))
        self.diagnostics = {
            "policy_version": cfg.policy_version, "excluded_elements": excluded,
            "eligible_elements": len(eligible), "emitted_elements": len(emitted),
            "eligible_characters": source_chars, "missing_element_ids": missing,
            "eligible_nonspace_characters": source_nonspace, "emitted_nonspace_characters": emitted_nonspace,
            "coverage": len(emitted & eligible) / len(eligible) if eligible else 0,
            "high_suppression": excluded_chars > source_chars,
        }
        if missing:
            raise ChunkBoundaryError("Eligible source content lost during chunking")
        return chunks
