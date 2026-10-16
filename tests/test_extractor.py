"""Unit tests for extractor functions."""

import unittest
from unittest.mock import MagicMock
from src.extractor import _extract_bounding_box, _extract_provenance


class TestExtractor(unittest.TestCase):
    """Test suite for extractor utilities."""

    def test_extract_bounding_box(self):
        """Verify BoundingBox conversion from Docling BoundingBox object."""
        mock_bbox = MagicMock()
        mock_bbox.l = 10.0
        mock_bbox.t = 100.0
        mock_bbox.r = 200.0
        mock_bbox.b = 50.0
        mock_bbox.coord_origin = "BOTTOMLEFT"

        bbox = _extract_bounding_box(mock_bbox)
        self.assertIsNotNone(bbox)
        self.assertEqual(bbox.left, 10.0)
        self.assertEqual(bbox.top, 100.0)
        self.assertEqual(bbox.right, 200.0)
        self.assertEqual(bbox.bottom, 50.0)

        # Test None input
        self.assertIsNone(_extract_bounding_box(None))

    def test_extract_provenance(self):
        """Verify provenance list extraction."""
        mock_prov = MagicMock()
        mock_prov.page_no = 2
        mock_prov.bbox = MagicMock(l=5.0, t=20.0, r=50.0, b=10.0, coord_origin="BOTTOMLEFT")
        mock_prov.charspan = (0, 100)

        mock_item = MagicMock()
        mock_item.prov = [mock_prov]

        provenance_list = _extract_provenance(mock_item)
        self.assertEqual(len(provenance_list), 1)
        self.assertEqual(provenance_list[0].page_no, 2)
        self.assertEqual(provenance_list[0].charspan, (0, 100))
        self.assertIsNotNone(provenance_list[0].bbox)
        self.assertEqual(provenance_list[0].bbox.left, 5.0)

    def test_normalize_page1_frontmatter_reading_order(self):
        """Regression test: verify multi-column author blocks on Page 1 are normalized before body."""
        from src.extractor import normalize_page1_frontmatter_reading_order

        def make_mock_item(text, label, page_no, top, bottom, left=50.0, right=200.0):
            item = MagicMock()
            item.text = text
            item.label = label
            prov = MagicMock()
            prov.page_no = page_no
            prov.bbox = MagicMock(t=top, b=bottom, l=left, r=right)
            item.prov = [prov]
            ref = MagicMock()
            ref.resolve.return_value = item
            return ref, item

        ref_title, _ = make_mock_item("Paper Title", "section_header", 1, 780.0, 710.0)
        ref_auth1, _ = make_mock_item("Author One", "text", 1, 680.0, 630.0, left=50.0, right=250.0)
        ref_abstract, _ = make_mock_item("Abstract-This paper presents...", "text", 1, 610.0, 310.0, left=50.0, right=280.0)
        ref_intro, _ = make_mock_item("Intro text col 1", "text", 1, 250.0, 100.0, left=50.0, right=280.0)
        ref_auth2, _ = make_mock_item("Author Two", "text", 1, 680.0, 630.0, left=350.0, right=550.0)
        ref_intro_col2, _ = make_mock_item("Intro text col 2", "text", 1, 610.0, 540.0, left=320.0, right=550.0)

        mock_doc = MagicMock()
        # Original Docling reading order with Author 2 delayed into body
        mock_doc.body.children = [
            ref_title,
            ref_auth1,
            ref_abstract,
            ref_intro,
            ref_auth2,
            ref_intro_col2,
        ]

        applied = normalize_page1_frontmatter_reading_order(mock_doc)
        self.assertTrue(applied)
        # Expected order: Title -> Author 1 -> Author 2 -> Abstract -> Intro col 1 -> Intro col 2
        texts = [ch.resolve(mock_doc).text for ch in mock_doc.body.children]
        self.assertEqual(
            texts,
            [
                "Paper Title",
                "Author One",
                "Author Two",
                "Abstract-This paper presents...",
                "Intro text col 1",
                "Intro text col 2",
            ],
        )

    def test_normalize_page1_frontmatter_noop_when_already_ordered(self):
        """Verify normalization is a no-op when elements are already in canonical order."""
        from src.extractor import normalize_page1_frontmatter_reading_order

        def make_mock_item(text, label, page_no, top, bottom):
            item = MagicMock()
            item.text = text
            item.label = label
            prov = MagicMock()
            prov.page_no = page_no
            prov.bbox = MagicMock(t=top, b=bottom)
            item.prov = [prov]
            ref = MagicMock()
            ref.resolve.return_value = item
            return ref

        ref_title = make_mock_item("Paper Title", "section_header", 1, 780.0, 710.0)
        ref_auth = make_mock_item("Author One", "text", 1, 680.0, 630.0)
        ref_abstract = make_mock_item("Abstract-Normal", "text", 1, 610.0, 310.0)
        ref_intro = make_mock_item("Introduction", "section_header", 1, 300.0, 280.0)

        mock_doc = MagicMock()
        mock_doc.body.children = [ref_title, ref_auth, ref_abstract, ref_intro]

        applied = normalize_page1_frontmatter_reading_order(mock_doc)
        self.assertFalse(applied)
        self.assertEqual(len(mock_doc.body.children), 4)



if __name__ == "__main__":
    unittest.main()
