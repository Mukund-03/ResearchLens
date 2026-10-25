"""Unit tests for domain models."""

import unittest
import pandas as pd
from src.models import (
    BoundingBox,
    DocumentElement,
    DocumentMetadata,
    ElementType,
    PageInfo,
    ParsedDocument,
    RetrievedPassage,
)


class TestModels(unittest.TestCase):
    """Test suite for domain models."""

    def test_element_type_mapping(self):
        """Verify mapping from raw Docling labels to ElementType enum."""
        self.assertEqual(ElementType.from_docling_label("title"), ElementType.TITLE)
        self.assertEqual(ElementType.from_docling_label("section_header"), ElementType.SECTION_HEADER)
        self.assertEqual(ElementType.from_docling_label("paragraph"), ElementType.PARAGRAPH)
        self.assertEqual(ElementType.from_docling_label("text"), ElementType.PARAGRAPH)
        self.assertEqual(ElementType.from_docling_label("table"), ElementType.TABLE)
        self.assertEqual(ElementType.from_docling_label("picture"), ElementType.PICTURE)
        self.assertEqual(ElementType.from_docling_label("formula"), ElementType.FORMULA)
        self.assertEqual(ElementType.from_docling_label("reference"), ElementType.REFERENCE)
        self.assertEqual(ElementType.from_docling_label("unknown_custom_label"), ElementType.UNKNOWN)

    def test_bounding_box_properties(self):
        """Verify BoundingBox geometry properties."""
        bbox = BoundingBox(left=50.0, top=700.0, right=250.0, bottom=650.0)
        self.assertEqual(bbox.width, 200.0)
        self.assertEqual(bbox.height, 50.0)

    def test_document_metadata_formatting(self):
        """Verify human-readable file size display."""
        meta1 = DocumentMetadata(filename="doc.pdf", file_size_bytes=512)
        self.assertEqual(meta1.file_size_display, "512.0 B")

        meta2 = DocumentMetadata(filename="doc.pdf", file_size_bytes=2048)
        self.assertEqual(meta2.file_size_display, "2.0 KB")

        meta3 = DocumentMetadata(filename="doc.pdf", file_size_bytes=1048576 * 5)
        self.assertEqual(meta3.file_size_display, "5.0 MB")

    def test_parsed_document_helpers(self):
        """Verify helper queries on ParsedDocument."""
        meta = DocumentMetadata(filename="paper.pdf", file_size_bytes=1024, num_pages=2)
        elements = [
            DocumentElement(
                id="elem_0001",
                element_type=ElementType.TITLE,
                raw_label="title",
                text="Deep Residual Learning",
                page_no=1,
            ),
            DocumentElement(
                id="elem_0002",
                element_type=ElementType.SECTION_HEADER,
                raw_label="section_header",
                text="1. Introduction",
                page_no=1,
                level=2,
            ),
            DocumentElement(
                id="elem_0003",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text="Deeper neural networks are more difficult to train.",
                page_no=1,
            ),
            DocumentElement(
                id="elem_0004",
                element_type=ElementType.TABLE,
                raw_label="table",
                text="Table 1: Error rates",
                page_no=2,
                table_data=pd.DataFrame({"Model": ["ResNet-50"], "Error": [5.25]}),
            ),
            DocumentElement(
                id="elem_0005",
                element_type=ElementType.PICTURE,
                raw_label="picture",
                caption="Figure 1: Residual block",
                page_no=2,
            ),
            DocumentElement(
                id="elem_0006",
                element_type=ElementType.REFERENCE,
                raw_label="reference",
                text="[1] He et al., CVPR 2016.",
                page_no=2,
            ),
        ]

        doc = ParsedDocument(
            metadata=meta,
            elements=elements,
            pages={1: PageInfo(page_no=1), 2: PageInfo(page_no=2)},
        )

        self.assertEqual(len(doc.get_elements_by_page(1)), 3)
        self.assertEqual(len(doc.get_elements_by_page(2)), 3)
        self.assertEqual(len(doc.get_tables()), 1)
        self.assertEqual(len(doc.get_figures()), 1)
        self.assertEqual(len(doc.get_sections()), 2)
        self.assertEqual(len(doc.get_references()), 1)

        summary = doc.to_summary_dict()
        self.assertEqual(summary["tables_count"], 1)
        self.assertEqual(summary["figures_count"], 1)
        self.assertEqual(summary["num_pages"], 2)

    def test_retrieved_passage_serialization_and_defaults(self) -> None:
        """RetrievedPassage correctly initializes defaults and serializes/deserializes."""
        from src.models import RetrievedPassage

        # 1. Defaults when raw_similarity/ranking_score not explicitly given
        p1 = RetrievedPassage(
            chunk_id="c1",
            document_id="d1",
            text="Evidence text",
            similarity_score=0.75,
        )
        self.assertEqual(p1.raw_similarity, 0.75)
        self.assertEqual(p1.ranking_score, 0.75)

        # 2. Serialization with all fields
        p2 = RetrievedPassage(
            chunk_id="c2",
            document_id="d2",
            text="Evidence text 2",
            similarity_score=0.85,
            raw_similarity=0.80,
            ranking_score=0.85,
            section_type="abstract",
            query_intent="overview",
            page_no=1,
            page_numbers=[1],
            section_heading="Abstract",
            source_identifier="doc.pdf",
        )
        d = p2.to_dict()
        self.assertEqual(d["raw_similarity"], 0.80)
        self.assertEqual(d["ranking_score"], 0.85)
        self.assertEqual(d["section_type"], "abstract")
        self.assertEqual(d["query_intent"], "overview")

        restored = RetrievedPassage.from_dict(d)
        self.assertEqual(restored.chunk_id, "c2")
        self.assertEqual(restored.raw_similarity, 0.80)
        self.assertEqual(restored.ranking_score, 0.85)
        self.assertEqual(restored.section_type, "abstract")
        self.assertEqual(restored.query_intent, "overview")

    def test_grounded_citation_and_generated_answer(self):
        """Verify GroundedCitation and GeneratedAnswer construction, serialization, and deserialization."""
        from src.models import GeneratedAnswer, GroundedCitation

        passage = RetrievedPassage(
            chunk_id="chunk_42",
            document_id="paper.pdf",
            text="AES-256 is selected for payload encryption.",
            similarity_score=0.92,
            page_no=2,
            page_numbers=[2],
            section_heading="Methodology",
        )

        citation = GroundedCitation(
            citation_id=1,
            passage=passage,
        )
        self.assertEqual(citation.citation_id, 1)
        self.assertEqual(citation.page_numbers, [2])
        self.assertEqual(citation.section_heading, "Methodology")
        self.assertEqual(citation.chunk_id, "chunk_42")
        self.assertEqual(citation.relevance_score, 0.92)

        cit_dict = citation.to_dict()
        restored_cit = GroundedCitation.from_dict(cit_dict)
        self.assertEqual(restored_cit.citation_id, 1)
        self.assertEqual(restored_cit.chunk_id, "chunk_42")
        self.assertEqual(restored_cit.relevance_score, 0.92)

        answer = GeneratedAnswer(
            question="What cipher is used?",
            answer_text="AES-256 is used [1].",
            citations=[citation],
            retrieved_passages=[passage],
            model="llama-3.3-70b-versatile",
            invalid_citations=[],
            finish_reason="stop",
            is_insufficient_evidence=False,
        )
        ans_dict = answer.to_dict()
        self.assertEqual(ans_dict["question"], "What cipher is used?")
        self.assertEqual(len(ans_dict["citations"]), 1)
        self.assertEqual(ans_dict["model"], "llama-3.3-70b-versatile")
        self.assertFalse(ans_dict["is_insufficient_evidence"])


if __name__ == "__main__":
    unittest.main()

