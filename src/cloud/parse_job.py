"""Isolated CPU parser subprocess: no database or provider credentials."""
from __future__ import annotations
import io
import json
import os
import re
import sys
import math
import time
from pathlib import Path


class ParseBoundaryError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def structural_preflight(content: bytes, spec: dict) -> int:
    import pypdfium2 as pdfium
    trailer = re.search(rb'startxref\s+(\d+)\s+%%EOF\s*$',content[-4096:])
    if not trailer or int(trailer.group(1)) >= len(content):
        raise ParseBoundaryError('pdf_invalid')
    pixels = 0
    try:
        with pdfium.PdfDocument(content) as pdf:
            count = len(pdf)
            if not 1 <= count <= spec['max_pages']:
                raise ParseBoundaryError('pdf_page_limit')
            for number in range(count):
                page = pdf[number]
                try:
                    width,height = page.get_size()
                    # The fallback asset renderer uses scale=2; preflight that
                    # largest allocation before Docling can rasterize a page.
                    page_pixels = math.ceil(width*2)*math.ceil(height*2)
                    if (not all(math.isfinite(v) and 0<v<=spec.get('max_page_points',2000) for v in (width,height))
                            or page_pixels>spec.get('max_page_pixels',16_000_000)):
                        raise ParseBoundaryError('pdf_render_limit')
                    pixels += page_pixels
                    if pixels>spec.get('max_render_pixels',200_000_000):
                        raise ParseBoundaryError('pdf_render_limit')
                finally:
                    page.close()
            return count
    except ParseBoundaryError:
        raise
    except Exception:
        raise ParseBoundaryError('pdf_invalid') from None


def main() -> None:
    directory=Path(sys.argv[1]).resolve()
    spec=json.loads((directory/'spec.json').read_text(encoding='utf-8'))
    content=(directory/'source.pdf').read_bytes()
    expected_pages = structural_preflight(content,spec)
    if spec.get('mode') == 'preflight':
        (directory/'parsed.json').write_text(json.dumps({'page_count':expected_pages}),encoding='utf-8')
        return
    from src.cloud.codec import encode_chunks, encode_element
    from src.parser import DoclingParser
    from src.chunker import LayoutAwareChunker
    from src.validation import validate_extraction,validate_chunks
    parser=DoclingParser(do_ocr=False,generate_page_images=True,do_table_structure=True,
                        max_pages=spec['max_pages'],document_timeout=spec['timeout'])
    result=parser.parse(content,spec['filename'])
    if not result.success or result.document is None:
        missing = any(word in (result.error_details or '').lower() for word in ('offline','cached','huggingface','model'))
        raise ParseBoundaryError('parser_assets_missing' if missing else 'parser_failed')
    doc=result.document
    validate_extraction(doc,expected_pages)
    chunker=LayoutAwareChunker()
    chunks=chunker.chunk(doc)
    validate_chunks(chunks)
    if not 1<=len(chunks)<=5000 or len(doc.elements)>50000: raise ValueError('Parsed content limit exceeded')
    total=0
    assets=0
    elements=[]
    # Persist all binary element images. Tables remain structured data as well.
    for i,element in enumerate(doc.elements):
        row=encode_element(element,i)
        if not re.fullmatch(r'[a-zA-Z0-9_-]{1,100}',element.id): raise ValueError('Invalid extracted element identifier')
        image=element.image
        if image is not None and image.width*image.height>spec.get('max_page_pixels',16_000_000):
            raise ParseBoundaryError('pdf_render_limit')
        if image is None and element.element_type.value=='picture' and element.bbox:
            from src.pdf_images import extract_element_image
            data=extract_element_image(content,element.page_no,element.bbox)
        elif image is not None:
            buffer=io.BytesIO(); image.save(buffer,format='PNG'); data=buffer.getvalue()
        else: data=None
        if data:
            assets+=1
            total+=len(data)
            if total>spec['max_asset_bytes'] or assets>spec.get('max_assets',512):
                raise ParseBoundaryError('parser_output_limit')
            (directory/(element.id+'.png')).write_bytes(data)
            row['asset_file']=element.id+'.png'
        elements.append(row)
    payload={'parse_metadata':doc.metadata.to_dict(),'pages':{str(k):v.to_dict() for k,v in doc.pages.items()},
             'full_markdown':doc.full_markdown,'content_hash':doc.compute_content_hash(),
             'content_hash_policy':doc.content_hash_policy,
             'elements':elements,'chunks':encode_chunks(chunks), 'chunking_diagnostics':chunker.diagnostics}
    encoded=json.dumps(payload,ensure_ascii=False,allow_nan=False).encode()
    if len(encoded)>spec.get('max_output_bytes',64_000_000): raise ParseBoundaryError('parser_output_limit')
    (directory/'parsed.json').write_bytes(encoded)

def supervised_main(value: str) -> None:
    directory = Path(value).resolve()
    try:
        spec = json.loads((directory/'spec.json').read_text(encoding='utf-8'))
        deadline = time.monotonic()+10
        while not (directory/'budget.ready').exists():
            if time.monotonic()>deadline:
                raise RuntimeError('Parser startup budget unavailable')
            time.sleep(0.01)
        from src.cloud.parser_security import restrict_child
        try:
            restrict_child(spec)
        except Exception:
            raise ParseBoundaryError('parser_isolation_unavailable') from None
        sys.argv = [sys.argv[0],str(directory)]
        main()
    except Exception as error:
        code = getattr(error,'code',None)
        if code is None:
            # Inspect locally to categorize missing offline assets; never retain
            # the exception text, which can include document content or paths.
            code = 'parser_assets_missing' if any(word in str(error).lower() for word in ('offline','cached','huggingface','model')) else 'parser_failed'
        (directory/'failure.json').write_text(json.dumps({'code':code}),encoding='utf-8')
        raise SystemExit(1) from None


if __name__=='__main__': supervised_main(sys.argv[1])
