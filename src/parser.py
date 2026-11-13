"""Document parser interface and Docling-based implementation.

Provides robust, layout-aware parsing of PDF research papers with explicit error handling.
"""

from __future__ import annotations

import io
import os
import time
import logging
from abc import ABC, abstractmethod
from pathlib import Path
from typing import BinaryIO, Optional, Union

# Silence symlink warnings on Windows platforms without developer mode
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"

from docling.backend.pypdfium2_backend import PyPdfiumDocumentBackend
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.exceptions import ConversionError
from docling_core.types.io import DocumentStream

from src.extractor import build_parsed_document
from src.models import ParseResult
from src.validation import validate_extraction

logger = logging.getLogger(__name__)


class DocumentParser(ABC):
    """Abstract base class for research paper document parsers."""

    @abstractmethod
    def parse(
        self,
        source: Union[bytes, BinaryIO, Path, str],
        filename: str = "document.pdf",
    ) -> ParseResult:
        """Parse a document into a structured representation.

        Args:
            source: Raw file bytes, file-like binary stream, or file path.
            filename: Original name of the document.

        Returns:
            ParseResult containing ParsedDocument on success, or error details on failure.
        """
        pass


class DoclingParser(DocumentParser):
    """Document parser powered by Docling.

    Preserves reading order, recognizes two-column layouts, distinguishes headers,
    tables, figures, formulas, and captures page provenance.
    """

    def __init__(
        self,
        do_ocr: bool = False,
        generate_page_images: bool = True,
        do_table_structure: bool = True,
        max_pages: int | None = None,
        document_timeout: float | None = None,
    ) -> None:
        """Initialize DoclingParser with layout and processing options.

        Args:
            do_ocr: Whether to run OCR for scanned or image-only PDFs.
            generate_page_images: Whether to generate page images for table/figure rendering.
            do_table_structure: Whether to run detailed table structure recognition.
        """
        self.do_ocr = do_ocr
        self.generate_page_images = generate_page_images
        self.do_table_structure = do_table_structure
        self.max_pages, self.document_timeout = max_pages, document_timeout
        self._converter: Optional[DocumentConverter] = None

    def _get_converter(self) -> DocumentConverter:
        """Lazy-initialize or return the DocumentConverter instance."""
        if self._converter is None:
            pipeline_options = PdfPipelineOptions()
            pipeline_options.do_ocr = self.do_ocr
            pipeline_options.generate_page_images = self.generate_page_images
            pipeline_options.generate_picture_images = True
            pipeline_options.do_table_structure = self.do_table_structure
            pipeline_options.enable_remote_services = False
            pipeline_options.allow_external_plugins = False
            if self.document_timeout is not None:
                pipeline_options.document_timeout = self.document_timeout

            self._converter = DocumentConverter(
                format_options={
                    InputFormat.PDF: PdfFormatOption(
                        pipeline_options=pipeline_options,
                        backend=PyPdfiumDocumentBackend,
                    )
                }
            )
        return self._converter

    def validate_pdf_bytes(self, data: bytes, filename: str) -> Optional[str]:
        """Validate raw bytes before passing to the parser engine.

        Returns:
            Error message string if invalid, or None if valid.
        """
        if not data or len(data) == 0:
            return f"The uploaded file '{filename}' is empty (0 bytes). Please upload a valid PDF document."

        # Verify PDF header magic bytes (%PDF)
        if not data.startswith(b"%PDF"):
            # Check if %PDF appears within the first 1024 bytes (some PDFs have leading BOM/whitespace)
            if b"%PDF" not in data[:1024]:
                return (
                    f"The file '{filename}' is not a valid PDF. "
                    "The standard PDF header signature (%PDF) was not found."
                )

        return None

    def parse(
        self,
        source: Union[bytes, BinaryIO, Path, str],
        filename: str = "document.pdf",
    ) -> ParseResult:
        """Parse a PDF document into a structured ParsedDocument.

        Handles empty documents, non-PDF payloads, and parsing errors gracefully.
        """
        start_time = time.perf_counter()
        raw_bytes: bytes

        # 1. Resolve raw bytes and filename
        try:
            if isinstance(source, (str, Path)):
                path = Path(source)
                if not path.exists():
                    return ParseResult(
                        success=False,
                        error_message=f"File not found: {path}",
                    )
                filename = path.name
                raw_bytes = path.read_bytes()
            elif isinstance(source, bytes):
                raw_bytes = source
            elif hasattr(source, "read"):
                # File-like object (e.g. io.BytesIO or Streamlit UploadedFile)
                if hasattr(source, "seek"):
                    source.seek(0)
                raw_bytes = source.read()
                if hasattr(source, "seek"):
                    source.seek(0)
                if hasattr(source, "name") and isinstance(source.name, str):
                    filename = source.name
            else:
                return ParseResult(
                    success=False,
                    error_message=f"Unsupported input type: {type(source).__name__}",
                )
        except Exception as exc:
            logger.exception("Failed to read input document data: %s", exc)
            return ParseResult(
                success=False,
                error_message=f"Could not read document data: {exc}",
                error_details=str(exc),
            )

        # 2. Validate PDF format and content
        validation_error = self.validate_pdf_bytes(raw_bytes, filename)
        if validation_error:
            return ParseResult(
                success=False,
                error_message=validation_error,
            )

        file_size_bytes = len(raw_bytes)

        # 3. Execute conversion through Docling
        try:
            stream = DocumentStream(name=filename, stream=io.BytesIO(raw_bytes))
            converter = self._get_converter()
            options = {'max_num_pages':self.max_pages} if self.max_pages is not None else {}
            conversion_res = converter.convert(stream, raises_on_error=False, **options)

            duration = time.perf_counter() - start_time

            # Check if conversion produced a document
            if not conversion_res.document:
                return ParseResult(
                    success=False,
                    error_message=f"Parsing completed with no document output for '{filename}'.",
                    error_details=f"Status: {conversion_res.status}, Errors: {conversion_res.errors}",
                )

            # Build domain ParsedDocument
            parsed_doc = build_parsed_document(
                conversion_result=conversion_res,
                filename=filename,
                file_size_bytes=file_size_bytes,
                duration_seconds=duration,
                ocr_enabled=self.do_ocr,
            )

            expected_pages = getattr(conversion_res.input, "page_count", None)
            try:
                if type(expected_pages) is not int or expected_pages <= 0:
                    raise ValueError("Source PDF page count could not be verified.")
                validate_extraction(parsed_doc, expected_pages)
            except ValueError as exc:
                parsed_doc.metadata.errors.append(str(exc))
                if parsed_doc.metadata.status == "success":
                    parsed_doc.metadata.status = "failed_validation"
                return ParseResult(
                    success=False,
                    document=parsed_doc,
                    error_message=str(exc),
                    error_details=f"Status: {conversion_res.status}; Errors: {parsed_doc.metadata.errors}",
                )

            return ParseResult(
                success=True,
                document=parsed_doc,
            )

        except ConversionError as exc:
            logger.exception("Docling ConversionError while parsing '%s': %s", filename, exc)
            return ParseResult(
                success=False,
                error_message=(
                    f"Docling was unable to parse '{filename}'. The file may be corrupt, "
                    "password-protected, or contain unsupported PDF structures."
                ),
                error_details=str(exc),
            )
        except Exception as exc:
            logger.exception("Unexpected error while parsing '%s': %s", filename, exc)
            return ParseResult(
                success=False,
                error_message=f"An unexpected error occurred while parsing '{filename}': {exc}",
                error_details=str(exc),
            )
