"""Domain data models for structured research paper representations.

These models decouple downstream consumers (Streamlit UI, future NLP components,
and citation tools) from the raw parser implementations (Docling).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional
import pandas as pd
from PIL import Image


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


@dataclass
class ProvenanceInfo:
    """Provenance tracking where an element originated in the source document."""

    page_no: int
    bbox: Optional[BoundingBox] = None
    charspan: Optional[tuple[int, int]] = None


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


@dataclass
class PageInfo:
    """Metadata for an individual page in the document."""

    page_no: int
    width: float = 0.0
    height: float = 0.0
    element_count: int = 0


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


@dataclass
class ParsedDocument:
    """Full structured representation of a parsed research paper.

    Elements are stored in reading order as determined by the layout analysis model.
    """

    metadata: DocumentMetadata
    elements: list[DocumentElement] = field(default_factory=list)
    pages: dict[int, PageInfo] = field(default_factory=dict)
    full_markdown: str = ""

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


@dataclass
class ParseResult:
    """Result wrapper for document parsing operations, providing error clarity."""

    success: bool
    document: Optional[ParsedDocument] = None
    error_message: Optional[str] = None
    error_details: Optional[str] = None
