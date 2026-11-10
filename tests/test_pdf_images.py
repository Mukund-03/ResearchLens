"""Real PDFium crop parity and the isolated parser's secret-free figure branch."""
from __future__ import annotations

import io
import json
import os
import sys
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

from PIL import Image

from src.models import BoundingBox, DocumentElement, DocumentMetadata, ElementType, PageInfo, ParsedDocument, ProvenanceInfo
from src.pdf_images import extract_element_image
from src.cloud.settings import Settings
from src.cloud.isolation import parse_isolated
from src.chunker import LayoutAwareChunker


def synthetic_pdf() -> bytes:
    """One new 100x200 point page with a red rectangle; no legacy test data."""
    stream = b'q 1 0 0 rg 10 20 20 40 re f Q'
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>',
               b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
               b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 200] /Contents 4 0 R >>',
               b'<< /Length ' + str(len(stream)).encode() + b' >>\nstream\n' + stream + b'\nendstream']
    content = b'%PDF-1.4\n'
    offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(content))
        content += str(index).encode() + b' 0 obj\n' + obj + b'\nendobj\n'
    xref = len(content)
    content += b'xref\n0 5\n0000000000 65535 f \n'
    content += b''.join(f'{offset:010} 00000 n \n'.encode() for offset in offsets[1:])
    return content + b'trailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n' + str(xref).encode() + b'\n%%EOF\n'


class TestPDFImages(unittest.TestCase):
    def test_parse_artifact_includes_deterministic_positions_for_accumulated_and_split_chunks(self) -> None:
        from src.cloud import parse_job
        content=synthetic_pdf()
        doc=ParsedDocument(DocumentMetadata('ordered-fixture.pdf',len(content),num_pages=1),
                           pages={1:PageInfo(1)},full_markdown='Controlled methods and results.')
        for i,(heading,repeats) in enumerate((('Methods',120),('Results',18),('Discussion',18))):
            doc.elements.extend([
                DocumentElement(f'h{i}',ElementType.SECTION_HEADER,'section_header',heading,1,provenance=[ProvenanceInfo(1)]),
                DocumentElement(f'p{i}',ElementType.PARAGRAPH,'text',
                    'The controlled experiment measures scientific retrieval accuracy and preserves reproducible source evidence. '*repeats,
                    1,provenance=[ProvenanceInfo(1)])])
        expected=LayoutAwareChunker().chunk(doc)
        self.assertGreater(len(expected),3)
        self.assertGreater(sum(c.section_heading=='Methods' for c in expected),1)
        result=MagicMock(success=True,document=doc)
        with TemporaryDirectory() as directory:
            root=Path(directory)
            (root/'source.pdf').write_bytes(content)
            (root/'spec.json').write_text(json.dumps({'filename':'ordered-fixture.pdf','memory_mb':4096,
                'timeout':300,'max_pages':100,'max_asset_bytes':10_000_000}),encoding='utf-8')
            with patch.object(sys,'argv',['parse_job',directory]),patch('src.parser.DoclingParser') as parser:
                parser.return_value.parse.return_value=result
                parse_job.main()
                first=json.loads((root/'parsed.json').read_text(encoding='utf-8'))
                parse_job.main()
                second=json.loads((root/'parsed.json').read_text(encoding='utf-8'))
        self.assertEqual(first,second)
        self.assertEqual([row['position'] for row in first['chunks']],list(range(len(expected))))
        self.assertEqual([{k:v for k,v in row.items() if k!='position'} for row in first['chunks']],
                         [chunk.to_dict() for chunk in expected])
        self.assertEqual(first['content_hash'],doc.compute_content_hash())

    def test_parser_subprocess_filters_credentials_and_disables_dotenv_loading(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'parsed.json').write_text('{}', encoding='utf-8')
            process = MagicMock(returncode=0)
            process.poll.return_value = 0
            secrets = {name: 'do-not-pass-to-parser' for name in ('SUPABASE_SECRET_KEY', 'DATABASE_URL',
                       'WORKER_DATABASE_URL', 'JINA_API_KEY', 'GROQ_API_KEY', 'HF_TOKEN')}
            with (patch('src.cloud.isolation.subprocess.Popen', return_value=process) as start,
                  patch('src.cloud.isolation.WindowsMemoryJob'), patch.dict(os.environ, secrets)):
                parse_isolated(root, 'fresh.pdf', Settings('', '', '', '', ''), threading.Event())
            environment = start.call_args.kwargs['env']
            for name in secrets:
                self.assertNotIn(name, environment)
            self.assertEqual(environment['PYTHON_DOTENV_DISABLED'], '1')
            self.assertEqual(environment['HF_HUB_OFFLINE'], '1')
            self.assertEqual(environment['TRANSFORMERS_OFFLINE'], '1')

    def test_bottomleft_and_topleft_crops_preserve_pixels_and_scale(self) -> None:
        pdf = synthetic_pdf()
        bottomleft = extract_element_image(pdf, 1, BoundingBox(10, 60, 30, 20))
        topleft = extract_element_image(pdf, 1, BoundingBox(10, 140, 30, 180, 'TOPLEFT'))
        self.assertIsNotNone(bottomleft)
        self.assertEqual(bottomleft, topleft)
        with Image.open(io.BytesIO(bottomleft)) as image:
            self.assertEqual(image.size, (40, 80))
            self.assertEqual(image.convert('RGB').getpixel((20, 40)), (255, 0, 0))

    def test_invalid_pages_corrupt_content_nonfinite_and_tiny_boxes_are_rejected(self) -> None:
        box = BoundingBox(10, 60, 30, 20)
        for content, page, selected in ((b'corrupted', 1, box), (synthetic_pdf(), 2, box),
                                        (synthetic_pdf(), 0, box), (synthetic_pdf(), 1, BoundingBox(1, 1, 2, 2)),
                                        (synthetic_pdf(), 1, BoundingBox(float('nan'), 1, 2, 2))):
            self.assertIsNone(extract_element_image(content, page, selected))

    def test_figure_fallback_does_not_import_api_or_load_environment_secrets(self) -> None:
        from src.cloud import parse_job
        content = synthetic_pdf()
        doc = ParsedDocument(DocumentMetadata('fresh-fixture.pdf', len(content), num_pages=1),
                             pages={1: PageInfo(1)}, full_markdown='A controlled scientific figure fixture.')
        doc.elements = [DocumentElement('body', ElementType.PARAGRAPH, 'text',
                        'This controlled experiment measures scientific retrieval accuracy and preserves source evidence. ' * 20,
                        1, provenance=[ProvenanceInfo(1)]),
                        DocumentElement('figure', ElementType.PICTURE, 'picture', '', 1,
                        provenance=[ProvenanceInfo(1, BoundingBox(10, 60, 30, 20))], caption='Controlled measurement diagram')]
        result = MagicMock(success=True, document=doc)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'source.pdf').write_bytes(content)
            (root / 'spec.json').write_text(json.dumps({'filename': 'fresh-fixture.pdf', 'memory_mb': 4096,
                        'timeout': 300, 'max_pages': 100, 'max_asset_bytes': 10_000_000}), encoding='utf-8')
            with (patch.object(sys, 'argv', ['parse_job', directory]), patch('src.parser.DoclingParser') as parser,
                  patch.dict(sys.modules, {'src.api.routers.documents': None}),
                  patch('dotenv.load_dotenv', side_effect=AssertionError('Parser loaded server environment')) as environment):
                parser.return_value.parse.return_value = result
                parse_job.main()
                environment.assert_not_called()
            self.assertTrue((root / 'figure.png').is_file())
            self.assertTrue((root / 'parsed.json').is_file())
