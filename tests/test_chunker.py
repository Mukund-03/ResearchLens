"""Unit tests for layout-aware document chunking (src/chunker.py)."""

from __future__ import annotations

import unittest
from src.chunker import (
    LayoutAwareChunker,
    LegacyLayoutAwareChunker,
    is_publication_metadata_fragment,
    split_text_cleanly,
)
from src.models import (
    ChunkingConfig,
    DocumentElement,
    DocumentMetadata,
    ElementType,
    ParsedDocument,
    TextChunk,
)


class TestLayoutAwareChunker(unittest.TestCase):
    """Test suite verifying text chunking, metadata preservation, and boundary handling."""

    def setUp(self) -> None:
        self.chunker = LayoutAwareChunker()
        self.meta = DocumentMetadata(
            filename="paper_test.pdf",
            file_size_bytes=10240,
            num_pages=3,
            title="A Test Paper on Cryptography",
        )

    def test_chunk_empty_document(self) -> None:
        """Empty documents or documents without textual elements should return an empty list."""
        doc = ParsedDocument(metadata=self.meta, elements=[])
        chunks = self.chunker.chunk(doc)
        self.assertEqual(chunks, [])

    def test_chunk_preserves_original_text_exactly(self) -> None:
        """Extracted text chunks must match the original element text character-for-character."""
        exact_text = (
            "We propose a novel two-stage hybrid encryption architecture combining AES-256 and RSA-4096. "
            "Our experimental benchmark shows a 34% reduction in decryption overhead."
        )
        elements = [
            DocumentElement(
                id="sec_1",
                element_type=ElementType.SECTION_HEADER,
                raw_label="section_header",
                text="1. Introduction",
                page_no=1,
            ),
            DocumentElement(
                id="para_1",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text=exact_text,
                page_no=1,
            ),
        ]
        doc = ParsedDocument(metadata=self.meta, elements=elements)
        chunks = self.chunker.chunk(doc)

        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].text, exact_text)
        self.assertEqual(chunks[0].section_heading, "1. Introduction")
        self.assertEqual(chunks[0].page_no, 1)

    def test_chunk_metadata_and_stable_ids(self) -> None:
        """Chunks must preserve page provenance, section headings, and deterministic IDs."""
        elements = [
            DocumentElement(
                id="title_0",
                element_type=ElementType.TITLE,
                raw_label="title",
                text="Quantum Key Distribution",
                page_no=1,
            ),
            DocumentElement(
                id="para_1",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text="Paragraph 1 on page 1 discussing BB84 protocol.",
                page_no=1,
            ),
            DocumentElement(
                id="sec_2",
                element_type=ElementType.SECTION_HEADER,
                raw_label="section_header",
                text="2. Simulation Setup",
                page_no=2,
            ),
            DocumentElement(
                id="para_2",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text="Paragraph 2 on page 2 outlining simulation parameters.",
                page_no=2,
            ),
        ]
        doc = ParsedDocument(metadata=self.meta, elements=elements)
        chunks1 = self.chunker.chunk(doc)
        chunks2 = self.chunker.chunk(doc)

        self.assertEqual(len(chunks1), 2)
        # Verify stable deterministic IDs
        self.assertEqual(chunks1[0].chunk_id, "paper_test.pdf_chunk_0000")
        self.assertEqual(chunks1[1].chunk_id, "paper_test.pdf_chunk_0001")
        self.assertEqual(
            [c.chunk_id for c in chunks1], [c.chunk_id for c in chunks2]
        )

        # Verify section headings and pages
        self.assertEqual(chunks1[0].section_heading, "Quantum Key Distribution")
        self.assertEqual(chunks1[0].page_no, 1)
        self.assertIn("para_1", chunks1[0].element_ids)

        self.assertEqual(chunks1[1].section_heading, "2. Simulation Setup")
        self.assertEqual(chunks1[1].page_no, 2)
        self.assertIn("para_2", chunks1[1].element_ids)

    def test_split_oversized_elements(self) -> None:
        """Elements exceeding max_tokens must be split without losing or truncating text."""
        # Create a 2000-character paragraph
        sentence = "This is a detailed analysis of distributed database transactions. "
        long_text = sentence * 30  # ~1980 characters

        elements = [
            DocumentElement(
                id="long_p",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text=long_text,
                page_no=2,
            ),
        ]
        doc = ParsedDocument(metadata=self.meta, elements=elements)
        # Target small max_tokens to force splitting
        cfg = ChunkingConfig(max_tokens=100)  # ~380 chars
        chunks = self.chunker.chunk(doc, config=cfg)

        self.assertGreater(len(chunks), 1)
        # Verify no piece was truncated or empty
        for c in chunks:
            self.assertGreater(len(c.text), 0)
            self.assertEqual(c.page_no, 2)
            self.assertTrue(c.metadata.get("split_from_oversized", False))

        # Verify that all sentences are preserved across chunks
        combined = " ".join(c.text for c in chunks)
        for s in sentence.strip().split("."):
            if s.strip():
                self.assertIn(s.strip(), combined)

    def test_tables_and_captions_chunked(self) -> None:
        """Tables with markdown representation and captions should be chunked properly."""
        table_md = "| Algorithm | Key Size | Time |\n| --- | --- | --- |\n| AES | 256 | 1.2ms |"
        elements = [
            DocumentElement(
                id="tbl_1",
                element_type=ElementType.TABLE,
                raw_label="table",
                text="Algorithm Key Size Time AES 256 1.2ms",
                table_markdown=table_md,
                caption="Performance Comparison",
                page_no=3,
            )
        ]
        doc = ParsedDocument(metadata=self.meta, elements=elements)
        chunks = self.chunker.chunk(doc)

        self.assertEqual(len(chunks), 1)
        self.assertIn("Table: Performance Comparison", chunks[0].text)
        self.assertIn("| AES | 256 |", chunks[0].text)
        self.assertEqual(chunks[0].page_no, 3)

    def test_page_header_footer_skipped(self) -> None:
        """Page headers and footers should be excluded from evidence chunks."""
        elements = [
            DocumentElement(
                id="hdr",
                element_type=ElementType.PAGE_HEADER,
                raw_label="page_header",
                text="IEEE TRANSACTIONS ON COMPUTERS, VOL. 50, NO. 3",
                page_no=1,
            ),
            DocumentElement(
                id="p1",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text="Actual document body text.",
                page_no=1,
            ),
            DocumentElement(
                id="ftr",
                element_type=ElementType.PAGE_FOOTER,
                raw_label="page_footer",
                text="Page 1 of 12",
                page_no=1,
            ),
        ]
    def test_recurring_header_suppression_and_no_heading_overwrite(self) -> None:
        """Recurring headers across pages must not overwrite section headings or create orphan chunks."""
        recurring_header = "International Journal of Testing & Science (IJTS)"
        elements = [
            DocumentElement(
                id="sec_1",
                element_type=ElementType.SECTION_HEADER,
                raw_label="section_header",
                text="VI. WORKING METHODOLOGY",
                page_no=6,
            ),
            DocumentElement(
                id="p1",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text="Introductory text describing the overall methodology framework.",
                page_no=6,
            ),
            # Running header at top of next page misclassified by Docling as SECTION_HEADER
            DocumentElement(
                id="rh_page7",
                element_type=ElementType.SECTION_HEADER,
                raw_label="section_header",
                text=recurring_header,
                page_no=7,
            ),
            DocumentElement(
                id="p2",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text="1) Component One: sensor calibration and integration details.",
                page_no=7,
            ),
            # Running header repeated on page 8
            DocumentElement(
                id="rh_page8",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text=recurring_header,
                page_no=8,
            ),
        ]
        doc = ParsedDocument(metadata=self.meta, elements=elements)
        # Legacy immutable revisions retain their original deterministic policy.
        chunks = LegacyLayoutAwareChunker().chunk(doc)

        # There should be exactly 1 merged chunk under VI. WORKING METHODOLOGY
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].section_heading, "VI. WORKING METHODOLOGY")
        self.assertIn("Introductory text", chunks[0].text)
        self.assertIn("1) Component One", chunks[0].text)
        self.assertNotIn("International Journal", chunks[0].text)
        self.assertEqual(chunks[0].page_numbers, [6, 7])

    def test_publication_metadata_patterns_suppressed(self) -> None:
        """Publication stamps (ISSN, DOI, Volume/Issue, Impact Factor) must be suppressed."""
        elements = [
            DocumentElement(
                id="meta_issn",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text="ISSN: 2321-9653; IC Value: 45.98; SJ Impact Factor: 7.538",
                page_no=2,
            ),
            DocumentElement(
                id="meta_vol",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text="Volume 13 Issue IV Apr 2025- Available at www.ijraset.com",
                page_no=2,
            ),
            DocumentElement(
                id="p_real",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text="Real research paragraph discussing ESP32 microcontroller design.",
                page_no=2,
            ),
        ]
        doc = ParsedDocument(metadata=self.meta, elements=elements)
        chunks = self.chunker.chunk(doc)

        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].text, "Real research paragraph discussing ESP32 microcontroller design.")

    def test_split_publication_metadata_fragments_suppressed(self) -> None:
        """Split metadata elements must be suppressed while preserving the following section body."""
        elements = [
            DocumentElement(
                id="pic_placeholder",
                element_type=ElementType.PICTURE,
                raw_label="picture",
                text="Figure",
                page_no=1,
            ),
            DocumentElement(
                id="meta_13",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text="13",
                page_no=1,
            ),
            DocumentElement(
                id="meta_iv",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text="IV",
                page_no=1,
            ),
            # DOI is filtered individually and must not break fragment adjacency.
            DocumentElement(
                id="meta_doi",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text="https://doi.org/10.22214/ijraset.2025.69430",
                page_no=1,
            ),
            DocumentElement(
                id="meta_april",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text="April 2025",
                page_no=1,
            ),
            DocumentElement(
                id="sec_title",
                element_type=ElementType.SECTION_HEADER,
                raw_label="section_header",
                text="IOT Based Water Quality Monitoring System using ESP32",
                page_no=2,
            ),
            DocumentElement(
                id="body_1",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text="Legitimate body text describing the sensor architecture.",
                page_no=2,
            ),
        ]
        doc = ParsedDocument(metadata=self.meta, elements=elements)
        chunks = self.chunker.chunk(doc)

        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].text, "Legitimate body text describing the sensor architecture.")
        self.assertEqual(
            chunks[0].section_heading,
            "IOT Based Water Quality Monitoring System using ESP32",
        )
        self.assertEqual(chunks[0].page_numbers, [2])
        self.assertEqual(chunks[0].element_ids, ["body_1"])

    def test_publication_metadata_fragment_detection(self) -> None:
        """Individual metadata fragments are recognized, while normal technical text is not."""
        for fragment in ("13", "  IV  ", "April 2025", "Apr 2025", "2025"):
            with self.subTest(fragment=fragment):
                self.assertTrue(is_publication_metadata_fragment(fragment))

        for text in (
            "IV. WORKING METHODOLOGY",
            "Section 13 evaluates sensor calibration.",
            "ESP32 microcontroller design details.",
            "Measurements collected in April 2025 were analyzed.",
        ):
            with self.subTest(text=text):
                self.assertFalse(is_publication_metadata_fragment(text))

    def test_non_metadata_fragment_run_retained(self) -> None:
        """A numeric/Roman-numeral sequence without a metadata pattern must be preserved."""
        elements = [
            DocumentElement(
                id="num_13",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text="13",
                page_no=1,
            ),
            DocumentElement(
                id="roman_iv",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text="IV",
                page_no=1,
            ),
            DocumentElement(
                id="body_details",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text="Additional design details for the sensor calibration stage.",
                page_no=1,
            ),
        ]
        doc = ParsedDocument(metadata=self.meta, elements=elements)
        chunks = self.chunker.chunk(doc)

        self.assertEqual(len(chunks), 1)
        self.assertIn("13", chunks[0].text)
        self.assertIn("IV", chunks[0].text)
        self.assertIn("Additional design details", chunks[0].text)
        self.assertEqual(chunks[0].page_numbers, [1])

    def test_metadata_fragments_across_pages_not_suppressed(self) -> None:
        """Fragments on different pages must not be assembled into metadata."""
        elements = [
            DocumentElement(
                id="cross_13",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text="13",
                page_no=1,
            ),
            DocumentElement(
                id="cross_iv",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text="IV",
                page_no=2,
            ),
            DocumentElement(
                id="cross_april",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text="April 2025",
                page_no=2,
            ),
        ]
        doc = ParsedDocument(metadata=self.meta, elements=elements)
        chunks = self.chunker.chunk(doc)

        self.assertEqual(len(chunks), 1)
        self.assertIn("13", chunks[0].text)
        self.assertIn("April 2025", chunks[0].text)
        self.assertEqual(chunks[0].page_numbers, [1, 2])

    def test_figure_caption_deduplication(self) -> None:
        """Consecutive duplicated figure captions from the same figure must be merged into one."""
        elements = [
            DocumentElement(
                id="pic_1",
                element_type=ElementType.PICTURE,
                raw_label="picture",
                caption="Fig.12 . Proto type hardware implementation",
                text="Fig.12 . Proto type hardware implementation",
                page_no=7,
            ),
            DocumentElement(
                id="cap_1",
                element_type=ElementType.CAPTION,
                raw_label="caption",
                text="Fig.12 . Proto type hardware implementation",
                page_no=7,
            ),
            DocumentElement(
                id="pic_2",
                element_type=ElementType.PICTURE,
                raw_label="picture",
                caption="Fig.14. Alert SMS and Mail",
                text="Fig.14. Alert SMS and Mail",
                page_no=7,
            ),
            DocumentElement(
                id="cap_2",
                element_type=ElementType.CAPTION,
                raw_label="caption",
                text="Fig.14. Alert SMS and Mail",
                page_no=7,
            ),
        ]
        doc = ParsedDocument(metadata=self.meta, elements=elements)
        chunks = LegacyLayoutAwareChunker().chunk(doc)

        self.assertEqual(len(chunks), 1)
        lines = chunks[0].text.split("\n\n")
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0], "Fig.12 . Proto type hardware implementation")
        self.assertEqual(lines[1], "Fig.14. Alert SMS and Mail")

    def test_standalone_figure_placeholder_suppressed(self) -> None:
        """Bare standalone 'Figure' placeholders must not be included in chunks."""
        elements = [
            DocumentElement(
                id="pic_bare",
                element_type=ElementType.PICTURE,
                raw_label="picture",
                caption="",
                text="Figure",
                page_no=8,
            ),
            DocumentElement(
                id="p1",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text="Conclusion section discussing future directions.",
                page_no=8,
            ),
        ]
        doc = ParsedDocument(metadata=self.meta, elements=elements)
        chunks = self.chunker.chunk(doc)

        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].text, "Conclusion section discussing future directions.")

    def test_chunk_get_embedding_text(self) -> None:
        """TextChunk.get_embedding_text() must prepend section heading while text remains clean."""
        chunk = TextChunk(
            chunk_id="chunk_01",
            document_id="doc.pdf",
            text="Raw evidence text.",
            section_heading="VI. WORKING METHODOLOGY",
        )
        self.assertEqual(chunk.text, "Raw evidence text.")
        self.assertEqual(
            chunk.get_embedding_text(),
            "VI. WORKING METHODOLOGY\n\nRaw evidence text.",
        )

        chunk_no_sec = TextChunk(
            chunk_id="chunk_02",
            document_id="doc.pdf",
            text="Raw evidence text.",
            section_heading=None,
        )
        self.assertEqual(chunk_no_sec.get_embedding_text(), "Raw evidence text.")


if __name__ == "__main__":
    unittest.main()

