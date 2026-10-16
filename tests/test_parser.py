"""Unit tests for DoclingParser."""

import unittest
from src.parser import DoclingParser


class TestDoclingParser(unittest.TestCase):
    """Test suite for DoclingParser."""

    def test_parser_empty_bytes(self):
        """Verify parser rejects empty byte arrays gracefully."""
        parser = DoclingParser(do_ocr=False)
        result = parser.parse(b"", filename="empty.pdf")
        self.assertFalse(result.success)
        self.assertIn("empty (0 bytes)", result.error_message)

    def test_parser_invalid_pdf_header(self):
        """Verify parser rejects non-PDF file content gracefully."""
        parser = DoclingParser(do_ocr=False)
        result = parser.parse(b"This is just plain text, not a PDF.", filename="invalid.pdf")
        self.assertFalse(result.success)
        self.assertIn("not a valid PDF", result.error_message)

    def test_parser_nonexistent_file(self):
        """Verify parser handles missing file paths gracefully."""
        parser = DoclingParser(do_ocr=False)
        result = parser.parse("nonexistent_paper_path_12345.pdf")
        self.assertFalse(result.success)
        self.assertIn("File not found", result.error_message)

    def test_parser_valid_pdf_conversion(self):
        """Verify parser parses a valid minimal PDF correctly."""
        valid_pdf_bytes = b"""%PDF-1.4
1 0 obj
<< /Type /Catalog /Pages 2 0 R >>
endobj
2 0 obj
<< /Type /Pages /Kids [3 0 R] /Count 1 >>
endobj
3 0 obj
<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>
endobj
4 0 obj
<< /Length 120 >>
stream
BT
/F1 16 Tf
50 700 Td
(ResearchLens Test Paper) Tj
/F1 12 Tf
0 -30 Td
(This is a test paragraph for verifying document reading order.) Tj
ET
endstream
endobj
5 0 obj
<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>
endobj
xref
0 6
0000000000 65535 f 
0000000009 00000 n 
0000000058 00000 n 
0000000115 00000 n 
0000000244 00000 n 
0000000416 00000 n 
trailer
<< /Size 6 /Root 1 0 R >>
startxref
495
%%EOF
"""
        parser = DoclingParser(do_ocr=False)
        result = parser.parse(valid_pdf_bytes, filename="test_paper.pdf")

        self.assertTrue(result.success)
        self.assertIsNotNone(result.document)
        doc = result.document
        self.assertEqual(doc.metadata.filename, "test_paper.pdf")
        self.assertGreaterEqual(doc.metadata.num_pages, 1)
        self.assertGreaterEqual(len(doc.elements), 1)
        self.assertGreater(doc.metadata.parse_duration_seconds, 0.0)


if __name__ == "__main__":
    unittest.main()
