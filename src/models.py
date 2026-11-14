"""Domain data models for structured research paper representations.

These models decouple downstream consumers (the API, NLP components,
and citation tools) from the raw parser implementations (Docling).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import hashlib
import json
import math
from typing import Any, Optional
import pandas as pd
from PIL import Image
from src.table_serialization import display_table_column, encode_table, legacy_table_hash_data

CURRENT_CONTENT_HASH_POLICY = "ordered-tables-v2"
LEGACY_CONTENT_HASH_POLICY = "legacy-v1"


class ElementType(str, Enum):
    """Normalized element types for research paper components."""

    TITLE = "title"
    SECTION_HEADER = "section_header"
    PARAGRAPH = "paragraph"
    TABLE = "table"
    PICTURE = "picture"
    CAPTION = "caption"
    FORMULA = "formula"
    FOOTNOTE = "footnote"
    REFERENCE = "reference"
    LIST_ITEM = "list_item"
    CODE = "code"
    PAGE_HEADER = "page_header"
    PAGE_FOOTER = "page_footer"
    UNKNOWN = "unknown"

    @classmethod
    def from_docling_label(cls, label: str) -> ElementType:
        """Map raw Docling labels to normalized ElementType."""
        normalized = (label or "").lower().strip()
        mapping = {
            "title": cls.TITLE,
            "section_header": cls.SECTION_HEADER,
            "paragraph": cls.PARAGRAPH,
            "text": cls.PARAGRAPH,
            "table": cls.TABLE,
            "picture": cls.PICTURE,
            "caption": cls.CAPTION,
            "formula": cls.FORMULA,
            "footnote": cls.FOOTNOTE,
            "reference": cls.REFERENCE,
            "list_item": cls.LIST_ITEM,
            "code": cls.CODE,
            "page_header": cls.PAGE_HEADER,
            "page_footer": cls.PAGE_FOOTER,
        }
        return mapping.get(normalized, cls.UNKNOWN)


@dataclass
class BoundingBox:
    """Bounding box coordinates on a specific page."""

    left: float
    top: float
    right: float
    bottom: float
    coord_origin: str = "BOTTOMLEFT"

    @property
    def width(self) -> float:
        return abs(self.right - self.left)

    @property
    def height(self) -> float:
        return abs(self.top - self.bottom)

    def to_dict(self) -> dict[str, Any]:
        """Serialize bounding box to dictionary."""
        return {
            "left": round(self.left, 2),
            "top": round(self.top, 2),
            "right": round(self.right, 2),
            "bottom": round(self.bottom, 2),
            "coord_origin": self.coord_origin,
        }


@dataclass
class ProvenanceInfo:
    """Provenance tracking where an element originated in the source document."""

    page_no: int
    bbox: Optional[BoundingBox] = None
    charspan: Optional[tuple[int, int]] = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize provenance location to dictionary."""
        return {
            "page_no": self.page_no,
            "bbox": self.bbox.to_dict() if self.bbox else None,
            "charspan": list(self.charspan) if self.charspan is not None else None,
        }


@dataclass
class DocumentElement:
    """A discrete structured element within a parsed document.

    Preserves reading order, content type, page provenance, and element-specific
    structured representations (e.g., pandas DataFrame for tables).
    """

    id: str
    element_type: ElementType
    raw_label: str
    text: str = ""
    page_no: Optional[int] = None
    level: Optional[int] = None
    provenance: list[ProvenanceInfo] = field(default_factory=list)
    table_data: Optional[pd.DataFrame] = None
    table_markdown: Optional[str] = None
    caption: Optional[str] = None
    image: Optional[Image.Image] = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def bbox(self) -> Optional[BoundingBox]:
        """Return the bounding box from the first provenance item if available."""
        if self.provenance and self.provenance[0].bbox:
            return self.provenance[0].bbox
        return None

    def is_textual(self) -> bool:
        """Return True if element primarily represents text."""
        return self.element_type in (
            ElementType.PARAGRAPH,
            ElementType.SECTION_HEADER,
            ElementType.TITLE,
            ElementType.LIST_ITEM,
            ElementType.REFERENCE,
            ElementType.FOOTNOTE,
            ElementType.CODE,
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize document element to JSON-compatible dictionary."""
        table_dict: Optional[dict[str, Any]] = None
        if self.table_data is not None:
            table_dict = encode_table(self.table_data)
            table_dict["column_labels"] = table_dict["columns"]
            table_dict["columns"] = [display_table_column(c) for c in table_dict["column_labels"]]
            table_dict["rows"] = table_dict.pop("data")

        return {
            "id": self.id,
            "element_type": self.element_type.value,
            "raw_label": self.raw_label,
            "text": self.text,
            "page_no": self.page_no,
            "level": self.level,
            "provenance": [p.to_dict() for p in self.provenance],
            "table_data": table_dict,
            "table_markdown": self.table_markdown,
            "caption": self.caption,
            "has_image": self.image is not None,
            "metadata": self.metadata,
        }


@dataclass
class PageInfo:
    """Metadata for an individual page in the document."""

    page_no: int
    width: float = 0.0
    height: float = 0.0
    element_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        """Serialize page info to dictionary."""
        return {
            "page_no": self.page_no,
            "width": self.width,
            "height": self.height,
            "element_count": self.element_count,
        }


@dataclass
class DocumentMetadata:
    """Metadata describing the parsed document and parsing process."""

    filename: str
    file_size_bytes: int
    num_pages: int = 0
    title: Optional[str] = None
    parse_duration_seconds: float = 0.0
    ocr_enabled: bool = False
    status: str = "success"
    errors: list[str] = field(default_factory=list)

    @property
    def file_size_display(self) -> str:
        """Format file size in human-readable units."""
        bytes_val = float(self.file_size_bytes)
        for unit in ["B", "KB", "MB", "GB"]:
            if bytes_val < 1024.0:
                return f"{bytes_val:.1f} {unit}"
            bytes_val /= 1024.0
        return f"{bytes_val:.1f} TB"

    def to_dict(self) -> dict[str, Any]:
        """Serialize metadata to dictionary."""
        return {
            "filename": self.filename,
            "file_size_bytes": self.file_size_bytes,
            "file_size_display": self.file_size_display,
            "num_pages": self.num_pages,
            "title": self.title,
            "parse_duration_seconds": round(self.parse_duration_seconds, 2),
            "ocr_enabled": self.ocr_enabled,
            "status": self.status,
            "errors": self.errors,
        }


@dataclass
class ParsedDocument:
    """Full structured representation of a parsed research paper.

    Elements are stored in reading order as determined by the layout analysis model.
    """

    metadata: DocumentMetadata
    elements: list[DocumentElement] = field(default_factory=list)
    pages: dict[int, PageInfo] = field(default_factory=dict)
    full_markdown: str = ""
    content_hash_policy: str = field(default=CURRENT_CONTENT_HASH_POLICY, repr=False)

    def get_elements_by_page(self, page_no: int) -> list[DocumentElement]:
        """Return all elements originating on the given page number."""
        return [el for el in self.elements if el.page_no == page_no]

    def get_tables(self) -> list[DocumentElement]:
        """Return all extracted table elements."""
        return [el for el in self.elements if el.element_type == ElementType.TABLE]

    def get_figures(self) -> list[DocumentElement]:
        """Return all extracted figure / picture elements."""
        return [el for el in self.elements if el.element_type == ElementType.PICTURE]

    def get_sections(self) -> list[DocumentElement]:
        """Return all section headers and titles."""
        return [
            el
            for el in self.elements
            if el.element_type in (ElementType.SECTION_HEADER, ElementType.TITLE)
        ]

    def get_references(self) -> list[DocumentElement]:
        """Return all detected bibliography or citation elements."""
        return [el for el in self.elements if el.element_type == ElementType.REFERENCE]

    def get_formulas(self) -> list[DocumentElement]:
        """Return all mathematical formulas."""
        return [el for el in self.elements if el.element_type == ElementType.FORMULA]

    def to_summary_dict(self) -> dict[str, Any]:
        """Return summary statistics of the parsed document."""
        return {
            "filename": self.metadata.filename,
            "title": self.metadata.title or "Untitled Document",
            "file_size": self.metadata.file_size_display,
            "num_pages": self.metadata.num_pages,
            "total_elements": len(self.elements),
            "tables_count": len(self.get_tables()),
            "figures_count": len(self.get_figures()),
            "sections_count": len(self.get_sections()),
            "references_count": len(self.get_references()),
            "formulas_count": len(self.get_formulas()),
            "parse_duration_seconds": round(self.metadata.parse_duration_seconds, 2),
            "status": self.metadata.status,
        }

    def compute_content_hash(self, policy: Optional[str] = None) -> str:
        """Compute a deterministic SHA-256 hash representing the document's content and structure.

        Used for cache validation and vector store invalidation.
        """
        selected_policy = self.content_hash_policy if policy is None else policy
        if selected_policy not in (LEGACY_CONTENT_HASH_POLICY, CURRENT_CONTENT_HASH_POLICY):
            raise ValueError("Unsupported document content hash policy")
        elements = []
        for el in self.elements:
            record = el.to_dict()
            if selected_policy == LEGACY_CONTENT_HASH_POLICY:
                record["table_data"] = legacy_table_hash_data(el.table_data)
            # Image availability and parse timing do not determine embedding identity.
            record.pop("has_image", None)
            elements.append(record)
        content = {"filename": self.metadata.filename, "num_pages": self.metadata.num_pages,
                   "markdown": self.full_markdown, "elements": elements}
        raw = json.dumps(content, sort_keys=True, ensure_ascii=False, allow_nan=False)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def to_dict(self, include_elements: bool = True) -> dict[str, Any]:
        """Serialize full parsed document to JSON-compatible dictionary."""
        data: dict[str, Any] = {
            "metadata": self.metadata.to_dict(),
            "summary": self.to_summary_dict(),
            "pages": {str(k): v.to_dict() for k, v in self.pages.items()},
            "content_hash": self.compute_content_hash(),
            "content_hash_policy": self.content_hash_policy,
        }
        if include_elements:
            data["elements"] = [el.to_dict() for el in self.elements]
        return data


@dataclass
class ParseResult:
    """Result wrapper for document parsing operations, providing error clarity."""

    success: bool
    document: Optional[ParsedDocument] = None
    error_message: Optional[str] = None
    error_details: Optional[str] = None


@dataclass
class ChunkingConfig:
    """Configuration parameters for layout-aware document chunking."""

    max_tokens: int = 500
    min_tokens: int = 40
    overlap_tokens: int = 40
    policy_version: str = "phase3-v2"

    def to_dict(self) -> dict[str, Any]:
        """Serialize configuration to dictionary."""
        result = {
            "max_tokens": self.max_tokens,
            "min_tokens": self.min_tokens,
            "overlap_tokens": self.overlap_tokens,
        }
        if self.policy_version != "legacy-v1":
            result["policy_version"] = self.policy_version
        return result

    def compute_config_hash(self) -> str:
        """Compute deterministic hash of the chunking configuration."""
        raw_json = json.dumps(self.to_dict(), sort_keys=True)
        return hashlib.sha256(raw_json.encode("utf-8")).hexdigest()


@dataclass
class TextChunk:
    """A semantic text chunk extracted from a ParsedDocument for vector indexing.

    Preserves original text exactly for evidence display, along with structural provenance.
    """

    chunk_id: str
    document_id: str
    text: str
    page_no: Optional[int] = None
    page_numbers: list[int] = field(default_factory=list)
    section_heading: Optional[str] = None
    element_ids: list[str] = field(default_factory=list)
    token_count: Optional[int] = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def get_embedding_text(self) -> str:
        """Return contextualized text for embedding, prefixing section heading if present.

        The raw text attribute remains untouched for exact evidence display and provenance.
        """
        heading = (self.section_heading or "").strip()
        if heading:
            return f"{heading}\n\n{self.text}"
        return self.text

    def to_dict(self) -> dict[str, Any]:
        """Serialize chunk to a dictionary."""
        return {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "text": self.text,
            "page_no": self.page_no,
            "page_numbers": self.page_numbers,
            "section_heading": self.section_heading,
            "element_ids": self.element_ids,
            "token_count": self.token_count,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TextChunk:
        """Instantiate a TextChunk from a dictionary."""
        return cls(
            chunk_id=data["chunk_id"],
            document_id=data["document_id"],
            text=data["text"],
            page_no=data.get("page_no"),
            page_numbers=data.get("page_numbers", []),
            section_heading=data.get("section_heading"),
            element_ids=data.get("element_ids", []),
            token_count=data.get("token_count"),
            metadata=data.get("metadata", {}),
        )


@dataclass
class RetrievedPassage:
    """A retrieved evidence passage ranked by semantic similarity to a user question."""

    chunk_id: str
    document_id: str
    text: str
    similarity_score: float
    raw_similarity: Optional[float] = None
    ranking_score: Optional[float] = None
    section_type: Optional[str] = None
    query_intent: Optional[str] = None
    page_no: Optional[int] = None
    page_numbers: list[int] = field(default_factory=list)
    section_heading: Optional[str] = None
    source_identifier: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    revision_id: Optional[str] = None
    dense_ranking_score: Optional[float] = None
    bm25_score: Optional[float] = None
    rrf_score: Optional[float] = None

    def __post_init__(self) -> None:
        """Ensure raw_similarity and ranking_score default to similarity_score if not explicitly provided."""
        if self.raw_similarity is None:
            self.raw_similarity = self.similarity_score
        if self.ranking_score is None:
            self.ranking_score = self.similarity_score

    def to_dict(self) -> dict[str, Any]:
        """Serialize passage to dictionary."""
        data = {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "text": self.text,
            "similarity_score": self.similarity_score,
            "raw_similarity": self.raw_similarity,
            "cosine_similarity": self.raw_similarity,
            "ranking_score": self.ranking_score,
            "score": self.ranking_score,
            "section_type": self.section_type,
            "query_intent": self.query_intent,
            "page_no": self.page_no,
            "page_numbers": self.page_numbers,
            "section_heading": self.section_heading,
            "source_identifier": self.source_identifier,
            "metadata": self.metadata,
        }
        for key in ("revision_id", "dense_ranking_score", "bm25_score", "rrf_score"):
            value = getattr(self, key)
            if value is not None:
                data[key] = value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RetrievedPassage:
        """Instantiate a RetrievedPassage from a dictionary."""
        sim_score = float(data["similarity_score"])
        raw_sim = float(data.get("raw_similarity", sim_score))
        rank_score = float(data.get("ranking_score", sim_score))
        return cls(
            chunk_id=data["chunk_id"],
            document_id=data["document_id"],
            text=data["text"],
            similarity_score=sim_score,
            raw_similarity=raw_sim,
            ranking_score=rank_score,
            section_type=data.get("section_type"),
            query_intent=data.get("query_intent"),
            page_no=data.get("page_no"),
            page_numbers=data.get("page_numbers", []),
            section_heading=data.get("section_heading"),
            source_identifier=data.get("source_identifier", ""),
            metadata=data.get("metadata", {}),
            revision_id=data.get("revision_id"),
            dense_ranking_score=data.get("dense_ranking_score"),
            bm25_score=data.get("bm25_score"),
            rrf_score=data.get("rrf_score"),
        )


@dataclass
class RetrievalResult:
    """Passages plus metadata-only diagnostics for one query against one revision."""
    passages: list[RetrievedPassage]
    diagnostics: dict[str, Any] = field(default_factory=dict)


@dataclass
class GroundedCitation:
    """A citation reference linking an answer claim to a retrieved evidence passage.

    Uses application-side metadata to guarantee provenance and citation integrity,
    rather than page numbers or citations invented by the generative model.
    """

    citation_id: int
    passage: RetrievedPassage
    page_numbers: list[int] = field(default_factory=list)
    section_heading: Optional[str] = None
    chunk_id: str = ""
    relevance_score: float = 0.0

    def __post_init__(self) -> None:
        """Populate application-side citation metadata from the source passage if omitted."""
        if not self.page_numbers and self.passage:
            self.page_numbers = list(self.passage.page_numbers) if self.passage.page_numbers else ([self.passage.page_no] if self.passage.page_no else [])
        if self.section_heading is None and self.passage:
            self.section_heading = self.passage.section_heading
        if not self.chunk_id and self.passage:
            self.chunk_id = self.passage.chunk_id
        if self.relevance_score == 0.0 and self.passage:
            self.relevance_score = self.passage.similarity_score

    def validate(self) -> None:
        """Check deterministic identity/provenance, without asserting semantic support."""
        pages = self.passage.page_numbers or [self.passage.page_no]
        if type(self.citation_id) is not int or self.citation_id < 1:
            raise ValueError("Invalid citation identifier.")
        if not self.passage.document_id or not self.passage.chunk_id or any(type(p) is not int or p <= 0 for p in pages) or self.passage.page_no != pages[0] or len(pages) != len(set(pages)):
            raise ValueError("Citation source has invalid document or page provenance.")
        if type(self.relevance_score) not in (int, float) or not math.isfinite(self.relevance_score):
            raise ValueError("Citation relevance score is invalid.")
        if self.chunk_id != self.passage.chunk_id or self.page_numbers != pages or self.section_heading != self.passage.section_heading or self.relevance_score != self.passage.similarity_score:
            raise ValueError("Citation provenance does not match its retrieved passage.")

    def to_dict(self) -> dict[str, Any]:
        """Serialize citation to dictionary."""
        self.validate()
        return {
            "citation_id": self.citation_id,
            "passage": self.passage.to_dict(),
            "page_numbers": self.page_numbers,
            "section_heading": self.section_heading,
            "chunk_id": self.chunk_id,
            "relevance_score": self.relevance_score,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GroundedCitation:
        """Instantiate a GroundedCitation from a dictionary."""
        required = {"citation_id", "passage", "page_numbers", "section_heading", "chunk_id", "relevance_score"}
        if not required.issubset(data) or type(data["citation_id"]) is not int:
            raise ValueError("Malformed citation record.")
        citation = cls(
            citation_id=data["citation_id"],
            passage=RetrievedPassage.from_dict(data["passage"]),
            page_numbers=data.get("page_numbers", []),
            section_heading=data.get("section_heading"),
            chunk_id=data.get("chunk_id", ""),
            relevance_score=float(data.get("relevance_score", 0.0)),
        )
        # Explicit serialized metadata must agree, even when constructor defaults populate it.
        if any(data[f] != getattr(citation, f) for f in ("page_numbers", "section_heading", "chunk_id", "relevance_score")):
            raise ValueError("Citation metadata is missing or mismatched.")
        citation.validate()
        return citation


@dataclass
class GeneratedAnswer:
    """A grounded answer synthesized from retrieved research paper passages."""

    question: str
    answer_text: str
    citations: list[GroundedCitation] = field(default_factory=list)
    retrieved_passages: list[RetrievedPassage] = field(default_factory=list)
    model: str = ""
    invalid_citations: list[str] = field(default_factory=list)
    finish_reason: Optional[str] = None
    is_insufficient_evidence: bool = False
    usage: Optional[dict[str, Any]] = None
    outcome: str = "answered"
    evidence_diagnostics: dict[str, Any] = field(default_factory=dict)

    def validate_citations(self) -> None:
        """Bind each unique citation ID to this answer's ordered retrieval result."""
        seen: set[int] = set()
        if self.invalid_citations:
            raise ValueError("Answer contains invalid citations.")
        for citation in self.citations:
            citation.validate()
            identifier = citation.citation_id
            if identifier in seen or identifier > len(self.retrieved_passages):
                raise ValueError("Duplicate or unknown citation identifier.")
            seen.add(identifier)
            if citation.passage.to_dict() != self.retrieved_passages[identifier - 1].to_dict():
                raise ValueError("Citation refers to evidence outside this retrieval result.")

    def to_dict(self) -> dict[str, Any]:
        """Serialize generated answer to dictionary."""
        self.validate_citations()
        return {
            "question": self.question,
            "answer_text": self.answer_text,
            "citations": [c.to_dict() for c in self.citations],
            "retrieved_passages": [p.to_dict() for p in self.retrieved_passages],
            "model": self.model,
            "invalid_citations": self.invalid_citations,
            "finish_reason": self.finish_reason,
            "is_insufficient_evidence": self.is_insufficient_evidence,
            "usage": self.usage,
            "outcome": self.outcome,
            "evidence_diagnostics": self.evidence_diagnostics,
        }

